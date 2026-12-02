"""Мови книжкових видів і передісторій — лише ключі dnd; діалекти й мови самого виду — `languages_custom`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dndsheet.shared.rules import LANGUAGES, SECRET_LANGUAGES

INDEX = Path(__file__).resolve().parents[3] / "content" / "index" / "origin-mechanics.json"


@pytest.fixture(scope="module")
def index() -> dict:
    raw = INDEX.read_bytes()
    if raw.startswith(b"\x00GITCRYPT"):
        pytest.skip("індекс зашифровано (немає ключа git-crypt)")
    return json.loads(raw.decode("utf-8"))


def test_book_languages_are_dnd_keys(index: dict) -> None:
    keys = set(LANGUAGES) | set(SECRET_LANGUAGES)
    odd = [
        f"{collection}/{name}: {language}"
        for collection in ("species", "subspecies", "backgrounds")
        for name, record in index[collection].items()
        for language in record.get("languages") or ()
        if language not in keys
    ]
    assert not odd, odd


def test_dialects_and_own_languages_are_named(index: dict) -> None:
    assert index["species"]["aarakocra"]["languages_custom"] == [{"name_en": "Auran", "name_uk": "ауранська"}]
    assert {"name_en": "Leonin", "name_uk": "леонінська"} in index["species"]["leonin"]["languages_custom"]
    assert index["subspecies"]["githyanki"]["languages_custom"] == [{"name_en": "Gith", "name_uk": "гітська"}]
