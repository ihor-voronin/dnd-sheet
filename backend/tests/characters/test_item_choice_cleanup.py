"""Вибір для ефекту предмета зникає разом із предметом (а не «згадується», коли той самий предмет додадуть знову)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from dndsheet.characters.domain.inventory import Inventory, InventoryItem
from dndsheet.compendium.domain.effects import Effects
from helpers import make_character

ITEM = "x/item/armor-of-vulnerability"
KEY = f"{ITEM}#resist"
BLOCK = {
    "format": 1,
    "active": "equipped",
    "coverage": "full",
    "grants": [{"id": "resist", "type": "defense", "mode": "resistance", "choose": {"count": 1, "from": "any"}}],
}


class Rules:
    def __init__(self, base: Any) -> None:  # noqa: ANN401
        self.base = base

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        return SimpleNamespace(id=ITEM, effects=Effects.from_json(BLOCK)) if entry_id == ITEM else None

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def _armor() -> InventoryItem:
    return InventoryItem(name_en="Armor of Vulnerability", entry_id=ITEM, equipped=True)


def test_removing_the_last_such_item_forgets_its_choice(rules) -> None:  # noqa: ANN001
    character = make_character(Rules(rules), inventory=Inventory(items=(_armor(), InventoryItem(name_en="Rope"))))
    character.set_effect_choice(KEY, ["piercing"])
    character.remove_item(1)  # мотузка: вибір не чіпаємо
    assert character.effect_choices == {KEY: ("piercing",)}
    character.remove_item(0)
    assert KEY not in character.effect_choices


def test_a_second_copy_keeps_the_choice(rules) -> None:  # noqa: ANN001
    character = make_character(Rules(rules), inventory=Inventory(items=(_armor(), _armor())))
    character.set_effect_choice(KEY, ["fire"])
    character.remove_item(0)
    assert character.effect_choices == {KEY: ("fire",)}
