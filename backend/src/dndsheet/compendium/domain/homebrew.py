"""Записи homebrew.voronin.app: що dnd-sheet приймає й чого вимагає (contract/compendium-format.json → homebrew).

Homebrew-записи не з корпусу: їх приносить API бібліотеки гравця (voronin.app.homebrew
docs/dnd-integration.md). Вони мають `license` і `source_id` «homebrew», ніколи не потрапляють
у /kb, мапи сайту й пошук, а читачі беруть з них лише поля `data` — текст автора (`text_uk`,
Markdown) не розбирається на скелет книги.

Для чого у форматах dnd-sheet ключа нема, лежить у `data.homebrew`: вміння `features`. Формат 1
(без `format`) — лише вміння з використаннями, `{name, level, uses: {count, per: short|long}}`.
Формат 2 (`format: 2`, новий збирач homebrew для class, subclass, species) — кожне вміння запису зі
своїм текстом, `{name, level, text, uses?, per?}`, де uses — число або масштаб («proficiency_bonus»,
«dex_mod»…); підраса на батькові з homebrew ще має `parent_version`. Закляття підкласу формату 2 —
`data.subclass_spells`.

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

from dndsheet.compendium.domain import effects

HOMEBREW = "homebrew"
CATEGORIES = frozenset({"class", "subclass", "species", "background", "feat", "optionalfeature", "spell", "item"})
ID_PATTERN = re.compile(
    r"^homebrew/(class|subclass|species|background|feat|optionalfeature|spell|item)/hb-[a-z0-9]{10}$"
)
#: Ключ версії в персонажі: `hb:<id запису>@<n>`, напр. `hb:hb-abcdefghij@3`.
VERSION_KEY = re.compile(r"^hb:(hb-[a-z0-9]{10})@([1-9][0-9]*)$")
RESTS = frozenset({"short", "long"})
#: Масштаб використань формату 2: бонус майстерності або модифікатор характеристики (мінімум 1).
USES_SCALING = re.compile(r"^(proficiency_bonus|(str|dex|con|int|wis|cha)_mod)$")
FORMATS = frozenset({2})
SPELL_MODES = frozenset({"prepared", "expanded"})
#: Батько підкласу (`data.class`) чи підраси (`data.subrace_of`): ключ dnd або id запису homebrew.
DND_PARENT = re.compile(r"^[a-z][a-z' -]*$")
HOMEBREW_PARENT = re.compile(r"^homebrew/(class|species)/hb-[a-z0-9]{10}$")
HOMEBREW_SPELL = re.compile(r"^hb-[a-z0-9]{10}$")

#: «Джерело» — сам відкритий матеріал, «На основі» — копія гравця на його основі.
CREDIT_KINDS = {"source": "Джерело", "based_on": "На основі"}
#: Ліцензії відкритих матеріалів (homebrew: authoring/domain/entry.py `LICENSES`) і як їх писати.
LICENSES = {"CC-BY-4.0": "CC BY 4.0", "OGL-1.0a": "OGL 1.0a", "ORC": "ORC"}
#: Ігрові системи, відмінні від 5e 2014 (на ній збудовано лист): як їх позначає homebrew.
SYSTEMS = {"a5e": "Інша система: Advanced 5th Edition", "5e-2024": "Правила 2024"}
CREDIT_FIELDS = (
    "document_key",
    "document_title",
    "document_short",
    "publisher",
    "authors",
    "game_system",
    "license",
    "url",
)
#: Посилання на оригінал — лише http(s): лист показує його як посилання.
SOURCE_URL = re.compile(r"^https?://[^\s/?#]+\S*$")
MAX_CREDIT = 300
#: Повні тексти ліцензій (OGL 1.0a з Section 15 кожної книги, CC BY 4.0, ORC) на homebrew:
#: OGL вимагає, щоб текст ліцензії був досяжний скрізь, де показано матеріал.
LICENSES_PAGE = "https://homebrew.voronin.app/licenses"


@dataclass(frozen=True, slots=True)
class HomebrewFeature:
    """Вміння з `data.homebrew.features`.

    Формат 1 — лише вміння з використаннями (`uses` — число, `text` порожній). Формат 2 — кожне вміння
    запису зі своїм текстом; `uses` — число, масштаб («proficiency_bonus», «cha_mod») або None.
    """

    name: str
    level: int
    uses: int | str | None
    per: str | None
    text: str = ""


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
    #: Коротка назва книги для чипа («Tome of Heroes», «A5E · Adventurer's Guide»); старі копії — без неї.
    document_short: str = ""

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
            document_short=values["document_short"] or "",
        )

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, **{field: getattr(self, field) for field in CREDIT_FIELDS}}

    @property
    def chip(self) -> str:
        """Підпис чипа книги: коротка назва від homebrew, інакше повна."""
        return self.document_short or self.document_title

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
    """Вміння обох форматів; для запису з помилками — `check_record` скаже, що не так."""
    block = data.get(HOMEBREW) or {}
    found: list[HomebrewFeature] = []
    for item in block.get("features") or ():
        uses = item.get("uses")
        if isinstance(uses, Mapping):  # формат 1
            found.append(HomebrewFeature(name=item["name"], level=item["level"], uses=uses["count"], per=uses["per"]))
        else:
            found.append(
                HomebrewFeature(
                    name=item["name"], level=item["level"], uses=uses, per=item.get("per"), text=item.get("text") or ""
                )
            )
    return tuple(found)


def subclass_spell_lines(data: Mapping[str, Any]) -> tuple[str | None, list[tuple[int, list[str]]]]:
    """`(режим, [(рівень класу, [назви])])` з `data.subclass_spells`; закляття з homebrew — «закляття з homebrew (id)»."""
    block = data.get("subclass_spells")
    if not isinstance(block, Mapping):
        return None, []
    lines: list[tuple[int, list[str]]] = []
    for raw_level, refs in (block.get("by_level") or {}).items():
        names = [
            str(ref["name_en"]) if ref.get("name_en") else f"закляття з homebrew ({ref.get('homebrew')})"
            for ref in refs or ()
            if isinstance(ref, Mapping) and (ref.get("name_en") or ref.get("homebrew"))
        ]
        if names and str(raw_level).isdigit():
            lines.append((int(raw_level), names))
    return block.get("mode"), sorted(lines)


def subclass_spell_text(data: Mapping[str, Any], up_to: int | None = None) -> str:
    """Текст вміння «Закляття підкласу»: що і з якого рівня класу; порожньо, якщо заклять немає."""
    mode, lines = subclass_spell_lines(data)
    shown = [(level, names) for level, names in lines if up_to is None or level <= up_to]
    if not shown:
        return ""
    head = (
        "Ці закляття додаються до списку вашого класу: обирайте їх як звичайні."
        if mode == "expanded"
        else "Ці закляття завжди підготовлені й не рахуються в ліміт підготовлених."
    )
    return "\n\n".join([head, *(f"{level} рівень: {', '.join(names)}" for level, names in shown)])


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
    block = data.get(HOMEBREW)
    problems.extend(_check_block(block, record.get("category"), data.get("subrace_of")))
    version = block.get("format") if isinstance(block, Mapping) else None
    if "subclass_spells" in data:
        if record.get("category") != "subclass" or version not in FORMATS:
            problems.append("data.subclass_spells є лише в subclass формату 2")
        else:
            problems.extend(_check_subclass_spells(data["subclass_spells"]))
    for field in ("class", "subrace_of"):
        parent = data.get(field)
        if version in FORMATS and parent is not None and not _parent(parent):
            problems.append(f"data.{field}: ключ dnd малими літерами або homebrew/<категорія>/hb-…")
    # Ефекти (data.effects, item_base, magic_bonus, features[].effects): правила, яких не скаже схема.
    problems.extend(effects.rule_problems(record))
    return problems


def _parent(value: Any) -> bool:  # noqa: ANN401
    return isinstance(value, str) and bool(DND_PARENT.match(value) or HOMEBREW_PARENT.match(value))


def _check_block(block: Any, category: Any = None, subrace_of: Any = None) -> list[str]:  # noqa: ANN401
    if block is None:
        return []
    if not isinstance(block, Mapping) or set(block) - {"features", "format", "parent_version"}:
        return ["data.homebrew: дозволено лише features, format і parent_version"]
    version = block.get("format")
    if "format" in block and version not in FORMATS:
        return [f"data.homebrew.format: лише {sorted(FORMATS)}"]
    problems: list[str] = []
    if "parent_version" in block:
        parent = subrace_of if isinstance(subrace_of, str) else ""
        if version not in FORMATS or category != "species" or not parent.startswith("homebrew/species/"):
            problems.append("data.homebrew.parent_version: лише в підраси формату 2 на батькові з homebrew")
        elif not _int(block["parent_version"]) or block["parent_version"] < 1:
            problems.append("data.homebrew.parent_version: ціле ≥ 1")
    items = block.get("features")
    if version in FORMATS:
        if not isinstance(items, list):
            return [*problems, "data.homebrew.features: список"]
    elif not isinstance(items, list) or not items:
        return [*problems, "data.homebrew.features: непорожній список (без вмінь — без data.homebrew)"]
    for index, item in enumerate(items):
        where = f"data.homebrew.features[{index}]"
        problems.extend(_check_feature_v2(item, where) if version in FORMATS else _check_feature_v1(item, where))
    return problems


def _check_name_level(item: Mapping[str, Any], where: str) -> list[str]:
    problems: list[str] = []
    if not isinstance(item["name"], str) or not item["name"].strip():
        problems.append(f"{where}.name: непорожній рядок")
    if not _int(item["level"]) or not 1 <= item["level"] <= 20:
        problems.append(f"{where}.level: ціле 1–20")
    return problems


def _check_feature_v1(item: Any, where: str) -> list[str]:  # noqa: ANN401
    if not isinstance(item, Mapping) or set(item) != {"name", "level", "uses"}:
        return [f"{where}: рівно name, level, uses"]
    problems = _check_name_level(item, where)
    uses = item["uses"]
    if not isinstance(uses, Mapping) or set(uses) != {"count", "per"}:
        return [*problems, f"{where}.uses: рівно count і per"]
    if not _int(uses["count"]) or uses["count"] < 1:
        problems.append(f"{where}.uses.count: ціле ≥ 1")
    if uses["per"] not in RESTS:
        problems.append(f"{where}.uses.per: short або long")
    return problems


def _check_feature_v2(item: Any, where: str) -> list[str]:  # noqa: ANN401
    if not isinstance(item, Mapping) or not {"name", "level", "text"} <= set(item) <= {
        "name",
        "level",
        "text",
        "uses",
        "per",
        "effects",
    }:
        return [f"{where}: name, level, text, effects і, разом, uses та per"]
    problems = _check_name_level(item, where)
    if not isinstance(item["text"], str):
        problems.append(f"{where}.text: рядок")
    if "effects" in item and not isinstance(item["effects"], Mapping):
        problems.append(f"{where}.effects: обʼєкт (effects.schema.json)")
    if ("uses" in item) != ("per" in item):
        problems.append(f"{where}: uses і per — разом або жодного")
    elif "uses" in item:
        uses = item["uses"]
        if not ((_int(uses) and uses >= 1) or (isinstance(uses, str) and USES_SCALING.match(uses))):
            problems.append(f"{where}.uses: ціле ≥ 1, proficiency_bonus або <характеристика>_mod")
        if item["per"] not in RESTS:
            problems.append(f"{where}.per: short або long")
    return problems


def _check_subclass_spells(block: Any) -> list[str]:  # noqa: ANN401
    where = "data.subclass_spells"
    if not isinstance(block, Mapping) or set(block) != {"mode", "by_level"}:
        return [f"{where}: рівно mode і by_level"]
    problems: list[str] = []
    if block["mode"] not in SPELL_MODES:
        problems.append(f"{where}.mode: prepared або expanded")
    levels = block["by_level"]
    if not isinstance(levels, Mapping):
        return [*problems, f"{where}.by_level: обʼєкт рівень → список"]
    for level, refs in levels.items():
        if not (isinstance(level, str) and level.isdigit() and 1 <= int(level) <= 20):
            problems.append(f"{where}.by_level: рівень {level!r} не 1–20")
            continue
        if not isinstance(refs, list) or not refs:
            problems.append(f"{where}.by_level.{level}: непорожній список")
            continue
        for ref in refs:
            if not _spell_ref(ref):
                problems.append(f"{where}.by_level.{level}: {ref!r} — {{name_en}} або {{homebrew: hb-…}}")
    return problems


def _spell_ref(ref: Any) -> bool:  # noqa: ANN401
    if not isinstance(ref, Mapping) or len(ref) != 1:
        return False
    if "name_en" in ref:
        return isinstance(ref["name_en"], str) and bool(ref["name_en"].strip())
    return isinstance(ref.get("homebrew"), str) and bool(HOMEBREW_SPELL.match(ref["homebrew"]))


def _int(value: Any) -> bool:  # noqa: ANN401
    return isinstance(value, int) and not isinstance(value, bool)
