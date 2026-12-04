"""HTTP трекерів: шаблони систем, власний трекер, значення, відпочинок, PDF-перегляд і збереження."""

from __future__ import annotations

import os
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from dndsheet.api.app import create_app
from fastapi.testclient import TestClient

DATA_DIR = Path(__file__).resolve().parent / "_tmp_trackers_api"
API = "/api/v1/characters"


@pytest.fixture(scope="module")
def client() -> TestClient:
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    DATA_DIR.mkdir(parents=True)
    previous = os.environ.get("DNDSHEET_DATA_DIR")
    os.environ["DNDSHEET_DATA_DIR"] = str(DATA_DIR)
    try:
        app = create_app()
    finally:
        if previous is None:
            os.environ.pop("DNDSHEET_DATA_DIR", None)
        else:
            os.environ["DNDSHEET_DATA_DIR"] = previous
    if not app.state.golden_cases:
        pytest.skip("немає корпусу механік")
    try:
        yield TestClient(app)
    finally:
        shutil.rmtree(DATA_DIR, ignore_errors=True)


def _clone(client: TestClient, key: str, new_id: str) -> dict:
    case = next(item for item in client.app.state.golden_cases if item.key == key)
    client.app.state.characters.save(replace(case.character, id=new_id))
    return client.get(f"{API}/{new_id}").json()["sheet"]


def _ok(response) -> dict:  # noqa: ANN001
    assert response.status_code == 200, response.text
    return response.json()


def test_presets_are_grouped_by_system(client: TestClient) -> None:
    body = _ok(client.get(f"{API}/tracker-presets"))
    keys = {item["key"]: item for item in body["presets"]}
    assert keys["drakkenheim-contamination"]["system"].startswith("Dungeons of Drakkenheim")
    assert len(keys["drakkenheim-factions"]["trackers"]) == 5
    assert body["kinds"] == ["counter", "pips", "track", "score"]


def test_tracker_lifecycle(client: TestClient) -> None:
    sheet = _clone(client, "fighter-1", "trackers")
    assert sheet["trackers"] == []
    version = sheet["character"]["version"]

    added = _ok(
        client.post(f"{API}/trackers/trackers", json={"version": version, "preset": "drakkenheim-contamination"})
    )
    (tracker_id,) = added["tracker_ids"]
    row = added["sheet"]["trackers"][0]
    assert row["name"] == "Забруднення" and row["kind"] == "track" and row["value"] == 0
    assert row["level"] is None and row["next_level"]["at"] == 1 and row["prints_value"] is True
    assert row["preset"] == "drakkenheim-contamination"

    stale = client.patch(f"{API}/trackers/trackers/{tracker_id}", json={"version": version, "delta": 1})
    assert stale.status_code == 409

    moved = _ok(client.patch(f"{API}/trackers/trackers/{tracker_id}", json={"version": added["version"], "delta": 4}))
    row = moved["sheet"]["trackers"][0]
    assert row["value"] == 4 and row["level"]["label"] == "Рівень 4"

    bad = client.patch(f"{API}/trackers/trackers/{tracker_id}", json={"version": moved["version"], "value": 9})
    assert bad.status_code == 422

    narrowed = _ok(
        client.patch(
            f"{API}/trackers/trackers/{tracker_id}",
            json={"version": moved["version"], "fields": {"max": 3, "levels": [], "name": "Порча"}},
        )
    )
    row = narrowed["sheet"]["trackers"][0]
    assert (row["name"], row["max"], row["value"]) == ("Порча", 3, 3)

    custom = _ok(
        client.post(
            f"{API}/trackers/trackers",
            json={
                "version": narrowed["version"],
                "tracker": {"name": "Факел", "max": 60, "start": 60, "unit": "хв", "recharge": "long"},
            },
        )
    )
    torch_id = custom["tracker_ids"][0]
    burnt = _ok(client.patch(f"{API}/trackers/trackers/{torch_id}", json={"version": custom["version"], "delta": -40}))

    rest = _ok(client.post(f"{API}/trackers/rest", json={"kind": "long"}))
    assert rest["rest"]["trackers_reset"] == ["Факел: 20 → 60"]
    names = {row["name"]: row["value"] for row in rest["sheet"]["trackers"]}
    assert names == {"Порча": 3, "Факел": 60}
    assert burnt["version"] < rest["sheet"]["character"]["version"]

    printed = client.get(f"{API}/trackers/print")
    assert printed.status_code == 200
    assert "трекери" in printed.text and "Порча" in printed.text and "●●●" in printed.text

    # Запис переживає перезавантаження зі сховища.
    stored = client.app.state.characters.get("trackers")
    assert [tracker.name for tracker in stored.trackers] == ["Порча", "Факел"]

    removed = _ok(
        client.request(
            "DELETE", f"{API}/trackers/trackers/{tracker_id}", json={"version": rest["sheet"]["character"]["version"]}
        )
    )
    assert [row["name"] for row in removed["sheet"]["trackers"]] == ["Факел"]


def test_bad_requests(client: TestClient) -> None:
    sheet = _clone(client, "fighter-1", "trackers-bad")
    version = sheet["character"]["version"]
    assert client.post(f"{API}/trackers-bad/trackers", json={"version": version}).status_code == 422
    assert client.post(f"{API}/trackers-bad/trackers", json={"version": version, "preset": "nope"}).status_code == 404
    assert (
        client.post(
            f"{API}/trackers-bad/trackers", json={"version": version, "tracker": {"kind": "counter"}}
        ).status_code
        == 422
    )
    assert client.patch(f"{API}/trackers-bad/trackers/none", json={"version": version, "delta": 1}).status_code == 404
