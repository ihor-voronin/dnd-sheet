"""Ефекти записів на листі: короткий український рядок для кожного й джерело («від предмета «Плащ захисту»»).

Той самий рядок бачать лист, PDF і MCP (docs/effects.md). Тут лише слова: що діє й чому ні, вирішує
`characters/domain/services/effect_modifiers.py`.
"""

from __future__ import annotations

from typing import Any

from dndsheet.characters.api.serializers import homebrew_credit
from dndsheet.characters.domain.services.effect_modifiers import REASONS, ActiveGrant, key_value, source_category

ABILITY = {
    "str": "Сила",
    "dex": "Спритність",
    "con": "Статура",
    "int": "Інтелект",
    "wis": "Мудрість",
    "cha": "Харизма",
}
ABILITY_OF = {
    "str": "Сили",
    "dex": "Спритності",
    "con": "Статури",
    "int": "Інтелекту",
    "wis": "Мудрості",
    "cha": "Харизми",
}
SKILL = {
    "athletics": "Атлетика",
    "acrobatics": "Акробатика",
    "sleight_of_hand": "Спритність рук",
    "stealth": "Скритність",
    "arcana": "Магія",
    "history": "Історія",
    "investigation": "Розслідування",
    "nature": "Природа",
    "religion": "Релігія",
    "animal_handling": "Поводження з тваринами",
    "insight": "Проникливість",
    "medicine": "Медицина",
    "perception": "Спостережливість",
    "survival": "Виживання",
    "culture": "Культура",
    "engineering": "Інженерія",
    "deception": "Обман",
    "intimidation": "Залякування",
    "performance": "Виступ",
    "persuasion": "Переконання",
}
MOVEMENT = {"walk": "ходьба", "fly": "політ", "swim": "плавання", "climb": "лазіння", "burrow": "копання"}
SENSE = {
    "darkvision": "Темний зір",
    "blindsight": "Сліпе чуття",
    "tremorsense": "Відчуття вібрацій",
    "truesight": "Істинний зір",
}
SOURCE = {
    "item": "від предмета",
    "feat": "від риси",
    "background": "від передісторії",
    "species": "від виду",
    "class": "від класу",
    "subclass": "від підкласу",
    "optionalfeature": "від вміння класу",
}
DEFENSE = {"resistance": "Опір", "immunity": "Імунітет", "vulnerability": "Вразливість"}
SCALING = {"proficiency_bonus": "бонус майстерності", "level": "рівень"}
CONDITION = {  # як у content/glossary.uk.yml (стани PHB, Appendix A)
    "blinded": "осліплений",
    "charmed": "зачарований",
    "deafened": "оглухлий",
    "exhaustion": "виснаження",
    "frightened": "переляканий",
    "grappled": "схоплений",
    "incapacitated": "недієздатний",
    "invisible": "невидимий",
    "paralyzed": "паралізований",
    "petrified": "скамʼянілий",
    "poisoned": "отруєний",
    "prone": "збитий з ніг",
    "restrained": "стриманий",
    "stunned": "приголомшений",
    "unconscious": "непритомний",
}
MOVEMENT_NOUN = {"fly": "Політ", "swim": "Плавання", "climb": "Лазіння", "burrow": "Копання"}


def _signed(value: Any) -> str:  # noqa: ANN401
    if isinstance(value, int):
        return f"+{value}" if value >= 0 else str(value)
    if isinstance(value, str) and value.endswith("_mod"):
        return f"+ модифікатор {ABILITY_OF.get(value.removesuffix('_mod'), value)}"
    return f"+ {SCALING.get(str(value), str(value))}"


def _proficiency_name(category: str, key: str) -> str:
    """Ключ володіння українською: навичка, рятівний кидок, мова (thieves' cant → злодійський жаргон)."""
    from dndsheet.sheets.domain.labels import LANGUAGE_LABELS  # noqa: PLC0415 — підписи листа

    if category == "skill":
        return SKILL.get(key, key)
    if category == "save":
        return f"рятівні кидки {ABILITY_OF.get(key, key)}"
    if category == "language":
        return LANGUAGE_LABELS.get(key, (key, ""))[0]
    return key


def _target(target: str) -> str:
    head, _, key = target.partition(":")
    names = {
        "saving_throws": f"рятівних кидків {ABILITY_OF[key]}" if key in ABILITY_OF else "усіх рятівних кидків",
        "ability_checks": f"перевірок {ABILITY_OF[key]}" if key in ABILITY_OF else "усіх перевірок характеристик",
        "skill": SKILL.get(key, key),
        "initiative": "ініціативи",
        "passive": f"пасивної {SKILL.get(key, key)}",
        "attack": "кидків атаки",
        "damage": "урону",
        "spell_dc": "КС заклять",
        "hp_max": "максимуму хітів",
        "hp_per_level": "максимуму хітів за кожен рівень",
    }
    return names.get(head, target)


def describe(grant: Any) -> str:  # noqa: ANN401, C901, PLR0911 — Grant; перелік видів ефектів
    get = grant.get
    kind = grant.kind
    if kind == "ability":
        ability = ABILITY.get(str(get("ability")), "характеристика на вибір")
        if get("mode") == "set":
            return f"{ability} стає {get('value')}"
        if get("mode") == "max":
            return f"Максимум {ABILITY_OF.get(str(get('ability')), '')} — {get('value')}"
        return f"{ability} {_signed(get('value'))}"
    if kind == "armor_class":
        if get("mode") == "base":
            return f"КЗ {get('value')} + модифікатори"
        when = set(get("when") or ())
        tail = {
            frozenset({"unarmored", "no_shield"}): " без броні й щита",
            frozenset({"unarmored"}): " без броні",
            frozenset({"no_shield"}): " без щита",
        }.get(frozenset(when), "")
        return f"КЗ {_signed(get('value'))}{tail}"
    if kind == "speed":
        movement = MOVEMENT.get(str(get("movement")), str(get("movement")))
        if get("mode") == "equal_walk":
            return f"Швидкість ({movement}) дорівнює швидкості ходьби"
        if get("mode") == "set":
            return f"Швидкість ({movement}) {get('value')} фт"
        return f"Швидкість ({movement}) {_signed(get('value'))} фт"
    if kind == "sense":
        return f"{SENSE.get(str(get('sense')), str(get('sense')))} {get('range')} фт"
    if kind == "bonus":
        choose = get("choose")
        if isinstance(choose, dict) and isinstance(choose.get("from"), list):  # ще не обрано
            options = ", ".join(_target(str(option)) for option in choose["from"])
            return f"{_signed(get('value'))} на вибір до: {options}"
        return f"{_signed(get('value'))} до {_target(str(get('target') or ''))}"
    if kind == "advantage":
        on = str(get("on") or "")
        word = "Завада" if get("disadvantage") else "Перевага"
        against = f" ({get('against')})" if get("against") else ""
        return f"{word}: {_target(on) if ':' in on or on in ('initiative', 'saving_throws') else on}{against}"
    if kind == "defense":
        from dndsheet.characters.api.print_view import DAMAGE_TYPES  # noqa: PLC0415 — без циклу імпортів

        what = [
            *(DAMAGE_TYPES.get(str(value), str(value)) for value in get("damage") or ()),
            *(CONDITION.get(str(value), str(value)) for value in get("conditions") or ()),
        ]
        return f"{DEFENSE.get(str(get('mode')), '')}: {', '.join(what) or 'на вибір'}"
    if kind == "proficiency":
        # Своя мова запису ({"custom": …}) — українською назвою, як у списку володінь.
        category = str(get("category") or "")
        names = [_proficiency_name(category, key_value(key)) for key in get("keys") or ()]
        return f"Володіння: {', '.join(names) or 'на вибір'}"
    if kind == "spell":
        spell = get("spell") or {}
        return f"Закляття: {spell.get('name_en') or spell.get('homebrew') or 'на вибір'}"
    if kind in ("action", "feature"):
        return str(get("name") or "")
    if kind == "note":
        return str(get("text") or "")
    if kind == "spell_list":
        return "Розширює список заклять класу"
    return kind


def note_line(item: ActiveGrant) -> str:
    """Примітка ефекту на листі: що й від кого."""
    return f"{describe(item.grant)} — {source_line(item)}"


def source_line(item: ActiveGrant) -> str:
    """«від підкласу «The Hexblade»», «від виду «Hill Dwarf»»: хто дав ефект."""
    return f"{SOURCE.get(source_category(item.source), 'від')} «{item.label}»"


def effect_rows(effects: tuple[ActiveGrant, ...], credits: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Рядки ефектів для листа: що, від кого, чи діє (і чому ні), повнота, подяка за відкритий матеріал."""
    rows = []
    for item in effects:
        if not item.active and item.reason == REASONS["level"] and item.source.kind.value in ("class", "species"):
            continue  # вміння класу чи виду з вищого рівня: лист їх не показує, доки персонаж не доріс
        rows.append(
            {
                "id": item.grant.id,
                "kind": item.grant.kind,
                "text": describe(item.grant),
                "source": {
                    "kind": item.source.kind.value,
                    "key": item.source.key,
                    "label": item.label,
                    "line": source_line(item),
                },
                "homebrew": item.homebrew,
                "active": item.active,
                "reason": item.reason,
                "partial": item.coverage == "partial",
                "choice": dict(item.choice) if item.choice is not None else None,
                "credit": homebrew_credit((credits or {}).get(item.source.key)),
            }
        )
    return rows
