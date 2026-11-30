"""Помилки: сторінки сім'ї voronin.app для браузера, problem+json для API, без подробиць збою."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dndsheet.api.app import create_app
from dndsheet.site.api import status_pages
from fastapi import HTTPException
from fastapi.testclient import TestClient

HTML = {"Accept": "text/html,application/xhtml+xml"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DNDSHEET_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("DNDSHEET_AUTH", "off")
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("секрет: таблиця users, psycopg 3.2")

    @app.get("/api/v1/boom")
    def api_boom() -> None:
        raise RuntimeError("секрет: таблиця users")

    @app.get("/api/v1/teapot")
    def teapot() -> None:
        raise HTTPException(status_code=418, detail="Я чайник")

    # Перед SPA, змонтованою на «/»: інакше вона забрала б ці адреси собі.
    app.router.routes[:0] = [app.router.routes.pop() for _ in range(3)]
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_an_unknown_address_in_a_browser_is_a_real_404_page(client: TestClient) -> None:
    response = client.get("/aaaaa", headers=HTML)
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["x-robots-tag"] == "noindex"
    assert "Цієї сторінки немає в книзі" in response.text
    # Шрифти не з Google: сайт нічого не вантажить зі сторонніх серверів.
    assert "fonts.googleapis.com" not in response.text


def test_api_errors_are_problem_json_with_the_same_detail(client: TestClient) -> None:
    response = client.get("/api/v1/characters/no-such-character", headers=HTML)
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == 404 and body["type"] == "about:blank" and body["title"] == "Такого немає"
    assert body["instance"] == "/api/v1/characters/no-such-character" and body["detail"]
    teapot = client.get("/api/v1/teapot").json()
    assert teapot["title"] == "Запит не вдалося обробити" and teapot["detail"] == "Я чайник"


def test_a_crash_shows_the_500_page_without_details(client: TestClient) -> None:
    page = client.get("/boom", headers=HTML)
    assert page.status_code == 500
    assert "Кістки впали зі столу" in page.text and "секрет" not in page.text
    assert page.headers["cache-control"] == "no-store" and page.headers["x-robots-tag"] == "noindex"
    api = client.get("/api/v1/boom")
    assert api.status_code == 500 and api.headers["content-type"] == "application/problem+json"
    assert "секрет" not in api.text and api.json()["title"] == "Щось зламалося з нашого боку"
    plain = client.get("/boom")
    assert plain.status_code == 500 and plain.text == "Internal Server Error"


def test_non_browser_clients_keep_the_plain_json_404(client: TestClient) -> None:
    response = client.get("/aaaaa", headers={"Accept": "application/json"})
    assert response.status_code == 404 and response.json() == {"detail": "Not Found"}


def test_every_code_has_a_page_and_sign_in_goes_to_our_login() -> None:
    assert [status_pages.page_code(code) for code in (401, 404, 418, 503)] == [401, 404, 400, 500]
    page = status_pages._page(401, "")  # noqa: SLF001
    assert 'href="/api/v1/auth/login"' in page and 'href="/login"' not in page


def test_compendium_pages_carry_the_consent_banner_and_error_pages_do_not(client: TestClient) -> None:
    page = client.get("/kb", headers=HTML).text
    assert '<script defer src="/static/consent.js" data-ga="G-R4FJXTZ27P"' in page
    assert 'data-privacy="https://id.voronin.app/privacy"' in page
    # GA4 лише після згоди: у сторінці немає gtag.js, лише consent.js, який його вантажить.
    assert "googletagmanager.com" not in page and "stats.voronin.app" not in page
    assert 'window["ga-disable-G-R4FJXTZ27P"] = true' in page
    assert "data-consent-open" in page
    assert 'window.VoConsent.get() === "granted"' in page and 'window.gtag("event", "kb_search")' in page
    assert "consent.js" not in client.get("/boom", headers=HTML).text
