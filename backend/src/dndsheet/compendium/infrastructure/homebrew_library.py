"""Бібліотека гравця на homebrew.voronin.app: що він створив і зберіг, кожне в останній версії.

Сервер до сервера (`DNDSHEET_HOMEBREW_URL`, у продакшні http://homebrew-app:8000 у мережі edge):
браузер гравця сюди не ходить. Кожен запит — свіжий токен від `HomebrewSigner`. Відповіді
кешуються за `ETag` на гравця: незмінна бібліотека — `304` без тіла.

Записи, що суперечать контракту (compendium/domain/homebrew.py), відкидаються з попередженням у
журналі: краще без одного запису, ніж зламаний лист. Так само й відкритий матеріал без чинної
подяки (`source` / `based_on`): показати його текст без подяки ліцензія не дозволяє.
"""

from __future__ import annotations

import http.client
import json
import logging
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from dndsheet.compendium.domain import homebrew
from dndsheet.compendium.domain.entry import CompendiumEntry
from dndsheet.compendium.infrastructure.homebrew_signing import HomebrewSigner
from dndsheet.shared.errors import ValidationError

log = logging.getLogger(__name__)

TIMEOUT = 5.0
#: Скільки гравців тримати в кеші бібліотек (кожен — кілька десятків записів).
CACHE_SIZE = 256
#: Найбільша відповідь homebrew, яку читаємо (байти). Чесна бібліотека — до 2–4 МБ (200 записів,
#: з них десяток класів по 20–60 КБ); зловживання — ~100 МБ JSON, а розібраний у Python він ще в
#: кілька разів більший — і контейнер dnd (512 МБ) упав би для всіх. Більше — «homebrew недоступний».
MAX_RESPONSE = 8 * 1024 * 1024
#: Скільки байтів відповідей разом тримає кеш бібліотек; найстаріші випадають першими. Рахуємо сирий
#: JSON, а в кеші — розібрані записи (у кілька разів більші), тож бюджет скромний.
CACHE_BYTES = 16 * 1024 * 1024
#: homebrew приймає щонайбільше стільки id в одному запиті версій.
MAX_IDS = 200


class HomebrewUnavailable(Exception):
    """homebrew не відповів або відмовив: бібліотека зараз недоступна."""


@dataclass(frozen=True, slots=True)
class HomebrewEntry:
    id: str
    category: str
    version: int
    compendium: CompendiumEntry
    mechanics: Mapping[str, Any] | None
    #: Подяка за відкритий матеріал: `source` (сам матеріал) або `based_on` (копія на його основі).
    credit: homebrew.HomebrewCredit | None = None

    @property
    def key(self) -> str:
        """Ключ версії в персонажі: `hb:<id>@<n>`."""
        return f"hb:{self.id}@{self.version}"


class HomebrewLibrary:
    def __init__(self, base_url: str, signer: HomebrewSigner) -> None:
        self.base_url = base_url.rstrip("/")
        self.signer = signer
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, tuple[str, tuple[HomebrewEntry, ...], int]] = OrderedDict()
        self._cached_bytes = 0

    def library(self, subject: str) -> tuple[HomebrewEntry, ...]:
        with self._lock:
            cached = self._cache.get(subject)
        headers = {"If-None-Match": cached[0]} if cached else {}
        status, body, etag, size = self._get(subject, "/api/v1/library", headers)
        if status == 304 and cached:
            return cached[1]
        entries = tuple(self._entries(body.get("entries") if isinstance(body, Mapping) else None))
        if etag:
            with self._lock:
                old = self._cache.pop(subject, None)
                self._cached_bytes -= old[2] if old else 0
                self._cache[subject] = (etag, entries, size)
                self._cached_bytes += size
                while len(self._cache) > CACHE_SIZE or (self._cached_bytes > CACHE_BYTES and len(self._cache) > 1):
                    self._cached_bytes -= self._cache.popitem(last=False)[1][2]
        return entries

    def latest(self, subject: str, ids: Iterable[str]) -> dict[str, int]:
        """Останні версії записів, які гравець може читати (щоб підказати про оновлення)."""
        wanted = list(dict.fromkeys(ids))[:MAX_IDS]
        if not wanted:
            return {}
        query = urllib.parse.urlencode({"ids": ",".join(wanted)})
        _, body, _, _ = self._get(subject, f"/api/v1/versions/latest?{query}", {})
        if not isinstance(body, Mapping):
            return {}
        return {
            str(key): value for key, value in body.items() if isinstance(value, int) and not isinstance(value, bool)
        }

    def _get(self, subject: str, path: str, headers: Mapping[str, str]) -> tuple[int, Any, str | None, int]:
        """(статус, розібраний JSON, ETag, розмір тіла в байтах)."""
        request = urllib.request.Request(
            self.base_url + path,
            headers={
                "Authorization": f"Bearer {self.signer.token(subject)}",
                "Accept": "application/json",
                "User-Agent": "dndsheet",
                **headers,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 — адреса наша
                raw = response.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE:
                    raise HomebrewUnavailable(
                        f"бібліотека homebrew завелика: понад {MAX_RESPONSE // (1024 * 1024)} МБ"
                    )
                status, etag = response.status, response.headers.get("ETag")
                return status, json.loads(raw) if raw else None, etag, len(raw)
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return 304, None, exc.headers.get("ETag"), 0
            raise HomebrewUnavailable(f"homebrew відповів {exc.code}") from exc
        # http.client.HTTPException — зокрема IncompleteRead: homebrew шле бібліотеку потоком (chunked),
        # і якщо він упаде посеред відповіді, тіло обірветься. Гравцеві — «не відповідає», не 500.
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, ValueError) as exc:
            raise HomebrewUnavailable(f"homebrew недоступний: {exc}") from exc

    @staticmethod
    def _entries(items: Any) -> Iterable[HomebrewEntry]:  # noqa: ANN401 — довільний JSON
        for item in items or ():
            try:
                record = item["compendium"]
                problems = homebrew.check_record(record)
                if not homebrew.is_homebrew(record):
                    problems.append("не homebrew-запис")
                if problems:
                    raise ValidationError("; ".join(problems))
                yield HomebrewEntry(
                    id=str(item["id"]),
                    category=str(item["category"]),
                    version=int(item["version"]),
                    compendium=CompendiumEntry.from_record(record),
                    mechanics=item.get("mechanics"),
                    credit=homebrew.library_credit(item),
                )
            except (KeyError, TypeError, ValueError, ValidationError) as exc:
                log.warning(
                    "homebrew: запис %r відкинуто: %s", item.get("id") if isinstance(item, Mapping) else item, exc
                )
