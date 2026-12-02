"""Візард: види й підраси з каталогу homebrew — після книг, з позначкою, з правилами (хвиля 2)."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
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
from fastapi.testclient import TestClient

WIZARD = "/api/v1/characters/wizard"
LIBRARY = json.loads(
    (Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "wave2-library.json").read_text(
        encoding="utf-8"
    )
)["entries"]
MUSHROOM, ACID_CAP, DEEP_HALFLING = "hb:hb-g7ybfk2m4q@3", "hb:hb-q2kc8w5zrt@1", "hb:hb-d4nr6xh2ve@1"
TOME = {
    "document_key": "toh",
    "document_title": "Tome of Heroes",
    "publisher": "Kobold Press",
    "authors": "Kobold Press",
    "game_system": "a5e",
    "license": "OGL-1.0a",
    "url": "https://open5e.com/species/toh_alseid",
}


class FakeCatalog:
    """homebrew з каталогом видів хвилі 2; Mushroomfolk — відкритий матеріал іншої системи."""

    def __init__(self) -> None:
        self.down = False
        self.gone: set[str] = set()

    def catalog(self, kind: str, class_key: str | None = None) -> tuple[CatalogItem, ...]:
        if self.down:
            raise HomebrewUnavailable("впав")
        rows = []
        for item in LIBRARY:
            if item["category"] != kind:
                continue
            data = item["compendium"]["data"]
            row = {
                "id": item["id"],
                "category": kind,
                "version": item["version"],
                "name_uk": item["compendium"]["name_uk"],
                "name_en": item["compendium"]["name_en"],
                "game_system": None,
                **({"subrace_of": data["subrace_of"]} if data.get("subrace_of") else {}),
            }
            if item["id"] == "hb-g7ybfk2m4q":
                row |= {"game_system": "a5e", "source": TOME}
            rows.append(row)
        return tuple(HomebrewLibrary._catalog_items(rows, kind))

    def record(self, entry_id: str, version: int) -> Mapping[str, Any]:
        if self.down:
            raise HomebrewUnavailable("впав")
        for item in LIBRARY:
            if item["id"] == entry_id and item["version"] == version and entry_id not in self.gone:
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
    app.state.wizard.homebrew = HomebrewRecords(app.state.homebrew)
    with TestClient(app) as test_client:
        yield test_client


def _draft(client: TestClient) -> str:
    return client.post(WIZARD).json()["draft"]["id"]


def _species(client: TestClient, draft_id: str) -> dict[str, Any]:
    response = client.get(f"{WIZARD}/{draft_id}/steps/species?homebrew=1")
    assert response.status_code == 200, response.text
    return response.json()["options"]


def test_homebrew_species_come_after_the_books_and_are_marked(client: TestClient) -> None:
    options = _species(client, _draft(client))
    assert options["homebrew_status"] == "ok"
    species = options["species"]
    marked = [index for index, item in enumerate(species) if item.get("homebrew")]
    assert marked and min(marked) > max(i for i, item in enumerate(species) if not item.get("homebrew"))
    mushroom = species[marked[0]]
    assert (mushroom["key"], mushroom["name_uk"], mushroom["ability_bonuses"]) == (MUSHROOM, "Грибовик", {"wis": 2})
    assert mushroom["homebrew"] == {"key": MUSHROOM, "system": "Інша система: Advanced 5th Edition"}
    assert mushroom["homebrew_credit"]["document_title"] == "Tome of Heroes"
    assert [trait["name_uk"] for trait in mushroom["traits"]] and mushroom["description_uk"]
    assert "###" not in mushroom["description_uk"]
    assert [sub["key"] for sub in mushroom["subspecies"]] == [ACID_CAP]
    # Підраса виду з книг — у кінці його підрас, теж із позначкою.
    halfling = next(item for item in species if item["key"] == "halfling")
    subs = halfling["subspecies"]
    assert subs[-1]["key"] == DEEP_HALFLING and subs[-1]["homebrew"]["system"] is None
    assert all(not sub.get("homebrew") for sub in subs[:-1])


def test_picking_a_homebrew_species_stores_its_copy_and_counts_its_numbers(client: TestClient) -> None:
    draft_id = _draft(client)
    response = client.put(
        f"{WIZARD}/{draft_id}/steps/species?homebrew=1",
        json={"name": "Дарія", "species_key": MUSHROOM, "subspecies_key": ACID_CAP},
    )
    assert response.status_code == 200, response.text
    draft = response.json()["draft"]
    assert draft["homebrew_names"] == {MUSHROOM: "Грибовик", ACID_CAP: "Кислотна шапка"}
    assert draft["ability_bonuses"] == {"str": 1, "wis": 2}
    # Копії вже в чернетці: homebrew може зникнути, а крок і далі читається.
    client.app.state.homebrew.down = True  # type: ignore[attr-defined]
    options = _species(client, draft_id)
    assert options["homebrew_status"] == "unavailable"
    assert any(item["key"] == MUSHROOM for item in options["species"])


def test_a_homebrew_subspecies_of_a_book_species(client: TestClient) -> None:
    draft_id = _draft(client)
    response = client.put(
        f"{WIZARD}/{draft_id}/steps/species?homebrew=1",
        json={"name": "Піп", "species_key": "halfling", "subspecies_key": DEEP_HALFLING},
    )
    assert response.status_code == 200, response.text
    assert response.json()["draft"]["ability_bonuses"] == {"dex": 2, "con": 1}


def test_a_withdrawn_entry_or_homebrew_down_is_said_plainly(client: TestClient) -> None:
    draft_id = _draft(client)
    fake = client.app.state.homebrew  # type: ignore[attr-defined]
    fake.gone.add("hb-g7ybfk2m4q")
    gone = client.put(f"{WIZARD}/{draft_id}/steps/species?homebrew=1", json={"name": "Дарія", "species_key": MUSHROOM})
    assert gone.status_code == 422 and "оберіть інший" in gone.json()["detail"]
    fake.gone.clear()
    fake.down = True
    down = client.put(f"{WIZARD}/{draft_id}/steps/species?homebrew=1", json={"name": "Дарія", "species_key": MUSHROOM})
    assert down.status_code == 503 and "homebrew.voronin.app" in down.json()["detail"]
    options = _species(client, draft_id)
    assert options["homebrew_status"] == "unavailable"
    assert not any(item.get("homebrew") for item in options["species"])


def test_without_homebrew_the_step_is_the_books_only(client: TestClient) -> None:
    client.app.state.homebrew = None  # type: ignore[attr-defined]
    client.app.state.wizard.homebrew = None  # type: ignore[attr-defined]
    draft_id = _draft(client)
    assert _species(client, draft_id)["homebrew_status"] == "off"
    refused = client.put(
        f"{WIZARD}/{draft_id}/steps/species?homebrew=1", json={"name": "Дарія", "species_key": MUSHROOM}
    )
    assert refused.status_code == 422 and "вимкнено" in refused.json()["detail"]


def test_open_material_traits_come_from_bold_paragraphs() -> None:
    # Види з Open5e (Tome of Heroes) не мають features: риси — абзаци «**Назва.** текст».
    from dndsheet.characters.api.homebrew_options import text_traits

    intro, traits = text_traits(
        "Ваш персонаж-котолюд має такі риси.\n\n**Темний зір.** Ви бачите в темряві.\n\n"
        "Кольорів не розрізняєте.\n\n**Котячі кігті.** Природна зброя."
    )
    assert intro == "Ваш персонаж-котолюд має такі риси."
    assert traits == [
        ("Темний зір", "Ви бачите в темряві.\n\nКольорів не розрізняєте."),
        ("Котячі кігті", "Природна зброя."),
    ]
    assert text_traits("Лише опис.") == ("Лише опис.", [])


def test_without_the_checkbox_the_step_lists_books_and_what_the_draft_already_took(client: TestClient) -> None:
    draft_id = _draft(client)
    hidden = client.get(f"{WIZARD}/{draft_id}/steps/species").json()["options"]
    assert hidden["homebrew_status"] == "hidden"
    assert not any(item.get("homebrew") for item in hidden["species"])
    client.put(f"{WIZARD}/{draft_id}/steps/species?homebrew=1", json={"name": "Дарія", "species_key": MUSHROOM})
    again = client.get(f"{WIZARD}/{draft_id}/steps/species").json()["options"]
    assert [item["key"] for item in again["species"] if item.get("homebrew")] == [MUSHROOM]
