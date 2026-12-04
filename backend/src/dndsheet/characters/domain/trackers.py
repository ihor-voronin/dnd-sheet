"""Трекери листа: числа кампанії, яких немає в правилах PHB.

Забруднення в Drakkenheim, вплив у фракціях, побожність у Theros, честь з DMG,
дні простою, хвилини факела — у кожної кампанії свої лічильники. Лист не знає
їхніх правил: гравець (або майстер) описує форму, а лист тримає число в межах,
показує поточний рівень і повертає значення на відпочинку, якщо так задано.

Трекер — сам собі визначення і значення (`value`): він належить персонажу, як
власне вміння, і зникає разом зі своїм числом. Числа листа трекер не змінює
(рішення власника: умовні ефекти — лише нотатки), тексти рівнів — нотатки.

Готові форми для різних систем — `tracker_presets.PRESETS`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from dndsheet.shared.errors import ValidationError

#: Скільки трекерів може мати персонаж: п'ять фракцій і кілька лічильників кампанії вміщаються.
MAX_TRACKERS = 30
MAX_LEVELS = 20
MAX_NAME = 120
MAX_LABEL = 60
MAX_LEVEL_TEXT = 1000
MAX_DESCRIPTION = 2000
MAX_UNIT = 20
MAX_GROUP = 60
#: Межі значень: валюта кампанії може бути великою, але не безмежною.
LOWEST = -9999
HIGHEST = 99999
#: Клітинок на листі — не більше, ніж поміщається в рядок.
MAX_PIPS = 20

#: `counter` — число з ±1; `pips` — короткий ряд клітинок; `track` — доріжка рівнів з текстами;
#: `score` — додаткова характеристика з модифікатором (Честь, Розсудливість з DMG).
KINDS = ("counter", "pips", "track", "score")
#: Коли значення повертається: `short` — і на короткому, і на тривалому відпочинку.
RECHARGES = ("never", "short", "long")
#: До чого повертається: до початкового значення, мінімуму чи максимуму.
RECHARGE_TARGETS = ("start", "min", "max")
#: Позначка рівня: поріг (мутація, ранг) або кінцевий рівень (персонаж втрачено).
MARKS = ("threshold", "final")
#: У PDF: поточне значення чи порожні клітинки для олівця.
PRINTS = ("value", "blank")


def _int(value: Any, what: str) -> int:  # noqa: ANN401 — значення з JSON
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{what} має бути цілим числом")
    if not LOWEST <= value <= HIGHEST:
        raise ValidationError(f"{what} має бути від {LOWEST} до {HIGHEST}")
    return value


def _text(value: Any, what: str, limit: int, *, required: bool = False) -> str | None:  # noqa: ANN401
    if value is None:
        if required:
            raise ValidationError(f"{what}: порожньо")
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{what} має бути рядком")
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise ValidationError(f"{what}: порожньо")
        return None
    if len(cleaned) > limit:
        raise ValidationError(f"{what} довше за {limit} символів")
    return cleaned


@dataclass(frozen=True, slots=True)
class TrackerLevel:
    """Рівень доріжки: з якого значення діє, підпис і текст майстра своїми словами."""

    at: int
    label: str
    text: str = ""
    mark: str | None = None

    def __post_init__(self) -> None:
        _int(self.at, "рівень трекера")
        object.__setattr__(self, "label", _text(self.label, "підпис рівня", MAX_LABEL, required=True))
        object.__setattr__(self, "text", _text(self.text, "текст рівня", MAX_LEVEL_TEXT) or "")
        if self.mark is not None and self.mark not in MARKS:
            raise ValidationError(f"позначка рівня — {' або '.join(MARKS)}")

    def to_json(self) -> dict[str, Any]:
        return {"at": self.at, "label": self.label, "text": self.text, "mark": self.mark}

    @classmethod
    def from_json(cls, raw: Any) -> "TrackerLevel":  # noqa: ANN401
        if not isinstance(raw, Mapping):
            raise ValidationError("рівень трекера має бути обʼєктом")
        unknown = set(raw) - {"at", "label", "text", "mark"}
        if unknown:
            raise ValidationError(f"невідомі поля рівня: {', '.join(sorted(unknown))}")
        return cls(at=raw.get("at"), label=raw.get("label"), text=raw.get("text") or "", mark=raw.get("mark"))


@dataclass(frozen=True, slots=True)
class Tracker:
    """Трекер персонажа: форма, межі, рівні, відновлення і поточне значення."""

    id: str
    name: str
    kind: str = "counter"
    value: int = 0
    #: Межі; `None` — без межі (вплив у фракції може йти в мінус, валюта — без верху).
    min: int | None = 0
    max: int | None = None
    #: Значення, з якого трекер починає (і до якого відновлюється за замовчуванням).
    start: int = 0
    levels: tuple[TrackerLevel, ...] = ()
    recharge: str = "never"
    recharge_to: str = "start"
    #: Крок відновлення: `None` — одразу до цілі, `1` — «тривалий відпочинок: −1», як у виснаження.
    recharge_by: int | None = None
    #: Група на листі («Фракції», «Делерій»): трекери однієї групи стоять разом.
    group: str | None = None
    unit: str | None = None
    description: str = ""
    #: У PDF: `None` — за правилом (без відновлення — поточне значення, інакше порожні клітинки).
    print: str | None = None
    #: Шаблон, з якого трекер створено (`drakkenheim-contamination`), — лише для довідки.
    preset: str | None = None

    def __post_init__(self) -> None:
        key = (self.id or "").strip()
        if not key or len(key) > 40 or not all(char.isalnum() or char in "-_" for char in key):
            raise ValidationError("неприпустимий id трекера")
        object.__setattr__(self, "id", key)
        name = _text(self.name, "назва трекера", MAX_NAME, required=True)
        object.__setattr__(self, "name", name)
        if self.kind not in KINDS:
            raise ValidationError(f"{name}: вид трекера — {', '.join(KINDS)}")
        lowest = None if self.min is None else _int(self.min, f"{name}: мінімум")
        highest = None if self.max is None else _int(self.max, f"{name}: максимум")
        if lowest is not None and highest is not None and lowest >= highest:
            raise ValidationError(f"{name}: мінімум має бути меншим за максимум")
        if self.kind in ("pips", "track", "score") and (lowest is None or highest is None):
            raise ValidationError(f"{name}: у цього виду трекера мають бути обидві межі")
        if self.kind == "pips" and highest - lowest > MAX_PIPS:  # type: ignore[operator]
            raise ValidationError(f"{name}: клітинок не більше за {MAX_PIPS}")
        _int(self.value, f"{name}: значення")
        _int(self.start, f"{name}: початкове значення")
        self._check_inside(self.start, "початкове значення")
        self._check_inside(self.value, "значення")
        levels = tuple(self.levels)
        if len(levels) > MAX_LEVELS:
            raise ValidationError(f"{name}: рівнів не більше за {MAX_LEVELS}")
        if [level.at for level in levels] != sorted({level.at for level in levels}):
            raise ValidationError(f"{name}: рівні мають іти за зростанням і не повторюватися")
        for level in levels:
            self._check_inside(level.at, f"рівень «{level.label}»")
        object.__setattr__(self, "levels", levels)
        if self.recharge not in RECHARGES:
            raise ValidationError(f"{name}: відновлення — {', '.join(RECHARGES)}")
        if self.recharge_to not in RECHARGE_TARGETS:
            raise ValidationError(f"{name}: відновлення до — {', '.join(RECHARGE_TARGETS)}")
        if (self.recharge_to == "min" and lowest is None) or (self.recharge_to == "max" and highest is None):
            raise ValidationError(f"{name}: відновлення до межі, якої немає")
        if self.recharge_by is not None and (_int(self.recharge_by, f"{name}: крок відновлення") < 1):
            raise ValidationError(f"{name}: крок відновлення — від 1")
        object.__setattr__(self, "group", _text(self.group, f"{name}: група", MAX_GROUP))
        object.__setattr__(self, "unit", _text(self.unit, f"{name}: одиниця", MAX_UNIT))
        object.__setattr__(self, "description", _text(self.description, f"{name}: опис", MAX_DESCRIPTION) or "")
        if self.print is not None and self.print not in PRINTS:
            raise ValidationError(f"{name}: друк — {' або '.join(PRINTS)}")
        if self.preset is not None:
            object.__setattr__(self, "preset", _text(self.preset, f"{name}: шаблон", 60))

    def _check_inside(self, value: int, what: str) -> None:
        if (self.min is not None and value < self.min) or (self.max is not None and value > self.max):
            raise ValidationError(f"{self.name}: {what} {value} поза межами {self._bounds()}")

    def _bounds(self) -> str:
        low = "−∞" if self.min is None else str(self.min)
        high = "∞" if self.max is None else str(self.max)
        return f"{low}..{high}"

    # --- значення ----------------------------------------------------------

    def clamp(self, value: int) -> int:
        if self.min is not None:
            value = max(self.min, value)
        if self.max is not None:
            value = min(self.max, value)
        return value

    def with_value(self, value: int) -> "Tracker":
        _int(value, f"{self.name}: значення")
        self._check_inside(value, "значення")
        return replace(self, value=value)

    def moved(self, delta: int) -> "Tracker":
        """Зсунути на `delta`, не виходячи за межі (кнопки ± і MCP «+1 Забруднення»)."""
        return replace(self, value=self.clamp(self.value + _int(delta, f"{self.name}: зміна")))

    @property
    def level(self) -> TrackerLevel | None:
        """Поточний рівень: найвищий, до якого дійшло значення."""
        reached = [level for level in self.levels if level.at <= self.value]
        return reached[-1] if reached else None

    @property
    def next_level(self) -> TrackerLevel | None:
        return next((level for level in self.levels if level.at > self.value), None)

    @property
    def modifier(self) -> int | None:
        """Для `score`: модифікатор, як у характеристики."""
        return (self.value - 10) // 2 if self.kind == "score" else None

    @property
    def prints_value(self) -> bool:
        """PDF: що переживає сесію — друкується; що скидає відпочинок — порожні клітинки для олівця."""
        if self.print is not None:
            return self.print == "value"
        return self.recharge == "never"

    # --- відпочинок --------------------------------------------------------

    def recharges_on(self, rest: str) -> bool:
        return self.recharge == "short" or self.recharge == rest == "long"

    def recharged(self) -> "Tracker":
        target = {"start": self.start, "min": self.min, "max": self.max}[self.recharge_to]
        assert target is not None  # перевірено в __post_init__
        if self.recharge_by is None:
            return replace(self, value=target)
        step = self.recharge_by
        if self.value > target:
            return replace(self, value=max(target, self.value - step))
        return replace(self, value=min(target, self.value + step))

    # --- запис -------------------------------------------------------------

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "value": self.value,
            "min": self.min,
            "max": self.max,
            "start": self.start,
            "levels": [level.to_json() for level in self.levels],
            "recharge": self.recharge,
            "recharge_to": self.recharge_to,
            "recharge_by": self.recharge_by,
            "group": self.group,
            "unit": self.unit,
            "description": self.description,
            "print": self.print,
            "preset": self.preset,
        }


#: Поля визначення, які надсилає клієнт (без `id` і `value`: їх дає сервер і лічильник).
DEFINITION_FIELDS = (
    "name",
    "kind",
    "min",
    "max",
    "start",
    "levels",
    "recharge",
    "recharge_to",
    "recharge_by",
    "group",
    "unit",
    "description",
    "print",
)


def tracker_from_json(tracker_id: str, raw: Mapping[str, Any], *, value: int | None = None) -> Tracker:
    """Трекер з тіла запиту чи запису. Без `value` — починає з `start`."""
    if not isinstance(raw, Mapping):
        raise ValidationError("трекер має бути обʼєктом")
    allowed = {*DEFINITION_FIELDS, "id", "value", "preset"}
    unknown = set(raw) - allowed
    if unknown:
        raise ValidationError(f"невідомі поля трекера: {', '.join(sorted(unknown))}")
    kind = raw.get("kind") or "counter"
    defaults = _defaults(kind)
    fields = {**defaults, **{key: raw[key] for key in DEFINITION_FIELDS if key in raw}}
    levels = fields.get("levels") or ()
    if not isinstance(levels, (list, tuple)):
        raise ValidationError("рівні трекера мають бути списком")
    start = fields.get("start")
    if start is None:
        start = fields["min"] if fields.get("min") is not None else 0
    current = value if value is not None else raw.get("value", start)
    return Tracker(
        id=tracker_id,
        name=fields.get("name"),
        kind=kind,
        value=current,
        min=fields.get("min"),
        max=fields.get("max"),
        start=start,
        levels=tuple(TrackerLevel.from_json(level) for level in levels),
        recharge=fields.get("recharge") or "never",
        recharge_to=fields.get("recharge_to") or "start",
        recharge_by=fields.get("recharge_by"),
        group=fields.get("group"),
        unit=fields.get("unit"),
        description=fields.get("description") or "",
        print=fields.get("print"),
        preset=raw.get("preset"),
    )


def _defaults(kind: Any) -> dict[str, Any]:  # noqa: ANN401
    """Межі за замовчуванням: характеристика — 1..30 з 10, решта — від нуля."""
    if kind == "score":
        return {"min": 1, "max": 30, "start": 10}
    if kind == "pips":
        return {"min": 0, "max": 3}
    if kind == "track":
        return {"min": 0, "max": 6}
    return {"min": 0, "max": None}
