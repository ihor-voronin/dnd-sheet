"""Культура й Інженерія (A5E): навички є в правилах, але лист показує їх лише з володінням."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from dndsheet.characters.api.serializers import computed_sheet
from dndsheet.characters.domain.services.effect_modifiers import choice_options
from dndsheet.compendium.domain.effects import Effects, Grant
from dndsheet.shared.kernel import BOOK_SKILLS, OPTIONAL_SKILLS, SKILL_ABILITY, Ability, Skill
from dndsheet.shared.rules import LANGUAGES, SECRET_LANGUAGES
from helpers import make_character

FEAT = "x/feat/scholar"


class Rules:
    """Книжкові правила плюс одна риса, що дає Культуру й «одна з: Інженерія, Історія»."""

    def __init__(self, base: Any) -> None:  # noqa: ANN401
        self.base = base

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        if entry_id.endswith("feat/scholar"):
            block = {
                "format": 1,
                "coverage": "full",
                "grants": [
                    {"id": "culture", "type": "proficiency", "category": "skill", "keys": ["culture"]},
                    {
                        "id": "pick",
                        "type": "proficiency",
                        "category": "skill",
                        "choose": {"count": 1, "from": ["engineering", "history"]},
                    },
                ],
            }
            return SimpleNamespace(id=FEAT, effects=Effects.from_json(block))
        return None

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def test_both_are_intelligence_skills_outside_the_book_eighteen() -> None:
    assert {SKILL_ABILITY[skill] for skill in OPTIONAL_SKILLS} == {Ability.INT}
    assert len(BOOK_SKILLS) == 18 and not OPTIONAL_SKILLS & set(BOOK_SKILLS)


def test_a_book_character_keeps_its_eighteen_skills(rules, calculator) -> None:  # noqa: ANN001
    computed = calculator.compute(make_character(rules))
    assert set(computed.skills) == set(BOOK_SKILLS)


def test_a_granted_skill_shows_with_its_bonus(rules, calculator) -> None:  # noqa: ANN001
    character = make_character(Rules(rules), feats=(FEAT,))
    character.set_effect_choice(f"{FEAT}#pick", ["engineering"])
    computed = calculator.compute(character)
    assert set(computed.skills) == {*BOOK_SKILLS, Skill.CULTURE, Skill.ENGINEERING}
    int_mod = computed.abilities[Ability.INT].modifier
    assert computed.skills[Skill.CULTURE] == int_mod + computed.proficiency_bonus
    assert computed.skill_proficiency[Skill.ENGINEERING]
    sheet = computed_sheet(character, computed)
    assert sheet["skills"]["culture"]["proficient"] and "engineering" in sheet["skills"]


def _proficiency(category: str, source: Any) -> Grant:  # noqa: ANN401
    return Grant(id="g", kind="proficiency", params={"category": category, "choose": {"count": 1, "from": source}})


def test_any_skill_offers_the_book_eighteen_and_a_list_may_name_them() -> None:
    assert choice_options(_proficiency("skill", "any")) == [skill.value for skill in BOOK_SKILLS]
    assert choice_options(_proficiency("skill", ["culture", "insight"])) == ["culture", "insight"]


def test_any_language_lists_standard_and_exotic_but_not_secret() -> None:
    options = choice_options(_proficiency("language", "any"))
    assert options == list(LANGUAGES) and "deep speech" in options
    assert not set(SECRET_LANGUAGES) & set(options)
