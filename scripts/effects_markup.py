"""Розмітка книжкових записів ефектами (docs/effects-markup.md): партії для агентів, перевірка, злиття.

    python scripts/effects_markup.py batches <тека> [--category item] [--size 50] [--sources phb-2014,xgte]
        записи без рядка в шарі ефектів → <тека>/batch-NN.json (id, назва, текст, налаштування, база);
        для class / subclass / species — ще й уміння запису (назва, ключ для id ефекту, рівень, українська назва,
        `coded` — лист уже рахує), а текст класу — лише розділ «Class Features» (підкласи — окремі записи)
    python scripts/effects_markup.py check <тека>/proposed-NN.jsonl <тека>/batch-NN.json
        схема + правила + «кожне число ефекту є в тексті» → звіт; код 1, якщо є проблеми
    python scripts/effects_markup.py merge <файл.jsonl> [...]
        прийняті рядки → content/effects/<джерело>/<категорія>.jsonl (за id; наявні не перезаписує)

Тексти книг лишаються локальними (партії — у теці поза репозиторієм).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from dndsheet.compendium.domain.effects import rule_problems  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
import effects_coded  # noqa: E402 — закодовані вміння класів, підкласів і видів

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


def _have(category: str) -> set[str]:
    slugs: set[str] = set()
    for path in LAYER.glob(f"*/{category}.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                slugs.add(json.loads(line)["id"].rsplit("/", 1)[-1])
    return slugs


#: Категорії, чиї рядки описують уміння (id ефекту починається з ключа вміння, effects_coded.py).
FEATURE_CATEGORIES = ("class", "subclass", "species")
ORDINAL_LEVEL = re.compile(r"\*(\d+)(?:st|nd|rd|th)-level [^*]*feature\*")


def _names_uk() -> dict[str, str]:
    """Українські назви вмінь із шарів перекладу (ключ — sha1 англійської назви)."""
    found: dict[str, str] = {}
    for folder in ("classes", "subclasses", "species"):
        for path in sorted((ROOT / "content" / "translations" / folder).glob("*names*.json")):
            for item in json.loads(path.read_text(encoding="utf-8")):
                found.setdefault(item["id"], item["name_uk"])
    return found


def _class_levels() -> dict[str, dict[str, int]]:
    path = ROOT / "content" / "index" / "class-mechanics.json"
    classes = json.loads(path.read_text(encoding="utf-8")).get("classes", {})
    levels: dict[str, dict[str, int]] = {}
    for key, mechanics in classes.items():
        for feature in mechanics.get("features") or ():
            name = effects_coded.feature_key(feature["name"])
            levels.setdefault(key, {})[name] = min(feature["level"], levels.get(key, {}).get(name, 20))
    return levels


def class_text(record: dict[str, Any]) -> str:
    """Текст класу без підкласів: розділ «Class Features» (підкласи — окремі записи довідника)."""
    text = record.get("text_en") or ""
    match = re.search(r"^## Class Features\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1).strip() if match else text.strip()


def species_text(record: dict[str, Any]) -> str:
    """Риси виду: від останнього заголовка «… Traits» (опис народу й імена — не механіка)."""
    text = record.get("text_en") or ""
    heads = list(re.finditer(r"^#+ .*Traits\s*$", text, re.M))
    return text[heads[-1].end() :].strip() if heads else text.strip()


def record_features(record: dict[str, Any], levels: dict[str, dict[str, int]] | None = None) -> list[dict[str, Any]]:
    """Уміння запису: назва, ключ (початок id ефекту), рівень."""
    category = record["id"].split("/")[1]
    features: list[dict[str, Any]] = []
    if category == "subclass":
        parts = re.split(r"^## (.+)$", record.get("text_en") or "", flags=re.M)
        level = (record.get("data") or {}).get("level") or 1
        for index in range(1, len(parts), 2):
            found = ORDINAL_LEVEL.search(parts[index + 1])
            level = int(found.group(1)) if found else level
            features.append({"name": parts[index].strip(), "level": level})
    elif category == "class":
        own = (levels or {}).get(record["id"].rsplit("/", 1)[-1], {})
        for name in re.findall(r"^### (.+)$", class_text(record), re.M):
            features.append({"name": name.strip(), "level": own.get(effects_coded.feature_key(name), 1)})
    elif category == "species":
        for name in re.findall(r"^([A-Z][A-Za-z'’ ,()-]{1,50}?)\. ", species_text(record), re.M):
            features.append({"name": name.strip(), "level": 1})
    seen: set[str] = set()
    unique = []
    for feature in features:
        feature["key"] = effects_coded.feature_key(feature["name"])
        if feature["key"] and feature["key"] not in seen:
            seen.add(feature["key"])
            unique.append(feature)
    return unique


def _feature_entry(record: dict[str, Any], levels: dict[str, dict[str, int]], names: dict[str, str]) -> dict[str, Any]:
    category = record["id"].split("/")[1]
    coded = effects_coded.coded_features(record["id"])
    features = [
        {
            **feature,
            "name_uk": names.get(hashlib.sha1(feature["name"].encode("utf-8")).hexdigest()[:10]),
            **({"coded": True} if feature["key"] in coded else {}),
        }
        for feature in record_features(record, levels)
    ]
    text = {"class": class_text, "species": species_text}.get(category, lambda r: (r.get("text_en") or "").strip())
    data = record.get("data") or {}
    return {
        "id": record["id"],
        "name": record["name_en"],
        **({"class": data.get("class")} if data.get("class") else {}),
        **({"subrace_of": data.get("subrace_of")} if data.get("subrace_of") else {}),
        "features": features,
        "text": text(record),
    }


def batches(folder: Path, category: str = "item", size: int = 50, sources: tuple[str, ...] = ()) -> None:
    have = _have(category)
    levels = _class_levels() if category in FEATURE_CATEGORIES else {}
    names = _names_uk() if category in FEATURE_CATEGORIES else {}
    files = sorted(
        (path for path in CORPUS.glob(f"*/{category}.jsonl") if not sources or path.parent.name in sources),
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
            if category in FEATURE_CATEGORIES:
                chosen[slug] = _feature_entry(record, levels, names)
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
        problems.extend(f"{where} {row['id']}: {problem}" for problem in rule_problems(record, overlay=True))
        if category in FEATURE_CATEGORIES:
            problems.extend(f"{where} {row['id']}: {problem}" for problem in feature_problems(row, entry))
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


_SPECIES_MECHANICS: dict[str, Any] | None = None


def feature_problems(row: dict[str, Any], entry: dict[str, Any]) -> list[str]:
    """Рядок класу, підкласу, виду: кожен ефект називає вміння запису, не закодоване, не раніше за його рівень."""
    global _SPECIES_MECHANICS  # noqa: PLW0603 — кеш індексу механік
    features = {feature["key"]: feature for feature in entry.get("features") or ()}
    coded = effects_coded.coded_features(row["id"])
    problems: list[str] = []
    grants = (row.get("effects") or {}).get("grants") or ()
    for grant in grants:
        key = effects_coded.feature_of(str(grant.get("id")), features)
        if key is None:
            problems.append(f"{grant.get('id')}: id не починається з ключа вміння запису ({', '.join(features)})")
            continue
        if key in coded:
            problems.append(f"{grant.get('id')}: уміння «{features[key]['name']}» лист уже рахує кодом")
        level = features[key].get("level") or 1
        if row["id"].split("/")[1] != "species" and level > 1 and (grant.get("level") or 1) < level:
            problems.append(f"{grant.get('id')}: уміння {level} рівня — ефекту потрібен level ≥ {level}")
    if row["id"].split("/")[1] == "species":
        if _SPECIES_MECHANICS is None:
            _SPECIES_MECHANICS = effects_coded.species_mechanics_by_record()
        mechanics = _SPECIES_MECHANICS.get(row["id"])
        if mechanics is not None:
            problems.extend(effects_coded.species_clashes(grants, mechanics))
    if row["id"].split("/")[1] == "subclass":
        table = effects_coded.subclass_table_spells(str(entry.get("text") or ""))
        problems.extend(effects_coded.subclass_spell_clashes(grants, table))
    return problems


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
        sources = tuple(rest[rest.index("--sources") + 1].split(",")) if "--sources" in rest else ()
        batches(Path(rest[0]), category, size, sources)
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
