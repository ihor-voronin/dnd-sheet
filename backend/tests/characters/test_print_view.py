"""Перетворення для друку: тексти правил, одиниці, урон, абетка."""

from __future__ import annotations

from dndsheet.characters.api.print_view import (
    components_short,
    damage_text,
    rule_blocks,
    uk_sort_key,
    units,
    weapon_notes,
)


def test_rule_blocks_split_paragraphs_lists_and_tables() -> None:
    text = "**Захист.** Поки ви носите броню.\n\n- раз\n- два\n\n| Рівень | Урон |\n| --- | --- |\n| 1 | 1d6 |"
    blocks = rule_blocks(text)
    assert blocks[0] == {"kind": "p", "lead": "Захист.", "text": "Поки ви носите броню."}
    assert blocks[1] == {"kind": "ul", "items": ["раз", "два"]}
    assert blocks[2] == {"kind": "table", "header": ["Рівень", "Урон"], "rows": [["1", "1d6"]]}


def test_units_and_components_are_ukrainian() -> None:
    assert units("1 bonus action") == "1 бонусна дія"
    assert units("Concentration, up to 1 minute") == "концентрація, до 1 хв"
    assert units("30/120 feet") == "30/120 фт"
    assert components_short("V, S, M (a pinch of salt)") == "В, С, М"


def test_damage_and_weapon_notes() -> None:
    assert damage_text("1d8+3 slashing") == "1d8+3 рубаний"
    assert weapon_notes("Finesse, light, thrown (range 20/60)") == "Фехтувальна, легка, метальна (дальність 20/60)"


def test_ukrainian_alphabet_order() -> None:
    words = ["Історія", "Акробатика", "Виживання", "Обман"]
    assert sorted(words, key=uk_sort_key) == ["Акробатика", "Виживання", "Історія", "Обман"]


def test_background_items_get_their_translation() -> None:
    """Речі з передісторії («insignia of rank») беруть переклад із рядків її спорядження."""
    from dndsheet.characters.api.router import _background_item_names

    payload = {
        "background_details": {
            "equipment_rows": [
                {"text": "an insignia of rank", "choices": [], "text_uk": "знаки розрізнення"},
                {
                    "text": "bone dice",
                    "choices": ["bone dice", "deck of cards"],
                    "choices_uk": ["кістки з кості", "колода карт"],
                },
            ]
        },
        "inventory": {
            "items": [{"name_en": "An insignia of rank"}, {"name_en": "deck of cards"}, {"name_en": "Longsword"}]
        },
    }
    _background_item_names(payload)
    names = [item.get("name_uk") for item in payload["inventory"]["items"]]
    assert names == ["знаки розрізнення", "колода карт", None]


def test_the_pdf_names_each_rows_book() -> None:
    """Чип книги й у PDF: уміння, риси й предмети підписані книгою (закляття — у рядку параметрів)."""
    from dndsheet.characters.api.print_view import _features, _inventory

    sheet = {
        "features": [{"name_en": "Hex Warrior", "class_name": "Warlock", "level": 1, "source_id": "xgte"}],
        "feat_details": [{"name_en": "Alert", "source_id": "phb-2014"}],
        "inventory": {
            "items": [
                {"name_en": "Rope", "name_uk": "Мотузка", "entry_id": "phb-2014/item/rope", "notes": "50 футів"},
                {"name_en": "Моє", "name_uk": "Моє"},
            ]
        },
    }
    groups = _features(sheet, lambda name: name, {})
    assert groups[0]["items"][0]["meta"] == "1 рівень · Ксанатар"
    assert groups[1]["items"][0]["meta"] == "риса · Книга гравця"
    rows = _inventory(sheet, lambda name, entry=None: {"title": name, "en": ""})["items"]
    assert [row["notes"] for row in rows] == ["Книга гравця · 50 футів", ""]


def test_trackers_print_what_survives_the_session() -> None:
    """Забруднення друкується поточним значенням, разові клітинки — порожні; групи й п'ятий — на с. 3."""
    from dndsheet.characters.api.print_view import _trackers

    def row(name: str, **extra: object) -> dict:
        return {"name": name, "kind": "counter", "value": 0, "min": 0, "max": None, "prints_value": True, **extra}

    contamination = row(
        "Забруднення",
        kind="track",
        value=2,
        max=6,
        level={"at": 2, "label": "Рівень 2", "text": ""},
        next_level={"at": 3, "label": "Рівень 3", "text": "Мутація."},
        levels=[{"at": 3, "label": "Рівень 3", "text": "Мутація."}],
    )
    uses = row("Дар", kind="pips", value=1, max=3, prints_value=False, recharge="long")
    honor = row("Честь", kind="score", value=14, min=1, max=30, modifier=2)
    trackers = [
        contamination,
        uses,
        row("Пайки", group="Припаси"),
        honor,
        row("Дні"),
        row("Факел", unit="хв"),
        row("Вплив", group="Фракції"),
        row("Вода", group="Припаси"),
    ]
    view = _trackers(trackers)
    first, second, third = view["main"][:3]
    assert (first["marks"], first["meta"]) == ("●●○○○○", "Рівень 2 · далі 3")
    assert (second["marks"], second["meta"]) == ("☐☐☐", "тривалий відпочинок")
    assert third["big"] == "14 (+2)"
    # Без групи — спершу, далі кожна група цілком.
    assert [item["title"] for item in view["more"]] == ["Факел", "Пайки", "Вода", "Вплив"]
    assert view["notes"][0]["blocks"][0]["lead"] == "Рівень 3 (3)."


def test_class_choices_print_with_texts() -> None:
    """Виклик друкується окремим умінням з описом; навички — одним рядком українською."""
    from dndsheet.characters.api.print_view import class_choice_items

    invocations = {
        "group": "Eldritch Invocations",
        "group_uk": "Містичні виклики",
        "origin": None,
        "chosen": ["Agonizing Blast"],
        "options": [
            {
                "name_en": "Agonizing Blast",
                "name_uk": "Болісний розряд",
                "text_en": "Add CHA.",
                "text_uk": "Додайте Хар.",
            }
        ],
    }
    [item] = class_choice_items(invocations)
    assert item["title"] == "Болісний розряд"
    assert item["en"] == "Agonizing Blast"
    assert item["meta"] == "Містичні виклики · вибір"
    assert item["blocks"] == [{"kind": "p", "text": "Додайте Хар."}]

    skills = {
        "group": "Skills",
        "group_uk": "Навички",
        "origin": {"kind": "feat", "key": "skilled", "name_uk": "Умілий (Skilled)"},
        "chosen": ["Athletics", "Fireball"],
        "options": [
            {"name_en": "Athletics", "name_uk": "Атлетика", "text_en": ""},
            {"name_en": "Fireball", "name_uk": "Вогняна куля", "text_en": "Boom.", "level": 3},
        ],
    }
    [line] = class_choice_items(skills)
    assert line["title"] == "Умілий (Skilled): Навички"
    assert line["blocks"] == [{"kind": "p", "text": "Атлетика (Athletics), Вогняна куля (Fireball)"}]
    assert class_choice_items({**skills, "chosen": []}) == []


def test_attack_rows_list_cantrips_spells_and_feature_actions() -> None:
    """«Атаки й заговори» на друці — як вкладка «Дії»: зброя, заговори, дії вмінь, закляття з уроном."""
    from dndsheet.characters.api.print_view import attack_rows

    dagger = {"name_en": "Кинджал", "base_name_en": "Dagger", "attack_bonus": 4, "damage": "1d4+2 piercing"}
    dagger |= {"range": "20/60 feet", "notes": "Finesse, light"}
    sheet = {
        "attacks": [dagger, dict(dagger)],
        "spellcasting": {"classes": [{"key": "warlock", "attack_bonus": 5, "save_dc": 13, "prepares": False}]},
        "spells": [
            {"name_en": "Eldritch Blast", "name_uk": "Містичний розряд", "level": 0, "class_key": "warlock"}
            | {"attack_roll": True, "damage": {"dice": "1d10+3", "type": "force"}, "range": "120 feet"}
            | {"casting_time": "1 action", "note": "Болісний розряд (Agonizing Blast): +3 до урону кожного променя"},
            {"name_en": "Hex", "name_uk": "Прокляття", "level": 1, "class_key": "warlock", "prepared": False}
            | {"damage": {"dice": "1d6", "type": "necrotic"}, "range": "90 feet", "casting_time": "1 bonus action"},
            {"name_en": "Shield", "level": 1, "class_key": "warlock", "casting_time": "1 reaction", "range": "Self"},
            {"name_en": "Fireball", "level": 3, "class_key": "wizard", "save": "dex", "damage": {"dice": "8d6"}},
        ],
        "effect_actions": [
            {"kind": "action", "name": "Прокляття хексблейда", "activation": "bonus", "range": "30 фт"}
            | {"attack_bonus": None, "save": None, "damage": None},
            {"kind": "feature", "name": "Не дія", "activation": "other"},
        ],
    }
    rows = attack_rows(sheet, lambda name: {"title": name, "en": ""})
    titles = [row["title"] for row in rows]
    assert titles == ["Кинджал ×2", "Містичний розряд", "Прокляття хексблейда", "Прокляття"]
    assert rows[0]["en"] == "Dagger"
    blast = rows[1]
    assert (blast["bonus"], blast["damage"], blast["range"]) == ("+5", "1d10+3 силове поле", "120 фт")
    assert blast["notes"].startswith("заговір; Болісний розряд")
    assert rows[2] == {"title": "Прокляття хексблейда", "en": "", "bonus": "—", "damage": "—"} | {
        "range": "30 фт",
        "notes": "бонусна дія",
    }
    assert rows[3]["notes"] == "закляття 1 рівня; 1 бонусна дія"
    # Закляття класу, що готує, без підготовки — не на аркуші; рятунок — «КС».
    sheet["spellcasting"]["classes"].append({"key": "wizard", "save_dc": 15, "prepares": True})
    sheet["spells"][3]["prepared"] = True
    assert attack_rows(sheet, lambda name: {"title": name, "en": ""})[-1]["bonus"] == "КС 15"
