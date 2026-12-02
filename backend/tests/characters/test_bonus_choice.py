"""Бонус на вибір гравця: «+2 до пасивної Спостережливості, Розслідування чи Проникливості» (Haunted, A5E)."""

from __future__ import annotations

from dndsheet.characters.api.effects_text import describe
from dndsheet.characters.domain.services.effect_modifiers import choice_options, choice_valid, resolve_choice
from dndsheet.compendium.domain.effects import Grant

TARGETS = ["passive:perception", "passive:investigation", "passive:insight"]


def _grant() -> Grant:
    return Grant(id="haunted", kind="bonus", params={"value": 2, "choose": {"count": 1, "from": TARGETS}})


def test_the_choice_lists_targets_and_becomes_a_plain_bonus() -> None:
    grant = _grant()
    assert choice_options(grant) == TARGETS
    assert choice_valid(grant, ("passive:insight",)) and not choice_valid(grant, ("skill:stealth",))
    (chosen,) = resolve_choice(grant, ("passive:insight",))
    assert chosen.get("target") == "passive:insight" and chosen.get("value") == 2 and "choose" not in chosen.params
    assert describe(chosen) == "+2 до пасивної Проникливість"


def test_an_open_choice_reads_as_options() -> None:
    assert describe(_grant()).startswith("+2 на вибір до: пасивної Спостережливість")


def test_proficiency_keys_read_in_ukrainian() -> None:
    """На проді «Володіння: thieves' cant» ішло ключем; тепер — назвою, як у списку володінь."""
    language = Grant(id="cant", kind="proficiency", params={"category": "language", "keys": ["thieves' cant"]})
    assert describe(language) == "Володіння: злодійський жаргон"
    skill = Grant(id="s", kind="proficiency", params={"category": "skill", "keys": ["insight"]})
    assert describe(skill) == "Володіння: Проникливість"
