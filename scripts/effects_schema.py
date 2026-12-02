"""Зібрати contract/effects.schema.json — мову «що дає запис» (ефекти) — з переліків dnd.

Ефекти (`data.effects`) — загальний ключ контракту dnd: їх пише homebrew.voronin.app у своїх записах, а згодом
тією ж мовою dnd опише й свої книжкові предмети. Переліки ключів (навички, зброя, інструменти, мови, види шкоди)
беруться з коду dnd, тож схема не розходиться з тим, що dnd уміє застосувати. Модель і правила складання —
voronin.app.homebrew docs/superpowers/specs/2026-12-02-granted-effects-analysis.md (розділи 3, 4).

    python scripts/effects_schema.py          # переписати contract/effects.schema.json
    python scripts/effects_schema.py --check  # лише перевірити, що файл актуальний (тест робить те саме)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from dndsheet.shared.kernel import Ability, Skill  # noqa: E402
from dndsheet.shared.rules import ALL_TOOLS, ARMOR_TRAININGS, LANGUAGES, SECRET_LANGUAGES, WEAPONS  # noqa: E402

TARGET = ROOT / "contract" / "effects.schema.json"

ABILITIES = [ability.value for ability in Ability]
SKILLS = [skill.value for skill in Skill]
DAMAGE = [
    "acid",
    "bludgeoning",
    "cold",
    "fire",
    "force",
    "lightning",
    "necrotic",
    "piercing",
    "poison",
    "psychic",
    "radiant",
    "slashing",
    "thunder",
]
#: Стани PHB 2014 (Appendix A) — імунітет до стану.
CONDITIONS = [
    "blinded",
    "charmed",
    "deafened",
    "exhaustion",
    "frightened",
    "grappled",
    "incapacitated",
    "invisible",
    "paralyzed",
    "petrified",
    "poisoned",
    "prone",
    "restrained",
    "stunned",
    "unconscious",
]
#: Обладунки PHB (p. 145) — база предмета `item_base.key` для `kind: armor`.
ARMORS = [
    "padded",
    "leather",
    "studded leather",
    "hide",
    "chain shirt",
    "scale mail",
    "breastplate",
    "half plate",
    "ring mail",
    "chain mail",
    "splint",
    "plate",
]
CLASSES = ["barbarian", "bard", "cleric", "druid", "fighter", "monk", "paladin", "ranger", "rogue", "sorcerer",
           "warlock", "wizard", "artificer"]  # fmt: skip
ATTACK_KINDS = ["weapon", "melee", "ranged", "spell"]
#: Боєприпаси PHB (p. 150) — база магічних стріл і болтів (`item_base.kind: ammunition`).
AMMUNITION = ["arrow", "bolt", "sling bullet", "blowgun needle"]
NOTE_PLACES = ["armor_class", "saving_throws", "skills", "speed", "senses", "defenses", "attacks", "spells"]

ENTRY_ID = "^hb-[a-z0-9]{10}$"
GRANT_ID = "^[a-z0-9][a-z0-9_-]{0,31}$"
DICE = "^[1-9][0-9]?d(2|3|4|6|8|10|12|20|100)([+-][1-9][0-9]?)?$"


def _ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/$defs/{name}"}


def _text(limit: int) -> dict[str, Any]:
    return {"type": "string", "minLength": 1, "maxLength": limit}


def _obj(properties: dict[str, Any], required: list[str], **extra: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"type": "object", "additionalProperties": False, "required": required, "properties": properties, **extra}


def _grant(kind: str, properties: dict[str, Any], required: list[str], *, choose: bool = False, **extra: Any) -> dict:  # noqa: ANN401
    """Ефект одного виду: спільні поля (`id`, `type`, `level`, `active`, `choose`) + власні."""
    common: dict[str, Any] = {
        "id": _ref("grant_id"),
        "type": {"const": kind},
        "level": _ref("level"),
        "level_max": _ref("level"),
        "active": _ref("active"),
    }
    if choose:
        common["choose"] = _ref("choose")
    return _obj({**common, **properties}, ["id", "type", *required], **extra)


def _key_items(category: str, keys: list[str]) -> dict[str, Any]:
    """Ключ dnd; мова — ще й своя мова запису: `{"custom": {"name_en", "name_uk"}}` (Void Speech, машинна мова)."""
    if category == "language":
        return {"oneOf": [{"enum": keys}, _ref("custom_language")]}
    return {"enum": keys}


def build() -> dict[str, Any]:
    bonus_targets = (
        ["saving_throws", *[f"saving_throws:{a}" for a in ABILITIES], "ability_checks",
         *[f"ability_checks:{a}" for a in ABILITIES], *[f"skill:{s}" for s in SKILLS], "initiative",
         *[f"passive:{s}" for s in SKILLS], *[f"attack:{k}" for k in ATTACK_KINDS],
         *[f"damage:{k}" for k in ATTACK_KINDS], "spell_dc", "hp_max", "hp_per_level"]
    )  # fmt: skip
    advantage_on = (
        ["saving_throws", *[f"saving_throws:{a}" for a in ABILITIES], "ability_checks",
         *[f"ability_checks:{a}" for a in ABILITIES], *[f"skill:{s}" for s in SKILLS], "initiative",
         *[f"attack:{k}" for k in ATTACK_KINDS], "concentration", "death_saves"]
    )  # fmt: skip
    uses_pair = {"uses": _ref("uses"), "per": _ref("per")}
    cost = _obj({"charges": {"type": "integer", "minimum": 1, "maximum": 99}}, ["charges"])
    proficiency_keys = {
        "skill": SKILLS,
        "save": ABILITIES,
        "armor": list(ARMOR_TRAININGS),
        "weapon": ["simple", "martial", *WEAPONS],
        "tool": list(ALL_TOOLS),
        "language": [*LANGUAGES, *SECRET_LANGUAGES],
    }
    grants = {
        "ability": _grant(
            "ability",
            {
                "ability": _ref("ability"),
                "mode": {"enum": ["bonus", "set", "max"]},
                "value": {"type": "integer", "minimum": -10, "maximum": 30},
                "cap": {"type": "integer", "minimum": 1, "maximum": 30},
            },
            ["mode", "value"],
            choose=True,
            oneOf=[{"required": ["ability"]}, {"required": ["choose"]}],
            allOf=[_choose_from({"oneOf": [{"const": "any"}, {"type": "array", "items": _ref("ability")}]})],
        ),
        "armor_class": _grant(
            "armor_class",
            {
                "mode": {"enum": ["bonus", "base"]},
                "value": {"type": "integer", "minimum": -10, "maximum": 30},
                "add": {"type": "array", "items": _ref("ability"), "uniqueItems": True, "maxItems": 3},
                "max_dex": {"type": "integer", "minimum": 0, "maximum": 10},
                "when": {
                    "type": "array",
                    "minItems": 1,
                    "uniqueItems": True,
                    "items": {"enum": ["unarmored", "no_shield"]},
                },
            },
            ["mode", "value"],
        ),
        "speed": _grant(
            "speed",
            {
                "movement": {"enum": ["walk", "fly", "swim", "climb", "burrow"]},
                "mode": {"enum": ["bonus", "set", "equal_walk"]},
                "value": {"type": "integer", "minimum": -120, "maximum": 120},
            },
            ["movement", "mode"],
            allOf=[
                {"if": {"properties": {"mode": {"enum": ["bonus", "set"]}}}, "then": {"required": ["value"]}},
                {"if": {"properties": {"mode": {"const": "set"}}}, "then": {"properties": {"value": {"minimum": 0}}}},
                {"if": {"properties": {"mode": {"const": "equal_walk"}}}, "then": {"not": {"required": ["value"]}}},
            ],
        ),
        "sense": _grant(
            "sense",
            {
                "sense": {"enum": ["darkvision", "blindsight", "tremorsense", "truesight"]},
                "range": {"type": "integer", "minimum": 5, "maximum": 300, "multipleOf": 5},
                "mode": {"enum": ["set", "bonus"]},
            },
            ["sense", "range"],
        ),
        "proficiency": _grant(
            "proficiency",
            {
                "category": {"enum": list(proficiency_keys)},
                "keys": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 20,
                    "uniqueItems": True,
                    "items": {"type": ["string", "object"]},
                },
                "degree": {"enum": ["proficient", "expertise", "half"]},
            },
            ["category"],
            choose=True,
            oneOf=[{"required": ["keys"]}, {"required": ["choose"]}],
            allOf=[
                {
                    "if": {"properties": {"category": {"const": category}}},
                    "then": {
                        "properties": {
                            "keys": {"items": _key_items(category, keys)},
                            "choose": {
                                "properties": {
                                    "from": {
                                        "oneOf": [
                                            {"const": "any"},
                                            {"type": "array", "items": _key_items(category, keys)},
                                        ]
                                    }
                                }
                            },
                        }
                    },
                }
                for category, keys in proficiency_keys.items()
            ],
        ),
        "defense": _grant(
            "defense",
            {
                "mode": {"enum": ["resistance", "immunity", "vulnerability"]},
                "damage": {"type": "array", "minItems": 1, "uniqueItems": True, "items": _ref("damage")},
                "conditions": {"type": "array", "minItems": 1, "uniqueItems": True, "items": _ref("condition")},
            },
            ["mode"],
            choose=True,
            anyOf=[{"required": ["damage"]}, {"required": ["conditions"]}, {"required": ["choose"]}],
            allOf=[
                {"if": {"required": ["conditions"]}, "then": {"properties": {"mode": {"const": "immunity"}}}},
                {
                    "if": {"required": ["choose"]},
                    "then": {
                        "properties": {"choose": {"properties": {"from": {"type": "array", "items": _ref("damage")}}}}
                    },
                },
            ],
        ),
        # Ціль або вибір гравця з переліку цілей («+2 до пасивної Уважності, Розслідування чи Проникливості»).
        "bonus": _grant(
            "bonus",
            {"target": {"enum": bonus_targets}, "value": _ref("scaling")},
            ["value"],
            choose=True,
            oneOf=[{"required": ["target"]}, {"required": ["choose"]}],
            allOf=[
                {
                    "if": {"required": ["choose"]},
                    "then": {
                        "properties": {
                            "choose": {"properties": {"from": {"type": "array", "items": {"enum": bonus_targets}}}}
                        }
                    },
                }
            ],
        ),
        "advantage": _grant(
            "advantage",
            {"on": {"enum": advantage_on}, "against": _text(200), "disadvantage": {"type": "boolean"}},
            ["on"],
        ),
        "spell": _grant(
            "spell",
            {
                "spell": _ref("spell_ref"),
                "cast_level": {"type": "integer", "minimum": 0, "maximum": 9},
                "cost": cost,
                **uses_pair,
                "dc": {"oneOf": [{"type": "integer", "minimum": 1, "maximum": 30}, {"const": "own"}]},
                "attack": {"oneOf": [{"type": "integer", "minimum": -5, "maximum": 20}, {"const": "own"}]},
                "always_prepared": {"type": "boolean"},
                "consumes_slot": {"type": "boolean"},
            },
            [],
            choose=True,
            oneOf=[{"required": ["spell"]}, {"required": ["choose"]}],
            allOf=[
                _uses_together(),
                {"not": {"required": ["cost", "uses"]}},
                {
                    "if": {"required": ["choose"]},
                    "then": {
                        "properties": {
                            "choose": {"properties": {"from": {"type": "array", "items": _ref("spell_ref")}}}
                        }
                    },
                },
            ],
        ),
        "spell_list": _grant(
            "spell_list",
            {
                "class": {"enum": CLASSES},
                "by_level": {
                    "type": "object",
                    "minProperties": 1,
                    "additionalProperties": False,
                    "patternProperties": {
                        "^([1-9]|1[0-9]|20)$": {"type": "array", "minItems": 1, "items": _ref("spell_ref")}
                    },
                },
            },
            ["class", "by_level"],
        ),
        "action": _grant(
            "action",
            {
                "name": _text(120),
                "text": _text(4000),
                "activation": {"enum": ["action", "bonus", "reaction", "free", "minute", "special"]},
                **uses_pair,
                "cost": cost,
                "attack": _obj(
                    {"ability": _ref("ability"), "bonus": {"type": "integer", "minimum": -5, "maximum": 20}},
                    [],
                    minProperties=1,
                    maxProperties=1,
                ),
                "save": _obj(
                    {
                        "ability": _ref("ability"),
                        "dc": {
                            "oneOf": [
                                {"type": "integer", "minimum": 1, "maximum": 30},
                                {"const": "own"},
                                {"enum": [f"8+prof+{a}" for a in ABILITIES]},
                            ]
                        },
                    },
                    ["ability", "dc"],
                ),
                "damage": _obj(
                    {"dice": _ref("dice"), "type": _ref("damage"), "add": _ref("ability")}, ["dice", "type"]
                ),
                "range": _text(60),
            },
            ["name", "text", "activation"],
            allOf=[_uses_together(), {"not": {"required": ["cost", "uses"]}}],
        ),
        "feature": _grant(
            "feature",
            {"name": _text(120), "text": _text(4000), **uses_pair},
            ["name", "text"],
            allOf=[_uses_together()],
        ),
        "note": _grant("note", {"place": {"enum": NOTE_PLACES}, "text": _text(500)}, ["place", "text"]),
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://dnd.voronin.app/contract/effects.schema.json",
        "title": "effects: what a record grants a character",
        "description": (
            "data.effects of item, feat, optionalfeature, background and data.homebrew.features[].effects of a "
            "format-2 class, subclass or species. Generated by scripts/effects_schema.py from dnd's key lists; "
            "rules the schema can't say (unique ids, where charges and choose may appear, stacking) are in "
            "compendium-format.json → effects."
        ),
        "$ref": "#/$defs/effects",
        "$defs": {
            "custom_language": _obj(
                {
                    "custom": _obj(
                        {
                            "name_en": {"type": "string", "minLength": 1, "maxLength": 60},
                            "name_uk": {"type": "string", "minLength": 1, "maxLength": 60},
                        },
                        ["name_en", "name_uk"],
                    )
                },
                ["custom"],
            ),
            "effects": _obj(
                {
                    "format": {"const": 1},
                    "active": _ref("active"),
                    "charges": _obj(
                        {
                            "max": {"type": "integer", "minimum": 1, "maximum": 99},
                            "recharge": _obj(
                                {
                                    "on": {"enum": ["short", "long", "dawn", "dusk", "special", "never"]},
                                    "amount": {
                                        "oneOf": [
                                            {"const": "all"},
                                            {"type": "integer", "minimum": 1, "maximum": 99},
                                            _ref("dice"),
                                        ]
                                    },
                                },
                                ["on"],
                                allOf=[
                                    {
                                        "if": {"properties": {"on": {"const": "never"}}},
                                        "then": {"not": {"required": ["amount"]}},
                                    },
                                    {
                                        "if": {"properties": {"on": {"enum": ["short", "long", "dawn", "dusk"]}}},
                                        "then": {"required": ["amount"]},
                                    },
                                ],
                            ),
                            "on_empty": _text(500),
                        },
                        ["max", "recharge"],
                    ),
                    "grants": {"type": "array", "maxItems": 50, "items": _ref("grant")},
                    "coverage": {"enum": ["full", "partial"]},
                },
                ["format", "grants", "coverage"],
            ),
            "grant": {
                "type": "object",
                "required": ["type"],
                "properties": {"type": {"enum": list(grants)}},
                "allOf": [
                    {"if": {"properties": {"type": {"const": kind}}}, "then": {"$ref": f"#/$defs/grant_{kind}"}}
                    for kind in grants
                ],
            },
            **{f"grant_{kind}": schema for kind, schema in grants.items()},
            "item_base": _obj(
                {"kind": {"enum": ["armor", "shield", "weapon", "ammunition", "other"]}, "key": {"type": "string"}},
                ["kind"],
                allOf=[
                    {
                        "if": {"properties": {"kind": {"const": "armor"}}},
                        "then": {"required": ["key"], "properties": {"key": {"enum": ARMORS}}},
                    },
                    {
                        "if": {"properties": {"kind": {"const": "shield"}}},
                        "then": {"required": ["key"], "properties": {"key": {"const": "shield"}}},
                    },
                    {
                        "if": {"properties": {"kind": {"const": "weapon"}}},
                        "then": {"required": ["key"], "properties": {"key": {"enum": list(WEAPONS)}}},
                    },
                    {
                        "if": {"properties": {"kind": {"const": "ammunition"}}},
                        "then": {"required": ["key"], "properties": {"key": {"enum": AMMUNITION}}},
                    },
                    {"if": {"properties": {"kind": {"const": "other"}}}, "then": {"not": {"required": ["key"]}}},
                ],
            ),
            "magic_bonus": {"type": "integer", "minimum": 0, "maximum": 3},
            "grant_id": {"type": "string", "pattern": GRANT_ID},
            "level": {"type": "integer", "minimum": 1, "maximum": 20},
            "active": {"enum": ["carried", "equipped", "attuned"]},
            "ability": {"enum": ABILITIES},
            "damage": {"enum": DAMAGE},
            "condition": {"enum": CONDITIONS},
            "dice": {"type": "string", "pattern": DICE},
            "scaling": {
                "oneOf": [
                    {"type": "integer", "minimum": -10, "maximum": 30},
                    {"enum": ["proficiency_bonus", "level", *[f"{a}_mod" for a in ABILITIES]]},
                ]
            },
            "uses": {
                "oneOf": [
                    {"type": "integer", "minimum": 1, "maximum": 99},
                    {"enum": ["proficiency_bonus", "level", *[f"{a}_mod" for a in ABILITIES]]},
                ]
            },
            "per": {"enum": ["short", "long", "dawn", "dusk"]},
            "choose": _obj(
                {
                    "count": {"type": "integer", "minimum": 1, "maximum": 10},
                    "from": {"oneOf": [{"const": "any"}, {"type": "array", "minItems": 1, "uniqueItems": True}]},
                },
                ["count", "from"],
            ),
            "spell_ref": {
                "oneOf": [
                    _obj({"name_en": _text(120)}, ["name_en"]),
                    _obj({"homebrew": {"type": "string", "pattern": ENTRY_ID}}, ["homebrew"]),
                ]
            },
        },
    }


def _choose_from(schema: dict[str, Any]) -> dict[str, Any]:
    """Що можна обрати: `choose.from` перевіряється тим самим переліком, що й ключ ефекту."""
    return {"if": {"required": ["choose"]}, "then": {"properties": {"choose": {"properties": {"from": schema}}}}}


def _uses_together() -> dict[str, Any]:
    """`uses` і `per` — разом або жодного (як у вміннях формату 2)."""
    return {"dependentRequired": {"uses": ["per"], "per": ["uses"]}}


def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        if TARGET.read_text(encoding="utf-8") != text:
            print(f"{TARGET.relative_to(ROOT)} застарів: python scripts/effects_schema.py", file=sys.stderr)
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"{TARGET.relative_to(ROOT)}: {len(text)} байт")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
