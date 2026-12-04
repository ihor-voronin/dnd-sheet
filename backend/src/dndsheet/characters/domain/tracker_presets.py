"""Готові трекери для різних систем і кампаній.

Шаблон — це лише форма (вид, межі, рівні, відновлення). Тексти тут — короткі
пояснення своїми словами, без текстів книг: що дає кожен рівень, майстер чи
гравець вписує сам зі своєї книги кампанії. Шаблон може додати кілька трекерів
одразу (п'ять фракцій Drakkenheim), а гравець потім змінює будь-який з них.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from dndsheet.shared.errors import NotFoundError


@dataclass(frozen=True, slots=True)
class TrackerPreset:
    key: str
    #: Система чи книга, до якої шаблон належить: так їх групує вікно «Додати трекер».
    system: str
    name: str
    description: str
    trackers: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    def to_json(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "system": self.system,
            "name": self.name,
            "description": self.description,
            "trackers": [dict(tracker) for tracker in self.trackers],
        }


GENERAL = "Загальні"
DMG = "Посібник Майстра (DMG)"
THEROS = "Theros (MOT)"
DRAKKENHEIM = "Dungeons of Drakkenheim (Ghostfire Gaming)"

_DRAKKENHEIM_NOTE = (
    "За мотивами Dungeons of Drakkenheim (Ghostfire Gaming). Що дає кожен рівень, впишіть своїми словами "
    "з книги кампанії або зі слів майстра."
)

_FACTIONS = (
    "Hooded Lanterns",
    "Queen's Men",
    "Amethyst Academy",
    "Followers of the Falling Fire",
    "Knights of the Silver Order",
)


def _faction(name: str) -> dict[str, Any]:
    return {
        "name": f"Вплив: {name}",
        "kind": "counter",
        "min": None,
        "max": None,
        "start": 0,
        "group": "Вплив у фракціях",
        "description": "Ставлення фракції до персонажа: росте за послуги, падає за зради. Може бути відʼємним.",
    }


PRESETS: tuple[TrackerPreset, ...] = (
    TrackerPreset(
        key="counter",
        system=GENERAL,
        name="Лічильник",
        description="Число з кнопками ±: дні, монети кампанії, бали чогось. Межі задайте самі.",
        trackers=({"name": "Лічильник", "kind": "counter", "min": 0, "max": None},),
    ),
    TrackerPreset(
        key="pips",
        system=GENERAL,
        name="Разів на відпочинок",
        description="Ряд клітинок, які відновлює тривалий відпочинок: дар майстра, сила предмета.",
        trackers=(
            {"name": "Використання", "kind": "pips", "min": 0, "max": 3, "recharge": "long", "recharge_to": "min"},
        ),
    ),
    TrackerPreset(
        key="track",
        system=GENERAL,
        name="Доріжка рівнів",
        description="Рівні, кожен зі своїм текстом: прокляття, хвороба, страх. Рівні й тексти задайте самі.",
        trackers=(
            {
                "name": "Доріжка",
                "kind": "track",
                "min": 0,
                "max": 5,
                "levels": [{"at": level, "label": f"Рівень {level}"} for level in range(1, 6)],
            },
        ),
    ),
    TrackerPreset(
        key="light",
        system=GENERAL,
        name="Джерело світла",
        description="Скільки хвилин ще горить факел чи ліхтар: крок — 10 хвилин.",
        trackers=({"name": "Факел", "kind": "counter", "min": 0, "max": 60, "start": 60, "unit": "хв"},),
    ),
    TrackerPreset(
        key="rations",
        system=GENERAL,
        name="Їжа й вода",
        description="Дні пайків і води в дорозі.",
        trackers=(
            {"name": "Пайки", "kind": "counter", "min": 0, "max": None, "start": 0, "unit": "дн.", "group": "Припаси"},
            {"name": "Вода", "kind": "counter", "min": 0, "max": None, "start": 0, "unit": "дн.", "group": "Припаси"},
        ),
    ),
    TrackerPreset(
        key="dmg-honor",
        system=DMG,
        name="Честь",
        description="Додаткова характеристика з DMG: наскільки персонаж дотримується кодексу свого народу.",
        trackers=({"name": "Честь", "kind": "score", "min": 1, "max": 30, "start": 10},),
    ),
    TrackerPreset(
        key="dmg-sanity",
        system=DMG,
        name="Розсудливість",
        description="Додаткова характеристика з DMG для кампаній з жахами з-поза світу.",
        trackers=({"name": "Розсудливість", "kind": "score", "min": 1, "max": 30, "start": 10},),
    ),
    TrackerPreset(
        key="dmg-renown",
        system=DMG,
        name="Слава в організації",
        description="Слава персонажа в гільдії, ордені чи фракції; ранги організації впишіть рівнями.",
        trackers=({"name": "Слава: організація", "kind": "counter", "min": 0, "max": None, "group": "Слава"},),
    ),
    TrackerPreset(
        key="downtime",
        system=DMG,
        name="Дні простою",
        description="Вільні дні між пригодами, які персонаж може витратити на заняття (DMG, XGtE).",
        trackers=({"name": "Дні простою", "kind": "counter", "min": 0, "max": None, "unit": "дн."},),
    ),
    TrackerPreset(
        key="theros-piety",
        system=THEROS,
        name="Побожність",
        description=(
            "Відданість божеству Theros. На порогах 3, 10, 25 і 50 бог дає дари — "
            "впишіть їх у тексти рівнів зі своєї книги."
        ),
        trackers=(
            {
                "name": "Побожність",
                "kind": "track",
                "min": 0,
                "max": 50,
                "levels": [
                    {"at": 3, "label": "Поріг 3", "mark": "threshold"},
                    {"at": 10, "label": "Поріг 10", "mark": "threshold"},
                    {"at": 25, "label": "Поріг 25", "mark": "threshold"},
                    {"at": 50, "label": "Поріг 50", "mark": "threshold"},
                ],
            },
        ),
    ),
    TrackerPreset(
        key="drakkenheim-contamination",
        system=DRAKKENHEIM,
        name="Забруднення",
        description="Скільки отрути делерію накопичив персонаж. Відпочинок рівень не знижує.",
        trackers=(
            {
                "name": "Забруднення",
                "kind": "track",
                "min": 0,
                "max": 6,
                "levels": [
                    *({"at": level, "label": f"Рівень {level}"} for level in range(1, 6)),
                    {
                        "at": 6,
                        "label": "Рівень 6",
                        "text": "Персонаж повністю піддався забрудненню — далі вирішує майстер.",
                        "mark": "final",
                    },
                ],
                "description": _DRAKKENHEIM_NOTE,
            },
        ),
    ),
    TrackerPreset(
        key="drakkenheim-factions",
        system=DRAKKENHEIM,
        name="Вплив у фракціях",
        description="П'ять фракцій Драккенгайма, кожна зі своїм лічильником впливу.",
        trackers=tuple(_faction(name) for name in _FACTIONS),
    ),
    TrackerPreset(
        key="drakkenheim-delerium",
        system=DRAKKENHEIM,
        name="Делерій",
        description="Уламки делерію як окремий гаманець. Якщо рахуєте за розміром — додайте ще лічильники.",
        trackers=({"name": "Делерій", "kind": "counter", "min": 0, "max": None, "unit": "шт.", "group": "Делерій"},),
    ),
)

_BY_KEY = {preset.key: preset for preset in PRESETS}


def preset(key: str) -> TrackerPreset:
    try:
        return _BY_KEY[(key or "").strip()]
    except KeyError as exc:
        raise NotFoundError(f"немає шаблону трекера {key!r}") from exc
