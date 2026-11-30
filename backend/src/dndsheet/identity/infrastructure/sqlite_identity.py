"""Користувачі й сесії в тій самій базі SQLite, що й персонажі (власні таблиці)."""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from dndsheet.identity.domain.user import IdProfile, TelegramProfile, User

_USERS = """
CREATE TABLE IF NOT EXISTS {name} (
    id TEXT PRIMARY KEY,
    telegram_id INTEGER UNIQUE,
    first_name TEXT NOT NULL DEFAULT '',
    last_name TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    photo_url TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_login_at TEXT,
    welcomed_at TEXT,
    subject TEXT UNIQUE
);
"""

_SCHEMA = (
    _USERS.format(name="users")
    + """
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL,
    sid TEXT,
    id_token TEXT
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
"""
)

_COLUMNS = "id, telegram_id, first_name, last_name, username, photo_url, subject"

#: Таблиці, де рядки належать користувачу: їх забирає `merge_users` (якщо таблиця є в цьому файлі).
_OWNED = (("characters", "owner_id"), ("drafts", "owner_id"), ("oauth_tokens", "user_id"), ("oauth_codes", "user_id"))


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=10000")
    return connection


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


def _upgrade(connection: sqlite3.Connection) -> None:
    """Старі файли: `CREATE TABLE IF NOT EXISTS` нових стовпців не додасть.

    `telegram_id` без NOT NULL і `subject` UNIQUE (вхід через id.voronin.app) SQLite через ALTER не вміє,
    тож таблицю `users` перебудовано, як радить документація SQLite (Making Other Kinds Of Table Schema
    Changes): нова таблиця, копія рядків, заміна. Зовнішні ключі в цих зʼєднаннях не ввімкнено.
    """
    columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
    if "welcomed_at" not in columns:
        # Бази, створені до вітання від бота.
        connection.execute("ALTER TABLE users ADD COLUMN welcomed_at TEXT")
        columns.add("welcomed_at")
    if "subject" not in columns:
        kept = ", ".join(sorted(columns))
        connection.execute(_USERS.format(name="users_new"))
        connection.execute(f"INSERT INTO users_new ({kept}) SELECT {kept} FROM users")  # noqa: S608 — імена з PRAGMA
        connection.execute("DROP TABLE users")
        connection.execute("ALTER TABLE users_new RENAME TO users")
    session_columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}
    if "sid" not in session_columns:
        connection.execute("ALTER TABLE sessions ADD COLUMN sid TEXT")
    if "id_token" not in session_columns:
        connection.execute("ALTER TABLE sessions ADD COLUMN id_token TEXT")
    connection.execute("CREATE INDEX IF NOT EXISTS sessions_sid ON sessions(sid)")


@dataclass(slots=True)
class SqliteIdentityStore:
    """Реалізує і `UserStore`, і `SessionStore`: одна база, дві таблиці."""

    path: Path

    def __post_init__(self) -> None:
        with closing(_connect(self.path)) as connection, connection:
            connection.executescript(_SCHEMA)
            _upgrade(connection)

    # --- користувачі ---------------------------------------------------------

    def upsert_telegram(self, profile: TelegramProfile) -> tuple[User, bool]:
        with closing(_connect(self.path)) as connection, connection:
            row = connection.execute("SELECT id FROM users WHERE telegram_id = ?", (profile.telegram_id,)).fetchone()
            created = row is None
            user_id = uuid.uuid4().hex if created else row[0]
            if created:
                connection.execute(
                    "INSERT INTO users (id, telegram_id) VALUES (?, ?)",
                    (user_id, profile.telegram_id),
                )
            # Імʼя й фото в Telegram змінюються — оновлюємо на кожному вході.
            connection.execute(
                "UPDATE users SET first_name = ?, last_name = ?, username = ?, photo_url = ?,"
                " last_login_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?",
                (profile.first_name, profile.last_name, profile.username, profile.photo_url, user_id),
            )
            stored = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user(stored), created

    def ensure_telegram(self, profile: TelegramProfile) -> tuple[User, bool]:
        with closing(_connect(self.path)) as connection, connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO users (id, telegram_id, first_name, last_name, username) VALUES (?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, profile.telegram_id, profile.first_name, profile.last_name, profile.username),
            )
            row = connection.execute(
                f"SELECT {_COLUMNS} FROM users WHERE telegram_id = ?", (profile.telegram_id,)
            ).fetchone()
        return _user(row), cursor.rowcount == 1

    def get(self, user_id: str) -> User | None:
        with closing(_connect(self.path)) as connection:
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
        return None if row is None else _user(row)

    def count(self) -> int:
        with closing(_connect(self.path)) as connection:
            return int(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    def exists_telegram(self, telegram_id: int) -> bool:
        with closing(_connect(self.path)) as connection:
            row = connection.execute("SELECT 1 FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
        return row is not None

    def claim_welcome(self, user_id: str) -> bool:
        with closing(_connect(self.path)) as connection, connection:
            cursor = connection.execute(
                "UPDATE users SET welcomed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
                " WHERE id = ? AND welcomed_at IS NULL",
                (user_id,),
            )
        return cursor.rowcount == 1

    def release_welcome(self, user_id: str) -> None:
        with closing(_connect(self.path)) as connection, connection:
            connection.execute("UPDATE users SET welcomed_at = NULL WHERE id = ?", (user_id,))

    # --- вхід через id.voronin.app ------------------------------------------

    def by_subject(self, subject: str) -> User | None:
        with closing(_connect(self.path)) as connection:
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE subject = ?", (subject,)).fetchone()
        return None if row is None else _user(row)

    def by_telegram_id(self, telegram_id: int) -> User | None:
        with closing(_connect(self.path)) as connection:
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
        return None if row is None else _user(row)

    def create_from_id(self, profile: IdProfile) -> tuple[User, bool]:
        with closing(_connect(self.path)) as connection, connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO users (id, subject) VALUES (?, ?)", (uuid.uuid4().hex, profile.subject)
            )
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE subject = ?", (profile.subject,)).fetchone()
        return _user(row), cursor.rowcount == 1

    def set_subject(self, user_id: str, subject: str) -> None:
        with closing(_connect(self.path)) as connection, connection:
            connection.execute("UPDATE users SET subject = ? WHERE id = ?", (subject, user_id))

    def update_profile(self, user_id: str, profile: IdProfile) -> User:
        with closing(_connect(self.path)) as connection, connection:
            if profile.telegram_id is not None:
                connection.execute(
                    "UPDATE users SET telegram_id = NULL WHERE telegram_id = ? AND id <> ?",
                    (profile.telegram_id, user_id),
                )
            connection.execute(
                "UPDATE users SET first_name = ?, last_name = ?, username = ?, photo_url = ?, telegram_id = ?,"
                " last_login_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?",
                (
                    profile.first_name,
                    profile.last_name,
                    profile.username,
                    profile.photo_url,
                    profile.telegram_id,
                    user_id,
                ),
            )
            row = connection.execute(f"SELECT {_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise LookupError(f"немає користувача {user_id}")
        return _user(row)

    def merge_users(self, from_id: str, into_id: str) -> None:
        if from_id == into_id:
            return
        with closing(_connect(self.path)) as connection, connection:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            for table, column in _OWNED:
                if table in tables:
                    connection.execute(
                        f"UPDATE {table} SET {column} = ? WHERE {column} = ?",  # noqa: S608 — імена з _OWNED
                        (into_id, from_id),
                    )
            source = connection.execute(
                "SELECT telegram_id, welcomed_at FROM users WHERE id = ?", (from_id,)
            ).fetchone()
            # Зовнішні ключі SQLite тут не ввімкнено, тож сесії — явно.
            connection.execute("DELETE FROM sessions WHERE user_id = ?", (from_id,))
            connection.execute("DELETE FROM users WHERE id = ?", (from_id,))
            if source is not None:
                # Після DELETE telegram_id вільний: UNIQUE не заважає віддати його `into_id`.
                connection.execute(
                    "UPDATE users SET telegram_id = COALESCE(telegram_id, ?),"
                    " welcomed_at = COALESCE(welcomed_at, ?) WHERE id = ?",
                    (source[0], source[1], into_id),
                )

    # --- сесії ---------------------------------------------------------------

    def create(
        self, user_id: str, token_hash: str, expires_at: float, sid: str | None = None, id_token: str | None = None
    ) -> None:
        with closing(_connect(self.path)) as connection, connection:
            connection.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at, sid, id_token) VALUES (?, ?, ?, ?, ?)",
                (token_hash, user_id, expires_at, sid, id_token),
            )

    def user_id(self, token_hash: str, now: float) -> str | None:
        with closing(_connect(self.path)) as connection:
            row = connection.execute(
                "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                (token_hash, now),
            ).fetchone()
        return None if row is None else row[0]

    def delete(self, token_hash: str) -> str | None:
        with closing(_connect(self.path)) as connection, connection:
            row = connection.execute("SELECT id_token FROM sessions WHERE token_hash = ?", (token_hash,)).fetchone()
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
        return None if row is None else row[0]

    def delete_by_sid(self, sid: str) -> int:
        with closing(_connect(self.path)) as connection, connection:
            return connection.execute("DELETE FROM sessions WHERE sid = ?", (sid,)).rowcount

    def delete_for_user(self, user_id: str) -> int:
        with closing(_connect(self.path)) as connection, connection:
            return connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,)).rowcount
