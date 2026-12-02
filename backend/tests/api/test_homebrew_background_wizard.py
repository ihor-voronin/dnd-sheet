"""Візард: передісторії з каталогу homebrew (хвиля 3) — після книг, з механікою, вибором ефектів і спорядженням."""

from __future__ import annotations

import copy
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
)
from fastapi.testclient import TestClient

WIZARD = "/api/v1/characters/wizard"
ENTRY = "hb-cs7ndk3m2q"
KEY = f"hb:{ENTRY}@2"
TOME = {
    "document_key": "toh",
    "document_title": "Tome of Heroes",
    "document_short": "Tome of Heroes",
    "publisher": "Kobold Press",
    "authors": "Kobold Press",
    "game_system": "5e-2014",
    "license": "OGL-1.0a",
    "url": "https://open5e.com/backgrounds/toh_crime-syndicate-member",
}
RECORD: dict[str, Any] = {
    "id": ENTRY,
    "category": "background",
    "version": 2,
    "source": TOME,
    "compendium": {
        "id": f"homebrew/background/{ENTRY}",
        "schema": "compendium-entry/1",
        "source_id": "homebrew",
        "category": "background",
        "name_en": "Crime Syndicate Member",
        "name_uk": "Член злочинного синдикату",
        "edition": "2014",
        "license": "homebrew",
        "url": f"https://homebrew.voronin.app/e/{ENTRY}",
        "page": None,
        "text_en": "Ви виросли серед злочинців.\n\n**Вибір за книгою:** навичка — Проникливість або Переконання.",
        "text_uk": "Ви виросли серед злочинців.\n\n**Вибір за книгою:** навичка — Проникливість або Переконання.",
        "data": {
            "feature": "Кримінальний звʼязок",
            "effects": {
                "format": 1,
                "coverage": "full",
                "grants": [
                    {
                        "id": "skill",
                        "type": "proficiency",
                        "category": "skill",
                        "choose": {"count": 1, "from": ["insight", "persuasion"]},
                    }
                ],
            },
        },
        "status": "verified",
        "fetched_at": None,
        "notes": [],
    },
    "mechanics": {
        "name_en": "Crime Syndicate Member",
        "source_id": "homebrew",
        "edition": "classic",
        "skill_proficiencies": ["deception", "culture"],
        "skill_any": 0,
        "tool_proficiencies": ["thieves' tools"],
        "tools_any": 0,
        "languages": ["thieves' cant"],
        "languages_custom": [{"name_en": "Syndicate Signs", "name_uk": "знаки синдикату"}],
        "languages_any_standard": 0,
        "feature": "Criminal Contact",
        "starting_equipment": [
            {
                "_": [
                    {"item": "crowbar"},
                    {"special": "dark common clothes including a hood", "text_uk": "темний одяг із каптуром"},
                    {"money": {"gp": 15}},
                ]
            },
            {"a": [{"item": "dagger"}], "b": [{"item": "club"}], "c": [{"item": "sling"}]},
        ],
    },
}
STEPS: list[tuple[str, dict]] = [
    ("species", {"name": "Тінь", "species_key": "human"}),
    ("class", {"class_key": "fighter"}),
    (
        "abilities",
        {"method": "standard_array", "scores": {"str": 15, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 8}},
    ),
]
FIGHTER_SKILLS = [
    {"kind": "skill", "value": "athletics", "source": {"kind": "class", "key": "fighter"}},
    {"kind": "skill", "value": "intimidation", "source": {"kind": "class", "key": "fighter"}},
]


class FakeCatalog:
    """homebrew з однією публічною передісторією."""

    def catalog(self, kind: str, class_key: str | None = None) -> tuple[CatalogItem, ...]:
        if kind != "background":
            return ()
        row = {
            "id": ENTRY,
            "category": "background",
            "version": 2,
            "name_uk": RECORD["compendium"]["name_uk"],
            "name_en": RECORD["compendium"]["name_en"],
            "game_system": "5e-2014",
            "source": TOME,
        }
        return tuple(HomebrewLibrary._catalog_items([row], kind))

    def record(self, entry_id: str, version: int) -> Mapping[str, Any]:
        if (entry_id, version) != (ENTRY, 2):
            raise HomebrewNotFound(entry_id)
        return copy.deepcopy(RECORD)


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
    draft_id = client.post(WIZARD).json()["draft"]["id"]
    for step, body in STEPS:
        response = client.put(f"{WIZARD}/{draft_id}/steps/{step}", json=body)
        assert response.status_code == 200, f"{step}: {response.text}"
    return draft_id


def _pick(client: TestClient, draft_id: str, **extra: Any) -> Any:  # noqa: ANN401
    body = {"background_key": KEY, "alignment": "neutral", "picks": FIGHTER_SKILLS, **extra}
    return client.put(f"{WIZARD}/{draft_id}/steps/background?homebrew=1", json=body)


def test_the_step_offers_it_after_the_books_only_with_the_checkbox(client: TestClient) -> None:
    draft_id = _draft(client)
    hidden = client.get(f"{WIZARD}/{draft_id}/steps/background").json()["options"]
    assert hidden["homebrew_status"] == "hidden"
    assert not any(item.get("homebrew") for item in hidden["backgrounds"])
    options = client.get(f"{WIZARD}/{draft_id}/steps/background?homebrew=1").json()["options"]
    assert options["homebrew_status"] == "ok"
    keys = [item["key"] for item in options["backgrounds"]]
    assert keys.index(KEY) == len(keys) - 2 and keys[-1] == "custom"  # після книг, перед «власною»
    row = options["backgrounds"][-2]
    assert row["name_uk"] == "Член злочинного синдикату"
    assert row["skill_proficiencies"] == ["culture", "deception"] and row["languages"] == ["thieves' cant"]
    assert row["choices"] == [
        {"id": "skill", "kind": "proficiency", "category": "skill", "count": 1, "options": ["insight", "persuasion"]}
    ]
    assert row["equipment"][-1]["choices"] == ["dagger", "club", "sling"] and row["money"] == {"gp": 15}
    assert row["homebrew"] == {"key": KEY, "system": None}
    assert row["homebrew_credit"]["document_title"] == "Tome of Heroes"


def test_picking_it_keeps_the_copy_and_its_choice_and_the_character_gets_everything(client: TestClient) -> None:
    draft_id = _draft(client)
    bad = _pick(client, draft_id, effect_choices={"skill": ["stealth"]})
    assert bad.status_code == 422
    response = _pick(client, draft_id, effect_choices={"skill": ["insight"]})
    assert response.status_code == 200, response.text
    assert response.json()["answers"]["effect_choices"] == {"skill": ["insight"]}
    assert response.json()["draft"]["homebrew_names"][KEY] == "Член злочинного синдикату"
    equipment = client.get(f"{WIZARD}/{draft_id}/steps/equipment").json()["options"]["background"]
    assert [row["text"] for row in equipment["equipment"]][:2] == ["crowbar", "dark common clothes including a hood"]
    assert equipment["money"] == {"gp": 15}
    for step, body in (("equipment", {"items": [], "money": {"gp": 15}}),):
        assert client.put(f"{WIZARD}/{draft_id}/steps/{step}", json=body).status_code == 200
    finished = client.post(f"{WIZARD}/{draft_id}/finish")
    assert finished.status_code == 200, finished.text
    sheet = client.get(f"/api/v1/characters/{finished.json()['character_id']}").json()["sheet"]
    skills = sheet["skills"]
    assert skills["deception"]["proficient"] and skills["insight"]["proficient"]
    assert skills["culture"]["proficient"]  # Культура — лише з володінням, тут є
    assert "engineering" not in skills
    details = sheet["background_details"]
    assert details["homebrew"] == KEY and {"thieves' cant", "знаки синдикату"} <= set(details["languages"])
    assert details["description_uk"].startswith("Ви виросли") and details["money"] == {"gp": 15}
