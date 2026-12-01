"""Ефекти виборів класу (бойові стилі, виклики, маневри) і запобіжник «закодоване правило — без рядка в шарі»."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from dndsheet.characters.domain.services.effect_modifiers import _slug, collect
from dndsheet.compendium.domain.effects import Effects
from dndsheet.compendium.infrastructure.effects_overlay import BookEffectsOverlay
from helpers import make_character

ROOT = Path(__file__).resolve().parents[3]


class Rules:
    def __init__(self, base: Any) -> None:  # noqa: ANN401
        self.base = base
        self.asked: list[str] = []

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        self.asked.append(entry_id)
        if entry_id != "optionalfeature/devil-s-sight":
            return None
        block = {
            "format": 1,
            "coverage": "full",
            "grants": [{"id": "dark", "type": "sense", "sense": "darkvision", "range": 120}],
        }
        return SimpleNamespace(id="phb-2014/optionalfeature/devil-s-sight", effects=Effects.from_json(block))

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def test_a_class_choice_applies_its_book_effects(rules, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    fake = Rules(rules)
    character = make_character(fake)
    # Правила тестів не дають слоту вибору — підставляємо вже «активний» вибір.
    chosen = {"warlock:Eldritch Invocations": ("Devil's Sight",)}
    monkeypatch.setattr(type(character), "active_class_choices", property(lambda _self: chosen))
    found = [grant for grant in collect(character) if grant.source.key == "phb-2014/optionalfeature/devil-s-sight"]
    assert [(grant.grant.id, grant.active, grant.label) for grant in found] == [("dark", True, "Devil's Sight")]
    assert "optionalfeature/devil-s-sight" in fake.asked


def test_slugs_match_corpus_ids() -> None:
    assert _slug("Devil's Sight") == "devil-s-sight"
    assert _slug("Two-Weapon Fighting") == "two-weapon-fighting"
    assert _slug("  Lance of   Lethargy ") == "lance-of-lethargy"


def _coded_text() -> str:
    """Код і таблиці механік, де правила записані за назвою."""
    parts = [path.read_text(encoding="utf-8") for path in (ROOT / "backend" / "src").rglob("*.py")]
    parts += [path.read_text(encoding="utf-8") for path in ROOT.glob("content/**/class-mechanics.json")]
    return "\n".join(parts)


def test_no_overlay_row_for_a_rule_dnd_already_codes() -> None:
    """docs/effects.md: рядок шару для риси чи вибору класу, які код уже рахує за назвою, — подвійний рахунок."""
    overlay = BookEffectsOverlay()
    if not len(overlay):
        pytest.skip("немає шару ефектів (content/effects)")
    names: dict[str, str] = {}
    for path in ROOT.glob("content/compendium/*/*.jsonl"):
        if path.stem not in ("feat", "optionalfeature"):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                names[record["id"]] = record["name_en"]
    if not names:
        pytest.skip("немає корпусу")
    code = _coded_text()
    clashes = []
    for path in ROOT.glob("content/effects/*/*.jsonl"):
        if path.stem not in ("feat", "optionalfeature"):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            row_id = json.loads(line)["id"] if line.strip() else None
            name = names.get(row_id or "")
            if not name:
                continue
            slug = row_id.rsplit("/", 1)[-1]
            if re.search(r"""["'](%s|%s)["']""" % (re.escape(name), re.escape(slug)), code, re.IGNORECASE):
                clashes.append(row_id)
    assert clashes == []
