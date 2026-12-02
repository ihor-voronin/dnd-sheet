"""Правила класів, підкласів і видів, які dnd уже рахує кодом: рядок шару ефектів їх не повторює (docs/effects.md).

Рядок шару для класу, підкласу чи виду називає вміння в id кожного ефекту: id починається з ключа вміння
(`feature_key`: слаг назви без дужок, до 24 знаків), далі — за бажанням `-щось` («danger-sense», «oath-spells-3»).
Так перевірка (`scripts/effects_markup.py check`) і тест (`test_effects_optional_features.py`) знають, яке вміння
описує ефект, і відмовляють ефекту закодованого вміння. Закодоване правило переходить у шар лише разом із
видаленням коду (docs/effects.md, «No double counting»).

Вид має ще й перевірку за змістом (`species_clashes`): числа з індексу механік (характеристики, швидкість ходьби,
темний зір, опори, володіння, мови, заговори й закляття виду) лист уже рахує, хоч би як звалося вміння.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MECHANICS = ROOT / "content" / "index"

#: Довжина ключа вміння в id ефекту (id — до 32 знаків, лишається місце на «-хвіст»).
KEY_LENGTH = 24


def slug(name: str) -> str:
    return "-".join("".join(ch if ch.isalnum() else " " for ch in name.casefold()).split())


def feature_key(name: str) -> str:
    """«Channel Divinity: Charm Animals and Plants» → «channel-divinity-charm-an»; дужки («(d10)») відкидаються."""
    return slug(re.sub(r"\s*\([^)]*\)", "", name))[:KEY_LENGTH].rstrip("-")


def feature_of(grant_id: str, keys: Iterable[str]) -> str | None:
    """Ключ уміння, яке називає id ефекту (найдовший збіг), або None."""
    found = [key for key in keys if key and (grant_id == key or grant_id.startswith(f"{key}-"))]
    return max(found, key=len) if found else None


# ---------------------------------------------------------------------------
# закодовані вміння: запис (категорія/слаг, без книги) → ключі вмінь
# ---------------------------------------------------------------------------

#: Вміння будь-якого класу й підкласу, які лист рахує сам (хіти, володіння, ASI, чарування, додаткова атака —
#: serializers `attacks_per_action`, бойовий стиль і експертиза — вибори, Канал божественності жреця й паладина —
#: лічильник feature_resources; його варіанти — окремі вміння, їх можна розмічати).
CLASS_COMMON = frozenset(
    {
        "hit-points", "proficiencies", "equipment", "ability-score-improvement", "spellcasting", "pact-magic",
        "extra-attack", "fighting-style", "expertise", "quick-build", "channel-divinity",
    }
)  # fmt: skip

#: Клас → уміння, які код уже рахує (modifier_resolver, derived_stats, feature_resources, attacks, shared/rules).
CLASSES: Mapping[str, frozenset[str]] = {
    "barbarian": frozenset(
        {"rage", "unarmored-defense", "danger-sense", "fast-movement", "feral-instinct", "brutal-critical",
         "primal-champion", "primal-path"}
    ),
    "bard": frozenset(
        {"bardic-inspiration", "jack-of-all-trades", "magical-secrets", "font-of-inspiration", "bard-college"}
    ),
    "cleric": frozenset({"channel-divinity", "divine-intervention", "divine-domain"}),
    "druid": frozenset({"wild-shape", "druid-circle"}),
    "fighter": frozenset({"second-wind", "action-surge", "indomitable", "martial-archetype"}),
    "monk": frozenset(
        {"unarmored-defense", "martial-arts", "ki", "unarmored-movement", "stillness-of-mind", "purity-of-body",
         "diamond-soul", "monastic-tradition"}
    ),
    "paladin": frozenset(
        {"divine-sense", "lay-on-hands", "divine-smite", "divine-health", "aura-of-protection",
         "improved-divine-smite", "cleansing-touch", "sacred-oath"}
    ),
    "ranger": frozenset({"favored-enemy", "natural-explorer", "feral-senses", "ranger-archetype"}),
    "rogue": frozenset(
        {"sneak-attack", "reliable-talent", "blindsense", "slippery-mind", "stroke-of-luck", "roguish-archetype"}
    ),
    "sorcerer": frozenset({"font-of-magic", "metamagic", "sorcerous-origin"}),
    "warlock": frozenset(
        {"eldritch-invocations", "pact-boon", "mystic-arcanum", "eldritch-master", "otherworldly-patron"}
    ),
    "wizard": frozenset({"arcane-recovery", "spell-mastery", "signature-spells", "arcane-tradition"}),
    "artificer": frozenset(
        {"flash-of-genius", "soul-of-artifice", "infuse-item", "artificer-specialist", "magic-item-adept",
         "magic-item-savant", "magic-item-master"}
    ),
}  # fmt: skip

#: Підклас (слаг id) → уміння, які код уже рахує або які є вибором гравця (дію обраного варіанта шар не опише).
SUBCLASSES: Mapping[str, frozenset[str]] = {
    # PHB
    "arcane-trickster": frozenset({"spellcasting"}),
    "assassin": frozenset({"bonus-proficiencies"}),
    "battle-master": frozenset(
        {"combat-superiority", "maneuvers", "maneuver-options", "additional-maneuvers", "additional-superiority-die"}
    ),
    "champion": frozenset({"improved-critical", "remarkable-athlete", "additional-fighting-style", "superior-critical"}),
    "circle-of-the-land": frozenset({"natural-recovery"}),
    "college-of-lore": frozenset({"bonus-proficiencies", "additional-magical-secrets"}),
    "college-of-valor": frozenset({"bonus-proficiencies"}),
    "draconic-bloodline": frozenset({"draconic-resilience", "dragon-ancestor", "elemental-affinity"}),
    "eldritch-knight": frozenset({"spellcasting"}),
    "hunter": frozenset(
        {"hunter-s-prey", "colossus-slayer", "giant-killer", "horde-breaker", "defensive-tactics", "escape-the-horde",
         "multiattack-defense", "steel-will", "multiattack", "volley", "whirlwind-attack", "superior-hunter-s-defense",
         "evasion", "stand-against-the-tide", "uncanny-dodge"}
    ),
    "knowledge-domain": frozenset({"blessings-of-knowledge"}),
    "life-domain": frozenset({"bonus-proficiency"}),
    "nature-domain": frozenset({"acolyte-of-nature", "bonus-proficiency"}),
    "tempest-domain": frozenset({"bonus-proficiencies"}),
    "war-domain": frozenset({"bonus-proficiencies", "war-priest"}),
    "path-of-the-totem-warrior": frozenset(
        {"totem-spirit", "bear", "eagle", "elk", "tiger", "wolf", "aspect-of-the-beast", "totemic-attunement"}
    ),
    "the-fiend": frozenset({"dark-one-s-own-luck"}),
    "way-of-the-four-elements": frozenset(
        {"disciple-of-the-elements", "elemental-disciplines", "extra-elemental-discipline"}
    ),
    "way-of-the-open-hand": frozenset({"wholeness-of-body"}),
    # XGtE
    "arcane-archer": frozenset({"arcane-shot", "arcane-shot-options", "additional-arcane-shot-option"}),
    "college-of-swords": frozenset({"bonus-proficiencies", "fighting-style"}),
    "divine-soul": frozenset({"divine-magic"}),
    "forge-domain": frozenset({"bonus-proficiency"}),
    "path-of-the-storm-herald": frozenset({"storm-aura", "desert", "sea", "tundra"}),
    "samurai": frozenset({"bonus-proficiency"}),
    "the-hexblade": frozenset({"hex-warrior"}),
    "way-of-the-kensei": frozenset({"path-of-the-kensei"}),
    # TCoE
    "armorer": frozenset({"tools-of-the-trade"}),
    "battle-smith": frozenset({"battle-ready", "tool-proficiency"}),
    "bladesinging": frozenset({"training-in-war-and-song", "bladesong"}),
    "order-domain": frozenset({"bonus-proficiencies"}),
    "rune-knight": frozenset({"rune-carver", "additional-rune-known"}),
    "twilight-domain": frozenset({"bonus-proficiencies"}),
}  # fmt: skip

#: Вміння будь-якого виду, які лист рахує з індексу механік (характеристики, розмір, швидкість, мови, темний зір).
SPECIES_COMMON = frozenset(
    {
        "ability-score-increase", "ability-score-increases", "age", "alignment", "size", "speed", "languages",
        "language", "subrace", "darkvision", "superior-darkvision", "creature-type",
    }
)  # fmt: skip

#: Вид (слаг id) → уміння, закодовані повністю (володіння, вибори, хіти, природна зброя).
SPECIES: Mapping[str, frozenset[str]] = {
    "dwarf": frozenset({"dwarven-combat-training", "tool-proficiency"}),
    "hill-dwarf": frozenset({"dwarven-toughness"}),
    "elf": frozenset({"keen-senses"}),
    "high-elf": frozenset({"elf-weapon-training", "cantrip", "extra-language"}),
    "wood-elf": frozenset({"elf-weapon-training", "fleet-of-foot"}),
    "dark-elf-drow": frozenset({"drow-weapon-training"}),
    "half-elf": frozenset({"skill-versatility"}),
    "half-orc": frozenset({"menacing"}),
    "tiefling": frozenset({"hellish-resistance"}),
    "forest-gnome": frozenset({"natural-illusionist"}),
    # Запис людини PHB містить і варіант людини: навичку й рису дає підраса «variant human» з індексу механік.
    "human": frozenset({"skills", "feat"}),
}


def coded_features(entry_id: str) -> frozenset[str]:
    """Ключі вмінь запису, які код уже рахує (порожньо — запису немає в переліку)."""
    _, category, record = entry_id.casefold().split("/")
    tables = {
        "class": (CLASS_COMMON, CLASSES),
        "subclass": (CLASS_COMMON, SUBCLASSES),
        "species": (SPECIES_COMMON, SPECIES),
    }
    if category not in tables:
        return frozenset()
    common, own = tables[category]
    return frozenset(feature_key(name) for name in common | own.get(record, frozenset()))


# ---------------------------------------------------------------------------
# вид: числа з індексу механік
# ---------------------------------------------------------------------------


def species_mechanics_by_record() -> dict[str, Mapping[str, Any]]:
    """id запису довідника виду → його числа з `content/index/origin-mechanics.json` (як їх зіставляє лист)."""
    import sys  # noqa: PLC0415

    sys.path.insert(0, str(ROOT / "backend" / "src"))
    from types import SimpleNamespace  # noqa: PLC0415

    from dndsheet.characters.domain.services.effect_modifiers import species_record_ids  # noqa: PLC0415

    path = MECHANICS / "origin-mechanics.json"
    if not path.is_file() or path.read_bytes().startswith(b"\x00GITCRYPT"):
        return {}
    index = json.loads(path.read_text(encoding="utf-8"))
    found: dict[str, Mapping[str, Any]] = {}
    for bucket in ("species", "subspecies"):
        for key, mechanics in index.get(bucket, {}).items():
            stub = SimpleNamespace(
                rules=SimpleNamespace(species_mechanics=lambda _k, m=mechanics: SimpleNamespace(**m))
            )
            for candidate in species_record_ids(stub, key):
                found.setdefault(candidate, mechanics)
    return found


def species_clashes(grants: Iterable[Mapping[str, Any]], mechanics: Mapping[str, Any]) -> list[str]:
    """Ефекти рядка виду, що повторюють числа індексу механік (лист їх уже рахує)."""
    clashes: list[str] = []
    resistances = set(mechanics.get("resistances") or ())
    owned = {
        "skill": set(mechanics.get("skill_proficiencies") or ()),
        "weapon": set(mechanics.get("weapon_proficiencies") or ()),
        "tool": set(mechanics.get("tool_proficiencies") or ()),
        "language": set(mechanics.get("languages") or ()),
    }
    any_of = {
        "skill": mechanics.get("skill_any"),
        "tool": mechanics.get("tools_any"),
        "language": mechanics.get("languages_any_standard"),
    }
    spells = {name.casefold() for name in mechanics.get("shared_cantrips") or ()}
    spells |= {
        str(item.get("name") or item.get("name_en") or "").casefold() if isinstance(item, Mapping) else str(item)
        for item in mechanics.get("granted_spells") or ()
    }
    for grant in grants:
        kind, grant_id = grant.get("type"), grant.get("id")
        if kind == "ability":
            clashes.append(f"{grant_id}: характеристики виду рахує індекс механік")
        elif kind == "sense" and grant.get("sense") == "darkvision" and mechanics.get("darkvision"):
            clashes.append(f"{grant_id}: темний зір виду вже в індексі механік")
        elif kind == "speed" and grant.get("movement") == "walk":
            clashes.append(f"{grant_id}: швидкість ходьби виду вже в індексі механік")
        elif kind == "defense" and resistances & set(grant.get("damage") or ()):
            clashes.append(f"{grant_id}: опір виду вже в індексі механік")
        elif kind == "proficiency":
            category = str(grant.get("category"))
            keys = {str(key) for key in grant.get("keys") or () if isinstance(key, str)}
            if keys & owned.get(category, set()) or ("choose" in grant and any_of.get(category)):
                clashes.append(f"{grant_id}: володіння виду вже в індексі механік")
        elif kind == "spell":
            name = str((grant.get("spell") or {}).get("name_en") or "").casefold()
            if name and name in spells:
                clashes.append(f"{grant_id}: закляття виду вже в індексі механік")
    return clashes


# ---------------------------------------------------------------------------
# підклас: таблиця заклять (домен, клятва, коло…)
# ---------------------------------------------------------------------------

CLASS_KEYS = (
    "artificer", "barbarian", "bard", "cleric", "druid", "fighter", "monk", "paladin", "ranger", "rogue",
    "sorcerer", "warlock", "wizard",
)  # fmt: skip


def subclass_table_spells(text: str) -> set[str]:
    """Закляття з таблиць підкласу в його тексті: лист уже дає їх завжди підготовленими (mechanics_index)."""
    import sys  # noqa: PLC0415

    sys.path.insert(0, str(ROOT / "backend" / "src"))
    from dndsheet.compendium.infrastructure.mechanics_index import subclass_spell_tables  # noqa: PLC0415

    return {
        name.casefold()
        for class_key in CLASS_KEYS
        for table in subclass_spell_tables(text, class_key)
        for names in table.values()
        for name in names
    }


def subclass_spell_clashes(grants: Iterable[Mapping[str, Any]], table_spells: set[str]) -> list[str]:
    """Ефекти рядка підкласу, що повторюють закляття його таблиці (на листі вони були б двічі)."""
    clashes: list[str] = []
    for grant in grants:
        name = str((grant.get("spell") or {}).get("name_en") or "").casefold() if grant.get("type") == "spell" else ""
        # Безкоштовні використання з власним лічильником («Туманний мандрівник») — не повтор таблиці.
        if name and name in table_spells and not grant.get("uses"):
            clashes.append(f"{grant.get('id')}: закляття таблиці підкласу лист уже дає (mechanics_index)")
    return clashes
