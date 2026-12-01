"""Ефекти книжкових записів: шар `content/effects/<джерело>/<категорія>.jsonl` (docs/effects.md).

Корпус перезбирається з сирих джерел, а ключі `data` в ньому перевіряються точно, тож ефекти книг живуть поруч,
як шари перекладів: рядок `{"id": "<id запису довідника>", "effects": {…}, "item_base"?: {…}, "magic_bonus"?: n}`.

Той самий предмет буває в кількох книгах (`basic-rules-2014/item/cloak-of-protection` і `dmg-2014/…`): якщо для
точного id рядка немає, береться рядок тієї ж категорії з тим самим слагом.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dndsheet.compendium.domain.effects import Effects
from dndsheet.compendium.infrastructure.jsonl_corpus import default_content_dir

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BookEffects:
    """Що дає книжковий запис: ефекти й, для предмета, база та магічний бонус."""

    id: str
    effects: Effects
    item_base: Mapping[str, Any] | None = None
    magic_bonus: int = 0


def default_effects_dir() -> Path:
    return default_content_dir() / "effects"


def _alias(entry_id: str) -> str:
    """`dmg-2014/item/cloak-of-protection` → `item/cloak-of-protection`."""
    parts = entry_id.strip().casefold().split("/")
    return "/".join(parts[-2:]) if len(parts) >= 2 else entry_id.casefold()


class BookEffectsOverlay:
    """Шар ефектів, завантажений ліниво; хибний рядок відкидається з попередженням."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else default_effects_dir()
        self._lock = threading.Lock()
        self._by_id: dict[str, BookEffects] | None = None
        self._by_alias: dict[str, BookEffects] = {}

    def lookup(self, entry_id: str | None) -> BookEffects | None:
        if not entry_id:
            return None
        self._ensure_loaded()
        assert self._by_id is not None  # noqa: S101 — щойно завантажено
        key = entry_id.strip().casefold()
        return self._by_id.get(key) or self._by_alias.get(_alias(key))

    def __len__(self) -> int:
        self._ensure_loaded()
        return len(self._by_id or {})

    def _ensure_loaded(self) -> None:
        if self._by_id is not None:
            return
        with self._lock:
            if self._by_id is not None:
                return
            by_id: dict[str, BookEffects] = {}
            by_alias: dict[str, BookEffects] = {}
            for path in sorted(self.root.glob("*/*.jsonl")) if self.root.is_dir() else ():
                for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                    if not line.strip():
                        continue
                    try:
                        row = _row(json.loads(line))
                    except (ValueError, TypeError, KeyError) as exc:
                        log.warning("ефекти: %s:%d відкинуто: %s", path.name, number, exc)
                        continue
                    by_id[row.id] = row
                    by_alias.setdefault(_alias(row.id), row)
            self._by_alias = by_alias
            self._by_id = by_id


def _row(raw: Any) -> BookEffects:  # noqa: ANN401 — рядок JSONL
    if not isinstance(raw, Mapping) or not isinstance(raw.get("id"), str):
        raise ValueError("рядок без id")
    bonus = raw.get("magic_bonus", 0)
    if isinstance(bonus, bool) or not isinstance(bonus, int) or not 0 <= bonus <= 3:
        raise ValueError("magic_bonus 0–3")
    base = raw.get("item_base")
    return BookEffects(
        id=raw["id"].strip().casefold(),
        effects=Effects.from_json(raw["effects"]),
        item_base=dict(base) if isinstance(base, Mapping) else None,
        magic_bonus=bonus,
    )
