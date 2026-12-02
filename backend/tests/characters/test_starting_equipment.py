"""Стартове спорядження передісторії homebrew: форма контракту → рядки кроку «Спорядження»."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dndsheet.characters.domain.starting_equipment import EQUIPMENT_TYPES, parse, rows
from dndsheet.shared.errors import ValidationError

CONTRACT = Path(__file__).resolve().parents[3] / "contract" / "compendium-format.json"

ACOLYTE_A5E = [
    {
        "_": [
            {"item": "holy symbol"},
            {"special": "sticks of incense", "quantity": 5, "text_uk": "паличок пахощів"},
            {"item": "common clothes"},
            {"money": {"gp": 15}},
        ]
    },
    {
        "a": [{"item": "book"}],
        "b": [{"special": "prayer wheel", "text_uk": "молитовне колесо"}],
        "c": [{"item": "dagger"}],
    },
    {"_": [{"equipment_type": "toolArtisan", "except": ["alchemist's supplies"], "text_uk": "ремісничі інструменти"}]},
]


def test_fixed_items_become_rows_and_coins_go_to_money() -> None:
    found, money = rows(ACOLYTE_A5E)
    assert money == {"gp": 15}
    assert found[0] == {"text": "holy symbol", "choices": []}
    assert found[1] == {"text": "sticks of incense", "choices": [], "text_uk": "паличок пахощів", "quantity": 5}
    assert found[2]["text"] == "common clothes"


def test_a_choice_has_any_number_of_options() -> None:
    choice = rows(ACOLYTE_A5E)[0][3]
    assert choice["choices"] == ["book", "prayer wheel", "dagger"]
    assert choice["choices_uk"] == ["", "молитовне колесо", ""]  # «book», «dagger» перекладе словник предметів
    assert "text_uk" not in choice
    plain = rows([{"a": [{"item": "amulet"}], "b": [{"item": "reliquary"}]}])[0][0]
    assert "choices_uk" not in plain and "text_uk" not in plain


def test_an_equipment_type_names_what_is_excluded() -> None:
    row = rows(ACOLYTE_A5E)[0][4]
    assert row["text"] == "artisan's tools (one of your choice, except alchemist's supplies)"
    assert row["text_uk"] == "ремісничі інструменти"
    plain = rows([{"_": [{"equipment_type": "setGaming"}]}])[0][0]
    assert plain["text_uk"] == "ігровий набір (на вибір)"


def test_an_option_of_several_items_reads_as_one_line() -> None:
    group = {"a": [{"item": "shortsword"}, {"item": "dart", "quantity": 10}], "b": [{"item": "quarterstaff"}]}
    row = rows([group])[0][0]
    assert row["choices"] == ["shortsword and 10 × dart", "quarterstaff"]


@pytest.mark.parametrize(
    "bad",
    [
        {"x": 1},
        [{"a": [{"item": "book"}]}],  # один варіант — не вибір
        [{"a": [{"item": "book"}], "c": [{"item": "dagger"}]}],  # пропущено b
        [{"_": [{"item": "Book"}]}],  # назва не малими
        [{"_": [{"special": "prayer wheel"}]}],  # без text_uk
        [{"_": [{"equipment_type": "toolMagic"}]}],
        [{"_": [{"item": "book", "except": ["x"]}]}],
        [{"a": [{"money": {"gp": 5}}], "b": [{"item": "book"}]}],  # гроші — лише в «_»
        [{"_": [{"money": {"gold": 5}}]}],
        [{"_": [{"item": "book", "quantity": 0}]}],
        [{"_": [{"item": "book", "special": "x", "text_uk": "x"}]}],
        [{"_": []}],
    ],
)
def test_a_broken_form_is_refused(bad: object) -> None:
    with pytest.raises(ValidationError):
        parse(bad)


def test_the_contract_lists_the_same_equipment_types() -> None:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    form = contract["homebrew"]["background_mechanics"]["starting_equipment"]
    assert form["equipment_type"]["equipment_type"] == list(EQUIPMENT_TYPES)
