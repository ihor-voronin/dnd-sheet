"""Книжкова передісторія з вибором навичок (Haunted One: дві з чотирьох, одна екзотична мова) у візарді."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dndsheet.api.app import create_app
from fastapi.testclient import TestClient

WIZARD = "/api/v1/characters/wizard"
STEPS = [
    ("species", {"name": "Тінь", "species_key": "human"}),
    ("class", {"class_key": "fighter"}),
    (
        "abilities",
        {"method": "standard_array", "scores": {"str": 15, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 8}},
    ),
]
FIGHTER = [
    {"kind": "skill", "value": "athletics", "source": {"kind": "class", "key": "fighter"}},
    {"kind": "skill", "value": "intimidation", "source": {"kind": "class", "key": "fighter"}},
]


def background(value: str) -> dict:
    return {"kind": "skill", "value": value, "source": {"kind": "background", "key": "haunted one"}}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DNDSHEET_AUTH", "off")
    app = create_app()
    if not app.state.golden_cases:
        pytest.skip("немає корпусу механік")
    with TestClient(app) as test_client:
        yield test_client


def _draft(client: TestClient) -> str:
    draft_id = client.post(WIZARD).json()["draft"]["id"]
    for step, body in STEPS:
        assert client.put(f"{WIZARD}/{draft_id}/steps/{step}", json=body).status_code == 200
    return draft_id


def _pick(client: TestClient, draft_id: str, *skills: str, languages: tuple[str, ...] = ()):  # noqa: ANN202
    picks = [*FIGHTER, *(background(skill) for skill in skills)]
    picks += [
        {"kind": "language", "value": value, "source": {"kind": "background", "key": "haunted one"}}
        for value in languages
    ]
    return client.put(
        f"{WIZARD}/{draft_id}/steps/background",
        json={"background_key": "haunted one", "alignment": "neutral", "picks": picks},
    )


def test_the_step_lists_the_books_choices(client: TestClient) -> None:
    draft_id = _draft(client)
    options = client.get(f"{WIZARD}/{draft_id}/steps/background").json()["options"]
    row = next(item for item in options["backgrounds"] if item["key"] == "haunted one")
    assert row["skill_any"] == 0
    assert row["skill_choices"] == [{"count": 2, "from": ["arcana", "investigation", "religion", "survival"]}]
    assert row["languages_any_standard"] == 1
    assert row["languages_custom_any"] == [{"count": 1, "text_uk": "одна екзотична мова"}]


def test_skills_come_from_the_list_and_both_are_required(client: TestClient) -> None:
    draft_id = _draft(client)
    outside = _pick(client, draft_id, "arcana", "stealth")
    assert outside.status_code == 422 and "переліку" in outside.text
    missing = _pick(client, draft_id, "arcana")
    assert missing.status_code == 422 and "2 навичок на вибір" in missing.text
    ok = _pick(client, draft_id, "arcana", "religion", languages=("elvish", "abyssal"))
    assert ok.status_code == 200, ok.text
    too_many = _pick(client, draft_id, "arcana", "religion", "survival")
    assert too_many.status_code == 422
