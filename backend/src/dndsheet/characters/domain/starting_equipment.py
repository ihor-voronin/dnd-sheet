"""Стартове спорядження передісторії з homebrew: `mechanics.starting_equipment` → рядки кроку «Спорядження».

Книжкові передісторії dnd розбирає з рядка `Equipment:` тексту книги (`background_info.parse_equipment`).
У записі homebrew текст — Markdown автора без скелета книги, тож спорядження приходить структурою
(`contract/compendium-format.json` → `homebrew.background_mechanics.starting_equipment`), а цей модуль
перевіряє її й складає ті самі рядки `{text, choices, text_uk?, choices_uk?, quantity?}` і гроші, що
бачить крок для книжкових.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from dndsheet.shared.errors import ValidationError

#: Монети, як у гаманці листа.
COINS = ("pp", "gp", "ep", "sp", "cp")

#: Вид спорядження «на вибір» (ключі 5e.tools, як у книжкових індексах) → підпис англійською й українською.
EQUIPMENT_TYPES: dict[str, tuple[str, str]] = {
    "toolArtisan": ("artisan's tools", "ремісничі інструменти"),
    "instrumentMusical": ("musical instrument", "музичний інструмент"),
    "setGaming": ("gaming set", "ігровий набір"),
    "weaponSimple": ("simple weapon", "проста зброя"),
    "weaponSimpleMelee": ("simple melee weapon", "проста зброя ближнього бою"),
    "weaponMartial": ("martial weapon", "воєнна зброя"),
    "weaponMartialMelee": ("martial melee weapon", "воєнна зброя ближнього бою"),
    "focusSpellcastingArcane": ("arcane focus", "магічна фокусувальна річ"),
}

#: Варіанти вибору: `a`, `b`, `c`… поспіль, щонайменше два; `_` — дається без вибору.
OPTION_KEY = re.compile(r"^[a-z]$")
MAX_QUANTITY = 1000


def parse(value: Any) -> list[dict[str, list[dict[str, Any]]]]:  # noqa: ANN401 — довільний JSON
    """Перевірити `starting_equipment` запису; повертає його ж (нормалізованим) або кидає ValidationError."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError("starting_equipment — список груп")
    groups: list[dict[str, list[dict[str, Any]]]] = []
    for index, group in enumerate(value):
        where = f"starting_equipment[{index}]"
        if not isinstance(group, Mapping) or not group:
            raise ValidationError(f"{where}: група — обʼєкт з `_` або варіантами a, b, …")
        keys = list(group)
        if keys == ["_"]:
            groups.append({"_": _entries(group["_"], where + "._", money_allowed=True)})
            continue
        expected = [chr(ord("a") + offset) for offset in range(len(keys))]
        if sorted(keys) != expected or len(keys) < 2:  # noqa: PLR2004 — вибір — це щонайменше два варіанти
            raise ValidationError(f"{where}: варіанти — a, b, c… поспіль (щонайменше два), або лише `_`")
        groups.append({key: _entries(group[key], f"{where}.{key}", money_allowed=False) for key in expected})
    return groups


def _entries(value: Any, where: str, *, money_allowed: bool) -> list[dict[str, Any]]:  # noqa: ANN401
    if not isinstance(value, list) or not value:
        raise ValidationError(f"{where}: непорожній список предметів")
    return [_entry(item, f"{where}[{index}]", money_allowed=money_allowed) for index, item in enumerate(value)]


def _entry(item: Any, where: str, *, money_allowed: bool) -> dict[str, Any]:  # noqa: ANN401, C901
    if not isinstance(item, Mapping):
        raise ValidationError(f"{where}: предмет — обʼєкт")
    kinds = [kind for kind in ("item", "equipment_type", "special", "money") if kind in item]
    if len(kinds) != 1:
        raise ValidationError(f"{where}: рівно одне з item, equipment_type, special, money")
    kind = kinds[0]
    extra = set(item) - {kind, "quantity", "except", "text_uk"}
    if extra:
        raise ValidationError(f"{where}: зайві ключі {sorted(extra)}")
    if kind == "money":
        coins = item["money"]
        if not money_allowed:
            raise ValidationError(f"{where}: гроші — лише в групі `_`, не у варіанті")
        if (
            not isinstance(coins, Mapping)
            or not coins
            or set(coins) - set(COINS)
            or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in coins.values())
        ):
            raise ValidationError(f"{where}: money — {{gp: N, …}} з {', '.join(COINS)}, числа ≥ 1")
        if set(item) != {"money"}:
            raise ValidationError(f"{where}: у money немає quantity, except, text_uk")
        return {"money": dict(coins)}
    quantity = item.get("quantity", 1)
    if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= MAX_QUANTITY:
        raise ValidationError(f"{where}: quantity — ціле 1..{MAX_QUANTITY}")
    text = item[kind]
    if not isinstance(text, str) or not text.strip():
        raise ValidationError(f"{where}: {kind} — непорожній рядок")
    out: dict[str, Any] = {kind: text.strip(), "quantity": quantity}
    if kind == "item" and text != text.strip().casefold():
        raise ValidationError(f"{where}: item — назва предмета dnd малими літерами")
    if kind == "equipment_type" and text not in EQUIPMENT_TYPES:
        raise ValidationError(f"{where}: equipment_type — один з {sorted(EQUIPMENT_TYPES)}")
    if "except" in item:
        names = item["except"]
        if kind != "equipment_type":
            raise ValidationError(f"{where}: except — лише з equipment_type")
        if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
            raise ValidationError(f"{where}: except — список назв предметів")
        out["except"] = [name.strip().casefold() for name in names]
    if "text_uk" in item:
        if not isinstance(item["text_uk"], str) or not item["text_uk"].strip():
            raise ValidationError(f"{where}: text_uk — непорожній рядок")
        out["text_uk"] = item["text_uk"].strip()
    elif kind == "special":
        raise ValidationError(f"{where}: special потребує text_uk (dnd не перекладає рядки homebrew)")
    return out


def rows(value: Any) -> tuple[list[dict[str, Any]], dict[str, int]]:  # noqa: ANN401 — довільний JSON
    """Рядки кроку «Спорядження» і гроші: `_` — кожен предмет окремим рядком, варіанти — один рядок з вибором."""
    out: list[dict[str, Any]] = []
    money: dict[str, int] = {}
    for group in parse(value):
        if "_" in group:
            for item in group["_"]:
                if "money" in item:
                    for coin, amount in item["money"].items():
                        money[coin] = money.get(coin, 0) + amount
                    continue
                text, text_uk = _label(item)
                row: dict[str, Any] = {"text": text, "choices": [], "text_uk": text_uk}
                if item["quantity"] > 1:
                    row["quantity"] = item["quantity"]
                out.append(row)
            continue
        labels = [_option_label(group[key]) for key in sorted(group)]
        row = {"text": labels[0][0], "choices": [label for label, _ in labels], "text_uk": labels[0][1] or None}
        if any(label_uk for _, label_uk in labels):
            row["choices_uk"] = [label_uk for _, label_uk in labels]  # «» — екран бере словник предметів
        out.append(row)
    for row in out:
        if row.get("text_uk") is None:
            row.pop("text_uk")
    return out, money


def _label(item: Mapping[str, Any]) -> tuple[str, str | None]:
    """Англійська назва (для пошуку в каталозі предметів) і українська, якщо dnd може її сказати."""
    uk = item.get("text_uk")
    if "item" in item:
        return item["item"], uk  # українську назву предмета екран бере зі словника предметів
    if "special" in item:
        return item["special"], uk
    en, type_uk = EQUIPMENT_TYPES[item["equipment_type"]]
    excluded = item.get("except") or []
    text = f"{en} (one of your choice{', except ' + ', '.join(excluded) if excluded else ''})"
    return text, uk or (f"{type_uk} (на вибір{', крім ' + ', '.join(excluded) if excluded else ''})")


def _option_label(items: list[dict[str, Any]]) -> tuple[str, str]:
    """Варіант вибору: «X», або кілька предметів через «and» / «і». Без українського тексту — «»:
    екран тоді перекладає назву словником предметів, а не показує англійську як переклад."""
    parts = [(_with_quantity(*_label(item), item["quantity"])) for item in items]
    uk = " і ".join(uk or "" for _, uk in parts) if all(uk for _, uk in parts) else ""
    return " and ".join(en for en, _ in parts), uk


def _with_quantity(en: str, uk: str | None, quantity: int) -> tuple[str, str | None]:
    if quantity == 1:
        return en, uk
    return f"{quantity} × {en}", f"{quantity} × {uk}" if uk else None


__all__ = ["COINS", "EQUIPMENT_TYPES", "parse", "rows"]
