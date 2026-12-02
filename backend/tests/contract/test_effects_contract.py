"""Контракт ефектів (`data.effects`): схема актуальна, приклади кожного виду проходять, хибні — ні.

Фікстури записів з ефектами пише homebrew (contract/fixtures/homebrew/effects-library.json); поки їх немає, тут —
власні короткі приклади кожного виду ефекту з розділу 3.2 аналізу.
"""

from __future__ import annotations

import copy
import json
import runpy
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from dndsheet.compendium.domain.effects import rule_problems
from dndsheet.compendium.domain.homebrew import check_record, library_credit

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = ROOT / "contract" / "effects.schema.json"
FIXTURES = ROOT / "contract" / "fixtures" / "homebrew" / "effects-library.json"


@pytest.fixture(scope="module")
def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _validator(schema: dict[str, Any], name: str = "effects") -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator({**schema, "$ref": f"#/$defs/{name}"})


def _effects(*grants: dict[str, Any], **extra: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"format": 1, "grants": list(grants), "coverage": "full", **extra}


GRANTS = [
    {
        "id": "asi",
        "type": "ability",
        "mode": "bonus",
        "value": 1,
        "cap": 20,
        "choose": {"count": 1, "from": ["str", "dex"]},
    },
    {"id": "gauntlets", "type": "ability", "ability": "str", "mode": "set", "value": 19},
    {"id": "tome", "type": "ability", "ability": "int", "mode": "max", "value": 22},
    {"id": "cloak-ac", "type": "armor_class", "mode": "bonus", "value": 1},
    {"id": "bracers", "type": "armor_class", "mode": "bonus", "value": 2, "when": ["unarmored", "no_shield"]},
    {"id": "hide", "type": "armor_class", "mode": "base", "value": 13, "add": ["dex"]},
    {"id": "boots", "type": "speed", "movement": "walk", "mode": "bonus", "value": 10},
    {"id": "wings", "type": "speed", "movement": "fly", "mode": "equal_walk"},
    {"id": "goggles", "type": "sense", "sense": "darkvision", "range": 60},
    {"id": "heavy", "type": "proficiency", "category": "armor", "keys": ["heavy"]},
    {"id": "thief", "type": "proficiency", "category": "skill", "keys": ["sleight_of_hand"], "degree": "expertise"},
    {"id": "tongue", "type": "proficiency", "category": "language", "choose": {"count": 2, "from": "any"}},
    {"id": "fire", "type": "defense", "mode": "resistance", "damage": ["fire"]},
    {"id": "poison", "type": "defense", "mode": "immunity", "damage": ["poison"], "conditions": ["poisoned"]},
    {"id": "saves", "type": "bonus", "target": "saving_throws", "value": 1},
    {"id": "hp", "type": "bonus", "target": "hp_per_level", "value": 1, "level": 4},
    {"id": "init", "type": "bonus", "target": "initiative", "value": "proficiency_bonus"},
    {"id": "venom", "type": "advantage", "on": "saving_throws:con", "against": "отрута"},
    {"id": "step", "type": "spell", "spell": {"name_en": "Misty Step"}, "uses": 1, "per": "long"},
    {"id": "ember", "type": "spell", "spell": {"homebrew": "hb-k3x9q2m7pa"}, "dc": "own"},
    {"id": "list", "type": "spell_list", "class": "warlock", "by_level": {"1": [{"name_en": "Burning Hands"}]}},
    {
        "id": "breath",
        "type": "action",
        "name": "Подих",
        "text": "Конус вогню.",
        "activation": "action",
        "uses": "proficiency_bonus",
        "per": "long",
        "save": {"ability": "dex", "dc": "8+prof+con"},
        "damage": {"dice": "2d6", "type": "fire"},
        "range": "конус 15 фт",
    },
    {"id": "lucky", "type": "feature", "name": "Щастя", "text": "Перекинути к20.", "uses": 3, "per": "long"},
    {"id": "ranged-ac", "type": "note", "place": "armor_class", "text": "+2 КЗ проти дальніх атак"},
    {
        "id": "haunted",
        "type": "bonus",
        "value": 2,
        "choose": {"count": 1, "from": ["passive:perception", "passive:investigation", "passive:insight"]},
    },
]


def test_the_schema_is_current_and_valid(schema: dict[str, Any]) -> None:
    generated = runpy.run_path(str(ROOT / "scripts" / "effects_schema.py"), run_name="effects_schema")["render"]()
    assert SCHEMA_PATH.read_text(encoding="utf-8") == generated, "python scripts/effects_schema.py"
    jsonschema.Draft202012Validator.check_schema(schema)
    contract = json.loads((ROOT / "contract" / "compendium-format.json").read_text(encoding="utf-8"))
    assert contract["effects"]["schema"] == SCHEMA_PATH.name


@pytest.mark.parametrize("grant", GRANTS, ids=[grant["id"] for grant in GRANTS])
def test_every_kind_of_effect_validates(schema: dict[str, Any], grant: dict[str, Any]) -> None:
    _validator(schema).validate(_effects(grant))


def test_every_kind_has_an_example(schema: dict[str, Any]) -> None:
    kinds = set(schema["$defs"]["grant"]["properties"]["type"]["enum"])
    assert kinds == {grant["type"] for grant in GRANTS}


def test_item_fields_and_charges(schema: dict[str, Any]) -> None:
    charges = {"max": 7, "recharge": {"on": "dawn", "amount": "1d6+1"}, "on_empty": "к20: на 1 руйнується."}
    _validator(schema).validate(_effects(GRANTS[19] | {"cost": {"charges": 3}}, charges=charges, active="attuned"))
    _validator(schema, "item_base").validate({"kind": "armor", "key": "plate"})
    _validator(schema, "item_base").validate({"kind": "weapon", "key": "longsword"})
    _validator(schema, "item_base").validate({"kind": "other"})
    for bad in ({"kind": "armor", "key": "longsword"}, {"kind": "other", "key": "x"}, {"kind": "shield"}):
        with pytest.raises(jsonschema.ValidationError):
            _validator(schema, "item_base").validate(bad)
    with pytest.raises(jsonschema.ValidationError):
        _validator(schema, "magic_bonus").validate(4)


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "Bad Id", "type": "note", "place": "skills", "text": "x"},
        {"id": "a", "type": "telepathy"},
        {"id": "a", "type": "ability", "mode": "bonus", "value": 1},  # ні ability, ні choose
        {"id": "a", "type": "sense", "sense": "darkvision", "range": 400},
        {"id": "a", "type": "speed", "movement": "fly", "mode": "set"},  # set без value
        {"id": "a", "type": "speed", "movement": "fly", "mode": "equal_walk", "value": 30},
        {"id": "a", "type": "proficiency", "category": "skill", "keys": ["flying"]},
        {"id": "a", "type": "proficiency", "category": "weapon", "keys": ["heavy"]},
        {"id": "a", "type": "defense", "mode": "resistance", "conditions": ["poisoned"]},
        {"id": "a", "type": "bonus", "target": "skill:flying", "value": 1},
        {"id": "a", "type": "bonus", "value": 1},  # ні target, ні choose
        {
            "id": "a",
            "type": "bonus",
            "target": "initiative",
            "value": 1,
            "choose": {"count": 1, "from": ["initiative"]},
        },
        {"id": "a", "type": "bonus", "value": 1, "choose": {"count": 1, "from": "any"}},  # лише список цілей
        {"id": "a", "type": "spell", "spell": {"name_en": "Shield"}, "uses": 1},  # uses без per
        {"id": "a", "type": "spell", "spell": {"name_en": "Shield"}, "uses": 1, "per": "long", "cost": {"charges": 1}},
        {
            "id": "a",
            "type": "action",
            "name": "x",
            "text": "y",
            "activation": "action",
            "damage": {"dice": "d7", "type": "fire"},
        },
        {"id": "a", "type": "note", "place": "skills", "text": "x", "when": "raging"},
    ],
)
def test_a_broken_effect_is_refused(schema: dict[str, Any], bad: dict[str, Any]) -> None:
    with pytest.raises(jsonschema.ValidationError):
        _validator(schema).validate(_effects(bad))


def test_charges_need_an_amount_unless_they_never_come_back(schema: dict[str, Any]) -> None:
    validator = _validator(schema)
    validator.validate(_effects(charges={"max": 3, "recharge": {"on": "never"}}))
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(_effects(charges={"max": 3, "recharge": {"on": "dawn"}}))
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(_effects(charges={"max": 3, "recharge": {"on": "never", "amount": "all"}}))


def _record(category: str, data: dict[str, Any]) -> dict[str, Any]:
    return {"id": f"homebrew/{category}/hb-k3x9q2m7pa", "category": category, "data": data}


def test_rules_the_schema_cannot_say() -> None:
    charges = {"max": 3, "recharge": {"on": "long", "amount": "all"}}
    staff = _record(
        "item",
        {
            "item_base": {"kind": "other"},
            "effects": _effects(
                {"id": "fb", "type": "spell", "spell": {"name_en": "Fireball"}, "cost": {"charges": 3}},
                charges=charges,
            ),
        },
    )
    assert rule_problems(staff) == []
    assert any(
        "charges.max" in p
        for p in rule_problems(
            copy.deepcopy(staff)
            | {
                "data": {
                    **staff["data"],
                    "effects": _effects(
                        {"id": "fb", "type": "spell", "spell": {"name_en": "Fireball"}, "cost": {"charges": 4}},
                        charges=charges,
                    ),
                }
            }
        )
    )
    assert any(
        "немає charges" in p
        for p in rule_problems(
            _record(
                "item",
                {
                    "effects": _effects(
                        {"id": "fb", "type": "spell", "spell": {"name_en": "Fireball"}, "cost": {"charges": 1}}
                    )
                },
            )
        )
    )
    assert any("magic_bonus" in p for p in rule_problems(_record("item", {"magic_bonus": 1})))
    arrows = _record("item", {"magic_bonus": 1, "item_base": {"kind": "ammunition", "key": "arrow"}})
    assert rule_problems(arrows) == []
    assert any(
        "magic_bonus" in p for p in rule_problems(_record("item", {"magic_bonus": 1, "item_base": {"kind": "other"}}))
    )
    assert any("лише в предметі" in p for p in rule_problems(_record("feat", {"effects": _effects(charges=charges)})))
    assert any("лише в предметі" in p for p in rule_problems(_record("feat", {"item_base": {"kind": "other"}})))
    assert any("не для категорії" in p for p in rule_problems(_record("spell", {"effects": _effects()})))
    assert any(
        "звузити" in p
        for p in rule_problems(
            _record(
                "item",
                {
                    "effects": _effects(
                        {"id": "a", "type": "note", "place": "skills", "text": "x", "active": "carried"},
                        active="attuned",
                    )
                },
            )
        )
    )
    twice = _record(
        "subclass",
        {
            "homebrew": {
                "format": 2,
                "features": [
                    {
                        "name": "A",
                        "level": 3,
                        "text": "a",
                        "effects": _effects({"id": "same", "type": "note", "place": "skills", "text": "x"}),
                    },
                    {
                        "name": "B",
                        "level": 6,
                        "text": "b",
                        "effects": _effects(
                            {"id": "same", "type": "note", "place": "skills", "text": "y", "level": 2}
                        ),
                    },
                ],
            },
        },
    )
    problems = rule_problems(twice)
    assert any("уже є" in p for p in problems) and any("нижчий за рівень вміння" in p for p in problems)


@pytest.mark.skipif(not FIXTURES.is_file(), reason="фікстури ефектів від homebrew ще не надійшли")
def test_the_homebrew_fixtures_follow_the_contract(schema: dict[str, Any]) -> None:
    entries = json.loads(FIXTURES.read_text(encoding="utf-8"))["entries"]
    effects, item_base, magic_bonus = (_validator(schema, name) for name in ("effects", "item_base", "magic_bonus"))
    for item in entries:
        record = item["compendium"]
        data = record.get("data") or {}
        if "effects" in data:
            effects.validate(data["effects"])
        for feature in (data.get("homebrew") or {}).get("features") or ():
            if "effects" in feature:
                effects.validate(feature["effects"])
        if "item_base" in data:
            item_base.validate(data["item_base"])
        if "magic_bonus" in data:
            magic_bonus.validate(data["magic_bonus"])
        assert rule_problems(record) == [], record["id"]
        assert check_record(record) == [], record["id"]
        library_credit(item)  # подяка відкритого матеріалу читається (ValueError — ні)
    categories = {item["category"] for item in entries}
    assert {"item", "feat", "subclass"} <= categories
    assert any(
        (f.get("effects") or {})
        for item in entries
        for f in (item["compendium"]["data"].get("homebrew") or {}).get("features") or ()
    )


REVIEW_OK = [
    {
        "id": "a",
        "type": "action",
        "name": "Кігті",
        "text": "x",
        "activation": "action",
        "damage": {"dice": "1d6", "type": "slashing", "add": "str"},
    },
    {
        "id": "b",
        "type": "action",
        "name": "Подих",
        "text": "x",
        "activation": "action",
        "damage": {"dice": "2d6", "type": "fire"},
        "level_max": 10,
    },
    {
        "id": "c",
        "type": "action",
        "name": "Подих",
        "text": "x",
        "activation": "action",
        "damage": {"dice": "3d6", "type": "fire"},
        "level": 11,
    },
    {"id": "d", "type": "feature", "name": "x", "text": "y", "uses": "level", "per": "long"},
    {"id": "e", "type": "sense", "sense": "darkvision", "range": 30, "mode": "bonus"},
    {
        "id": "f",
        "type": "action",
        "name": "x",
        "text": "y",
        "activation": "action",
        "damage": {"dice": "1d3", "type": "piercing"},
    },
]


@pytest.mark.parametrize("grant", REVIEW_OK, ids=[grant["id"] for grant in REVIEW_OK])
def test_what_homebrews_review_asked_for_validates(schema: dict[str, Any], grant: dict[str, Any]) -> None:
    _validator(schema).validate(_effects(grant))


def test_special_recharge_ammunition_and_d100(schema: dict[str, Any]) -> None:
    validator = _validator(schema)
    validator.validate(_effects(charges={"max": 1, "recharge": {"on": "special"}}))
    validator.validate(_effects(charges={"max": 1, "recharge": {"on": "special", "amount": "1d100"}}))
    _validator(schema, "item_base").validate({"kind": "ammunition", "key": "arrow"})
    with pytest.raises(jsonschema.ValidationError):
        _validator(schema, "item_base").validate({"kind": "ammunition", "key": "plate"})


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "a", "type": "ability", "mode": "bonus", "value": 1, "choose": {"count": 1, "from": ["flying"]}},
        {
            "id": "a",
            "type": "ability",
            "ability": "str",
            "mode": "bonus",
            "value": 1,
            "choose": {"count": 1, "from": ["dex"]},
        },
        {
            "id": "a",
            "type": "proficiency",
            "category": "skill",
            "keys": ["stealth"],
            "choose": {"count": 1, "from": "any"},
        },
        {
            "id": "a",
            "type": "spell",
            "spell": {"name_en": "Shield"},
            "choose": {"count": 1, "from": [{"name_en": "Light"}]},
        },
        {"id": "a", "type": "armor_class", "mode": "bonus", "value": 2, "when": "unarmored"},
        {"id": "a", "type": "sense", "sense": "darkvision", "range": 30, "mode": "double"},
    ],
)
def test_review_refusals(schema: dict[str, Any], bad: dict[str, Any]) -> None:
    with pytest.raises(jsonschema.ValidationError):
        _validator(schema).validate(_effects(bad))


def test_level_max_and_choose_count_rules() -> None:
    low = _record(
        "feat",
        {"effects": _effects({"id": "a", "type": "note", "place": "skills", "text": "x", "level": 5, "level_max": 4})},
    )
    assert any("level_max" in p for p in rule_problems(low))
    many = _record(
        "feat",
        {
            "effects": _effects(
                {
                    "id": "a",
                    "type": "ability",
                    "mode": "bonus",
                    "value": 1,
                    "choose": {"count": 3, "from": ["str", "dex"]},
                }
            )
        },
    )
    assert any("choose.count" in p for p in rule_problems(many))


def test_a_format2_feature_may_carry_effects() -> None:
    record = {
        "id": "homebrew/subclass/hb-s3vh7c2wne",
        "schema": "compendium-entry/1",
        "source_id": "homebrew",
        "category": "subclass",
        "name_en": "Quiet Watch",
        "name_uk": "Тиха варта",
        "edition": "2014",
        "license": "homebrew",
        "status": "verified",
        "text_en": "x",
        "text_uk": "x",
        "data": {
            "class": "ranger",
            "homebrew": {
                "format": 2,
                "features": [
                    {
                        "name": "Пильність",
                        "level": 3,
                        "text": "x",
                        "effects": _effects(
                            {"id": "a", "type": "bonus", "target": "initiative", "value": 2, "level": 3}
                        ),
                    }
                ],
            },
        },
    }
    assert check_record(record) == []
    record["data"]["homebrew"]["features"][0]["effects"] = "так"
    assert any("effects" in p for p in check_record(record))
