"""Магічні предмети з бонусом (фаза 2a): броня й щит — до КЗ, зброя — до атаки й урону, база з шару ефектів."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from dndsheet.api.app import create_app
from dndsheet.characters.domain.inventory import Inventory, InventoryItem, ItemKind
from dndsheet.compendium.infrastructure.effects_overlay import BookEffectsOverlay
from dndsheet.shared.errors import ValidationError
from fastapi.testclient import TestClient
from helpers import make_character

OVERLAY = BookEffectsOverlay()


class EffectRules:
    def __init__(self, base: Any) -> None:  # noqa: ANN401
        self.base = base

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        return OVERLAY.lookup(entry_id)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def test_the_bonus_comes_from_the_field_or_the_name() -> None:
    assert InventoryItem(name_en="Longsword +2").effective_magic_bonus == 2
    assert InventoryItem(name_en="Shield, +1").effective_magic_bonus == 1
    assert InventoryItem(name_en="Rope").effective_magic_bonus == 0
    assert InventoryItem(name_en="Blade", magic_bonus=3).effective_magic_bonus == 3
    with pytest.raises(ValidationError, match="магічний бонус"):
        InventoryItem(name_en="Blade", magic_bonus=4)


def test_magic_armor_and_shield_add_to_armor_class(rules, calculator) -> None:  # noqa: ANN001
    plate = InventoryItem(name_en="Plate", kind=ItemKind.ARMOR, armor_base=18, dex_cap=0, equipped=True)
    shield = InventoryItem(name_en="Shield", kind=ItemKind.SHIELD, equipped=True)
    plain = calculator.compute(make_character(rules, inventory=Inventory(items=(plate, shield))))
    magic = calculator.compute(
        make_character(
            rules,
            inventory=Inventory(items=(_with(plate, 1), _with(shield, 2))),
        )
    )
    assert magic.armor_class == plain.armor_class + 3
    labels = [part.label for part in magic.armor_class_parts]
    assert "magic:Plate" in labels and "magic:Shield" in labels


def _with(item: InventoryItem, bonus: int) -> InventoryItem:
    from dataclasses import replace

    return replace(item, magic_bonus=bonus)


def test_a_book_item_with_a_base_becomes_real_armor(rules, calculator) -> None:  # noqa: ANN001
    if OVERLAY.lookup("dmg-2014/item/dwarven-plate") is None:
        pytest.skip("немає шару ефектів")
    character = make_character(EffectRules(rules))
    character.add_item(InventoryItem(name_en="Dwarven Plate", entry_id="dmg-2014/item/dwarven-plate", equipped=True))
    item = character.inventory.items[-1]
    assert (item.kind, item.armor_base, item.dex_cap, item.magic_bonus) == (ItemKind.ARMOR, 18, 0, 2)
    assert calculator.compute(character).armor_class == 20
    shield = make_character(EffectRules(rules))
    shield.add_item(InventoryItem(name_en="Sentinel Shield", entry_id="dmg-2014/item/sentinel-shield", equipped=True))
    assert shield.inventory.items[-1].kind is ItemKind.SHIELD
    plain = make_character(EffectRules(rules))
    plain.add_item(InventoryItem(name_en="Rope", entry_id="phb-2014/item/rope"))
    assert plain.inventory.items[-1].kind is ItemKind.GEAR


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DNDSHEET_DATA_DIR", str(Path(tmp_path_factory.mktemp("magic")) / "var"))
        patch.setenv("DNDSHEET_AUTH", "off")
        app = create_app()
        if not app.state.golden_cases:
            pytest.skip("немає корпусу механік")
        with TestClient(app) as test_client:
            yield test_client


def test_a_magic_weapon_adds_to_attack_and_damage(client: TestClient) -> None:
    from dataclasses import replace

    case = next(item for item in client.app.state.golden_cases if item.key == "fighter-1")  # type: ignore[attr-defined]
    client.app.state.characters.save(replace(case.character, id="magic-1"))  # type: ignore[attr-defined]
    before = {row["name_en"]: row for row in client.get("/api/v1/characters/magic-1").json()["sheet"]["attacks"]}
    added = client.post(
        "/api/v1/characters/magic-1/items",
        json={"item": {"name_en": "Longsword", "kind": "weapon", "equipped": True, "magic_bonus": 2}},
    )
    assert added.status_code == 200, added.text
    rows = [row for row in added.json()["sheet"]["attacks"] if row["name_en"].casefold() == "longsword"]
    plain = next(row for name, row in before.items() if name.casefold() == "longsword")
    assert max(row["attack_bonus"] for row in rows) == plain["attack_bonus"] + 2
    assert any(row["damage"] != plain["damage"] for row in rows)
    items = added.json()["sheet"]["inventory"]["items"]
    index = next(i for i, item in enumerate(items) if item.get("magic_bonus") == 2)
    edited = client.patch("/api/v1/characters/magic-1/items/" + str(index), json={"fields": {"magic_bonus": 0}})
    assert edited.status_code == 200, edited.text
    assert edited.json()["sheet"]["inventory"]["items"][index]["magic_bonus"] == 0
    bad = client.patch("/api/v1/characters/magic-1/items/" + str(index), json={"fields": {"magic_bonus": 5}})
    assert bad.status_code == 422


def test_a_book_weapon_takes_its_dice_from_its_base(client: TestClient) -> None:
    from dataclasses import replace

    if OVERLAY.lookup("dmg-2014/item/dwarven-thrower") is None:
        pytest.skip("немає шару ефектів")
    case = next(item for item in client.app.state.golden_cases if item.key == "fighter-1")  # type: ignore[attr-defined]
    client.app.state.characters.save(replace(case.character, id="magic-2"))  # type: ignore[attr-defined]
    added = client.post(
        "/api/v1/characters/magic-2/items",
        json={
            "item": {
                "name_en": "Dwarven Thrower",
                "kind": "gear",
                "entry_id": "dmg-2014/item/dwarven-thrower",
                "equipped": True,
                "attuned": True,
            }
        },
    )
    assert added.status_code == 200, added.text
    row = next(r for r in added.json()["sheet"]["attacks"] if r["name_en"] == "Dwarven Thrower")
    assert row["damage"].startswith("1d8+") and row.get("base_name_en", "").casefold() == "warhammer"


def test_an_item_spell_without_a_level_takes_it_from_the_book(client: TestClient) -> None:
    from dataclasses import replace

    if OVERLAY.lookup("dmg-2014/item/cape-of-the-mountebank") is None:
        pytest.skip("немає шару ефектів")
    case = next(item for item in client.app.state.golden_cases if item.key == "fighter-1")  # type: ignore[attr-defined]
    client.app.state.characters.save(replace(case.character, id="magic-3"))  # type: ignore[attr-defined]
    added = client.post(
        "/api/v1/characters/magic-3/items",
        json={
            "item": {
                "name_en": "Cape of the Mountebank",
                "entry_id": "dmg-2014/item/cape-of-the-mountebank",
                "equipped": True,
            }
        },
    )
    assert added.status_code == 200, added.text
    sheet = added.json()["sheet"]
    door = next(spell for spell in sheet["spells"] if spell["source"] == "effect")
    assert (door["name_en"], door["level"]) == ("Dimension Door", 4)
    counter = next(item for item in sheet["feature_resources"] if item["key"].startswith("effect:"))
    assert (counter["total"], counter["recharge"]) == (1, "long")
