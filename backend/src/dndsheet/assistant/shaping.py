"""Відповіді API у формі, зручній моделі: коротко, з ключами й українськими назвами.

Повний лист — ~20 КБ із текстами книг; опції кроку візарда — сотні КБ.
Модель не мусить усе це читати: короткий лист містить числа й стан, опції —
структуру й ключі, а довгі тексти обрізано (повний опис — `get_compendium_entry`).
"""

from __future__ import annotations

import re
from typing import Any

from dndsheet.sheets.domain.labels import row_book

#: Поля з прозою книг: у відповіді лишається початок.
TEXT_LIMIT = 200


def book(item: dict[str, Any]) -> dict[str, Any]:
    """`{"book": "Ксанатар"}` — з якої книги елемент (рішення власника: чип книги скрізь, і в MCP — текстом).

    homebrew — коротка назва книги з подяки (`chip`) або «homebrew» для власного запису гравця;
    книжкове — за `source_id`, інакше за першим сегментом id (`xgte/spell/…`).
    """
    label = row_book(item)
    return {"book": label} if label else {}


def _uk(item: dict[str, Any]) -> str:
    return str(item.get("name_uk") or item.get("name_en") or item.get("name") or "")


def compact(value: Any, limit: int = TEXT_LIMIT) -> Any:  # noqa: ANN401 — довільний JSON
    """Та сама структура, але довгі рядки обрізано до `limit` символів."""
    if isinstance(value, dict):
        return {key: compact(item, limit) for key, item in value.items()}
    if isinstance(value, list):
        return [compact(item, limit) for item in value]
    if isinstance(value, str) and len(value) > limit:
        return value[:limit].rstrip() + "…"
    return value


def _background(background: dict[str, Any] | None) -> dict[str, Any] | None:
    """Передісторія: власна — під своєю назвою, а не «Custom Background»."""
    if not background:
        return background
    return {"key": background.get("key"), "name": background.get("custom_name") or background.get("name_en")}


def summary(sheet: dict[str, Any]) -> dict[str, Any]:
    """Короткий лист: усе, що потрібно за столом, без текстів книг."""
    character = sheet.get("character") or {}
    abilities = sheet.get("abilities") or {}
    resources = sheet.get("resources") or {}
    state = sheet.get("state") or {}
    hp = sheet.get("hit_points") or {}
    inventory = sheet.get("inventory") or {}
    spellcasting = sheet.get("spellcasting") or {}
    return {
        "id": character.get("id"),
        "name": character.get("name"),
        "version": character.get("version"),
        "level": character.get("total_level"),
        "gender": character.get("gender"),
        "portrait": (character.get("portrait") or {}).get("id"),
        "species": character.get("species"),
        "background": _background(character.get("background")),
        "classes": [
            {
                "key": entry.get("key"),
                "name": entry.get("name_en"),
                "level": entry.get("level"),
                "subclass": entry.get("subclass_name_uk") or entry.get("subclass_name") or entry.get("subclass"),
            }
            for entry in character.get("classes") or []
        ],
        "abilities": {
            key: {"score": item.get("total"), "modifier": item.get("modifier")} for key, item in abilities.items()
        },
        "proficiency_bonus": sheet.get("proficiency_bonus"),
        "armor_class": (sheet.get("armor_class") or {}).get("value"),
        "initiative": sheet.get("initiative"),
        "speed": sheet.get("speed"),
        "passive_perception": sheet.get("passive_perception"),
        # Що дають предмети й риси (уже враховано в числах вище): «КЗ +1 — від предмета «Cloak of Protection»».
        "effects": [
            {
                "effect": item.get("text"),
                "from": (item.get("source") or {}).get("line"),
                **({"inactive": item.get("reason") or True} if not item.get("active") else {}),
                **({"homebrew": True} if item.get("homebrew") else {}),
                **({"credit": item["credit"]["line"]} if item.get("credit") else {}),
            }
            for item in sheet.get("effects") or []
        ],
        "hit_points": {key: hp.get(key) for key in ("current", "maximum", "temporary")},
        "hit_dice": resources.get("hit_dice"),
        "spell_slots": resources.get("slots"),
        "pact_slots": resources.get("pact"),
        "saving_throws": {
            key: {"value": item.get("value"), "proficient": item.get("proficient")}
            for key, item in (sheet.get("saving_throws") or {}).items()
        },
        "skills": {
            key: {"value": item.get("value"), "expertise": item.get("expertise")}
            for key, item in (sheet.get("skills") or {}).items()
            if item.get("proficient")
        },
        "attacks": [
            {
                "name": item.get("name_en"),
                **({"weapon": item["base_name_en"]} if item.get("base_name_en") else {}),
                "bonus": item.get("attack_bonus"),
                "damage": item.get("damage"),
            }
            for item in sheet.get("attacks") or []
        ],
        "spellcasting": [
            {"class": item.get("key"), "save_dc": item.get("save_dc"), "attack_bonus": item.get("attack_bonus")}
            for item in spellcasting.get("classes") or []
        ],
        "spells": [
            {
                "name": item.get("name_en"),
                "name_uk": item.get("name_uk"),
                "level": item.get("level"),
                "class": item.get("class_key"),
                "prepared": item.get("prepared") or item.get("always_prepared"),
                **book(item),
                # Власне закляття: текст від гравця (коротко), книжкового тексту немає.
                **(
                    {"custom": True, "description": compact(item.get("description") or "")}
                    if item.get("custom")
                    else {}
                ),
            }
            for item in sheet.get("spells") or []
        ],
        "features": [
            {"name": _uk(item), "level": item.get("level"), **book(item)} for item in sheet.get("features") or []
        ],
        "custom_features": [
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "origin": item.get("origin"),
                "level": item.get("level"),
                "text": compact(item.get("text") or ""),
                **(
                    {
                        "uses": item.get("uses"),
                        "used": item.get("used"),
                        "recharge": item.get("recharge"),
                        "key": item.get("resource_key"),
                    }
                    if item.get("uses")
                    else {}
                ),
            }
            for item in sheet.get("custom_features") or []
        ],
        # Трекери кампанії: значення, межі й поточний рівень (тексти рівнів — коротко).
        "trackers": [
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "kind": item.get("kind"),
                "value": item.get("value"),
                "min": item.get("min"),
                "max": item.get("max"),
                **({"unit": item["unit"]} if item.get("unit") else {}),
                **({"group": item["group"]} if item.get("group") else {}),
                **({"modifier": item["modifier"]} if item.get("modifier") is not None else {}),
                **(
                    {"level": item["level"]["label"], "level_text": compact(item["level"].get("text") or "")}
                    if item.get("level")
                    else {}
                ),
                **({"next_level_at": item["next_level"]["at"]} if item.get("next_level") else {}),
                **({"recharge": item["recharge"]} if item.get("recharge") != "never" else {}),
            }
            for item in sheet.get("trackers") or []
        ],
        "feature_uses": [
            {
                "key": item.get("key"),
                "name": _uk(item),
                "used": item.get("used"),
                "total": item.get("total"),
                "recharge": item.get("recharge"),
            }
            for item in sheet.get("feature_resources") or []
        ],
        "money": inventory.get("money"),
        "items": [
            {
                "index": index,
                "name": item.get("name_uk") or item.get("name_en"),
                "name_en": item.get("name_en"),
                **book(item),
                "quantity": item.get("quantity"),
                "equipped": item.get("equipped"),
                "attuned": item.get("attuned"),
                # Звʼязки зброї й нотатка гравця — інакше їх не видно і не перевірити.
                **{flag: True for flag in ("pact_weapon", "hex_weapon", "kensei_weapon") if item.get(flag)},
                **({"notes": compact(item["notes"])} if item.get("notes") else {}),
                **({"magic_bonus": item["magic_bonus"]} if item.get("magic_bonus") else {}),
                # Заряди: «5/7, +1d6+1 на світанку»; змінити — manage_inventory, поле charges_used.
                **(
                    {"charges": f"{item['charges']['left']}/{item['charges']['max']}, {item['charges']['recharge']}"}
                    if item.get("charges")
                    else {}
                ),
            }
            for index, item in enumerate(inventory.get("items") or [])
        ],
        "state": {key: state.get(key) for key in ("death_saves", "inspiration", "exhaustion")},
        "open_choices": [
            # `group` — ключ для set_class_choice («fighter:Fighting Style»), `name` — для людини.
            {
                "group": item.get("key"),
                "name": item.get("group"),
                "slots": item.get("slots"),
                "chosen": item.get("chosen"),
            }
            for item in sheet.get("class_choices") or []
            if len(item.get("chosen") or []) < (item.get("slots") or 0)
        ],
        "warnings": sheet.get("warnings") or [],
    }


# --- кроки візарда -----------------------------------------------------------

#: Проза книг і оформлення: у кроці візарда моделі потрібні ключі й механіка, а
#: тексти — через `get_compendium_entry`.
_PROSE = frozenset(
    {
        "description",
        "description_uk",
        "traits",
        "feature_texts",
        "features",
        "feature_text",
        "feature_text_uk",
        "text",
        "text_uk",
        "text_lang",
        "text_from",
        "url",
        "emblem",
        "portrait",
        "page",
        "license",
        "status",
        "translated",
        "edition",
        "display_name",
        "at_higher_levels",
    }
)
#: Дані запису довідника, які варто бачити у списку (закляття, предмет).
_ENTRY_DATA = ("level", "school", "casting_time", "range", "concentration", "ritual", "item_type", "weight")


def _entry_brief(entry: dict[str, Any]) -> dict[str, Any]:
    """Запис довідника у списку варіантів: id, назви, кілька полів механіки."""
    data = entry.get("data") or {}
    brief = {key: entry.get(key) for key in ("id", "name_en", "name_uk")}
    brief.update({key: data[key] for key in _ENTRY_DATA if data.get(key) not in (None, "", False)})
    return {key: value for key, value in brief.items() if value not in (None, "")}


def slim(value: Any) -> Any:  # noqa: ANN401 — довільний JSON
    """Без прози й порожніх полів; записи довідника — коротко (`_entry_brief`)."""
    if isinstance(value, dict):
        if "id" in value and "category" in value and "source_id" in value:
            return _entry_brief(value)
        return {
            key: slim(item)
            for key, item in value.items()
            if key not in _PROSE and item is not None and item not in ("", [], {})
        }
    if isinstance(value, list):
        return [slim(item) for item in value]
    return value


def _named(item: dict[str, Any], *extra: str) -> dict[str, Any]:
    """Ключ, назва (якщо не повторює ключ), джерело й ненульова механіка."""
    keys = ("key", "name_en", "name_uk", "source_id", *extra)
    shaped = {key: item[key] for key in keys if item.get(key) not in (None, "", [], {}, 0, False)}
    if str(shaped.get("name_en", "")).casefold() == str(shaped.get("key", "")).casefold():
        shaped.pop("name_en", None)
    return {**shaped, **book(item)}


def _species_options(options: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    species = options.get("species") or []
    chosen = answers.get("species_key")
    shaped: dict[str, Any] = {
        "species": [
            {
                **_named(item, "ability_bonuses", "ability_choice", "subspecies_required"),
                **_homebrew_mark(item),
                **(
                    {"subspecies": [{**_named(sub), **_homebrew_mark(sub)} for sub in item["subspecies"]]}
                    if item.get("subspecies")
                    else {}
                ),
            }
            for item in species
        ],
    }
    selected = next((item for item in species if item.get("key") == chosen), None)
    if selected is not None:
        trait_names = [trait.get("name_en") for trait in selected.get("traits") or []]
        shaped["selected"] = {**slim(selected), "traits": trait_names}
        # Заговір на вибір (високий ельф) — лише тоді потрібен список заговорів класу.
        sub = next(
            (item for item in selected.get("subspecies") or [] if item.get("key") == answers.get("subspecies_key")),
            None,
        )
        choice = (sub or {}).get("cantrip_choice") or selected.get("cantrip_choice")
        if choice and options.get("class_cantrips"):
            shaped["class_cantrips"] = slim(options["class_cantrips"])
        # Риса виду (варіантна людина): які характеристики вона може підняти.
        if chosen in (options.get("species_with_feat") or []) and options.get("feat_abilities"):
            shaped["feat_abilities"] = options["feat_abilities"]
    if options.get("species_with_feat"):
        shaped["species_with_feat"] = options["species_with_feat"]
    if options.get("hint"):
        shaped["hint"] = options["hint"]
    if options.get("homebrew_status") == "unavailable":
        shaped["homebrew_note"] = "homebrew.voronin.app is not answering: only book species are listed now"
    return shaped


def _homebrew_mark(item: dict[str, Any]) -> dict[str, Any]:
    """Вид із homebrew.voronin.app: позначка, система правил (не 5e 2014) і подяка за відкритий матеріал."""
    mark = item.get("homebrew")
    if not mark:
        return {}
    credit = item.get("homebrew_credit") or {}
    shaped = {"homebrew": mark.get("system") or "homebrew"}
    if credit.get("line"):
        shaped["credit"] = credit["line"]
    return shaped


def _class_options(options: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    classes = options.get("classes") or []
    chosen = answers.get("class_key")

    def subclass(item: dict[str, Any]) -> dict[str, Any] | None:
        block = item.get("subclass") or {}
        if not block:
            return None
        return {
            "title": block.get("title"),
            "level": block.get("level"),
            # Ключ підкласу — id з довідника; коротке «the-hexblade» сайт теж прийме.
            "options": [
                {**{key: option.get(key) for key in ("id", "name_en", "name_uk") if option.get(key)}, **book(option)}
                for option in block.get("options") or []
            ],
        }

    shaped: dict[str, Any] = {
        "classes": [
            {
                **_named(item, "hit_die", "saving_throws", "skill_limit", "skill_options"),
                **(
                    {"spellcasting": (item.get("spellcasting") or {}).get("ability")}
                    if item.get("spellcasting")
                    else {}
                ),
                **({"subclass": block} if (block := subclass(item)) else {}),
            }
            for item in classes
        ]
    }
    selected = next((item for item in classes if item.get("key") == chosen), None)
    if selected is not None:
        details = slim({key: value for key, value in selected.items() if key != "subclass"})
        details["feature_names"] = [feature.get("name_en") for feature in selected.get("feature_texts") or []]
        shaped["selected"] = details
    if options.get("hint"):
        shaped["hint"] = options["hint"]
    return shaped


def _background_options(options: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    backgrounds = options.get("backgrounds") or []
    chosen = answers.get("background_key")
    shaped: dict[str, Any] = {
        "backgrounds": [
            _named(
                item,
                "skill_proficiencies",
                "skill_any",
                "skill_choices",
                "tool_proficiencies",
                "tools_any",
                "languages_any_standard",
                "languages_custom_any",
            )
            for item in backgrounds
        ]
    }
    selected = next((item for item in backgrounds if item.get("key") == chosen), None)
    if selected is not None:
        shaped["selected"] = slim(selected)
    for key in ("alignments", "class_skills", "species_skills"):
        if options.get(key):
            shaped[key] = options[key]
    return shaped


_STEP_OPTIONS = {"species": _species_options, "class": _class_options, "background": _background_options}


def step_options(step: str, options: dict[str, Any] | None, answers: dict[str, Any] | None) -> dict[str, Any]:
    """Варіанти кроку візарда: короткий список з ключами й механіка обраного (`selected`).

    Повні варіанти — сотні КБ (риси видів, тексти вмінь класів), а клієнт MCP
    обрізає відповідь задовго до того. Тексти — `get_compendium_entry`.
    """
    options = options or {}
    shaper = _STEP_OPTIONS.get(step)
    shaped = shaper(options, answers or {}) if shaper else slim(options)
    return compact(shaped, 160)


#: Службові поля запису довідника, без яких модель обійдеться.
_ENTRY_NOISE = frozenset({"url", "license", "status", "translated", "edition", "display_name", "page"})


def search_results(page: dict[str, Any]) -> dict[str, Any]:
    """Результати пошуку: id, назви й непорожня механіка; без службових полів."""
    items = []
    for entry in page.get("items") or []:
        shaped = {key: value for key, value in entry.items() if key not in _ENTRY_NOISE and value not in (None, "")}
        data = {
            key: value for key, value in (entry.get("data") or {}).items() if value not in (None, "", [], {}, False)
        }
        if data:
            shaped["data"] = data
        else:
            shaped.pop("data", None)
        items.append({**shaped, **book(entry)})
    return compact({**{key: page.get(key) for key in ("total", "limit", "offset", "has_more")}, "items": items})


# --- предмет із довідника ------------------------------------------------------

#: Базовий КЗ броні PHB (те саме, що `ARMOR_BASE` у frontend/.../inventory.tsx).
_ARMOR_BASE = {
    "padded": 11,
    "leather": 11,
    "studded leather": 12,
    "hide": 12,
    "chain shirt": 13,
    "scale mail": 14,
    "breastplate": 14,
    "half plate": 15,
    "ring mail": 14,
    "chain mail": 16,
    "splint": 17,
    "plate": 18,
}
_ARMOR_DEX_CAP = {"Light Armor": None, "Medium Armor": 2, "Heavy Armor": 0}


def weight_lb(raw: Any) -> float:  # noqa: ANN401
    """Вага з довідника: «3 lb.», «1 ½ lb.», «1/4 lb.», «5 lb. (full)» → фунти."""
    text = str(raw or "").replace("½", " 1/2").replace("¼", " 1/4").replace("¾", " 3/4")
    total = 0.0
    parts = re.findall(r"\d+(?:\.\d+)?\s*/\s*\d+|\d+(?:\.\d+)?", text.split("lb")[0])
    for part in parts:
        if "/" in part:
            numerator, denominator = (float(value) for value in part.split("/"))
            total += numerator / denominator if denominator else 0
        else:
            total += float(part)
    return round(total, 3)


def item_from_entry(item: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    """Дописати предмету тип, вагу й броню з запису довідника — лише те, чого немає.

    Те саме робить SPA (`draftFromEntry`): без цього предмет із MCP мав би вагу 0,
    а броня — помилку «без базового КЗ».
    """
    data = entry.get("data") or {}
    item_type = str(data.get("item_type") or "gear").casefold()
    group = str(data.get("group") or "")
    name = str(entry.get("name_en") or item.get("name_en") or "")
    if item_type == "shield" or group == "Shield" or (item_type == "armor" and "shield" in name.casefold()):
        kind = "shield"
    elif item_type in ("weapon", "armor", "tool"):
        kind = item_type
    else:
        kind = "gear"
    filled = dict(item)
    filled.setdefault("name_en", name)
    filled.setdefault("kind", kind)
    if "weight_lb" not in filled and data.get("weight"):
        filled["weight_lb"] = weight_lb(data["weight"])
    if filled.get("kind") == "armor":
        if filled.get("armor_base") is None:
            filled["armor_base"] = _ARMOR_BASE.get(
                name.strip().casefold(), 13 if group == "Medium Armor" else 16 if group == "Heavy Armor" else 11
            )
        if "dex_cap" not in filled:
            filled["dex_cap"] = _ARMOR_DEX_CAP.get(group)
    return filled
