"""Каталог homebrew для візарда: список видів і записи версій (contract/homebrew-api, фейковий homebrew)."""

from __future__ import annotations

import json
import threading
import urllib.parse
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import jsonschema
import jwt
import pytest
from dndsheet.compendium.infrastructure.homebrew_library import (
    CATALOG_SUBJECT,
    HomebrewLibrary,
    HomebrewNotFound,
    HomebrewRecords,
    HomebrewUnavailable,
)
from dndsheet.compendium.infrastructure.homebrew_signing import AUDIENCE, ISSUER, HomebrewSigner
from dndsheet.shared.errors import NotFoundError, UnavailableError

CONTRACT = Path(__file__).resolve().parents[3] / "contract"
API = CONTRACT / "homebrew-api"
LIBRARY = json.loads((CONTRACT / "fixtures" / "homebrew" / "wave2-library.json").read_text(encoding="utf-8"))[
    "entries"
]


def _schema(name: str) -> dict[str, Any]:
    return json.loads((API / name).read_text(encoding="utf-8"))


def _row(item: dict[str, Any]) -> dict[str, Any]:
    """Рядок каталогу з запису бібліотеки — як його будує homebrew."""
    data = item["compendium"]["data"]
    row = {
        "id": item["id"],
        "category": item["category"],
        "version": item["version"],
        "name_uk": item["compendium"]["name_uk"],
        "name_en": item["compendium"]["name_en"],
        "game_system": None,
    }
    if item["category"] == "species" and data.get("subrace_of"):
        row["subrace_of"] = data["subrace_of"]
    if item["category"] == "subclass":
        row["class"] = data["class"]
    return row


class _Homebrew(BaseHTTPRequestHandler):
    signer: HomebrewSigner
    entries: list[dict[str, Any]]
    status = 200
    calls: list[str]

    def do_GET(self) -> None:  # noqa: N802
        self.calls.append(self.path)
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        kid = jwt.get_unverified_header(token)["kid"]
        key = next(jwt.PyJWK(item) for item in self.signer.jwks()["keys"] if item["kid"] == kid)
        claims = jwt.decode(token, key.key, algorithms=["EdDSA"], audience=AUDIENCE, issuer=ISSUER)
        assert claims["sub"] == CATALOG_SUBJECT
        if self.status != 200:
            return self._send(self.status, {"code": "unavailable"})
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path == "/api/v1/dnd/catalog":
            rows = [_row(item) for item in self.entries if item["category"] == query["kind"]]
            rows += [{"id": "nope"}]  # хибний рядок відкидається
            etag = f'"{len(rows)}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.end_headers()
                return None
            return self._send(200, {"entries": rows}, etag)
        entry_id = url.path.rsplit("/", 1)[1]
        found = [
            item for item in self.entries if item["id"] == entry_id and str(item["version"]) == query.get("version")
        ]
        if not found:
            return self._send(404, {"code": "not_found"})
        return self._send(200, found[0])

    def _send(self, status: int, body: Any, etag: str | None = None) -> None:  # noqa: ANN401
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args: Any) -> None:  # noqa: ANN401
        pass


@pytest.fixture
def homebrew() -> Iterator[tuple[type[_Homebrew], HomebrewLibrary]]:
    signer = HomebrewSigner.from_env(HomebrewSigner.generate())
    assert signer is not None
    handler = type("Handler", (_Homebrew,), {"signer": signer, "entries": list(LIBRARY), "status": 200, "calls": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield handler, HomebrewLibrary(f"http://127.0.0.1:{server.server_address[1]}", signer)
    finally:
        server.shutdown()


def test_the_pinned_list_fixture_matches_its_schema_and_reads() -> None:
    answer = json.loads((API / "fixtures" / "catalog-species.json").read_text(encoding="utf-8"))
    jsonschema.validate(instance=answer, schema=_schema("catalog.schema.json"))
    items = list(HomebrewLibrary._catalog_items(answer["entries"], "species"))
    assert [item.name_en for item in items] == ["Deep Halfling", "Alseid", "Mushroomfolk", "Acid Cap"]
    deep, alseid = items[0], items[1]
    assert (deep.parent, deep.game_system, deep.credit) == ("halfling", "5e-2014", None)
    assert alseid.credit is not None and alseid.credit.document_title == "Tome of Heroes"
    assert items[3].parent == "homebrew/species/hb-g7ybfk2m4q"


def test_the_wave2_records_are_record_answers() -> None:
    schema = _schema("entry.schema.json")
    # id у фікстурі хвилі 2 — не з абетки homebrew (base32, без 0/1/8/9); dnd читає ширше `[a-z0-9]`.
    del schema["properties"]["id"]["pattern"]
    # Подяка у фікстурі коротша за схему homebrew (без document_key тощо): її читає library_credit.
    for item in LIBRARY:
        jsonschema.validate(instance={k: v for k, v in item.items() if k not in ("source", "based_on")}, schema=schema)


def test_the_catalog_is_signed_for_dnd_catalog_and_cached_by_etag(homebrew) -> None:  # noqa: ANN001
    handler, library = homebrew
    first = library.catalog("species")
    assert [item.key for item in first] == [
        "hb:hb-g7ybfk2m4q@3",
        "hb:hb-q2kc8w5zrt@1",
        "hb:hb-d4nr6xh2ve@1",
    ]
    assert library.catalog("species") is first
    subclasses = library.catalog("subclass", "cleric")
    assert [(item.name_en, item.parent) for item in subclasses] == [
        ("Ash Domain", "cleric"),
        ("The Old Wood", "warlock"),
    ]
    assert "class=cleric" in handler.calls[-1]
    with pytest.raises(ValueError):
        library.catalog("subclass")
    with pytest.raises(ValueError):
        library.catalog("subclass", "../x")


def test_a_record_is_read_once_and_a_missing_one_is_not_found(homebrew) -> None:  # noqa: ANN001
    handler, library = homebrew
    record = library.record("hb-g7ybfk2m4q", 3)
    assert record["compendium"]["name_en"] == "Mushroomfolk"
    calls = len(handler.calls)
    assert library.record("hb-g7ybfk2m4q", 3) is record
    assert len(handler.calls) == calls
    with pytest.raises(HomebrewNotFound):
        library.record("hb-g7ybfk2m4q", 9)
    with pytest.raises(HomebrewNotFound):
        library.record("../etc", 1)
    records = HomebrewRecords(library)
    with pytest.raises(NotFoundError):
        records.record("hb-g7ybfk2m4q", 9)
    handler.status = 503
    with pytest.raises(HomebrewUnavailable):
        library.catalog("species")
    with pytest.raises(UnavailableError):
        records.record("hb-d4nr6xh2ve", 1)
