"""Записи homebrew.voronin.app: що dnd-sheet приймає й чого вимагає (contract/compendium-format.json → homebrew).

Homebrew-записи не з корпусу: їх приносить API бібліотеки гравця (voronin.app.homebrew
docs/dnd-integration.md). Вони мають `license` і `source_id` «homebrew», ніколи не потрапляють
у /kb, мапи сайту й пошук, а читачі беруть з них лише поля `data` — текст автора (`text_uk`,
Markdown) не розбирається на скелет книги.

Для чого у форматах dnd-sheet ключа нема, лежить у `data.homebrew`. Зараз це лише вміння з
використаннями: `features: [{name, level, uses: {count, per: short|long}}]`.
"""

from __future__ import annotations

import re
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


@dataclass(frozen=True, slots=True)
class HomebrewFeature:
    """Вміння «N разів до відпочинку» з `data.homebrew.features`."""

    name: str
    level: int
    uses: int
    per: str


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
