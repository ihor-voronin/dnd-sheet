"""Ефекти класів, підкласів, виду й підраси з книг (docs/effects.md, фаза 4): рядки шару, рівні, мультиклас."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from dndsheet.characters.api.effects_text import effect_rows
from dndsheet.characters.domain.class_level import CharacterClass
from dndsheet.characters.domain.proficiencies import SourceKind
from dndsheet.characters.domain.services.effect_modifiers import collect, species_record_ids
from dndsheet.compendium.domain.effects import Effects, rule_problems
from dndsheet.compendium.infrastructure.effects_overlay import BookEffectsOverlay
from helpers import make_character


def _row(entry_id: str, *grants: dict[str, Any]) -> Any:  # noqa: ANN401
    block = {"format": 1, "coverage": "full", "grants": list(grants)}
    return SimpleNamespace(id=entry_id, effects=Effects.from_json(block), item_base=None, magic_bonus=0)


def _note(grant_id: str, level: int | None = None) -> dict[str, Any]:
    return {"id": grant_id, "type": "note", "place": "senses", "text": grant_id, **({"level": level} if level else {})}


class Rules:
    """Правила тестів плюс «шар»: id → рядок; `asked` — які id лист шукав."""

    def __init__(self, base: Any, rows: dict[str, Any]) -> None:  # noqa: ANN401
        self.base = base
        self.rows = rows
        self.asked: list[str] = []

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        self.asked.append(entry_id)
        return self.rows.get(entry_id)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def _found(character: Any) -> list[tuple[str, str, bool, int]]:  # noqa: ANN401
    return [(entry.source.key, entry.grant.id, entry.active, entry.level) for entry in collect(character)]


def test_class_rows_apply_by_class_level_in_a_multiclass(rules) -> None:  # noqa: ANN001
    fake = Rules(
        rules,
        {
            "phb-2014/class/fighter": _row("phb-2014/class/fighter", _note("f1", 1), _note("f5", 5)),
            "phb-2014/class/wizard": _row("phb-2014/class/wizard", _note("w2", 2), _note("w6", 6)),
        },
    )
    character = make_character(
        fake, classes=[CharacterClass(class_key="fighter", level=3), CharacterClass(class_key="wizard", level=4)]
    )
    found = _found(character)
    # Воїн 3 / Маг 4 (рівень персонажа 7): уміння 5 рівня воїна ще не діє, 2 рівня мага — уже.
    assert found == [
        ("phb-2014/class/fighter", "f1", True, 3),
        ("phb-2014/class/fighter", "f5", False, 3),
        ("phb-2014/class/wizard", "w2", True, 4),
        ("phb-2014/class/wizard", "w6", False, 4),
    ]
    assert {entry.reason for entry in collect(character) if not entry.active} == {"діє з вищого рівня"}
    assert all(entry.source.kind is SourceKind.CLASS for entry in collect(character))
    assert [entry.label for entry in collect(character)][::2] == ["Fighter", "Wizard"]


def test_subclass_rows_use_the_subclass_id_and_its_class_level(rules) -> None:  # noqa: ANN001
    hexblade = "xgte/subclass/the-hexblade"
    fake = Rules(rules, {hexblade: _row(hexblade, _note("curse", 1), _note("armor", 6))})
    entries = [CharacterClass(class_key="warlock", level=1, subclass_key=hexblade), CharacterClass("fighter", 5)]
    found = _found(make_character(fake, classes=entries))
    assert found == [(hexblade, "curse", True, 1), (hexblade, "armor", False, 1)]
    assert hexblade in fake.asked
    labels = {row["source"]["line"] for row in effect_rows(collect(make_character(fake, classes=entries)))}
    assert labels == {"від підкласу «The Hexblade»"}


def test_a_slug_twin_from_another_book_is_not_the_record(rules) -> None:  # noqa: ANN001
    """`tcoe/class/fighter` — опційні вміння TCoE: не можна підставити замість класу PHB за слагом."""
    fake = Rules(rules, {"phb-2014/class/fighter": _row("tcoe/class/fighter", _note("optional"))})
    assert _found(make_character(fake)) == []


def test_the_overlay_alias_does_not_leak_into_classes(rules, tmp_data: Path) -> None:  # noqa: ANN001
    folder = tmp_data / "tcoe"
    folder.mkdir()
    row = {"id": "tcoe/class/fighter", "effects": {"format": 1, "grants": [_note("x")], "coverage": "full"}}
    (folder / "class.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    overlay = BookEffectsOverlay(tmp_data)
    assert overlay.lookup("phb-2014/class/fighter") is not None  # шар шукає й за слагом (предмети)…

    class OverlayRules(Rules):
        def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
            return overlay.lookup(entry_id)

    assert _found(make_character(OverlayRules(rules, {}))) == []  # …а клас бере лише свій запис


def test_species_and_subspecies_apply_at_character_level(rules) -> None:  # noqa: ANN001
    fake = Rules(
        rules,
        {
            "phb-2014/species/elf": _row("phb-2014/species/elf", _note("trance")),
            "phb-2014/species/wood-elf": _row("phb-2014/species/wood-elf", _note("hide", 3)),
        },
    )
    character = make_character(
        fake,
        species_key="elf",
        subspecies_key="wood elf",
        classes=[CharacterClass(class_key="fighter", level=1), CharacterClass(class_key="wizard", level=2)],
    )
    entries = collect(character)
    assert [(e.source.key, e.grant.id, e.active, e.level) for e in entries] == [
        ("phb-2014/species/elf", "trance", True, 3),
        ("phb-2014/species/wood-elf", "hide", True, 3),
    ]
    assert {e.source.kind for e in entries} == {SourceKind.SPECIES}
    assert [row["source"]["line"] for row in effect_rows(entries)] == ["від виду «Elf»", "від виду «Wood Elf»"]


def test_species_keys_map_to_corpus_ids(rules) -> None:  # noqa: ANN001
    def stub(**mechanics: Any) -> Any:  # noqa: ANN401
        return SimpleNamespace(rules=SimpleNamespace(species_mechanics=lambda _key: SimpleNamespace(**mechanics)))

    halfling = stub(source_id="PHB", subrace_of="halfling", name_en="Lightfoot Halfling")
    assert species_record_ids(halfling, "lightfoot halfling") == (
        "phb-2014/species/lightfoot-halfling",
        "phb-2014/species/lightfoot",
    )
    drow = stub(source_id="PHB", subrace_of="elf", name_en="Drow Elf")
    assert species_record_ids(drow, "drow elf")[0] == "phb-2014/species/dark-elf-drow"
    assert species_record_ids(stub(source_id="MPMM", subrace_of=None), "tabaxi") == ("motm/species/tabaxi",)
    assert species_record_ids(stub(source_id="??", subrace_of=None), "tabaxi") == ()
    assert species_record_ids(stub(source_id="PHB", subrace_of=None), "hb:hb-0123456789@1") == ()
    # Зайвий кандидат не шкодить: рядок шару береться лише для точного id.
    assert species_record_ids(make_character(rules), "high elf") == (
        "phb-2014/species/high-elf",
        "phb-2014/species/high",
    )


def test_homebrew_copies_are_not_looked_up_as_book_records(rules) -> None:  # noqa: ANN001
    fake = Rules(rules, {})
    snapshot = SimpleNamespace(key="hb:hb-0123456789@1", category="subclass", data={}, name_uk="Х", name_en="X")
    character = make_character(
        fake,
        classes=[CharacterClass(class_key="warlock", level=3, subclass_key="hb:hb-0123456789@1")],
        homebrew_rules=(snapshot,),
    )
    collect(character)
    assert fake.asked == ["phb-2014/class/warlock"]


def test_a_class_row_moves_numbers_on_the_sheet(rules, calculator) -> None:  # noqa: ANN001
    speed = {"id": "fast", "type": "speed", "movement": "walk", "mode": "bonus", "value": 10, "level": 3}
    fake = Rules(rules, {"phb-2014/class/fighter": _row("phb-2014/class/fighter", speed)})
    low = calculator.compute(make_character(fake, classes=[CharacterClass(class_key="fighter", level=2)]))
    high = calculator.compute(make_character(fake, classes=[CharacterClass(class_key="fighter", level=3)]))
    assert high.speed == low.speed + 10


def test_a_custom_language_has_words_on_the_sheet(rules) -> None:  # noqa: ANN001
    druidic = {"id": "druidic", "type": "proficiency", "category": "language"}
    druidic["keys"] = [{"custom": {"name_en": "Druidic", "name_uk": "Друїдська"}}]
    fake = Rules(rules, {"phb-2014/class/wizard": _row("phb-2014/class/wizard", druidic)})
    character = make_character(fake, classes=[CharacterClass(class_key="wizard", level=1)])
    rows = effect_rows(collect(character))
    assert [(row["text"], row["source"]["line"]) for row in rows] == [("Володіння: Друїдська", "від класу «Wizard»")]


def test_overlay_rows_may_describe_a_class_or_subclass() -> None:
    """Рядок шару — блок усього запису; запис homebrew класу так не може (його ефекти — у вміннях)."""
    block = {"format": 1, "grants": [_note("x")], "coverage": "full"}
    for category in ("class", "subclass", "species"):
        assert rule_problems({"category": category, "data": {"effects": block}}, overlay=True) == []
    assert rule_problems({"category": "class", "data": {"effects": block}}) != []
    assert rule_problems({"category": "spell", "data": {"effects": block}}, overlay=True) != []


def test_the_sheet_hides_class_effects_of_higher_levels(rules) -> None:  # noqa: ANN001
    """Уміння 5 рівня в Воїна 3 не захаращує лист сірим рядком (вміння ще далеко)."""
    fake = Rules(rules, {"phb-2014/class/fighter": _row("phb-2014/class/fighter", _note("f1", 1), _note("f5", 5))})
    character = make_character(fake, classes=[CharacterClass(class_key="fighter", level=3)])
    assert [row["id"] for row in effect_rows(collect(character))] == ["f1"]


def test_natural_recovery_belongs_to_the_circle_of_the_land() -> None:
    import pytest
    from dndsheet.compendium.infrastructure.mechanics_index import JsonMechanicsRepository

    rules = JsonMechanicsRepository()
    if not rules.available():
        pytest.skip("немає індексу механік")
    from dndsheet.characters.domain.services.feature_resources import resources_for

    def keys(subclass: str | None) -> set[str]:
        druid = CharacterClass(class_key="druid", level=2, subclass_key=subclass)
        return {resource.key for resource in resources_for(make_character(rules, classes=[druid]), {})}

    assert "druid:natural-recovery" in keys("phb-2014/subclass/circle-of-the-land")
    assert "druid:natural-recovery" not in keys("phb-2014/subclass/circle-of-the-moon")


def test_a_subrace_from_another_book_drops_the_parent_row() -> None:
    """Тифлінг MTF замінює «Пекельну спадщину» PHB: рядок виду з PHB не діє, лише підраси (і навпаки — PHB+PHB діють обидва)."""
    from dndsheet.characters.domain.services.effect_modifiers import _species_keys

    books = {"tiefling": "PHB", "asmodeus tiefling": "MTF", "hill dwarf": "PHB", "dwarf": "PHB"}

    def character(species: str, subspecies: str) -> Any:  # noqa: ANN401
        rules = SimpleNamespace(species_mechanics=lambda key: SimpleNamespace(source_id=books[key], subrace_of=None))
        return SimpleNamespace(rules=rules, species_key=species, subspecies_key=subspecies)

    assert _species_keys(character("tiefling", "asmodeus tiefling")) == ("asmodeus tiefling",)
    assert _species_keys(character("dwarf", "hill dwarf")) == ("dwarf", "hill dwarf")
