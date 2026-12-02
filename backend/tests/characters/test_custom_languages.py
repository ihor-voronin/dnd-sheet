"""Свої мови: фіксована мова запису, мови на вибір із підказкою книги, своя мова в ефекті й свій текст гравця."""

from __future__ import annotations

import pytest
from dndsheet.characters.domain.pick_rules import language_picks
from dndsheet.characters.domain.services.effect_modifiers import choice_free, choice_options, choice_valid, key_value
from dndsheet.compendium.domain.effects import Grant
from dndsheet.shared.rules import LANGUAGES, BackgroundMechanics, SpeciesMechanics

MACHINE = {"name_en": "Machine Speech", "name_uk": "машинна мова"}


def test_a_record_names_its_own_language_and_hinted_picks() -> None:
    background = BackgroundMechanics.from_index(
        "hb:hb-aaaaaaaaaa@1",
        {
            "name_en": "Dungeon Robber",
            "languages_any_standard": 1,
            "languages_custom": [MACHINE],
            "languages_custom_any": [{"count": 3, "text_uk": "мертві мови"}],
        },
    )
    assert background.languages_custom == ("машинна мова",)
    assert background.languages_custom_any == ((3, "мертві мови"),)
    assert language_picks(background) == 4


@pytest.mark.parametrize(
    "bad",
    [
        {"languages_custom": [{"name_en": "X"}]},
        {"languages_custom": ["machine speech"]},
        {"languages_custom_any": [{"count": 0, "text_uk": "x"}]},
        {"languages_custom_any": [{"count": 2, "text_uk": " "}]},
        {"languages_custom": [{"name_en": "X", "name_uk": "x" * 61}]},
    ],
)
def test_a_broken_language_form_is_refused(bad: dict) -> None:
    with pytest.raises(ValueError):
        SpeciesMechanics.from_index("hb:hb-aaaaaaaaaa@1", {"name_en": "X", "size": ["medium"], "speed": 30, **bad})


def _language(**choose: object) -> Grant:
    return Grant(id="l", kind="proficiency", params={"category": "language", "choose": choose})


def test_an_effect_offers_a_custom_language_beside_the_keys() -> None:
    grant = _language(
        count=1,
        **{"from": ["abyssal", "infernal", {"custom": {"name_en": "Void Speech", "name_uk": "мова Порожнечі"}}]},
    )
    assert choice_options(grant) == ["abyssal", "infernal", "мова Порожнечі"]
    assert choice_valid(grant, ("мова Порожнечі",)) and not choice_valid(grant, ("elvish",))
    assert not choice_free(grant)
    assert key_value({"custom": MACHINE}) == "машинна мова"


def test_any_language_takes_the_list_or_the_players_own_text() -> None:
    grant = _language(count=1, **{"from": "any"})
    assert choice_free(grant) and choice_options(grant) == list(LANGUAGES)
    assert choice_valid(grant, ("elvish",)) and choice_valid(grant, ("мова духа-покровителя",))
    assert not choice_valid(grant, ("x" * 61,)) and not choice_valid(grant, ("",))
