"""Розбір сторінки «Spell Lists»: клас, рівень, назви — і що ігнорується."""

from __future__ import annotations

import sys
from pathlib import Path

import corpus
import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingest.spell_lists import (  # noqa: E402
    _class_from_heading,
    _level_from_heading,
    clean,
    parse_page,
)

PAGE = """
<h2 id="BardSpells"><a href="#BardSpells"></a>Bard Spells</h2>
<h4 id="Cantrips">Cantrips (0 Level)</h4>
<div><p><a href="#BladeWard">Blade Ward</a></p>
<p><a href="#Mockery">Vicious Mockery</a></p></div>
<h4 id="First">1st Level</h4>
<p><a href="#Cure">Cure Wounds</a></p>
<h4 id="Other">Some Other Heading</h4>
<p><a href="#Ignored">Ignored Spell</a></p>
<h2 id="Descriptions"><a href="#Descriptions"></a>Spell Descriptions</h2>
<h4 id="First2">1st Level</h4>
<p><a href="#NotAClass">Not A Class Spell</a></p>
"""


@pytest.fixture()
def page() -> Path:
    path = corpus.BASE / "spells.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(PAGE, encoding="utf-8")
    return path


def test_parse_page_reads_classes_and_levels(page: Path) -> None:
    result = parse_page("demo", page)
    assert result.book == "demo"
    assert result.lists == {"Bard": {0: ["Blade Ward", "Vicious Mockery"], 1: ["Cure Wounds"]}}
    assert not result.problems


def test_names_outside_level_sections_are_ignored(page: Path) -> None:
    names = [name for per_level in parse_page("demo", page).lists["Bard"].values() for name in per_level]
    assert "Ignored Spell" not in names


def test_headings_of_non_class_section_are_ignored(page: Path) -> None:
    assert _class_from_heading("Bard Spells") == "Bard"
    assert _class_from_heading("Spell Descriptions") is None


@pytest.mark.parametrize(
    ("heading", "level"),
    [
        ("Cantrips (0 Level)", 0),
        ("1st Level", 1),
        ("2nd Level", 2),
        ("9th Level", 9),
        ("Spell Descriptions", None),
    ],
)
def test_level_from_heading(heading: str, level: int | None) -> None:
    assert _level_from_heading(heading) == level


def test_clean_strips_tags_and_entities() -> None:
    assert clean("<a href='#'>Fire&nbsp;Ball</a>") == "Fire Ball"


#: XGtE: класи в `h3`, рівні — `p.List-Heading`, закляття в `<em>`/`<span>`.
XGTE = """
<h3 id="WarlockSpells">Warlock Spells</h3>
<blockquote><div class="compendium-spell-lists">
<p class="List-Styles_List-Heading"><strong>Cantrips (0 Level)</strong></p>
<p class="List-Styles_List-Item-Hanging"><span class="Italic"><a href="#CreateBonfire">Create bonfire</a> </span>(conjuration)</p>
<p class="List-Styles_List-Item-Hanging"><em><a href="#TolltheDead">Toll the dead</a></em> (necromancy)</p>
<p class="List-Styles_List-Heading"><strong>1st Level</strong></p>
<p class="List-Styles_List-Item-Hanging"><a href="#CauseFear"><em>Cause fear</em> </a>(necromancy)</p>
</div></blockquote>
<h2 id="SpellDescriptions">Spell Descriptions</h2>
<p><a href="#X">Not a list</a></p>
"""

#: TCoE: «Additional <Class> Spells» на сторінці класу; «Artificer Spell List» — `h4`.
TCOE = """
<h3 id="AdditionalWarlockSpells">Additional Warlock Spells</h3>
<p>The spells in the following list expand the warlock spell list in the <a href="/phb">Player's Handbook</a>.</p>
<aside><div>
<p><strong>Cantrip (0 Level)</strong></p>
<p><a class="spell-tooltip" href="/spells/2410-booming-blade">Booming blade</a> *</p>
<p><strong>5th Level</strong></p>
<p><a class="spell-tooltip" href="/spells/2194-mislead">Mislead</a></p>
</div></aside>
<h3 id="PactBoonOption">Pact Boon Option</h3>
<p><a href="/x">Not a spell</a></p>
<h4 id="ArtificerSpellList">Artificer Spell List</h4>
<p>Each spell is in the <a href="/phb">Player's Handbook</a>.</p>
<h4 id="Cantrips0Level">Cantrips (0 Level)</h4>
<p><a href="/spells/1989-acid-splash">Acid splash</a></p>
<h4 id="AlchemistSpells">Alchemist Spells</h4>
<p><a href="/spells/x">Healing word</a></p>
"""


@pytest.mark.parametrize(
    ("markup", "expected"),
    [
        (XGTE, {"Warlock": {0: ["Create bonfire", "Toll the dead"], 1: ["Cause fear"]}}),
        (
            TCOE,
            {
                "Warlock": {0: ["Booming blade"], 5: ["Mislead"]},
                "Artificer": {0: ["Acid splash"]},
            },
        ),
    ],
    ids=["xgte", "tcoe"],
)
def test_parse_page_reads_xgte_and_tcoe(markup: str, expected: dict) -> None:
    path = corpus.BASE / "other.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markup, encoding="utf-8")
    assert parse_page("demo", path).lists == expected


def test_class_headings_of_other_books() -> None:
    assert _class_from_heading("Additional Warlock Spells") == "Warlock"
    assert _class_from_heading("Artificer Spell List") == "Artificer"
    assert _class_from_heading("Chapter 3: Spells") is None
    assert _class_from_heading("Alchemist Spells") is None
