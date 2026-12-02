"""Ефекти записів на листі: які діють зараз, від кого, і які числа з них виходять (docs/effects.md, фаза 1).

Джерела:

- предмети в інвентарі — книжкові за `entry_id` (шар `content/effects`, через `rules.record_effects`), за станом
  «при собі / споряджено / налаштовано»;
- риси й передісторія з книг — так само з шару;
- класи, підкласи, вид і підраса з книг — рядки шару саме цих записів (`_book_sources`): клас за індексом механік
  (`phb-2014/class/warlock`), підклас за своїм ключем-id, вид за назвою й книгою механік; ефект діє з рівня
  класу (клас, підклас) чи персонажа (вид), `level` ефекту — рівень самого вміння. Закодоване правило не має
  рядка в шарі (тест `test_effects_optional_features.py`);
- копії homebrew у персонажі — `features[].effects` виду й підраси (рівень персонажа) та підкласу (рівень класу).

Правила складання (contract/compendium-format.json → effects.rules): той самий запис двічі — ефект з тим самим id
діє раз; бонуси з різних джерел додаються; `set` — найбільше; бонус до характеристики не виводить її за `cap`
(типово 20, або стелю з `max`). Правила dnd, закодовані за назвами (Alert, Tough…), на ці записи не спрацьовують:
шар не має рядків для закодованих записів (тест).

Що ще лише текст на листі (наступні PR): база КЗ, швидкості крім ходьби, чуття, захисти, володіння, закляття,
дії, заряди, вибір гравця (`choose`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from dndsheet.characters.domain.proficiencies import GrantSource, SourceKind
from dndsheet.compendium.domain.effects import Effects, Grant
from dndsheet.shared.kernel import BOOK_SKILLS, SKILL_ABILITY, Ability, Skill, proficiency_bonus
from dndsheet.shared.rules import LANGUAGES

#: Типова умова предмета без власної: споряджено (книжкові рядки предметів завжди називають active).
DEFAULT_ITEM_CONDITION = "equipped"
REASONS = {
    "equipped": "діє, коли спорядите",
    "attuned": "діє, коли налаштуєте",
    "level": "діє з вищого рівня",
    "choose": "оберіть, до чого",
}


@dataclass(frozen=True, slots=True)
class ActiveGrant:
    """Ефект і його джерело: хто дав, підпис, рівень для зростання, чи діє (і чому ні)."""

    grant: Grant
    source: GrantSource
    #: Назва джерела для підпису («Cloak of Protection», «Грибовик»).
    label: str
    homebrew: bool
    level: int
    active: bool = True
    reason: str | None = None
    coverage: str = "full"
    #: Ефект із `choose`: ключ вибору, скільки обрати, з чого (None — вільне значення) і що обрано.
    choice: Mapping[str, Any] | None = None
    #: Сам ефект із `choose` до підстановки обраного (щоб перевірити новий вибір).
    original: Grant | None = None


#: Типи урону PHB — варіанти для `choose.from: "any"` в опорі чи імунітеті.
DAMAGE_TYPES = (
    "acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic",
    "piercing", "poison", "psychic", "radiant", "slashing", "thunder",
)  # fmt: skip


def choice_key(source_key: str, grant_id: str) -> str:
    """Ключ вибору гравця в персонажі: «<джерело>#<id ефекту>»."""
    return f"{source_key}#{grant_id}"


#: Найдовша своя мова, яку гравець може вписати («мова Порожнечі», «мова духа-покровителя»).
MAX_CUSTOM_VALUE = 60


def key_value(item: Any) -> str:  # noqa: ANN401 — ключ, {"name_en"} закляття чи {"custom"} мови
    """Значення варіанта: ключ як є, закляття — його `name_en`, своя мова — українська назва."""
    if isinstance(item, Mapping):
        custom = item.get("custom")
        if isinstance(custom, Mapping):
            return str(custom.get("name_uk") or custom.get("name_en") or "").strip()
        return str(item.get("name_en"))
    return str(item)


def choice_free(grant: Grant) -> bool:
    """Мову «будь-яку» гравець може вписати й свою (пункт «Інша мова…»), крім списку."""
    choose = grant.get("choose")
    return (
        isinstance(choose, Mapping)
        and choose.get("from") == "any"
        and grant.kind == "proficiency"
        and grant.get("category") == "language"
    )


def choice_options(grant: Grant) -> list[str] | None:
    """З чого обирати для ефекту з `choose`; None — вільне значення (будь-який інструмент, закляття)."""
    choose = grant.get("choose")
    if not isinstance(choose, Mapping):
        return None
    source = choose.get("from")
    if isinstance(source, list):
        return [key_value(item) for item in source]
    if grant.kind == "ability" or (grant.kind == "proficiency" and grant.get("category") == "save"):
        return [ability.value for ability in Ability]
    if grant.kind == "proficiency" and grant.get("category") == "skill":
        return [skill.value for skill in BOOK_SKILLS]  # Культуру, Інженерію — лише явним from
    if grant.kind == "proficiency" and grant.get("category") == "language":
        return list(LANGUAGES)  # будь-яка — стандартні й екзотичні (PHB, p. 123), без таємних
    if grant.kind == "defense":
        return list(DAMAGE_TYPES)
    return None


def choice_valid(grant: Grant, values: tuple[str, ...]) -> bool:
    choose = grant.get("choose") or {}
    options = choice_options(grant)
    if len(values) != choose.get("count"):
        return False
    if choice_free(grant):  # зі списку або своя мова
        return all(0 < len(value.strip()) <= MAX_CUSTOM_VALUE for value in values)
    return options is None or all(value in options for value in values)


def resolve_choice(grant: Grant, values: tuple[str, ...]) -> tuple[Grant, ...]:
    """Ефект із `choose` і вибір гравця → звичайні ефекти (обране стає на місце ключа: ability / keys / damage / spell)."""
    params = {key: value for key, value in grant.params.items() if key != "choose"}

    def one(grant_id: str, extra: Mapping[str, Any]) -> Grant:
        return replace(grant, id=grant_id, params={**params, **extra})

    if grant.kind == "proficiency":
        return (one(grant.id, {"keys": list(values)}),)
    if grant.kind == "defense":
        return (one(grant.id, {"damage": list(values)}),)
    if grant.kind == "bonus":  # обрана ціль: «passive:perception»
        return tuple(
            one(grant.id if len(values) == 1 else f"{grant.id}:{value}", {"target": value}) for value in values
        )
    key = "ability" if grant.kind == "ability" else "spell"
    return tuple(
        one(
            grant.id if len(values) == 1 else f"{grant.id}:{value}",
            {key: value if key == "ability" else {"name_en": value}},
        )
        for value in values
    )


def _record_effects(character: Any, entry_id: str | None) -> Any:  # noqa: ANN401 — BookEffects | None
    lookup = getattr(character.rules, "record_effects", None)
    return lookup(entry_id) if lookup is not None and entry_id else None


def _item_state(item: Any, condition: str) -> str | None:  # noqa: ANN401
    """Чому ефект предмета зараз не діє (None — діє)."""
    if condition == "attuned" and not item.attuned:
        return "attuned"
    if condition in ("equipped", "attuned") and not item.equipped and not item.attuned:
        return "equipped"
    return None


def collect(character: Any) -> tuple[ActiveGrant, ...]:  # noqa: ANN401 — Character, без циклу імпортів
    """Усі ефекти персонажа з джерелами, чинні й ні (лист показує нечинні сірими з причиною)."""
    total_level = max(1, character.total_level)
    found: list[ActiveGrant] = []
    seen: set[tuple[str, str]] = set()

    choices = getattr(character, "effect_choices", None) or {}
    coverage = ["full"]  # повнота блоку, що зараз додається
    original_of: list[Grant | None] = [None]  # ефект із choose, що зараз розгортається

    def add(effects: Effects, source: GrantSource, label: str, *, homebrew: bool, level: int, state=None) -> None:  # noqa: ANN001
        coverage[0] = effects.coverage
        for original in effects.grants:
            original_of[0] = original if isinstance(original.get("choose"), Mapping) else None
            if isinstance(original.get("choose"), Mapping):
                key = choice_key(source.key, original.id)
                chosen = tuple(choices.get(key, ()))
                choice = {
                    "key": key,
                    "count": original.get("choose", {}).get("count"),
                    "options": choice_options(original),
                    "chosen": list(chosen),
                    **({"custom": True} if choice_free(original) else {}),
                }
                if chosen and choice_valid(original, chosen):
                    for grant in resolve_choice(original, chosen):
                        _one(grant, source, label, homebrew, level, state, choice)
                    continue
                _one(original, source, label, homebrew, level, state, choice)
                continue
            _one(original, source, label, homebrew, level, state, None)

    def _one(grant: Grant, source: GrantSource, label: str, homebrew: bool, level: int, state, choice) -> None:  # noqa: ANN001, FBT001
        if (source.key, grant.id) in seen:
            return  # той самий запис двічі — ефект діє раз
        reason = state(grant) if state is not None else None
        if reason is None and not grant.at_level(level):
            reason = "level"
        if reason is None and "choose" in grant.params:
            reason = "choose"
        if reason is None:
            seen.add((source.key, grant.id))
        found.append(
            ActiveGrant(
                grant=grant,
                source=source,
                label=label,
                homebrew=homebrew,
                level=level,
                active=reason is None,
                reason=REASONS.get(reason) if reason else None,
                coverage=coverage[0],
                choice=choice,
                original=original_of[0],
            )
        )

    for item in character.inventory.items:
        if item.quantity <= 0:
            continue
        # Книжковий — за entry_id із шару; доданий з homebrew — з копії в персонажі (`hb:<id>@<n>`).
        book = _record_effects(character, item.homebrew or item.entry_id)
        if book is None:
            continue
        effects = book.effects
        add(
            effects,
            GrantSource.of(SourceKind.ITEM, book.id),
            item.name_en,
            homebrew=bool(item.homebrew),
            level=total_level,
            state=lambda grant, item=item, effects=effects: _item_state(
                item, effects.condition(grant, DEFAULT_ITEM_CONDITION)
            ),
        )
    for feat in character.feats:
        book = _record_effects(character, feat if "/" in feat else f"feat/{feat}")
        if book is not None:
            add(
                book.effects, GrantSource.of(SourceKind.FEAT, book.id), _title(feat), homebrew=False, level=total_level
            )
    # Вибори класу (бойові стилі, виклики, маневри…) — назви; рядок шару шукаємо як optionalfeature/<slug назви>.
    for values in (getattr(character, "active_class_choices", None) or {}).values():
        for value in values:
            book = _record_effects(character, f"optionalfeature/{_slug(value)}")
            if book is not None:
                add(book.effects, GrantSource.of(SourceKind.CLASS, book.id), value, homebrew=False, level=total_level)
    if character.background_key:
        book = _record_effects(character, f"background/{character.background_key}")
        if book is not None:
            add(
                book.effects,
                GrantSource.of(SourceKind.BACKGROUND, book.id),
                _title(character.background_key),
                homebrew=False,
                level=total_level,
            )
    # Класи, підкласи, вид і підраса з книг — рядки шару саме цих записів (рівень класу / рівень персонажа).
    for entry_id, kind, label, level in _book_sources(character, total_level):
        book = _exact_record(character, entry_id)
        if book is not None:
            add(book.effects, GrantSource.of(kind, book.id), label, homebrew=False, level=level)
    for snapshot, kind, level in _homebrew_sources(character, total_level):
        top = snapshot.data.get("effects")
        if isinstance(top, Mapping):  # риса: ефекти всього запису (data.effects)
            try:
                add(
                    Effects.from_json(top),
                    GrantSource.of(kind, snapshot.key),
                    snapshot.name_uk or snapshot.name_en,
                    homebrew=True,
                    level=level,
                )
            except ValueError:
                pass  # копію перевірено під час вибору
        for feature in (snapshot.data.get("homebrew") or {}).get("features") or ():
            raw = feature.get("effects") if isinstance(feature, Mapping) else None
            if not isinstance(raw, Mapping):
                continue
            try:
                effects = Effects.from_json(raw)
            except ValueError:
                continue  # копію перевірено під час вибору; сюди хибне не доходить
            feature_level = feature.get("level") if isinstance(feature.get("level"), int) else 1
            label = snapshot.name_uk or snapshot.name_en
            if level < feature_level:
                add(
                    effects,
                    GrantSource.of(kind, snapshot.key),
                    label,
                    homebrew=True,
                    level=level,
                    state=lambda _g: "level",
                )
            else:
                add(effects, GrantSource.of(kind, snapshot.key), label, homebrew=True, level=level)
    return tuple(found)


#: Звідки ефекти копії, доданої як уміння: для підпису й складання.
COPY_KINDS = {
    "class": SourceKind.CLASS,
    "optionalfeature": SourceKind.CLASS,
    "background": SourceKind.BACKGROUND,
    "species": SourceKind.SPECIES,
    "feat": SourceKind.FEAT,
}


def _homebrew_sources(character: Any, total_level: int) -> Iterable[tuple[Any, SourceKind, int]]:  # noqa: ANN401
    """Копії homebrew, що діють: вид, підраса й передісторія — з рівнем персонажа, підклас — з рівнем свого класу."""
    snapshots = {snapshot.key: snapshot for snapshot in getattr(character, "homebrew_rules", ())}
    for key in (character.species_key, character.subspecies_key):
        if key in snapshots:
            yield snapshots[key], SourceKind.SPECIES, total_level
    background_key = getattr(character, "background_key", None)
    if background_key in snapshots:
        yield snapshots[background_key], SourceKind.BACKGROUND, total_level
    for entry in character.classes:
        if entry.subclass_key in snapshots:
            yield snapshots[entry.subclass_key], SourceKind.CLASS, max(1, entry.level)
    for key in getattr(character, "feats", ()):
        if key in snapshots:
            yield snapshots[key], SourceKind.FEAT, total_level
    # Додане кнопкою «+ Додати з homebrew» як уміння (клас, передісторія, риса, опційне вміння) — рівень персонажа.
    done = {character.species_key, character.subspecies_key, background_key}
    done |= {entry.subclass_key for entry in character.classes}
    done |= set(getattr(character, "feats", ()))
    for feature in getattr(character, "custom_features", ()):
        key = feature.homebrew
        if key in snapshots and key not in done:
            done.add(key)
            yield snapshots[key], COPY_KINDS.get(snapshots[key].category, SourceKind.FEAT), total_level


#: Книги індексу механік (коди 5e.tools у `source_id`) → теки довідника: з них id записів класу й виду.
MECHANICS_BOOKS = {
    "PHB": "phb-2014", "DMG": "dmg-2014", "XGE": "xgte", "TCE": "tcoe", "SCAG": "scag", "VGM": "vgtm",
    "MPMM": "motm", "MTF": "mtof", "ERLW": "erftlw", "EGW": "egtw", "GGR": "ggtr", "MOT": "moot",
    "VRGR": "vrgtr", "FTD": "ftod", "SCC": "sacoc", "TTP": "ttp", "AI": "ai", "AWM": "awm", "OGA": "oga",
    "DSotDQ": "sotdq", "LR": "lr", "WBtW": "twbtw", "AAG": "sais", "AIS": "sais",
}  # fmt: skip
#: Ключі видів, чий хвіст id у довіднику інший («drow elf» — `phb-2014/species/dark-elf-drow`).
SPECIES_SLUGS = {
    "drow elf": "dark-elf-drow",
    "dragonborn (chromatic)": "chromatic-dragonborn",
    "dragonborn (gem)": "gem-dragonborn",
    "dragonborn (metallic)": "metallic-dragonborn",
}


def source_category(source: GrantSource) -> str:
    """Що за запис дав ефект — для підпису «від класу / підкласу / виду…».

    Книжковий запис — його категорія в довіднику (`class`, `subclass`, `optionalfeature`, `species`…); копія
    homebrew класу — `subclass` (так її підписували й досі), інша копія — вид джерела.
    """
    parts = source.key.split("/")
    if len(parts) == 3 and not source.key.startswith("hb:"):
        return parts[1]
    return "subclass" if source.kind is SourceKind.CLASS else source.kind.value


def _exact_record(character: Any, entry_id: str) -> Any:  # noqa: ANN401 — BookEffects | None
    """Рядок шару саме цього запису: клас TCoE (опційні вміння) не підміняє клас PHB за слагом."""
    book = _record_effects(character, entry_id)
    return book if book is not None and str(book.id).casefold() == entry_id.casefold() else None


def _mechanics(character: Any, method: str, key: str) -> Any:  # noqa: ANN401
    lookup = getattr(getattr(character, "rules", None), method, None)
    try:
        return lookup(key) if lookup is not None and key else None
    except Exception:  # noqa: BLE001 — немає механік: запису шару не шукаємо
        return None


def _book(mechanics: Any) -> str | None:  # noqa: ANN401
    return MECHANICS_BOOKS.get(str(getattr(mechanics, "source_id", "") or ""))


def species_record_ids(character: Any, key: str | None) -> tuple[str, ...]:  # noqa: ANN401
    """Кандидати id запису довідника для ключа виду чи підраси («lightfoot halfling» → `phb-2014/species/lightfoot`)."""
    name = (key or "").strip().casefold()
    if not name or name.startswith("hb:"):
        return ()
    mechanics = _mechanics(character, "species_mechanics", name)
    book = _book(mechanics)
    if book is None:
        return ()
    slugs = [SPECIES_SLUGS.get(name), _slug(name)]
    parent = (getattr(mechanics, "subrace_of", None) or "").strip().casefold()
    if parent and name.endswith(f" {parent}"):
        slugs.append(_slug(name.removesuffix(f" {parent}")))  # PHB пише підрасу без виду: «Lightfoot», «Stout»
    return tuple(dict.fromkeys(f"{book}/species/{slug}" for slug in slugs if slug))


def _species_keys(character: Any) -> tuple[str | None, ...]:  # noqa: ANN401
    """Вид і підраса, рядки яких діють. Підраса з іншої книги (тифлінги MTF, драконороджені EGW, мітки ERLW)
    замінює частину рис виду, тож рядок батька з книги виду не діє: краще без ефекту, ніж із чужим."""
    species = getattr(character, "species_key", None)
    subspecies = getattr(character, "subspecies_key", None)
    if not species or not subspecies or str(species).startswith("hb:") or str(subspecies).startswith("hb:"):
        return (species, subspecies)
    parent_book = _book(_mechanics(character, "species_mechanics", str(species).strip().casefold()))
    own_book = _book(_mechanics(character, "species_mechanics", str(subspecies).strip().casefold()))
    if parent_book and own_book and parent_book != own_book:
        return (subspecies,)
    return (species, subspecies)


def _book_sources(character: Any, total_level: int) -> Iterable[tuple[str, SourceKind, str, int]]:  # noqa: ANN401
    """Книжкові записи класів, підкласів, виду й підраси: (id, вид джерела, підпис, рівень для ефектів).

    Клас і підклас — з рівнем свого класу (мультиклас: кожен окремо), вид і підраса — з рівнем персонажа.
    Копії homebrew (`hb:`) читає `_homebrew_sources`; тут їх немає.
    """
    snapshots = {snapshot.key for snapshot in getattr(character, "homebrew_rules", ())}
    for entry in getattr(character, "classes", ()):
        class_key = getattr(entry, "class_key", None)
        level = max(1, getattr(entry, "level", 1) or 1)
        mechanics = _mechanics(character, "class_mechanics", class_key or "")
        book = _book(mechanics)
        if book is not None and class_key:
            label = getattr(mechanics, "name_en", None) or _title(class_key)
            yield f"{book}/class/{_slug(class_key)}", SourceKind.CLASS, label, level
        subclass = (getattr(entry, "subclass_key", None) or "").strip().casefold()
        if subclass.count("/") == 2 and not subclass.startswith("hb:") and subclass not in snapshots:
            yield subclass, SourceKind.CLASS, _title(subclass), level
    seen: set[str] = set()
    for key in _species_keys(character):
        if not key or key in snapshots:
            continue
        for candidate in species_record_ids(character, key):
            if candidate not in seen and _exact_record(character, candidate) is not None:
                seen.add(candidate)
                mechanics = _mechanics(character, "species_mechanics", key)
                yield candidate, SourceKind.SPECIES, getattr(mechanics, "name_en", None) or _title(key), total_level
                break


def _slug(name: str) -> str:
    """«Devil's Sight» → «devil-s-sight», як хвости id корпусу."""
    return "-".join(part for part in "".join(ch if ch.isalnum() else " " for ch in name.casefold()).split())


def _title(key: str) -> str:
    return key.rsplit("/", 1)[-1].replace("-", " ").title()


# ---------------------------------------------------------------------------
# числа
# ---------------------------------------------------------------------------


def scaled(value: Any, character: Any, level: int) -> int:  # noqa: ANN401 — число або «proficiency_bonus»…
    """Значення, що росте: число, бонус майстерності, рівень, модифікатор характеристики."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if value == "proficiency_bonus":
        return proficiency_bonus(max(1, character.total_level))
    if value == "level":
        return level
    if isinstance(value, str) and value.endswith("_mod"):
        try:
            ability = Ability(value.removesuffix("_mod"))
        except ValueError:
            return 0
        return (character.ability_total(ability) - 10) // 2
    return 0


def numbers(character: Any, grants: Iterable[ActiveGrant]) -> list[tuple[str, int, str | None, ActiveGrant]]:  # noqa: ANN401, C901
    """(вид модифікатора, значення, ключ, ефект) для обчислювача — лише безумовні числа з чинних ефектів.

    Види — значення `ModifierKind` (рядки, щоб не тягти сюди резолвер): ability, ability_set, armor_class, speed,
    saving_throw, skill, initiative, passive, max_hit_points.
    """
    out: list[tuple[str, int, str | None, ActiveGrant]] = []
    active = [item for item in grants if item.active]
    ceilings: dict[str, int] = {}
    for item in active:
        grant = item.grant
        if grant.kind == "ability" and grant.get("mode") == "max" and grant.get("ability"):
            ability = str(grant.get("ability"))
            ceilings[ability] = max(ceilings.get(ability, 20), int(grant.get("value") or 20))
    added: dict[str, int] = {}
    armor = character.inventory.worn_armor
    shield = character.inventory.worn_shield
    for item in active:
        grant = item.grant
        kind = grant.kind
        if kind == "ability" and grant.get("ability"):
            ability = str(grant.get("ability"))
            mode, value = grant.get("mode"), int(grant.get("value") or 0)
            if mode == "bonus":
                cap = int(grant.get("cap") or ceilings.get(ability, 20))
                current = character.ability_total(Ability(ability)) + added.get(ability, 0)
                room = max(0, min(value, cap - current)) if value > 0 else value
                if room:
                    added[ability] = added.get(ability, 0) + room
                    out.append(("ability", room, ability, item))
            elif mode == "set":
                out.append(("ability_set", value, ability, item))
        elif kind == "armor_class" and grant.get("mode") == "bonus":
            when = set(grant.get("when") or ())
            if ("unarmored" in when and armor is not None) or ("no_shield" in when and shield is not None):
                continue
            out.append(("armor_class", int(grant.get("value") or 0), None, item))
        elif kind == "speed" and grant.get("movement") == "walk" and grant.get("mode") == "bonus":
            out.append(("speed", int(grant.get("value") or 0), None, item))
        elif kind == "bonus":
            value = scaled(grant.get("value"), character, item.level)
            out.extend(_bonus(str(grant.get("target") or ""), value, character, item))
    return [entry for entry in out if entry[1]]


def _bonus(
    target: str, value: int, character: Any, item: ActiveGrant
) -> list[tuple[str, int, str | None, ActiveGrant]]:  # noqa: ANN401
    head, _, key = target.partition(":")
    if head == "saving_throws":
        return [("saving_throw", value, key or None, item)]
    if head == "ability_checks":
        skills = [skill for skill in Skill if not key or SKILL_ABILITY[skill].value == key]
        rows = [("skill", value, skill.value, item) for skill in skills]
        if not key or key == Ability.DEX.value:
            rows.append(("initiative", value, None, item))  # ініціатива — перевірка Спритності
        return rows
    if head == "skill":
        return [("skill", value, key, item)]
    if head == "initiative":
        return [("initiative", value, None, item)]
    if head == "passive":
        return [("passive", value, key, item)]
    if head == "hp_max":
        return [("max_hit_points", value, None, item)]
    if head == "hp_per_level":
        return [("max_hit_points", value * max(1, character.total_level), None, item)]
    return []  # spell_dc, attack, damage — з закляттями й атаками (фаза 2)


# ---------------------------------------------------------------------------
# володіння, чуття, швидкості, захисти, примітки, база КЗ
# ---------------------------------------------------------------------------

#: Категорія ефекту `proficiency` → вид володіння dnd (рядки, щоб не тягти сюди перелік).
PROFICIENCY_KINDS = {
    "skill": "skill",
    "save": "saving_throw",
    "armor": "armor",
    "weapon": "weapon",
    "tool": "tool",
    "language": "language",
}
#: Де на листі примітка: КЗ — біля КЗ; кидки, атаки, закляття — у примітках кидків; решта — біля чуттів.
NOTE_PLACES = {
    "armor_class": "armor_class",
    "saving_throws": "rolls",
    "skills": "rolls",
    "attacks": "rolls",
    "spells": "rolls",
    "speed": "senses",
    "senses": "senses",
    "defenses": "senses",
}


def proficiencies(character: Any) -> list[Any]:  # noqa: ANN401 — Character → [Proficiency]
    """Володіння з чинних ефектів (і компетентність — теж володіння), з джерелом-записом."""
    from dndsheet.characters.domain.proficiencies import Proficiency, ProficiencyKind  # noqa: PLC0415

    items = []
    for entry in collect(character):
        grant = entry.grant
        if not entry.active or grant.kind != "proficiency" or grant.get("degree") == "half":
            continue
        kind = PROFICIENCY_KINDS.get(str(grant.get("category")))
        for key in grant.get("keys") or ():
            value = key_value(key)  # своя мова запису — українською назвою
            if kind and value.strip():
                items.append(Proficiency(kind=ProficiencyKind(kind), value=value, source=entry.source))
    return items


@dataclass(frozen=True, slots=True)
class ArmorBase:
    """«КЗ 13 + Спр» з ефекту: змагається з бронею й іншими способами, береться найкраще."""

    value: int
    add: tuple[str, ...]
    max_dex: int | None
    when: frozenset[str]
    label: str


@dataclass(frozen=True, slots=True)
class Extras:
    """Що ефекти дають листу, крім доданків-модифікаторів."""

    senses_set: dict[str, int]
    senses_bonus: dict[str, int]
    speeds_set: dict[str, int]
    speeds_bonus: dict[str, int]
    speeds_equal_walk: frozenset[str]
    resistances: tuple[str, ...]
    immunities: tuple[str, ...]
    vulnerabilities: tuple[str, ...]
    condition_immunities: tuple[str, ...]
    expertise: frozenset[str]
    half_skills: frozenset[str]
    armor_bases: tuple[ArmorBase, ...]
    #: (місце на листі, ефект) — слова додає шар api (`effects_text`).
    notes: tuple[tuple[str, ActiveGrant], ...]


def extras(grants: Iterable[ActiveGrant]) -> Extras:  # noqa: C901 — перелік видів ефектів
    senses_set: dict[str, int] = {}
    senses_bonus: dict[str, int] = {}
    speeds_set: dict[str, int] = {}
    speeds_bonus: dict[str, int] = {}
    equal_walk: set[str] = set()
    defenses: dict[str, list[str]] = {"resistance": [], "immunity": [], "vulnerability": [], "conditions": []}
    expertise: set[str] = set()
    half: set[str] = set()
    bases: list[ArmorBase] = []
    notes: list[tuple[str, ActiveGrant]] = []
    for item in grants:
        if not item.active:
            continue
        grant = item.grant
        kind = grant.kind
        if kind == "sense":
            sense, value = str(grant.get("sense")), int(grant.get("range") or 0)
            if grant.get("mode") == "bonus":
                senses_bonus[sense] = senses_bonus.get(sense, 0) + value
            else:
                senses_set[sense] = max(senses_set.get(sense, 0), value)
        elif kind == "speed":
            movement, mode, value = str(grant.get("movement")), grant.get("mode"), int(grant.get("value") or 0)
            if mode == "equal_walk":
                equal_walk.add(movement)
            elif mode == "set":
                speeds_set[movement] = max(speeds_set.get(movement, 0), value)
            elif movement != "walk":  # бонус ходьби — модифікатор SPEED
                speeds_bonus[movement] = speeds_bonus.get(movement, 0) + value
        elif kind == "defense":
            mode = str(grant.get("mode"))
            for damage in grant.get("damage") or ():
                if damage not in defenses[mode]:
                    defenses[mode].append(str(damage))
            for condition in grant.get("conditions") or ():
                if condition not in defenses["conditions"]:
                    defenses["conditions"].append(str(condition))
        elif kind == "proficiency" and grant.get("category") == "skill":
            keys = {str(key) for key in grant.get("keys") or ()}
            if grant.get("degree") == "expertise":
                expertise |= keys
            elif grant.get("degree") == "half":
                half |= keys
        elif kind == "armor_class" and grant.get("mode") == "base":
            bases.append(
                ArmorBase(
                    value=int(grant.get("value") or 10),
                    add=tuple(str(a) for a in grant.get("add") or ()),
                    max_dex=grant.get("max_dex") if isinstance(grant.get("max_dex"), int) else None,
                    when=frozenset(str(w) for w in grant.get("when") or ()),
                    label=item.label,
                )
            )
        elif kind == "note":
            notes.append((NOTE_PLACES.get(str(grant.get("place")), "rolls"), item))
        elif kind == "advantage":
            notes.append(("rolls", item))
    return Extras(
        senses_set=senses_set,
        senses_bonus=senses_bonus,
        speeds_set=speeds_set,
        speeds_bonus=speeds_bonus,
        speeds_equal_walk=frozenset(equal_walk),
        resistances=tuple(defenses["resistance"]),
        immunities=tuple(defenses["immunity"]),
        vulnerabilities=tuple(defenses["vulnerability"]),
        condition_immunities=tuple(defenses["conditions"]),
        expertise=frozenset(expertise),
        half_skills=frozenset(half),
        armor_bases=tuple(bases),
        notes=tuple(notes),
    )
