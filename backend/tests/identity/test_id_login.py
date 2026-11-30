"""Вхід через id.voronin.app: клієнт OIDC, хто входить (`login_id`), HTTP-потік і back-channel logout.

id.voronin.app тут — підробка (`FakeId`) зі справжнім ключем RSA: токени підписані й перевіряються
так само, як від ZITADEL, лише HTTP до id не йде в мережу.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from dndsheet.api.app import create_app
from dndsheet.characters.infrastructure.sqlite_store import SqliteStore
from dndsheet.identity.api import router as auth_router
from dndsheet.identity.application.auth import NO_ACCOUNT_ID, AuthService
from dndsheet.identity.domain.oauth import StoredToken
from dndsheet.identity.domain.user import IdProfile, TelegramProfile, id_profile
from dndsheet.identity.infrastructure.id_oidc import (
    LOGOUT_EVENT,
    IdClient,
    IdError,
    UrllibHttp,
    code_challenge,
)
from dndsheet.identity.infrastructure.sqlite_identity import SqliteIdentityStore
from dndsheet.identity.infrastructure.sqlite_oauth import SqliteOAuthStore
from dndsheet.shared.errors import ValidationError
from fastapi.testclient import TestClient
from test_auth import _signed  # той самий підпис віджета Telegram

ISSUER = "https://id.example"
CLIENT = "dnd-web-client"
REDIRECT = "http://localhost:8000/api/v1/auth/callback"
ROOT = Path(__file__).resolve().parent / "_tmp_id"
BOT_TOKEN = "123456:TEST-TOKEN"


@pytest.fixture(scope="module", autouse=True)
def _cleanup() -> Iterator[None]:
    yield
    shutil.rmtree(ROOT, ignore_errors=True)


@pytest.fixture(scope="module")
def signing_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeId:
    """id.voronin.app: discovery, JWKS і token endpoint; `claims` — що покласти в наступний id_token."""

    def __init__(self, key: rsa.RSAPrivateKey) -> None:
        self.key = key
        self.kid = "k1"
        self.nonce: str | None = None
        self.claims: dict[str, Any] = {}
        self.token_requests: list[dict[str, str]] = []
        self.jwks_fetches = 0
        self.document: dict[str, Any] = {
            "issuer": ISSUER,
            "authorization_endpoint": f"{ISSUER}/oauth/v2/authorize",
            "token_endpoint": f"{ISSUER}/oauth/v2/token",
            "jwks_uri": f"{ISSUER}/oauth/v2/keys",
            "end_session_endpoint": f"{ISSUER}/oidc/v1/end_session",
        }

    def jwk(self) -> dict[str, Any]:
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        return {**public, "kid": self.kid, "use": "sig", "alg": "RS256"}

    def get_json(self, url: str) -> dict[str, Any]:
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return self.document
        if url == self.document["jwks_uri"]:
            self.jwks_fetches += 1
            return {"keys": [self.jwk(), {"kty": "oct", "kid": "skip", "k": "c2VjcmV0"}, {"use": "enc"}]}
        raise IdError(f"невідома адреса {url}")

    def post_form(self, url: str, data: Any) -> dict[str, Any]:
        assert url == self.document["token_endpoint"]
        self.token_requests.append(dict(data))
        return {"id_token": self.id_token(**self.claims), "access_token": "opaque", "token_type": "Bearer"}

    def sign(self, claims: dict[str, Any], *, kid: str | None = None, key: Any = None) -> str:
        return jwt.encode(claims, key or self.key, algorithm="RS256", headers={"kid": kid or self.kid})

    def id_token(self, **claims: Any) -> str:
        now = int(time.time())
        body: dict[str, Any] = {
            "iss": ISSUER,
            "aud": [CLIENT, "project-1"],
            "azp": CLIENT,
            "sub": "sub-1",
            "iat": now,
            "exp": now + 300,
            "auth_time": now,
            "nonce": self.nonce,
            "sid": "sid-1",
            "given_name": "Ігор",
        }
        body.update(claims)
        return self.sign({key: value for key, value in body.items() if value is not None})

    def logout_token(self, **claims: Any) -> str:
        body: dict[str, Any] = {
            "iss": ISSUER,
            "aud": CLIENT,
            "iat": int(time.time()),
            "jti": "j1",
            "events": {LOGOUT_EVENT: {}},
            "sid": "sid-1",
            "sub": "sub-1",
        }
        body.update(claims)
        return self.sign({key: value for key, value in body.items() if value is not None})


@pytest.fixture()
def fake(signing_key: rsa.RSAPrivateKey) -> FakeId:
    return FakeId(signing_key)


@pytest.fixture()
def client_id(fake: FakeId) -> IdClient:
    return IdClient(issuer=f"{ISSUER}/", client_id=CLIENT, redirect_uri=REDIRECT, http=fake)


# --- клієнт OIDC ----------------------------------------------------------------


def test_pkce_challenge_matches_rfc_7636() -> None:
    assert (
        code_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


def test_authorize_url_carries_state_nonce_and_pkce(client_id: IdClient) -> None:
    url = client_id.authorize_url("st", "no", "verifier", prompt="login")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{ISSUER}/oauth/v2/authorize"
    query = dict(parse_qsl(parts.query))
    assert query == {
        "client_id": CLIENT,
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "scope": "openid profile",
        "state": "st",
        "nonce": "no",
        "code_challenge": code_challenge("verifier"),
        "code_challenge_method": "S256",
        "prompt": "login",
    }


def test_exchange_checks_the_id_token(client_id: IdClient, fake: FakeId) -> None:
    fake.nonce = "n1"
    claims, id_token = client_id.exchange("code-1", "verifier-1", "n1")
    assert claims["sub"] == "sub-1"
    # Сам токен — для `id_token_hint` на виході.
    assert jwt.decode(id_token, options={"verify_signature": False})["sub"] == "sub-1"
    assert fake.token_requests == [
        {
            "grant_type": "authorization_code",
            "code": "code-1",
            "redirect_uri": REDIRECT,
            "client_id": CLIENT,
            "code_verifier": "verifier-1",
        }
    ]
    # Ключі — у памʼяті: другий вхід JWKS не перечитує.
    client_id.exchange("code-2", "verifier-2", "n1")
    assert fake.jwks_fetches == 1


@pytest.mark.parametrize(
    ("claims", "nonce"),
    [
        ({}, "інший nonce"),  # відповідь на чужий вхід
        ({"nonce": None}, "n1"),  # без nonce
        ({"aud": "other-client", "azp": None}, "n1"),
        ({"aud": [CLIENT, "project-1"], "azp": "other-client"}, "n1"),
        ({"iss": "https://evil.example"}, "n1"),
        ({"exp": int(time.time()) - 3600}, "n1"),
    ],
)
def test_exchange_refuses_a_bad_id_token(
    client_id: IdClient, fake: FakeId, claims: dict[str, Any], nonce: str
) -> None:
    fake.nonce = "n1"
    fake.claims = claims
    with pytest.raises(IdError):
        client_id.exchange("code", "verifier", nonce)


def test_exchange_refuses_a_foreign_signature_and_a_missing_id_token(client_id: IdClient, fake: FakeId) -> None:
    fake.nonce = "n1"
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = fake.sign({"iss": ISSUER, "aud": CLIENT, "sub": "x", "iat": 1, "exp": 2**40, "nonce": "n1"}, key=other)
    fake.post_form = lambda url, data: {"id_token": forged}  # type: ignore[method-assign]
    with pytest.raises(IdError, match="перевірку"):
        client_id.exchange("code", "verifier", "n1")
    fake.post_form = lambda url, data: {"access_token": "x"}  # type: ignore[method-assign]
    with pytest.raises(IdError, match="id_token"):
        client_id.exchange("code", "verifier", "n1")
    fake.post_form = lambda url, data: {"id_token": "not-a-jwt"}  # type: ignore[method-assign]
    with pytest.raises(IdError, match="пошкоджений"):
        client_id.exchange("code", "verifier", "n1")


def test_new_signing_key_is_fetched_once(client_id: IdClient, fake: FakeId) -> None:
    fake.nonce = "n1"
    client_id.exchange("code", "verifier", "n1")
    fake.kid = "k2"  # id змінив ключ
    client_id.clock = lambda: time.time() + 120
    client_id.exchange("code", "verifier", "n1")
    assert fake.jwks_fetches == 2
    # Невідомий ключ частіше ніж раз на хвилину JWKS не перечитує.
    fake.claims = {"sub": "x"}
    fake.kid, signed_by = "k2", fake.sign({"iss": ISSUER, "aud": CLIENT, "sub": "x", "iat": 1, "exp": 2**40}, kid="k3")
    fake.post_form = lambda url, data: {"id_token": signed_by}  # type: ignore[method-assign]
    with pytest.raises(IdError, match="невідомим ключем"):
        client_id.exchange("code", "verifier", "n1")
    assert fake.jwks_fetches == 2


def test_discovery_must_name_the_same_issuer(fake: FakeId) -> None:
    fake.document = {**fake.document, "issuer": "https://other.example"}
    client = IdClient(issuer=ISSUER, client_id=CLIENT, redirect_uri=REDIRECT, http=fake)
    with pytest.raises(IdError, match="видавця"):
        client.authorize_url("s", "n", "v")
    fake.document = {"issuer": ISSUER}
    with pytest.raises(IdError, match="authorization_endpoint"):
        IdClient(issuer=ISSUER, client_id=CLIENT, redirect_uri=REDIRECT, http=fake).discovery()


def test_end_session_url(client_id: IdClient, fake: FakeId) -> None:
    url = client_id.end_session_url("https://dnd.example/")
    assert url == (
        f"{ISSUER}/oidc/v1/end_session?client_id={CLIENT}&post_logout_redirect_uri=https%3A%2F%2Fdnd.example%2F"
    )
    # З підказкою id закриває саме цю сесію й не показує сторінки вибору.
    hinted = client_id.end_session_url("https://dnd.example/", "header.payload.signature")
    assert hinted == f"{url}&id_token_hint=header.payload.signature"
    fake.document = {key: value for key, value in fake.document.items() if key != "end_session_endpoint"}
    other = IdClient(issuer=ISSUER, client_id=CLIENT, redirect_uri=REDIRECT, http=fake)
    assert other.end_session_url("https://dnd.example/") is None


def test_logout_token(client_id: IdClient, fake: FakeId) -> None:
    assert client_id.verify_logout_token(fake.logout_token()) == ("sid-1", "sub-1")
    assert client_id.verify_logout_token(fake.logout_token(sid=None)) == (None, "sub-1")
    for bad in (
        fake.logout_token(aud="other-client"),
        fake.logout_token(events={"other": {}}),
        fake.logout_token(nonce="n"),
        fake.logout_token(sid=None, sub=None),
        fake.logout_token(iss="https://evil.example"),
    ):
        with pytest.raises(IdError):
            client_id.verify_logout_token(bad)


# --- HTTP до id (справжній urllib на локальному сервері) -------------------------------


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 — імʼя з BaseHTTPRequestHandler
        bodies = {"/ok": (200, b'{"a": 1}'), "/list": (200, b"[1]"), "/text": (200, b"nope"), "/err": (500, b"boom")}
        status, body = bodies.get(self.path, (404, b"{}"))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        form = dict(parse_qsl(self.rfile.read(length).decode()))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"form": form, "type": self.headers.get("Content-Type")}).encode())

    def log_message(self, *args: Any) -> None:
        return


def test_urllib_http() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    http = UrllibHttp()
    try:
        assert http.get_json(f"{base}/ok") == {"a": 1}
        assert http.post_form(f"{base}/token", {"code": "c"}) == {
            "form": {"code": "c"},
            "type": "application/x-www-form-urlencoded",
        }
        for path, message in (("/list", "обʼєкт"), ("/text", "не JSON"), ("/err", "500")):
            with pytest.raises(IdError, match=message):
                http.get_json(f"{base}{path}")
    finally:
        server.shutdown()
        server.server_close()
    with pytest.raises(IdError, match="недоступний"):
        http.get_json(f"{base}/ok")


# --- профіль із claim'ів -----------------------------------------------------------


def test_profile_from_claims() -> None:
    profile = id_profile(
        {
            "sub": "s1",
            "sid": "sid",
            "given_name": "Ігор",
            "family_name": "В.",
            "preferred_username": "ih",
            "picture": "https://p",
            "telegram_id": "5000000001",
            "merged_subs": ["old-1", "s1", 7, "old-1", "old-2", ""],
        }
    )
    assert profile == IdProfile(
        subject="s1",
        telegram_id=5_000_000_001,
        first_name="Ігор",
        last_name="В.",
        username="ih",
        photo_url="https://p",
        merged_subs=("old-1", "old-2"),
        sid="sid",
    )
    bare = id_profile({"sub": "s2", "telegram_id": "abc", "merged_subs": "old", "sid": 5})
    assert (bare.telegram_id, bare.merged_subs, bare.sid, bare.first_name) == (None, (), None, "")
    assert id_profile({"sub": "s3", "telegram_id": True}).telegram_id is None
    assert id_profile({"sub": "s3", "telegram_id": 42}).telegram_id == 42
    assert id_profile({"sub": "s3", "telegram_id": "-5"}).telegram_id is None
    assert id_profile({"sub": "s4"}, "raw.id.token").id_token == "raw.id.token"
    assert id_profile({"sub": "s4"}, "").id_token is None
    with pytest.raises(ValidationError):
        id_profile({"given_name": "без sub"})


# --- хто входить: AuthService.login_id ----------------------------------------------


class World:
    """Сховища SQLite в одному файлі, як у застосунку, і прямий доступ до таблиць для перевірок."""

    def __init__(self, path: Path) -> None:
        self.path = path
        SqliteStore(path)
        SqliteOAuthStore(path)
        self.identity = SqliteIdentityStore(path)
        self.auth = AuthService(users=self.identity, sessions=self.identity)

    def legacy(self, telegram_id: int, name: str = "Старий") -> str:
        user, _ = self.identity.upsert_telegram(TelegramProfile(telegram_id, name, "", "", ""))
        return user.id

    def character(self, character_id: str, owner: str) -> None:
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT INTO characters (id, owner_id, version, record) VALUES (?, ?, 1, '{}')", (character_id, owner)
            )

    def owner(self, character_id: str) -> str | None:
        with sqlite3.connect(self.path) as connection:
            row = connection.execute("SELECT owner_id FROM characters WHERE id = ?", (character_id,)).fetchone()
        return row[0]


@pytest.fixture()
def world(request: pytest.FixtureRequest) -> Iterator[World]:
    folder = ROOT / request.node.name.replace("[", "_").replace("]", "")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    yield World(folder / "db.sqlite3")
    shutil.rmtree(folder, ignore_errors=True)


def _profile(subject: str = "sub-1", telegram_id: int | None = None, **extra: Any) -> IdProfile:
    return IdProfile(subject=subject, telegram_id=telegram_id, **{"first_name": "Ігор", **extra})


def test_new_player_gets_a_new_user(world: World) -> None:
    result = world.auth.login_id(_profile(sid="sid-1"))
    assert result.created
    assert (result.user.subject, result.user.telegram_id, result.user.first_name) == ("sub-1", None, "Ігор")
    assert world.auth.current(result.token) == result.user
    again = world.auth.login_id(_profile(first_name="Інше"))
    assert (again.user.id, again.created, again.user.first_name) == (result.user.id, False, "Інше")


def test_first_id_sign_in_of_a_telegram_player_links_the_old_user(world: World) -> None:
    old = world.legacy(42)
    world.character("c1", old)
    result = world.auth.login_id(_profile(telegram_id=42))
    assert (result.user.id, result.user.subject, result.created) == (old, "sub-1", False)
    assert world.owner("c1") == old
    # Далі — за subject, навіть якщо Telegram у id відвʼязали: тоді Telegram на сайті вимкнено.
    later = world.auth.login_id(_profile())
    assert (later.user.id, later.user.telegram_id, later.user.has_telegram) == (old, None, False)


def test_google_only_player_gets_an_empty_user_then_telegram_merges_the_old_one(world: World) -> None:
    """Review Focus 1: вхід лише з Google — порожній гравець; Telegram прив'язали в id — злиття."""
    old = world.legacy(42)
    world.character("c1", old)
    world.identity.create(old, "old-session", expires_at=time.time() + 1000)
    fresh = world.auth.login_id(_profile())
    assert fresh.created and fresh.user.id != old
    assert not fresh.user.has_telegram
    assert world.owner("c1") == old

    linked = world.auth.login_id(_profile(telegram_id=42))
    assert linked.user.id == fresh.user.id
    assert linked.user.telegram_id == 42
    assert world.owner("c1") == fresh.user.id
    assert world.identity.get(old) is None
    assert world.auth.current("old-session") is None


def test_subject_user_and_legacy_user_merge_in_one_transaction(world: World) -> None:
    """Review Focus 2: персонажі, чернетки й токени MCP старого переходять до гравця за subject."""
    current = world.auth.login_id(_profile()).user
    old = world.legacy(42)
    world.character("c1", old)
    world.character("c2", current.id)
    oauth = SqliteOAuthStore(world.path)
    oauth.save_token("tok", StoredToken("refresh", "f", old, "claude", ("characters",), "res", 10_000.0), now=1.0)
    result = world.auth.login_id(_profile(telegram_id=42))
    assert result.user.id == current.id
    assert (world.owner("c1"), world.owner("c2")) == (current.id, current.id)
    assert oauth.token("tok").user_id == current.id
    assert world.identity.get(old) is None
    assert world.identity.count() == 1


def test_merged_subs_merge_into_the_current_user(world: World) -> None:
    old = world.auth.login_id(_profile("sub-old")).user
    world.character("c1", old.id)
    current = world.auth.login_id(_profile("sub-new")).user
    result = world.auth.login_id(_profile("sub-new", merged_subs=("sub-old", "sub-unknown")))
    assert result.user.id == current.id
    assert world.owner("c1") == current.id
    assert world.identity.by_subject("sub-old") is None


def test_merged_subs_without_a_current_user_take_the_new_subject(world: World) -> None:
    """Review Focus 3: старий рядок просто бере новий subject, нічого не копіюється."""
    first = world.auth.login_id(_profile("sub-a")).user
    second = world.auth.login_id(_profile("sub-b")).user
    world.character("c1", first.id)
    world.character("c2", second.id)
    result = world.auth.login_id(_profile("sub-new", merged_subs=("sub-a", "sub-b")))
    assert (result.user.id, result.user.subject, result.created) == (first.id, "sub-new", False)
    assert (world.owner("c1"), world.owner("c2")) == (first.id, first.id)
    assert world.identity.get(second.id) is None
    assert world.identity.count() == 1


def test_legacy_user_found_through_merged_subs_is_not_merged_twice(world: World) -> None:
    old = world.legacy(42)
    world.auth.login_id(_profile("sub-old", telegram_id=42))  # старий гравець уже звʼязаний із sub-old
    result = world.auth.login_id(_profile("sub-new", telegram_id=42, merged_subs=("sub-old",)))
    assert (result.user.id, result.user.telegram_id) == (old, 42)
    assert world.identity.count() == 1


def test_telegram_of_another_id_account_moves_to_the_new_one(world: World) -> None:
    other = world.auth.login_id(_profile("sub-other", telegram_id=42)).user
    result = world.auth.login_id(_profile("sub-mine", telegram_id=42))
    assert result.created and result.user.id != other.id
    assert result.user.telegram_id == 42
    assert world.identity.get(other.id).telegram_id is None


def test_apps_do_not_create_players(world: World) -> None:
    """Review Focus 4: екран дозволу MCP — нікого не знайдено, нікого не створено."""
    with pytest.raises(ValidationError) as caught:
        world.auth.login_id(_profile(), existing_only=True)
    assert str(caught.value) == NO_ACCOUNT_ID
    assert world.identity.count() == 0
    # Старого гравця сайту екран дозволу знаходить і звʼязує.
    old = world.legacy(42)
    assert world.auth.login_id(_profile(telegram_id=42), existing_only=True).user.id == old


def test_logout_from_id_ends_sessions(world: World) -> None:
    first = world.auth.login_id(_profile(sid="sid-a"))
    second = world.auth.login_id(_profile(sid="sid-b"))
    assert world.auth.logout_id_session("sid-a", "sub-1") == 1
    assert world.auth.current(first.token) is None
    assert world.auth.current(second.token) is not None
    assert world.auth.logout_id_session(None, "sub-unknown") == 0
    assert world.auth.logout_id_session(None, None) == 0
    assert world.auth.logout_id_session(None, "sub-1") == 1
    assert world.auth.current(second.token) is None


# --- HTTP ----------------------------------------------------------------------------


def _app(monkeypatch: pytest.MonkeyPatch, name: str, fake: FakeId | None, **env: str) -> TestClient:
    data = ROOT / name
    shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True)
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(data))
    monkeypatch.setenv("DNDSHEET_AUTH", "on")
    monkeypatch.setenv("DNDSHEET_TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    monkeypatch.setenv("DNDSHEET_TELEGRAM_BOT", "dndsheet_test_bot")
    monkeypatch.setenv("DNDSHEET_DEV_LOGIN", "")
    monkeypatch.delenv("DNDSHEET_OWNER_TELEGRAM_ID", raising=False)
    monkeypatch.delenv("DNDSHEET_PUBLIC_URL", raising=False)
    monkeypatch.setenv("DNDSHEET_LOGIN", "id")
    monkeypatch.setenv("DNDSHEET_ID_ISSUER", ISSUER)
    monkeypatch.setenv("DNDSHEET_ID_CLIENT_ID", CLIENT)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    client = TestClient(create_app())
    if fake is not None and client.app.state.id_client is not None:
        client.app.state.id_client.http = fake
    return client


def _start(client: TestClient, fake: FakeId, **params: str) -> str:
    response = client.get("/api/v1/auth/login", params=params, follow_redirects=False)
    assert response.status_code == 303, response.text
    query = dict(parse_qsl(urlsplit(response.headers["location"]).query))
    fake.nonce = query["nonce"]
    cookie = response.headers["set-cookie"]
    assert "dndsheet_login=" in cookie and "HttpOnly" in cookie and "Path=/api/v1/auth/callback" in cookie
    return query["state"]


def _finish(client: TestClient, state: str, **params: str) -> Any:
    return client.get("/api/v1/auth/callback", params={"code": "c", "state": state, **params}, follow_redirects=False)


def test_config_says_id_only_when_the_variable_and_the_client_say_so(
    monkeypatch: pytest.MonkeyPatch, fake: FakeId
) -> None:
    on = _app(monkeypatch, "cfg-on", fake).get("/api/v1/auth/config").json()
    assert (on["login"], on["id_account_url"]) == ("id", f"{ISSUER}/account")
    no_client = _app(monkeypatch, "cfg-no-client", fake, DNDSHEET_ID_CLIENT_ID="")
    assert no_client.get("/api/v1/auth/config").json()["login"] == "telegram"
    for path in ("/api/v1/auth/login", "/api/v1/auth/callback"):
        assert no_client.get(path, follow_redirects=False).status_code == 404
    assert no_client.post("/api/v1/auth/backchannel-logout", data={"logout_token": "x"}).status_code == 404
    # Telegram на сайті, але клієнт id задано: вхід через id працює за прямою адресою (перевірка до перемикання).
    telegram = _app(monkeypatch, "cfg-telegram", fake, DNDSHEET_LOGIN="telegram")
    config = telegram.get("/api/v1/auth/config").json()
    assert (config["login"], config["id_account_url"]) == ("telegram", None)
    assert telegram.get("/api/v1/auth/login", follow_redirects=False).status_code == 303
    assert telegram.post("/api/v1/auth/logout").json() == {"user": None}


def test_sign_in_through_id(monkeypatch: pytest.MonkeyPatch, fake: FakeId) -> None:
    client = _app(monkeypatch, "signin", fake)
    state = _start(client, fake, next="/#/character/abc")
    response = _finish(client, state)
    assert response.status_code == 303
    assert response.headers["location"] == "/#/character/abc"
    assert "dndsheet_session=" in response.headers["set-cookie"]
    me = client.get("/api/v1/auth/me").json()["user"]
    assert (me["name"], me["telegram"]) == ("Ігор", False)
    # Код одноразовий: cookie входу знято, повтор того самого повернення — відмова.
    assert _finish(client, state).status_code == 401

    logout = client.post("/api/v1/auth/logout").json()
    assert logout["user"] is None
    assert logout["end_session"].startswith(f"{ISSUER}/oidc/v1/end_session?client_id={CLIENT}")
    # id_token цього входу — підказка: id виходить одразу, без сторінки вибору сесії.
    hint = dict(parse_qsl(urlsplit(logout["end_session"]).query))["id_token_hint"]
    assert jwt.decode(hint, options={"verify_signature": False})["sid"] == "sid-1"
    assert client.get("/api/v1/auth/me").json() == {"user": None}


def test_telegram_player_keeps_the_same_user(monkeypatch: pytest.MonkeyPatch, fake: FakeId) -> None:
    client = _app(monkeypatch, "same-user", fake)
    widget = {"id": 42, "first_name": "Ігор", "auth_date": int(time.time())}
    old = client.post("/api/v1/auth/telegram", json=_signed(widget)).json()["user"]["id"]
    # Сесія віджета не має id_token: вихід з id — як раніше, без підказки.
    assert "id_token_hint" not in client.post("/api/v1/auth/logout").json()["end_session"]
    fake.claims = {"telegram_id": "42"}
    state = _start(client, fake)
    assert _finish(client, state).status_code == 303
    me = client.get("/api/v1/auth/me").json()["user"]
    assert (me["id"], me["telegram"]) == (old, True)


def test_forged_or_replayed_callback_gives_no_session(monkeypatch: pytest.MonkeyPatch, fake: FakeId) -> None:
    """Review Focus 5: чужий state, чужий nonce, підроблене й застаріле cookie — без сесії."""
    client = _app(monkeypatch, "forged", fake)
    state = _start(client, fake)
    assert _finish(client, "other-state").status_code == 401
    assert client.get("/api/v1/auth/me").json() == {"user": None}

    state = _start(client, fake)
    fake.nonce = "чужий nonce"
    refused = _finish(client, state)
    assert refused.status_code == 401 and "nonce" in refused.text
    assert client.get("/api/v1/auth/me").json() == {"user": None}

    state = _start(client, fake)
    assert client.get("/api/v1/auth/callback", params={"state": state}, follow_redirects=False).status_code == 401

    fresh = TestClient(client.app)  # інший браузер: cookie входу немає
    assert _finish(fresh, state).status_code == 401
    fresh.cookies.set("dndsheet_login", "eyJ9.forged", path="/api/v1/auth/callback")
    assert _finish(fresh, state).status_code == 401

    holder = SimpleNamespace(app=client.app)
    stale = auth_router._sign(holder, {"state": "s", "nonce": "n", "verifier": "v", "next": "/", "at": 1.0})  # noqa: SLF001
    fresh.cookies.set("dndsheet_login", stale, path="/api/v1/auth/callback")
    assert _finish(fresh, "s").status_code == 401
    assert fresh.get("/api/v1/auth/me").json() == {"user": None}


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("https://evil.example/", "/"),
        ("//evil.example/", "/"),
        ("/\\evil.example", "/"),
        ("javascript:alert(1)", "/"),
        ("/ok\n", "/ok"),
        ("/a\tb", "/"),
        ("/?x=1#/oauth/r1", "/?x=1#/oauth/r1"),
        ("", "/"),
    ],
)
def test_next_is_only_a_local_path(monkeypatch: pytest.MonkeyPatch, fake: FakeId, target: str, expected: str) -> None:
    client = _app(monkeypatch, "next", fake)
    state = _start(client, fake, next=target)
    assert _finish(client, state).headers["location"] == expected


def test_consent_through_id_does_not_create_a_player(monkeypatch: pytest.MonkeyPatch, fake: FakeId) -> None:
    client = _app(monkeypatch, "consent", fake)
    state = _start(client, fake, next="/#/oauth/r1", existing_only="1")
    response = _finish(client, state)
    assert response.status_code == 303
    assert response.headers["location"] == "/?login_error=no_account#/oauth/r1"
    assert client.get("/api/v1/auth/me").json() == {"user": None}
    assert client.app.state.storage.identity.count() == 0


def test_cancelled_sign_in_goes_back(monkeypatch: pytest.MonkeyPatch, fake: FakeId) -> None:
    client = _app(monkeypatch, "cancel", fake)
    state = _start(client, fake, next="/?login_error=old#/kb")
    response = _finish(client, state, error="access_denied")
    assert response.headers["location"] == "/?login_error=cancelled#/kb"
    assert client.get("/api/v1/auth/me").json() == {"user": None}


def test_id_unavailable_on_login(monkeypatch: pytest.MonkeyPatch, fake: FakeId) -> None:
    client = _app(monkeypatch, "down", fake)
    fake.document = {"issuer": ISSUER}  # discovery без адрес
    client.app.state.id_client._discovery = None  # noqa: SLF001
    assert client.get("/api/v1/auth/login", follow_redirects=False).status_code == 503
    # Вихід із сайту працює й без id: просто без переходу на вихід з id.
    assert client.post("/api/v1/auth/logout").json() == {"user": None}


def test_backchannel_logout_ends_exactly_that_session(monkeypatch: pytest.MonkeyPatch, fake: FakeId) -> None:
    first = _app(monkeypatch, "backchannel", fake)
    second = TestClient(first.app)
    fake.claims = {"sid": "sid-a"}
    assert _finish(first, _start(first, fake)).status_code == 303
    fake.claims = {"sid": "sid-b"}
    assert _finish(second, _start(second, fake)).status_code == 303

    endpoint = "/api/v1/auth/backchannel-logout"
    assert first.post(endpoint, data={"logout_token": fake.logout_token(sid="sid-a")}).status_code == 200
    assert first.get("/api/v1/auth/me").json() == {"user": None}
    assert second.get("/api/v1/auth/me").json()["user"] is not None

    # Чужий адресат, підробка, нічого — 400, сесії лишаються.
    assert second.post(endpoint, data={"logout_token": fake.logout_token(sid="sid-b", aud="other")}).status_code == 400
    assert second.post(endpoint, data={"logout_token": "forged"}).status_code == 400
    assert second.post(endpoint, data={}).status_code == 400
    assert second.get("/api/v1/auth/me").json()["user"] is not None

    # Без sid — усі сесії акаунта.
    assert second.post(endpoint, data={"logout_token": fake.logout_token(sid=None)}).status_code == 200
    assert second.get("/api/v1/auth/me").json() == {"user": None}
