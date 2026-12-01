"""Homebrew на листі: бібліотека гравця для персонажа й копія запису в ньому (docs/homebrew.md)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from dndsheet.api.app import create_app
from dndsheet.characters.api import router as characters_router
from dndsheet.compendium.domain.entry import CompendiumEntry
from dndsheet.compendium.domain.homebrew import HomebrewCredit
from dndsheet.compendium.infrastructure.homebrew_library import HomebrewEntry, HomebrewUnavailable
from fastapi.testclient import TestClient

API = "/api/v1/characters"
RECORDS = json.loads(
    (Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "records.json").read_text(
        encoding="utf-8"
    )
)
ITEM = {
    **RECORDS[1],
    "id": "homebrew/item/hb-zz99yy88xx",
    "category": "item",
    "name_uk": "Ліхтар мандрівника",
    "text_uk": "Світить там, де нема доріг.",
    "data": {},
}


DEEP_MAGIC = {
    "document_key": "deepm",
    "document_title": "Deep Magic",
    "publisher": "Kobold Press",
    "authors": "",
    "game_system": "5e-2014",
    "license": "OGL-1.0a",
    "url": "https://open5e.com/spells/deepm_ember-thread",
}
SPELL_OPEN = {**RECORDS[1], "id": "homebrew/spell/hb-oo11pp22qq", "name_uk": "Нитка жару"}
ITEM_A5E = {**ITEM, "id": "homebrew/item/hb-aa55ee55gg", "name_uk": "Компас мандрів"}


def _entry(record: dict, version: int = 1, credit: HomebrewCredit | None = None) -> HomebrewEntry:
    return HomebrewEntry(
        id=record["id"].rsplit("/", 1)[1],
        category=record["category"],
        version=version,
        compendium=CompendiumEntry.from_record(record),
        mechanics=None,
        credit=credit,
    )


class FakeLibrary:
    def __init__(self) -> None:
        self.entries = [
            _entry(RECORDS[0], 3),
            _entry(RECORDS[1]),
            _entry(ITEM, 2),
            _entry(SPELL_OPEN, 1, HomebrewCredit.from_json("source", DEEP_MAGIC)),
            _entry(
                ITEM_A5E, 1, HomebrewCredit.from_json("based_on", {**DEEP_MAGIC, "game_system": "a5e", "url": None})
            ),
        ]
        self.down = False
        self.subjects: list[str] = []

    def library(self, subject: str) -> tuple[HomebrewEntry, ...]:
        self.subjects.append(subject)
        if self.down:
            raise HomebrewUnavailable("впав")
        return tuple(self.entries)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DNDSHEET_AUTH", "off")
    app = create_app()
    if not app.state.golden_cases:
        pytest.skip("немає корпусу механік")
    app.state.homebrew = FakeLibrary()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def player(monkeypatch: pytest.MonkeyPatch) -> None:
    """Гравець, що входив через id.voronin.app: у нього є `sub`, за яким його знає homebrew."""
    real = characters_router.require_user
    monkeypatch.setattr(
        characters_router, "require_user", lambda request: SimpleNamespace(id=real(request).id, subject="sub-1")
    )


def _clone(client: TestClient, new_id: str) -> int:
    case = next(item for item in client.app.state.golden_cases if item.key == "fighter-1")  # type: ignore[attr-defined]
    client.app.state.characters.save(replace(case.character, id=new_id))  # type: ignore[attr-defined]
    return client.get(f"{API}/{new_id}").json()["sheet"]["character"]["version"]


def test_the_library_lists_what_can_be_added(client: TestClient, player: None) -> None:
    _clone(client, "hb-list")
    body = client.get(f"{API}/hb-list/homebrew").json()
    assert body["status"] == "ok"
    first = body["entries"][0]
    assert first["key"] == "hb:hb-k3x9q2m7pa@3" and first["category_uk"] == "клас" and first["name"] == "Мандрівник"
    assert first["features"][0] == {"name": "Лють предків", "level": 3, "uses": 2, "per": "long"}
    assert not first["taken"]
    assert client.app.state.homebrew.subjects == ["sub-1"]  # type: ignore[attr-defined]


def test_a_class_becomes_features_with_counters_a_spell_and_an_item_copies(client: TestClient, player: None) -> None:
    version = _clone(client, "hb-add")
    added = client.post(f"{API}/hb-add/homebrew", json={"key": "hb:hb-k3x9q2m7pa@3", "version": version}).json()
    features = [row for row in added["sheet"]["custom_features"] if row["homebrew"] == "hb:hb-k3x9q2m7pa@3"]
    assert [row["name"] for row in features] == ["Мандрівник", "Лють предків", "Дорожній відпочинок"]
    assert features[0]["origin"] == "homebrew · клас" and features[0]["uses"] is None
    assert (features[1]["uses"], features[1]["recharge"], features[1]["level"]) == (2, "long", 3)
    assert (features[2]["uses"], features[2]["recharge"]) == (1, "short")

    added = client.post(
        f"{API}/hb-add/homebrew", json={"key": "hb:hb-ab12cd34ef@1", "version": added["version"]}
    ).json()
    spell = next(row for row in added["sheet"]["spells"] if row.get("homebrew") == "hb:hb-ab12cd34ef@1")
    assert spell["custom"] and spell["level"] == 1 and spell["class_key"] == "other"
    assert spell["name_en"] == "Жаринна нитка" and spell["school"] == "evocation"

    added = client.post(
        f"{API}/hb-add/homebrew", json={"key": "hb:hb-zz99yy88xx@2", "version": added["version"]}
    ).json()
    item = next(row for row in added["sheet"]["inventory"]["items"] if row["homebrew"] == "hb:hb-zz99yy88xx@2")
    assert item["name_en"] == "Ліхтар мандрівника" and item["notes"] == "Світить там, де нема доріг."

    # Копія в персонажі: після перезавантаження ключі на місці, а бібліотека бачить «уже додано».
    again = client.get(f"{API}/hb-add").json()["sheet"]
    assert sum(row["homebrew"] is not None for row in again["custom_features"]) == 3
    listing = client.get(f"{API}/hb-add/homebrew").json()["entries"]
    added_keys = {"hb:hb-k3x9q2m7pa@3", "hb:hb-ab12cd34ef@1", "hb:hb-zz99yy88xx@2"}
    assert {entry["key"] for entry in listing if entry["taken"]} == added_keys


def test_the_same_entry_twice_or_a_stale_version_is_refused(client: TestClient, player: None) -> None:
    version = _clone(client, "hb-twice")
    version = client.post(f"{API}/hb-twice/homebrew", json={"key": "hb:hb-ab12cd34ef@1", "version": version}).json()[
        "version"
    ]
    twice = client.post(f"{API}/hb-twice/homebrew", json={"key": "hb:hb-ab12cd34ef@1", "version": version})
    assert twice.status_code == 422 and "уже є" in twice.json()["detail"]
    stale = client.post(f"{API}/hb-twice/homebrew", json={"key": "hb:hb-k3x9q2m7pa@2", "version": version})
    assert stale.status_code == 404


def test_without_id_sign_in_without_config_or_with_homebrew_down(client: TestClient, player: None) -> None:
    version = _clone(client, "hb-states")
    client.app.state.homebrew.down = True  # type: ignore[attr-defined]
    assert client.get(f"{API}/hb-states/homebrew").json() == {"status": "unavailable", "entries": []}
    down = client.post(f"{API}/hb-states/homebrew", json={"key": "hb:hb-ab12cd34ef@1", "version": version})
    assert down.status_code == 503
    client.app.state.homebrew = None  # type: ignore[attr-defined]
    assert client.get(f"{API}/hb-states/homebrew").json()["status"] == "off"


def test_a_player_without_id_has_no_homebrew(client: TestClient) -> None:
    _clone(client, "hb-noid")
    assert client.get(f"{API}/hb-noid/homebrew").json() == {"status": "no_id", "entries": []}


def test_an_open_material_keeps_its_credit_wherever_its_text_is(client: TestClient, player: None) -> None:
    # Відкриті матеріали (OGL, CC-BY) вимагають подяки скрізь, де показано текст: у бібліотеці,
    # у копії в персонажі (і після правок гравця) та в PDF.
    version = _clone(client, "hb-credit")
    listing = {entry["key"]: entry for entry in client.get(f"{API}/hb-credit/homebrew").json()["entries"]}
    assert listing["hb:hb-k3x9q2m7pa@3"]["credit"] is None
    credit = listing["hb:hb-oo11pp22qq@1"]["credit"]
    assert credit["line"] == "Джерело: Deep Magic, Kobold Press · OGL 1.0a" and credit["system"] is None
    assert credit["url"] == DEEP_MAGIC["url"]
    assert credit["license_url"] == "https://homebrew.voronin.app/licenses#deepm"
    assert (credit["source_line"], credit["license_name"]) == ("Джерело: Deep Magic, Kobold Press", "OGL 1.0a")

    added = client.post(f"{API}/hb-credit/homebrew", json={"key": "hb:hb-oo11pp22qq@1", "version": version}).json()
    added = client.post(
        f"{API}/hb-credit/homebrew", json={"key": "hb:hb-aa55ee55gg@1", "version": added["version"]}
    ).json()
    item = next(row for row in added["sheet"]["inventory"]["items"] if row["homebrew"] == "hb:hb-aa55ee55gg@1")
    assert item["homebrew_credit"]["line"] == "На основі: Deep Magic, Kobold Press · OGL 1.0a"
    assert item["homebrew_credit"]["system"] == "Інша система: Advanced 5th Edition"

    edited = client.patch(
        f"{API}/hb-credit/spells",
        json={
            "version": added["version"],
            "name_en": "Нитка жару",
            "class_key": "other",
            "fields": {"description": "Мій варіант тексту."},
        },
    )
    assert edited.status_code == 200, edited.text
    sheet = client.get(f"{API}/hb-credit").json()["sheet"]
    spell = next(row for row in sheet["spells"] if row["name_en"] == "Нитка жару")
    assert spell["description"] == "Мій варіант тексту." and spell["homebrew"] == "hb:hb-oo11pp22qq@1"
    assert spell["homebrew_credit"]["document_title"] == "Deep Magic"

    printed = client.get(f"{API}/hb-credit/print").text
    licence = "текст ліцензії: https://homebrew.voronin.app/licenses#deepm"
    assert f"Джерело: Deep Magic, Kobold Press · OGL 1.0a · {licence}" in printed
    assert "Інша система: Advanced 5th Edition" in printed


def test_editing_a_homebrew_feature_keeps_it_a_homebrew_copy(client: TestClient, player: None) -> None:
    version = _clone(client, "hb-edit")
    added = client.post(f"{API}/hb-edit/homebrew", json={"key": "hb:hb-k3x9q2m7pa@3", "version": version}).json()
    feature = next(row for row in added["sheet"]["custom_features"] if row["homebrew"] == "hb:hb-k3x9q2m7pa@3")
    changed = client.patch(
        f"{API}/hb-edit/custom-features/{feature['id']}",
        json={"version": added["version"], "fields": {"text": "Правка гравця."}},
    )
    assert changed.status_code == 200, changed.text
    row = next(item for item in changed.json()["sheet"]["custom_features"] if item["id"] == feature["id"])
    assert row["text"] == "Правка гравця." and row["homebrew"] == "hb:hb-k3x9q2m7pa@3"


def test_a_character_with_a_homebrew_species_renders_everywhere(client: TestClient, player: None) -> None:
    # Хвиля 2: вид і підраса з homebrew живуть копією в персонажі; лист, PDF і список не питають homebrew.
    import json as _json

    from dndsheet.characters.domain.homebrew_rules import HomebrewSnapshot

    library = Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "wave2-library.json"
    entries = {item["id"]: item for item in _json.loads(library.read_text(encoding="utf-8"))["entries"]}
    parent, child = (HomebrewSnapshot.from_item(entries[key]) for key in ("hb-g7ybfk2m4q", "hb-q2kc8w5zrt"))
    _clone(client, "hb-species")
    stored = client.app.state.characters.get("hb-species")  # type: ignore[attr-defined]
    character = replace(stored, homebrew_rules=(parent, child))
    character.set_species(parent.key, child.key)
    client.app.state.characters.save(character)  # type: ignore[attr-defined]
    client.app.state.homebrew = None  # type: ignore[attr-defined]

    sheet = client.get(f"{API}/hb-species")
    assert sheet.status_code == 200, sheet.text
    again = client.app.state.characters.get("hb-species")  # type: ignore[attr-defined]
    assert [snapshot.key for snapshot in again.homebrew_rules] == [parent.key, child.key]
    species = sheet.json()["sheet"]["character"]["species"]
    assert (species["key"], species["name_en"], species["subspecies"]) == (child.key, "Acid Cap", child.key)
    # Українська назва, вміння й подяка — з копій у персонажі (батько й підраса).
    assert species["name_uk"] == child.name_uk
    assert [part["key"] for part in species["homebrew"]] == [parent.key, child.key]
    assert all(part["traits"] for part in species["homebrew"])
    from dndsheet.characters.api.print_view import _homebrew_traits

    printed_traits = _homebrew_traits(species)
    assert printed_traits and all(item["meta"] in ("вид · homebrew", "подяка") for item in printed_traits)
    printed = client.get(f"{API}/hb-species/print")
    assert printed.status_code == 200, printed.text[:500]
    listed = client.get(API)
    assert listed.status_code == 200, listed.text[:500]
