"""Серіалізація обчисленого листа для HTTP.

Домен не знає про JSON: тут кожне поле перетворюється явно, щоб контракт
відповіді було видно в одному файлі. Ключі — стабільні (англійські), підписи
українською живе у `sheets.domain.labels`.
"""

from __future__ import annotations

from typing import Any

from dndsheet.characters.api import classes_uk
from dndsheet.characters.application.rows import (
    custom_feature_rows,
    feature_rows,
    proficiency_rows,
    spell_rows,
)
from dndsheet.characters.domain.character import Character
from dndsheet.characters.domain.proficiencies import Proficiencies
from dndsheet.characters.domain.services.derived_stats import ComputedSheet
from dndsheet.characters.domain.services.feature_resources import resources_for
from dndsheet.characters.domain.services.spell_slots import Spellcasting
from dndsheet.characters.domain.wizard import STEP_ORDER, Draft, WizardStep
from dndsheet.compendium.domain.homebrew import HomebrewCredit
from dndsheet.shared.kernel import SKILL_ABILITY, Ability, Skill
from dndsheet.shared.rules import stealth_disadvantage
from dndsheet.visuals.application import avatars

#: Лічильники рис, яких немає в перекладі класів.
_RESOURCE_UK = {"Superiority Dice": "Кістки переваги", "Luck Points": "Очки удачі"}


def _homebrew_species(character: Character) -> dict[str, Any]:
    from dndsheet.characters.api.homebrew_options import text_traits  # noqa: PLC0415
    from dndsheet.compendium.domain import homebrew as homebrew_domain  # noqa: PLC0415

    snapshots = {snapshot.key: snapshot for snapshot in getattr(character, "homebrew_rules", ())}
    used = [snapshots[key] for key in (character.species_key, character.subspecies_key) if key in snapshots]
    if not used:
        return {}
    shown = used[-1]  # підраса, якщо є
    parts = []
    for snapshot in used:
        traits = [
            {"name": feature.name, "text": feature.text, "level": feature.level}
            for feature in homebrew_domain.features(snapshot.data)
        ]
        if not traits:
            record = snapshot.item.get("compendium") or {}
            _, found = text_traits(str(record.get("text_uk") or record.get("text_en") or ""))
            traits = [{"name": name, "text": text, "level": 1} for name, text in found]
        parts.append(
            {
                "key": snapshot.key,
                "name": snapshot.name_uk or snapshot.name_en,
                "traits": traits,
                "credit": homebrew_credit(snapshot.credit),
            }
        )
    return {"name_uk": shown.name_uk or shown.name_en, "homebrew": parts}


def _homebrew_subclass(character: Character, key: str | None) -> dict[str, Any]:
    snapshot = next((item for item in getattr(character, "homebrew_rules", ()) if item.key == key), None)
    if snapshot is None:
        return {}
    return {
        "subclass_name": snapshot.name_en,
        "subclass_name_uk": snapshot.name_uk or snapshot.name_en,
        "homebrew": snapshot.key,
        "homebrew_credit": homebrew_credit(snapshot.credit),
    }


RECHARGE_WHEN = {
    "short": "на короткому відпочинку",
    "long": "на тривалому відпочинку",
    "dawn": "на світанку (на тривалому відпочинку)",
    "dusk": "у сутінки (на тривалому відпочинку)",
}


def _charges(character: Character, item: Any) -> dict[str, Any] | None:  # noqa: ANN401 — InventoryItem
    charges = character.item_charges(item)
    if not charges:
        return None
    maximum = int(charges.get("max") or 0)
    used = min(item.charges_used, maximum)
    recharge = charges.get("recharge") or {}
    on, amount = recharge.get("on"), recharge.get("amount")
    if on == "never":
        text = "не відновлюються"
    elif on == "special":
        text = "відновлюються за умовою з тексту — змініть вручну"
    else:
        how = "усі" if amount == "all" else f"+{amount}"
        text = f"{how} {RECHARGE_WHEN.get(str(on), '')}".strip()
    return {
        "max": maximum,
        "used": used,
        "left": maximum - used,
        "recharge": text,
        "on_empty": charges.get("on_empty"),
    }


def _effect_notes(computed: ComputedSheet, place: str) -> list[str]:
    """Примітки й перевага з ефектів на своєму місці листа: «Перевага: Скритність — від предмета «Плащ ельфів»»."""
    from dndsheet.characters.api.effects_text import note_line  # noqa: PLC0415

    return [note_line(item) for where, item in computed.effect_notes if where == place]


def _effect_actions(character: Character, computed: ComputedSheet) -> list[dict[str, Any]]:
    from dndsheet.characters.api.effects_text import source_line  # noqa: PLC0415

    proficiency = computed.proficiency_bonus
    mods = {ability.value: value for ability, value in computed.ability_modifiers.items()}
    own_dc = max((item.save_dc for item in computed.spellcasting.classes), default=None)
    rows: list[dict[str, Any]] = []
    for entry in computed.effects:
        grant = entry.grant
        if not entry.active or grant.kind not in ("action", "feature"):
            continue
        attack = grant.get("attack") or {}
        hit = None
        if "bonus" in attack:
            hit = int(attack["bonus"])
        elif attack.get("ability") in mods:
            hit = proficiency + mods[attack["ability"]]
        save = grant.get("save") or {}
        dc: Any = save.get("dc")
        if dc == "own":
            dc = own_dc
        elif isinstance(dc, str) and dc.startswith("8+prof+"):
            dc = 8 + proficiency + mods.get(dc.removeprefix("8+prof+"), 0)
        damage = grant.get("damage") or {}
        dice = str(damage.get("dice") or "")
        if dice and damage.get("add") in mods and mods[damage["add"]]:
            dice = f"{dice}{mods[damage['add']]:+d}"
        cost = (grant.get("cost") or {}).get("charges")
        rows.append(
            {
                "id": f"effect:{entry.source.key}:{grant.id}",
                "kind": grant.kind,
                "name": str(grant.get("name") or ""),
                "text": str(grant.get("text") or ""),
                "activation": str(grant.get("activation") or "other"),
                "range": str(grant.get("range") or ""),
                "attack_bonus": hit,
                "save": {"ability": save.get("ability"), "dc": dc} if save else None,
                "damage": {"dice": dice, "type": damage.get("type")} if dice else None,
                "cost_charges": cost,
                # Лічильник «N разів до відпочинку» — у feature_resources з тим самим ключем.
                "resource_key": f"effect:{entry.source.key}:{grant.id}" if grant.get("uses") else None,
                "source": source_line(entry),
                "homebrew": entry.homebrew,
            }
        )
    return rows


def _effect_rows(character: Character, computed: ComputedSheet) -> list[dict[str, Any]]:
    from dndsheet.characters.api.effects_text import effect_rows  # noqa: PLC0415 — effects_text бере звідси подяку

    credits = {snapshot.key: snapshot.credit for snapshot in getattr(character, "homebrew_rules", ())}
    return effect_rows(computed.effects, credits)


def computed_sheet(
    character: Character,
    computed: ComputedSheet,
    attacks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Повний обчислений лист: усе, що показує екран персонажа."""
    return {
        "character": character_brief(character),
        "abilities": {
            ability.value: {
                "base": computed.abilities[ability].base,
                "bonus": computed.abilities[ability].bonus,
                "total": computed.abilities[ability].total,
                "modifier": computed.abilities[ability].modifier,
            }
            for ability in Ability
        },
        "proficiency_bonus": computed.proficiency_bonus,
        "saving_throws": {
            ability.value: {
                "value": computed.saving_throws[ability],
                "proficient": computed.saving_throw_proficiency[ability],
                "disadvantage": bool(computed.armor_untrained) and ability in (Ability.STR, Ability.DEX),
            }
            for ability in Ability
        },
        "skills": {
            skill: {
                "value": value,
                "proficient": computed.skill_proficiency[skill],
                "expertise": computed.skill_expertise.get(skill, False),
                # Завада на Скритність у важкій і частині середньої броні (PHB, p. 145).
                "disadvantage": (skill == "stealth" and stealth_disadvantage(character.inventory.worn_armor))
                or (bool(computed.armor_untrained) and SKILL_ABILITY[Skill(skill)] in (Ability.STR, Ability.DEX)),
            }
            for skill, value in computed.skills.items()
        },
        # Експертиза: скільки дали рівні, що обрано і з чого можна обрати.
        "expertise": {
            "slots": character.expertise_slots,
            "chosen": list(character.expertise),
            "options": list(character.expertise_options()),
        },
        "armor_class": {
            "value": computed.armor_class,
            "parts": [{"label": part.label, "value": part.value} for part in computed.armor_class_parts],
            "notes": [*computed.armor_class_notes, *_effect_notes(computed, "armor_class")],
        },
        "initiative": computed.initiative,
        "speed": computed.speed,
        "passive_perception": computed.passive_perception,
        "passive_investigation": computed.passive_investigation,
        "passive_insight": computed.passive_insight,
        "darkvision": computed.darkvision,
        "blindsight": computed.blindsight,
        "tremorsense": computed.tremorsense,
        "truesight": computed.truesight,
        # Політ, плавання, лазіння, копання (з ефектів предметів і рис), фути.
        "speeds": dict(computed.speeds),
        "resistances": list(computed.resistances),
        "immunities": list(computed.immunities),
        "vulnerabilities": list(computed.vulnerabilities),
        "condition_immunities": list(computed.condition_immunities),
        "resistance_notes": [*computed.resistance_notes, *_effect_notes(computed, "senses")],
        "roll_notes": [*computed.roll_notes, *_effect_notes(computed, "rolls")],
        # Ефекти записів (предмети й риси з книг, копії homebrew): що дають, від кого, чи діють (docs/effects.md).
        "effects": _effect_rows(character, computed),
        # Дії й уміння з ефектів (паличка, перстень, риса): атака чи КС і урон уже пораховані.
        "effect_actions": _effect_actions(character, computed),
        "attunement_limit": character.attunement_limit,
        "hit_points": {
            "maximum": computed.hit_points.maximum,
            "current": computed.hit_points.current,
            "temporary": computed.hit_points.temporary,
            "bloodied": computed.hit_points.is_bloodied,
            "parts": [{"label": part.label, "value": part.value} for part in computed.hit_points.parts],
        },
        "hit_dice": {f"d{die}": count for die, count in sorted(computed.hit_dice.items())},
        "resources": resources(character, computed),
        "state": {
            "death_saves": {
                "successes": character.state.death_saves.successes,
                "failures": character.state.death_saves.failures,
            },
            "inspiration": character.state.inspiration,
            "exhaustion": character.state.exhaustion,
            "overrides": dict(character.state.overrides),
            "notes": dict(character.state.notes),
        },
        "overridden": sorted(computed.overridden),
        "features": features(character),
        # Власні вміння окремим списком: у них `id` (змінити, прибрати) і текст гравця.
        "custom_features": custom_features(character),
        # Трекери кампанії (Забруднення, вплив, дні простою): визначення, значення й поточний рівень.
        "trackers": trackers(character),
        "attacks_per_action": 1 + sum(1 for row in feature_rows(character) if row.name_en.startswith("Extra Attack")),
        "feature_resources": [
            {
                "key": resource.key,
                "name_en": resource.name_en,
                "class_key": resource.class_key,
                "class_name": resource.class_name,
                "level": resource.level,
                "total": resource.total,
                "used": resource.used,
                "recharge": resource.recharge,
                "action": resource.action,
                # Власне вміння названо гравцем — не перекладаємо його як книжкове.
                **(
                    {"name_uk": uk_name}
                    if resource.class_key != "custom"
                    and (uk_name := classes_uk.name_uk(resource.name_en) or _RESOURCE_UK.get(resource.name_en))
                    else {}
                ),
            }
            for resource in resources_for(character, computed.ability_modifiers)
        ],
        "attacks": attacks or [],
        "spellcasting": {
            **spellcasting(computed.spellcasting),
            # Книга мага: 6 заклять на 1 рівні й по 2 за кожен наступний (PHB, p. 114);
            # більше — законно, якщо переписано зі сувоїв і книг (50 зм і 2 год за рівень).
            "spellbook": (
                {
                    "count": sum(1 for spell in character.spells_of("wizard") if not spell.is_cantrip),
                    "from_levels": 6 + 2 * (character.class_level("wizard") - 1),
                }
                if character.has_class("wizard")
                else None
            ),
        },
        "armor_untrained": list(computed.armor_untrained),
        # Які позначки зброї має сенс пропонувати в інвентарі.
        "weapon_bonds": {
            "pact": any(
                value.casefold() == "pact of the blade"
                for value in character.active_class_choices.get("warlock:Pact Boon", ())
            ),
            "hex": any(
                entry.class_key == "warlock" and (entry.subclass_key or "").endswith("hexblade")
                for entry in character.classes
            ),
            # Скільки зброї кенсея можна позначити (0 — не кенсей або нижче 3 рівня).
            "kensei": character.kensei_slots,
        },
        "spells": spells(character, computed),
        "proficiencies": proficiencies(computed.proficiencies),
        "carrying": {
            "capacity": computed.carrying_capacity,
            "weight": computed.carried_weight,
        },
        "inventory": {
            "money": character.inventory.money.to_dict(),
            "items": [
                {
                    "name_en": item.name_en,
                    "kind": item.kind.value,
                    "quantity": item.quantity,
                    "weight_lb": item.weight_lb,
                    "equipped": item.equipped,
                    "attuned": item.attuned,
                    "pact_weapon": item.pact_weapon,
                    "hex_weapon": item.hex_weapon,
                    "kensei_weapon": item.kensei_weapon,
                    "magic_bonus": item.effective_magic_bonus,
                    # Заряди з ефектів предмета: скільки є, як відновлюються, що коли скінчаться.
                    "charges": _charges(character, item),
                    "entry_id": item.entry_id,
                    "armor_base": item.armor_base,
                    "dex_cap": item.dex_cap,
                    "notes": item.notes,
                    "damage": item.damage,
                    "homebrew": item.homebrew,
                    "homebrew_credit": homebrew_credit(item.homebrew_credit),
                }
                for item in character.inventory.items
            ],
        },
        "modifiers": [
            {
                "kind": item.kind.value,
                "value": item.value,
                "key": item.key,
                "note": item.note_en,
                "source": {"kind": item.source.kind.value, "key": item.source.key},
            }
            for item in computed.modifiers.items
        ],
        "feats": list(computed.feats),
        "warnings": list(computed.warnings),
    }


def character_brief(character: Character) -> dict[str, Any]:
    """Шапка листа: хто це, з чого зібраний."""
    species = character.species
    background = character.background
    waiver_keys = {waiver.class_key for waiver in character.multiclass_waivers}
    first_class = character.classes[0].class_key if character.classes else None
    return {
        "id": character.id,
        "name": character.name,
        "total_level": character.total_level,
        "alignment": character.alignment,
        "gender": character.gender,
        "avatar": character.avatar,
        # Портрет для шапки листа й картки: обраний або типовий за видом, класом і статтю.
        "portrait": avatars.portrait_of(
            character.id,
            chosen=character.avatar,
            species=avatars.species_name(species.name_en if species else None, character.subspecies_key),
            class_key=first_class,
            gender=character.gender,
        ),
        "species": (
            {
                "key": species.key,
                "name_en": species.name_en,
                "subspecies": character.subspecies_key,
                # Вид чи підраса з homebrew: українська назва, вміння й подяка — з копії в персонажі.
                **_homebrew_species(character),
            }
            if species is not None
            else None
        ),
        "background": (
            {
                "key": background.key,
                "name_en": background.name_en,
                # Власна передісторія: її назва від гравця («Шукач скарбів»).
                **(
                    {"custom_name": character.custom_background["name"]}
                    if character.custom_background and character.custom_background.get("name")
                    else {}
                ),
            }
            if background is not None
            else None
        ),
        "classes": [
            {
                "key": entry.class_key,
                "name_en": definition.name_en,
                "level": entry.level,
                "subclass": entry.subclass_key,
                "hit_die": definition.hit_die,
                "requirements_ignored": entry.class_key in waiver_keys,
                # Підклас з homebrew: назва й подяка з копії в персонажі (у довіднику його немає).
                **_homebrew_subclass(character, entry.subclass_key),
            }
            for entry, definition in character.class_entries()
        ],
        # Лист має показати, що вимоги мультикласу обійшли, а не мовчати.
        "multiclass_waivers": [
            {"class_key": waiver.class_key, "requirements": list(waiver.requirements)}
            for waiver in character.multiclass_waivers
        ],
        "version": character.version,
    }


def resources(character: Character, computed: ComputedSheet) -> dict[str, Any]:
    """Лічильники: скільки всього й скільки витрачено — для кнопок листа."""
    slots = {
        str(level): {"total": total, "used": character.state.slot_used(level)}
        for level, total in computed.spellcasting.slots.by_level
    }
    pact = computed.spellcasting.slots.pact
    return {
        "slots": slots,
        "pact": ({"total": pact.slots, "used": character.state.pact_used} if pact is not None else None),
        "hit_dice": {
            f"d{die}": {"total": total, "used": character.state.hit_die_used(die)}
            for die, total in sorted(computed.hit_dice.items())
        },
    }


def features(character: Character) -> list[dict[str, Any]]:
    """Уміння класів на поточному рівні — назви й рівень, без тексту.

    Збирання рядків — у `characters.application.rows`, щоб експорт і екран
    показували однаковий список.
    """
    return [
        {
            "name_en": row.name_en,
            "level": row.level,
            "class_key": row.class_key,
            "class_name": row.class_name,
            "source": "class",
            "source_id": row.source_id,
        }
        for row in feature_rows(character)
    ]


def trackers(character: Character) -> list[dict[str, Any]]:
    """Трекери з тим, що лист показує: поточний і наступний рівень, модифікатор, що друкувати."""

    def level(item: Any) -> dict[str, Any] | None:  # noqa: ANN401 — TrackerLevel | None
        return item.to_json() if item is not None else None

    return [
        {
            **tracker.to_json(),
            "level": level(tracker.level),
            "next_level": level(tracker.next_level),
            "modifier": tracker.modifier,
            "prints_value": tracker.prints_value,
        }
        for tracker in character.trackers
    ]


def custom_features(character: Character) -> list[dict[str, Any]]:
    """Власні вміння: `source: "custom"`, щоб їх не плутали з книжковими."""
    return [
        {
            "id": row.id,
            "name": row.name,
            "source": "custom",
            "origin": row.origin,
            "level": row.level,
            "text": row.text,
            "uses": row.uses,
            "recharge": row.recharge,
            "used": row.used,
            # Ключ для `feature_used` у PATCH листа (той самий лічильник, що в ресурсах).
            "resource_key": row.resource_key,
            # Узято з homebrew.voronin.app: `hb:<id>@<n>`, інакше null.
            "homebrew": row.homebrew,
            "homebrew_credit": homebrew_credit(row.homebrew_credit),
        }
        for row in custom_feature_rows(character)
    ]


def homebrew_credit(credit: HomebrewCredit | None) -> dict[str, Any] | None:
    """Подяка за відкритий матеріал (OGL, CC-BY): поля homebrew і готові рядки для показу.

    `line` — «Джерело: Deep Magic, Kobold Press · OGL 1.0a» (`source_line` і `license_name` — його
    частини, щоб назву ліцензії можна було зробити посиланням); `license_url` — повний текст ліцензії
    й Section 15 книги на homebrew; `system` — «Інша система: …» або null. Ліцензії вимагають показувати
    подяку й робити досяжним текст ліцензії скрізь, де є текст запису: на листі, у PDF і через MCP.
    """
    if credit is None:
        return None
    return {
        **credit.to_json(),
        "line": credit.line,
        "chip": credit.chip,
        "source_line": credit.source_line,
        "license_name": credit.license_name,
        "license_url": credit.license_url,
        "system": credit.system_note,
    }


def spells(character: Character, computed: ComputedSheet) -> list[dict[str, Any]]:
    """Усі закляття персонажа: класові (вибір гравця) + надані видом/підкласом."""
    entry_ids = _entry_ids(character)
    return [
        {
            "name_en": row.name_en,
            # -1 — рівень невідомий (закляття з предмета без cast_level): допише довідник.
            "level": row.level if row.level >= 0 else None,
            "class_key": row.class_key,
            "entry_id": entry_ids.get(row.name_en.casefold()),
            "prepared": row.prepared,
            "always_prepared": row.always_prepared,
            "source": row.source,
            # Власне закляття: лист має позначити його, а не вдавати книжкове.
            "custom": row.custom,
            "homebrew": row.homebrew,
            "homebrew_credit": homebrew_credit(row.homebrew_credit),
            # Текст власного закляття йде як опис; книжковим його допише
            # довідник (див. `spell_meta.enrich_spells`).
            "description": row.description,
            "note": row.note,
            # Закляття з предмета: свій КС чи бонус атаки (None — як у персонажа).
            **({"dc": row.fixed_dc} if row.fixed_dc is not None else {}),
            **({"attack_bonus": row.fixed_attack} if row.fixed_attack is not None else {}),
            # Короткі дані власного закляття вписав гравець; книжковим їх
            # дописує довідник, тож тут їх немає.
            **(
                {
                    "school": row.school or "",
                    "casting_time": row.casting_time or "",
                    "range": row.range or "",
                    "duration": row.duration or "",
                    "components": row.components or "",
                    "concentration": row.concentration,
                    "ritual": row.ritual,
                }
                if row.custom
                else {}
            ),
        }
        for row in spell_rows(character, computed)
    ]


def _entry_ids(character: Character) -> dict[str, str | None]:
    """`entry_id` за назвою закляття — для переходів у довідник з екрана."""
    return {spell.name_en.casefold(): spell.entry_id for spell in character.spells}


def spellcasting(casting: Spellcasting) -> dict[str, Any]:
    slots = {
        "by_level": {str(level): count for level, count in casting.slots.by_level},
        "pact": (
            {"slots": casting.slots.pact.slots, "level": casting.slots.pact.slot_level} if casting.slots.pact else None
        ),
        "highest_level": casting.slots.highest_level,
    }
    return {
        "caster_level": casting.caster_level,
        "slots": slots,
        "classes": [
            {
                "key": item.class_key,
                "name_en": item.name_en,
                "ability": item.ability.value,
                "level": item.level,
                "save_dc": item.save_dc,
                "attack_bonus": item.attack_bonus,
                "cantrips_limit": item.cantrips_limit,
                "spells_known_limit": item.spells_known_limit,
                "prepared_limit": item.prepared_limit,
                "prepares": item.prepares,
                "max_spell_level": item.max_spell_level,
            }
            for item in casting.classes
        ],
    }


def proficiencies(collected: Proficiencies) -> list[dict[str, Any]]:
    return [
        {
            "kind": row.kind.value,
            "value": row.value,
            "source": {"kind": row.source_kind, "key": row.source_key},
        }
        for row in proficiency_rows(collected)
    ]


# ---------------------------------------------------------------------------
# чернетка візарда
# ---------------------------------------------------------------------------


def draft_payload(draft: Draft) -> dict[str, Any]:
    """Стан чернетки: відповіді кроків, їхній статус і що буде далі."""
    statuses = draft.statuses()
    next_step = draft.next_step()
    return {
        "id": draft.id,
        "revision": draft.revision,
        "name": draft.name,
        "answers": {step.value: step_answers(draft, step) for step in STEP_ORDER},
        "steps": [
            {
                "step": status.step.value,
                "complete": status.complete,
                "unlocked": status.unlocked,
                "optional": status.optional,
            }
            for status in statuses
        ],
        "next_step": next_step.value if next_step else None,
        "ready_to_finish": ready_to_finish(draft),
        # Фіксовані бонуси виду (і вибрані «+1 до будь-якої») — для підсумку.
        "ability_bonuses": {ability.value: value for ability, value in draft.ability_bonuses.items() if value},
        # Назви обраних записів homebrew (`hb:…@n`) для підсумку: у перекладах їх немає.
        "homebrew_names": {s.key: s.name_uk or s.name_en for s in draft.homebrew_rules},
    }


def ready_to_finish(draft: Draft) -> bool:
    try:
        draft.validate_for_finish()
    except Exception:  # noqa: BLE001 — будь-яка причина означає «ще не готово»
        return False
    return True


def step_answers(draft: Draft, step: WizardStep) -> dict[str, Any]:
    """Відповідь кроку в тій самій формі, яку приймає `PUT` цього кроку."""
    if step is WizardStep.SPECIES:
        return {
            "name": draft.name,
            "gender": draft.gender,
            "species_key": draft.species_key,
            "subspecies_key": draft.subspecies_key,
            "ability_choices": [ability.value for ability in draft.ability_choices],
            "ability_spread": {ability.value: amount for ability, amount in draft.ability_spread.items()},
            "spell_choices": list(draft.spell_choices),
            "species_feat": draft.species_feat,
            "species_source": draft.species_source,
            "species_feat_choices": {key: list(values) for key, values in draft.species_feat_choices.items()},
            "species_feat_ability": draft.species_feat_ability.value if draft.species_feat_ability else None,
        }
    if step is WizardStep.CLASS:
        return {"class_key": draft.class_key, "subclass_key": draft.subclass_key}
    if step is WizardStep.ABILITIES:
        return {
            "method": draft.ability_method.value if draft.ability_method else None,
            "scores": {ability.value: score for ability, score in draft.ability_scores.items()},
            "rolls": list(draft.roll_set),
        }
    if step is WizardStep.BACKGROUND:
        return {
            "background_key": draft.background_key,
            "custom_background": draft.custom_background,
            "alignment": draft.alignment,
            "effect_choices": {key: list(values) for key, values in draft.background_choices.items()},
            "picks": [
                {
                    "kind": item.kind.value,
                    "value": item.value,
                    "source": {"kind": item.source.kind.value, "key": item.source.key},
                }
                for item in draft.picks
            ],
        }
    if step is WizardStep.EQUIPMENT:
        return {
            "items": [
                {
                    "name_en": item.name_en,
                    "kind": item.kind.value,
                    "quantity": item.quantity,
                    "weight_lb": item.weight_lb,
                    "equipped": item.equipped,
                    "attuned": item.attuned,
                    "pact_weapon": item.pact_weapon,
                    "hex_weapon": item.hex_weapon,
                    "kensei_weapon": item.kensei_weapon,
                    "magic_bonus": item.effective_magic_bonus,
                    "entry_id": item.entry_id,
                    "armor_base": item.armor_base,
                    "dex_cap": item.dex_cap,
                    # Нотатки й власний урон — частина предмета: без них
                    # «від передісторії» губилося, і повторний вхід у крок
                    # додавав спорядження передісторії вдруге.
                    "notes": item.notes,
                    "damage": item.damage,
                }
                for item in draft.items
            ],
            "money": draft.money.to_dict(),
            "submitted": draft.equipment_submitted,
        }
    return {
        "spells": [
            {
                "name_en": spell.name_en,
                "level": spell.level,
                "class_key": spell.class_key,
                "entry_id": spell.entry_id,
                "prepared": spell.prepared,
                "always_prepared": spell.always_prepared,
            }
            for spell in draft.spells
        ]
    }
