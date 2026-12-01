"""Підказка «є новіша версія»: копії homebrew у персонажі проти останніх версій у бібліотеці гравця."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from dndsheet.api.app import create_app
from dndsheet.characters.api import router as characters_router
from dndsheet.characters.application.homebrew import copies, newer
from dndsheet.characters.domain.custom_features import CustomFeature
from dndsheet.characters.domain.inventory import Inventory, InventoryItem
from dndsheet.characters.domain.spells import OTHER_CLASS, KnownSpell
from dndsheet.compendium.infrastructure.homebrew_library import HomebrewUnavailable
from fastapi.testclient import TestClient

FEATURE, SPELL, ITEM = "hb:hb-k3x9q2m7pa@3", "hb:hb-s7pell0000@1", "hb:hb-1tem000000@2"


class FakeLibrary:
    def __init__(self) -> None:
        self.down = False
        self.asked: list[tuple[str, list[str]]] = []

    def latest(self, subject: str, ids: list[str]) -> dict[str, int]:
        self.asked.append((subject, list(ids)))
        if self.down:
            raise HomebrewUnavailable("впав")
        return {"hb-k3x9q2m7pa": 4, "hb-s7pell0000": 1}  # предмета вже немає в бібліотеці


def _with_copies(character):  # noqa: ANN001, ANN202
    return replace(
        character,
        id="hb-updates",
        custom_features=(CustomFeature(id="f1", name="Мандрівник", homebrew=FEATURE),),
        spells=(
            *character.spells,
            KnownSpell(name_en="Ember Lash", level=1, class_key=OTHER_CLASS, custom=True, homebrew=SPELL),
        ),
        inventory=Inventory(items=(InventoryItem(name_en="Lantern of Ash", homebrew=ITEM),)),
    )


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
    app.state.characters.save(_with_copies(fighter.character))
    with TestClient(app) as test_client:
        yield test_client


URL = "/api/v1/characters/hb-updates/homebrew/updates"


def test_only_copies_with_a_newer_version_are_listed(client: TestClient) -> None:
    payload = client.get(URL).json()
    assert payload == {
        "status": "ok",
        "updates": [
            {"key": FEATURE, "id": "hb-k3x9q2m7pa", "version": 3, "name": "Мандрівник", "where": "уміння", "latest": 4}
        ],
    }
    ((subject, ids),) = client.app.state.homebrew.asked  # type: ignore[attr-defined]
    assert subject == "sub-1" and set(ids) == {"hb-k3x9q2m7pa", "hb-s7pell0000", "hb-1tem000000"}


def test_homebrew_down_or_off_is_just_no_hint(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    client.app.state.homebrew.down = True  # type: ignore[attr-defined]
    assert client.get(URL).json() == {"status": "unavailable", "updates": []}
    monkeypatch.setattr(characters_router, "require_user", lambda request: SimpleNamespace(id="local", subject=None))
    assert client.get(URL).json()["status"] in ("no_id", "ok")
    client.app.state.homebrew = None  # type: ignore[attr-defined]
    assert client.get(URL).json() == {"status": "off", "updates": []}


def test_copies_are_listed_once_with_where_they_live() -> None:
    character = SimpleNamespace(
        custom_features=(SimpleNamespace(homebrew=FEATURE, name="A"), SimpleNamespace(homebrew=FEATURE, name="B")),
        spells=(SimpleNamespace(homebrew=None, name_en="Light"),),
        inventory=SimpleNamespace(items=(SimpleNamespace(homebrew="не ключ", name_en="X"),)),
        used_homebrew_rules=(
            SimpleNamespace(key="hb:hb-a5hd0m3kwe@2", name_uk="Домен попелу", name_en="Ash", category="subclass"),
        ),
    )
    found = copies(character)
    assert [(row["name"], row["where"]) for row in found] == [("A", "уміння"), ("Домен попелу", "підклас")]
    assert newer(found, {"hb-a5hd0m3kwe": 2}) == []
