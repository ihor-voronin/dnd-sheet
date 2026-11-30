"""Порти контексту identity: де лежать користувачі й сесії."""

from __future__ import annotations

from typing import Protocol

from dndsheet.identity.domain.user import IdProfile, TelegramProfile, User


class UserStore(Protocol):
    def upsert_telegram(self, profile: TelegramProfile) -> tuple[User, bool]:
        """Знайти чи створити користувача за telegram_id; `True` — щойно створений."""

    def ensure_telegram(self, profile: TelegramProfile) -> tuple[User, bool]:
        """Створити користувача, якщо його ще немає; наявного не змінювати (імʼя, фото). `True` — створено."""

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

    # --- вхід через id.voronin.app (docs/auth.md) ---

    def by_subject(self, subject: str) -> User | None:
        """Користувач акаунта id.voronin.app."""

    def by_telegram_id(self, telegram_id: int) -> User | None:
        """Користувач за Telegram (зокрема старий, ще без `subject`)."""

    def create_from_id(self, profile: IdProfile) -> tuple[User, bool]:
        """Новий користувач акаунта id (`uuid4().hex`); уже є з цим `subject` — він. `True` — створено."""

    def set_subject(self, user_id: str, subject: str) -> None:
        """Звʼязати користувача з акаунтом id."""

    def update_profile(self, user_id: str, profile: IdProfile) -> User:
        """Імʼя, фото й `telegram_id` — як каже id (NULL, якщо claim'а немає), і час входу.

        `telegram_id` належить тому, кому його віддав id: якщо він ще в іншого користувача, там його знято.
        """

    def merge_users(self, from_id: str, into_id: str) -> None:
        """Одна транзакція: персонажі, чернетки, токени й коди MCP `from_id` переходять до `into_id`,
        `telegram_id` теж (якщо в `into_id` немає свого), рядок `from_id` і його сесії зникають."""


class BotCannotWrite(Exception):
    """Telegram не дає ботові писати першим: гравець не натискав «Start» чи заблокував бота."""


class WelcomeBot(Protocol):
    """Bot API. Кнопка — (текст, адреса Mini App); будь-яка помилка — виняток."""

    def send_photo(self, chat_id: int, photo: bytes, caption: str, button: tuple[str, str] | None) -> None:
        """Надіслати картинку з підписом (HTML)."""

    def send_message(self, chat_id: int, text: str, button: tuple[str, str] | None) -> None:
        """Надіслати текст (HTML)."""

    def set_webhook(self, url: str, secret: str) -> None:
        """Куди Telegram надсилає оновлення (лише повідомлення) і з яким секретом у заголовку."""

    def set_commands(self, commands: list[tuple[str, str]]) -> None:
        """Меню команд бота: (команда, опис)."""


class SessionStore(Protocol):
    def create(
        self, user_id: str, token_hash: str, expires_at: float, sid: str | None = None, id_token: str | None = None
    ) -> None:
        """Записати сесію (зберігається лише хеш токена); `sid` і `id_token` — сесія id.voronin.app, з якої вона."""

    def user_id(self, token_hash: str, now: float) -> str | None:
        """Чия це сесія, якщо вона ще дійсна."""

    def delete(self, token_hash: str) -> str | None:
        """Вийти: прибрати сесію; її `id_token` (підказка для виходу з id) або `None`."""

    def delete_by_sid(self, sid: str) -> int:
        """Вихід з id.voronin.app: прибрати сесії, видані з його сесії `sid`; скільки прибрано."""

    def delete_for_user(self, user_id: str) -> int:
        """Прибрати всі сесії користувача; скільки прибрано."""
