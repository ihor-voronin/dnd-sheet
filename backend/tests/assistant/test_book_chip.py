"""Чип книги: з якої книги елемент — на екрані (labels.ts) і в MCP (`book`) однаково."""

from __future__ import annotations

import re
from pathlib import Path

from dndsheet.assistant.shaping import book
from dndsheet.compendium.domain.homebrew import HomebrewCredit
from dndsheet.sheets.domain.labels import SOURCE_SHORT, book_label, book_of

LABELS_TS = Path(__file__).resolve().parents[3] / "frontend" / "src" / "labels.ts"


def test_the_backend_names_books_as_the_screen_does() -> None:
    text = LABELS_TS.read_text(encoding="utf-8")
    block = text.split("export const SOURCE_SHORT: Record<string, string> = {", 1)[1].split("};", 1)[0]
    screen = {a or b: c for a, b, c in re.findall(r'^\s*(?:"([^"]+)"|([A-Za-z0-9_]+)):\s*"([^"]*)",', block, re.M)}
    assert screen == SOURCE_SHORT


def test_a_book_entry_is_named_by_its_source_or_its_id() -> None:
    assert book({"source_id": "phb-2014"}) == {"book": "Книга гравця"}
    assert book({"entry_id": "xgte/spell/toll-the-dead"}) == {"book": "Ксанатар"}
    assert book({"id": "tcoe/feat/fey-touched"}) == {"book": "Таша"}
    assert book_label("zzz") == "ZZZ" and book_of("hb:hb-aaaaaaaaaa@1") is None


def test_homebrew_shows_its_short_book_or_homebrew() -> None:
    credit = {"chip": "Tome of Heroes", "document_title": "Tome of Heroes"}
    assert book({"homebrew": {"key": "hb:x@1"}, "homebrew_credit": credit}) == {"book": "Tome of Heroes"}
    assert book({"homebrew": "hb:x@1", "homebrew_credit": None}) == {"book": "homebrew"}
    assert book({"source_id": "custom", "name_en": "Моє"}) == {}


def test_the_credit_chip_is_the_short_title_when_homebrew_sends_it() -> None:
    raw = {"document_title": "A5E Adventurer's Guide", "license": "CC-BY-4.0"}
    assert HomebrewCredit.from_json("source", raw).chip == "A5E Adventurer's Guide"
    short = HomebrewCredit.from_json("source", {**raw, "document_short": "A5E · Adventurer's Guide"})
    assert short.chip == "A5E · Adventurer's Guide" and short.to_json()["document_short"] == "A5E · Adventurer's Guide"
