"""Підвищення рівня: підкласи з каталогу homebrew — після книжкових, з позначкою, вміннями й заклинаннями (хвиля 2)."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dndsheet.api.app import create_app
from dndsheet.compendium.infrastructure.homebrew_library import (
    CatalogItem,
    HomebrewLibrary,
    HomebrewNotFound,
    HomebrewRecords,
    HomebrewUnavailable,
)
from dndsheet.shared.kernel import Ability, AbilityScore
from fastapi.testclient import TestClient

LIBRARY = json.loads(
    (Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "wave2-library.json").read_text(
        encoding="utf-8"
    )
)["entries"]
ASH, OLD_WOOD = "hb:hb-a5hd0m3kwe@2", "hb:hb-w9lt2pz6co@1"
SOURCE = {
    "document_key": "eb",
    "document_title": "Example Book",
    "publisher": "Example Press",
    "authors": "A. Author",
    "game_system": "5e-2014",
    "license": "CC-BY-4.0",
    "url": "https://example.org/ash-domain",
}


class FakeCatalog:
    def __init__(self) -> None:
        self.down = False

    def catalog(self, kind: str, class_key: str | None = None) -> tuple[CatalogItem, ...]:
        if self.down:
            raise HomebrewUnavailable("впав")
        rows = [
            {
                "id": item["id"],
                "category": kind,
                "version": item["version"],
                "name_uk": item["compendium"]["name_uk"],
                "name_en": item["compendium"]["name_en"],
                "game_system": None,
                "class": item["compendium"]["data"].get("class"),
                **({"source": SOURCE} if item["id"] == "hb-a5hd0m3kwe" else {}),
            }
            for item in LIBRARY
            if item["category"] == kind and (class_key is None or item["compendium"]["data"].get("class") == class_key)
        ]
        return tuple(HomebrewLibrary._catalog_items(rows, kind))

    def record(self, entry_id: str, version: int) -> Mapping[str, Any]:
        if self.down:
            raise HomebrewUnavailable("впав")
        for item in LIBRARY:
            if item["id"] == entry_id and item["version"] == version:
                return item
        raise HomebrewNotFound(entry_id)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DNDSHEET_AUTH", "off")
    app = create_app()
    if not app.state.golden_cases:
        pytest.skip("немає корпусу механік")
    app.state.homebrew = FakeCatalog()
    app.state.level_up.homebrew = HomebrewRecords(app.state.homebrew)
    fighter = next(case for case in app.state.golden_cases if case.key == "fighter-1")
    strong = {ability: AbilityScore(16) for ability in Ability}
    app.state.characters.save(replace(fighter.character, id="hb-sub", abilities=strong))
    with TestClient(app) as test_client:
        yield test_client


def _cleric(client: TestClient) -> dict[str, Any]:
    plans = client.get("/api/v1/characters/hb-sub/level-up?homebrew=1").json()["plans"]
    return next(plan for plan in plans if plan["class_key"] == "cleric")


def test_homebrew_subclasses_come_after_the_books_with_a_mark(client: TestClient) -> None:
    subclass = _cleric(client)["subclass"]
    assert subclass["homebrew_status"] == "ok"
    options = subclass["options"]
    keys = [option["id"] for option in options]
    assert ASH in keys and OLD_WOOD not in keys  # підклас чаклуна жерцю не пропонуємо
    assert not options[0].get("homebrew") and keys.index(ASH) == len(keys) - 1
    ash = options[-1]
    assert ash["homebrew"] == {"key": ASH, "system": None}
    assert ash["homebrew_credit"]["source_line"]
    assert [feature["level"] for feature in ash["features"]] == [1, 2]
    assert ash["features"][0]["new"] and ash["features"][0]["text"] and ash["features"][1]["text"]
    assert ash["spells"] == {
        "mode": "prepared",
        "by_level": {
            "1": ["Burning Hands", "Faerie Fire"],
            "3": ["закляття з homebrew (hb-ab12cd34ef)", "Scorching Ray"],
        },
    }


def test_choosing_a_homebrew_subclass_gives_its_features_spells_and_name(client: TestClient) -> None:
    response = client.post(
        "/api/v1/characters/hb-sub/level-up",
        json={"class_key": "cleric", "subclass_key": ASH},
    )
    assert response.status_code == 200, response.text
    sheet = response.json()["sheet"]
    cleric = next(item for item in sheet["character"]["classes"] if item["key"] == "cleric")
    assert cleric["subclass_name"] == "Ash Domain" and cleric["homebrew"] == ASH
    assert cleric["homebrew_credit"]["source_line"]
    spells = {spell["name_en"] for spell in sheet["spells"]}
    assert {"Burning Hands", "Faerie Fire"} <= spells
    mine = {feature["name_en"]: feature for feature in sheet["features"] if feature.get("homebrew") == ASH}
    assert "Закляття підкласу" in mine and "Burning Hands" in mine["Закляття підкласу"]["text_uk"]
    assert "Scorching Ray" not in mine["Закляття підкласу"]["text_uk"]  # 3 рівень класу ще попереду
    assert len(mine) == 2  # уміння 1 рівня + закляття; уміння 2 рівня ще ні
    # Другий рівень жерця: уміння з «бонус майстерності разів до тривалого» стає лічильником.
    second = client.post("/api/v1/characters/hb-sub/level-up", json={"class_key": "cleric"})
    assert second.status_code == 200, second.text
    counters = [item for item in second.json()["sheet"]["feature_resources"] if item["key"].startswith(ASH)]
    assert len(counters) == 1 and counters[0]["total"] == 2 and counters[0]["recharge"] == "long"
    # Повторне читання: копія живе в персонажі, homebrew більше не потрібен.
    client.app.state.homebrew.down = True  # type: ignore[attr-defined]
    again = client.get("/api/v1/characters/hb-sub").json()["sheet"]
    assert next(item for item in again["character"]["classes"] if item["key"] == "cleric")["homebrew"] == ASH


def test_a_subclass_of_another_class_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/v1/characters/hb-sub/level-up",
        json={"class_key": "cleric", "subclass_key": OLD_WOOD},
    )
    assert response.status_code == 422
    assert "оберіть інший" in response.text


def test_homebrew_down_shows_only_books(client: TestClient) -> None:
    client.app.state.homebrew.down = True  # type: ignore[attr-defined]
    subclass = _cleric(client)["subclass"]
    assert subclass["homebrew_status"] == "unavailable"
    assert not any(option.get("homebrew") for option in subclass["options"])


def test_homebrew_off_refuses_a_homebrew_key(client: TestClient) -> None:
    client.app.state.homebrew = None  # type: ignore[attr-defined]
    client.app.state.level_up.homebrew = None  # type: ignore[attr-defined]
    assert _cleric(client)["subclass"]["homebrew_status"] == "off"
    response = client.post(
        "/api/v1/characters/hb-sub/level-up",
        json={"class_key": "cleric", "subclass_key": ASH},
    )
    assert response.status_code == 422
    assert "homebrew на сайті вимкнено" in response.text


def test_without_the_checkbox_level_up_offers_only_books(client: TestClient) -> None:
    plans = client.get("/api/v1/characters/hb-sub/level-up").json()["plans"]
    subclass = next(plan for plan in plans if plan["class_key"] == "cleric")["subclass"]
    assert subclass["homebrew_status"] == "hidden"
    assert not any(option.get("homebrew") for option in subclass["options"])
