"""Вибір виду чи підраси з homebrew у візарді: ключ `hb:<id>@<n>` → копія запису в чернетці.

Каталог homebrew (`GET /api/v1/dnd/catalog`) дає лише назви; коли гравець обрав рядок, сервер бере
сам запис цієї версії (`GET /api/v1/dnd/entries/{id}?version=n`), перевіряє його за контрактом
(`HomebrewSnapshot.from_item`) і кладе копію в чернетку. Підраса на батькові з homebrew тягне й
батька тієї версії, на яку вона посилається (`data.homebrew.parent_version`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from dndsheet.characters.domain.homebrew_rules import HomebrewSnapshot, is_homebrew_key
from dndsheet.compendium.domain import homebrew
from dndsheet.shared.errors import NotFoundError, ValidationError


class RecordSource(Protocol):
    """Запис homebrew однієї версії; `NotFoundError` — його немає, `UnavailableError` — homebrew мовчить."""

    def record(self, entry_id: str, version: int) -> Mapping[str, Any]: ...


def split_key(key: str) -> tuple[str, int]:
    """`hb:hb-xxxxxxxxxx@3` → (`hb-xxxxxxxxxx`, 3)."""
    found = homebrew.VERSION_KEY.match(key)
    if found is None:
        raise ValidationError(f"недійсний ключ homebrew {key!r}")
    return found.group(1), int(found.group(2))


def fetch_snapshots(
    source: RecordSource | None,
    keys: Iterable[str | None],
    have: Iterable[HomebrewSnapshot] = (),
) -> list[HomebrewSnapshot]:
    """Копії для ключів homebrew з `keys` (і батьків підрас), яких ще немає серед `have`."""
    known = {snapshot.key for snapshot in have}
    fetched: list[HomebrewSnapshot] = []
    queue = [key for key in keys if key and is_homebrew_key(key)]
    while queue:
        key = queue.pop(0)
        if key in known:
            continue
        if source is None:
            raise ValidationError("homebrew на сайті вимкнено: оберіть вид із книг")
        entry_id, version = split_key(key)
        try:
            item = source.record(entry_id, version)
        except NotFoundError as exc:
            raise ValidationError(
                f"запису homebrew {entry_id} (версії {version}) уже немає серед відкритих — оберіть вид ще раз"
            ) from exc
        snapshot = HomebrewSnapshot.from_item(item)
        if snapshot.key != key:
            raise ValidationError(f"homebrew віддав {snapshot.key} замість {key}")
        known.add(key)
        fetched.append(snapshot)
        if snapshot.parent_key and is_homebrew_key(snapshot.parent_key):
            queue.append(snapshot.parent_key)
    return fetched
