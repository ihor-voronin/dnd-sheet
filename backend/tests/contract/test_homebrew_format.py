"""Контракт записів homebrew.voronin.app (contract/compendium-format.json → homebrew).

Homebrew читає ці ж файли (`contract/` копіюється туди) і перевіряє свої записи до того, як
віддати їх dnd-sheet; тут — що контракт, валідатор `compendium/domain/homebrew.py` і приклади
(`contract/fixtures/homebrew/records.json`) кажуть одне й те саме. `wave2-library.json` — записи
бібліотеки (`{id, category, version, compendium, mechanics, source?}`) формату 2: вид, підраса на
батькові з homebrew, підраса на halfling з dnd, підклас із завжди підготовленими й з доданими
закляттями. Їх надсилає homebrew; якщо dnd читає їх інакше, змінюється збирач homebrew.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest
from dndsheet.compendium.domain import homebrew
from dndsheet.compendium.domain.entry import CompendiumEntry
from dndsheet.compendium.infrastructure.homebrew_library import HomebrewLibrary
from dndsheet.shared.kernel import Skill
from dndsheet.shared.rules import SpeciesMechanics

CONTRACT = Path(__file__).resolve().parents[3] / "contract"
ORIGINS = CONTRACT.parent / "content" / "index" / "origin-mechanics.json"


def _json(name: str) -> object:
    return json.loads((CONTRACT / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def spec() -> dict:
    return _json("compendium-format.json")  # type: ignore[return-value]


@pytest.fixture(scope="module")
def records() -> list[dict]:
    return _json("fixtures/homebrew/records.json")  # type: ignore[return-value]


def test_the_examples_pass_the_schema_the_format_and_the_validator(spec: dict, records: list[dict]) -> None:
    schema = _json("compendium-entry.schema.json")
    for record in records:
        jsonschema.validate(instance=record, schema=schema)
        assert homebrew.check_record(record) == [], record["id"]
        allowed = set(spec["categories"][record["category"]]["data"]) | set(spec["homebrew"]["data_extra"])
        assert set(record["data"]) <= allowed, record["id"]
        assert CompendiumEntry.from_record(record).license == "homebrew"


def test_the_validator_follows_the_contract(spec: dict) -> None:
    block = spec["homebrew"]
    assert homebrew.HOMEBREW == block["license"] == block["source_id"]
    assert sorted(homebrew.CATEGORIES) == sorted(block["categories"])
    assert homebrew.ID_PATTERN.pattern == block["id"]
    assert set(block["categories"]) <= set(spec["categories"])
    features = block["data_extra"]["homebrew"]["features"]
    assert set(features["item"]["per?"]) == set(features["item_v1"]["uses"]["per"]) == homebrew.RESTS
    assert block["data_extra"]["homebrew"]["format"]["values"] == sorted(homebrew.FORMATS)
    assert set(block["data_extra"]["subclass_spells"]["mode"]) == homebrew.SPELL_MODES
    assert homebrew.DND_PARENT.pattern == block["parents"]["dnd"]
    assert homebrew.HOMEBREW_PARENT.pattern == block["parents"]["homebrew"]


def test_features_read_data_homebrew(records: list[dict]) -> None:
    found = homebrew.features(records[0]["data"])
    assert found[0] == homebrew.HomebrewFeature(name="Лють предків", level=3, uses=2, per="long")
    assert homebrew.features(records[1]["data"]) == ()


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda r: r.update(source_id="PHB"), "source_id"),
        (lambda r: r.update(id="homebrew/class/HB-NOPE"), "id"),
        (lambda r: r.update(id="homebrew/spell/hb-k3x9q2m7pa"), "категорія в id"),
        (lambda r: r.update(category="monster", id="homebrew/monster/hb-k3x9q2m7pa"), "категорія"),
        (lambda r: r.update(edition="2024"), "edition"),
        (lambda r: r["data"]["homebrew"].update(spells=[]), "лише features"),
        (lambda r: r["data"]["homebrew"].update(features=[]), "непорожній"),
        (lambda r: r["data"]["homebrew"]["features"][0].update(extra=1), "рівно name"),
        (lambda r: r["data"]["homebrew"]["features"][0].update(name=" "), "name"),
        (lambda r: r["data"]["homebrew"]["features"][0].update(level=21), "level"),
        (lambda r: r["data"]["homebrew"]["features"][0].update(uses={"count": 2}), "count і per"),
        (lambda r: r["data"]["homebrew"]["features"][0]["uses"].update(count=0), "count"),
        (lambda r: r["data"]["homebrew"]["features"][0]["uses"].update(count=True), "count"),
        (lambda r: r["data"]["homebrew"]["features"][0]["uses"].update(per="day"), "short або long"),
        (lambda r: r.update(data=[]), "обʼєктом"),
    ],
)
def test_the_validator_names_what_is_wrong(records: list[dict], change, problem: str) -> None:  # noqa: ANN001
    record = copy.deepcopy(records[0])
    change(record)
    assert any(problem in item for item in homebrew.check_record(record))


def test_only_homebrew_records_may_carry_data_homebrew(records: list[dict]) -> None:
    record = copy.deepcopy(records[0]) | {"license": "proprietary", "source_id": "PHB"}
    assert homebrew.check_record(record) == ["data.homebrew є лише в записах license homebrew"]
    record["data"] = {}
    assert homebrew.check_record(record) == []


def test_version_keys() -> None:
    assert homebrew.VERSION_KEY.match("hb:hb-abcdefghij@3").groups() == ("hb-abcdefghij", "3")
    for bad in ("hb:hb-abcdefghij@0", "hb:hb-abcdefghij", "hb-abcdefghij@3", "hb:hb-ABCDEFGHIJ@1"):
        assert homebrew.VERSION_KEY.match(bad) is None, bad


def test_mechanics_rules_list_every_skill_key() -> None:
    rules = _json("mechanics-format.json")["rules"]  # type: ignore[index]
    assert rules["skills"] == [skill.value for skill in Skill]
    assert all(re.fullmatch(r"[a-z_]+", skill) for skill in rules["skills"])


def test_homebrew_never_reaches_the_compendium_pages(records: list[dict]) -> None:
    from types import SimpleNamespace

    from dndsheet.compendium.domain.entry import Category
    from dndsheet.site.api.router import _all_entries

    book = CompendiumEntry.from_record(
        records[1]
        | {"id": "phb/spell/ember", "source_id": "PHB", "license": "proprietary", "data": records[1]["data"]}
    )
    brew = CompendiumEntry.from_record(records[1])

    class Service:
        def entries(self, query):  # noqa: ANN001, ANN202
            return SimpleNamespace(items=[book, brew], has_more=False)

    assert _all_entries(Service(), Category.SPELL) == [book]  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def library() -> list[dict]:
    return _json("fixtures/homebrew/wave2-library.json")["entries"]  # type: ignore[index]


def _by_id(library: list[dict]) -> dict[str, dict]:
    return {item["compendium"]["id"]: item for item in library}


def test_wave2_records_pass_the_schema_the_format_and_the_reader(spec: dict, library: list[dict]) -> None:
    schema = _json("compendium-entry.schema.json")
    for item in library:
        record = item["compendium"]
        jsonschema.validate(instance=record, schema=schema)
        assert homebrew.check_record(record) == [], record["id"]
        assert record["data"]["homebrew"]["format"] == 2
        allowed = set(spec["categories"][record["category"]]["data"]) | set(spec["homebrew"]["data_extra"])
        assert set(record["data"]) <= allowed, record["id"]
        assert item["id"] == record["id"].rsplit("/", 1)[1] and item["category"] == record["category"]
    entries = list(HomebrewLibrary._entries(library))
    assert [entry.id for entry in entries] == [item["id"] for item in library]
    ash = next(entry for entry in entries if entry.id == "hb-a5hd0m3kwe")
    assert (
        ash.credit is not None
        and ash.credit.line == "Джерело: Example Book, Example Press · Автори: A. Author · CC BY 4.0"
    )


def test_wave2_features_carry_their_text_and_scaled_uses(library: list[dict]) -> None:
    records = _by_id(library)
    ash = homebrew.features(records["homebrew/subclass/hb-a5hd0m3kwe"]["compendium"]["data"])
    assert ash == (
        homebrew.HomebrewFeature(
            name="Попелясте благословення",
            level=1,
            uses=None,
            per=None,
            text="Ви отримуєте володіння важкими обладунками.",
        ),
        homebrew.HomebrewFeature(
            name="Божественний канал: Попіл",
            level=2,
            uses="proficiency_bonus",
            per="long",
            text="Дією ви засліплюєте істот у радіусі 10 футів.",
        ),
    )
    wood = homebrew.features(records["homebrew/subclass/hb-w9lt2pz6co"]["compendium"]["data"])
    assert (wood[1].level, wood[1].uses, wood[1].per) == (6, "cha_mod", "long")


def test_wave2_species_mechanics_are_dnd_origin_records(library: list[dict]) -> None:
    required = _json("mechanics-format.json")["files"]["origin"]["required_species"]  # type: ignore[index]
    species = [item for item in library if item["category"] == "species"]
    assert len(species) == 3
    for item in species:
        mechanics = item["mechanics"]
        assert [field for field in required if field not in mechanics] == [], item["id"]
        parsed = SpeciesMechanics.from_index(item["id"], mechanics)
        assert parsed.subrace_of == item["compendium"]["data"].get("subrace_of")
    subclasses = [item for item in library if item["category"] == "subclass"]
    assert all(item["mechanics"] is None for item in subclasses)


def _merged(parent: dict, child: dict) -> list[str]:
    """Що в підрасі суперечить злиттю з батьком (merge_standard + size/speed батька)."""
    problems: list[str] = []
    expected = dict(parent["ability_fixed"])
    for ability, amount in child["own_ability_fixed"].items():
        expected[ability] = expected.get(ability, 0) + amount
    if child["ability_fixed"] != expected:
        problems.append(f"ability_fixed {child['ability_fixed']} != {expected}")
    for field in ("skill_proficiencies", "weapon_proficiencies", "tool_proficiencies", "languages", "resistances"):
        if not set(parent[field]) <= set(child[field]):
            problems.append(f"{field}: немає батькових {sorted(set(parent[field]) - set(child[field]))}")
    for field in ("skill_any", "tools_any", "languages_any_standard"):
        if child[field] < parent[field]:
            problems.append(f"{field}: менше за батькове")
    if child["darkvision"] < parent["darkvision"]:
        problems.append("darkvision: менший за батьків")
    return problems


def test_wave2_subspecies_carry_their_parents_numbers(library: list[dict]) -> None:
    records = _by_id(library)
    acid = records["homebrew/species/hb-q2kc8w5zrt"]
    parent = records[acid["compendium"]["data"]["subrace_of"]]
    assert acid["compendium"]["data"]["homebrew"]["parent_version"] == parent["version"]
    assert _merged(parent["mechanics"], acid["mechanics"]) == []
    deep = records["homebrew/species/hb-d4nr6xh2ve"]
    assert deep["mechanics"]["subrace_of"] == "halfling"
    if not ORIGINS.exists():
        pytest.skip("немає content/index — батько з dnd не перевіряється")
    halfling = json.loads(ORIGINS.read_text(encoding="utf-8"))["species"]["halfling"]
    assert _merged(halfling, deep["mechanics"]) == []
    assert (deep["mechanics"]["size"], deep["mechanics"]["speed"]) == (halfling["size"], halfling["speed"])


def test_wave2_subclass_spells_name_dnd_spells_or_homebrew_records(library: list[dict], records: list[dict]) -> None:
    spells = {record["id"].rsplit("/", 1)[1] for record in records if record["category"] == "spell"}
    modes = {}
    for item in library:
        block = item["compendium"]["data"].get("subclass_spells")
        if block is None:
            continue
        modes[item["compendium"]["data"]["class"]] = block["mode"]
        for refs in block["by_level"].values():
            for ref in refs:
                assert "name_en" in ref or ref["homebrew"] in spells, ref
    assert modes == {"cleric": "prepared", "warlock": "expanded"}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda d: d["homebrew"].update(format=3), "format"),
        (lambda d: d["homebrew"]["features"][0].pop("text"), "name, level, text"),
        (lambda d: d["homebrew"]["features"][1].pop("per"), "разом"),
        (lambda d: d["homebrew"]["features"][1].update(uses="wisdom_mod"), "proficiency_bonus"),
        (lambda d: d["homebrew"]["features"][1].update(uses=0), "ціле ≥ 1"),
        (lambda d: d["homebrew"]["features"][1].update(per="day"), "short або long"),
        (lambda d: d["homebrew"].update(parent_version=2), "parent_version"),
        (lambda d: d["subclass_spells"].update(mode="known"), "prepared або expanded"),
        (lambda d: d["subclass_spells"]["by_level"].update({"21": [{"name_en": "Wish"}]}), "не 1–20"),
        (lambda d: d["subclass_spells"]["by_level"].update({"5": []}), "непорожній"),
        (lambda d: d["subclass_spells"]["by_level"]["1"].append({"homebrew": "Burning"}), "name_en"),
        (lambda d: d.update({"class": "Cleric"}), "data.class"),
    ],
)
def test_the_validator_names_what_is_wrong_in_format_2(library: list[dict], change, problem: str) -> None:  # noqa: ANN001
    record = copy.deepcopy(_by_id(library)["homebrew/subclass/hb-a5hd0m3kwe"]["compendium"])
    change(record["data"])
    assert any(problem in item for item in homebrew.check_record(record)), homebrew.check_record(record)


def test_parent_version_belongs_to_a_subspecies_on_a_homebrew_parent(library: list[dict]) -> None:
    records = _by_id(library)
    acid = copy.deepcopy(records["homebrew/species/hb-q2kc8w5zrt"]["compendium"])
    acid["data"]["homebrew"]["parent_version"] = 0
    assert any("ціле ≥ 1" in item for item in homebrew.check_record(acid))
    deep = copy.deepcopy(records["homebrew/species/hb-d4nr6xh2ve"]["compendium"])
    deep["data"]["homebrew"]["parent_version"] = 1
    assert any("parent_version" in item for item in homebrew.check_record(deep))
    old = copy.deepcopy(acid)
    del old["data"]["homebrew"]["format"]
    old["data"]["homebrew"]["parent_version"] = 1
    assert homebrew.check_record(old) != []
