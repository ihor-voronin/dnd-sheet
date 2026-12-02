"""Єдина термінологія: `content/glossary.uk.yml` — джерело правди.

`avoid` — написання, заборонені скрізь (код, екран, переклади корпусу);
`avoid_code` — лише в коді й на екрані (у художніх текстах слово може мати
інше значення: «шкода» як harm). Згенеровані словники назв не скануються.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[3]
GLOSSARY = ROOT / "content" / "glossary.uk.yml"
SKIP = ("uk-items.ts", "uk-spells.ts", "uk-feats.ts")


def _rules(key: str) -> list[tuple[re.Pattern[str], str]]:
    terms = yaml.safe_load(GLOSSARY.read_text(encoding="utf-8"))["terms"]
    return [(re.compile(pattern), term["uk"]) for term in terms for pattern in term.get(key) or ()]


def _code_files() -> list[Path]:
    roots = [ROOT / "frontend" / "src", ROOT / "backend" / "src"]
    files = [p for root in roots if root.is_dir() for p in root.rglob("*") if p.suffix in {".ts", ".tsx", ".py"}]
    return [p for p in files if p.name not in SKIP]


def _content_files() -> list[Path]:
    """Переклади корпусу й тексти розмітки ефектів (content/effects)."""
    translations, effects = ROOT / "content" / "translations", ROOT / "content" / "effects"
    files = sorted(translations.rglob("*.json")) if translations.is_dir() else []
    files += sorted(effects.rglob("*.jsonl")) if effects.is_dir() else []
    # Без ключа git-crypt (job frontend) розмітка лишається зашифрованою — її перевіряє job backend.
    return [path for path in files if not path.read_bytes().startswith(b"\x00GITCRYPT")]


def _problems(files: list[Path], rules: list[tuple[re.Pattern[str], str]]) -> list[str]:
    found: list[str] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        for pattern, canonical in rules:
            found.extend(
                f"{path.relative_to(ROOT)}: «{match.group(0)}» → {canonical}" for match in pattern.finditer(text)
            )
    return found


def test_glossary_parses_and_terms_are_unique() -> None:
    terms = yaml.safe_load(GLOSSARY.read_text(encoding="utf-8"))["terms"]
    ids = [term["id"] for term in terms]
    assert len(ids) == len(set(ids))
    assert all(term.get("uk") and term.get("en") for term in terms)


def test_code_uses_canonical_terms() -> None:
    problems = _problems(_code_files(), _rules("avoid") + _rules("avoid_code"))
    assert not problems, "застарілі терміни в коді:\n" + "\n".join(problems[:20])


def test_translations_use_canonical_terms() -> None:
    problems = _problems(_content_files(), _rules("avoid"))
    assert not problems, "застарілі терміни в перекладах:\n" + "\n".join(problems[:20])


_LETTERS = "А-Яа-яІіЇїЄєҐґ’'ʼ"
#: Російський за будовою активний дієприкметник: голосний + «юч» + відмінкове
#: закінчення — «палаючий», «сяюча», «діючі», «обпалюючого», «гниючому»
#: (docs/translation-rules.md, «Translation style», п. 4). Справжні прикметники
#: на «-учий/-ючий» після приголосного («сліпучий», «палючий», «летючий»,
#: «колючий») і дієприслівники на «-ючи» («відповідаючи») сюди не потрапляють.
PARTICIPLE = re.compile(
    rf"(?<![{_LETTERS}])[{_LETTERS}]*[аяуюіїиеєоАЯУЮІЇИЕЄО]юч"
    rf"(?:ий|а|е|і|ого|ої|ому|ій|им|их|ими|у|ою|ім)(?![{_LETTERS}])"
)
#: Слова, які збігаються з шаблоном, але є законними (у нижньому регістрі).
#: Додавати лише справжні винятки — словникові прикметники чи власні назви.
PARTICIPLE_ALLOWED: frozenset[str] = frozenset()
_PARTICIPLE_SUFFIXES = {".ts", ".tsx", ".py", ".jinja", ".html", ".json", ".yml", ".yaml"}


def _participle_files() -> list[Path]:
    """Усе, що показує сайт українською: шари перекладу, ефекти, глосарій, код."""
    roots = [ROOT / "frontend" / "src", ROOT / "backend" / "src"]
    code = sorted(
        path
        for root in roots
        if root.is_dir()
        for path in root.rglob("*")
        if path.suffix in _PARTICIPLE_SUFFIXES and "__pycache__" not in path.parts
    )
    return [*_content_files(), GLOSSARY, *code]


def test_no_russian_style_active_participles() -> None:
    problems = [
        f"{path.relative_to(ROOT)}: «{match.group(0)}»"
        for path in _participle_files()
        for match in PARTICIPLE.finditer(path.read_text(encoding="utf-8"))
        if match.group(0).lower() not in PARTICIPLE_ALLOWED
    ]
    assert not problems, "дієприкметники на «-аючий/-уючий» (прикметник, «що …» або іменник):\n" + "\n".join(
        problems[:30]
    )


@pytest.mark.parametrize(
    ("word", "caught"),
    [
        ("Палаюча сфера", True),
        ("сяючого", True),
        ("обпалюючий", True),
        ("гниючому", True),
        ("Неіснуюче", True),
        ("відповідаючи", False),
        ("сліпуча кара", False),
        ("палючі долоні", False),
        ("ключі", False),
        ("летючий", False),
    ],
)
def test_participle_pattern(word: str, caught: bool) -> None:
    assert bool(PARTICIPLE.search(word)) is caught
