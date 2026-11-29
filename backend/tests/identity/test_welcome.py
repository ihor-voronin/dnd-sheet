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
from dndsheet.identity.application.welcome import (
    BUTTON,
    CAPTION_LIMIT,
    HELP,
    WEBHOOK_PATH,
    WelcomeService,
    webhook_secret,
    welcome_caption,
)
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
        self.texts: list[dict[str, Any]] = []
        self.registered: list[tuple[str, Any]] = []
        self.error = error

    def send_photo(self, chat_id: int, photo: bytes, caption: str, button: tuple[str, str] | None) -> None:
        self.sent.append({"chat_id": chat_id, "photo": photo, "caption": caption, "button": button})
        if self.error is not None:
            raise self.error

    def send_message(self, chat_id: int, text: str, button: tuple[str, str] | None) -> None:
        self.texts.append({"chat_id": chat_id, "text": text, "button": button})
        if self.error is not None:
            raise self.error

    def set_webhook(self, url: str, secret: str) -> None:
        if self.error is not None:
            raise self.error
        self.registered.append(("webhook", (url, secret)))

    def set_commands(self, commands: list[tuple[str, str]]) -> None:
        self.registered.append(("commands", commands))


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


# --- вебхук і /start ------------------------------------------------------------

SECRET = {"X-Telegram-Bot-Api-Secret-Token": webhook_secret(BOT_TOKEN)}
SITE_BUTTON = (BUTTON, "https://dnd.example.test/")


def _update(text: str, telegram_id: int = 42, chat_type: str = "private", **sender: object) -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 7,
            "date": 0,
            "chat": {"id": telegram_id, "type": chat_type},
            "from": {"id": telegram_id, "is_bot": False, "first_name": "Ігор", **sender},
            "text": text,
        },
    }


def test_webhook_needs_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "secret", bot)
    assert client.post(WEBHOOK_PATH, json=_update("/start")).status_code == 403
    wrong = {"X-Telegram-Bot-Api-Secret-Token": webhook_secret("999:OTHER")}
    assert client.post(WEBHOOK_PATH, json=_update("/start"), headers=wrong).status_code == 403
    assert bot.sent == []
    assert bot.texts == []


def test_webhook_is_off_with_the_welcome(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DNDSHEET_TELEGRAM_WELCOME", "off")
    client = _app(monkeypatch, "webhook-off")
    assert client.post(WEBHOOK_PATH, json=_update("/start"), headers=SECRET).status_code == 404


def test_start_from_a_stranger_creates_the_account_and_welcomes_once(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "start-new", bot)
    response = client.post(WEBHOOK_PATH, json=_update("/start", username="igor"), headers=SECRET)
    assert response.status_code == 200
    assert [message["chat_id"] for message in bot.sent] == [42]
    assert bot.sent[0]["button"] == SITE_BUTTON

    # Далі гравець відкриває Mini App: акаунт уже є — другого вітання немає.
    response = client.post("/api/v1/auth/telegram-webapp", json={"init_data": _init_data()})
    assert response.status_code == 200, response.text
    assert len(bot.sent) == 1


def test_start_always_answers_even_after_the_welcome(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "start-again", bot)
    _login(client)  # вітання при створенні акаунта
    client.post(WEBHOOK_PATH, json=_update("/start"), headers=SECRET)
    client.post(WEBHOOK_PATH, json=_update("/start@dndsheet_test_bot payload"), headers=SECRET)
    assert [message["chat_id"] for message in bot.sent] == [42, 42, 42]


def test_start_does_not_overwrite_the_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "start-profile", FakeBot())
    _login(client)
    client.post(WEBHOOK_PATH, json=_update("/start", first_name="Інше"), headers=SECRET)
    assert client.get("/api/v1/auth/me").json()["user"]["name"] == "Ігор"


def test_blocked_welcome_is_delivered_on_start(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot(error=BotCannotWrite("Forbidden: bot can't initiate conversation with a user"))
    client = _client(monkeypatch, "blocked-then-start", bot)
    _login(client)  # Telegram не дав написати першим
    bot.error = None  # гравець натиснув «Start»
    client.post(WEBHOOK_PATH, json=_update("/start"), headers=SECRET)
    assert len(bot.sent) == 2
    users = client.app.state.welcome.users
    user_id = client.get("/api/v1/auth/me").json()["user"]["id"]
    assert not users.claim_welcome(user_id)  # тепер позначено: автоматично більше не надішле


def test_other_messages_get_a_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "hint", bot)
    assert client.post(WEBHOOK_PATH, json=_update("привіт"), headers=SECRET).status_code == 200
    assert bot.texts == [{"chat_id": 42, "text": HELP, "button": SITE_BUTTON}]
    assert bot.sent == []


@pytest.mark.parametrize(
    "update",
    [
        {"update_id": 1},
        {"update_id": 1, "edited_message": {"text": "/start"}},
        _update("/start", chat_type="group"),
        _update("/start", is_bot=True),
        {"update_id": 1, "message": {"chat": {"type": "private"}, "from": {"id": 42}, "sticker": {}}},
    ],
)
def test_webhook_ignores_what_is_not_a_private_text(monkeypatch: pytest.MonkeyPatch, update: dict) -> None:
    bot = FakeBot()
    client = _client(monkeypatch, "ignore", bot)
    assert client.post(WEBHOOK_PATH, json=update, headers=SECRET).json() == {"ok": True}
    assert bot.sent == []
    assert bot.texts == []


def test_failed_hint_is_only_logged() -> None:
    service, _ = _service("hint-fail", FakeBot(error=RuntimeError("мережа")))
    service.help(77)  # не кидає


def test_register_sets_webhook_and_commands() -> None:
    bot = FakeBot()
    service, _ = _service("register", bot)
    assert service.register(BOT_TOKEN)
    assert bot.registered == [
        ("webhook", (f"https://dnd.example.test{WEBHOOK_PATH}", webhook_secret(BOT_TOKEN))),
        ("commands", [("start", "Привітання й кнопка листа персонажа")]),
    ]


def test_register_skips_local_and_survives_errors() -> None:
    bot = FakeBot()
    local, _ = _service("register-local", bot, site_url="http://localhost:8000")
    assert not local.register(BOT_TOKEN)
    assert bot.registered == []
    failing, _ = _service("register-fail", FakeBot(error=RuntimeError("мережа")))
    assert not failing.register(BOT_TOKEN)


def test_webhook_secret_is_stable_and_allowed_by_telegram() -> None:
    secret = webhook_secret(BOT_TOKEN)
    assert secret == webhook_secret(BOT_TOKEN)
    assert secret != webhook_secret("999:OTHER")
    assert 1 <= len(secret) <= 256
    assert all(char in "0123456789abcdef" for char in secret)


def test_bot_json_methods(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_urlopen(request: Any, timeout: float) -> _Response:  # noqa: ANN401
        calls.append(request)
        return _Response(json.dumps({"ok": True, "result": True}).encode())

    monkeypatch.setattr(telegram_bot.urllib.request, "urlopen", fake_urlopen)
    bot = TelegramBot("123:SECRET")
    bot.send_message(5, "текст", ("Відкрити", "https://dnd.example.test/"))
    bot.set_webhook("https://dnd.example.test/hook", "abc")
    bot.set_commands([("start", "Привітання")])
    assert [call.full_url.rsplit("/", 1)[1] for call in calls] == ["sendMessage", "setWebhook", "setMyCommands"]
    message, hook, commands = (json.loads(call.data) for call in calls)
    assert message["text"] == "текст"
    assert message["parse_mode"] == "HTML"
    keyboard = json.loads(message["reply_markup"])["inline_keyboard"]
    assert keyboard[0][0]["web_app"] == {"url": "https://dnd.example.test/"}
    assert hook == {"url": "https://dnd.example.test/hook", "secret_token": "abc", "allowed_updates": ["message"]}
    assert commands == {"commands": [{"command": "start", "description": "Привітання"}]}
