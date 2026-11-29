"""Вебхук бота: Telegram надсилає сюди повідомлення, які гравці пишуть ботові.

Справжність запиту — заголовок `X-Telegram-Bot-Api-Secret-Token`: секрет, який сервер сам
передав Telegram у `setWebhook` (виведений із токена бота, `welcome.webhook_secret`). Без
нього — 403, і нічого не відбувається.

Відповідаємо лише в особистому чаті з людиною: `/start` — вітання (і акаунт, якщо його ще
немає), будь-який інший текст — підказка з кнопкою. Відповідь іде вже після HTTP-відповіді
Telegram: він чекає на неї недовго й повторює запит, якщо не отримав 200.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Request

from dndsheet.identity.application.welcome import WelcomeService, webhook_secret
from dndsheet.identity.domain.user import TelegramProfile

router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"])


def _command(text: str) -> str:
    """`/start@Bot payload` → `/start`."""
    first = text.split(maxsplit=1)[0] if text.strip() else ""
    return first.split("@", 1)[0].casefold()


@router.post("/webhook")
def webhook(
    request: Request, tasks: BackgroundTasks, update: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, bool]:
    welcome: WelcomeService | None = getattr(request.app.state, "welcome", None)
    if welcome is None:
        raise HTTPException(status_code=404, detail="бот вимкнений")
    expected = webhook_secret(request.app.state.auth.bot_token)
    received = request.headers.get("x-telegram-bot-api-secret-token", "")
    if not hmac.compare_digest(received.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=403, detail="невірний секрет")

    message = update.get("message")
    if not isinstance(message, dict):
        return {"ok": True}
    chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    text = message.get("text")
    sender_id = sender.get("id")
    if (
        chat.get("type") != "private"
        or sender.get("is_bot")
        or not isinstance(sender_id, int)
        or sender_id <= 0
        or not isinstance(text, str)
    ):
        return {"ok": True}

    if _command(text) == "/start":
        profile = TelegramProfile(
            telegram_id=sender_id,
            first_name=str(sender.get("first_name") or "")[:128],
            last_name=str(sender.get("last_name") or "")[:128],
            username=str(sender.get("username") or "")[:64],
            photo_url="",
        )
        tasks.add_task(welcome.start, profile)
    else:
        tasks.add_task(welcome.help, sender_id)
    return {"ok": True}
