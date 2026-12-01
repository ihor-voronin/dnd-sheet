"""Заряди предметів (фаза 2b): максимум з ефектів, витрата й правка вручну, відновлення на відпочинку."""

from __future__ import annotations

import random
from types import SimpleNamespace
from typing import Any

import pytest
from dndsheet.characters.api.serializers import _charges
from dndsheet.characters.domain.inventory import Inventory, InventoryItem
from dndsheet.characters.domain.services.rest import RestService
from dndsheet.compendium.domain.effects import Effects
from dndsheet.shared.errors import ValidationError
from helpers import make_character


def _charges_block(on: str, amount: Any = None, maximum: int = 7, empty: str | None = None) -> dict[str, Any]:  # noqa: ANN401
    recharge = {"on": on, **({"amount": amount} if amount is not None else {})}
    return {"max": maximum, "recharge": recharge, **({"on_empty": empty} if empty else {})}


class Rules:
    def __init__(self, base: Any, charges: dict[str, dict[str, Any]]) -> None:  # noqa: ANN401
        self.base = base
        self.charges = charges

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        block = self.charges.get(entry_id)
        if block is None:
            return None
        effects = Effects.from_json(
            {"format": 1, "grants": [], "coverage": "full", "active": "carried", "charges": block}
        )
        return SimpleNamespace(id=entry_id, effects=effects, item_base=None, magic_bonus=0)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


ITEMS = {
    "x/item/wand": _charges_block("dawn", "1d6+1", empty="к20: на 1 розсипається"),
    "x/item/ring": _charges_block("long", "all", maximum=3),
    "x/item/cloak": _charges_block("short", 2, maximum=4),
    "x/item/beads": _charges_block("never", maximum=5),
    "x/item/idol": _charges_block("special", maximum=2),
}


def _character(rules: Any, **used: int) -> Any:  # noqa: ANN401
    items = tuple(
        InventoryItem(
            name_en=key.rsplit("/", 1)[-1].title(), entry_id=key, charges_used=used.get(key.rsplit("/", 1)[-1], 0)
        )
        for key in ITEMS
    )
    return make_character(Rules(rules, ITEMS), inventory=Inventory(items=items))


def test_charges_come_from_the_items_effects_and_stay_within_them(rules) -> None:  # noqa: ANN001
    character = _character(rules)
    wand = character.inventory.items[0]
    assert character.item_charges(wand)["max"] == 7
    character.update_item(0, {"charges_used": 7})
    assert character.inventory.items[0].charges_used == 7
    with pytest.raises(ValidationError, match="зарядів усього 7"):
        character.update_item(0, {"charges_used": 8})
    with pytest.raises(ValidationError, match="ціле ≥ 0"):
        InventoryItem(name_en="Wand", charges_used=-1)
    plain = make_character(rules, inventory=Inventory(items=(InventoryItem(name_en="Rope"),)))
    assert plain.item_charges(plain.inventory.items[0]) is None
    with pytest.raises(ValidationError, match="зарядів усього 0"):
        plain.update_item(0, {"charges_used": 1})


def test_a_long_rest_rolls_dawn_dice_and_restores_long_and_short(rules) -> None:  # noqa: ANN001
    character = _character(rules, wand=7, ring=3, cloak=4, beads=5, idol=2)
    report = RestService(rng=random.Random(7)).long_rest(character)
    used = {item.name_en: item.charges_used for item in character.inventory.items}
    rolled = 7 - used["Wand"]
    assert 2 <= rolled <= 7
    assert (used["Ring"], used["Cloak"], used["Beads"], used["Idol"]) == (0, 2, 5, 2)
    assert f"Wand: +{rolled} (1d6+1: {rolled})" in report.items_recharged
    assert "Ring: +3" in report.items_recharged and "Cloak: +2" in report.items_recharged


def test_a_short_rest_restores_only_short_charges(rules) -> None:  # noqa: ANN001
    character = _character(rules, wand=3, cloak=1)
    report = RestService(rng=random.Random(1)).short_rest(character)
    used = {item.name_en: item.charges_used for item in character.inventory.items}
    assert (used["Wand"], used["Cloak"]) == (3, 0)
    assert report.items_recharged == ("Cloak: +1",)


def test_the_sheet_says_how_many_are_left_and_how_they_come_back(rules) -> None:  # noqa: ANN001
    character = _character(rules, wand=7, beads=1)
    rows = {item.name_en: _charges(character, item) for item in character.inventory.items}
    assert rows["Wand"] == {
        "max": 7,
        "used": 7,
        "left": 0,
        "recharge": "+1d6+1 на світанку (на тривалому відпочинку)",
        "on_empty": "к20: на 1 розсипається",
    }
    assert rows["Ring"]["recharge"] == "усі на тривалому відпочинку"
    assert rows["Beads"]["recharge"] == "не відновлюються"
    assert rows["Idol"]["recharge"].startswith("відновлюються за умовою")
    assert _charges(make_character(rules), InventoryItem(name_en="Rope")) is None


def test_mcp_shows_charges_and_magic_bonus() -> None:
    from dndsheet.assistant.shaping import summary

    charges = {"max": 7, "used": 2, "left": 5, "recharge": "+1d6+1 на світанку", "on_empty": None}
    sheet = {"inventory": {"items": [{"name_en": "Wand", "magic_bonus": 1, "charges": charges}, {"name_en": "Rope"}]}}
    wand, rope = summary(sheet)["items"]
    assert (wand["charges"], wand["magic_bonus"]) == ("5/7, +1d6+1 на світанку", 1)
    assert "charges" not in rope and "magic_bonus" not in rope
