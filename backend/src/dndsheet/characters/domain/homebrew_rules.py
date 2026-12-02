"""Правила з homebrew усередині персонажа: обраний вид, підраса чи підклас з homebrew.voronin.app.

Гравець обирає запис каталогу homebrew певної версії (`hb:<id>@<n>`), і персонаж тримає його копію —
запис бібліотеки як є (`{id, category, version, compendium, mechanics, source?|based_on?}`). Тож лист
рахується без homebrew: правка автора чи видалений запис не змінюють уже створеного персонажа.

`HomebrewRules` — той самий `RulesSource`, що й довідник, але ключі `hb:…@n` бере з цих копій.
Підраса на батькові з homebrew посилається на нього як `hb:<id батька>@<parent_version>`, на виді
dnd — його ключем («halfling»), тож перевірки «підраса належить виду» лишаються спільними.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from dndsheet.characters.domain import starting_equipment
from dndsheet.characters.domain.ports import RulesSource
from dndsheet.compendium.domain import homebrew
from dndsheet.compendium.domain.effects import Effects
from dndsheet.shared.errors import ValidationError
from dndsheet.shared.rules import BackgroundMechanics, ClassMechanics, SpeciesMechanics

#: Що з homebrew персонаж тримає копією з правилами: вид, підклас і риса — з вибору у візарді й на підвищенні;
#: решта — те, що гравець додав кнопкою «+ Додати з homebrew» (діють лише ефекти, база й бонус предмета).
CATEGORIES = frozenset({"species", "subclass", "feat", "item", "background", "class", "optionalfeature", "spell"})
#: Категорії, чиї правила (вміння, числа виду) беремо лише з формату 2.
RULE_CATEGORIES = frozenset({"species", "subclass"})


@dataclass(frozen=True, slots=True)
class CopyEffects:
    """Ефекти копії в тій самій формі, що й рядок шару книг (`BookEffects`): для предметів, зарядів і атак."""

    id: str
    effects: Effects
    item_base: Mapping[str, Any] | None = None
    magic_bonus: int = 0


SPECIES_PARENT = "homebrew/species/"


def is_homebrew_key(key: str | None) -> bool:
    return bool(key) and homebrew.VERSION_KEY.match(str(key)) is not None


@dataclass(frozen=True, slots=True)
class HomebrewSnapshot:
    """Копія запису homebrew однієї версії, з якої персонаж бере правила."""

    key: str
    category: str
    name_en: str
    name_uk: str | None
    data: Mapping[str, Any]
    credit: homebrew.HomebrewCredit | None
    species: SpeciesMechanics | None = None
    background: BackgroundMechanics | None = None
    #: Запис бібліотеки як прийшов: його й зберігаємо, щоб читати новішим кодом.
    item: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_item(cls, item: Any) -> HomebrewSnapshot:  # noqa: ANN401 — довільний JSON
        """Перевірити запис бібліотеки homebrew; `ValidationError`, якщо з нього не взяти правил."""
        if not isinstance(item, Mapping):
            raise ValidationError("запис homebrew має бути обʼєктом")
        record = item.get("compendium")
        if not isinstance(record, Mapping):
            raise ValidationError("запис homebrew без compendium")
        problems = homebrew.check_record(record)
        if not homebrew.is_homebrew(record):
            problems.append("не homebrew-запис")
        if problems:
            raise ValidationError("запис homebrew не за контрактом: " + "; ".join(problems))
        category = str(item.get("category") or "")
        entry_id = str(item.get("id") or "")
        version = item.get("version")
        if category not in CATEGORIES:
            raise ValidationError(f"з homebrew правил категорії {category!r} не беремо")
        if record.get("id") != f"homebrew/{category}/{entry_id}" or record.get("category") != category:
            raise ValidationError(f"запис homebrew {entry_id!r}: id чи категорія не збігаються з compendium")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ValidationError(f"запис homebrew {entry_id!r}: версія має бути цілим ≥ 1")
        key = f"hb:{entry_id}@{version}"
        if not is_homebrew_key(key):
            raise ValidationError(f"запис homebrew {entry_id!r}: недійсний id")
        data = record.get("data") or {}
        block = data.get(homebrew.HOMEBREW) or {}
        # Риса, предмет, передісторія можуть мати лише data.effects, без розділу вмінь.
        if category in RULE_CATEGORIES and block.get("format") not in homebrew.FORMATS:
            raise ValidationError(f"{record.get('name_en')!r}: правила беремо лише із записів формату 2")
        try:
            credit = homebrew.library_credit(item)
        except ValueError as exc:
            raise ValidationError(f"{record.get('name_en')!r}: {exc}") from exc
        species = _species(key, item.get("mechanics"), data) if category == "species" else None
        background = _background(key, item.get("mechanics")) if category == "background" else None
        return cls(
            key=key,
            category=category,
            name_en=str(record.get("name_en") or entry_id),
            name_uk=str(record["name_uk"]) if record.get("name_uk") else None,
            data=copy.deepcopy(dict(data)),
            credit=credit,
            species=species,
            background=background,
            item=copy.deepcopy(dict(item)),
        )

    def to_item(self) -> dict[str, Any]:
        return copy.deepcopy(dict(self.item))

    @property
    def copy_effects(self) -> CopyEffects | None:
        """`data.effects` (+ база й бонус предмета) або None, якщо запис нічого не дає."""
        raw = self.data.get("effects")
        base = self.data.get("item_base")
        bonus = self.data.get("magic_bonus")
        if not isinstance(raw, Mapping) and not isinstance(base, Mapping):
            return None
        try:
            effects = Effects.from_json(raw) if isinstance(raw, Mapping) else Effects()
        except ValueError:
            return None  # копія пройшла контракт під час додавання; сюди хибне не доходить
        return CopyEffects(
            id=self.key,
            effects=effects,
            item_base=base if isinstance(base, Mapping) else None,
            magic_bonus=bonus if isinstance(bonus, int) and not isinstance(bonus, bool) else 0,
        )

    @property
    def parent_key(self) -> str | None:
        """Ключ батька підраси в персонажі: `hb:<id>@<parent_version>` або ключ виду dnd."""
        return self.species.subrace_of if self.species is not None else None


def _species(key: str, mechanics: Any, data: Mapping[str, Any]) -> SpeciesMechanics:  # noqa: ANN401
    if not isinstance(mechanics, Mapping):
        raise ValidationError(f"вид {key} без mechanics")
    try:
        parsed = SpeciesMechanics.from_index(key, mechanics)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError(f"вид {key}: mechanics не читаються ({exc})") from exc
    parent = parsed.subrace_of
    if parent and parent.startswith(SPECIES_PARENT):
        version = (data.get(homebrew.HOMEBREW) or {}).get("parent_version")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ValidationError(f"вид {key}: підраса на батькові з homebrew без parent_version")
        parent = f"hb:{parent.removeprefix(SPECIES_PARENT)}@{version}"
        if not is_homebrew_key(parent):
            raise ValidationError(f"вид {key}: недійсний батько {parsed.subrace_of!r}")
    elif parent:
        parent = parent.strip().casefold()
    return replace(parsed, subrace_of=parent or None)


def _background(key: str, mechanics: Any) -> BackgroundMechanics:  # noqa: ANN401
    """Механіка передісторії homebrew: форма origin-mechanics + starting_equipment (compendium-format.json)."""
    if not isinstance(mechanics, Mapping):
        raise ValidationError(f"передісторія {key} без mechanics")
    starting_equipment.parse(mechanics.get("starting_equipment"))
    try:
        return BackgroundMechanics.from_index(key, mechanics)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"передісторія {key}: mechanics не читаються ({exc})") from exc


def parse_snapshots(items: Iterable[Any] | None) -> tuple[HomebrewSnapshot, ...]:
    """Копії з персонажа; два записи з одним ключем — помилка."""
    snapshots = tuple(HomebrewSnapshot.from_item(item) for item in items or ())
    keys = [snapshot.key for snapshot in snapshots]
    if len(set(keys)) != len(keys):
        raise ValidationError("копія того самого запису homebrew двічі")
    return snapshots


def referenced(snapshots: Iterable[HomebrewSnapshot], keys: Iterable[str | None]) -> tuple[HomebrewSnapshot, ...]:
    """Лише ті копії, на які посилаються `keys`, разом із батьками підрас з homebrew."""
    by_key = {snapshot.key: snapshot for snapshot in snapshots}
    wanted: list[str] = []
    queue = [key for key in keys if key and key in by_key]
    while queue:
        key = queue.pop(0)
        if key in wanted:
            continue
        wanted.append(key)
        parent = by_key[key].parent_key
        if parent and parent in by_key:
            queue.append(parent)
    return tuple(snapshot for snapshot in by_key.values() if snapshot.key in wanted)


class HomebrewRules:
    """`RulesSource` довідника, у якому ключі `hb:<id>@<n>` читаються з копій у персонажі."""

    __slots__ = ("base", "snapshots")

    def __init__(self, base: RulesSource, snapshots: Iterable[HomebrewSnapshot]) -> None:
        self.base = base.base if isinstance(base, HomebrewRules) else base
        self.snapshots = {snapshot.key: snapshot for snapshot in snapshots}

    def snapshot(self, key: str | None) -> HomebrewSnapshot | None:
        return self.snapshots.get(key) if key else None

    def species_mechanics(self, key: str) -> SpeciesMechanics | None:
        if is_homebrew_key(key):
            found = self.snapshots.get(key)
            return found.species if found is not None else None
        return self.base.species_mechanics(key)

    def class_mechanics(self, key: str) -> ClassMechanics | None:
        return self.base.class_mechanics(key)

    def record_effects(self, entry_id: str | None) -> Any:  # noqa: ANN401 — CopyEffects | BookEffects | None
        """Ефекти запису: копії homebrew за ключем `hb:<id>@<n>`, книжкові — із шару довідника."""
        if is_homebrew_key(entry_id):
            found = self.snapshots.get(str(entry_id))
            return found.copy_effects if found is not None else None
        lookup = getattr(self.base, "record_effects", None)
        return lookup(entry_id) if lookup is not None else None

    def background_mechanics(self, key: str) -> BackgroundMechanics | None:
        if is_homebrew_key(key):
            found = self.snapshots.get(key)
            return found.background if found is not None else None
        return self.base.background_mechanics(key)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401 — решту знає довідник
        return getattr(self.base, name)


def with_snapshots(rules: RulesSource, snapshots: tuple[HomebrewSnapshot, ...]) -> RulesSource:
    """Правила персонажа: довідник плюс його копії з homebrew (або сам довідник, якщо копій нема)."""
    base = rules.base if isinstance(rules, HomebrewRules) else rules
    return HomebrewRules(base, snapshots) if snapshots else base
