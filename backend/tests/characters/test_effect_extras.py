"""Ефекти записів, крім доданків: володіння, чуття, швидкості, захисти, примітки, база КЗ (фаза 1b)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from dndsheet.characters.api.effects_text import describe, note_line
from dndsheet.characters.api.print_view import _senses
from dndsheet.characters.api.serializers import _effect_notes
from dndsheet.characters.domain.inventory import Inventory, InventoryItem, ItemKind
from dndsheet.characters.domain.proficiencies import ProficiencyKind
from dndsheet.compendium.domain.effects import Effects
from dndsheet.shared.kernel import Ability, AbilityScore, Skill
from helpers import make_character


class Rules:
    """Правила тестів + ефекти книжкових записів, заданих тут же (id → ефекти)."""

    def __init__(self, base: Any, records: dict[str, list[dict[str, Any]]]) -> None:  # noqa: ANN401
        self.base = base
        self.records = records

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        grants = self.records.get(entry_id)
        if grants is None:
            return None
        block = {"format": 1, "grants": grants, "coverage": "full", "active": "carried"}
        return SimpleNamespace(id=entry_id, effects=Effects.from_json(block))

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def _with(rules: Any, *grants: dict[str, Any], armor: bool = False, shield: bool = False, **extra: Any) -> Any:  # noqa: ANN401
    items = [InventoryItem(name_en="Trinket", entry_id="x/item/trinket")]
    if armor:
        items.append(InventoryItem(name_en="Leather Armor", kind=ItemKind.ARMOR, armor_base=11, equipped=True))
    if shield:
        items.append(InventoryItem(name_en="Shield", kind=ItemKind.SHIELD, equipped=True))
    return make_character(
        Rules(rules, {"x/item/trinket": list(grants)}), inventory=Inventory(items=tuple(items)), **extra
    )


def test_proficiencies_from_an_item_count_everywhere(rules, calculator) -> None:  # noqa: ANN001
    character = _with(
        rules,
        {"id": "h", "type": "proficiency", "category": "armor", "keys": ["heavy"]},
        {"id": "s", "type": "proficiency", "category": "skill", "keys": ["stealth"], "degree": "expertise"},
        {"id": "a", "type": "proficiency", "category": "skill", "keys": ["arcana"], "degree": "half"},
        {"id": "l", "type": "proficiency", "category": "language", "keys": ["draconic"]},
    )
    owned = character.all_proficiencies()
    assert owned.has(ProficiencyKind.ARMOR, "heavy") and owned.has(ProficiencyKind.LANGUAGE, "draconic")
    assert [source.key for source in owned.sources(ProficiencyKind.LANGUAGE, "draconic")] == ["x/item/trinket"]
    sheet = calculator.compute(character)
    assert sheet.skills[Skill.STEALTH] == 4 and sheet.skill_expertise[Skill.STEALTH]  # +0 СПР, 2 × 2
    assert sheet.skills[Skill.ARCANA] == 1  # ½ від 2


def test_senses_take_the_best_and_a_bonus_needs_a_sense(rules, calculator) -> None:  # noqa: ANN001
    sheet = calculator.compute(
        _with(
            rules,
            {"id": "d", "type": "sense", "sense": "darkvision", "range": 60},
            {"id": "d2", "type": "sense", "sense": "darkvision", "range": 30, "mode": "bonus"},
            {"id": "t", "type": "sense", "sense": "tremorsense", "range": 30, "mode": "bonus"},
            {"id": "s", "type": "sense", "sense": "truesight", "range": 10},
        )
    )
    assert (sheet.darkvision, sheet.tremorsense, sheet.truesight) == (90, 0, 10)


def test_speeds_set_equal_walk_and_bonus(rules, calculator) -> None:  # noqa: ANN001
    sheet = calculator.compute(
        _with(
            rules,
            {"id": "w", "type": "speed", "movement": "walk", "mode": "set", "value": 40},
            {"id": "f", "type": "speed", "movement": "fly", "mode": "equal_walk"},
            {"id": "s", "type": "speed", "movement": "swim", "mode": "set", "value": 20},
            {"id": "s2", "type": "speed", "movement": "swim", "mode": "bonus", "value": 10},
            {"id": "c", "type": "speed", "movement": "climb", "mode": "bonus", "value": 10},
        )
    )
    assert sheet.speed == 40
    assert sheet.speeds == {"fly": 40, "swim": 30}


def test_defenses_join_the_species_ones(rules, calculator) -> None:  # noqa: ANN001
    sheet = calculator.compute(
        _with(
            rules,
            {"id": "r", "type": "defense", "mode": "resistance", "damage": ["fire", "cold"]},
            {"id": "r2", "type": "defense", "mode": "resistance", "damage": ["fire"]},
            {"id": "i", "type": "defense", "mode": "immunity", "damage": ["poison"], "conditions": ["poisoned"]},
            {"id": "v", "type": "defense", "mode": "vulnerability", "damage": ["radiant"]},
        )
    )
    assert set(sheet.resistances) >= {"fire", "cold"} and list(sheet.resistances).count("fire") == 1
    assert (sheet.immunities, sheet.condition_immunities, sheet.vulnerabilities) == (
        ("poison",),
        ("poisoned",),
        ("radiant",),
    )


def test_an_armor_class_base_wins_only_when_it_is_better(rules, calculator) -> None:  # noqa: ANN001
    dex = {ability: AbilityScore(10) for ability in Ability} | {Ability.DEX: AbilityScore(14)}
    base = {"id": "b", "type": "armor_class", "mode": "base", "value": 13, "add": ["dex"]}
    bare = calculator.compute(_with(rules, base, abilities=dex))
    assert bare.armor_class == 15 and bare.armor_class_parts[0].label == "from:Trinket"
    armored = calculator.compute(_with(rules, base, armor=True, abilities=dex))
    assert armored.armor_class == 15  # 13 + 2 краще за шкіряну 11 + 2
    only_bare = {**base, "when": ["unarmored"]}
    assert calculator.compute(_with(rules, only_bare, armor=True, abilities=dex)).armor_class == 13
    capped = {**base, "add": ["dex", "wis"], "max_dex": 1, "when": ["no_shield"]}
    with_shield = calculator.compute(_with(rules, capped, shield=True, abilities=dex))
    assert with_shield.armor_class == 14  # без броні 10 + 2, щит +2; база вимагає без щита
    no_shield = calculator.compute(_with(rules, capped, abilities=dex))
    assert no_shield.armor_class == 14 and [p.label for p in no_shield.armor_class_parts] == [
        "from:Trinket",
        "dexterity",
        "ability:wis",
    ]


def test_notes_and_advantage_land_on_their_place(rules, calculator) -> None:  # noqa: ANN001
    sheet = calculator.compute(
        _with(
            rules,
            {"id": "n1", "type": "note", "place": "armor_class", "text": "+2 проти дальніх атак"},
            {"id": "n2", "type": "note", "place": "speed", "text": "Без перевантаження"},
            {"id": "a", "type": "advantage", "on": "skill:stealth", "against": "щоб сховатися"},
        )
    )
    assert _effect_notes(sheet, "armor_class") == ["+2 проти дальніх атак — від предмета «Trinket»"]
    assert _effect_notes(sheet, "senses") == ["Без перевантаження — від предмета «Trinket»"]
    assert _effect_notes(sheet, "rolls") == ["Перевага: Скритність (щоб сховатися) — від предмета «Trinket»"]
    assert note_line(sheet.effect_notes[0][1]).startswith("+2")


def test_defense_words_are_ukrainian() -> None:
    block = {
        "format": 1,
        "coverage": "full",
        "grants": [
            {"id": "i", "type": "defense", "mode": "immunity", "damage": ["poison"], "conditions": ["frightened"]}
        ],
    }
    assert describe(Effects.from_json(block).grants[0]) == "Імунітет: отрута, переляканий"


def test_print_shows_new_senses_speeds_and_immunities() -> None:
    sheet = {
        "tremorsense": 30,
        "truesight": 10,
        "speeds": {"fly": 40},
        "immunities": ["poison"],
        "vulnerabilities": ["radiant"],
        "condition_immunities": ["frightened"],
        "effects": [{"active": True, "kind": "note", "text": "x", "source": {"line": "від предмета «Y»"}}],
    }
    assert _senses(sheet) == [
        ("Відчуття вібрацій", "30 фт"),
        ("Істинний зір", "10 фт"),
        ("Політ", "40 фт"),
        ("Імунітет", "отрута"),
        ("Вразливість", "сяйво"),
        ("Імунітет до станів", "переляканий"),
    ]
