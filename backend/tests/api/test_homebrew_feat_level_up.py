"""Підвищення рівня: риса з бібліотеки гравця на homebrew — окремою групою, з ефектами й вибором одразу."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from dndsheet.api.app import create_app
from dndsheet.characters.api import router as characters_router
from dndsheet.characters.domain.class_level import CharacterClass
from dndsheet.compendium.infrastructure.homebrew_library import HomebrewLibrary, HomebrewUnavailable
from fastapi.testclient import TestClient

ITEMS = json.loads(
    (Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "effects-library.json").read_text(
        encoding="utf-8"
    )
)
ITEMS = ITEMS.get("entries", ITEMS) if isinstance(ITEMS, dict) else ITEMS
FEAT = next(item for item in ITEMS if item["category"] == "feat")
KEY = f"hb:{FEAT['id']}@{FEAT['version']}"
URL = "/api/v1/characters/hb-feat/level-up?homebrew=1"  # галочка «Показати homebrew»


class FakeLibrary:
    def __init__(self) -> None:
        self.down = False

    def library(self, subject: str) -> tuple[Any, ...]:
        if self.down:
            raise HomebrewUnavailable("впав")
        return tuple(HomebrewLibrary._entries(ITEMS))

    def catalog(self, kind: str, class_key: str | None = None) -> tuple[Any, ...]:
        return ()


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DNDSHEET_AUTH", "off")
    app = create_app()
    if not app.state.golden_cases:
        pytest.skip("немає корпусу механік")
    app.state.homebrew = FakeLibrary()
    real = characters_router.require_user
    monkeypatch.setattr(
        characters_router, "require_user", lambda request: SimpleNamespace(id=real(request).id, subject="sub-1")
    )
    fighter = next(case for case in app.state.golden_cases if case.key == "fighter-1")
    classes = [CharacterClass(class_key="fighter", level=3, subclass_key="phb-2014/subclass/champion")]
    app.state.characters.save(replace(fighter.character, id="hb-feat", classes=classes))
    with TestClient(app) as test_client:
        yield test_client


def _version(client: TestClient) -> int:
    return client.get("/api/v1/characters/hb-feat").json()["sheet"]["character"]["version"]


def test_the_plan_offers_library_feats_with_their_choices(client: TestClient) -> None:
    offer = client.get(URL).json()["homebrew_feats"]
    assert offer["status"] == "ok"
    (feat,) = offer["options"]
    assert feat["key"] == KEY and feat["name"] == FEAT["compendium"]["name_uk"]
    assert feat["choices"] == [{"id": "asi", "kind": "ability", "count": 1, "options": ["str", "dex"]}]
    assert feat["homebrew"]["key"] == KEY


def test_taking_a_homebrew_feat_applies_its_effects_and_the_choice(client: TestClient) -> None:
    before = client.get("/api/v1/characters/hb-feat").json()["sheet"]
    body = {"class_key": "fighter", "feat_key": KEY, "effect_choices": {"asi": ["dex"]}, "version": _version(client)}
    response = client.post(URL, json=body)
    assert response.status_code == 200, response.text
    sheet = response.json()["sheet"]
    assert sheet["abilities"]["dex"]["total"] == before["abilities"]["dex"]["total"] + 1
    rows = {row["id"]: row for row in sheet["effects"] if row["source"]["key"] == KEY}
    assert rows["asi"]["active"] and rows["survival"]["active"]
    feat = next(item for item in sheet["feat_details"] if item.get("homebrew") == KEY)
    assert feat["name_uk"] == FEAT["compendium"]["name_uk"]
    # Копія живе в персонажі: homebrew більше не потрібен.
    client.app.state.homebrew.down = True  # type: ignore[attr-defined]
    again = client.get("/api/v1/characters/hb-feat").json()["sheet"]
    assert any(row["source"]["key"] == KEY and row["active"] for row in again["effects"])


def test_the_choice_can_wait_for_the_sheet(client: TestClient) -> None:
    response = client.post(URL, json={"class_key": "fighter", "feat_key": KEY, "version": _version(client)})
    assert response.status_code == 200, response.text
    asi = next(row for row in response.json()["sheet"]["effects"] if row["id"] == "asi")
    assert not asi["active"] and asi["choice"]["options"] == ["str", "dex"]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"feat_key": "hb:hb-zzzzzzzzzz@1"}, "немає у вашій бібліотеці"),
        ({"feat_key": KEY, "effect_choices": {"asi": ["wis"]}}, "оберіть рівно 1"),
        ({"feat_key": KEY, "effect_choices": {"survival": ["x"]}}, "не просить вибору"),
        ({"feat_key": KEY, "effect_choices": ["dex"]}, "effect_choices має бути"),
    ],
)
def test_bad_homebrew_feats_are_refused(client: TestClient, body: dict[str, Any], message: str) -> None:
    response = client.post(URL, json={"class_key": "fighter", "version": _version(client), **body})
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_homebrew_down_says_so(client: TestClient) -> None:
    client.app.state.homebrew.down = True  # type: ignore[attr-defined]
    assert client.get(URL).json()["homebrew_feats"] == {"status": "unavailable", "options": []}
    response = client.post(URL, json={"class_key": "fighter", "feat_key": KEY, "version": _version(client)})
    assert response.status_code == 503


def test_without_the_checkbox_the_library_is_not_asked(client: TestClient) -> None:
    hidden = client.get(URL.split("?", maxsplit=1)[0]).json()["homebrew_feats"]
    assert hidden == {"status": "hidden", "options": []}
