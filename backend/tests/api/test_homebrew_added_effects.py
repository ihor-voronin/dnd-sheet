"""«+ Додати з homebrew»: доданий запис тримається копією цілком — його ефекти, база й бонус предмета діють."""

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
from dndsheet.characters.domain.homebrew_rules import HomebrewSnapshot
from dndsheet.compendium.infrastructure.homebrew_library import HomebrewLibrary
from fastapi.testclient import TestClient

RAW = json.loads(
    (Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "effects-library.json").read_text(
        encoding="utf-8"
    )
)
ITEMS = RAW.get("entries", RAW) if isinstance(RAW, dict) else RAW
BY_NAME = {item["compendium"]["name_en"]: item for item in ITEMS}


def _key(name: str) -> str:
    item = BY_NAME[name]
    return f"hb:{item['id']}@{item['version']}"


class FakeLibrary:
    def library(self, subject: str) -> tuple[Any, ...]:
        return tuple(HomebrewLibrary._entries(ITEMS))

    def catalog(self, kind: str, class_key: str | None = None) -> tuple[Any, ...]:
        return ()

    def latest(self, subject: str, ids: list[str]) -> dict[str, int]:
        return {}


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
    app.state.characters.save(replace(fighter.character, id="hb-add"))
    with TestClient(app) as test_client:
        yield test_client


def _sheet(client: TestClient) -> dict[str, Any]:
    return client.get("/api/v1/characters/hb-add").json()["sheet"]


def _add(client: TestClient, name: str) -> dict[str, Any]:
    version = _sheet(client)["character"]["version"]
    response = client.post("/api/v1/characters/hb-add/homebrew", json={"key": _key(name), "version": version})
    assert response.status_code == 200, response.text
    return response.json()["sheet"]


def _item_index(sheet: dict[str, Any], name: str) -> int:
    return next(i for i, item in enumerate(sheet["inventory"]["items"]) if item.get("homebrew") == _key(name))


def test_an_added_armor_becomes_real_armor_with_its_bonus_and_effects(client: TestClient) -> None:
    sheet = _add(client, "Dawnforged Plate")
    index = _item_index(sheet, "Dawnforged Plate")
    item = sheet["inventory"]["items"][index]
    assert item["kind"] == "armor" and item["magic_bonus"] == 1
    version = sheet["character"]["version"]
    equipped = client.patch(
        f"/api/v1/characters/hb-add/items/{index}", json={"fields": {"equipped": True}, "version": version}
    )
    assert equipped.status_code == 200, equipped.text
    after = equipped.json()["sheet"]
    parts = {part["label"]: part["value"] for part in after["armor_class"]["parts"]}
    assert parts["magic:Латні обладунки світанку"] == 1 and parts["armor:Латні обладунки світанку"] == 18
    resist = next(row for row in after["effects"] if row["source"]["key"] == _key("Dawnforged Plate"))
    assert resist["active"] and resist["homebrew"]


def test_an_added_wand_has_charges_and_its_spell(client: TestClient) -> None:
    sheet = _add(client, "Wand of Copper Sparks")
    item = sheet["inventory"]["items"][_item_index(sheet, "Wand of Copper Sparks")]
    assert item["charges"]["max"] == 7
    rows = [row for row in sheet["effects"] if row["source"]["key"] == _key("Wand of Copper Sparks")]
    assert rows and not any(row["active"] for row in rows)  # діє, коли налаштуєте


def test_a_cloak_with_skill_bonus_counts_on_the_sheet(client: TestClient) -> None:
    before = _sheet(client)["skills"]["stealth"]["value"]
    sheet = _add(client, "Rivermist Cloak")
    index = _item_index(sheet, "Rivermist Cloak")
    response = client.patch(
        f"/api/v1/characters/hb-add/items/{index}",
        json={"fields": {"equipped": True, "attuned": True}, "version": sheet["character"]["version"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["sheet"]["skills"]["stealth"]["value"] == before + 2


def test_the_copy_is_kept_and_dropped_with_its_row(client: TestClient) -> None:
    sheet = _add(client, "Dawnforged Plate")
    stored = client.app.state.characters.get("hb-add")  # type: ignore[attr-defined]
    assert _key("Dawnforged Plate") in {snapshot.key for snapshot in stored.used_homebrew_rules}
    index = _item_index(sheet, "Dawnforged Plate")
    removed = client.delete(
        f"/api/v1/characters/hb-add/items/{index}", params={"version": sheet["character"]["version"]}
    )
    assert removed.status_code == 200, removed.text
    stored = client.app.state.characters.get("hb-add")  # type: ignore[attr-defined]
    assert _key("Dawnforged Plate") not in {snapshot.key for snapshot in stored.used_homebrew_rules}


def test_every_effects_fixture_becomes_a_copy() -> None:
    for item in ITEMS:
        snapshot = HomebrewSnapshot.from_item(item)
        if snapshot.data.get("effects"):
            assert snapshot.copy_effects is not None and snapshot.copy_effects.id == snapshot.key


def test_a_feat_added_as_a_feature_applies_its_effects_and_asks_its_choice(client: TestClient) -> None:
    sheet = _add(client, "Road-Hardened")
    rows = {row["id"]: row for row in sheet["effects"] if row["source"]["key"] == _key("Road-Hardened")}
    assert rows["survival"]["active"] and rows["survival"]["source"]["kind"] == "feat"
    assert not rows["asi"]["active"] and rows["asi"]["choice"]["options"] == ["str", "dex"]
    assert sheet["skills"]["survival"]["proficient"]
