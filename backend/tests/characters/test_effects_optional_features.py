"""Ефекти виборів класу (бойові стилі, виклики, маневри) і запобіжник «закодоване правило — без рядка в шарі»."""

from __future__ import annotations

import json
import re
import runpy
from functools import cache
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


# ---------------------------------------------------------------------------
# класи, підкласи, види (фаза 4): закодоване вміння — без ефектів у шарі
# ---------------------------------------------------------------------------

FEATURE_CATEGORIES = ("class", "subclass", "species")


@cache
def _markup() -> dict[str, Any]:
    """scripts/effects_markup.py: уміння запису й перевірка рядка (той самий код, що й `check` для агентів)."""
    return runpy.run_path(str(ROOT / "scripts" / "effects_markup.py"))


@cache
def _records() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for category in FEATURE_CATEGORIES:
        for path in ROOT.glob(f"content/compendium/*/{category}.jsonl"):
            raw = path.read_bytes()
            if raw.startswith(b"\x00GITCRYPT"):
                continue
            for line in raw.decode("utf-8").splitlines():
                if line.strip():
                    record = json.loads(line)
                    found[record["id"]] = record
    return found


def _problems(row: dict[str, Any]) -> list[str]:
    markup = _markup()
    record = _records()[row["id"]]
    features = markup["record_features"](record, markup["_class_levels"]())
    return markup["feature_problems"](row, {"features": features, "text": record.get("text_en") or ""})


def _row(entry_id: str, *grants: dict[str, Any]) -> dict[str, Any]:
    return {"id": entry_id, "effects": {"format": 1, "grants": list(grants), "coverage": "partial"}}


def _note(grant_id: str, **extra: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"id": grant_id, "type": "note", "place": "senses", "text": "x", **extra}


def test_no_overlay_row_repeats_a_coded_class_or_species_feature() -> None:
    """docs/effects.md: ефект рядка класу, підкласу чи виду називає своє вміння, і воно ще не в коді."""
    if not _records():
        pytest.skip("немає корпусу")
    problems: list[str] = []
    for category in FEATURE_CATEGORIES:
        for path in ROOT.glob(f"content/effects/*/{category}.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    problems.extend(f"{row['id']}: {problem}" for problem in _problems(row))
    assert problems == []


def test_the_guard_refuses_coded_and_foreign_features() -> None:
    if "phb-2014/class/barbarian" not in _records():
        pytest.skip("немає корпусу")
    # Чуття небезпеки лист уже пише; Безрозсудна атака — ні.
    assert len(_problems(_row("phb-2014/class/barbarian", _note("danger-sense", level=2)))) == 1
    assert _problems(_row("phb-2014/class/barbarian", _note("reckless-attack", level=2))) == []
    # Уміння 11 рівня — ефект без level діяв би з 1-го.
    assert "рівня" in _problems(_row("phb-2014/class/barbarian", _note("relentless-rage")))[0]
    # Шал — уміння підкласу Берсерка, не класу: у рядку класу діяв би на всіх варварів.
    assert "ключа вміння" in _problems(_row("phb-2014/class/barbarian", _note("frenzy", level=3)))[0]
    assert len(_problems(_row("phb-2014/subclass/champion", _note("improved-critical", level=3)))) == 1
    assert _problems(_row("phb-2014/subclass/champion", _note("survivor", level=18))) == []
    # Вид: опір отруті й темний зір дворфа — з індексу механік, хоч би яке вміння назвали.
    resist = {"id": "dwarven-resilience", "type": "defense", "mode": "resistance", "damage": ["poison"]}
    advantage = {"id": "dwarven-resilience-adv", "type": "advantage", "on": "saving_throws", "against": "отрута"}
    assert len(_problems(_row("phb-2014/species/dwarf", resist))) == 1
    assert _problems(_row("phb-2014/species/dwarf", advantage)) == []
    sense = {"id": "stonecunning", "type": "sense", "sense": "darkvision", "range": 60}
    assert len(_problems(_row("phb-2014/species/dwarf", sense))) == 1
    # Закляття клятви з таблиці підкласу лист уже дає завжди підготовленими — у рядку були б двічі.
    oath = "phb-2014/subclass/oath-of-devotion"
    if oath in _records():
        spell = {"id": "oath-spells-3", "type": "spell", "spell": {"name_en": "Sanctuary"}, "level": 3}
        assert any("таблиці підкласу" in problem for problem in _problems(_row(oath, spell)))


def test_coded_feature_lists_name_real_features() -> None:
    """Перелік закодованих умінь (scripts/effects_coded.py) не має описок: кожен ключ — уміння свого запису."""
    if not _records():
        pytest.skip("немає корпусу")
    markup = _markup()
    coded = runpy.run_path(str(ROOT / "scripts" / "effects_coded.py"))
    levels = markup["_class_levels"]()
    missing = []
    for category, table in (
        ("class", coded["CLASSES"]),
        ("subclass", coded["SUBCLASSES"]),
        ("species", coded["SPECIES"]),
    ):
        for slug, names in table.items():
            ids = [entry_id for entry_id in _records() if entry_id.endswith(f"/{category}/{slug}")]
            if not ids:
                continue  # запису немає в корпусі (artificer — лише вміння TCoE)
            keys = {f["key"] for entry_id in ids for f in markup["record_features"](_records()[entry_id], levels)}
            missing += [f"{category}/{slug}: {name}" for name in names if coded["feature_key"](name) not in keys]
    assert missing == []
