"""contract/dnd-reference.json актуальний: homebrew пінить його замість зашифрованого корпусу (лише назви й числа)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "dnd_reference.py"


def _module():  # noqa: ANN202
    spec = importlib.util.spec_from_file_location("dnd_reference", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_the_reference_is_current() -> None:
    if (ROOT / "content" / "index" / "origin-mechanics.json").read_bytes().startswith(b"\x00GITCRYPT"):
        pytest.skip("корпус зашифровано (немає ключа git-crypt)")
    module = _module()
    assert module.main(["--check"]) == 0, "застарів: python scripts/dnd_reference.py"


def test_the_reference_has_no_book_texts() -> None:
    text = (ROOT / "contract" / "dnd-reference.json").read_text(encoding="utf-8")
    data = json.loads(text)
    assert set(data) == {"species", "names", "spells", "classes", "labels"}
    assert "text_en" not in text and "text_uk" not in text and len(text) < 1_000_000
