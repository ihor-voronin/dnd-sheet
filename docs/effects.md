# Effects on the sheet: book records and homebrew

The owner decided on 2026-12-02 that what a record grants a character applies by itself on the sheet,
labelled with its source. This covers homebrew copies and **every book record too**: items, feats,
optional features, backgrounds, and class, subclass and species features that dnd doesn't apply yet.
Owner's words: «і також всі офіційні предмети і штуки з книг щоб також автоматично примінялись, не тільки
хомбрю».

The model and the owner's other decisions are in voronin.app.homebrew
`docs/superpowers/specs/2026-12-02-granted-effects-analysis.md`. The language is dnd's contract:
`contract/effects.schema.json` and `contract/compendium-format.json` → `effects` (see [format.md](format.md)).

## Where effects come from

| Source | Where the effects live |
| --- | --- |
| A homebrew copy in a character (`hb:<id>@<n>`) | `data.effects` / `data.homebrew.features[].effects` of the copy |
| A book record | the overlay layer `content/effects/<source>/<category>.jsonl`, keyed by compendium id |

`data.effects` is allowed on items, feats, optional features, backgrounds and species. On a species it is for traits written as text with no feature list, as in open materials; it applies at character level. Class, subclass and species features use `features[].effects`.

Book effects go in an overlay, not into `content/compendium/*.jsonl`, for two reasons. The corpus is rebuilt
from raw sources (`scripts/ingest`), and its per-category `data` keys are checked as exact sets. The
translation layers (`content/translations/…`) work the same way.

Each overlay row is `{"id": "<compendium id>", "effects": {…}, "item_base"?: {…}, "magic_bonus"?: n}`. The
same schema checks it, and it must pass `rule_problems`.

**No double counting.** Rules dnd already codes by name (Alert, Tough, Mobile, Observant, class features in
`class-mechanics.json`, species numbers in `origin-mechanics.json`) stay as they are. An overlay row for a
record with a coded rule is refused by a test. A coded rule moves to the overlay only by deleting the code in
the same change.

For class, subclass and species rows the check is per feature: each effect id names its feature, and the coded
features are listed in `scripts/effects_coded.py` (see [effects-markup.md](effects-markup.md)).

Subclass spell tables (oath, circle, domain, patron spells) are read from the corpus text by `mechanics_index` and
given as always-prepared spells, so a subclass row never repeats them (`effects_coded.subclass_spell_clashes`); a
free cast with its own `uses` (Misty Wanderer) is allowed. A subrace from another book than its species (MTF
tieflings, EGW dragonborn, ERLW marks) replaces some of the species' traits, so the species row doesn't apply
then, only the subrace row: no effect is better than a wrong one. Done so far (2026-12-02): PHB classes and
species, PHB, XGtE and TCoE subclasses — 120 rows, proposed and reviewed by separate agents.

## Phases (dnd)

| # | What | Size |
| --- | --- | --- |
| 1 | **Reader and numbers.** One source-agnostic reader that gives active effects with their source. It handles homebrew copies and book overlay rows: items by state (carried, equipped, attuned), feats, background, optional features, and class, subclass and species features by level. Ability, armor class, speed, senses, proficiencies, defenses, bonuses, advantage and notes reach the sheet through `ModifierResolver` with a `GrantSource`. Labels («від предмета «X»», «homebrew» + credit) in the UI, PDF and MCP. | L |
| 2 | **Items.** `item_base` + `magic_bonus` make real armor, shields and weapons. Charges per inventory row: dawn and dusk on a long rest, dice rolled by dnd, manual edit both ways, `on_empty` as a hint. Spells and actions from items. Strict attunement within the limit. | M–L |
| 3 | **Book items marked up.** 1067 magic items, in batches by source. A proposer agent reads the text and writes overlay rows; a separate reviewer agent checks every row against the text (owner decision 4). When unsure, mark it `coverage: partial`; never guess a number. | L |
| 4 | **Other book records.** Feats (109, minus the coded ones), optional features (151), backgrounds (93), then whatever species, class and subclass features are still uncoded. Same proposer and reviewer agents. | L |
| 5 | **Homebrew on level-up.** Feats from the player's library as a separate group after the official ones (owner decision 7), and subclasses (wave 2 step c). | M |

Not modelled (owner decisions 2 and 9): spell buffs and temporary effects (the player edits numbers by
hand), and condition toggles. Conditional effects are notes only.
