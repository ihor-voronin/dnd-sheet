"""Ефекти запису (`data.effects`): правила контракту, яких не скаже JSON-схема.

Форма блоку — contract/effects.schema.json (scripts/effects_schema.py), правила — contract/compendium-format.json
→ `effects`. Тут — те, що потребує всього запису: унікальні id ефектів, поля лише для предметів, рівні вмінь.
Читача, що застосовує ефекти до листа, ще немає (фаза 1); цей модуль — спільна перевірка для контракту й читача.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

#: Де може бути `data.effects` (вміння формату 2 мають свої `features[].effects`).
RECORD_CATEGORIES = frozenset({"item", "feat", "optionalfeature", "background"})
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


def rule_problems(record: Mapping[str, Any]) -> list[str]:  # noqa: C901 — перелік правил контракту
    """Порушення правил `effects` у записі compendium (форму перевіряє схема)."""
    problems: list[str] = []
    category = str(record.get("category") or "")
    data = record.get("data") or {}
    is_item = category == "item"
    if "effects" in data and category not in RECORD_CATEGORIES:
        problems.append(f"data.effects: не для категорії {category!r}")
    for key in ("item_base", "magic_bonus"):
        if key in data and not is_item:
            problems.append(f"data.{key}: лише в предметі")
    if is_item and (data.get("magic_bonus") or 0) > 0:
        base = data.get("item_base") if isinstance(data.get("item_base"), Mapping) else {}
        if base.get("kind") not in ("armor", "shield", "weapon"):
            problems.append("data.magic_bonus: потрібна item_base з kind armor, shield або weapon")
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
