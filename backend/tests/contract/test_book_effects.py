"""Шар ефектів книжкових записів (content/effects): кожен рядок за контрактом і не дублює закодованих правил."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from dndsheet.compendium.domain.effects import rule_problems

ROOT = Path(__file__).resolve().parents[3]
LAYER = ROOT / "content" / "effects"
CORPUS = ROOT / "content" / "compendium"
SCHEMA = json.loads((ROOT / "contract" / "effects.schema.json").read_text(encoding="utf-8"))
#: Записи, чиї правила dnd рахує за назвою (modifier_resolver, derived_stats): рядок шару подвоїв би число.
CODED = {"alert", "mobile", "tough", "observant", "medium-armor-master", "dragon-hide"}


def _rows() -> list[tuple[str, int, dict[str, Any]]]:
    rows = []
    for path in sorted(LAYER.glob("*/*.jsonl")):
        text = path.read_bytes()
        if text.startswith(b"\x00GITCRYPT"):
            continue  # не розблоковано
        for number, line in enumerate(text.decode("utf-8").splitlines(), start=1):
            if line.strip():
                rows.append((f"{path.parent.name}/{path.name}:{number}", number, json.loads(line)))
    return rows


ROWS = _rows()


def _validator(name: str) -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator({**SCHEMA, "$ref": f"#/$defs/{name}"})


@pytest.mark.skipif(not ROWS, reason="шар ефектів зашифровано або порожній")
def test_every_row_follows_the_contract() -> None:
    effects, item_base, magic_bonus = _validator("effects"), _validator("item_base"), _validator("magic_bonus")
    seen: set[str] = set()
    for where, _, row in ROWS:
        assert set(row) <= {"id", "effects", "item_base", "magic_bonus"}, where
        entry_id = row["id"]
        assert entry_id == entry_id.casefold() and entry_id not in seen, where
        seen.add(entry_id)
        source, category, slug = entry_id.split("/")
        assert where.startswith(f"{source}/{category}.jsonl"), f"{where}: рядок не в своєму файлі"
        effects.validate(row["effects"])
        if "item_base" in row:
            item_base.validate(row["item_base"])
        if "magic_bonus" in row:
            magic_bonus.validate(row["magic_bonus"])
        record = {"category": category, "data": {k: v for k, v in row.items() if k != "id"}}
        assert rule_problems(record, overlay=True) == [], where
        if category == "item":
            assert "active" in row["effects"], f"{where}: предмет має назвати, коли діє (carried/equipped/attuned)"
        assert slug not in CODED, f"{where}: {slug} уже рахується кодом — рядок подвоїв би число"


@pytest.mark.skipif(not ROWS or not (CORPUS / "dmg-2014" / "item.jsonl").is_file(), reason="немає корпусу")
def test_every_row_names_a_real_record() -> None:
    ids: set[str] = set()
    for path in CORPUS.glob("*/*.jsonl"):
        raw = path.read_bytes()
        if raw.startswith(b"\x00GITCRYPT"):
            pytest.skip("корпус зашифровано")
        ids.update(json.loads(line)["id"] for line in raw.decode("utf-8").splitlines() if line.strip())
    missing = [where for where, _, row in ROWS if row["id"] not in ids]
    assert not missing, missing
