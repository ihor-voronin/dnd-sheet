"""Ключ підкласу: коротка форма (`the-hexblade`, `Hexblade`) → id з довідника."""

from __future__ import annotations

import pytest
from dndsheet.characters.domain.subclass_key import resolve_subclass_key
from dndsheet.shared.errors import ValidationError

KNOWN = ("phb-2014/subclass/the-fiend", "xgte/subclass/the-hexblade", "tcoe/subclass/the-fathomless")


@pytest.mark.parametrize(
    "raw",
    [
        "xgte/subclass/the-hexblade",
        "XGTE/subclass/the-hexblade",
        "the-hexblade",
        "hexblade",
        "The Hexblade",
        " hexblade ",
    ],
)
def test_short_forms_resolve_to_the_id(raw: str) -> None:
    assert resolve_subclass_key(raw, KNOWN, label="warlock") == "xgte/subclass/the-hexblade"


def test_unknown_subclass() -> None:
    with pytest.raises(ValidationError, match="невідомий підклас"):
        resolve_subclass_key("the-celestial", KNOWN, label="warlock")


def test_ambiguous_subclass() -> None:
    with pytest.raises(ValidationError, match="неоднозначний"):
        resolve_subclass_key("the-fiend", (*KNOWN, "ua/subclass/the-fiend"), label="warlock")
