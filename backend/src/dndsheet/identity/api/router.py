"""HTTP входу: Telegram, вхід для розробки, «хто я», вихід.

Сесія — cookie `dndsheet_session` (HttpOnly, SameSite=Lax): JavaScript сторінки
її не бачить, а з чужого сайту вона не йде разом із POST-запитом.

У Mini App у Telegram cookie може не дійти (Telegram у браузері вбудовує
сторінку в iframe, де сторонні cookie блокуються), тому там сесія їде заголовком
`Authorization: Bearer <токен>`. Підробити заголовок з чужого сайту не можна,
тож він не послаблює захист від CSRF.

Файли (PDF, друк) з Mini App качає сам Telegram, без нашої сесії: для них —
короткий токен у посиланні (`?link=…`, 5 хвилин, лише GET).

Режим одного користувача (`DNDSHEET_AUTH=off`) — для тестів і локального
запуску без входу: кожен запит виконується від імені «локального гравця».

Вхід через id.voronin.app (`DNDSHEET_LOGIN=id`, docs/auth.md): `/login` веде браузер на id,
`/callback` приймає код, а `state`, `nonce` і PKCE-verifier між ними живуть у короткому
підписаному cookie `dndsheet_login` (10 хвилин, лише для `/callback`). Вихід з id приходить на
`/backchannel-logout` — запит сервера id, без cookie, підписаний самим id.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from dndsheet.identity.application.auth import LINK_TTL, SESSION_TTL, AuthService, LoginResult
from dndsheet.identity.domain.user import User, id_profile
from dndsheet.identity.infrastructure.id_oidc import IdClient, IdError
from dndsheet.shared.errors import ValidationError

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

COOKIE = "dndsheet_session"

#: Cookie входу через id: `state`, `nonce`, verifier, куди повернутися. Живе `FLOW_TTL` секунд.
FLOW_COOKIE = "dndsheet_login"
FLOW_TTL = 10 * 60
CALLBACK_PATH = "/api/v1/auth/callback"

#: Користувач режиму без входу.
LOCAL_USER = User(id="local", telegram_id=0, first_name="Локальний гравець")


def auth_enabled() -> bool:
    return os.environ.get("DNDSHEET_AUTH", "on").strip().casefold() not in {"off", "0", "false", "no"}


def _service(request: Request) -> AuthService:
    return request.app.state.auth


def session_token(request: Request) -> str | None:
    """Токен сесії: заголовок Bearer (Mini App), посилання `?link=` (лише GET) або cookie."""
    header = request.headers.get("authorization", "")
    if header[:7].casefold() == "bearer ":
        return header[7:].strip() or None
    if request.method == "GET" and request.query_params.get("link"):
        return request.query_params["link"]
    return request.cookies.get(COOKIE)


def current_user(request: Request) -> User | None:
    """Хто робить запит; `None` — гість."""
    if not request.app.state.auth_enabled:
        return LOCAL_USER
    cached = getattr(request.state, "user", False)
    if cached is not False:
        return cached
    user = _service(request).current(session_token(request))
    request.state.user = user
    return user


def require_user(request: Request) -> User:
    user = current_user(request)
    if user is None:
        # Без назви способу: на сайті вхід через id.voronin.app або Telegram (DNDSHEET_LOGIN), а цей
        # текст бачать і сайт, і ІІ-асистенти через MCP.
        raise HTTPException(status_code=401, detail="увійдіть на сайті dnd.voronin.app, щоб працювати з персонажами")
    return user


def _user_payload(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "name": user.display_name,
        "username": user.username or None,
        "photo_url": user.photo_url or None,
        # Без Telegram (вхід через id лише Google) не працюють бот і старі персонажі: сторінка про це скаже.
        "telegram": user.has_telegram,
    }


def _secure(request: Request) -> bool:
    forced = os.environ.get("DNDSHEET_COOKIE_SECURE", "").strip().casefold()
    if forced in {"1", "true", "yes", "on"}:
        return True
    if forced in {"0", "false", "no", "off"}:
        return False
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def _start_session(
    request: Request, response: Response, result: LoginResult, tasks: BackgroundTasks
) -> dict[str, Any]:
    hook = getattr(request.app.state, "on_login", None)
    if hook is not None:
        hook(result)
    # Вітання від бота — уже після відповіді: вхід не чекає на Telegram і не падає через нього.
    welcome = getattr(request.app.state, "welcome", None)
    if welcome is not None and result.created:
        tasks.add_task(welcome.welcome, result.user)
    response.set_cookie(
        COOKIE,
        result.token,
        max_age=SESSION_TTL,
        httponly=True,
        samesite="lax",
        secure=_secure(request),
        path="/",
    )
    return {"user": _user_payload(result.user)}


@router.get("/config")
def config(request: Request) -> dict[str, Any]:
    """Які способи входу доступні: бот для віджета, вхід для розробки, чи вхід узагалі потрібен."""
    service = _service(request)
    login = _login_mode(request)
    client = _id_client(request)
    return {
        "auth_enabled": request.app.state.auth_enabled,
        "telegram_bot": request.app.state.telegram_bot or None,
        "telegram_ready": bool(service.bot_token and request.app.state.telegram_bot),
        "dev_login": service.dev_login_enabled,
        # `id` — кнопка «Увійти через id.voronin.app» замість віджета Telegram (DNDSHEET_LOGIN).
        "login": login,
        "id_account_url": f"{client.issuer}/account" if login == "id" and client is not None else None,
        # Sentry фронтенду (EU, dnd-web, лише надсилання): DNDSHEET_SENTRY_WEB_DSN у prod.env; frontend/src/errors.ts.
        "errors_dsn": os.environ.get("DNDSHEET_SENTRY_WEB_DSN", "").strip() or None,
    }


def _id_client(request: Request) -> IdClient | None:
    return getattr(request.app.state, "id_client", None)


def _login_mode(request: Request) -> str:
    """`id`, лише коли так каже `DNDSHEET_LOGIN` і задано клієнта id; інакше — сьогоднішній `telegram`."""
    wanted = getattr(request.app.state, "login", "telegram")
    return "id" if wanted == "id" and _id_client(request) is not None else "telegram"


@router.get("/me")
def me(request: Request) -> dict[str, Any]:
    user = current_user(request)
    return {"user": None if user is None else _user_payload(user)}


def _existing_only(request: Request) -> bool:
    """`?existing_only=1` — вхід з екрана дозволу: нових акаунтів не заводити.

    Прапорець у рядку запиту, а не в тілі: тіло віджета Telegram підписане, зайве поле зламало б підпис.
    """
    return request.query_params.get("existing_only", "").strip().casefold() in {"1", "true", "yes", "on"}


@router.post("/telegram")
def login_telegram(
    request: Request,
    response: Response,
    tasks: BackgroundTasks,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    try:
        result = _service(request).login_telegram(payload, existing_only=_existing_only(request))
    except ValidationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return _start_session(request, response, result, tasks)


@router.post("/telegram-webapp")
def login_telegram_webapp(
    request: Request,
    response: Response,
    tasks: BackgroundTasks,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """Вхід із Mini App: `initData` від Telegram. Токен — і в cookie, і в тілі (для заголовка)."""
    try:
        result = _service(request).login_telegram_webapp(str(payload.get("init_data") or ""))
    except ValidationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    body = _start_session(request, response, result, tasks)
    return {**body, "token": result.token}


@router.post("/link-token")
def link_token(request: Request) -> dict[str, Any]:
    """Короткий токен для посилання на файл: PDF чи друк з Mini App качає сам Telegram."""
    user = require_user(request)
    if not request.app.state.auth_enabled:
        return {"token": None, "ttl": 0}
    return {"token": _service(request).link_token(user), "ttl": LINK_TTL}


@router.post("/dev")
def login_dev(
    request: Request,
    response: Response,
    tasks: BackgroundTasks,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    service = _service(request)
    if not service.dev_login_enabled:
        raise HTTPException(status_code=404, detail="вхід для розробки вимкнено")
    try:
        result = service.login_dev(str(payload.get("name") or ""), existing_only=_existing_only(request))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _start_session(request, response, result, tasks)


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, Any]:
    id_token = _service(request).logout(session_token(request))
    response.delete_cookie(COOKIE, path="/")
    client = _id_client(request)
    if _login_mode(request) == "id" and client is not None:
        # Далі браузер іде на вихід з id: інакше наступне «Увійти» мовчки впустило б того самого.
        # З id_token сесії id виходить одразу, без сторінки вибору сесії.
        try:
            end_session = client.end_session_url(request.app.state.id_post_logout, id_token)
        except IdError:
            end_session = None
        if end_session:
            return {"user": None, "end_session": end_session}
    return {"user": None}


# --- вхід через id.voronin.app ---------------------------------------------------


def _local_path(target: str | None) -> str:
    """Куди повернутися після входу: лише шлях цього сайту (`/…`, не `//хост` і не `/\\хост`)."""
    value = (target or "").strip()
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        return "/"
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return "/"
    return value


def _with_error(target: str, code: str) -> str:
    """`?login_error=<code>` перед `#…`: SPA покаже, чому вхід не вдався."""
    parts = urlsplit(target)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "login_error"]
    query.append(("login_error", code))
    return urlunsplit(("", "", parts.path or "/", urlencode(query), parts.fragment))


def _mac(request: Request, body: str) -> str:
    return hmac.new(request.app.state.login_key, body.encode("ascii"), hashlib.sha256).hexdigest()


def _sign(request: Request, payload: dict[str, Any]) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
    return f"{body}.{_mac(request, body)}"


def _read_flow(request: Request) -> dict[str, Any] | None:
    """Cookie входу, якщо його підписав цей сервер і йому не більше `FLOW_TTL`."""
    body, _, mac = request.cookies.get(FLOW_COOKIE, "").partition(".")
    if not body or not mac or not body.isascii() or not hmac.compare_digest(_mac(request, body), mac):
        return None
    try:
        flow = json.loads(base64.urlsafe_b64decode(body.encode("ascii")))
    except ValueError:
        return None
    if not isinstance(flow, dict) or time.time() - float(flow.get("at", 0)) > FLOW_TTL:
        return None
    return flow


def _refused(message: str) -> HTMLResponse:
    """Вхід не вдався так, що повторити його може лише сам гравець: коротка сторінка, сесії немає."""
    page = (
        '<!doctype html><html lang="uk"><meta charset="utf-8"><title>Вхід не вдався</title>'
        f"<p>Вхід не вдався: {html.escape(message)}.</p>"
        '<p><a href="/">Повернутися на сайт і спробувати ще раз</a></p></html>'
    )
    response = HTMLResponse(page, status_code=401, headers={"Cache-Control": "no-store"})
    response.delete_cookie(FLOW_COOKIE, path=CALLBACK_PATH)
    return response


def _back(target: str, error: str) -> RedirectResponse:
    response = RedirectResponse(_with_error(target, error), status_code=303, headers={"Cache-Control": "no-store"})
    response.delete_cookie(FLOW_COOKIE, path=CALLBACK_PATH)
    return response


def _require_id_client(request: Request) -> IdClient:
    client = _id_client(request)
    if client is None:
        raise HTTPException(status_code=404, detail="вхід через id.voronin.app не налаштовано")
    return client


@router.get("/login")
def login_id(request: Request) -> Response:
    """На id.voronin.app: `?next=` — куди повернутися (лише шлях сайту), `?existing_only=1` — з екрана дозволу."""
    client = _require_id_client(request)
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    try:
        target = client.authorize_url(state, nonce, verifier)
    except IdError as exc:
        raise HTTPException(status_code=503, detail="id.voronin.app зараз недоступний, спробуйте пізніше") from exc
    flow = {
        "state": state,
        "nonce": nonce,
        "verifier": verifier,
        "next": _local_path(request.query_params.get("next")),
        "existing_only": _existing_only(request),
        "at": time.time(),
    }
    response = RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})
    response.set_cookie(
        FLOW_COOKIE,
        _sign(request, flow),
        max_age=FLOW_TTL,
        httponly=True,
        samesite="lax",
        secure=_secure(request),
        path=CALLBACK_PATH,
    )
    return response


@router.get("/callback")
def login_id_callback(request: Request, tasks: BackgroundTasks) -> Response:
    """Повернення з id: перевірити `state`, обміняти код, знайти гравця, видати сесію."""
    client = _require_id_client(request)
    flow = _read_flow(request)
    if flow is None:
        return _refused("вхід застарів або почався в іншому браузері")
    params = request.query_params
    target = _local_path(str(flow.get("next") or "/"))
    if params.get("error"):
        # Гравець скасував вхід на id чи id відмовив: назад, звідки прийшов.
        return _back(target, "cancelled")
    if not hmac.compare_digest(str(params.get("state", "")).encode(), str(flow.get("state", "")).encode()):
        return _refused("відповідь id не відповідає цьому входу")
    code = params.get("code", "")
    if not code:
        return _refused("id не передав код входу")
    try:
        claims, id_token = client.exchange(code, str(flow.get("verifier", "")), str(flow.get("nonce", "")))
        profile = id_profile(claims, id_token)
    except (IdError, ValidationError) as exc:
        return _refused(str(exc))
    try:
        result = _service(request).login_id(profile, existing_only=bool(flow.get("existing_only")))
    except ValidationError:
        return _back(target, "no_account")
    response = RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})
    _start_session(request, response, result, tasks)
    response.delete_cookie(FLOW_COOKIE, path=CALLBACK_PATH)
    return response


@router.post("/backchannel-logout")
async def backchannel_logout(request: Request) -> Response:
    """Вихід з id.voronin.app (OIDC Back-Channel Logout): закрити сесії, видані з тієї сесії id.

    Запит іде від сервера id, а не з браузера: ні cookie, ні CSRF — довіра лише до підпису `logout_token`.
    """
    client = _require_id_client(request)
    form = await request.form()
    token = form.get("logout_token")
    if not isinstance(token, str) or not token:
        raise HTTPException(status_code=400, detail="немає logout_token")
    try:
        sid, subject = await run_in_threadpool(client.verify_logout_token, token)
    except IdError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await run_in_threadpool(_service(request).logout_id_session, sid, subject)
    return Response(status_code=200, headers={"Cache-Control": "no-store"})
