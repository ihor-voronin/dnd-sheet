"""Ефекти запису (`data.effects`): правила контракту, яких не скаже JSON-схема.

Форма блоку — contract/effects.schema.json (scripts/effects_schema.py), правила — contract/compendium-format.json
→ `effects`. Тут — те, що потребує всього запису: унікальні id ефектів, поля лише для предметів, рівні вмінь.
Тут же — читач: `Effects.from_json` робить із блоку незмінні значення, з яких лист бере числа (docs/effects.md).
Повну форму блоку перевіряє схема в CI (книжкові ефекти) і `rule_problems` під час копіювання (homebrew);
читач лише відкидає те, з чим лист не впорається.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

#: Види ефектів (contract/effects.schema.json → grant.type).
KINDS = frozenset(
    {
        "ability",
        "armor_class",
        "speed",
        "sense",
        "proficiency",
        "defense",
        "bonus",
        "advantage",
        "spell",
        "spell_list",
        "action",
        "feature",
        "note",
    }
)
ACTIVE = ("carried", "equipped", "attuned")


@dataclass(frozen=True, slots=True)
class Grant:
    """Один ефект: вид, з якого й до якого рівня діє, коли (для предмета) і власні параметри."""

    id: str
    kind: str
    level: int | None = None
    level_max: int | None = None
    active: str | None = None
    params: Mapping[str, Any] = field(default_factory=dict)

    def at_level(self, level: int) -> bool:
        return (self.level is None or level >= self.level) and (self.level_max is None or level <= self.level_max)

    def get(self, key: str, default: Any = None) -> Any:  # noqa: ANN401 — параметри ефекту
        return self.params.get(key, default)


@dataclass(frozen=True, slots=True)
class Effects:
    """Блок `effects` запису: умова предмета, заряди, ефекти, повнота."""

    grants: tuple[Grant, ...] = ()
    active: str | None = None
    charges: Mapping[str, Any] | None = None
    coverage: str = "full"

    @classmethod
    def from_json(cls, block: Any) -> Effects:  # noqa: ANN401 — довільний JSON
        """Блок → значення; `ValueError`, якщо він не за контрактом настільки, що лист його не прочитає."""
        if not isinstance(block, Mapping) or block.get("format") != 1:
            raise ValueError("effects: обʼєкт format 1")
        raw = block.get("grants")
        if not isinstance(raw, list):
            raise ValueError("effects.grants: список")
        grants: list[Grant] = []
        for index, item in enumerate(raw):
            if not isinstance(item, Mapping) or item.get("type") not in KINDS:
                raise ValueError(
                    f"effects.grants[{index}]: невідомий вид {item.get('type') if isinstance(item, Mapping) else item!r}"
                )
            grant_id = item.get("id")
            if not isinstance(grant_id, str) or not grant_id:
                raise ValueError(f"effects.grants[{index}]: без id")
            level, level_max = item.get("level"), item.get("level_max")
            for value in (level, level_max):
                if value is not None and (
                    isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 20
                ):
                    raise ValueError(f"effects.grants[{index}]: рівень 1–20")
            active = item.get("active")
            if active is not None and active not in ACTIVE:
                raise ValueError(f"effects.grants[{index}].active: {ACTIVE}")
            params = {
                key: value for key, value in item.items() if key not in ("id", "type", "level", "level_max", "active")
            }
            grants.append(Grant(grant_id, str(item["type"]), level, level_max, active, MappingProxyType(params)))
        active = block.get("active")
        if active is not None and active not in ACTIVE:
            raise ValueError(f"effects.active: {ACTIVE}")
        charges = block.get("charges")
        return cls(
            grants=tuple(grants),
            active=active,
            charges=MappingProxyType(dict(charges)) if isinstance(charges, Mapping) else None,
            coverage="partial" if block.get("coverage") == "partial" else "full",
        )

    def condition(self, grant: Grant, default: str) -> str:
        """Коли діє ефект предмета: його власна умова, інакше умова блоку, інакше типова."""
        return grant.active or self.active or default


#: Де може бути `data.effects` (вміння формату 2 мають свої `features[].effects`). Вид — для рис, записаних
#: текстом без розділу вмінь (відкриті матеріали): ефекти всього виду, рівень персонажа.
RECORD_CATEGORIES = frozenset({"item", "feat", "optionalfeature", "background", "species"})
FEATURE_CATEGORIES = frozenset({"class", "subclass", "species"})
#: Звуження умови предмета: ефект може лише посилити умову блоку.
ACTIVE_ORDER = {"carried": 0, "equipped": 1, "attuned": 2}


def _blocks(record: Mapping[str, Any]) -> Iterator[tuple[str, Mapping[str, Any], int | None]]:
    """(шлях, блок effects, рівень вміння або None) для запису й усіх його вмінь."""
    data = record.get("data") or {}
    if isinstance(data.get("effects"), Mapping):
        yield "data.effects", data["effects"], None
    features = (data.get("homebrew") or {}).get("features") if isinstance(data.get("homebrew"), Mapping) else None
    for index, feature in enumerate(features or ()):
        if isinstance(feature, Mapping) and isinstance(feature.get("effects"), Mapping):
            level = feature.get("level")
            yield (
                f"data.homebrew.features[{index}].effects",
                feature["effects"],
                level if isinstance(level, int) else None,
            )


def rule_problems(record: Mapping[str, Any], *, overlay: bool = False) -> list[str]:  # noqa: C901 — перелік правил
    """Порушення правил `effects` у записі compendium (форму перевіряє схема).

    `overlay` — рядок шару книжкових ефектів (content/effects): він описує весь запис одним блоком, тож блок
    дозволений і класу та підкласу (уміння названі в id ефектів, scripts/effects_coded.py).
    """
    problems: list[str] = []
    category = str(record.get("category") or "")
    data = record.get("data") or {}
    is_item = category == "item"
    allowed = RECORD_CATEGORIES | (FEATURE_CATEGORIES if overlay else frozenset())
    if "effects" in data and category not in allowed:
        problems.append(f"data.effects: не для категорії {category!r}")
    for key in ("item_base", "magic_bonus"):
        if key in data and not is_item:
            problems.append(f"data.{key}: лише в предметі")
    if is_item and (data.get("magic_bonus") or 0) > 0:
        base = data.get("item_base") if isinstance(data.get("item_base"), Mapping) else {}
        if base.get("kind") not in ("armor", "shield", "weapon", "ammunition"):
            problems.append("data.magic_bonus: потрібна item_base з kind armor, shield, weapon або ammunition")
    seen: dict[str, str] = {}
    for path, block, feature_level in _blocks(record):
        if path != "data.effects" and category not in FEATURE_CATEGORIES:
            problems.append(f"{path}: вміння з ефектами — лише в класі, підкласі чи виді")
        block_active = block.get("active")
        has_charges = isinstance(block.get("charges"), Mapping)
        if not is_item:
            for key in ("active", "charges"):
                if key in block:
                    problems.append(f"{path}.{key}: лише в предметі")
        for index, grant in enumerate(block.get("grants") or ()):
            if not isinstance(grant, Mapping):
                continue
            where = f"{path}.grants[{index}]"
            grant_id = str(grant.get("id") or "")
            if grant_id in seen:
                problems.append(f"{where}.id: {grant_id!r} уже є ({seen[grant_id]})")
            seen.setdefault(grant_id, where)
            if "active" in grant:
                if not is_item:
                    problems.append(f"{where}.active: лише в предметі")
                elif block_active and ACTIVE_ORDER.get(grant["active"], 0) < ACTIVE_ORDER.get(block_active, 0):
                    problems.append(f"{where}.active: ефект може лише звузити умову блоку ({block_active})")
            if isinstance(grant.get("cost"), Mapping) and "charges" in grant["cost"]:
                if not is_item:
                    problems.append(f"{where}.cost: заряди — лише в предметі")
                elif not has_charges:
                    problems.append(f"{where}.cost: у блоці немає charges")
                elif grant["cost"]["charges"] > block["charges"].get("max", 0):
                    problems.append(f"{where}.cost: більше за charges.max")
            level = grant.get("level")
            if feature_level is not None and isinstance(level, int) and level < feature_level:
                problems.append(f"{where}.level: нижчий за рівень вміння ({feature_level})")
            level_max = grant.get("level_max")
            if isinstance(level_max, int) and level_max < (level if isinstance(level, int) else feature_level or 1):
                problems.append(f"{where}.level_max: нижчий за level")
            choose = grant.get("choose")
            if (
                isinstance(choose, Mapping)
                and isinstance(choose.get("from"), list)
                and isinstance(choose.get("count"), int)
                and choose["count"] > len(choose["from"])
            ):
                problems.append(f"{where}.choose.count: більше, ніж є в from")
    return problems
