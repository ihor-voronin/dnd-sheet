"""HTTP підвищення рівня на справжньому корпусі.

Перевіряється не лише домен: план мусить принести з книг підкласи й
закляття, а застосування — повернути оновлений лист із новим рівнем.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from dndsheet.api.app import create_app
from fastapi.testclient import TestClient

DATA_DIR = Path(__file__).resolve().parent / "_tmp_level_up_api"


@pytest.fixture(scope="module")
def data_dir() -> Path:
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    DATA_DIR.mkdir(parents=True)
    try:
        yield DATA_DIR
    finally:
        shutil.rmtree(DATA_DIR, ignore_errors=True)


@pytest.fixture(scope="module")
def client(data_dir: Path) -> TestClient:
    previous = os.environ.get("DNDSHEET_DATA_DIR")
    os.environ["DNDSHEET_DATA_DIR"] = str(data_dir)
    try:
        app = create_app()
    finally:
        if previous is None:
            os.environ.pop("DNDSHEET_DATA_DIR", None)
        else:
            os.environ["DNDSHEET_DATA_DIR"] = previous
    if not app.state.golden_cases:
        pytest.skip("немає корпусу механік")
    # Еталонний Воїн 1 зберігається як звичайний персонаж: далі з ним працює
    # та сама пара ендпоінтів, що й з персонажем гравця.
    fighter = next(case for case in app.state.golden_cases if case.key == "fighter-1")
    app.state.characters.save(replace(fighter.character, id="level-up-fighter"))
    return TestClient(app)


def test_plan_explains_what_the_level_gives(client: TestClient) -> None:
    """План показує не лише назви: текст правила, переклад і повний шлях підкласу."""
    payload = client.get("/api/v1/characters/level-up-fighter/level-up").json()
    fighter = next(plan for plan in payload["plans"] if plan["class_key"] == "fighter")

    action_surge = next(item for item in fighter["features"] if item["name_en"] == "Action Surge")
    # Оригінал книги — для звірки, переклад — для читання.
    assert action_surge["text"]
    assert action_surge["name_uk"] == "Приплив сил"
    assert action_surge["text_uk"]

    # Воїн 2 → 3 обирає підклас: показуємо не лише сьогоднішнє вміння, а весь
    # шлях спеціалізації — щоб вибір був свідомий.
    case = next(case for case in client.app.state.golden_cases if case.key == "fighter-1")
    second = replace(
        case.character,
        id="level-up-fighter-2",
        classes=[replace(case.character.classes[0], level=2)],
    )
    client.app.state.characters.save(second)
    plan_payload = client.get("/api/v1/characters/level-up-fighter-2/level-up").json()
    plan = next(item for item in plan_payload["plans"] if item["class_key"] == "fighter")
    assert plan["new_level"] == 3
    champion = next(option for option in plan["subclass"]["options"] if option["name_en"] == "Champion")
    levels = {item["level"] for item in champion["features"]}
    assert 3 in levels and max(levels) > 3, "видно, що спеціалізація дасть далі"
    improved = next(item for item in champion["features"] if item["name_en"] == "Improved Critical")
    assert improved["level"] == 3
    assert improved["new"] is True
    assert improved["text"], "текст саме того вміння, яке обирають зараз"


def test_subclass_features_have_ukrainian_texts() -> None:
    """Повнота шару підкласів: назва й текст кожної особливості перекладені."""
    from dndsheet.characters.api import subclasses_uk
    from dndsheet.characters.api.features import subclass_features
    from dndsheet.compendium.infrastructure.factory import build_service

    service = build_service()
    missing: list[str] = []
    checked = 0
    for definition in service.class_definitions():
        for entry in service.subclasses(definition.name_en):
            for item in subclass_features(service, entry.id):
                checked += 1
                if not subclasses_uk.name_uk(item["name_en"]):
                    missing.append(f"{entry.name_en}: назва {item['name_en']}")
                if item["description"] and not subclasses_uk.text_uk(item["description"]):
                    missing.append(f"{entry.name_en}: {item['name_en']}")

    assert checked > 500, "підкласів має бути багато — інакше перевірка нічого не варта"
    assert not missing, f"без перекладу: {missing[:10]}"


def test_plan_features_have_ukrainian_texts_from_every_book() -> None:
    """Текст уміння для плану — з усіх книг класу й з урахуванням підписів.

    Опційні вміння TCoE («Metamagic Options», «Harness Divine Power») є лише
    в TCoE, а індекс механік іноді склеює назви («Channel Divinity: …») чи
    додає дужки («Destroy Undead (CR 1/2)»). План мусить знайти текст і
    переклад для кожного такого рядка, інакше екран підвищення рівня показує
    «тексту немає».
    """
    from dndsheet.characters.api import classes_uk
    from dndsheet.characters.api.features import class_texts_all, feature_text_for
    from dndsheet.compendium.infrastructure.factory import build_service

    service = build_service()
    sorcerer = class_texts_all(service, "sorcerer")
    optional = feature_text_for("Metamagic Options", sorcerer)
    assert optional, "опційне вміння TCoE має текст"
    assert classes_uk.text_uk(optional), "і переклад"

    cleric = class_texts_all(service, "cleric")
    harness = feature_text_for("Channel Divinity: Harness Divine Power", cleric)
    assert harness and "Harness Divine Power" not in harness.splitlines()[0]
    assert classes_uk.text_uk(harness), "склеєна назва теж знаходить переклад"

    destroyed = feature_text_for("Destroy Undead (CR 1/2)", cleric)
    assert destroyed, "дужки з CR не заважають знайти розділ"


def test_plan_for_saved_character(client: TestClient) -> None:
    response = client.get("/api/v1/characters/level-up-fighter/level-up")
    assert response.status_code == 200
    payload = response.json()

    assert payload["total_level"] == 1
    assert payload["can_level_up"] is True
    plans = {plan["class_key"]: plan for plan in payload["plans"]}
    assert plans["fighter"]["new_level"] == 2
    assert plans["fighter"]["allowed"] is True
    assert plans["fighter"]["hp"]["average"] > 0
    assert "Action Surge" in [item["name_en"] for item in plans["fighter"]["features"]]
    # Новий клас мусить показати вимоги мультикласу, а не мовчазний нуль.
    wizard = plans["wizard"]
    assert wizard["is_new_class"] is True
    assert wizard["requirements"]
    if not wizard["allowed"]:
        assert wizard["blocked_reason"]


def test_level_up_returns_new_sheet(client: TestClient) -> None:
    before = client.get("/api/v1/characters/level-up-fighter").json()["sheet"]
    response = client.post(
        "/api/v1/characters/level-up-fighter/level-up",
        json={
            "class_key": "fighter",
            "hp": {"mode": "average"},
            "version": before["character"]["version"],
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["sheet"]["character"]["total_level"] == 2
    assert payload["level_up"]["hp_max_after"] > payload["level_up"]["hp_max_before"]
    assert payload["sheet"]["hit_points"]["maximum"] == payload["level_up"]["hp_max_after"]
    # Лист одразу показує нове вміння класу.
    names = [item["name_en"] for item in payload["sheet"]["features"]]
    assert "Action Surge" in names


def test_report_shows_hit_points_after_the_gain(client: TestClient) -> None:
    """Пораненому персонажу рівень додає хіти й до поточних — і звіт показує саме їх."""
    fighter = next(case for case in client.app.state.golden_cases if case.key == "fighter-1")
    client.app.state.characters.save(replace(fighter.character, id="level-up-hurt"))
    version = client.get("/api/v1/characters/level-up-hurt").json()["sheet"]["character"]["version"]
    hurt = client.patch("/api/v1/characters/level-up-hurt", json={"hp": {"damage": 4}, "version": version}).json()
    current = hurt["sheet"]["hit_points"]["current"]

    response = client.post(
        "/api/v1/characters/level-up-hurt/level-up",
        json={"class_key": "fighter", "hp": {"mode": "average"}, "version": hurt["version"]},
    )
    assert response.status_code == 200, response.text
    report = response.json()["level_up"]
    gain = report["hp_max_after"] - report["hp_max_before"]
    assert report["hp_current_before"] == current
    assert report["hp_current_after"] == current + gain
    assert response.json()["sheet"]["hit_points"]["current"] == report["hp_current_after"]


def test_stale_version_conflicts(client: TestClient) -> None:
    response = client.post(
        "/api/v1/characters/level-up-fighter/level-up",
        json={"class_key": "fighter", "version": 1},
    )
    assert response.status_code == 409


def test_unknown_class_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/characters/level-up-fighter/level-up",
        json={"class_key": "нічого-такого"},
    )
    assert response.status_code == 404


def test_subclass_choice_comes_from_books(client: TestClient) -> None:
    """На 3 рівні план приносить підкласи з корпусу, а не порожній список."""
    # Спершу піднімаємо до 2 рівня, якщо ще не піднято.
    sheet = client.get("/api/v1/characters/level-up-fighter").json()["sheet"]
    while sheet["character"]["total_level"] < 2:
        response = client.post(
            "/api/v1/characters/level-up-fighter/level-up",
            json={"class_key": "fighter", "version": sheet["character"]["version"]},
        )
        assert response.status_code == 200, response.text
        sheet = response.json()["sheet"]

    plan = client.get("/api/v1/characters/level-up-fighter/level-up").json()["plans"]
    fighter = next(item for item in plan if item["class_key"] == "fighter")
    if fighter["new_level"] != 3:
        pytest.skip("персонаж уже вище 2 рівня")
    assert fighter["subclass"]["required"] is True
    options = fighter["subclass"]["options"]
    assert options, "у корпусі мусять бути підкласи Воїна"
    assert all("/subclass/" in item["id"] for item in options)

    response = client.post(
        "/api/v1/characters/level-up-fighter/level-up",
        json={
            "class_key": "fighter",
            "subclass_key": options[0]["id"],
            "version": sheet["character"]["version"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["sheet"]["character"]["classes"][0]["subclass"] == options[0]["id"]


def test_twenty_level_character_cannot_grow(client: TestClient) -> None:
    fighter = next(case for case in client.app.state.golden_cases if case.key == "fighter-1")
    twenty = replace(
        fighter.character,
        id="level-up-twenty",
        classes=[replace(fighter.character.classes[0], level=20)],
    )
    client.app.state.characters.save(twenty)

    payload = client.get("/api/v1/characters/level-up-twenty/level-up").json()
    assert payload["total_level"] == 20
    assert payload["can_level_up"] is False
    assert payload["plans"] == []


def test_ignored_requirements_are_marked_on_the_sheet(client: TestClient) -> None:
    """Галочка «ігнорувати вимоги» додає клас і лишає слід на листі."""
    from dndsheet.shared.kernel import Ability, AbilityScore

    fighter = next(case for case in client.app.state.golden_cases if case.key == "fighter-1")
    # Усі 10: не виконано ні вимоги мага (INT 13), ні навіть Воїна (STR 13).
    weak = replace(
        fighter.character,
        id="level-up-no-requirements",
        abilities={ability: AbilityScore(10) for ability in Ability},
    )
    client.app.state.characters.save(weak)

    plan = next(
        item
        for item in client.get("/api/v1/characters/level-up-no-requirements/level-up").json()["plans"]
        if item["class_key"] == "wizard"
    )
    assert plan["allowed"] is False
    assert plan["requirements"]

    blocked = client.post(
        "/api/v1/characters/level-up-no-requirements/level-up",
        json={"class_key": "wizard"},
    )
    assert blocked.status_code == 422

    response = client.post(
        "/api/v1/characters/level-up-no-requirements/level-up",
        json={"class_key": "wizard", "ignore_requirements": True},
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["level_up"]["requirements_ignored"] is True
    assert payload["level_up"]["ignored_requirements"] == plan["requirements"]
    classes = {item["key"]: item for item in payload["sheet"]["character"]["classes"]}
    assert classes["wizard"]["requirements_ignored"] is True
    assert classes["fighter"]["requirements_ignored"] is False
    waivers = payload["sheet"]["character"]["multiclass_waivers"]
    assert [item["class_key"] for item in waivers] == ["wizard"]
    assert waivers[0]["requirements"] == plan["requirements"]


def test_multiclass_learns_spells_of_its_own_level(client: TestClient) -> None:
    """Маг 4 / чаклун 5 / жрець 5: спільні комірки до 5 рівня, але кожен клас
    вчить закляття як єдиний (PHB, p. 164) — чаклун 6 лише до 3 рівня."""
    from dndsheet.characters.domain.character import Character
    from dndsheet.characters.domain.class_level import CharacterClass
    from dndsheet.shared.kernel import Ability, AbilityScore

    app = client.app
    scores = {"str": 8, "dex": 12, "con": 14, "int": 16, "wis": 14, "cha": 15}
    character = Character(
        id="level-up-multi",
        name="Сайлас",
        abilities={Ability(key): AbilityScore(value) for key, value in scores.items()},
        rules=app.state.rules,
        species_key="human",
        background_key="sage",
        classes=[
            CharacterClass(class_key="wizard", level=4, subclass_key="phb-2014/subclass/school-of-evocation"),
            CharacterClass(class_key="warlock", level=5, subclass_key="phb-2014/subclass/the-fiend"),
            CharacterClass(class_key="cleric", level=5, subclass_key="phb-2014/subclass/life-domain"),
        ],
    )
    app.state.characters.save(character)
    plans = {
        plan["class_key"]: plan for plan in client.get("/api/v1/characters/level-up-multi/level-up").json()["plans"]
    }
    assert plans["warlock"]["max_spell_level"] == 3
    assert plans["wizard"]["max_spell_level"] == 3
    assert plans["cleric"]["max_spell_level"] == 3


def _warlock_four(client: TestClient, character_id: str) -> None:
    """Чаклун 4 з двома викликами: 5 рівень дає третій (PHB, p. 106)."""
    from dndsheet.characters.domain.character import Character
    from dndsheet.characters.domain.class_level import CharacterClass
    from dndsheet.characters.domain.spells import KnownSpell
    from dndsheet.shared.kernel import Ability, AbilityScore

    scores = {"str": 10, "dex": 14, "con": 14, "int": 10, "wis": 12, "cha": 16}
    client.app.state.characters.save(
        Character(
            id=character_id,
            name="Кетхар",
            abilities={Ability(key): AbilityScore(value) for key, value in scores.items()},
            rules=client.app.state.rules,
            species_key="half-elf",
            background_key="sage",
            classes=[CharacterClass(class_key="warlock", level=4, subclass_key="phb-2014/subclass/the-fiend")],
            class_choices={"warlock:Eldritch Invocations": ("Agonizing Blast", "Repelling Blast")},
            # Обидва виклики вимагають заговору «Містичний розряд».
            spells=(KnownSpell(name_en="Eldritch Blast", level=0, class_key="warlock"),),
        )
    )


def test_plan_offers_new_invocation_with_texts(client: TestClient) -> None:
    """Рівень, що додає виклик, показує групу з описами варіантів українською."""
    _warlock_four(client, "level-up-warlock-plan")
    plans = {
        plan["class_key"]: plan
        for plan in client.get("/api/v1/characters/level-up-warlock-plan/level-up").json()["plans"]
    }
    groups = {group["key"]: group for group in plans["warlock"]["class_choices"]}
    group = groups["warlock:Eldritch Invocations"]
    assert group["slots"] == 3
    assert group["group_uk"] == "Містичні виклики"
    assert group["chosen"] == ["Agonizing Blast", "Repelling Blast"]
    options = {option["name_en"]: option for option in group["options"]}
    assert options["Agonizing Blast"]["name_uk"]
    assert options["Agonizing Blast"]["text_uk"]
    # Передумова «Level 5 Warlock» рахується вже для нового рівня.
    assert not options["Mire the Mind"]["locked"]
    # Рівень, що не додає виборів, групи не показує.
    assert "class_choices" in plans["wizard"]
    assert not any(group["key"].startswith("warlock:") for group in plans["wizard"]["class_choices"])


def test_level_up_saves_new_invocation(client: TestClient) -> None:
    _warlock_four(client, "level-up-warlock-pick")
    version = client.get("/api/v1/characters/level-up-warlock-pick").json()["sheet"]["character"]["version"]
    picked = ["Agonizing Blast", "Repelling Blast", "Mire the Mind"]
    response = client.post(
        "/api/v1/characters/level-up-warlock-pick/level-up",
        json={
            "class_key": "warlock",
            "hp": {"mode": "average"},
            "version": version,
            # 4 рівень ще не взяв покращення — його просять разом із 5.
            "ability_increases": {"cha": 2},
            "class_choices": {"warlock:Eldritch Invocations": picked},
        },
    )
    assert response.status_code == 200, response.text
    sheet = response.json()["sheet"]
    group = next(group for group in sheet["class_choices"] if group["key"] == "warlock:Eldritch Invocations")
    assert group["chosen"] == picked
    assert sheet["character"]["total_level"] == 5


def test_bad_choice_cancels_the_level(client: TestClient) -> None:
    """Невідомий виклик — 422, і рівень не взято: вибори зберігаються разом із рівнем."""
    _warlock_four(client, "level-up-warlock-bad")
    version = client.get("/api/v1/characters/level-up-warlock-bad").json()["sheet"]["character"]["version"]
    response = client.post(
        "/api/v1/characters/level-up-warlock-bad/level-up",
        json={
            "class_key": "warlock",
            "hp": {"mode": "average"},
            "version": version,
            "ability_increases": {"cha": 2},
            "class_choices": {"warlock:Eldritch Invocations": ["Agonizing Blast", "Repelling Blast", "Nope"]},
        },
    )
    assert response.status_code == 422, response.text
    after = client.get("/api/v1/characters/level-up-warlock-bad").json()["sheet"]
    assert after["character"]["total_level"] == 4
    malformed = client.post(
        "/api/v1/characters/level-up-warlock-bad/level-up",
        json={"class_key": "warlock", "version": version, "class_choices": ["Nope"]},
    )
    assert malformed.status_code == 422


def test_agonizing_blast_adds_charisma_to_eldritch_blast(client: TestClient) -> None:
    """Болісний розряд: урон Містичного розряду на листі вже з Харизмою (PHB, p. 110)."""
    _warlock_four(client, "agonizing-sheet")
    sheet = client.get("/api/v1/characters/agonizing-sheet").json()["sheet"]
    [blast] = [spell for spell in sheet["spells"] if spell["name_en"] == "Eldritch Blast"]
    assert blast["damage"]["dice"] == "1d10+4"  # Харизма 16 + 2 півельфа
    assert "Болісний розряд" in blast["note"]


def _choice_groups(client: TestClient, character_id: str, class_key: str, subclass: str, level: int) -> dict:
    from dndsheet.characters.domain.character import Character
    from dndsheet.characters.domain.class_level import CharacterClass
    from dndsheet.shared.kernel import Ability, AbilityScore

    client.app.state.characters.save(
        Character(
            id=character_id,
            name="Тест",
            abilities={Ability(key): AbilityScore(14) for key in ("str", "dex", "con", "int", "wis", "cha")},
            rules=client.app.state.rules,
            species_key="human",
            background_key="sage",
            classes=[CharacterClass(class_key=class_key, level=level, subclass_key=subclass)],
        )
    )
    sheet = client.get(f"/api/v1/characters/{character_id}").json()["sheet"]
    return {group["group"]: group for group in sheet["class_choices"]}


def test_subclass_choices_carry_their_section_texts(client: TestClient) -> None:
    """Здобич мисливця й тотеми: опис варіанта — розділ тексту підкласу, українською."""
    hunter = _choice_groups(client, "choices-hunter", "ranger", "phb-2014/subclass/hunter", 15)
    prey = {option["name_en"]: option for option in hunter["Hunter's Prey"]["options"]}
    assert prey["Colossus Slayer"]["name_uk"] == "Убивця колосів"
    assert "1d8" in prey["Colossus Slayer"]["text_en"]
    assert prey["Colossus Slayer"]["text_uk"]

    totem = _choice_groups(client, "choices-totem", "barbarian", "phb-2014/subclass/path-of-the-totem-warrior", 14)
    assert all(option["text_uk"] for option in totem["Totem Spirit"]["options"])
    # Тексту аспекту (6 рівень) у корпусі немає — чужого (3 рівня) теж не показуємо.
    assert not any(option["text_en"] for option in totem["Aspect of the Beast"]["options"])

    dragon = _choice_groups(client, "choices-dragon", "sorcerer", "phb-2014/subclass/draconic-bloodline", 1)
    names = {option["name_en"]: option["name_uk"] for option in dragon["Dragon Ancestor"]["options"]}
    assert names["Brass (fire)"] == "Латунний (вогонь)"


def test_spell_choices_carry_ukrainian_texts(client: TestClient) -> None:
    """Магічні таємниці барда: варіанти-закляття з описом українською, як у вкладці «Закляття»."""
    bard = _choice_groups(client, "choices-bard", "bard", None, 10)
    options = {option["name_en"]: option for option in bard["Magical Secrets"]["options"]}
    assert options["Fireball"]["text_uk"]
