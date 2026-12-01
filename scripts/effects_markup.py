"""Розмітка книжкових записів ефектами (docs/effects-markup.md): партії для агентів, перевірка, злиття.

    python scripts/effects_markup.py batches <тека> [--category item] [--size 50]
        записи без рядка в шарі ефектів → <тека>/batch-NN.json (id, назва, текст, налаштування, база)
    python scripts/effects_markup.py check <тека>/proposed-NN.jsonl <тека>/batch-NN.json
        схема + правила + «кожне число ефекту є в тексті» → звіт; код 1, якщо є проблеми
    python scripts/effects_markup.py merge <файл.jsonl> [...]
        прийняті рядки → content/effects/<джерело>/<категорія>.jsonl (за id; наявні не перезаписує)

Тексти книг лишаються локальними (партії — у теці поза репозиторієм).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from dndsheet.compendium.domain.effects import rule_problems  # noqa: E402

CORPUS = ROOT / "content" / "compendium"
LAYER = ROOT / "content" / "effects"
SCHEMA = json.loads((ROOT / "contract" / "effects.schema.json").read_text(encoding="utf-8"))
#: Книга, чий запис береться першим, коли той самий предмет є в кількох (DMG перед Basic Rules).
PREFERRED = ("dmg-2014", "phb-2014", "xgte", "tcoe")
WORDS = {
    1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
    10: "ten", 12: "twelve", 20: "twenty", 30: "thirty", 50: "fifty", 100: "hundred",
}  # fmt: skip
ORDINALS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th", 6: "6th", 7: "7th", 8: "8th", 9: "9th"}
#: Ключі, числа яких не з тексту: рівні, межі, вибір.
NOT_FROM_TEXT = {"level", "level_max", "count", "cap", "max_dex", "format"}


def _magic(record: dict[str, Any]) -> bool:
    data = record.get("data") or {}
    return bool(data.get("magical")) or data.get("rarity") not in (None, "", "none", "unknown", "mundane")


def _have() -> set[str]:
    slugs: set[str] = set()
    for path in LAYER.glob("*/*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                slugs.add(json.loads(line)["id"].rsplit("/", 1)[-1])
    return slugs


def batches(folder: Path, category: str = "item", size: int = 50) -> None:
    have = _have()
    files = sorted(
        CORPUS.glob(f"*/{category}.jsonl"),
        key=lambda p: (
            p.parent.name not in PREFERRED,
            PREFERRED.index(p.parent.name) if p.parent.name in PREFERRED else 0,
            p.parent.name,
        ),
    )
    chosen: dict[str, dict[str, Any]] = {}
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            slug = record["id"].rsplit("/", 1)[-1]
            if slug in have or slug in chosen or (category == "item" and not _magic(record)):
                continue
            data = record.get("data") or {}
            chosen[slug] = {
                "id": record["id"],
                "name": record["name_en"],
                "attunement": bool(data.get("attunement")),
                "item_type": data.get("item_type"),
                "base_item": data.get("base_item"),
                "rarity": data.get("rarity"),
                "text": (record.get("text_en") or "").strip(),
            }
    folder.mkdir(parents=True, exist_ok=True)
    items = list(chosen.values())
    for number, start in enumerate(range(0, len(items), size), start=1):
        part = items[start : start + size]
        (folder / f"batch-{number:02d}.json").write_text(
            json.dumps(part, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    print(f"{len(items)} записів → {-(-len(items) // size)} партій у {folder}")


def _numbers(value: Any, key: str = "") -> list[tuple[str, Any]]:  # noqa: ANN401
    """(ключ, число або кості) з ефекту — те, що має бути в тексті."""
    found: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        for name, item in value.items():
            if name in NOT_FROM_TEXT or name == "id":
                continue
            found.extend(_numbers(item, name))
    elif isinstance(value, list):
        for item in value:
            found.extend(_numbers(item, key))
    elif isinstance(value, bool):
        return []
    elif isinstance(value, int):
        found.append((key, value))
    elif isinstance(value, str) and re.fullmatch(r"[1-9][0-9]?d(2|3|4|6|8|10|12|20|100)([+-][1-9][0-9]?)?", value):
        found.append((key, value))
    elif isinstance(value, str) and value.startswith("8+prof+"):
        return []
    return found


def _in_text(value: Any, text: str) -> bool:  # noqa: ANN401
    lowered = text.casefold()
    if isinstance(value, str):  # кості: «1d6 + 1» у тексті = «1d6+1»
        return value.casefold() in re.sub(r"\s+", "", lowered)
    if re.search(rf"(?<![\d.]){value}(?![\d])", text):
        return True
    word = WORDS.get(abs(value))
    ordinal = ORDINALS.get(abs(value))
    return bool((word and re.search(rf"\b{word}\b", lowered)) or (ordinal and ordinal in lowered))


def check(proposed: Path, batch: Path) -> int:
    import jsonschema  # noqa: PLC0415 — лише для перевірки

    texts = {item["id"]: item for item in json.loads(batch.read_text(encoding="utf-8"))}
    effects = jsonschema.Draft202012Validator({**SCHEMA, "$ref": "#/$defs/effects"})
    base = jsonschema.Draft202012Validator({**SCHEMA, "$ref": "#/$defs/item_base"})
    problems: list[str] = []
    rows = 0
    for number, line in enumerate(proposed.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        rows += 1
        where = f"{proposed.name}:{number}"
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"{where}: не JSON ({exc})")
            continue
        entry = texts.get(row.get("id"))
        if entry is None:
            problems.append(f"{where}: id {row.get('id')!r} не з цієї партії")
            continue
        problems.extend(
            f"{where} {row['id']}: схема: {error.message}" for error in effects.iter_errors(row.get("effects"))
        )
        if "item_base" in row:
            problems.extend(
                f"{where} {row['id']}: item_base: {error.message}" for error in base.iter_errors(row["item_base"])
            )
        category = row["id"].split("/")[1]
        record = {"category": category, "data": {k: v for k, v in row.items() if k != "id"}}
        problems.extend(f"{where} {row['id']}: {problem}" for problem in rule_problems(record))
        if category == "item" and "active" not in (row.get("effects") or {}):
            problems.append(f"{where} {row['id']}: предмет без active")
        for key, value in _numbers({k: v for k, v in row.items() if k != "id"}):
            if key in (
                "value",
                "range",
                "max",
                "charges",
                "dc",
                "bonus",
                "magic_bonus",
                "amount",
                "uses",
                "cast_level",
                "dice",
            ):
                if key in ("uses", "charges") and value == 1:  # «once», «expend a charge» — одиниця без цифри
                    continue
                if not _in_text(value, entry["text"] + " " + entry["name"]):
                    problems.append(f"{where} {row['id']}: число {key}={value!r} не знайдено в тексті")
    for problem in problems:
        print(problem)
    print(f"{proposed.name}: рядків {rows}, проблем {len(problems)}")
    return 1 if problems else 0


def merge(files: list[Path]) -> None:
    added = 0
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            source, category, _ = row["id"].split("/")
            target = LAYER / source / f"{category}.jsonl"
            existing = {}
            if target.is_file():
                existing = {
                    json.loads(text)["id"]: text
                    for text in target.read_text(encoding="utf-8").splitlines()
                    if text.strip()
                }
            if row["id"] in existing:
                continue
            existing[row["id"]] = json.dumps(row, ensure_ascii=False)
            target.parent.mkdir(parents=True, exist_ok=True)  # шифр — з content/effects/.gitattributes (`*`)
            target.write_text("\n".join(existing.values()) + "\n", encoding="utf-8", newline="\n")
            added += 1
    print(f"додано рядків: {added}")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    command, *rest = argv
    if command == "batches":
        category = rest[rest.index("--category") + 1] if "--category" in rest else "item"
        size = int(rest[rest.index("--size") + 1]) if "--size" in rest else 50
        batches(Path(rest[0]), category, size)
        return 0
    if command == "check":
        return check(Path(rest[0]), Path(rest[1]))
    if command == "merge":
        merge([Path(item) for item in rest])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
