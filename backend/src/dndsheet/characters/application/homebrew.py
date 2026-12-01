"""Запис з homebrew.voronin.app → копія в персонажі (docs/homebrew.md).

Перша версія — на листі, без майстра створення: запис стає тим, що лист уже вміє показувати й
рахувати, з ключем версії `hb:<id>@<n>`, щоб було видно, звідки й яка версія:

* закляття → власне закляття поза класом (школа, час, дистанція, тривалість, компоненти — з `data`);
* предмет → предмет інвентаря з текстом автора в нотатках;
* решта (клас, підклас, вид, передісторія, риса, опційне вміння) → власне вміння з текстом автора,
  а кожне вміння «N разів до відпочинку» з `data.homebrew.features` — окреме власне вміння з
  лічильником, який відновлюють відпочинки.

Правила з тексту нічого не виводять: як і власні записи гравця, homebrew не змінює чисел листа.
Персонаж тримає саме цю копію: зміни автора чи видалення запису на homebrew його не ламають.
Відкритий матеріал (OGL, CC-BY) приходить із подякою — вона лягає в кожен рядок копії разом із текстом.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from dndsheet.characters.domain.custom_features import MAX_NAME, MAX_TEXT, CustomFeature
from dndsheet.characters.domain.inventory import InventoryItem, ItemKind
from dndsheet.characters.domain.spells import CUSTOM_META, MAX_META, OTHER_CLASS, KnownSpell
from dndsheet.compendium.domain import homebrew
from dndsheet.compendium.domain.entry import CompendiumEntry
from dndsheet.compendium.domain.homebrew import HomebrewCredit

#: Як категорію записати в «звідки» власного вміння.
CATEGORY_UK = {
    "class": "клас",
    "subclass": "підклас",
    "species": "вид",
    "background": "передісторія",
    "feat": "риса",
    "optionalfeature": "опційне вміння",
    "spell": "закляття",
    "item": "предмет",
}


@dataclass(frozen=True, slots=True)
class HomebrewAdditions:
    """Що з одного запису homebrew потрапляє в персонажа (ідентифікатори вмінь дає сервіс)."""

    features: tuple[CustomFeature, ...] = ()
    spells: tuple[KnownSpell, ...] = ()
    items: tuple[InventoryItem, ...] = ()


def homebrew_id(key: str | None) -> str | None:
    """`hb:hb-abc@3` → `hb-abc`: той самий запис будь-якої версії."""
    found = homebrew.VERSION_KEY.match(key or "")
    return found.group(1) if found else None


def additions(
    entry: CompendiumEntry, key: str, new_id: Callable[[], str], credit: HomebrewCredit | None = None
) -> HomebrewAdditions:
    """Копія запису `entry` (версії `key`) у тих формах, які знає лист; `credit` — подяка за відкритий матеріал."""
    name = _clip(entry.name_uk or entry.name_en, MAX_NAME)
    text = _clip(entry.text_uk or entry.text_en or "", MAX_TEXT)
    data = entry.data
    category = entry.category.value
    if category == "spell":
        return HomebrewAdditions(spells=(_spell(name, text, data, key, credit),))
    if category == "item":
        return HomebrewAdditions(
            items=(
                InventoryItem(
                    name_en=name, kind=ItemKind.GEAR, notes=text or None, homebrew=key, homebrew_credit=credit
                ),
            )
        )
    origin = f"homebrew · {CATEGORY_UK.get(category, category)}"
    features = [CustomFeature(id=new_id(), name=name, text=text, origin=origin, homebrew=key, homebrew_credit=credit)]
    for feature in homebrew.features(data):
        # Масштаб («proficiency_bonus», «cha_mod») рахує рівень персонажа — це прийде з вибором підкласу й
        # виду; поки текст запису вже є у першому вмінні, лічильник — лише для числа.
        if not isinstance(feature.uses, int) or feature.per is None:
            continue
        features.append(
            CustomFeature(
                id=new_id(),
                name=_clip(feature.name, MAX_NAME),
                origin=_clip(name, 120),
                level=feature.level,
                uses=feature.uses,
                recharge=feature.per,
                homebrew=key,
                homebrew_credit=credit,
            )
        )
    return HomebrewAdditions(features=tuple(features))


def _spell(name: str, text: str, data: Mapping[str, Any], key: str, credit: HomebrewCredit | None) -> KnownSpell:
    level = data.get("level")
    meta = {field: _clip(str(data.get(field) or ""), MAX_META) or None for field in CUSTOM_META}
    return KnownSpell(
        name_en=name,
        level=level if isinstance(level, int) and not isinstance(level, bool) and 0 <= level <= 9 else 0,
        class_key=OTHER_CLASS,
        custom=True,
        description=text or None,
        concentration=bool(data.get("concentration")),
        ritual=bool(data.get("ritual")),
        homebrew=key,
        homebrew_credit=credit,
        **meta,
    )


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


#: Де в персонажі живе копія: для підказки «є новіша версія».
WHERE_UK = {
    "feature": "уміння",
    "spell": "закляття",
    "item": "предмет",
    "species": "вид",
    "subclass": "підклас",
    "feat": "риса",
}


def copies(character: Any) -> list[dict[str, Any]]:  # noqa: ANN401 — Character
    """Копії homebrew у персонажі: ключ, id запису, версія, назва й де вона (без повторів за ключем)."""
    found: dict[str, dict[str, Any]] = {}

    def add(key: str | None, name: str, where: str) -> None:
        matched = homebrew.VERSION_KEY.match(key or "")
        if matched and key not in found:
            found[key] = {
                "key": key,
                "id": matched.group(1),
                "version": int(matched.group(2)),
                "name": name,
                "where": WHERE_UK.get(where, where),
            }

    for feature in character.custom_features:
        add(feature.homebrew, feature.name, "feature")
    for spell in character.spells:
        add(spell.homebrew, spell.name_en, "spell")
    for item in character.inventory.items:
        add(item.homebrew, item.name_en, "item")
    for snapshot in character.used_homebrew_rules:
        add(snapshot.key, snapshot.name_uk or snapshot.name_en, snapshot.category)
    return list(found.values())


def newer(copied: list[dict[str, Any]], latest: dict[str, int]) -> list[dict[str, Any]]:
    """Копії, для яких у бібліотеці гравця є новіша версія: `latest` — id → остання версія."""
    return [{**row, "latest": latest[row["id"]]} for row in copied if latest.get(row["id"], 0) > row["version"]]
