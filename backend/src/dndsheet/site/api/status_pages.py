"""Сторінки помилок сім'ї voronin.app і помилки API як `application/problem+json`.

Сторінки — готові файли бренду (voronin.app.brand `pages/dnd/<код>.html`, docs/guide/errors.md)
у теці `status/`: самодостатні (CSS, знак, скрипт усередині). Сервер лише прибирає з них
Google Fonts (сайт шрифтів зі сторонніх серверів не вантажить) і підставляє ті самі Onest,
Alegreya й JetBrains Mono зі збірки SPA, що й сторінки довідника, а «Увійти» веде на наш вхід.

Хто що отримує:

* `/api/*` — завжди JSON: `application/problem+json` (RFC 9457) з `title` українською; `detail`
  лишається тим самим, що й був (фронтенд показує саме його).
* браузер (`Accept: text/html`) на будь-якій іншій адресі — сторінка з тим самим кодом відповіді:
  справжній 404, а не 200 і не рядок JSON. `X-Robots-Tag: noindex`; для 5xx ще `no-store`.
* решта (MCP, OAuth, вебхук, curl без `Accept`) — як і раніше, типова відповідь FastAPI.

Стек викликів, назви таблиць і версії бібліотек ніколи не потрапляють у відповідь.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from dndsheet.site.api.router import _dist, _font_faces

PAGES = Path(__file__).resolve().parent / "status"
#: Куди веде «Увійти» на сторінці 401: наш вхід (через id.voronin.app або Telegram).
LOGIN = "/api/v1/auth/login"

TITLES = {
    400: "Запит не вдалося обробити",
    401: "Потрібно увійти",
    403: "Немає доступу",
    404: "Такого немає",
    405: "Метод не підтримується",
    409: "Конфлікт змін",
    410: "Видалено",
    413: "Запит завеликий",
    422: "Дані не пройшли перевірку",
    429: "Забагато запитів",
    500: "Щось зламалося з нашого боку",
    502: "Сервіс не відповідає",
    503: "Сервіс тимчасово недоступний",
    504: "Сервіс відповідає надто довго",
}

_GOOGLE_FONTS = re.compile(r'<link rel="stylesheet" href="https://fonts\.googleapis\.com/[^"]*">\n?')


def page_code(status: int) -> int:
    """Код сторінки: свій файл, якщо є; інакше 4xx — як 400, 5xx — як 500."""
    if (PAGES / f"{status}.html").is_file():
        return status
    return 500 if status >= 500 else 400


@lru_cache(maxsize=16)
def _page(code: int, fonts: str) -> str:
    html = (PAGES / f"{code}.html").read_text(encoding="utf-8")
    html = _GOOGLE_FONTS.sub("", html)
    if fonts:
        html = html.replace("<style>", f"<style>\n{fonts}\n</style>\n<style>", 1)
    return html.replace('href="/login"', f'href="{LOGIN}"')


def page(request: Request, status: int, headers: dict[str, str] | None = None) -> HTMLResponse:
    """Сторінка помилки з кодом `status` (і тим самим HTTP-кодом)."""
    html = _page(page_code(status), _font_faces(str(_dist(request) / "assets")))
    return HTMLResponse(html, status_code=status, headers=_headers(status, headers))


def problem(request: Request, status: int, detail: Any = None, headers: dict[str, str] | None = None) -> JSONResponse:  # noqa: ANN401
    body: dict[str, Any] = {
        "type": "about:blank",
        "status": status,
        "title": TITLES.get(status, TITLES[500] if status >= 500 else TITLES[400]),
        "instance": request.url.path,
    }
    if detail is not None:
        body["detail"] = detail
    return JSONResponse(
        body, status_code=status, media_type="application/problem+json", headers=_headers(status, headers)
    )


def wants_page(request: Request) -> bool:
    """Браузер просить сторінку — і це не API."""
    return not request.url.path.startswith("/api/") and "text/html" in request.headers.get("accept", "")


def _headers(status: int, extra: dict[str, str] | None) -> dict[str, str]:
    headers = {**(extra or {}), "X-Robots-Tag": "noindex"}
    if status >= 500:
        headers["Cache-Control"] = "no-store"
    return headers


def install(app: FastAPI) -> None:
    """Обробники помилок: сторінки для браузера, problem+json для API, без подробиць збою."""

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if request.url.path.startswith("/api/"):
            return problem(request, exc.status_code, exc.detail, exc.headers)
        if wants_page(request):
            return page(request, exc.status_code, exc.headers)
        return await http_exception_handler(request, exc)

    @app.exception_handler(Exception)
    async def crash(request: Request, exc: Exception) -> Response:
        # Сам збій із стеком іде в журнал (Starlette піднімає виняток далі); людині — лише сторінка.
        if request.url.path.startswith("/api/"):
            return problem(request, 500, "Сервер не зміг виконати запит. Спробуйте ще раз за хвилину.")
        if wants_page(request):
            return page(request, 500)
        return PlainTextResponse("Internal Server Error", status_code=500, headers=_headers(500, None))
