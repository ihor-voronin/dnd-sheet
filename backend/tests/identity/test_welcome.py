"""Вітання від бота новому гравцеві: один раз, лише при створенні акаунта, і вхід від нього не залежить.

До Telegram ніхто не ходить: бот підмінено фальшивим, а HTTP-клієнт перевірено на підробленому `urlopen`.
"""

from __future__ import annotations

import io
import json
import shutil
import urllib.error
from pathlib import Path
from typing import Any

import pytest
from dndsheet.api.app import create_app
from dndsheet.identity.application.welcome import CAPTION_LIMIT, WelcomeService, welcome_caption
from dndsheet.identity.domain.ports import BotCannotWrite
from dndsheet.identity.domain.user import TelegramProfile, User
from dndsheet.identity.infrastructure import telegram_bot
from dndsheet.identity.infrastructure.sqlite_identity import SqliteIdentityStore
from dndsheet.identity.infrastructure.telegram_bot import BotError, TelegramBot, welcome_photo
from fastapi.testclient import TestClient
from test_auth import BOT_TOKEN, _fields, _init_data, _signed

ROOT = Path(__file__).resolve().parent / "_tmp_welcome"


@pytest.fixture(scope="module", autouse=True)
def _cleanup() -> None:
    yield
    shutil.rmtree(ROOT, ignore_errors=True)


class FakeBot:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[dict[str, Any]] = []
        self.error = error

    def send_photo(self, chat_id: int, photo: bytes, caption: str, button: tuple[str, str] | None) -> None:
        self.sent.append({"chat_id": chat_id, "photo": photo, "caption": caption, "button": button})
        if self.error is not None:
            raise self.error


def _app(monkeypatch: pytest.MonkeyPatch, name: str, **env: str) -> TestClient:
    """Як у test_auth, але дані — у власному тимчасовому каталозі цього модуля."""
    data = ROOT / name
    shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True)
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(data))
    monkeypatch.setenv("DNDSHEET_AUTH", "on")
    monkeypatch.setenv("DNDSHEET_TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    monkeypatch.setenv("DNDSHEET_TELEGRAM_BOT", "dndsheet_test_bot")
    monkeypatch.setenv("DNDSHEET_DEV_LOGIN", "1")
    monkeypatch.delenv("DNDSHEET_OWNER_TELEGRAM_ID", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return TestClient(create_app())


def _client(monkeypatch: pytest.MonkeyPatch, name: str, bot: FakeBot) -> TestClient:
    monkeypatch.setenv("DNDSHEET_TELEGRAM_WELCOME", "on")
    monkeypatch.setenv("DNDSHEET_PUBLIC_URL", "https://dnd.example.test")
    client = _app(monkeypatch, name)
    welcome = client.app.state.welcome
    assert isinstance(welcome, WelcomeService)
    welcome.bot = bot
    return client


def _login(client: TestClient, telegram_id: int = 42) -> None:
    response = client.post("/api/v1/auth/telegram", json=_signed(_fields(telegram_id)))
    assert response.status_code == 200, response.text


# --- через HTTP ----------------------------------------------------------------


def test_new_user_gets_one_welcome(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "new", bot)
    _login(client)
    assert len(bot.sent) == 1
    message = bot.sent[0]
    assert message["chat_id"] == 42
    assert message["photo"][:8] == b"\x89PNG\r\n\x1a\n"
    assert "Telegram" in message["caption"]
    assert message["button"] == ("🎲 Відкрити лист персонажа", "https://dnd.example.test/")

    _login(client)  # той самий гравець удруге — уже не новий
    assert len(bot.sent) == 1


def test_mini_app_signup_is_welcomed_too(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "webapp", bot)
    response = client.post("/api/v1/auth/telegram-webapp", json={"init_data": _init_data()})
    assert response.status_code == 200, response.text
    assert [message["chat_id"] for message in bot.sent] == [42]


def test_existing_user_gets_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "existing", FakeBot())
    _login(client)
    bot = FakeBot()
    client.app.state.welcome.bot = bot
    _login(client)
    assert bot.sent == []


def test_failed_send_does_not_break_login(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot(error=RuntimeError("мережа впала"))
    client = _client(monkeypatch, "failure", bot)
    response = client.post("/api/v1/auth/telegram", json=_signed(_fields()))
    assert response.status_code == 200
    assert client.get("/api/v1/auth/me").json()["user"]["name"] == "Ігор"
    assert len(bot.sent) == 1


def test_dev_login_is_not_welcomed(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "dev", bot)
    assert client.post("/api/v1/auth/dev", json={"name": "Тестовий"}).status_code == 200
    assert bot.sent == []


def test_no_welcome_without_token_or_when_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DNDSHEET_TELEGRAM_WELCOME", "on")
    assert _app(monkeypatch, "no-token", DNDSHEET_TELEGRAM_BOT_TOKEN="").app.state.welcome is None
    monkeypatch.setenv("DNDSHEET_TELEGRAM_WELCOME", "off")
    assert _app(monkeypatch, "off").app.state.welcome is None


# --- сервіс -------------------------------------------------------------------


def _service(name: str, bot: FakeBot, site_url: str = "https://dnd.example.test") -> tuple[WelcomeService, User]:
    folder = ROOT / name
    shutil.rmtree(folder, ignore_errors=True)
    store = SqliteIdentityStore(folder / "db.sqlite3")
    user, _ = store.upsert_telegram(
        TelegramProfile(telegram_id=77, first_name="Гравець", last_name="", username="", photo_url="")
    )
    return WelcomeService(users=store, bot=bot, photo=b"png", site_url=site_url), user


def test_welcome_is_sent_once_per_user() -> None:
    bot = FakeBot()
    service, user = _service("once", bot)
    assert service.welcome(user)
    assert not service.welcome(user)
    assert len(bot.sent) == 1


def test_failed_welcome_releases_the_flag() -> None:
    bot = FakeBot(error=BotCannotWrite("Forbidden: bot can't initiate conversation with a user"))
    service, user = _service("blocked", bot)
    assert not service.welcome(user)
    assert service.users.claim_welcome(user.id)  # позначку знято — вітання не отримав


def test_no_button_without_https() -> None:
    bot = FakeBot()
    service, user = _service("http", bot, site_url="http://localhost:8000")
    service.welcome(user)
    assert bot.sent[0]["button"] is None
    assert 'href="http://localhost:8000"' in bot.sent[0]["caption"]


def test_caption_fits_telegram_limit() -> None:
    caption = welcome_caption("https://dnd.voronin.app")
    visible = caption
    for tag in ("<b>", "</b>", "</a>"):
        visible = visible.replace(tag, "")
    visible = visible.replace('<a href="https://dnd.voronin.app">', "").replace("&amp;", "&")
    assert len(visible) <= CAPTION_LIMIT


def test_old_sqlite_database_gets_the_column() -> None:
    import sqlite3

    folder = ROOT / "old"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    path = folder / "db.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE users (id TEXT PRIMARY KEY, telegram_id INTEGER NOT NULL UNIQUE)")
        connection.execute("INSERT INTO users VALUES ('u1', 5)")
    connection.close()
    store = SqliteIdentityStore(path)
    assert store.claim_welcome("u1")
    assert not store.claim_welcome("u1")


# --- HTTP-клієнт бота -----------------------------------------------------------


class _Response(io.BytesIO):
    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def test_bot_uploads_once_then_reuses_file_id(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_urlopen(request: Any, timeout: float) -> _Response:  # noqa: ANN401
        calls.append(request)
        result = {"photo": [{"file_id": "small"}, {"file_id": "big"}]}
        return _Response(json.dumps({"ok": True, "result": result}).encode())

    monkeypatch.setattr(telegram_bot.urllib.request, "urlopen", fake_urlopen)
    bot = TelegramBot("123:SECRET")
    bot.send_photo(5, b"PNGDATA", "<b>привіт</b>", ("Відкрити", "https://dnd.example.test/"))
    bot.send_photo(6, b"PNGDATA", "ще раз", None)

    first, second = calls
    assert first.full_url == "https://api.telegram.org/bot123:SECRET/sendPhoto"
    assert first.get_header("Content-type").startswith("multipart/form-data; boundary=")
    assert b"PNGDATA" in first.data
    assert '"web_app": {"url": "https://dnd.example.test/"}'.encode() in first.data
    assert second.get_header("Content-type") == "application/json"
    sent = json.loads(second.data)
    assert sent["photo"] == "big"
    assert sent["chat_id"] == "6"
    assert "reply_markup" not in sent


def _http_error(code: int, description: str) -> urllib.error.HTTPError:
    body = io.BytesIO(json.dumps({"ok": False, "error_code": code, "description": description}).encode())
    return urllib.error.HTTPError("https://api.telegram.org/bot123:SECRET/sendPhoto", code, "x", {}, body)  # type: ignore[arg-type]


def test_bot_errors_hide_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(request: Any, timeout: float) -> _Response:  # noqa: ANN401
        raise _http_error(403, "Forbidden: bot can't initiate conversation with a user")

    monkeypatch.setattr(telegram_bot.urllib.request, "urlopen", forbidden)
    with pytest.raises(BotCannotWrite, match="initiate") as blocked:
        TelegramBot("123:SECRET").send_photo(5, b"x", "x", None)
    assert "SECRET" not in str(blocked.value)

    def bad_request(request: Any, timeout: float) -> _Response:  # noqa: ANN401
        raise _http_error(400, "Bad Request: chat not found")

    monkeypatch.setattr(telegram_bot.urllib.request, "urlopen", bad_request)
    with pytest.raises(BotError, match="chat not found") as failed:
        TelegramBot("123:SECRET").send_photo(5, b"x", "x", None)
    assert "SECRET" not in str(failed.value)

    def offline(request: Any, timeout: float) -> _Response:  # noqa: ANN401
        raise urllib.error.URLError("https://api.telegram.org/bot123:SECRET unreachable")

    monkeypatch.setattr(telegram_bot.urllib.request, "urlopen", offline)
    with pytest.raises(BotError) as down:
        TelegramBot("123:SECRET").send_photo(5, b"x", "x", None)
    assert "SECRET" not in str(down.value)


def test_welcome_photo_ships_with_the_package() -> None:
    photo = welcome_photo()
    assert photo[:8] == b"\x89PNG\r\n\x1a\n"
