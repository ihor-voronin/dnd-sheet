"""HTTP API (FastAPI). Тонкий шар: валідація, композиція, віддача SPA."""

from __future__ import annotations

import os
import secrets
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import sentry_sdk
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.auth.routes import build_metadata
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.transport_security import TransportSecuritySettings
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from dndsheet.api.storage import Storage, build_storage
from dndsheet.assistant.server import build_server
from dndsheet.characters.api.attacks import attacks_for
from dndsheet.characters.api.knowledge import router as knowledge_router
from dndsheet.characters.api.router import build_cases
from dndsheet.characters.api.router import router as characters_router
from dndsheet.characters.api.sharing import router as sharing_router
from dndsheet.characters.application.level_up import LevelUpService
from dndsheet.characters.application.sheet import SheetService
from dndsheet.characters.application.wizard import WizardService
from dndsheet.characters.domain.services.derived_stats import DerivedStatsCalculator
from dndsheet.characters.infrastructure.compendium_rules import (
    CompendiumFeatCatalog,
    CompendiumRulesSource,
    CompendiumSubclassCatalog,
)
from dndsheet.compendium.api.router import router as compendium_router
from dndsheet.compendium.infrastructure.effects_overlay import BookEffectsOverlay
from dndsheet.compendium.infrastructure.factory import build_service
from dndsheet.compendium.infrastructure.homebrew_library import HomebrewLibrary, HomebrewRecords
from dndsheet.compendium.infrastructure.homebrew_signing import HomebrewSigner
from dndsheet.export.application.registry import RendererRegistry
from dndsheet.export.domain.renderer import RendererError, RendererUnavailable, RenderOptions
from dndsheet.export.infrastructure.markdown_renderer import MarkdownRenderer
from dndsheet.export.infrastructure.pdf_renderer import PdfRenderer
from dndsheet.identity.api.oauth_provider import SiteOAuthProvider
from dndsheet.identity.api.oauth_router import router as oauth_router
from dndsheet.identity.api.router import LOCAL_USER, auth_enabled
from dndsheet.identity.api.router import router as auth_router
from dndsheet.identity.api.telegram_webhook import router as telegram_router
from dndsheet.identity.application.auth import AuthService, LoginResult
from dndsheet.identity.application.oauth import OAuthService
from dndsheet.identity.application.welcome import WelcomeService
from dndsheet.identity.domain.oauth import SCOPES
from dndsheet.identity.domain.ports import UserStore
from dndsheet.identity.infrastructure.client_metadata import fetch_client_metadata
from dndsheet.identity.infrastructure.id_oidc import IdClient
from dndsheet.identity.infrastructure.telegram_bot import TelegramBot, welcome_photo
from dndsheet.sheets.application.demo import build_demo_character, build_demo_document
from dndsheet.site.api import status_pages
from dndsheet.site.api.router import router as site_router
from dndsheet.visuals.api.router import router as visuals_router


def _default_spa_dist() -> Path:
    # backend/src/dndsheet/api/app.py -> repo root
    return Path(__file__).resolve().parents[4] / "frontend" / "dist"


def _build_registry() -> RendererRegistry:
    registry = RendererRegistry()
    registry.register(MarkdownRenderer())
    registry.register(PdfRenderer())
    return registry


def public_url() -> str:
    """Адреса сайту ззовні: з неї — адреса MCP, видавець токенів і посилання для гравця."""
    return os.environ.get("DNDSHEET_PUBLIC_URL", "http://localhost:8000").strip().rstrip("/")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    # MCP у режимі без стану, але менеджеру сесій SDK потрібна своя група задач.
    server = getattr(app.state, "mcp", None)
    _register_bot(app)
    try:
        if server is None:  # pragma: no cover — create_app завжди збирає MCP
            yield
            return
        async with server.session_manager.run():
            yield
    finally:
        # Пул зʼєднань PostgreSQL (для SQLite — нічого).
        app.state.storage.close()


def _register_bot(app: FastAPI) -> None:
    """Вебхук і меню команд бота — у фоні: старт не чекає на Telegram і не падає через нього."""
    welcome = getattr(app.state, "welcome", None)
    if welcome is None:
        return
    threading.Thread(
        target=welcome.register, args=(app.state.auth.bot_token,), name="telegram-webhook", daemon=True
    ).start()


def _configure_errors() -> None:
    """Помилки 5xx бекенда — у Sentry (EU, проєкт dnd-api).

    Лише в продакшні: `DNDSHEET_SENTRY_DSN` у deploy/secrets/prod.env; без нього SDK не вмикається.
    `DNDSHEET_RELEASE` — git sha образу, щоб було видно, після якого деплою зʼявилася помилка.
    Без персональних даних (`send_default_pii=False`) і без трасування; що просочиться, вирізає
    Data Scrubber організації (voronin.app.stats docs/errors.md).
    """
    dsn = os.environ.get("DNDSHEET_SENTRY_DSN", "").strip()
    if not dsn:
        return
    sentry_sdk.init(
        dsn=dsn,
        release=os.environ.get("DNDSHEET_RELEASE", "").strip() or None,
        environment="production",
        traces_sample_rate=0,
        send_default_pii=False,
    )


def create_app() -> FastAPI:
    _configure_errors()
    app = FastAPI(
        title="dndsheet",
        version="0.1.0",
        description="D&D 5e (2014) character sheet builder, Ukrainian",
        lifespan=_lifespan,
    )
    renderers = _build_registry()
    app.state.renderers = renderers

    # Довідник завантажується один раз на застосунок: 3818 записів у памʼяті
    # дешевші за будь-який кеш на диску. Немає корпусу — сервіс порожній,
    # `/summary` чесно про це скаже.
    compendium = build_service()
    app.state.compendium = compendium
    rules = CompendiumRulesSource(compendium, effects=BookEffectsOverlay())
    app.state.rules = rules
    # Персонажі, чернетки, користувачі, OAuth: SQLite `var/dndsheet.sqlite3` або
    # PostgreSQL, якщо задано `DNDSHEET_DATABASE_URL` (api/storage.py, docs/database.md).
    storage = build_storage(rules)
    app.state.storage = storage
    characters = storage.characters
    drafts = storage.drafts
    app.state.characters = characters
    app.state.drafts = drafts
    app.state.shares = storage.shares
    _configure_auth(app, storage)
    app.state.wizard = WizardService(
        drafts=drafts,
        characters=characters,
        rules=rules,
        subclasses=CompendiumSubclassCatalog(compendium),
        feats=CompendiumFeatCatalog(compendium),
    )
    app.state.sheet = SheetService(characters=characters)
    app.state.level_up = LevelUpService(
        characters=characters,
        subclasses=CompendiumSubclassCatalog(compendium),
        feats=CompendiumFeatCatalog(compendium),
    )
    # Кеш профілів зброї: імена не змінюються, тому читаємо довідник раз.
    app.state.attack_cache = {}
    # Кеш коротких даних заклять (час, дистанція, урон) для вкладки «Дії».
    app.state.spell_cache = {}
    # Кеш текстів умінь класів і підкласів для вкладки «Уміння».
    app.state.feature_cache = {}
    # Кеш опису передісторій для однойменної вкладки.
    app.state.background_cache = {}
    # Кеш описів і особливостей видів (тексти книг не змінюються).
    app.state.species_cache = {}
    # Еталонні персонажі рахуються на старті: якщо корпусу немає, список
    # порожній, і `/golden` віддає `items: []`, а не 500.
    app.state.golden_cases = build_cases(compendium)

    app.include_router(auth_router)
    app.include_router(oauth_router)
    app.include_router(telegram_router)
    app.include_router(compendium_router)
    app.include_router(knowledge_router)
    app.include_router(sharing_router)
    app.include_router(characters_router)
    app.include_router(visuals_router)

    # HEAD too: uptime checks (the README badge via shields.io) send HEAD, not GET.
    @app.api_route("/healthz", methods=["GET", "HEAD"], tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/renderers", tags=["export"])
    def list_renderers() -> dict[str, list[str]]:
        """Зареєстровані формати й ті, що справді працюють у цьому середовищі."""
        return {
            "formats": [fmt.value for fmt in renderers.formats()],
            "available": [fmt.value for fmt in renderers.available()],
        }

    @app.get("/api/v1/demo/sheet", tags=["demo"])
    def demo_sheet() -> dict:
        """Демонстраційний SheetDocument (не контент із книг)."""
        return _demo_document(app).to_contract_dict()

    @app.get("/api/v1/demo/export/{render_format}", tags=["demo"])
    def demo_export(render_format: str) -> Response:
        try:
            renderer = renderers.get(render_format)
        except RendererError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        try:
            result = renderer.render(_demo_document(app), RenderOptions())
        except RendererUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except RendererError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        return Response(
            content=result.content,
            media_type=result.media_type,
            headers={"Content-Disposition": f'attachment; filename="{result.filename}"'},
        )

    # MCP, OAuth і сторінки довідника — до SPA: StaticFiles на «/» забрав би їхні адреси собі.
    dist = Path(os.environ.get("DNDSHEET_SPA_DIST", _default_spa_dist()))
    app.state.spa_dist = dist
    _configure_mcp(app, storage, dist / "index.html")
    _configure_crawlers(app)
    app.include_router(site_router)
    _configure_homebrew(app)
    _configure_spa_paths(app, dist / "index.html")
    # Помилки: сторінки сім'ї voronin.app для браузера, problem+json для /api (site/api/status_pages.py).
    status_pages.install(app)

    if dist.is_dir():
        # TODO(етап 3): SPA-fallback на index.html для клієнтських маршрутів.
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="spa")

    return app


def _configure_auth(app: FastAPI, storage: Storage) -> None:
    """Вхід через Telegram (токен і імʼя бота — із середовища) і хто володіє старими персонажами.

    Персонажі, перенесені з файлів, не мають власника. Їх отримує власник
    застосунку: користувач із `DNDSHEET_OWNER_TELEGRAM_ID`, а якщо змінну не
    задано — перший зареєстрований. Без входу (`DNDSHEET_AUTH=off`) усе
    належить локальному гравцю.
    """
    identity = storage.identity
    app.state.auth_enabled = auth_enabled()
    app.state.telegram_bot = os.environ.get("DNDSHEET_TELEGRAM_BOT", "").strip().lstrip("@")
    bot_token = os.environ.get("DNDSHEET_TELEGRAM_BOT_TOKEN", "").strip()
    app.state.auth = AuthService(
        users=identity,
        sessions=identity,
        bot_token=bot_token,
        dev_login_enabled=os.environ.get("DNDSHEET_DEV_LOGIN", "").strip() in {"1", "true", "on", "yes"},
    )
    app.state.welcome = _welcome(identity, bot_token) if app.state.auth_enabled else None
    _configure_id_login(app)
    if not app.state.auth_enabled:
        storage.claim_unowned(LOCAL_USER.id)
        return
    owner_raw = os.environ.get("DNDSHEET_OWNER_TELEGRAM_ID", "").strip()

    def on_login(result: LoginResult) -> None:
        if owner_raw:
            if str(result.user.telegram_id) == owner_raw:
                storage.claim_unowned(result.user.id)
        elif result.created and identity.count() == 1:
            storage.claim_unowned(result.user.id)

    app.state.on_login = on_login


def _configure_id_login(app: FastAPI) -> None:
    """Вхід через id.voronin.app (docs/auth.md).

    `DNDSHEET_LOGIN=id` міняє кнопку входу на сайті; `telegram` (типово) — сьогоднішній віджет,
    і відкат — лише ця змінна. Клієнт id (`DNDSHEET_ID_CLIENT_ID`, публічний, з PKCE) працює, щойно
    його задано: `/api/v1/auth/login` і back-channel logout доступні й до перемикання — так вхід
    через id можна перевірити на продакшні, поки решта гравців бачить віджет.
    Ключ підпису cookie входу — випадковий на процес: перезапуск посеред входу просить увійти ще раз.
    """
    app.state.login = os.environ.get("DNDSHEET_LOGIN", "telegram").strip().casefold() or "telegram"
    client_id = os.environ.get("DNDSHEET_ID_CLIENT_ID", "").strip()
    issuer = os.environ.get("DNDSHEET_ID_ISSUER", "https://id.voronin.app").strip().rstrip("/")
    base = public_url()
    app.state.id_client = (
        IdClient(issuer=issuer, client_id=client_id, redirect_uri=f"{base}/api/v1/auth/callback")
        if client_id and app.state.auth_enabled
        else None
    )
    app.state.id_post_logout = f"{base}/"
    app.state.login_key = secrets.token_bytes(32)


def _welcome(identity: UserStore, bot_token: str) -> WelcomeService | None:
    """Вітання від бота новим гравцям і відповіді на /start (docs/telegram-welcome.md).

    Є, коли задано токен бота і його не вимкнено `DNDSHEET_TELEGRAM_WELCOME=off` (так — у тестах):
    тоді ж на старті реєструється вебхук, а без цього `/api/v1/telegram/webhook` відповідає 404.
    """
    switch = os.environ.get("DNDSHEET_TELEGRAM_WELCOME", "on").strip().casefold()
    if not bot_token or switch in {"off", "0", "false", "no"}:
        return None
    return WelcomeService(users=identity, bot=TelegramBot(bot_token), photo=welcome_photo(), site_url=public_url())


#: Що не для пошуковиків: протокол OAuth, MCP, вхід і чужі листи за посиланням.
_DISALLOW = (
    "/authorize",
    "/token",
    "/register",
    "/revoke",
    "/mcp",
    "/api/v1/auth/",
    "/api/v1/oauth/",
    "/api/v1/telegram/",
    "/api/v1/shared/",
)


def _configure_crawlers(app: FastAPI) -> None:
    """robots.txt; карта сайту (`/sitemap.xml`) — у `site.api.router`, вона знає всі сторінки довідника.

    Ботів ІІ-пошуку не відганяємо: довідник українською — те, що варто знаходити.
    Решта API відкрита: рендер головної пошуковиком теж читає дані через API.
    """
    base = public_url()
    robots = "\n".join(
        [
            "User-agent: *",
            *(f"Disallow: {path}" for path in _DISALLOW),
            "",
            f"Sitemap: {base}/sitemap.xml",
            "",
        ]
    )

    @app.get("/robots.txt", include_in_schema=False)
    def robots_txt() -> PlainTextResponse:
        return PlainTextResponse(robots, headers={"Cache-Control": "public, max-age=3600"})


#: Сторінки SPA зі справжньою адресою (решта — `#/…`): їх віддає той самий index.html.
SPA_PATHS = ("/bugs",)


def _configure_homebrew(app: FastAPI) -> None:
    """Бібліотека гравця на homebrew.voronin.app (compendium/infrastructure/homebrew_*.py).

    `DNDSHEET_HOMEBREW_SIGNING_KEYS` — ключі підпису (без них homebrew вимкнено: ні JWKS, ні запитів),
    `DNDSHEET_HOMEBREW_URL` — адреса API (у продакшні http://homebrew-app:8000 у мережі edge).
    `/.well-known/jwks.json` — відкриті ключі, якими homebrew перевіряє наші токени.
    """
    signer = HomebrewSigner.from_env(os.environ.get("DNDSHEET_HOMEBREW_SIGNING_KEYS", ""))
    base_url = os.environ.get("DNDSHEET_HOMEBREW_URL", "").strip()
    app.state.homebrew = HomebrewLibrary(base_url, signer) if signer and base_url else None
    # Візард бере вид і підрасу з каталогу homebrew (публічні записи, токен «dnd-catalog»).
    app.state.wizard.homebrew = HomebrewRecords(app.state.homebrew) if app.state.homebrew else None
    app.state.level_up.homebrew = app.state.wizard.homebrew
    if signer is None:
        return

    @app.get("/.well-known/jwks.json", include_in_schema=False)
    def homebrew_jwks() -> JSONResponse:
        return JSONResponse(signer.jwks(), headers={"Cache-Control": "public, max-age=60"})


def _configure_spa_paths(app: FastAPI, index: Path) -> None:
    """`/bugs` відкривається напряму: сервер віддає SPA, а маршрут SPA читає `location.pathname`."""

    def spa_page() -> Response:
        if not index.is_file():
            raise HTTPException(status_code=404, detail="SPA не зібрано")
        return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-cache"})

    for path in SPA_PATHS:
        app.add_api_route(path, spa_page, methods=["GET", "HEAD"], include_in_schema=False)


class _BrowserOrMcp:
    """`/mcp` для людей — сторінка SPA про асистента, для клієнтів MCP — сам протокол.

    Браузер просить `text/html`; клієнт MCP — `application/json` чи `text/event-stream`
    і ніколи не HTML. Тож одна адреса й для посилань, і для підключення.
    """

    def __init__(self, mcp_app: ASGIApp, index: Path) -> None:
        self.mcp_app = mcp_app
        self.index = index

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in {"GET", "HEAD"} and self.index.is_file():
            accept = dict(scope.get("headers") or ()).get(b"accept", b"").decode("latin-1")
            if "text/html" in accept:
                page = FileResponse(self.index, media_type="text/html", headers={"Cache-Control": "no-cache"})
                await page(scope, receive, send)
                return
        await self.mcp_app(scope, receive, send)


def _configure_mcp(app: FastAPI, storage: Storage, index: Path) -> None:
    """MCP на `/mcp` і сайт як сервер авторизації для застосунків (ADR 0005).

    Без входу (`DNDSHEET_AUTH=off`) — MCP без токенів від імені локального гравця.
    """
    base = public_url()
    resource = f"{base}/mcp"
    auth = provider = None
    if app.state.auth_enabled:
        store = storage.oauth()
        service = OAuthService(store=store, issuer=base, resource=resource)
        provider = SiteOAuthProvider(
            service=service,
            store=store,
            consent_url=f"{base}/#/oauth/",
            fetch_metadata=fetch_client_metadata,
        )
        auth = AuthSettings(
            # Рядками, а не AnyHttpUrl(...): так модель зберігає адресу без кінцевої «/».
            issuer_url=base,
            resource_server_url=resource,
            required_scopes=list(SCOPES),
            client_registration_options=ClientRegistrationOptions(
                enabled=True, valid_scopes=list(SCOPES), default_scopes=list(SCOPES)
            ),
            revocation_options=RevocationOptions(enabled=True),
            validate_token_resource=True,
        )
        app.state.oauth = service
        app.state.oauth_provider = provider
        # Метадані сервера авторизації — свої: SDK не оголошує опис застосунку за адресою (CIMD)
        # і публічних клієнтів (`none`), а ми підтримуємо обидва.
        metadata = build_metadata(
            auth.issuer_url, None, auth.client_registration_options, auth.revocation_options
        ).model_copy(
            update={
                "client_id_metadata_document_supported": True,
                "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
            }
        )
        document = {**metadata.model_dump(mode="json", exclude_none=True), "issuer": base}

        # Опис ресурсу (RFC 9728) — теж свій: SDK додає до адреси видавця «/», а клієнт MCP
        # порівнює видавця з `issuer` метаданих буквально — і відмовився б.
        protected = {
            "resource": resource,
            "authorization_servers": [base],
            "scopes_supported": list(SCOPES),
            "bearer_methods_supported": ["header"],
            "resource_name": "dnd-sheet",
        }

        @app.get("/.well-known/oauth-authorization-server", include_in_schema=False)
        def authorization_server_metadata() -> JSONResponse:
            return JSONResponse(document, headers={"Access-Control-Allow-Origin": "*"})

        @app.get("/.well-known/oauth-protected-resource/mcp", include_in_schema=False)
        @app.get("/.well-known/oauth-protected-resource", include_in_schema=False)
        def protected_resource_metadata() -> JSONResponse:
            return JSONResponse(protected, headers={"Access-Control-Allow-Origin": "*"})

    # З провайдером SDK сам перевіряє токени через нього (`ProviderTokenVerifier`).
    server = build_server(app, public_url=base, auth=auth, provider=provider)
    host = urlsplit(base).netloc
    mcp_app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        host=host,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[host],
            allowed_origins=[base],
        ),
    )
    app.state.mcp = server
    taken = {route.path for route in app.router.routes if isinstance(route, Route)}
    for route in mcp_app.routes:
        path = getattr(route, "path", None)
        if path and path not in taken:
            # Увесь застосунок SDK як кінцева точка: він сам маршрутизує й тримає свої middleware.
            app.router.routes.append(Route(path, endpoint=_BrowserOrMcp(mcp_app, index)))


def _demo_document(app: FastAPI):
    """Демо-документ; без корпусу — чесна відповідь 503, а не вигадані правила."""
    cases = app.state.golden_cases
    if not cases:
        raise HTTPException(
            status_code=503,
            detail="немає корпусу механік: демо-лист не з чого зібрати",
        )
    character = build_demo_character(app.state.rules)
    computed = DerivedStatsCalculator().compute(character)
    attacks = attacks_for(character, computed, app.state.compendium, app.state.attack_cache)
    return build_demo_document(app.state.rules, attacks)
