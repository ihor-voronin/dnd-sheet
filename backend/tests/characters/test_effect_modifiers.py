"""Ефекти записів на листі (фаза 1): книжкові предмети з шару content/effects, складання, умови предмета."""

from __future__ import annotations

from typing import Any

import pytest
from dndsheet.characters.domain.inventory import Inventory, InventoryItem, ItemKind
from dndsheet.characters.domain.services.effect_modifiers import collect
from dndsheet.compendium.infrastructure.effects_overlay import BookEffectsOverlay
from dndsheet.shared.kernel import Ability, AbilityScore, Skill
from helpers import make_character

OVERLAY = BookEffectsOverlay()
CLOAK = "dmg-2014/item/cloak-of-protection"


class EffectRules:
    """Правила тестів плюс шар ефектів книг."""

    def __init__(self, base: Any) -> None:  # noqa: ANN401
        self.base = base

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        return OVERLAY.lookup(entry_id)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


@pytest.fixture(autouse=True)
def _overlay() -> None:
    if OVERLAY.lookup(CLOAK) is None:
        pytest.skip("немає шару ефектів (content/effects)")


def _item(slug: str, *, equipped: bool = True, attuned: bool = True, **extra: Any) -> InventoryItem:  # noqa: ANN401
    return InventoryItem(
        name_en=slug.replace("-", " ").title(),
        entry_id=f"dmg-2014/item/{slug}",
        equipped=equipped,
        attuned=attuned,
        **extra,
    )


def _character(rules: Any, *items: InventoryItem, **extra: Any) -> Any:  # noqa: ANN401
    return make_character(EffectRules(rules), inventory=Inventory(items=tuple(items)), **extra)


def test_an_attuned_cloak_adds_to_armor_class_and_every_save(rules, calculator) -> None:  # noqa: ANN001
    plain = calculator.compute(make_character(rules))
    sheet = calculator.compute(_character(rules, _item("cloak-of-protection")))
    assert sheet.armor_class == plain.armor_class + 1
    assert ("from:Cloak Of Protection", 1) in [(part.label, part.value) for part in sheet.armor_class_parts]
    assert all(sheet.saving_throws[a] == plain.saving_throws[a] + 1 for a in Ability)
    assert [(e.grant.id, e.active) for e in sheet.effects] == [("ac", True), ("saves", True)]


def test_an_unattuned_cloak_does_nothing_and_says_why(rules, calculator) -> None:  # noqa: ANN001
    plain = calculator.compute(make_character(rules))
    sheet = calculator.compute(_character(rules, _item("cloak-of-protection", attuned=False)))
    assert sheet.armor_class == plain.armor_class
    assert {e.reason for e in sheet.effects} == {"діє, коли налаштуєте"}
    carried = calculator.compute(_character(rules, _item("cloak-of-protection", equipped=False, attuned=False)))
    assert carried.armor_class == plain.armor_class


def test_the_same_item_twice_counts_once_but_two_items_stack(rules, calculator) -> None:  # noqa: ANN001
    plain = calculator.compute(make_character(rules))
    twice = calculator.compute(_character(rules, _item("cloak-of-protection"), _item("cloak-of-protection")))
    assert twice.armor_class == plain.armor_class + 1
    both = calculator.compute(_character(rules, _item("cloak-of-protection"), _item("ring-of-protection")))
    assert both.armor_class == plain.armor_class + 2
    assert both.saving_throws[Ability.WIS] == plain.saving_throws[Ability.WIS] + 2


def test_gauntlets_set_strength_only_when_higher(rules, calculator) -> None:  # noqa: ANN001
    weak = calculator.compute(_character(rules, _item("gauntlets-of-ogre-power")))
    assert weak.abilities[Ability.STR].total == 19 and weak.ability_modifiers[Ability.STR] == 4
    strong_scores = {ability: AbilityScore(10) for ability in Ability} | {Ability.STR: AbilityScore(20)}
    strong = calculator.compute(_character(rules, _item("gauntlets-of-ogre-power"), abilities=strong_scores))
    assert strong.abilities[Ability.STR].total == 20


def test_bracers_need_no_armor_and_no_shield(rules, calculator) -> None:  # noqa: ANN001
    plain = calculator.compute(make_character(rules))
    bare = calculator.compute(_character(rules, _item("bracers-of-defense")))
    assert bare.armor_class == plain.armor_class + 2
    shield = InventoryItem(name_en="Shield", kind=ItemKind.SHIELD, equipped=True)
    with_shield = calculator.compute(_character(rules, _item("bracers-of-defense"), shield))
    plain_shield = calculator.compute(make_character(rules, inventory=Inventory(items=(shield,))))
    assert with_shield.armor_class == plain_shield.armor_class


def test_a_luckstone_adds_to_checks_initiative_and_saves(rules, calculator) -> None:  # noqa: ANN001
    plain = calculator.compute(make_character(rules))
    lucky = calculator.compute(_character(rules, _item("stone-of-good-luck-luckstone")))
    assert all(lucky.skills[s] == plain.skills[s] + 1 for s in Skill)
    assert lucky.initiative == plain.initiative + 1
    assert lucky.passive_perception == plain.passive_perception + 1
    assert lucky.saving_throws[Ability.CON] == plain.saving_throws[Ability.CON] + 1


def test_effects_without_numbers_yet_are_listed(rules) -> None:  # noqa: ANN001
    character = _character(rules, _item("goggles-of-night"), _item("winged-boots"))
    kinds = [(e.label, e.grant.kind, e.active) for e in collect(character)]
    assert ("Goggles Of Night", "sense", True) in kinds
    assert ("Winged Boots", "speed", True) in kinds


def test_basic_rules_copies_find_the_dmg_row() -> None:
    assert OVERLAY.lookup("basic-rules-2014/item/cloak-of-protection").id == CLOAK
    assert OVERLAY.lookup("nope/item/cloak-of-protection") is not None
    assert OVERLAY.lookup("phb-2014/feat/alert") is None


def test_the_sheet_says_what_each_effect_does_and_who_gave_it(rules, calculator) -> None:  # noqa: ANN001
    from dndsheet.characters.api.effects_text import effect_rows

    sheet = calculator.compute(
        _character(rules, _item("cloak-of-protection"), _item("bracers-of-defense", attuned=False))
    )
    rows = effect_rows(sheet.effects)
    assert [(row["text"], row["active"]) for row in rows] == [
        ("КЗ +1", True),
        ("+1 до усіх рятівних кидків", True),
        ("КЗ +2 без броні й щита", False),
    ]
    assert rows[0]["source"]["line"] == "від предмета «Cloak Of Protection»"
    assert rows[2]["reason"] == "діє, коли налаштуєте"
