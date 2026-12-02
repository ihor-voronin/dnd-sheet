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
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from dndsheet.compendium.domain import homebrew
from dndsheet.compendium.domain.entry import CompendiumEntry
from dndsheet.compendium.infrastructure.homebrew_signing import HomebrewSigner
from dndsheet.shared.errors import NotFoundError, UnavailableError, ValidationError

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


#: Від чийого імені dnd читає каталог homebrew для візарда: лише публічні записи, без гравця
#: (voronin.app.homebrew api/dnd-catalog.md).
CATALOG_SUBJECT = "dnd-catalog"
#: Скільки записів окремих версій тримати в кеші: версія незмінна, тож це лише межа памʼяті.
RECORD_CACHE = 512
#: Записи каталогу: вид чи підклас; id — як у записах homebrew.
CATALOG_KINDS = frozenset({"species", "subclass", "background"})
ENTRY_ID = re.compile(r"^hb-[a-z0-9]{10}$")
CLASS_KEY = re.compile(r"^([a-z][a-z0-9_-]{0,63}|homebrew/class/hb-[a-z0-9]{10})$")
#: Система правил запису, якщо homebrew її не назвав: власний запис гравця — 5e 2014.
DEFAULT_SYSTEM = "5e-2014"


class HomebrewUnavailable(Exception):
    """homebrew не відповів або відмовив: бібліотека зараз недоступна."""


class HomebrewNotFound(HomebrewUnavailable):
    """homebrew відповів 404: такого публічного запису (такої версії) немає."""


@dataclass(frozen=True, slots=True)
class CatalogItem:
    """Рядок каталогу homebrew для візарда: назви й батько, без тексту й механіки."""

    id: str
    category: str
    version: int
    name_uk: str
    name_en: str
    #: Підраса: ключ виду dnd («halfling») або `homebrew/species/hb-…`; підклас: клас так само.
    parent: str | None
    #: Система правил: `5e-2014`, `a5e`, `5e-2024`… (null у homebrew уже розгорнуто тут).
    game_system: str
    credit: homebrew.HomebrewCredit | None = None

    @property
    def key(self) -> str:
        return f"hb:{self.id}@{self.version}"


@dataclass(frozen=True, slots=True)
class HomebrewEntry:
    id: str
    category: str
    version: int
    compendium: CompendiumEntry
    mechanics: Mapping[str, Any] | None
    #: Подяка за відкритий матеріал: `source` (сам матеріал) або `based_on` (копія на його основі).
    credit: homebrew.HomebrewCredit | None = None
    #: Запис бібліотеки як прийшов — з нього роблять копію з правилами (риса на підвищенні рівня).
    item: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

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
        self._catalogs: dict[str, tuple[str, tuple[CatalogItem, ...]]] = {}
        self._records: OrderedDict[tuple[str, int], Mapping[str, Any]] = OrderedDict()

    def catalog(self, kind: str, class_key: str | None = None) -> tuple[CatalogItem, ...]:
        """Публічні види (`species`) чи підкласи класу (`subclass`) — `GET /api/v1/dnd/catalog`."""
        if kind not in CATALOG_KINDS:
            raise ValueError(f"невідомий вид каталогу {kind!r}")
        params = {"kind": kind}
        if kind == "subclass":
            if not class_key or not CLASS_KEY.match(class_key):
                raise ValueError(f"недійсний клас {class_key!r}")
            params["class"] = class_key
        cache_key = urllib.parse.urlencode(params)
        with self._lock:
            cached = self._catalogs.get(cache_key)
        headers = {"If-None-Match": cached[0]} if cached else {}
        status, body, etag, _ = self._get(CATALOG_SUBJECT, f"/api/v1/dnd/catalog?{cache_key}", headers)
        if status == 304 and cached:
            return cached[1]
        items = tuple(self._catalog_items(body.get("entries") if isinstance(body, Mapping) else None, kind))
        if etag:
            with self._lock:
                self._catalogs[cache_key] = (etag, items)
        return items

    def record(self, entry_id: str, version: int) -> Mapping[str, Any]:
        """Запис однієї версії як є (форма запису бібліотеки) — `GET /api/v1/dnd/entries/{id}?version=n`.

        Версія незмінна, тож відповідь кешується назавжди (у межах `RECORD_CACHE`). 404 —
        `HomebrewNotFound`: запис уже не публічний або такої версії немає.
        """
        if not ENTRY_ID.match(entry_id) or isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise HomebrewNotFound(f"недійсний запис homebrew {entry_id!r}@{version!r}")
        with self._lock:
            found = self._records.get((entry_id, version))
            if found is not None:
                self._records.move_to_end((entry_id, version))
                return found
        query = urllib.parse.urlencode({"version": version})
        _, body, _, _ = self._get(CATALOG_SUBJECT, f"/api/v1/dnd/entries/{entry_id}?{query}", {})
        if not isinstance(body, Mapping) or body.get("id") != entry_id or body.get("version") != version:
            raise HomebrewUnavailable(f"homebrew віддав не той запис замість {entry_id}@{version}")
        with self._lock:
            self._records[(entry_id, version)] = body
            while len(self._records) > RECORD_CACHE:
                self._records.popitem(last=False)
        return body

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
            if exc.code == 404:
                raise HomebrewNotFound(f"homebrew відповів 404: {path.split('?', maxsplit=1)[0]}") from exc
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
                    item=item,
                )
            except (KeyError, TypeError, ValueError, ValidationError) as exc:
                log.warning(
                    "homebrew: запис %r відкинуто: %s", item.get("id") if isinstance(item, Mapping) else item, exc
                )

    @staticmethod
    def _catalog_items(items: Any, kind: str) -> Iterable[CatalogItem]:  # noqa: ANN401 — довільний JSON
        """Рядки каталогу; хибний рядок відкидається з попередженням (як і записи бібліотеки)."""
        parent_field = "subrace_of" if kind == "species" else "class"
        for item in items or ():
            try:
                entry_id, version = str(item["id"]), item["version"]
                name_uk = item["name_uk"]
                parent = item.get(parent_field)
                if not ENTRY_ID.match(entry_id) or item.get("category") != kind:
                    raise ValueError("id чи категорія")
                if isinstance(version, bool) or not isinstance(version, int) or version < 1:
                    raise ValueError("версія")
                if not isinstance(name_uk, str) or not name_uk.strip():
                    raise ValueError("без name_uk")
                if parent is not None and (not isinstance(parent, str) or not parent.strip()):
                    raise ValueError(parent_field)
                credit = homebrew.library_credit(item)
                system = item.get("game_system") or (credit.game_system if credit else None) or DEFAULT_SYSTEM
                yield CatalogItem(
                    id=entry_id,
                    category=kind,
                    version=version,
                    name_uk=name_uk.strip(),
                    name_en=str(item.get("name_en") or name_uk).strip(),
                    parent=parent.strip() if parent else None,
                    game_system=str(system),
                    credit=credit,
                )
            except (KeyError, TypeError, ValueError) as exc:
                log.warning(
                    "homebrew: рядок каталогу %r відкинуто: %s",
                    item.get("id") if isinstance(item, Mapping) else item,
                    exc,
                )


class HomebrewRecords:
    """Записи homebrew для правил персонажа (`characters.application.homebrew_picks.RecordSource`).

    Помилки клієнта перекладено в помилки домену: 404 — `NotFoundError`, решта — `UnavailableError`.
    """

    def __init__(self, library: HomebrewLibrary) -> None:
        self.library = library

    def record(self, entry_id: str, version: int) -> Mapping[str, Any]:
        try:
            return self.library.record(entry_id, version)
        except HomebrewNotFound as exc:
            raise NotFoundError(str(exc)) from exc
        except HomebrewUnavailable as exc:
            raise UnavailableError(str(exc)) from exc
