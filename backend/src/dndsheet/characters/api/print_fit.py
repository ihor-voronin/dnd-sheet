"""Головна сторінка аркуша — рівно одна сторінка A4, хоч би скільки персонаж мав.

Колонки головної сторінки мають сталу висоту (`.cols3`, 244 мм). Коли вмісту більше, WeasyPrint і
браузер не стискають рамку, а переносять її цілою на наступну сторінку: лист 20-го рівня з тридцятьма
вміннями чи півельф з примітками ефектів отримував окрему сторінку з однією рамкою. Тому місце
рахуємо тут, до шаблону, і на головну сторінку кладемо стільки, скільки влазить:

* зміст умінь — по одному рядку на вміння, повтори зливаються («Покращення характеристик · 4, 8, 12
  рівні»), решта — рядком «…і ще N»; усі тексти лишаються на додаткових аркушах;
* трекери — на головній, лише якщо після них змістові лишається хоч кілька рядків, інакше на
  сторінці «Спорядження й нотатки»;
* примітки ефектів під «володіння й мови» — скільки влазить, решта — на додаткових аркушах.

Висоти — з розкладки WeasyPrint (PDF): у браузері ті самі рамки трохи нижчі, тож для друку з
браузера запас ще більший. Колонка — 244 мм, рахуємо 242.
"""

from __future__ import annotations

import math
import re
from typing import Any

#: Висота колонки головної сторінки з запасом (мм).
COLUMN = 242.0
#: Рамка: відступ над нею, подвійна лінія, поля й підпис (мм).
FRAME = 10.2
#: Рядок змісту вмінь (`.toc div`, один рядок без переносу).
TOC_LINE = 4.4
#: Найменше рядків змісту в колонці, заради яких трекери ще лишаються на головній.
TOC_MIN_PER_COLUMN = 5

_LEVEL = re.compile(r"^(\d+) рівень$")


def fit_main_page(view: dict[str, Any]) -> None:
    """Зміст умінь, трекери й примітки головної сторінки — у межах колонок (змінює `view`)."""
    entries = toc_entries(view)
    trackers = view["trackers"]
    while True:
        per_column = int((COLUMN - _right_column(view, trackers)) // TOC_LINE)
        if per_column >= TOC_MIN_PER_COLUMN or not trackers["main"]:
            break
        # Трекер з головної переходить на третю сторінку — першим серед тих, що без групи.
        trackers["more"].insert(0, trackers["main"].pop())
    capacity = max(0, per_column) * 2
    if len(entries) > capacity:
        shown = max(0, capacity - 1)
        view["toc"], view["toc_more"] = entries[:shown], len(entries) - shown
    else:
        view["toc"], view["toc_more"] = entries, 0
    _fit_notes(view)


def toc_entries(view: dict[str, Any]) -> list[dict[str, str]]:
    """Зміст умінь: класові вміння з рівнями (повтори злито), риси, власні, вид, передісторія."""
    merged: dict[str, dict[str, Any]] = {}
    for group in view.get("features") or []:
        for item in group["items"]:
            meta = str(item.get("meta") or "").split(" · ")[0]
            entry = merged.setdefault(item["title"], {"title": item["title"], "levels": [], "meta": meta})
            level = _LEVEL.match(meta)
            if level:
                entry["levels"].append(int(level.group(1)))
    entries = []
    for entry in merged.values():
        levels = sorted(set(entry["levels"]))
        if len(levels) > 1:
            meta = f"{', '.join(map(str, levels))} рівні"
        else:
            meta = entry["meta"]
        entries.append({"title": entry["title"], "meta": meta})
    entries += [{"title": trait["title"], "meta": "вид"} for trait in view.get("species_traits") or []]
    background = view.get("background") or {}
    if background.get("feature"):
        entries.append({"title": background["feature"]["title"], "meta": "передісторія"})
    return entries


def _lines(text: str, per_line: int) -> int:
    return max(1, math.ceil(len(text) / per_line))


def _right_column(view: dict[str, Any], trackers: dict[str, Any]) -> float:
    """Висота правої колонки без рядків змісту вмінь (мм): показники, хіти, атаки, ресурси, трекери."""
    used = 31.5 + 51.8  # КЗ / ініціатива / швидкість, хіти
    shown = (view.get("attacks") or [])[:8]
    rows = sum(5.2 + (3.0 * _lines(attack["notes"], 60) if attack.get("notes") else 0) for attack in shown)
    used += FRAME + 3.4 + rows + 5.2 * max(0, 5 - len(shown))
    if len(view.get("attacks") or []) > len(shown):
        used += 3.7  # «Ще N — у закляттях і вміннях далі»
    resources = view.get("resources") or []
    if resources:
        used += FRAME + sum(
            8.4 if len(f"{item['title']} {item.get('en', '')} · {item['recharge']}") > 50 else 5.9
            for item in resources
        )
    if trackers["main"]:
        used += FRAME + 5.0 * len(trackers["main"]) + (3.7 if trackers["more"] else 0)
    return used + FRAME + 3.7  # рамка змісту вмінь і підпис під ним


def _fit_notes(view: dict[str, Any]) -> None:
    """Примітки під «володіння й мови» — скільки влазить після рятівних кидків, навичок і володінь."""
    notes = list(view.get("effect_notes") or [])
    view["effect_notes_all"] = notes
    view["effect_notes_more"] = 0
    if not notes:
        return
    skills = len(view.get("skills") or [])
    used = 39.7 + 102.8 + 4.9 * max(0, skills - 18) + FRAME
    used += sum(2.3 + 3.7 * _lines(str(value), 26) for _, value in (view.get("proficiencies") or []))
    used += sum(2.3 + 3.7 * _lines(str(value), 26) for _, value in (view.get("senses") or []))
    used += 1.8  # риска й відступ над примітками
    shown: list[str] = []
    for index, note in enumerate(notes):
        height = 0.7 + 3.05 * _lines(note, 46)
        rest = len(notes) - index - 1
        if used + height + (3.8 if rest else 0) > COLUMN:
            break
        shown.append(note)
        used += height
    view["effect_notes"] = shown
    view["effect_notes_more"] = len(notes) - len(shown)
