"""Вибір гравця для ефектів із `choose`: «+1 до Сили чи Спритності», «дві навички на вибір»."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from dndsheet.api.app import create_app
from dndsheet.characters.domain.services.effect_modifiers import (
    DAMAGE_TYPES,
    choice_options,
    collect,
    resolve_choice,
)
from dndsheet.compendium.domain.effects import Effects, Grant
from dndsheet.shared.kernel import BOOK_SKILLS, Ability
from fastapi.testclient import TestClient
from helpers import make_character

FEAT = "x/feat/road-hardened"
BLOCK = {
    "format": 1,
    "coverage": "full",
    "grants": [
        {
            "id": "asi",
            "type": "ability",
            "mode": "bonus",
            "value": 1,
            "cap": 20,
            "choose": {"count": 1, "from": ["str", "dex"]},
        },
        {"id": "skills", "type": "proficiency", "category": "skill", "choose": {"count": 2, "from": "any"}},
        {"id": "fixed", "type": "proficiency", "category": "skill", "keys": ["survival"]},
    ],
}


class Rules:
    def __init__(self, base: Any) -> None:  # noqa: ANN401
        self.base = base

    def record_effects(self, entry_id: str) -> Any:  # noqa: ANN401
        if entry_id.endswith("feat/road-hardened"):
            return SimpleNamespace(id=FEAT, effects=Effects.from_json(BLOCK))
        return None

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self.base, name)


def _grants(character: Any) -> dict[str, Any]:  # noqa: ANN401
    return {item.grant.id: item for item in collect(character) if item.source.key == FEAT}


def test_without_a_choice_the_effect_waits_and_says_what_to_pick(rules) -> None:  # noqa: ANN001
    character = make_character(Rules(rules), feats=(FEAT,))
    found = _grants(character)
    assert not found["asi"].active and found["asi"].reason == "оберіть, до чого"
    assert found["asi"].choice == {"key": f"{FEAT}#asi", "count": 1, "options": ["str", "dex"], "chosen": []}
    assert found["skills"].choice["options"] == [skill.value for skill in BOOK_SKILLS]
    assert found["fixed"].active and found["fixed"].choice is None


def test_a_choice_turns_the_effect_on(rules, calculator) -> None:  # noqa: ANN001
    character = make_character(Rules(rules), feats=(FEAT,))
    before = calculator.compute(character)
    character.set_effect_choice(f"{FEAT}#asi", ["dex"])
    character.set_effect_choice(f"{FEAT}#skills", ["stealth", "arcana"])
    found = _grants(character)
    assert found["asi"].active and found["asi"].grant.get("ability") == "dex"
    assert found["skills"].grant.get("keys") == ["stealth", "arcana"]
    sheet = calculator.compute(character)
    assert sheet.abilities[Ability.DEX].total == before.abilities[Ability.DEX].total + 1
    character.set_effect_choice(f"{FEAT}#asi", [])
    assert f"{FEAT}#asi" not in character.effect_choices


def test_a_choice_outside_the_options_is_ignored(rules) -> None:  # noqa: ANN001
    character = make_character(Rules(rules), feats=(FEAT,))
    character.effect_choices = {f"{FEAT}#asi": ("wis",)}
    assert not _grants(character)["asi"].active


def test_options_and_resolution_for_every_kind() -> None:
    def grant(kind: str, **params: Any) -> Grant:  # noqa: ANN401
        return Grant(id="g", kind=kind, params=params)

    assert choice_options(grant("defense", mode="resistance", choose={"count": 1, "from": "any"})) == list(
        DAMAGE_TYPES
    )
    assert choice_options(grant("proficiency", category="save", choose={"count": 1, "from": "any"})) == [
        ability.value for ability in Ability
    ]
    assert choice_options(grant("proficiency", category="tool", choose={"count": 1, "from": "any"})) is None
    assert choice_options(grant("spell", choose={"count": 1, "from": [{"name_en": "Light"}, "Mending"]})) == [
        "Light",
        "Mending",
    ]
    assert choice_options(grant("note", text="x")) is None
    defense = resolve_choice(grant("defense", mode="resistance", choose={"count": 1, "from": "any"}), ("fire",))
    assert defense[0].get("damage") == ["fire"] and "choose" not in defense[0].params
    two = resolve_choice(grant("ability", mode="bonus", value=1, choose={"count": 2, "from": "any"}), ("str", "con"))
    assert [(item.id, item.get("ability")) for item in two] == [("g:str", "str"), ("g:con", "con")]
    spell = resolve_choice(grant("spell", choose={"count": 1, "from": "any"}), ("Light",))
    assert spell[0].get("spell") == {"name_en": "Light"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DNDSHEET_AUTH", "off")
    app = create_app()
    if not app.state.golden_cases:
        pytest.skip("немає корпусу механік")
    fighter = next(case for case in app.state.golden_cases if case.key == "fighter-1")
    character = replace(fighter.character, id="choices-1", feats=(FEAT,))
    source = type(character.rules)
    book = source.record_effects

    def record_effects(self: Any, entry_id: str) -> Any:  # noqa: ANN401
        if entry_id.endswith("feat/road-hardened"):
            return SimpleNamespace(id=FEAT, effects=Effects.from_json(BLOCK))
        return book(self, entry_id)

    monkeypatch.setattr(source, "record_effects", record_effects)
    app.state.characters.save(character)
    with TestClient(app) as test_client:
        yield test_client


def test_the_sheet_asks_and_the_endpoint_checks_the_options(client: TestClient) -> None:
    sheet = client.get("/api/v1/characters/choices-1").json()["sheet"]
    asi = next(row for row in sheet["effects"] if row["id"] == "asi")
    assert asi["choice"]["options"] == ["str", "dex"] and not asi["active"]
    url = "/api/v1/characters/choices-1/effect-choices"
    bad = client.post(url, json={"key": f"{FEAT}#asi", "values": ["wis"]})
    assert bad.status_code == 422 and "оберіть рівно 1" in bad.text
    assert client.post(url, json={"key": f"{FEAT}#nope", "values": ["str"]}).status_code == 422
    assert client.post(url, json={"key": f"{FEAT}#asi", "values": "str"}).status_code == 422
    version = client.get("/api/v1/characters/choices-1").json()["sheet"]["character"]["version"]
    good = client.post(url, json={"key": f"{FEAT}#asi", "values": ["str"], "version": version})
    assert good.status_code == 200, good.text
    asi = next(row for row in good.json()["sheet"]["effects"] if row["id"] == "asi")
    assert asi["active"] and asi["choice"]["chosen"] == ["str"]
    cleared = client.post(url, json={"key": f"{FEAT}#asi", "values": [], "version": good.json()["version"]})
    assert not next(row for row in cleared.json()["sheet"]["effects"] if row["id"] == "asi")["active"]
