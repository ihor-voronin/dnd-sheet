"""Контракт записів homebrew.voronin.app (contract/compendium-format.json → homebrew).

Homebrew читає ці ж файли (`contract/` копіюється туди) і перевіряє свої записи до того, як
віддати їх dnd-sheet; тут — що контракт, валідатор `compendium/domain/homebrew.py` і приклади
(`contract/fixtures/homebrew/records.json`) кажуть одне й те саме.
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
from dndsheet.shared.kernel import Skill

CONTRACT = Path(__file__).resolve().parents[3] / "contract"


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
    assert set(block["data_extra"]["homebrew"]["features"]["item"]["uses"]["per"]) == homebrew.RESTS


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
