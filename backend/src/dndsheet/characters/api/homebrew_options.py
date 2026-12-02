"""Види й підраси з каталогу homebrew на кроці «Вид» візарда.

Власник: «весь каталог, але хомбрю нижче за офіційні і з позначкою хомбрю». Тож тут:

- рядки `GET /api/v1/dnd/catalog?kind=species` (лише назви) + записи тих версій (числа й текст);
- базовий вид з homebrew — у кінці списку видів; підраса виду dnd («halfling») — у кінці підрас того
  виду; підраса виду з homebrew — під ним, лише якщо посилається саме на цю його версію;
- кожен рядок несе `homebrew` (ключ, система правил) і подяку за відкритий матеріал.

homebrew не відповідає — крок показує лише книги (`homebrew_status: unavailable`), а не падає.
Запис, що не пройшов контракт, просто не показується (у журналі — попередження).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from dndsheet.characters.api.serializers import homebrew_credit
from dndsheet.characters.domain import starting_equipment
from dndsheet.characters.domain.homebrew_rules import HomebrewSnapshot
from dndsheet.compendium.api.serializers import background_mechanics_full, species_mechanics_full
from dndsheet.compendium.domain import homebrew
from dndsheet.compendium.infrastructure.homebrew_library import (
    DEFAULT_SYSTEM,
    CatalogItem,
    HomebrewLibrary,
    HomebrewUnavailable,
)
from dndsheet.shared.errors import ValidationError

log = logging.getLogger(__name__)

#: Скільки записів тягнути з homebrew одночасно, коли кеш ще порожній.
WORKERS = 8
#: Опис виду — текст запису до першого розділу-вміння («### Спори (1-й рівень)»).
FIRST_SECTION = re.compile(r"\n#{2,4} ")


#: Абзац-риса книги: «**Темний зір.** Ви бачите…».
BOLD_TRAIT = re.compile(r"^\*\*(?P<name>[^*\n]+?)\.?\*\*\.?\s*(?P<text>.*)$", re.S)
PARAGRAPHS = re.compile(r"\n\s*\n")


def text_traits(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Вступ і риси з тексту, де кожна риса — абзац із жирною назвою; абзаци без назви після риси — її."""
    intro: list[str] = []
    traits: list[tuple[str, str]] = []
    for paragraph in PARAGRAPHS.split(text.strip()):
        found = BOLD_TRAIT.match(paragraph.strip())
        if found:
            traits.append((found["name"].strip(), found["text"].strip()))
        elif traits:
            name, body = traits[-1]
            traits[-1] = (name, f"{body}\n\n{paragraph.strip()}".strip())
        else:
            intro.append(paragraph.strip())
    return "\n\n".join(intro), traits


def system_note(game_system: str | None) -> str | None:
    """«Інша система: …» для запису не з 5e 2014 (як у подяці)."""
    if not game_system or game_system == DEFAULT_SYSTEM:
        return None
    return homebrew.SYSTEMS.get(game_system, f"Інша система: {game_system}")


def species_offer(
    library: HomebrewLibrary | None,
    own: Iterable[HomebrewSnapshot] = (),
    *,
    hidden: bool = False,
) -> tuple[str, list[tuple[HomebrewSnapshot, CatalogItem | None]]]:
    """`(стан, [(копія, рядок каталогу)])`: стани `ok`, `off` (homebrew не налаштовано), `unavailable`,
    `hidden` (гравець не ставив галочку «Показати homebrew» — каталог не питаємо).

    `own` — копії, уже обрані в чернетці: вони лишаються у списку, навіть якщо автор відтоді
    видав нову версію (рядок каталогу тоді — None).
    """
    found: dict[str, tuple[HomebrewSnapshot, CatalogItem | None]] = {
        snapshot.key: (snapshot, None) for snapshot in own if snapshot.category == "species"
    }
    if hidden:
        return "hidden", list(found.values())
    if library is None:
        return "off", list(found.values())
    try:
        items = library.catalog("species")
    except HomebrewUnavailable:
        log.warning("homebrew: каталог видів недоступний", exc_info=True)
        return "unavailable", list(found.values())

    def load(item: CatalogItem) -> tuple[HomebrewSnapshot, CatalogItem] | None:
        try:
            return HomebrewSnapshot.from_item(library.record(item.id, item.version)), item
        except (HomebrewUnavailable, ValidationError) as exc:
            log.warning("homebrew: вид %s не показано: %s", item.key, exc)
            return None

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for loaded in pool.map(load, [item for item in items if item.key not in found]):
            if loaded is not None:
                found[loaded[0].key] = loaded
    return "ok", list(found.values())


def species_payload(snapshot: HomebrewSnapshot, item: CatalogItem | None) -> dict[str, Any]:
    """Рядок виду для візарда в тій самій формі, що й види книг (`wizard_options._species_entry`)."""
    assert snapshot.species is not None  # noqa: S101 — категорія species завжди має механіку
    payload = species_mechanics_full(snapshot.species)
    record = snapshot.item.get("compendium") or {}
    text = str(record.get("text_uk") or record.get("text_en") or "").strip()
    payload["name_uk"] = snapshot.name_uk
    traits = [(feature.name, feature.text) for feature in homebrew.features(snapshot.data)]
    # Текст запису homebrew — українською; опис — до першого розділу-вміння (вміння — у `traits`).
    description = FIRST_SECTION.split("\n" + text, maxsplit=1)[0].strip()
    if not traits:
        # Відкриті матеріали (Open5e) пишуть риси абзацами «**Темний зір.** …», без features.
        description, traits = text_traits(description)
    payload["traits"] = [{"name_en": name, "name_uk": name, "text": body, "text_uk": body} for name, body in traits]
    payload["description"] = description
    payload["description_uk"] = description
    payload["text_lang"] = "uk"
    payload["text_from"] = None
    payload["subspecies_required"] = False
    payload["portrait"] = None
    # Подяка — поточна з каталогу (homebrew може її виправити без нової версії), інакше з копії.
    credit = item.credit if item is not None else snapshot.credit
    system = item.game_system if item is not None else (credit.game_system if credit else None)
    payload["homebrew"] = {"key": snapshot.key, "system": system_note(system)}
    payload["homebrew_credit"] = homebrew_credit(credit)
    return payload


def background_offer(
    library: HomebrewLibrary | None,
    own: Iterable[HomebrewSnapshot] = (),
    *,
    hidden: bool = False,
) -> tuple[str, list[tuple[HomebrewSnapshot, CatalogItem | None]]]:
    """Передісторії з каталогу homebrew (`kind=background`) — як `species_offer`: обрана лишається завжди."""
    found: dict[str, tuple[HomebrewSnapshot, CatalogItem | None]] = {
        snapshot.key: (snapshot, None) for snapshot in own if snapshot.category == "background"
    }
    if hidden:
        return "hidden", list(found.values())
    if library is None:
        return "off", list(found.values())
    try:
        items = library.catalog("background")
    except HomebrewUnavailable:
        log.warning("homebrew: каталог передісторій недоступний", exc_info=True)
        return "unavailable", list(found.values())

    def load(item: CatalogItem) -> tuple[HomebrewSnapshot, CatalogItem] | None:
        try:
            return HomebrewSnapshot.from_item(library.record(item.id, item.version)), item
        except (HomebrewUnavailable, ValidationError) as exc:
            log.warning("homebrew: передісторію %s не показано: %s", item.key, exc)
            return None

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for loaded in pool.map(load, [item for item in items if item.key not in found]):
            if loaded is not None:
                found[loaded[0].key] = loaded
    return "ok", sorted(found.values(), key=lambda pair: (pair[0].name_uk or pair[0].name_en).casefold())


def background_payload(snapshot: HomebrewSnapshot, item: CatalogItem | None) -> dict[str, Any]:
    """Передісторія з homebrew у формі книжкових (`wizard_options._background_options`) + вибір її ефектів."""
    from dndsheet.characters.domain.services.effect_modifiers import choice_free, choice_options  # noqa: PLC0415
    from dndsheet.compendium.domain.effects import Effects  # noqa: PLC0415

    assert snapshot.background is not None  # noqa: S101 — категорія background завжди має механіку
    payload = background_mechanics_full(snapshot.background)
    record = snapshot.item.get("compendium") or {}
    mechanics = snapshot.item.get("mechanics") or {}
    rows, money = starting_equipment.rows(mechanics.get("starting_equipment"))
    text = str(record.get("text_uk") or record.get("text_en") or "").strip()
    grants = ()
    if isinstance(snapshot.data.get("effects"), dict):
        try:
            grants = Effects.from_json(snapshot.data["effects"]).grants
        except ValueError:
            grants = ()
    credit = item.credit if item is not None else snapshot.credit
    system = item.game_system if item is not None else (credit.game_system if credit else None)
    payload.update(
        {
            "name_uk": snapshot.name_uk,
            "languages": list(snapshot.background.languages),
            # Текст автора — Markdown українською, з рисою й «Вибір за книгою» всередині.
            "description": text,
            "description_uk": text,
            "feature_text": "",
            "feature_uk": snapshot.background.feature_en,
            "feature_text_uk": None,
            "equipment": rows,
            "money": money,
            "choices": [
                {
                    "id": grant.id,
                    "kind": grant.kind,
                    "category": grant.get("category"),
                    "count": grant.get("choose", {}).get("count"),
                    "options": choice_options(grant),
                    **({"custom": True} if choice_free(grant) else {}),
                }
                for grant in grants
                if isinstance(grant.get("choose"), dict)
            ],
            "homebrew": {"key": snapshot.key, "system": system_note(system)},
            "homebrew_credit": homebrew_credit(credit),
        }
    )
    return payload


def merge_species(
    official: list[dict[str, Any]],
    offer: Iterable[tuple[HomebrewSnapshot, CatalogItem | None]],
) -> None:
    """Дописати види з homebrew до списку книг (на місці): базові — у кінець, підраси — до батьків."""
    loaded = list(offer)
    by_key: dict[str, dict[str, Any]] = {str(entry.get("key")): entry for entry in official}
    bases = sorted(
        (pair for pair in loaded if not pair[0].parent_key),
        key=lambda pair: (pair[0].name_uk or pair[0].name_en).casefold(),
    )
    for snapshot, item in bases:
        payload = species_payload(snapshot, item)
        payload["subspecies"] = []
        official.append(payload)
        by_key[snapshot.key] = payload
    subs = sorted(
        (pair for pair in loaded if pair[0].parent_key),
        key=lambda pair: (pair[0].name_uk or pair[0].name_en).casefold(),
    )
    for snapshot, item in subs:
        parent = by_key.get(str(snapshot.parent_key))
        if parent is None:
            # Батька немає у списку: вид dnd не з цього довідника або інша версія виду з homebrew.
            log.info("homebrew: підрасу %s не показано — немає батька %s", snapshot.key, snapshot.parent_key)
            continue
        parent.setdefault("subspecies", []).append(species_payload(snapshot, item))


# ---------------------------------------------------------------------------
# підкласи на підвищенні рівня
# ---------------------------------------------------------------------------


def subclass_offer(
    library: HomebrewLibrary | None,
    class_key: str,
) -> tuple[str, list[tuple[HomebrewSnapshot, CatalogItem]]]:
    """`(стан, [(копія, рядок каталогу)])` — підкласи класу з каталогу homebrew (`kind=subclass&class=…`)."""
    if library is None:
        return "off", []
    try:
        items = library.catalog("subclass", class_key)
    except (HomebrewUnavailable, ValueError):
        log.warning("homebrew: каталог підкласів %s недоступний", class_key, exc_info=True)
        return "unavailable", []

    def load(item: CatalogItem) -> tuple[HomebrewSnapshot, CatalogItem] | None:
        try:
            return HomebrewSnapshot.from_item(library.record(item.id, item.version)), item
        except (HomebrewUnavailable, ValidationError) as exc:
            log.warning("homebrew: підклас %s не показано: %s", item.key, exc)
            return None

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        loaded = [pair for pair in pool.map(load, items) if pair is not None]
    loaded.sort(key=lambda pair: (pair[0].name_uk or pair[0].name_en).casefold())
    return "ok", loaded


def subclass_option(snapshot: HomebrewSnapshot, item: CatalogItem, new_level: int) -> dict[str, Any]:
    """Підклас з homebrew у списку підвищення рівня — у тій самій формі, що й книжкові (`level_up._subclass_payload`)."""
    record = snapshot.item.get("compendium") or {}
    intro = FIRST_SECTION.split("\n" + str(record.get("text_uk") or record.get("text_en") or "").strip(), maxsplit=1)[
        0
    ]
    mode, spell_lines = homebrew.subclass_spell_lines(snapshot.data)
    return {
        "id": snapshot.key,
        "name_en": snapshot.name_en,
        "name_uk": snapshot.name_uk or snapshot.name_en,
        "source_id": "homebrew",
        "description": intro.strip(),
        "description_uk": intro.strip(),
        "features": [
            {
                "name_en": feature.name,
                "name_uk": feature.name,
                "level": feature.level,
                "new": feature.level == new_level,
                # Тексти homebrew короткі, а окремого запиту «опис підкласу» для них немає — даємо всі.
                "text": feature.text,
                "text_uk": feature.text,
            }
            for feature in homebrew.features(snapshot.data)
        ],
        "homebrew": {"key": snapshot.key, "system": system_note(item.game_system)},
        "homebrew_credit": homebrew_credit(item.credit),
        **(
            {"spells": {"mode": mode, "by_level": {str(level): names for level, names in spell_lines}}}
            if spell_lines
            else {}
        ),
    }


# ---------------------------------------------------------------------------
# риси з бібліотеки гравця на підвищенні рівня
# ---------------------------------------------------------------------------


def feat_option(entry: Any) -> dict[str, Any] | None:  # noqa: ANN401 — HomebrewEntry
    """Риса з бібліотеки гравця для кроку «Покращення»: назва, текст, подяка і що треба обрати (`choose`)."""
    from dndsheet.characters.domain.services.effect_modifiers import choice_free, choice_options  # noqa: PLC0415
    from dndsheet.compendium.domain.effects import Effects  # noqa: PLC0415

    try:
        snapshot = HomebrewSnapshot.from_item(entry.item)
    except ValidationError as exc:
        log.warning("homebrew: рису %s не показано: %s", entry.key, exc)
        return None
    choices = []
    raw = snapshot.data.get("effects")
    if isinstance(raw, dict):
        try:
            grants = Effects.from_json(raw).grants
        except ValueError:
            grants = ()
        choices = [
            {
                "id": grant.id,
                "kind": grant.kind,
                "count": grant.get("choose", {}).get("count"),
                "options": choice_options(grant),
                **({"custom": True} if choice_free(grant) else {}),
            }
            for grant in grants
            if isinstance(grant.get("choose"), dict)
        ]
    record = snapshot.item.get("compendium") or {}
    return {
        "key": snapshot.key,
        "name": snapshot.name_uk or snapshot.name_en,
        "name_en": snapshot.name_en,
        "text": str(record.get("text_uk") or record.get("text_en") or ""),
        "prerequisite": snapshot.data.get("prerequisite"),
        "choices": choices,
        "homebrew": {
            "key": snapshot.key,
            "system": system_note((snapshot.credit.game_system if snapshot.credit else None)),
        },
        "homebrew_credit": homebrew_credit(snapshot.credit),
    }


def feat_offer(status: str, entries: Iterable[Any]) -> dict[str, Any]:  # noqa: ANN401
    """`{"status", "options"}` — риси бібліотеки гравця (стани як у `_homebrew_library`)."""
    options = [option for entry in entries if entry.category == "feat" and (option := feat_option(entry))]
    options.sort(key=lambda item: item["name"].casefold())
    return {"status": status, "options": options}
