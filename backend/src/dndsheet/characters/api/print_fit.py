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


#: Макет «2024» (мм): висота аркуша без полів, проміжок між рамками, рамка без вмісту (заголовок із
#: рискою й поля) і запас на неточність підрахунку. Висоти рядків — з розкладки WeasyPrint.
PAGE_2024 = 278.5
GAP_2024 = 2.2
FRAME_2024 = 8.6
SAFETY_2024 = 4.0
LINE_2024 = 3.7  # рядок основного тексту (8.4pt)
SMALL_2024 = 3.2  # рядок дрібного тексту (7.2pt): нотатки атак
#: Знаків у рядку: поле шапки (~45 мм), колонки таблиці атак (назва / урон / нотатки), колонка змісту
#: вмінь (~54 мм, жирний), рядок на всю ширину рамки володінь.
FIELD_CHARS_2024 = 30
ATTACK_NAME_CHARS, ATTACK_DAMAGE_CHARS, ATTACK_NOTE_CHARS = 30, 15, 36
TOC_CHARS_2024 = 36
TOC_LINE_2024 = 4.4  # рядок змісту вмінь
NOTE_CHARS_2024 = 150
#: Скільки рядків приміток ефектів друкувати на головній (решта — на сторінці 4).
EFFECT_LINES_2024 = 5
#: Висота сторінки «персонаж» з запасом: вища — рамки йдуть одна за одною й переносяться.
PAGE2_2024 = 272.0
_P2_KEYS = frozenset({"backstory", "allies", "enemies", "appearance", "notes"})


def fit_2024_page(view: dict[str, Any]) -> None:
    """Головна сторінка макета «2024»: усі трекери, атаки, ресурси й зміст умінь — у третій колонці.

    Трекери тут не переходять на іншу сторінку (сторінки «Спорядження й нотатки» в макеті немає), тож
    скорочуються зміст умінь і примітки ефектів: що не влізло — рядком «…і ще N», тексти — на сторінці 4.
    WeasyPrint не стискає рядок сітки під залишок сторінки, тож висоту третьої колонки рахуємо тут:
    аркуш мінус шапка, смуга показників і рамка володінь; довгі назви й примітки — рядками за знаками.
    """
    trackers = [*view["trackers"]["main"], *view["trackers"]["more"]]
    view["trackers_2024"] = trackers
    column = PAGE_2024 - _top_2024(view) - _bottom_2024(view) - 2 * GAP_2024 - SAFETY_2024
    used = _conditions_2024(trackers) + _attacks_2024(view) + _resources_2024(view)
    entries = toc_entries(view)
    # Дві колонки; рядок у колонці про запас: вміння не розривається між колонками.
    per_column = int((column - used) // TOC_LINE_2024) - 1
    lines = [_lines(f"{entry['title']} {entry.get('meta') or ''}", TOC_CHARS_2024) for entry in entries]
    if sum(lines) <= 2 * per_column:
        view["toc_2024"], view["toc_2024_more"] = entries, 0
    else:
        budget, visible = 2 * per_column, 0
        while visible < len(entries) and budget >= lines[visible]:
            budget -= lines[visible]
            visible += 1
        view["toc_2024"], view["toc_2024_more"] = entries[:visible], len(entries) - visible
    if not view["toc_2024_more"]:
        # Зміст умінь уліз, а колонка ще має місце: рамка володінь під нею бере більше приміток ефектів.
        toc = TOC_LINE_2024 * (math.ceil(sum(lines) / 2) + 1)
        _more_effect_notes(view, column - used - toc)
    view["p2_flow"] = _page2_height(view) > PAGE2_2024


def _more_effect_notes(view: dict[str, Any], slack: float) -> None:
    """Примітки ефектів, що не влізли в EFFECT_LINES_2024 рядків, — у рамку володінь, поки є місце (мм)."""
    rest = view["effect_notes_2024_more"]
    while rest:
        need = _note_height(rest[0]) - (4.1 if len(rest) == 1 else 0)  # і рядка «…і ще N» більше не треба
        if need > slack:
            break
        slack -= need
        view["effect_notes_2024"].append(rest.pop(0))


def _conditions_2024(trackers: list[dict[str, Any]]) -> float:
    """Рамка «стан і лічильники»: трекери в рядок із переносом і рядок «Стани» (мм, з проміжком)."""
    chars = sum(len(f"{row['title']} {row.get('unit') or ''}") + 14 for row in trackers)
    lines = math.ceil(chars / 80) + 1  # «Стани» з рискою для олівця — завжди окремим рядком
    return FRAME_2024 + 4.6 * lines + GAP_2024


def _attacks_2024(view: dict[str, Any]) -> float:
    """Таблиця «зброя і бойові заговори»: до 8 рядків, найвища з колонок рядка (мм, з проміжком)."""
    shown = (view.get("attacks") or [])[:8]
    rows = 0.0
    for attack in shown:
        note = "; ".join(part for part in (attack.get("range"), attack.get("notes")) if part and part != "—")
        rows += 1.2 + max(
            # Англійська назва — дрібніше в тому самому рядку, що й українська.
            LINE_2024 * _lines(f"{attack['title']} {attack.get('en') or ''}".strip(), ATTACK_NAME_CHARS),
            LINE_2024 * _lines(str(attack.get("damage") or ""), ATTACK_DAMAGE_CHARS),
            SMALL_2024 * _lines(note, ATTACK_NOTE_CHARS) if note else 0,
        )
    more = len(view.get("attacks") or []) > len(shown)
    return FRAME_2024 + 4.6 + rows + 5.1 * max(0, 4 - len(shown)) + (4.0 if more else 0) + GAP_2024


def _resources_2024(view: dict[str, Any]) -> float:
    """Рамка вмінь без змісту: ресурси в рядок, «…і ще N» і «повні тексти — на сторінці 4» (мм)."""
    chars = sum(len(row["title"]) + 3 * min(int(row["total"]), 12) + 16 for row in view.get("resources") or [])
    return FRAME_2024 + 5.0 * math.ceil(chars / 75) + 2 * 4.0


def _top_2024(view: dict[str, Any]) -> float:
    """Шапка (ім'я й чотири поля) і смуга показників над колонками (мм)."""
    header = view.get("header") or []
    fields = (
        [header[2]["value"], header[0]["value"], header[1]["value"], header[0].get("small") or "—"] if header else []
    )
    field_lines = max((_lines(str(value), FIELD_CHARS_2024) for value in fields), default=1)
    name_lines = _lines(str(view.get("name") or ""), 60)
    top = 7.6 * name_lines + 4.3 * field_lines + 3.0 + 3.6  # ім'я, поля, підписи, поля рамки
    hit_dice = str((view.get("combat") or {}).get("hit_dice") or "")
    strip = 22.3 + (0.5 if len(hit_dice) > 7 else 0)
    return top + GAP_2024 + strip


def _bottom_2024(view: dict[str, Any]) -> float:
    """Рамка «володіння спорядженням» під колонками; заодно вибирає примітки ефектів для неї (мм)."""
    notes = list(view.get("effect_notes") or [])
    shown: list[str] = []
    lines = 0
    for note in notes:
        need = _lines(note, NOTE_CHARS_2024)
        if lines + need > EFFECT_LINES_2024:
            break
        shown.append(note)
        lines += need
    height_notes = sum(_note_height(note) for note in shown)
    view["effect_notes_2024"] = shown
    view["effect_notes_2024_more"] = notes[len(shown) :]
    proficiencies = dict(view.get("proficiencies") or [])
    training = view.get("training") or {}
    senses = " · ".join(f"{label} {value}" for label, value in view.get("senses") or [])
    height = FRAME_2024 + 2.5
    height += 4.2 * _lines(
        "обладунки легкі середні важкі щити зброя проста воєнна " + str(training.get("other_weapons") or ""), 120
    )
    height += 4.2 * _lines(
        f"інструменти {proficiencies.get('Інструменти', '—')} мови {proficiencies.get('Мови', '—')}", 120
    )
    height += (_note_height(senses) if senses else 0) + height_notes
    return height + (4.1 if view["effect_notes_2024_more"] else 0)


def _note_height(text: str) -> float:
    """Рядок-примітка в рамці володінь: 3.2 мм на рядок дрібного тексту й 0.9 мм відступу (мм)."""
    return 0.9 + 3.2 * _lines(text, NOTE_CHARS_2024)


def _page2_height(view: dict[str, Any]) -> float:
    """Висота вищої з двох колонок сторінки «персонаж» (мм) — грубо, за кількістю знаків.

    Довша за сторінку — тоді рамки йдуть одна за одною на всю ширину й переносяться на наступний аркуш,
    а не обрізаються.
    """

    def text(key: str) -> int:
        note = next((row for row in view.get("notes") or [] if row["key"] == key), None)
        if note is None:
            return -1
        return sum(len(str(block.get("text") or " ".join(block.get("items") or []))) for block in note["blocks"])

    def box(chars: int, per_line: int) -> float:
        if chars < 0:
            return 0.0
        return FRAME_2024 + 3.7 * (max(4, math.ceil(chars / per_line)) if chars else 4)

    left = box(text("backstory") + 60, 42) + box(text("allies"), 42) + box(text("enemies"), 42)
    extra = sum(
        len(str(block.get("text") or ""))
        for row in view.get("notes") or []
        if row["key"] not in _P2_KEYS
        for block in row["blocks"]
    )
    items = len((view.get("inventory") or {}).get("items") or [])
    right = box(text("appearance"), 100) + box(text("notes") + extra, 100)
    right += FRAME_2024 + 3.9 * math.ceil(items / 2) + 26.0  # спорядження, налаштування й монети
    return max(left, right)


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
