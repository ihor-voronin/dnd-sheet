"""Записи homebrew.voronin.app: що dnd-sheet приймає й чого вимагає (contract/compendium-format.json → homebrew).

Homebrew-записи не з корпусу: їх приносить API бібліотеки гравця (voronin.app.homebrew
docs/dnd-integration.md). Вони мають `license` і `source_id` «homebrew», ніколи не потрапляють
у /kb, мапи сайту й пошук, а читачі беруть з них лише поля `data` — текст автора (`text_uk`,
Markdown) не розбирається на скелет книги.

Для чого у форматах dnd-sheet ключа нема, лежить у `data.homebrew`. Зараз це лише вміння з
використаннями: `features: [{name, level, uses: {count, per: short|long}}]`.

Відкриті матеріали (Open5e: Kobold Press, Tal'dorei, A5E…) homebrew імпортує українською під OGL 1.0a,
CC-BY-4.0 або ORC. Ці ліцензії вимагають подяки скрізь, де показано текст, тож запис бібліотеки має
`source` (сам відкритий матеріал) або `based_on` (копія гравця на його основі) — `HomebrewCredit`.
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

HOMEBREW = "homebrew"
CATEGORIES = frozenset({"class", "subclass", "species", "background", "feat", "optionalfeature", "spell", "item"})
ID_PATTERN = re.compile(
    r"^homebrew/(class|subclass|species|background|feat|optionalfeature|spell|item)/hb-[a-z0-9]{10}$"
)
#: Ключ версії в персонажі: `hb:<id запису>@<n>`, напр. `hb:hb-abcdefghij@3`.
VERSION_KEY = re.compile(r"^hb:(hb-[a-z0-9]{10})@([1-9][0-9]*)$")
RESTS = frozenset({"short", "long"})

#: «Джерело» — сам відкритий матеріал, «На основі» — копія гравця на його основі.
CREDIT_KINDS = {"source": "Джерело", "based_on": "На основі"}
#: Ліцензії відкритих матеріалів (homebrew: authoring/domain/entry.py `LICENSES`) і як їх писати.
LICENSES = {"CC-BY-4.0": "CC BY 4.0", "OGL-1.0a": "OGL 1.0a", "ORC": "ORC"}
#: Ігрові системи, відмінні від 5e 2014 (на ній збудовано лист): як їх позначає homebrew.
SYSTEMS = {"a5e": "Інша система: Advanced 5th Edition", "5e-2024": "Правила 2024"}
CREDIT_FIELDS = ("document_key", "document_title", "publisher", "authors", "game_system", "license", "url")
#: Посилання на оригінал — лише http(s): лист показує його як посилання.
SOURCE_URL = re.compile(r"^https?://[^\s/?#]+\S*$")
MAX_CREDIT = 300
#: Повні тексти ліцензій (OGL 1.0a з Section 15 кожної книги, CC BY 4.0, ORC) на homebrew:
#: OGL вимагає, щоб текст ліцензії був досяжний скрізь, де показано матеріал.
LICENSES_PAGE = "https://homebrew.voronin.app/licenses"


@dataclass(frozen=True, slots=True)
class HomebrewFeature:
    """Вміння «N разів до відпочинку» з `data.homebrew.features`."""

    name: str
    level: int
    uses: int
    per: str


@dataclass(frozen=True, slots=True)
class HomebrewCredit:
    """Подяка за відкритий матеріал: книга, видавець, автори, ліцензія, оригінал, ігрова система.

    Персонаж тримає її разом із копією запису: подяка має лишатися, доки показано текст.
    """

    kind: str
    document_title: str
    license: str
    document_key: str = ""
    publisher: str = ""
    authors: str = ""
    game_system: str | None = None
    url: str | None = None

    @classmethod
    def from_json(cls, kind: str, raw: Any) -> HomebrewCredit:  # noqa: ANN401 — довільний JSON
        """`source` / `based_on` з бібліотеки homebrew (або збережене в персонажі); інакше ValueError."""
        if kind not in CREDIT_KINDS:
            raise ValueError(f"невідомий вид подяки {kind!r}")
        if not isinstance(raw, Mapping):
            raise ValueError(f"{kind}: має бути обʼєктом")
        values: dict[str, str | None] = {}
        for field in CREDIT_FIELDS:
            value = raw.get(field)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{kind}.{field}: має бути рядком")
            value = (value or "").strip()
            if len(value) > MAX_CREDIT:
                raise ValueError(f"{kind}.{field}: довше за {MAX_CREDIT} символів")
            values[field] = value or None
        if not values["document_title"] or not values["license"]:
            raise ValueError(f"{kind}: без назви книги чи ліцензії подяка неповна")
        if values["url"] and not SOURCE_URL.match(values["url"]):
            raise ValueError(f"{kind}.url: лише http(s)")
        return cls(
            kind=kind,
            document_title=values["document_title"],
            license=values["license"],
            document_key=values["document_key"] or "",
            publisher=values["publisher"] or "",
            authors=values["authors"] or "",
            game_system=values["game_system"],
            url=values["url"],
        )

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, **{field: getattr(self, field) for field in CREDIT_FIELDS}}

    @property
    def source_line(self) -> str:
        """«Джерело: Deep Magic, Kobold Press» (з авторами, якщо вони відомі) — без ліцензії."""
        book = ", ".join(part for part in (self.document_title, self.publisher) if part)
        authors = f" · Автори: {self.authors}" if self.authors else ""
        return f"{CREDIT_KINDS[self.kind]}: {book}{authors}"

    @property
    def license_name(self) -> str:
        """«OGL 1.0a», «CC BY 4.0», «ORC»."""
        return LICENSES.get(self.license, self.license)

    @property
    def line(self) -> str:
        """«Джерело: Deep Magic, Kobold Press · OGL 1.0a»."""
        return f"{self.source_line} · {self.license_name}"

    @property
    def license_url(self) -> str:
        """Текст ліцензії й Section 15 цієї книги на homebrew; без ключа книги — уся сторінка ліцензій."""
        key = urllib.parse.quote(self.document_key, safe="")
        return f"{LICENSES_PAGE}#{key}" if key else LICENSES_PAGE

    @property
    def system_note(self) -> str | None:
        """«Інша система: Advanced 5th Edition», якщо матеріал не для 5e 2014; інакше None."""
        if not self.game_system or self.game_system == "5e-2014":
            return None
        return SYSTEMS.get(self.game_system, f"Інша система: {self.game_system}")


def library_credit(item: Mapping[str, Any]) -> HomebrewCredit | None:
    """Подяка запису бібліотеки: `source` відкритого матеріалу, інакше `based_on` копії; звичайний запис — None."""
    for kind in CREDIT_KINDS:
        if item.get(kind) is not None:
            return HomebrewCredit.from_json(kind, item[kind])
    return None


def is_homebrew(record: Mapping[str, Any]) -> bool:
    return record.get("license") == HOMEBREW


def features(data: Mapping[str, Any]) -> tuple[HomebrewFeature, ...]:
    """Вміння з використаннями; для запису з помилками — `check_record` скаже, що не так."""
    block = data.get(HOMEBREW) or {}
    return tuple(
        HomebrewFeature(name=item["name"], level=item["level"], uses=item["uses"]["count"], per=item["uses"]["per"])
        for item in block.get("features") or ()
    )


def check_record(record: Mapping[str, Any]) -> list[str]:
    """Що в записі суперечить контракту homebrew. Порожній список — запис можна приймати."""
    data = record.get("data")
    if not isinstance(data, Mapping):
        return ["data має бути обʼєктом"]
    if not is_homebrew(record):
        return ["data.homebrew є лише в записах license homebrew"] if HOMEBREW in data else []

    problems: list[str] = []
    if record.get("source_id") != HOMEBREW:
        problems.append("source_id має бути homebrew")
    if record.get("category") not in CATEGORIES:
        problems.append(f"категорія {record.get('category')!r} не з homebrew")
    if not ID_PATTERN.match(str(record.get("id") or "")):
        problems.append(f"id {record.get('id')!r} не homebrew/<категорія>/hb-xxxxxxxxxx")
    elif str(record["id"]).split("/")[1] != record.get("category"):
        problems.append("категорія в id не збігається з category")
    if record.get("edition") != "2014":
        problems.append("edition має бути 2014")
    problems.extend(_check_block(data.get(HOMEBREW)))
    return problems


def _check_block(block: Any) -> list[str]:  # noqa: ANN401 — довільний JSON
    if block is None:
        return []
    if not isinstance(block, Mapping) or set(block) - {"features"}:
        return ["data.homebrew: дозволено лише features"]
    items = block.get("features")
    if not isinstance(items, list) or not items:
        return ["data.homebrew.features: непорожній список (без вмінь — без data.homebrew)"]
    problems: list[str] = []
    for index, item in enumerate(items):
        where = f"data.homebrew.features[{index}]"
        if not isinstance(item, Mapping) or set(item) != {"name", "level", "uses"}:
            problems.append(f"{where}: рівно name, level, uses")
            continue
        uses = item["uses"]
        if not isinstance(item["name"], str) or not item["name"].strip():
            problems.append(f"{where}.name: непорожній рядок")
        if not _int(item["level"]) or not 1 <= item["level"] <= 20:
            problems.append(f"{where}.level: ціле 1–20")
        if not isinstance(uses, Mapping) or set(uses) != {"count", "per"}:
            problems.append(f"{where}.uses: рівно count і per")
            continue
        if not _int(uses["count"]) or uses["count"] < 1:
            problems.append(f"{where}.uses.count: ціле ≥ 1")
        if uses["per"] not in RESTS:
            problems.append(f"{where}.uses.per: short або long")
    return problems


def _int(value: Any) -> bool:  # noqa: ANN401
    return isinstance(value, int) and not isinstance(value, bool)
