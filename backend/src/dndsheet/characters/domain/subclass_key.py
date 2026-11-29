"""Ключ підкласу: персонаж зберігає id з довідника (`xgte/subclass/the-hexblade`).

Асистенти й люди пишуть коротше: `the-hexblade`, `hexblade`, `The Hexblade`. Якщо
коротка форма однозначно вказує на один id класу, приймаємо її й зберігаємо id.
"""

from __future__ import annotations

from collections.abc import Iterable

from dndsheet.shared.errors import ValidationError


def _forms(entry_id: str) -> set[str]:
    slug = entry_id.rsplit("/", 1)[-1].casefold()
    forms = {entry_id.casefold(), slug, slug.replace("-", " ")}
    if slug.startswith("the-"):
        forms |= {slug[4:], slug[4:].replace("-", " ")}
    return forms


def resolve_subclass_key(raw: str, known: Iterable[str], *, label: str) -> str:
    """Id підкласу з довідника для `raw`; `ValidationError`, якщо такого немає або їх кілька."""
    wanted = " ".join(raw.strip().casefold().split())
    ids = tuple(known)
    exact = [entry_id for entry_id in ids if entry_id.casefold() == wanted]
    if exact:
        return exact[0]
    matches = [
        entry_id for entry_id in ids if wanted in _forms(entry_id) or wanted.replace(" ", "-") in _forms(entry_id)
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValidationError(f"підклас {raw!r} неоднозначний: {', '.join(matches)}")
    raise ValidationError(f"невідомий підклас {raw!r} для класу {label!r}")
