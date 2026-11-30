"""Помилки бекенда — у GlitchTip (Sentry SDK) лише з DSN; 5xx доходять, 4xx — ні, без персональних даних."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
import sentry_sdk
from dndsheet.api.app import create_app
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport


class Captured(Transport):
    def __init__(self, options=None) -> None:  # noqa: ANN001
        super().__init__(options)
        self.events: list[dict] = []

    def capture_envelope(self, envelope) -> None:  # noqa: ANN001
        for item in envelope.items:
            event = item.get_event()
            if event is not None:
                self.events.append(event)


@pytest.fixture
def reporting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, Captured]]:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DNDSHEET_AUTH", "off")
    monkeypatch.setenv("DNDSHEET_SENTRY_DSN", "https://key@stats.example/errors/1")
    monkeypatch.setenv("DNDSHEET_RELEASE", "abc1234")
    transport = Captured()
    real_init = sentry_sdk.init
    seen: dict = {}

    def init(**options):  # noqa: ANN003, ANN202
        seen.update(options)
        return real_init(**options, transport=transport)

    monkeypatch.setattr(sentry_sdk, "init", init)
    app = create_app()

    @app.get("/api/v1/explode")
    def explode() -> None:
        raise RuntimeError("зламалося")

    @app.get("/api/v1/teapot")
    def teapot() -> None:
        raise HTTPException(status_code=418, detail="чайник")

    app.router.routes[:0] = [app.router.routes.pop() for _ in range(2)]
    assert seen["release"] == "abc1234" and seen["environment"] == "production"
    assert seen["traces_sample_rate"] == 0 and seen["send_default_pii"] is False
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, transport
    finally:
        real_init()  # без DSN: SDK вимкнено для решти тестів


def test_a_crash_reaches_glitchtip_and_a_4xx_does_not(reporting) -> None:  # noqa: ANN001
    client, transport = reporting
    assert client.get("/api/v1/teapot").status_code == 418
    assert client.get("/api/v1/explode").status_code == 500
    sentry_sdk.flush()
    errors = [event for event in transport.events if event.get("exception")]
    assert len(errors) == 1
    assert errors[0]["exception"]["values"][-1]["type"] == "RuntimeError"
    assert errors[0]["release"] == "abc1234"
    assert "cookies" not in errors[0].get("request", {})
    assert "user" not in errors[0] or not errors[0]["user"].get("ip_address")


def test_without_a_dsn_nothing_is_initialised(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.delenv("DNDSHEET_SENTRY_DSN", raising=False)
    calls: list[dict] = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: calls.append(options))
    create_app()
    assert calls == []
