# Marking up book records with effects: the brief for the proposer and reviewer agents

Book records (magic items first, then feats, optional features and backgrounds) get their effects in the
overlay `content/effects/<source>/<category>.jsonl` (see [effects.md](effects.md)). Each row is written
from the record's English text by a proposer agent, checked by `scripts/effects_markup.py check`, and
reviewed by a separate reviewer agent against the same text (owner decision 4). Only rows that pass both
go into the overlay.

## The row

```json
{"id": "dmg-2014/item/cloak-of-protection",
 "effects": {"format": 1, "active": "attuned", "grants": [ ... ], "coverage": "full"},
 "item_base": {"kind": "armor", "key": "plate"},   // only when the item is a specific armor, shield, weapon or ammunition
 "magic_bonus": 2}                                 // only for a fixed +N bonus of that base
```

The shape is `contract/effects.schema.json`; the rules are in `contract/compendium-format.json` → `effects.rules`.
Grant kinds and their parameters: ability, armor_class, speed, sense, proficiency, defense, bonus, advantage,
spell, spell_list, action, feature, note.

## Rules for the proposer

1. **Only what the text says.** Every number in a grant must appear in the item's text (`check` refuses it
   otherwise). Never guess a number, a damage type or a spell.
2. **`active`** for an item is required:
   - `attuned` if the text says «requires attunement»;
   - `equipped` if the text says wearing, wielding or holding it;
   - `carried` if it works «on your person».
3. **Conditional effects are notes.** «against undead», «while raging», «in dim light», «once per turn when…»
   become `note` (or `advantage` with `against`) on the right `place`, in Ukrainian. They never become a
   number.
4. **Temporary effects stay text.** Potions, scrolls, «for 1 hour», one-shot items: no numbers. Write a
   `feature` or `note` only if it helps the player, otherwise skip the item.
5. **Charges.**
   - `charges.max`; `recharge.on`: `dawn`, `dusk`, `short`, `long`, `never`, or `special` for any other event.
   - `amount`: `all`, a number or dice without spaces (`1d6+1`).
   - `on_empty`: the last-charge text, in Ukrainian.
   - A spell or action that costs charges uses `cost: {"charges": n}`.
6. **Spells** use the exact English spell name as in the PHB (`{"name_en": "Fireball"}`):
   - `cast_level` when the text fixes it;
   - `dc` or `attack` when the item has its own;
   - `dc: "own"` when it says «your spell save DC».
7. **Variants** («+1, +2 or +3», «any sword», «medium or heavy armor») have no fixed base or bonus. Write no
   `item_base` or `magic_bonus`: the player picks them on the sheet.
8. **`coverage`:** `full` only when every mechanical part of the text is expressed; otherwise `partial`.
9. **Text fields** (`text`, `note`, `against`, `on_empty`, action names) are in Ukrainian and short. Use the
   site's terms:
   - «урон», not «шкода»; «паличка», not «палочка»; «комірка», not «ячейка»; «закляття»;
   - **«КС»** for a save DC, never «СК» or «Сл»; «Майстер», not DM;
   - damage types agree with «урон» (masculine, as in `frontend/src/features/character/uk.ts`): дробильний,
     колотий, рубаний; «променистого урону», not «урону сяйвом»;
   - condition names as in `content/glossary.uk.yml`: переляканий, стриманий, зачарований, оглухлий, збитий з
     ніг, недієздатний, приголомшений;
   - spell names inside Ukrainian text from `content/translations/spells/names.json`. Spell grants keep
     `name_en`.
10. **Skip** an item with nothing to apply (pure flavour, a vehicle, a whole-party effect): write no row and
    list it under `skipped` with a reason.
11. **Ids:**
    - grant ids are short `[a-z0-9_-]`, unique within the row;
    - the row id is the record id given in the batch.

## Class, subclass and species rows

The row describes the whole record in one block (the overlay allows it for `class`, `subclass` and `species`). The
reader applies it by class level (class, subclass; each class of a multiclass on its own) or character level
(species); the class row is the PHB record (`phb-2014/class/<key>`), never the TCoE optional features.

- **Every effect id starts with the feature key**: the slug of the feature name without brackets, at most 24
  characters (`scripts/effects_coded.py` → `feature_key`), then an optional `-suffix`: `oath-spells-3a`,
  `divine-strike-14`. `batches` lists each record's features with their keys and levels.
- **`level` is the feature's level** (`check` refuses a lower one); growth goes in `level` / `level_max` pairs or in the text.
- **Coded features get no effects.** `batches` marks them `coded`; `check` and the test refuse them. The list is
  `scripts/effects_coded.py`; a species row is also checked against the numbers in `origin-mechanics.json`.
- Options the player picks (a totem, an armor model, a storm aura) are notes or actions naming the option, never numbers.

## Rules for the reviewer

Read each proposed row next to the item's text and decide `ok`, `fix` (give the corrected row) or `drop`.
Check that:

- numbers, dice and spell names match the text;
- `active` matches attunement and wording;
- conditions became notes;
- nothing was invented;
- `coverage` is honest;
- the Ukrainian is natural and uses the site's terms.

When in doubt, `drop` or downgrade to `partial` with a note. A missing effect is better than a wrong one.
