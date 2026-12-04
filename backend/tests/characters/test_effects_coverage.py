"""Ефекти записів: кожен вид ефекту має слова на листі, значення ростуть, homebrew-вміння діють з рівня.

Доповнює test_effect_modifiers.py (книжкові предмети) і contract/test_effects_contract.py (форма).
"""

from __future__ import annotations

import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from dndsheet.characters.api.effects_text import describe, effect_rows
from dndsheet.characters.api.print_view import _effect_notes, _senses
from dndsheet.characters.domain.homebrew_rules import HomebrewSnapshot
from dndsheet.characters.domain.inventory import Inventory, InventoryItem
from dndsheet.characters.domain.proficiencies import GrantSource, SourceKind
from dndsheet.characters.domain.services.effect_modifiers import ActiveGrant, collect, numbers, scaled
from dndsheet.characters.domain.services.modifier_resolver import Modifier, ModifierKind, ModifierSet
from dndsheet.compendium.domain.effects import Effects, Grant
from dndsheet.compendium.domain.homebrew import HomebrewCredit
from dndsheet.compendium.infrastructure.effects_overlay import BookEffectsOverlay
from dndsheet.shared.kernel import Ability, AbilityScore
from helpers import make_character

ROOT = Path(__file__).resolve().parents[3]
CONTRACT_TESTS = ROOT / "backend" / "tests" / "contract" / "test_effects_contract.py"
FIXTURES = ROOT / "contract" / "fixtures" / "homebrew" / "effects-library.json"


def _grants() -> list[dict[str, Any]]:
    """Приклади кожного виду ефекту з тесту контракту (один перелік на обидва тести)."""
    namespace = runpy.run_path(str(CONTRACT_TESTS))
    return [*namespace["GRANTS"], *namespace["REVIEW_OK"]]


def _grant(raw: dict[str, Any]) -> Grant:
    return Effects.from_json({"format": 1, "grants": [raw], "coverage": "full"}).grants[0]


@pytest.mark.parametrize("raw", _grants(), ids=lambda raw: raw["id"])
def test_every_effect_has_words_for_the_sheet(raw: dict[str, Any]) -> None:
    text = describe(_grant(raw))
    assert text and text != raw["type"]


def test_words_for_the_tricky_ones() -> None:
    assert (
        describe(_grant({"id": "a", "type": "ability", "ability": "int", "mode": "max", "value": 22}))
        == "Максимум Інтелекту — 22"
    )
    assert describe(_grant({"id": "a", "type": "bonus", "target": "saving_throws:con", "value": "con_mod"})) == (
        "+ модифікатор Статури до рятівних кидків Статури"
    )
    assert describe(_grant({"id": "a", "type": "bonus", "target": "hp_per_level", "value": "level"})).startswith(
        "+ рівень"
    )
    assert describe(_grant({"id": "a", "type": "speed", "movement": "walk", "mode": "bonus", "value": -10})) == (
        "Швидкість (ходьба) -10 фт"
    )
    assert (
        describe(_grant({"id": "a", "type": "armor_class", "mode": "bonus", "value": 1, "when": ["no_shield"]}))
        == "КЗ +1 без щита"
    )
    assert "Завада" in describe(_grant({"id": "a", "type": "advantage", "on": "attack:melee", "disadvantage": True}))


def _active(raw: dict[str, Any], level: int = 1) -> ActiveGrant:
    return ActiveGrant(_grant(raw), GrantSource.of(SourceKind.FEAT, "x"), "X", homebrew=False, level=level)


def test_values_grow_with_the_character(rules) -> None:  # noqa: ANN001
    character = make_character(rules, abilities={a: AbilityScore(14) for a in Ability})
    assert scaled(3, character, 1) == 3
    assert scaled("proficiency_bonus", character, 1) == 2
    assert scaled("level", character, 7) == 7
    assert scaled("wis_mod", character, 1) == 2
    assert scaled("nope_mod", character, 1) == 0
    assert scaled(True, character, 1) == 0
    assert scaled("odd", character, 1) == 0


def test_every_bonus_target_lands_on_its_number(rules) -> None:  # noqa: ANN001
    character = make_character(rules)
    targets = {
        "saving_throws:con": [("saving_throw", "con")],
        "ability_checks:dex": [
            ("skill", "acrobatics"),
            ("skill", "sleight_of_hand"),
            ("skill", "stealth"),
            ("initiative", None),
        ],
        "ability_checks:str": [("skill", "athletics")],
        "skill:arcana": [("skill", "arcana")],
        "initiative": [("initiative", None)],
        "passive:insight": [("passive", "insight")],
        "hp_max": [("max_hit_points", None)],
        "spell_dc": [],
    }
    for target, wanted in targets.items():
        got = [
            (kind, key)
            for kind, _, key, _ in numbers(
                character, [_active({"id": "a", "type": "bonus", "target": target, "value": 2})]
            )
        ]
        assert got == wanted, target
    per_level = numbers(character, [_active({"id": "a", "type": "bonus", "target": "hp_per_level", "value": 1})])
    assert per_level[0][1] == character.total_level


def test_ability_bonuses_respect_the_cap_and_a_raised_ceiling(rules) -> None:  # noqa: ANN001
    character = make_character(rules, abilities={a: AbilityScore(19) for a in Ability})
    plus_two = _active({"id": "a", "type": "ability", "ability": "str", "mode": "bonus", "value": 2})
    assert [value for _, value, _, _ in numbers(character, [plus_two])] == [1]
    ceiling = _active({"id": "m", "type": "ability", "ability": "str", "mode": "max", "value": 22})
    assert [value for _, value, _, _ in numbers(character, [plus_two, ceiling])] == [2]
    minus = _active({"id": "n", "type": "ability", "ability": "str", "mode": "bonus", "value": -2})
    assert [value for _, value, _, _ in numbers(character, [minus])] == [-2]
    off = ActiveGrant(
        _grant({"id": "a", "type": "armor_class", "mode": "bonus", "value": 1}),
        GrantSource.of(SourceKind.ITEM, "x"),
        "X",
        homebrew=False,
        level=1,
        active=False,
    )
    assert numbers(character, [off]) == []


def test_bracers_with_armor_and_boots_on_the_sheet(rules) -> None:  # noqa: ANN001
    from dndsheet.characters.domain.inventory import ItemKind

    armor = InventoryItem(name_en="Leather Armor", kind=ItemKind.ARMOR, armor_base=11, equipped=True)
    character = make_character(rules, inventory=Inventory(items=(armor,)))
    bracers = _active({"id": "a", "type": "armor_class", "mode": "bonus", "value": 2, "when": ["unarmored"]})
    assert numbers(character, [bracers]) == []
    boots = _active({"id": "b", "type": "speed", "movement": "walk", "mode": "bonus", "value": 10})
    assert [(kind, value) for kind, value, _, _ in numbers(character, [boots])] == [("speed", 10)]


@pytest.mark.skipif(not FIXTURES.is_file(), reason="немає фікстур homebrew")
def test_a_homebrew_subclass_feature_works_from_its_level() -> None:
    entries = json.loads(FIXTURES.read_text(encoding="utf-8"))["entries"]
    item = next(entry for entry in entries if entry["category"] == "subclass")
    snapshot = HomebrewSnapshot.from_item(item)
    feature = next(f for f in snapshot.data["homebrew"]["features"] if f.get("effects"))

    def character(level: int) -> Any:  # noqa: ANN401
        return SimpleNamespace(
            total_level=level,
            inventory=Inventory(),
            feats=(),
            background_key=None,
            species_key=None,
            subspecies_key=None,
            classes=[SimpleNamespace(subclass_key=snapshot.key, level=level)],
            homebrew_rules=(snapshot,),
            rules=SimpleNamespace(),
        )

    low = collect(character(max(1, feature["level"] - 1)))
    high = collect(character(20))
    assert low and not any(entry.active for entry in low)
    assert high and any(entry.active for entry in high)
    assert all(entry.homebrew and entry.label == snapshot.name_uk for entry in high)
    rows = effect_rows(high, {snapshot.key: snapshot.credit})
    assert rows[0]["source"]["line"].startswith("від підкласу")
    assert (rows[0]["credit"] is None) == (snapshot.credit is None)


def test_book_feats_and_backgrounds_are_looked_up(rules) -> None:  # noqa: ANN001
    asked: list[str] = []

    class Rules:
        def __getattr__(self, name: str) -> Any:  # noqa: ANN401
            return getattr(rules, name)

        def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
            asked.append(entry_id)
            if entry_id == "feat/lucky-one":
                block = {
                    "format": 1,
                    "grants": [{"id": "i", "type": "bonus", "target": "initiative", "value": 1}],
                    "coverage": "full",
                }
                return SimpleNamespace(id="x/feat/lucky-one", effects=Effects.from_json(block))
            return None

    character = make_character(rules)
    fake = SimpleNamespace(
        total_level=1, inventory=Inventory(items=(InventoryItem(name_en="Rope", entry_id="phb/item/rope"),)),
        feats=("lucky-one", "phb/feat/other"), background_key="sage", species_key=None, subspecies_key=None,
        classes=[], rules=Rules(), ability_total=character.ability_total,
    )  # fmt: skip
    found = collect(fake)
    assert [entry.label for entry in found] == ["Lucky One"]
    assert asked == ["phb/item/rope", "feat/lucky-one", "phb/feat/other", "background/sage"]


def test_the_reader_refuses_what_the_sheet_cannot_read() -> None:
    for bad in (
        None,
        {"format": 2, "grants": []},
        {"format": 1, "grants": "x"},
        {"format": 1, "grants": [{"id": "a", "type": "telepathy"}]},
        {"format": 1, "grants": [{"type": "note"}]},
        {"format": 1, "grants": [{"id": "a", "type": "note", "level": 30}]},
        {"format": 1, "grants": [{"id": "a", "type": "note", "active": "worn"}]},
        {"format": 1, "grants": [], "active": "worn"},
    ):
        with pytest.raises(ValueError):
            Effects.from_json(bad)
    effects = Effects.from_json({"format": 1, "grants": [], "coverage": "partial", "charges": {"max": 2}})
    assert effects.coverage == "partial" and effects.charges["max"] == 2


def test_the_overlay_skips_broken_lines(tmp_path: Path) -> None:
    folder = tmp_path / "dmg"
    folder.mkdir()
    good = {
        "id": "DMG/item/Thing",
        "effects": {"format": 1, "grants": [], "coverage": "full"},
        "magic_bonus": 1,
        "item_base": {"kind": "other"},
    }
    (folder / "item.jsonl").write_text(
        "\n".join(
            [
                json.dumps(good),
                "",
                "{not json",
                json.dumps({"effects": {}}),
                json.dumps({**good, "id": "dmg/item/bad", "magic_bonus": 5}),
            ]
        ),
        encoding="utf-8",
    )
    overlay = BookEffectsOverlay(tmp_path)
    assert len(overlay) == 1
    found = overlay.lookup("dmg/item/thing")
    assert found is not None and found.magic_bonus == 1 and found.item_base == {"kind": "other"}
    assert overlay.lookup(None) is None
    assert len(BookEffectsOverlay(tmp_path / "missing")) == 0


def test_print_rows_carry_active_effects_only() -> None:
    sheet = {
        "effects": [
            {"active": True, "text": "КЗ +1", "source": {"line": "від предмета «Плащ»"}},
            {"active": False, "text": "КЗ +2", "source": {"line": "від предмета «Браслети»"}},
            {"active": True, "kind": "action", "text": "Прокляття хексблейда", "source": {"line": "від підкласу"}},
            {"active": True, "kind": "proficiency", "text": "Володіння: жаргон", "source": {"line": "від класу"}},
        ],
        "roll_notes": [{"text": "Перевага: рятівні кидки — від виду «Half-Elf»"}],
    }
    # Примітки — рядками на всю ширину; дії й володіння вже є в змісті вмінь і списку володінь.
    assert _senses(sheet) == []
    assert _effect_notes(sheet) == ["Перевага: рятівні кидки — від виду «Half-Elf»", "КЗ +1 — від предмета «Плащ»"]


def test_a_modifier_set_keeps_its_effects_when_added_to() -> None:
    marker = ("granted",)
    added = ModifierSet(granted=marker).add(Modifier(ModifierKind.SPEED, 5, GrantSource.of(SourceKind.FEAT, "x")))
    assert added.granted == marker and added.total(ModifierKind.SPEED) == 5


def test_a_credit_shows_on_a_homebrew_effect_row() -> None:
    credit = HomebrewCredit.from_json(
        "source",
        {
            "document_key": "toh",
            "document_title": "Tome of Heroes",
            "publisher": "Kobold Press",
            "authors": "",
            "game_system": "5e-2014",
            "license": "OGL-1.0a",
            "url": "https://open5e.com/x",
        },
    )
    row = effect_rows((_active({"id": "a", "type": "note", "place": "skills", "text": "x"}),), {"x": credit})[0]
    assert row["credit"]["document_title"] == "Tome of Heroes"
