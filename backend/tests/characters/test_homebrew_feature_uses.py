"""Лічильники вмінь homebrew: підклас, вид і підраса — по одному на вміння; ефект у вмінні його не повторює.

Записи — `contract/fixtures/homebrew/wave2-library.json`.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from dndsheet.characters.domain.homebrew_rules import HomebrewSnapshot
from dndsheet.characters.domain.services.feature_resources import LONG, SHORT, resources_for
from helpers import make_character

LIBRARY = Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "wave2-library.json"
MUSHROOM = "hb:hb-g7ybfk2m4q@3"  # «Спорова хмара»: 1 раз до короткого відпочинку
ACID_CAP = "hb:hb-q2kc8w5zrt@1"  # підраса Mushroomfolk


@pytest.fixture
def items() -> dict[str, dict[str, Any]]:
    entries = json.loads(LIBRARY.read_text(encoding="utf-8"))["entries"]
    return {f"hb:{item['id']}@{item['version']}": copy.deepcopy(item) for item in entries}


def _features(item: dict[str, Any]) -> list[dict[str, Any]]:
    return item["compendium"]["data"]["homebrew"]["features"]


def _resources(rules: Any, items: dict[str, dict[str, Any]], subspecies: str | None = None) -> list[Any]:  # noqa: ANN401
    snapshots = tuple(HomebrewSnapshot.from_item(item) for item in items.values())
    character = make_character(rules, homebrew_rules=snapshots)
    character.set_species(MUSHROOM, subspecies)
    return [resource for resource in resources_for(character, {}) if resource.key.startswith(("hb:", "effect:hb:"))]


def test_a_species_feature_with_uses_gets_its_counter(rules, items) -> None:  # noqa: ANN001
    (spores,) = _resources(rules, items)
    assert (spores.key, spores.name_en, spores.total, spores.recharge) == (f"{MUSHROOM}:0", "Спорова хмара", 1, SHORT)
    assert (spores.class_key, spores.class_name, spores.level) == ("species", "Грибовик", 1)


def test_a_subspecies_feature_counts_too_and_waits_for_its_level(rules, items) -> None:  # noqa: ANN001
    _features(items[ACID_CAP])[0].update(uses="proficiency_bonus", per="long")
    _features(items[ACID_CAP]).append({"name": "Пізні спори", "level": 5, "text": "x", "uses": 1, "per": "long"})
    found = {resource.key: resource for resource in _resources(rules, items, ACID_CAP)}
    assert set(found) == {f"{MUSHROOM}:0", f"{ACID_CAP}:0"}  # «Пізні спори» — з 5-го рівня
    assert (found[f"{ACID_CAP}:0"].total, found[f"{ACID_CAP}:0"].recharge) == (2, LONG)


def test_an_effect_repeating_its_feature_uses_makes_no_second_counter(rules, items) -> None:  # noqa: ANN001
    action = {"type": "action", "name": "Спорова хмара", "text": "x", "activation": "action"}
    _features(items[MUSHROOM])[0]["effects"] = {
        "format": 1,
        "coverage": "full",
        "grants": [
            {"id": "cloud", **action, "uses": 1, "per": "short"},  # повтор — старі копії
            {"id": "burst", **action, "name": "Спалах", "uses": 2, "per": "long"},  # свій ліміт — лічиться
        ],
    }
    keys = sorted(resource.key for resource in _resources(rules, items))
    assert keys == [f"effect:{MUSHROOM}:burst", f"{MUSHROOM}:0"]
