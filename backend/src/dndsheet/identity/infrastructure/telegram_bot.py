"""Bot API через `urllib`: повідомлення гравцеві, вебхук, меню команд (без бібліотек бота).

Картинку Telegram зберігає в себе: після першого надсилання відповідь дає її `file_id`, і далі
шлемо лише його, а не 200 КБ файлу на кожного нового гравця (кеш — у памʼяті процесу).

Токен бота — частина адреси запиту, тож у повідомлення про помилки потрапляє лише опис від
Telegram, а не адреса чи виняток `urllib` цілком.
"""

from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dndsheet.identity.domain.ports import BotCannotWrite

API = "https://api.telegram.org"
TIMEOUT = 15.0


class BotError(Exception):
    """Telegram не прийняв запит (або до нього не достукатися)."""


def _multipart(fields: dict[str, str], file_field: str, file_name: str, data: bytes) -> tuple[bytes, str]:
    """Тіло `multipart/form-data`: текстові поля й один файл."""
    boundary = f"----dndsheet{secrets.token_hex(12)}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    chunks.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{file_name}"\r\n'
        "Content-Type: image/png\r\n\r\n".encode("utf-8")
    )
    chunks.append(data)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


@dataclass(slots=True)
class TelegramBot:
    """Реалізує `WelcomeBot`."""

    token: str
    api: str = API
    _photo_id: str | None = field(default=None, init=False)

    def send_photo(self, chat_id: int, photo: bytes, caption: str, button: tuple[str, str] | None) -> None:
        fields = {"chat_id": str(chat_id), "caption": caption, "parse_mode": "HTML", **_keyboard(button)}
        if self._photo_id:
            body = json.dumps({**fields, "photo": self._photo_id}, ensure_ascii=False).encode("utf-8")
            result = self._call("sendPhoto", body, "application/json")
        else:
            body, content_type = _multipart(fields, "photo", "welcome.png", photo)
            result = self._call("sendPhoto", body, content_type)
        sizes = result.get("photo") if isinstance(result, dict) else None
        if isinstance(sizes, list) and sizes:
            self._photo_id = str(sizes[-1].get("file_id") or "") or None

    def send_message(self, chat_id: int, text: str, button: tuple[str, str] | None) -> None:
        self._json("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML", **_keyboard(button)})

    def set_webhook(self, url: str, secret: str) -> None:
        self._json("setWebhook", {"url": url, "secret_token": secret, "allowed_updates": ["message"]})

    def set_commands(self, commands: list[tuple[str, str]]) -> None:
        listed = [{"command": command, "description": description} for command, description in commands]
        self._json("setMyCommands", {"commands": listed})

    def _json(self, method: str, payload: dict[str, Any]) -> Any:  # noqa: ANN401 — довільний JSON
        return self._call(method, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json")

    def _call(self, method: str, body: bytes, content_type: str) -> Any:  # noqa: ANN401 — довільний JSON
        request = urllib.request.Request(
            f"{self.api}/bot{self.token}/{method}",
            data=body,
            headers={"Content-Type": content_type, "User-Agent": "dndsheet-bot"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 — адреса наша, https
                answer = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            answer = _error_body(exc)
            description = str(answer.get("description") or f"HTTP {exc.code}")
            if exc.code == 403:
                raise BotCannotWrite(description) from None
            raise BotError(f"{method}: {description}") from None
        except (OSError, ValueError) as exc:
            raise BotError(f"{method}: {type(exc).__name__}") from None
        if not answer.get("ok"):
            raise BotError(f"{method}: {answer.get('description') or 'ok=false'}")
        return answer.get("result")


def _keyboard(button: tuple[str, str] | None) -> dict[str, str]:
    """Кнопка під повідомленням, що відкриває Mini App (`reply_markup` — рядок JSON)."""
    if button is None:
        return {}
    text, url = button
    markup = {"inline_keyboard": [[{"text": text, "web_app": {"url": url}}]]}
    return {"reply_markup": json.dumps(markup, ensure_ascii=False)}


def _error_body(exc: urllib.error.HTTPError) -> dict[str, Any]:
    try:
        parsed = json.loads(exc.read())
    except (OSError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def welcome_photo() -> bytes:
    """Картинка вітання (`scripts/make_telegram_welcome.py`), що лежить поруч із цим модулем."""
    return (Path(__file__).resolve().parent / "telegram-welcome.png").read_bytes()
