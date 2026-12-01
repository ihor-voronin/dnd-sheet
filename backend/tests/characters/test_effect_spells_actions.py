"""Закляття, дії й лічильники з ефектів предметів і рис (фаза 2c)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from dndsheet.characters.api.serializers import _effect_actions, spells
from dndsheet.characters.application.rows import spell_rows
from dndsheet.characters.domain.inventory import Inventory, InventoryItem
from dndsheet.characters.domain.services.feature_resources import LONG, SHORT, resources_for
from dndsheet.compendium.domain.effects import Effects
from dndsheet.shared.kernel import Ability, AbilityScore
from dndsheet.sheets.application.build_document import _spell_value
from dndsheet.sheets.domain.labels import spell_level_label
from helpers import make_character


class Rules:
    def __init__(self, base: Any, grants: list[dict[str, Any]], active: str = "carried") -> None:  # noqa: ANN401
        self.base = base
        self.grants = grants
        self.active = active

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        if entry_id != "x/item/wand":
            return None
        block = {
            "format": 1,
            "grants": self.grants,
            "coverage": "full",
            "active": self.active,
            "charges": {"max": 7, "recharge": {"on": "dawn", "amount": "1d6+1"}},
        }
        return SimpleNamespace(id=entry_id, effects=Effects.from_json(block), item_base=None, magic_bonus=0)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def _character(rules: Any, *grants: dict[str, Any], attuned: bool = True, active: str = "carried") -> Any:  # noqa: ANN401
    scores = {ability: AbilityScore(10) for ability in Ability} | {
        Ability.STR: AbilityScore(16),
        Ability.CON: AbilityScore(14),
    }
    item = InventoryItem(name_en="Wand", entry_id="x/item/wand", attuned=attuned, equipped=attuned)
    return make_character(Rules(rules, list(grants), active), inventory=Inventory(items=(item,)), abilities=scores)


FIREBALL = {
    "id": "fb",
    "type": "spell",
    "spell": {"name_en": "Fireball"},
    "cast_level": 3,
    "cost": {"charges": 1},
    "dc": 15,
}
DOOR = {"id": "door", "type": "spell", "spell": {"name_en": "Dimension Door"}, "uses": 1, "per": "dawn"}
BREATH = {
    "id": "breath",
    "type": "action",
    "name": "Подих",
    "text": "Конус вогню.",
    "activation": "action",
    "uses": "proficiency_bonus",
    "per": "short",
    "save": {"ability": "dex", "dc": "8+prof+con"},
    "damage": {"dice": "2d6", "type": "fire", "add": "str"},
    "range": "конус 15 фт",
}
RAM = {
    "id": "ram",
    "type": "action",
    "name": "Таран",
    "text": "x",
    "activation": "action",
    "cost": {"charges": 1},
    "attack": {"bonus": 7},
    "damage": {"dice": "2d10", "type": "force"},
}


def test_an_item_spell_is_its_own_row_with_cost_dc_and_source(rules, calculator) -> None:  # noqa: ANN001
    character = _character(rules, FIREBALL, DOOR)
    computed = calculator.compute(character)
    rows = {row.name_en: row for row in spell_rows(character, computed) if row.source == "effect"}
    fire = rows["Fireball"]
    assert (fire.level, fire.fixed_dc, fire.always_prepared) == (3, 15, True)
    assert fire.note == "1 заряд · КС 15 · від предмета «Wand»"
    assert rows["Dimension Door"].level == -1 and "1 раз(и) на світанок" in rows["Dimension Door"].note
    payload = {row["name_en"]: row for row in spells(character, computed)}
    assert payload["Fireball"]["dc"] == 15 and payload["Dimension Door"]["level"] is None


def test_an_unattuned_item_gives_no_spells(rules, calculator) -> None:  # noqa: ANN001
    character = _character(rules, FIREBALL, attuned=False, active="attuned")
    assert not [row for row in spell_rows(character, calculator.compute(character)) if row.source == "effect"]


def test_uses_become_counters_reset_by_rests(rules) -> None:  # noqa: ANN001
    character = _character(rules, DOOR, BREATH)
    found = {item.key: item for item in resources_for(character, {}) if item.class_key == "effect"}
    door, breath = found["effect:x/item/wand:door"], found["effect:x/item/wand:breath"]
    assert (door.total, door.recharge, door.action, door.class_name) == (1, LONG, "action", "Wand")
    assert (breath.total, breath.recharge, breath.name_en) == (2, SHORT, "Подих")


def test_actions_come_with_their_numbers(rules, calculator) -> None:  # noqa: ANN001
    character = _character(rules, BREATH, RAM)
    rows = {row["name"]: row for row in _effect_actions(character, calculator.compute(character))}
    breath, ram = rows["Подих"], rows["Таран"]
    assert breath["save"] == {"ability": "dex", "dc": 12}  # 8 + 2 + СТА 2
    assert breath["damage"] == {"dice": "2d6+3", "type": "fire"}  # + СИЛ 3
    assert breath["resource_key"] == "effect:x/item/wand:breath" and breath["attack_bonus"] is None
    assert (ram["attack_bonus"], ram["cost_charges"], ram["save"]) == (7, 1, None)
    assert ram["source"] == "від предмета «Wand»"


def test_own_dc_and_ability_attack(rules, calculator) -> None:  # noqa: ANN001
    zap = {
        "id": "z",
        "type": "action",
        "name": "Іскра",
        "text": "x",
        "activation": "bonus",
        "attack": {"ability": "str"},
        "save": {"ability": "con", "dc": "own"},
    }
    character = _character(rules, zap)
    row = _effect_actions(character, calculator.compute(character))[0]
    assert row["attack_bonus"] == 5 and row["save"]["dc"] is None  # воїн без заклять — КС персонажа немає


def test_the_pdf_names_item_spells() -> None:
    row = SimpleNamespace(
        level=-1,
        custom=False,
        class_key=None,
        source="effect",
        note="1 заряд · від предмета «Wand»",
        always_prepared=True,
        prepared=True,
    )
    assert _spell_value(row) == "закляття · 1 заряд · від предмета «Wand»"
    assert _spell_value(SimpleNamespace(**{**row.__dict__, "note": ""})) == "закляття"
    assert spell_level_label(3).uk == "3 рівня"
