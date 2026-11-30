"""Користувачі й сесії в PostgreSQL — `UserStore` і `SessionStore`, як у `sqlite_identity`."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from psycopg_pool import ConnectionPool

from dndsheet.identity.domain.user import IdProfile, TelegramProfile, User

_COLUMNS = "id, telegram_id, first_name, last_name, username, photo_url, subject"

#: Таблиці, де рядки належать користувачу: їх забирає `merge_users`.
_OWNED = (("characters", "owner_id"), ("drafts", "owner_id"), ("oauth_tokens", "user_id"), ("oauth_codes", "user_id"))


def _user(row: tuple) -> User:
    return User(
        id=row[0],
        telegram_id=None if row[1] is None else int(row[1]),
        first_name=row[2],
        last_name=row[3],
        username=row[4],
        photo_url=row[5],
        subject=row[6],
    )


@dataclass(slots=True)
class PostgresIdentityStore:
    """Реалізує і `UserStore`, і `SessionStore`."""

    pool: ConnectionPool

    # --- користувачі ---------------------------------------------------------

    def upsert_telegram(self, profile: TelegramProfile) -> tuple[User, bool]:
        with self.pool.connection() as connection:
            # Перший вхід із двох пристроїв одночасно не створить двох користувачів:
            # другий INSERT нічого не вставить, і обидва прочитають того самого.
            inserted = connection.execute(
                "INSERT INTO users (id, telegram_id) VALUES (%s, %s) ON CONFLICT (telegram_id) DO NOTHING RETURNING id",
                (uuid.uuid4().hex, profile.telegram_id),
            ).fetchone()
            # Імʼя й фото в Telegram змінюються — оновлюємо на кожному вході.
            stored = connection.execute(
                "UPDATE users SET first_name = %s, last_name = %s, username = %s, photo_url = %s,"
                f" last_login_at = now() WHERE telegram_id = %s RETURNING {_COLUMNS}",
                (profile.first_name, profile.last_name, profile.username, profile.photo_url, profile.telegram_id),
            ).fetchone()
        assert stored is not None  # рядок щойно вставлено або він уже був
        return _user(stored), inserted is not None

    def ensure_telegram(self, profile: TelegramProfile) -> tuple[User, bool]:
        with self.pool.connection() as connection:
            inserted = connection.execute(
                "INSERT INTO users (id, telegram_id, first_name, last_name, username) VALUES (%s, %s, %s, %s, %s)"
                " ON CONFLICT (telegram_id) DO NOTHING RETURNING id",
                (uuid.uuid4().hex, profile.telegram_id, profile.first_name, profile.last_name, profile.username),
            ).fetchone()
            row = connection.execute(
                f"SELECT {_COLUMNS} FROM users WHERE telegram_id = %s", (profile.telegram_id,)
            ).fetchone()
        assert row is not None  # рядок щойно вставлено або він уже був
        return _user(row), inserted is not None

    def get(self, user_id: str) -> User | None:
        with self.pool.connection() as connection:
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE id = %s", (user_id,)).fetchone()
        return None if row is None else _user(row)

    def count(self) -> int:
        with self.pool.connection() as connection:
            row = connection.execute("SELECT COUNT(*) FROM users").fetchone()
        return int(row[0]) if row else 0

    def exists_telegram(self, telegram_id: int) -> bool:
        with self.pool.connection() as connection:
            row = connection.execute("SELECT 1 FROM users WHERE telegram_id = %s", (telegram_id,)).fetchone()
        return row is not None

    def claim_welcome(self, user_id: str) -> bool:
        with self.pool.connection() as connection:
            row = connection.execute(
                "UPDATE users SET welcomed_at = now() WHERE id = %s AND welcomed_at IS NULL RETURNING id", (user_id,)
            ).fetchone()
        return row is not None

    def release_welcome(self, user_id: str) -> None:
        with self.pool.connection() as connection:
            connection.execute("UPDATE users SET welcomed_at = NULL WHERE id = %s", (user_id,))

    # --- вхід через id.voronin.app ------------------------------------------

    def by_subject(self, subject: str) -> User | None:
        with self.pool.connection() as connection:
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE subject = %s", (subject,)).fetchone()
        return None if row is None else _user(row)

    def by_telegram_id(self, telegram_id: int) -> User | None:
        with self.pool.connection() as connection:
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE telegram_id = %s", (telegram_id,)).fetchone()
        return None if row is None else _user(row)

    def create_from_id(self, profile: IdProfile) -> tuple[User, bool]:
        with self.pool.connection() as connection:
            # Перший вхід із двох вкладок одночасно не створить двох користувачів (UNIQUE subject).
            inserted = connection.execute(
                "INSERT INTO users (id, subject) VALUES (%s, %s) ON CONFLICT (subject) DO NOTHING RETURNING id",
                (uuid.uuid4().hex, profile.subject),
            ).fetchone()
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE subject = %s", (profile.subject,)).fetchone()
        assert row is not None  # рядок щойно вставлено або він уже був
        return _user(row), inserted is not None

    def set_subject(self, user_id: str, subject: str) -> None:
        with self.pool.connection() as connection:
            connection.execute("UPDATE users SET subject = %s WHERE id = %s", (subject, user_id))

    def update_profile(self, user_id: str, profile: IdProfile) -> User:
        with self.pool.connection() as connection, connection.transaction():
            if profile.telegram_id is not None:
                connection.execute(
                    "UPDATE users SET telegram_id = NULL WHERE telegram_id = %s AND id <> %s",
                    (profile.telegram_id, user_id),
                )
            row = connection.execute(
                "UPDATE users SET first_name = %s, last_name = %s, username = %s, photo_url = %s, telegram_id = %s,"
                f" last_login_at = now() WHERE id = %s RETURNING {_COLUMNS}",
                (
                    profile.first_name,
                    profile.last_name,
                    profile.username,
                    profile.photo_url,
                    profile.telegram_id,
                    user_id,
                ),
            ).fetchone()
        if row is None:
            raise LookupError(f"немає користувача {user_id}")
        return _user(row)

    def merge_users(self, from_id: str, into_id: str) -> None:
        if from_id == into_id:
            return
        with self.pool.connection() as connection, connection.transaction():
            for table, column in _OWNED:
                connection.execute(
                    f"UPDATE {table} SET {column} = %s WHERE {column} = %s",  # noqa: S608 — імена з _OWNED
                    (into_id, from_id),
                )
            source = connection.execute(
                "DELETE FROM users WHERE id = %s RETURNING telegram_id, welcomed_at", (from_id,)
            ).fetchone()
            if source is not None:
                # Після DELETE telegram_id вільний: UNIQUE не заважає віддати його `into_id`.
                connection.execute(
                    "UPDATE users SET telegram_id = COALESCE(telegram_id, %s),"
                    " welcomed_at = COALESCE(welcomed_at, %s) WHERE id = %s",
                    (source[0], source[1], into_id),
                )
            # Сесії `from_id` зникли разом із рядком (ON DELETE CASCADE).

    # --- сесії ---------------------------------------------------------------

    def create(
        self, user_id: str, token_hash: str, expires_at: float, sid: str | None = None, id_token: str | None = None
    ) -> None:
        with self.pool.connection() as connection:
            connection.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at, sid, id_token) VALUES (%s, %s, %s, %s, %s)",
                (token_hash, user_id, expires_at, sid, id_token),
            )

    def user_id(self, token_hash: str, now: float) -> str | None:
        with self.pool.connection() as connection:
            row = connection.execute(
                "SELECT user_id FROM sessions WHERE token_hash = %s AND expires_at > %s", (token_hash, now)
            ).fetchone()
        return None if row is None else row[0]

    def delete(self, token_hash: str) -> str | None:
        with self.pool.connection() as connection:
            row = connection.execute(
                "DELETE FROM sessions WHERE token_hash = %s RETURNING id_token", (token_hash,)
            ).fetchone()
        return None if row is None else row[0]

    def delete_by_sid(self, sid: str) -> int:
        with self.pool.connection() as connection:
            return connection.execute("DELETE FROM sessions WHERE sid = %s", (sid,)).rowcount

    def delete_for_user(self, user_id: str) -> int:
        with self.pool.connection() as connection:
            return connection.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,)).rowcount
