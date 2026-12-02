"""`python scripts/dnd_reference.py [--check]`: contract/dnd-reference.json — довідкові дані dnd для homebrew.

homebrew звіряє свої записи з dnd: назви, які dnd уже показує (видів, підкласів, рис, предметів, передісторій і
заклять), числа книжкових видів для підвидів (`content/index/origin-mechanics.json`), ключі класів і підписи екрана
(`frontend/src/labels.ts`). Корпус і переклади в репо зашифровані (git-crypt), тож homebrew читає цей файл: у ньому
лише назви й числа, без текстів книг. Форма — як у homebrew `src/homebrew/authoring/domain/dnd_reference.json`
(`tools/dnd_pin.py`), без `dnd_sheet_commit`: коміт homebrew бере з того, який пінить.

`--check` — лише перевірити, що файл актуальний (тест `tests/contract/test_dnd_reference.py` робить те саме).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "contract" / "dnd-reference.json"
CONTENT = ROOT / "content"
LABELS_TS = ROOT / "frontend" / "src" / "labels.ts"
#: Константи labels.ts, якими користуються редактори homebrew, — за назвою в `labels`.
LABEL_CONSTANTS = {
    "abilities": "ABILITY_LABELS",
    "skills": "SKILL_LABELS",
    "languages": "LANGUAGE_LABELS",
    "proficiency": "PROFICIENCY_VALUE_LABELS",
    "tools": "TOOL_LABELS",
    "damage_types": "DAMAGE_TYPE_LABELS",
}
#: Назви предметів беремо з цих книг (пізніша перекриває попередню): зброя й броня — у базових правилах, решта — у PHB.
ITEM_BOOKS = ("basic-rules-2014", "phb-2014")
_ENTRY = re.compile(r'^\s*(?:"(?P<quoted>[^"]+)"|(?P<bare>[A-Za-z_][A-Za-z0-9_]*)):\s*"(?P<value>[^"]*)",?\s*$')


def _json(path: Path) -> Any:  # noqa: ANN401
    return json.loads(path.read_text(encoding="utf-8"))


def _translations(path: Path, key_of: Callable[[str], str] = lambda en: en) -> dict[str, str]:
    found: dict[str, str] = {}
    for item in _json(path):
        uk = item.get("name_uk")
        if isinstance(uk, str) and uk.strip() and isinstance(item.get("en"), str):
            found[key_of(item["en"])] = uk.strip()
    return found


def _names_by_id(path: Path) -> dict[str, str]:
    return {
        item["id"]: item["name_uk"].strip()
        for item in _json(path)
        if isinstance(item.get("name_uk"), str) and item["name_uk"].strip()
    }


def _records(category: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for path in sorted((CONTENT / "compendium").glob(f"*/{category}.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _pairs(records: list[dict[str, Any]], uk_names: dict[str, str], key_of: Callable[[dict], str]) -> list[list]:
    found: set[tuple[str | None, str]] = set()
    for record in records:
        en = record.get("name_en")
        if isinstance(en, str) and en.strip():
            found.add((uk_names.get(key_of(record)), en.strip()))
    return [[uk, en] for uk, en in sorted(found, key=lambda pair: (pair[0] or "", pair[1]))]


def _ts_labels(text: str, name: str) -> dict[str, str]:
    start = text.find(f"export const {name}: Record<string, string> = {{")
    end = text.find("\n};", start)
    if start < 0 or end <= start:
        raise ValueError(f"labels.ts: немає константи {name}")
    labels: dict[str, str] = {}
    for line in text[start:end].splitlines()[1:]:
        if not line.strip() or line.strip().startswith("//"):
            continue
        entry = _ENTRY.match(line)
        if entry is None:
            raise ValueError(f"labels.ts {name}: не читається {line!r}")
        labels[entry["quoted"] or entry["bare"]] = entry["value"]
    return labels


def _item_names(rows: list[dict[str, Any]]) -> dict[str, str]:
    found: dict[str, str] = {}
    for book in ITEM_BOOKS:
        for row in rows:
            row_book, _, slug = row["id"].partition("/item/")
            if row_book == book and isinstance(row.get("name_uk"), str) and row["name_uk"].strip():
                found[slug] = row["name_uk"].strip()
    return dict(sorted(found.items()))


def build() -> dict[str, Any]:
    index = CONTENT / "index"
    translations = CONTENT / "translations"
    origin = _json(index / "origin-mechanics.json")
    species = origin["species"]
    terms = _translations(translations / "terms" / "names.json", lambda en: en.strip().splitlines()[-1].strip())
    item_rows = [row for path in sorted((translations / "items").glob("names-*.json")) for row in _json(path)["items"]]
    item_uk = {
        row["id"]: row["name_uk"].strip()
        for row in item_rows
        if isinstance(row.get("name_uk"), str) and row["name_uk"].strip()
    }
    by_hash = lambda record: hashlib.sha1(str(record.get("name_en", "")).encode("utf-8")).hexdigest()[:10]  # noqa: E731
    by_en = lambda record: str(record.get("name_en", "")).strip()  # noqa: E731
    text = LABELS_TS.read_text(encoding="utf-8")
    labels: dict[str, Any] = {name: _ts_labels(text, constant) for name, constant in LABEL_CONSTANTS.items()}
    labels["items"] = _item_names(item_rows)
    return {
        "species": {key: species[key] for key in sorted(species)},
        "names": {
            "species": _pairs(_records("species"), terms, lambda r: str(r.get("name_en", "")).strip().lower()),
            "subclass": _pairs(
                _records("subclass"), _names_by_id(translations / "subclasses" / "entries.json"), by_hash
            ),
            "feat": _pairs(_records("feat"), _translations(translations / "feats" / "names.json"), by_en),
            "item": _pairs(_records("item"), item_uk, lambda r: str(r.get("id", ""))),
            "background": _pairs(
                [*_records("background"), *origin["backgrounds"].values()],
                _names_by_id(translations / "backgrounds" / "names.json"),
                by_hash,
            ),
        },
        "spells": _pairs(_records("spell"), _translations(translations / "spells" / "names.json"), by_en),
        "classes": sorted(key.lower() for key in _json(index / "class-mechanics.json")["classes"]),
        "labels": labels,
    }


def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    fresh = render()
    if "--check" in argv:
        current = OUTPUT.read_text(encoding="utf-8").replace("\r\n", "\n") if OUTPUT.is_file() else ""
        if current != fresh:
            print(f"{OUTPUT.relative_to(ROOT)} застарів: python scripts/dnd_reference.py")
            return 1
        return 0
    OUTPUT.write_text(fresh, encoding="utf-8", newline="\n")
    data = json.loads(fresh)
    print(f"{OUTPUT.relative_to(ROOT)}: видів {len(data['species'])}, класів {len(data['classes'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
