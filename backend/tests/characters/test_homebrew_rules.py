"""Вид і підраса з homebrew усередині персонажа (хвиля 2): копія запису й правила з неї.

Записи — `contract/fixtures/homebrew/wave2-library.json`, ті самі, що їх надсилає homebrew.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from dndsheet.characters.domain.homebrew_rules import (
    HomebrewRules,
    HomebrewSnapshot,
    parse_snapshots,
    referenced,
)
from dndsheet.characters.domain.wizard import Draft
from dndsheet.characters.infrastructure.character_json import (
    character_from_record,
    character_to_record,
    draft_from_record,
    draft_to_record,
)
from dndsheet.compendium.infrastructure.mechanics_index import JsonMechanicsRepository
from dndsheet.shared.errors import NotFoundError, ValidationError
from dndsheet.shared.kernel import Ability, Skill
from helpers import make_character

LIBRARY = Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "wave2-library.json"
MUSHROOM = "hb:hb-g7ybfk2m4q@3"
ACID_CAP = "hb:hb-q2kc8w5zrt@1"
DEEP_HALFLING = "hb:hb-d4nr6xh2ve@1"
ASH_DOMAIN = "hb:hb-a5hd0m3kwe@2"


@pytest.fixture(scope="module")
def items() -> dict[str, dict]:
    entries = json.loads(LIBRARY.read_text(encoding="utf-8"))["entries"]
    return {f"hb:{item['id']}@{item['version']}": item for item in entries}


@pytest.fixture(scope="module")
def snapshots(items: dict[str, dict]) -> dict[str, HomebrewSnapshot]:
    return {key: HomebrewSnapshot.from_item(item) for key, item in items.items()}


def test_a_snapshot_reads_species_mechanics_and_names_its_parent(snapshots: dict[str, HomebrewSnapshot]) -> None:
    mushroom = snapshots[MUSHROOM]
    assert (mushroom.category, mushroom.name_en, mushroom.parent_key) == ("species", "Mushroomfolk", None)
    assert mushroom.species is not None and mushroom.species.key == MUSHROOM
    assert (mushroom.species.speed, mushroom.species.darkvision, mushroom.species.resistances) == (30, 60, ("poison",))
    # Підраса на батькові з homebrew посилається на його версію, на виді dnd — на його ключ.
    assert snapshots[ACID_CAP].parent_key == MUSHROOM
    assert snapshots[DEEP_HALFLING].parent_key == "halfling"
    ash = snapshots[ASH_DOMAIN]
    assert (ash.category, ash.species) == ("subclass", None)
    assert ash.credit is not None and ash.credit.document_title == "Example Book"
    assert HomebrewSnapshot.from_item(ash.to_item()) == ash


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda item: item.update(category="vehicle"), "категорії 'vehicle' не беремо"),
        (lambda item: item.update(version=0), "версія"),
        (lambda item: item.update(id="hb-zzzzzzzzzz"), "не збігаються"),
        (lambda item: item.update(mechanics=None), "без mechanics"),
        (
            lambda item: item["compendium"]["data"].update(
                homebrew={"features": [{"name": "Спори", "level": 1, "uses": {"count": 1, "per": "short"}}]}
            ),
            "формату 2",
        ),
        (lambda item: item["compendium"].update(source_id="PHB"), "контрактом"),
        (lambda item: item["mechanics"].update(speed=500), "швидкість"),
        (lambda item: item.update(source={"document_title": "X", "license": "OGL-1.0a", "url": "ftp://x"}), "http"),
    ],
)
def test_a_snapshot_refuses_what_gives_no_rules(items: dict[str, dict], change, problem: str) -> None:  # noqa: ANN001
    item = copy.deepcopy(items[MUSHROOM])
    change(item)
    with pytest.raises(ValidationError, match=problem):
        HomebrewSnapshot.from_item(item)


def test_a_subspecies_on_a_homebrew_parent_needs_parent_version(items: dict[str, dict]) -> None:
    item = copy.deepcopy(items[ACID_CAP])
    del item["compendium"]["data"]["homebrew"]["parent_version"]
    with pytest.raises(ValidationError, match="parent_version"):
        HomebrewSnapshot.from_item(item)


def test_the_same_record_twice_is_an_error(items: dict[str, dict]) -> None:
    with pytest.raises(ValidationError, match="двічі"):
        parse_snapshots([items[MUSHROOM], items[MUSHROOM]])


def test_only_used_snapshots_and_their_parents_are_kept(snapshots: dict[str, HomebrewSnapshot]) -> None:
    every = tuple(snapshots.values())
    assert [s.key for s in referenced(every, (MUSHROOM, ACID_CAP))] == [MUSHROOM, ACID_CAP]
    assert [s.key for s in referenced(every, (None, ACID_CAP))] == [MUSHROOM, ACID_CAP]
    assert referenced(every, ("human", None)) == ()


def test_a_character_takes_its_numbers_from_a_homebrew_species(rules, calculator, snapshots) -> None:  # noqa: ANN001
    character = make_character(rules, homebrew_rules=(snapshots[MUSHROOM],))
    assert isinstance(character.rules, HomebrewRules)
    character.set_species(MUSHROOM)
    sheet = calculator.compute(character)
    assert sheet.abilities[Ability.WIS].total == 12
    assert (sheet.speed, sheet.darkvision) == (30, 60)
    assert "poison" in sheet.resistances


def test_a_homebrew_subspecies_adds_to_its_homebrew_parent(rules, calculator, snapshots) -> None:  # noqa: ANN001
    character = make_character(rules, homebrew_rules=(snapshots[MUSHROOM], snapshots[ACID_CAP]))
    character.set_species(MUSHROOM, ACID_CAP)
    sheet = calculator.compute(character)
    assert (sheet.abilities[Ability.WIS].total, sheet.abilities[Ability.STR].total) == (12, 11)
    assert set(sheet.resistances) >= {"poison", "acid"}
    assert sheet.skills[Skill.ATHLETICS] == 2  # STR 11 → +0, майстерність +2


def test_a_subspecies_of_another_parent_version_is_refused(rules, items, snapshots) -> None:  # noqa: ANN001
    newer = copy.deepcopy(items[MUSHROOM]) | {"version": 4}
    newer["compendium"] = copy.deepcopy(items[MUSHROOM]["compendium"])
    parent_v4 = HomebrewSnapshot.from_item(newer)
    character = make_character(rules, homebrew_rules=(parent_v4, snapshots[ACID_CAP]))
    with pytest.raises(ValidationError, match="не належить"):
        character.set_species(parent_v4.key, ACID_CAP)


def test_a_homebrew_key_without_its_copy_is_not_found(rules) -> None:  # noqa: ANN001
    with pytest.raises(NotFoundError, match="немає правил виду"):
        make_character(rules, species_key=MUSHROOM)


def test_the_character_keeps_its_copies_through_json(rules, calculator, snapshots) -> None:  # noqa: ANN001
    unused = snapshots[ASH_DOMAIN]
    character = make_character(rules, homebrew_rules=(snapshots[MUSHROOM], snapshots[ACID_CAP], unused))
    character.set_species(MUSHROOM, ACID_CAP)
    record = character_to_record(character)
    assert [f"hb:{item['id']}@{item['version']}" for item in record["homebrew_rules"]] == [MUSHROOM, ACID_CAP]
    loaded = character_from_record(json.loads(json.dumps(record)), rules)
    assert (loaded.species_key, loaded.subspecies_key) == (MUSHROOM, ACID_CAP)
    assert calculator.compute(loaded).abilities[Ability.STR].total == 11
    plain = character_to_record(make_character(rules))
    assert plain["homebrew_rules"] == []
    assert character_from_record(plain, rules).homebrew_rules == ()


def test_the_wizard_picks_a_homebrew_species_and_hands_the_copy_on(rules, snapshots) -> None:  # noqa: ANN001
    draft = Draft(id="draft-1", rules=rules)
    with pytest.raises(NotFoundError):
        draft.apply_species(name="Дарія", species_key=MUSHROOM)
    draft.attach_homebrew([snapshots[MUSHROOM], snapshots[ACID_CAP], snapshots[DEEP_HALFLING]])
    draft.apply_species(name="Дарія", species_key=MUSHROOM, subspecies_key=ACID_CAP)
    assert [s.key for s in draft.used_homebrew_rules] == [MUSHROOM, ACID_CAP]
    restored = draft_from_record(json.loads(json.dumps(draft_to_record(draft))), rules)
    assert (restored.species_key, restored.subspecies_key) == (MUSHROOM, ACID_CAP)
    assert restored.species is not None and restored.species.key == ACID_CAP


def test_a_homebrew_subspecies_of_a_dnd_species(snapshots) -> None:  # noqa: ANN001
    corpus = JsonMechanicsRepository()
    if not corpus.available():
        pytest.skip("немає індексу механік (content/index/*-mechanics.json)")
    character = make_character(corpus, homebrew_rules=(snapshots[DEEP_HALFLING],))
    character.set_species("halfling", DEEP_HALFLING)
    species = character.species
    assert species is not None and species.key == DEEP_HALFLING
    assert (species.speed, {bonus.ability: bonus.amount for bonus in species.ability_bonuses}) == (
        25,
        {Ability.DEX: 2, Ability.CON: 1},
    )
    with pytest.raises(ValidationError, match="не належить"):
        character.set_species("elf", DEEP_HALFLING)


def test_species_level_effects_apply_at_character_level(rules, calculator, items) -> None:  # noqa: ANN001
    """Вид, чиї риси записано текстом (відкриті матеріали), несе ефекти всього запису в `data.effects`."""
    from dndsheet.compendium.domain.effects import rule_problems

    item = copy.deepcopy(items[MUSHROOM])
    item["compendium"]["data"]["effects"] = {
        "format": 1,
        "coverage": "partial",
        "grants": [
            {"id": "stealth", "type": "proficiency", "category": "skill", "keys": ["stealth"]},
            {"id": "spores", "type": "note", "place": "features", "text": "Спори: див. текст виду.", "level": 3},
        ],
    }
    assert rule_problems(item["compendium"]) == []
    snapshot = HomebrewSnapshot.from_item(item)
    character = make_character(rules, homebrew_rules=(snapshot,))
    character.set_species(MUSHROOM)
    sheet = calculator.compute(character)
    assert sheet.skill_proficiency[Skill.STEALTH]
    found = {grant.grant.id: grant for grant in sheet.effects if grant.source.key == MUSHROOM}
    assert found["stealth"].active and not found["spores"].active  # рівень 1 < 3
