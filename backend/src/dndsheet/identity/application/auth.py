"""Вхід і сесії.

Після перевірки Telegram сервер видає власний випадковий токен сесії (cookie).
У базі лежить лише SHA-256 від нього: витік файлу бази не дає увійти чужим
токеном. Сесія живе `SESSION_TTL` секунд.

Вхід для розробки (`dev_login`) існує, бо віджет Telegram не працює на
`localhost`: BotFather не прийме такий домен. Він вмикається лише явним
прапорцем у середовищі й створює окремих користувачів із відʼємним telegram_id,
які ніколи не збігаються зі справжніми.

Вхід через id.voronin.app (`login_id`, docs/auth.md) отримує вже перевірений id_token.
Гравця знаходить за `subject` (`sub` акаунта id); старого гравця сайту, що ще не входив
через id, — за claim'ом `telegram_id`, і з цього моменту він звʼязаний із акаунтом id.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any, Mapping

from dndsheet.identity.domain.ports import SessionStore, UserStore
from dndsheet.identity.domain.user import (
    IdProfile,
    TelegramProfile,
    User,
    verify_telegram_login,
    verify_telegram_webapp,
)
from dndsheet.shared.errors import ValidationError

#: Скільки живе сесія: 30 днів.
SESSION_TTL = 30 * 24 * 60 * 60

#: Відповідь на вхід «лише для наявних акаунтів», коли акаунта ще немає.
NO_ACCOUNT = "спершу увійдіть на сайті dnd.voronin.app через Telegram, а тоді поверніться сюди"

#: Те саме для входу через id.voronin.app: акаунт сайту заводить лише вхід на самому сайті.
NO_ACCOUNT_ID = "спершу увійдіть на сайті dnd.voronin.app, а тоді поверніться сюди"

#: Скільки живе посилання для завантаження (PDF з Mini App): Telegram качає файл
#: сам, без нашої сесії, тож у посиланні — окремий короткий токен.
LINK_TTL = 5 * 60


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class LoginResult:
    user: User
    token: str
    #: Щойно зареєстрований користувач (перший вхід).
    created: bool


@dataclass(slots=True)
class AuthService:
    users: UserStore
    sessions: SessionStore
    bot_token: str = ""
    dev_login_enabled: bool = False

    def login_telegram(
        self, payload: Mapping[str, Any], *, now: float | None = None, existing_only: bool = False
    ) -> LoginResult:
        """`existing_only` — вхід лише для того, хто вже має акаунт (екран дозволу для застосунків)."""
        profile = verify_telegram_login(payload, self.bot_token, now=now)
        return self._login(profile, now, existing_only=existing_only)

    def login_telegram_webapp(self, init_data: str, *, now: float | None = None) -> LoginResult:
        """Вхід із Mini App: Telegram уже підписав, хто відкрив застосунок."""
        profile = verify_telegram_webapp(init_data, self.bot_token, now=now)
        return self._login(profile, now)

    def link_token(self, user: User, *, now: float | None = None) -> str:
        """Короткий токен для посилання на файл (живе `LINK_TTL`)."""
        token = secrets.token_urlsafe(24)
        moment = time.time() if now is None else now
        self.sessions.create(user.id, token_hash(token), moment + LINK_TTL)
        return token

    def login_dev(self, name: str, *, now: float | None = None, existing_only: bool = False) -> LoginResult:
        if not self.dev_login_enabled:
            raise ValidationError("вхід для розробки вимкнено")
        cleaned = " ".join((name or "").split())[:64]
        if not cleaned:
            raise ValidationError("вкажіть імʼя")
        # Стабільний відʼємний id з імені: той самий «гравець» — той самий користувач.
        fake_id = -int(hashlib.sha256(cleaned.casefold().encode("utf-8")).hexdigest()[:12], 16)
        profile = TelegramProfile(telegram_id=fake_id, first_name=cleaned, last_name="", username="", photo_url="")
        return self._login(profile, now, existing_only=existing_only)

    def login_id(self, profile: IdProfile, *, now: float | None = None, existing_only: bool = False) -> LoginResult:
        """Вхід через id.voronin.app: хто це на нашому сайті.

        1. `merged_subs` — акаунти, які id обʼєднав із цим: їхні гравці зливаються з гравцем `sub`,
           а якщо його ще немає — перший із них бере новий `subject`, решта зливаються в нього.
        2. Гравець за `subject`.
        3. Старий гравець за `telegram_id` без `subject` (перший вхід через id того, хто входив
           віджетом): зливається зі знайденим у кроці 2 або бере `subject` сам.
        4. Нікого — новий гравець, але не з екрана дозволу застосунку (`existing_only`).
        5. Імʼя, фото й `telegram_id` — як каже id; сесія памʼятає `sid` і `id_token` id.

        Кожен крок — окрема атомарна операція сховища, і кожна лишає базу цілісною: обірваний вхід
        повторюється з того самого місця, а повторний — нічого не дублює.
        """
        users = self.users
        current = users.by_subject(profile.subject)
        for old_subject in profile.merged_subs:
            old = users.by_subject(old_subject)
            if old is None or (current is not None and old.id == current.id):
                continue
            if current is None:
                users.set_subject(old.id, profile.subject)
                current = old
            else:
                users.merge_users(old.id, current.id)
        if profile.telegram_id is not None:
            legacy = users.by_telegram_id(profile.telegram_id)
            if legacy is not None and legacy.subject is None:
                if current is None:
                    users.set_subject(legacy.id, profile.subject)
                    current = legacy
                elif legacy.id != current.id:
                    users.merge_users(legacy.id, current.id)
        created = False
        if current is None:
            # Застосунки (MCP) не заводять нових гравців: дозвіл дає лише той, хто вже був на сайті.
            if existing_only:
                raise ValidationError(NO_ACCOUNT_ID)
            current, created = users.create_from_id(profile)
        user = users.update_profile(current.id, profile)
        token = secrets.token_urlsafe(32)
        moment = time.time() if now is None else now
        self.sessions.create(
            user.id, token_hash(token), moment + SESSION_TTL, sid=profile.sid, id_token=profile.id_token
        )
        return LoginResult(user=user, token=token, created=created)

    def logout_id_session(self, sid: str | None, subject: str | None) -> int:
        """Вихід з id.voronin.app (back-channel): сесії з цієї сесії id, а без `sid` — усі сесії акаунта."""
        if sid:
            return self.sessions.delete_by_sid(sid)
        if subject:
            user = self.users.by_subject(subject)
            if user is not None:
                return self.sessions.delete_for_user(user.id)
        return 0

    def current(self, token: str | None, *, now: float | None = None) -> User | None:
        if not token:
            return None
        user_id = self.sessions.user_id(token_hash(token), time.time() if now is None else now)
        return None if user_id is None else self.users.get(user_id)

    def logout(self, token: str | None) -> str | None:
        """Закрити сесію; її `id_token`, якщо її видав id (підказка для `end_session`)."""
        if token:
            return self.sessions.delete(token_hash(token))
        return None

    def _login(self, profile: TelegramProfile, now: float | None, *, existing_only: bool = False) -> LoginResult:
        # Застосунки (MCP) не заводять нових гравців: дозвіл дає лише той, хто вже був на сайті.
        if existing_only and not self.users.exists_telegram(profile.telegram_id):
            raise ValidationError(NO_ACCOUNT)
        user, created = self.users.upsert_telegram(profile)
        token = secrets.token_urlsafe(32)
        moment = time.time() if now is None else now
        self.sessions.create(user.id, token_hash(token), moment + SESSION_TTL)
        return LoginResult(user=user, token=token, created=created)
