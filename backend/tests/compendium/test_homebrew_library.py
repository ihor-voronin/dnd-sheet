"""Підпис токенів для homebrew, JWKS і клієнт бібліотеки гравця (проти фейкового homebrew)."""

from __future__ import annotations

import copy
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import jwt
import pytest
from dndsheet.api.app import create_app
from dndsheet.compendium.domain.homebrew import HomebrewCredit
from dndsheet.compendium.infrastructure import homebrew_library
from dndsheet.compendium.infrastructure.homebrew_library import HomebrewLibrary, HomebrewUnavailable
from dndsheet.compendium.infrastructure.homebrew_signing import AUDIENCE, ISSUER, HomebrewSigner
from fastapi.testclient import TestClient

RECORDS = json.loads(
    (Path(__file__).resolve().parents[3] / "contract" / "fixtures" / "homebrew" / "records.json").read_text(
        encoding="utf-8"
    )
)


def _verify(token: str, jwks: dict[str, Any]) -> dict[str, Any]:
    """Як перевіряє homebrew: ключ за kid з JWKS, EdDSA, aud, iss."""
    kid = jwt.get_unverified_header(token)["kid"]
    found = [jwt.PyJWK(item) for item in jwks["keys"] if item["kid"] == kid]
    if not found:
        raise jwt.InvalidKeyError("невідомий kid")
    key = found[0]
    return jwt.decode(token, key.key, algorithms=["EdDSA"], audience=AUDIENCE, issuer=ISSUER)


def test_a_token_verifies_against_the_published_keys() -> None:
    signer = HomebrewSigner.from_env(HomebrewSigner.generate())
    assert signer is not None
    token = signer.token("player-sub")
    claims = _verify(token, signer.jwks())
    assert claims["sub"] == "player-sub" and claims["scope"] == "library:read"
    assert 0 < claims["exp"] - claims["iat"] <= 60
    key = signer.jwks()["keys"][0]
    assert key["kty"] == "OKP" and key["crv"] == "Ed25519" and key["alg"] == "EdDSA" and key["kid"]


def test_the_first_key_signs_and_every_key_is_published() -> None:
    first, second = HomebrewSigner.generate(), HomebrewSigner.generate()
    signer = HomebrewSigner.from_env(f"{first}, {second}")
    assert signer is not None
    kids = [key["kid"] for key in signer.jwks()["keys"]]
    assert len(set(kids)) == 2
    assert jwt.get_unverified_header(signer.token("x"))["kid"] == kids[0]
    assert HomebrewSigner.from_env(" , ") is None
    with pytest.raises(ValueError):
        HomebrewSigner([])


CRLF = bytes([13, 10])


class _Homebrew(BaseHTTPRequestHandler):
    """Фейковий homebrew: перевіряє токен ключами dnd і віддає бібліотеку з ETag."""

    signer: HomebrewSigner
    entries: list[dict[str, Any]]
    status = 200
    #: Обірвати відповідь посередині: `chunked` (потік homebrew) або `length` (тіло коротше за заголовок).
    cut: str | None = None

    def do_GET(self) -> None:  # noqa: N802
        auth = self.headers.get("Authorization", "")
        try:
            claims = _verify(auth.removeprefix("Bearer "), self.signer.jwks())
        except jwt.PyJWTError:
            return self._send(401, {"code": "unauthorized"})
        if self.status != 200:
            return self._send(self.status, {"code": "unavailable"})
        if self.path.startswith("/api/v1/versions/latest"):
            return self._send(200, {"hb-k3x9q2m7pa": 4, "weird": "x"})
        etag = f'"{claims["sub"]}-{len(self.entries)}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return None
        if self.cut:
            return self._send_cut(json.dumps({"entries": self.entries}).encode(), etag)
        return self._send(200, {"entries": self.entries}, etag)

    def _send_cut(self, raw: bytes, etag: str) -> None:
        """Як homebrew, що впав посеред потоку: частина тіла — і зʼєднання закрито."""
        if self.cut == "chunked":
            self.protocol_version = "HTTP/1.1"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("ETag", etag)
        if self.cut == "chunked":
            self.send_header("Transfer-Encoding", "chunked")
        else:
            self.send_header("Content-Length", str(len(raw) + 100))
        self.end_headers()
        half = raw[: len(raw) // 2]
        if self.cut == "chunked":
            self.wfile.write(b"%x" % len(raw) + CRLF + half)
        else:
            self.wfile.write(half)
        self.wfile.flush()
        self.close_connection = True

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
def homebrew() -> Iterator[tuple[type[_Homebrew], str, HomebrewSigner]]:
    signer = HomebrewSigner.from_env(HomebrewSigner.generate())
    assert signer is not None
    handler = type("Handler", (_Homebrew,), {"signer": signer, "entries": [], "status": 200, "cut": None})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield handler, f"http://127.0.0.1:{server.server_address[1]}", signer
    finally:
        server.shutdown()


def _item(record: dict[str, Any], version: int = 1) -> dict[str, Any]:
    entry_id = record["id"].rsplit("/", 1)[1]
    return {
        "id": entry_id,
        "category": record["category"],
        "version": version,
        "compendium": record,
        "mechanics": None,
    }


def test_the_library_comes_back_with_keys_and_is_cached_by_etag(homebrew) -> None:  # noqa: ANN001
    handler, url, signer = homebrew
    broken = copy.deepcopy(RECORDS[1]) | {"source_id": "PHB"}
    handler.entries = [_item(RECORDS[0], 3), _item(RECORDS[1]), _item(broken), {"id": "nope"}]
    library = HomebrewLibrary(url, signer)

    first = library.library("player-sub")
    assert [entry.key for entry in first] == ["hb:hb-k3x9q2m7pa@3", "hb:hb-ab12cd34ef@1"]
    assert first[0].compendium.license == "homebrew" and first[0].mechanics is None
    # Незмінна бібліотека: 304 — той самий результат з кешу.
    assert library.library("player-sub") is first
    assert library.latest("player-sub", ["hb-k3x9q2m7pa", "hb-k3x9q2m7pa"]) == {"hb-k3x9q2m7pa": 4}
    assert library.latest("player-sub", []) == {}


def test_a_refusal_or_an_outage_is_homebrew_unavailable(homebrew) -> None:  # noqa: ANN001
    handler, url, _ = homebrew
    stranger = HomebrewSigner.from_env(HomebrewSigner.generate())
    assert stranger is not None
    with pytest.raises(HomebrewUnavailable, match="401"):
        HomebrewLibrary(url, stranger).library("player-sub")
    handler.status = 503
    with pytest.raises(HomebrewUnavailable, match="503"):
        HomebrewLibrary(url, handler.signer).library("player-sub")
    with pytest.raises(HomebrewUnavailable, match="недоступний"):
        HomebrewLibrary("http://127.0.0.1:9", handler.signer).library("player-sub")


def test_the_app_publishes_the_jwks_only_when_homebrew_is_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.delenv("DNDSHEET_HOMEBREW_SIGNING_KEYS", raising=False)
    with TestClient(create_app()) as client:
        assert client.get("/.well-known/jwks.json", headers={"Accept": "application/json"}).status_code == 404
        assert client.app.state.homebrew is None  # type: ignore[attr-defined]

    monkeypatch.setenv("DNDSHEET_HOMEBREW_SIGNING_KEYS", HomebrewSigner.generate())
    monkeypatch.setenv("DNDSHEET_HOMEBREW_URL", "http://homebrew-app:8000")
    with TestClient(create_app()) as client:
        response = client.get("/.well-known/jwks.json")
        assert response.status_code == 200 and len(response.json()["keys"]) == 1
        assert client.app.state.homebrew.base_url == "http://homebrew-app:8000"  # type: ignore[attr-defined]


@pytest.mark.parametrize("cut", ["chunked", "length"])
def test_a_library_cut_off_mid_stream_is_homebrew_unavailable(homebrew, cut: str) -> None:  # noqa: ANN001
    # homebrew шле бібліотеку потоком (chunked): упав посеред відповіді — гравцеві «не відповідає», а не 500.
    handler, url, signer = homebrew
    handler.entries = [_item(RECORDS[0]), _item(RECORDS[1])]
    handler.cut = cut
    with pytest.raises(HomebrewUnavailable, match="недоступний"):
        HomebrewLibrary(url, signer).library("player-sub")


def test_a_library_too_big_to_hold_is_homebrew_unavailable(homebrew, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    # Зловживання: тисячі максимальних записів — ~100 МБ JSON. Читаємо не більше MAX_RESPONSE.
    handler, url, signer = homebrew
    handler.entries = [_item(RECORDS[0]), _item(RECORDS[1])]
    monkeypatch.setattr(homebrew_library, "MAX_RESPONSE", 200)
    with pytest.raises(HomebrewUnavailable, match="завелика"):
        HomebrewLibrary(url, signer).library("player-sub")


def test_the_library_cache_keeps_to_its_byte_budget(homebrew, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    handler, url, signer = homebrew
    handler.entries = [_item(RECORDS[0])]
    library = HomebrewLibrary(url, signer)
    one = library.library("first")
    monkeypatch.setattr(homebrew_library, "CACHE_BYTES", 1)
    library.library("second")
    # Бюджет вичерпано: найстаріший гравець випав, найсвіжіший лишився.
    assert list(library._cache) == ["second"]  # noqa: SLF001
    assert library._cached_bytes == library._cache["second"][2] > 0  # noqa: SLF001
    assert one


SOURCE = {
    "document_key": "a5e-ag",
    "document_title": "Adventurer’s Guide",
    "publisher": "EN Publishing",
    "authors": "",
    "game_system": "a5e",
    "license": "CC-BY-4.0",
    "url": "https://open5e.com/spells/a5e-ag_x",
}


def test_an_open_material_comes_with_its_credit_and_without_one_it_is_dropped(homebrew) -> None:  # noqa: ANN001
    handler, url, signer = homebrew
    plain = _item(RECORDS[0])
    sourced = _item(RECORDS[1]) | {"source": SOURCE}
    forked = _item(copy.deepcopy(RECORDS[1]) | {"id": "homebrew/spell/hb-ff00ff00ff"}) | {"based_on": SOURCE}
    broken = _item(copy.deepcopy(RECORDS[1]) | {"id": "homebrew/spell/hb-bb00bb00bb"}) | {
        "source": {**SOURCE, "url": "javascript:alert(1)"}
    }
    handler.entries = [plain, sourced, forked, broken]
    entries = HomebrewLibrary(url, signer).library("player-sub")
    assert [entry.id for entry in entries] == ["hb-k3x9q2m7pa", "hb-ab12cd34ef", "hb-ff00ff00ff"]
    assert entries[0].credit is None
    assert entries[1].credit is not None and entries[1].credit.kind == "source"
    assert entries[1].credit.line == "Джерело: Adventurer’s Guide, EN Publishing · CC BY 4.0"
    assert entries[1].credit.system_note == "Інша система: Advanced 5th Edition"
    assert entries[2].credit is not None and entries[2].credit.kind == "based_on"


def test_a_credit_needs_a_title_and_a_license_and_names_its_authors() -> None:
    credit = HomebrewCredit.from_json("source", {**SOURCE, "authors": " Jane Doe ", "game_system": "5e-2014"})
    assert credit.line == "Джерело: Adventurer’s Guide, EN Publishing · Автори: Jane Doe · CC BY 4.0"
    assert credit.system_note is None
    assert credit.license_url == "https://homebrew.voronin.app/licenses#a5e-ag"
    no_key = HomebrewCredit.from_json("source", {**SOURCE, "document_key": None})
    assert no_key.license_url == "https://homebrew.voronin.app/licenses"
    assert HomebrewCredit.from_json("source", credit.to_json()) == credit
    assert HomebrewCredit.from_json("source", {**SOURCE, "game_system": "5e-2024"}).system_note == "Правила 2024"
    for broken in ({**SOURCE, "license": ""}, {**SOURCE, "document_title": None}, {**SOURCE, "authors": 3}, []):
        with pytest.raises(ValueError):
            HomebrewCredit.from_json("source", broken)
    with pytest.raises(ValueError):
        HomebrewCredit.from_json("copied_from", SOURCE)
