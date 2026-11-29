"""Порти контексту identity: де лежать користувачі й сесії."""

from __future__ import annotations

from typing import Protocol

from dndsheet.identity.domain.user import TelegramProfile, User


class UserStore(Protocol):
    def upsert_telegram(self, profile: TelegramProfile) -> tuple[User, bool]:
        """Знайти чи створити користувача за telegram_id; `True` — щойно створений."""

    def get(self, user_id: str) -> User | None:
        """Користувач за id."""

    def count(self) -> int:
        """Скільки користувачів зареєстровано."""

    def exists_telegram(self, telegram_id: int) -> bool:
        """Чи входив уже цей акаунт Telegram на сайт."""

    def claim_welcome(self, user_id: str) -> bool:
        """Позначити вітання від бота (`welcomed_at`); `True` — лише першому, хто позначив."""

    def release_welcome(self, user_id: str) -> None:
        """Зняти позначку: вітання не дійшло."""


class BotCannotWrite(Exception):
    """Telegram не дає ботові писати першим: гравець не натискав «Start» чи заблокував бота."""


class WelcomeBot(Protocol):
    def send_photo(self, chat_id: int, photo: bytes, caption: str, button: tuple[str, str] | None) -> None:
        """Надіслати картинку з підписом (HTML) і кнопкою Mini App (текст, адреса); помилка — виняток."""


class SessionStore(Protocol):
    def create(self, user_id: str, token_hash: str, expires_at: float) -> None:
        """Записати сесію (зберігається лише хеш токена)."""

    def user_id(self, token_hash: str, now: float) -> str | None:
        """Чия це сесія, якщо вона ще дійсна."""

    def delete(self, token_hash: str) -> None:
        """Вийти: прибрати сесію."""
