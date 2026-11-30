"""Раннер міграцій: порядок, одноразовість, захист застосованих файлів, перевірка на старті."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest
from dndsheet.db.migrate import MigrationError, load, migrate, pending
from dndsheet.db.postgres import database_url, require_schema


def _write(folder: Path, name: str, sql: str) -> None:
    (folder / name).write_text(sql, encoding="utf-8")


def test_bundled_migrations_are_numbered_in_order() -> None:
    versions = [migration.version for migration in load()]
    assert versions == sorted(versions)
    assert versions[0] == "0001"


def test_bad_file_name_is_refused(tmp_dir: Path) -> None:
    _write(tmp_dir, "1_initial.sql", "SELECT 1;")
    with pytest.raises(MigrationError, match="NNNN_snake_case"):
        load(tmp_dir)


def test_duplicate_number_is_refused(tmp_dir: Path) -> None:
    _write(tmp_dir, "0001_a.sql", "SELECT 1;")
    _write(tmp_dir, "0001_b.sql", "SELECT 1;")
    with pytest.raises(MigrationError, match="повторений"):
        load(tmp_dir)


def test_migrate_applies_once_and_records_versions(pg_url: str) -> None:
    assert [m.version for m in pending(pg_url)] == [m.version for m in load()]
    first = migrate(pg_url)
    assert [m.version for m in first] == [m.version for m in load()]
    assert migrate(pg_url) == []
    assert pending(pg_url) == []
    require_schema(pg_url)  # нічого не бракує — не падає
    with psycopg.connect(pg_url) as connection:
        rows = connection.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
    assert [row[0] for row in rows] == [m.version for m in load()]


def test_require_schema_stops_an_unmigrated_start(pg_url: str) -> None:
    with pytest.raises(RuntimeError, match="0001_initial"):
        require_schema(pg_url)


def test_edited_migration_is_refused(pg_url: str, tmp_dir: Path) -> None:
    _write(tmp_dir, "0001_things.sql", "CREATE TABLE things (id int);")
    migrate(pg_url, tmp_dir)
    _write(tmp_dir, "0001_things.sql", "CREATE TABLE things (id bigint);")
    with pytest.raises(MigrationError, match="змінено"):
        migrate(pg_url, tmp_dir)


def test_failed_migration_leaves_nothing_behind(pg_url: str, tmp_dir: Path) -> None:
    _write(tmp_dir, "0001_ok.sql", "CREATE TABLE ok (id int);")
    _write(tmp_dir, "0002_broken.sql", "CREATE TABLE half (id int);\nSELECT * FROM missing_table;")
    with pytest.raises(psycopg.errors.UndefinedTable):
        migrate(pg_url, tmp_dir)
    with psycopg.connect(pg_url) as connection:
        assert connection.execute("SELECT to_regclass('half')").fetchone() == (None,)
        assert connection.execute("SELECT version FROM schema_migrations").fetchall() == [("0001",)]
    # Виправлена міграція застосовується наступного разу.
    _write(tmp_dir, "0002_broken.sql", "CREATE TABLE half (id int);")
    assert [m.version for m in migrate(pg_url, tmp_dir)] == ["0002"]


def test_no_transaction_migration_runs_outside_a_transaction(pg_url: str, tmp_dir: Path) -> None:
    _write(tmp_dir, "0001_table.sql", "CREATE TABLE t (id int);")
    # CREATE INDEX CONCURRENTLY у транзакції заборонено: проходить лише без неї.
    _write(tmp_dir, "0002_index.sql", "-- migrate: no-transaction\nCREATE INDEX CONCURRENTLY t_id ON t (id);")
    assert [m.version for m in migrate(pg_url, tmp_dir)] == ["0001", "0002"]


def test_newer_migrations_in_the_database_are_not_an_error(pg_url: str, tmp_dir: Path) -> None:
    """Відкат на старіший образ: база вже знає міграцію, якої в коді ще немає."""
    _write(tmp_dir, "0001_a.sql", "CREATE TABLE a (id int);")
    _write(tmp_dir, "0002_b.sql", "CREATE TABLE b (id int);")
    migrate(pg_url, tmp_dir)
    (tmp_dir / "0002_b.sql").unlink()
    assert pending(pg_url, tmp_dir) == []


def test_database_url_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DNDSHEET_DATABASE_URL", raising=False)
    assert database_url() is None
    monkeypatch.setenv("DNDSHEET_DATABASE_URL", "  postgresql://x@y/z  ")
    assert database_url() == "postgresql://x@y/z"


def test_id_login_migration_allows_players_without_telegram(migrated_url: str) -> None:
    """0003: `subject` UNIQUE, `telegram_id` без NOT NULL (NULL-и не конфліктують), `sessions.sid`; 0004: `id_token`."""
    with psycopg.connect(migrated_url) as connection:
        connection.execute("INSERT INTO users (id, subject) VALUES ('a', 'sub-a'), ('b', 'sub-b')")
        connection.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at, sid, id_token) VALUES ('h', 'a', 1, 's', 't')"
        )
        rows = connection.execute("SELECT id, telegram_id FROM users ORDER BY id").fetchall()
        assert rows == [("a", None), ("b", None)]
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute("INSERT INTO users (id, subject) VALUES ('c', 'sub-a')")
    assert migrate(migrated_url) == []  # повторно — нічого


def test_old_sqlite_file_is_upgraded_in_place(tmp_dir: Path) -> None:
    """Файл SQLite до входу через id: рядки лишаються, `telegram_id` стає необовʼязковим."""
    import sqlite3

    from dndsheet.identity.domain.user import IdProfile
    from dndsheet.identity.infrastructure.sqlite_identity import SqliteIdentityStore

    path = tmp_dir / "old.sqlite3"
    connection = sqlite3.connect(path)
    with connection:
        connection.executescript(
            """
            CREATE TABLE users (id TEXT PRIMARY KEY, telegram_id INTEGER NOT NULL UNIQUE,
                first_name TEXT NOT NULL DEFAULT '', last_name TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '', photo_url TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT '', last_login_at TEXT);
            CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires_at REAL NOT NULL);
            INSERT INTO users (id, telegram_id, first_name) VALUES ('old', 42, 'Старий');
            INSERT INTO sessions VALUES ('h', 'old', 10.0);
            """
        )
    connection.close()
    store = SqliteIdentityStore(path)
    assert store.get("old").telegram_id == 42
    assert store.user_id("h", now=1.0) == "old"
    assert store.claim_welcome("old")
    fresh, _ = store.create_from_id(IdProfile(subject="sub", telegram_id=None))
    assert fresh.telegram_id is None
    store.create(fresh.id, "h2", expires_at=10.0, sid="sid")
    assert store.delete_by_sid("sid") == 1
    store.create(fresh.id, "h3", expires_at=10.0, sid="sid", id_token="tok")
    assert store.delete("h3") == "tok"
    assert store.delete("h") is None  # стара сесія без id_token
    SqliteIdentityStore(path)  # вдруге — без змін
    assert store.get("old").first_name == "Старий"
