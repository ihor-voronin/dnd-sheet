# Homebrew from homebrew.voronin.app

Players build their own classes, species, backgrounds, feats, spells and items on
homebrew.voronin.app. dnd-sheet reads a player's library server to server and lets a character
use it. The API is in voronin.app.homebrew `docs/dnd-integration.md`; the record format is in
[format.md](format.md#homebrew-records).

## How dnd-sheet talks to homebrew

- **Who the player is:** the `sub` of their id.voronin.app account (`users.subject`). A player who
  never signed in through id has no homebrew.
- **Token:** for every request dnd-sheet signs a fresh Ed25519 JWT (`iss` https://dnd.voronin.app,
  `aud` https://homebrew.voronin.app, `sub`, `scope` library:read, ≤ 60 s) —
  `compendium/infrastructure/homebrew_signing.py`.
- **Public keys:** `GET /.well-known/jwks.json`. homebrew reads them at
  `http://dndsheet-app:8000/.well-known/jwks.json` inside the edge network.
- **Library:** `GET /api/v1/library` (with `If-None-Match`; an unchanged library is `304`),
  `GET /api/v1/versions/latest?ids=…` — `compendium/infrastructure/homebrew_library.py`.
  Records that break the contract are dropped with a warning in the log.
- **Limits:** a response over 8 MB is «homebrew unavailable» (an honest heavy library is 2–4 MB; the
  abuse case is ~100 MB of JSON, which would take down the 512 MB container). The library cache
  keeps 256 players and 16 MB of responses at most; a cut-off stream is «unavailable» too.

## Configuration (`deploy/secrets/prod.env`, git-crypt)

| Variable | What |
| --- | --- |
| `DNDSHEET_HOMEBREW_SIGNING_KEYS` | Ed25519 private keys (32 bytes, base64url), comma-separated. The first signs; all are in the JWKS. Empty — homebrew is off (no JWKS, no requests). |
| `DNDSHEET_HOMEBREW_URL` | homebrew's API: `http://homebrew-app:8000` in the edge network. |

A new key:

```powershell
.venv/Scripts/python.exe -c "import sys; sys.path.insert(0, 'backend/src'); from dndsheet.compendium.infrastructure.homebrew_signing import HomebrewSigner; print(HomebrewSigner.generate())"
```

**Rotation:** append the new key at the end (it's published, not used), deploy; a minute later move
it to the front (now it signs), deploy; a minute after that remove the old key. homebrew refetches
the JWKS when it sees an unknown `kid` (at most once a minute).

## Status

- [x] Record contract (`homebrew` license, `data.homebrew`, skill keys).
- [x] Signing, JWKS, library client.
- [x] On the sheet: «+ Додати з homebrew» on the «Уміння», «Закляття» and «Інвентар» tabs. The
      library loads only when the button is pressed. What a taken version becomes (a copy in the
      character, key `hb:<id>@<n>`, tag «homebrew · в. N»):
      - a spell → an own spell outside a class (school, time, range, duration, components from `data`);
      - an item → an inventory item with the author's text in its notes;
      - a class, subclass, species, background, feat or optional feature → an own feature with the
        author's text, plus one own feature with a counter for every `data.homebrew.features` entry
        («N разів до відпочинку», restored by rests).
      Like a player's own entries, homebrew adds no numbers to the sheet. A player who never signed
      in through id.voronin.app sees why there's no library.
- [x] Credit for open materials. homebrew imports open-licensed books from Open5e (Kobold Press,
      Tal'dorei, A5E…) under OGL 1.0a, CC-BY-4.0 or ORC, and those licenses require credit wherever
      the text is shown. A library entry of such a material has `source`; a player's fork of one has
      `based_on` (`document_key`, `document_title`, `publisher`, `authors`, `game_system`, `license`,
      `url`). An entry whose credit is broken (no title or license, a non-http(s) link) is dropped like
      any record that breaks the contract. The copy in the character keeps the credit
      (`homebrew_credit` on every row it adds, also after the player edits the text), and the sheet
      shows it under the text: «Джерело: Deep Magic, Kobold Press · OGL 1.0a» (the license name links to
      its full text and the book's Section 15 at homebrew.voronin.app/licenses#<document_key>; OGL 1.0a
      needs that text reachable wherever the content is; the PDF prints the address), a link to the original,
      and «Інша система: Advanced 5th Edition» / «Правила 2024» when the material isn't for 5e 2014.
      The same lines go into the PDF and the sheet API (`homebrew_credit.line`, `.system`), so MCP
      clients see them too.
- [ ] Homebrew classes, species and backgrounds in the wizard and on level-up. Wave 2 (agreed with
      homebrew 2026-12-01): species and subspecies in the wizard, subclasses on level-up, picked from
      homebrew's public catalog after the official options and marked «homebrew»; a homebrew class
      stays text. Contract part is in: records of `data.homebrew.format: 2` carry every feature with its
      own `text` (`uses`: a number, `proficiency_bonus` or `<ability>_mod`, with `per`), a subclass has
      `data.subclass_spells` (`prepared`/`expanded`, `by_level` → `{name_en}` or `{homebrew: hb-…}`), a
      species has `mechanics` in the origin-mechanics shape, a subspecies merged with its parent
      (`subrace_of`: a dnd key or `homebrew/species/hb-…` with `parent_version`). Examples:
      `contract/fixtures/homebrew/wave2-library.json`. Format 1 records still read as before.
      Character side is in: a character (and a draft) keeps the chosen records as copies,
      `homebrew_rules` = library items as received, keys `hb:<id>@<n>` in `species_key`,
      `subspecies_key` (and later `subclass_key`). `characters/domain/homebrew_rules.py` checks a copy
      (format 2, species `mechanics`, credit) and `HomebrewRules` serves those keys to the same rules
      code as the compendium, so the sheet never asks homebrew again. A subspecies on a homebrew
      parent points at `hb:<parent>@<parent_version>`, on a dnd species at its key (`halfling`); only
      the copies the character uses (and their parents) are saved.
      Counters: every feature with `uses` of a homebrew subclass (at its class level), species and
      subspecies (at character level) gets one counter on the sheet, key `hb:<id>@<n>:<index>`. One
      source per limit: an effect inside a feature doesn't repeat the feature's `uses` and `per`
      (`compendium-format.json` → `effects.rules`); an old copy that still repeats it gets no second
      counter.
      Wizard species are in: the «Вид» step lists homebrew's public catalog (`GET /api/v1/dnd/catalog
      ?kind=species`, signed for `sub = "dnd-catalog"`, ETag) after the books. A homebrew base species
      goes to the end of the list, a subspecies of a book species («halfling») to the end of that
      species' subspecies, a subspecies of a homebrew species under the exact parent version it names.
      Each carries the «homebrew» mark, the rule system when it isn't 5e 2014 and the credit. Numbers and
      text come from the record of that version (`GET /api/v1/dnd/entries/{id}?version=n`, cached
      forever: a version never changes). Picking one stores the copy (and a homebrew parent's) in the
      draft; a record that is gone (404) asks the player to pick again (422), homebrew down is a 503,
      and the step itself then shows the books only (`homebrew_status: unavailable`) plus whatever the
      draft already holds. MCP gets the same list with `homebrew` and `credit` per species. The API
      description is pinned in `contract/homebrew-api/` (homebrew `api/` at 3c0e30f).
      Next: subclasses on level-up, and the sheet, PDF and MCP showing names, traits and credit from
      the copies.
- [x] Records added with «+ Додати з homebrew» are kept as whole copies too: their `data.effects`,
      `item_base` and `magic_bonus` apply (armor becomes armor with its bonus, charges, skill bonuses,
      a feat's grants and choices), labelled homebrew with the credit. The copy goes with its row.
- [ ] Homebrew backgrounds in the wizard (wave 3, agreed with homebrew 2026-12-02). Contract part is in:
      skills `culture` and `engineering` (Intelligence; on the sheet only when proficient), the secret language
      `thieves' cant`, and `homebrew.background_mechanics.starting_equipment` in `compendium-format.json` —
      groups `_` (given) or `a`, `b`, `c`… (pick one), entries `item` / `equipment_type` (+ `except`) /
      `special` (+ `text_uk`) / `money`, read by `characters/domain/starting_equipment.py` into the rows the
      equipment step shows.
      Wizard backgrounds are in: with «Показати homebrew» ticked, the «Передісторія» step lists homebrew's public
      catalog (`kind=background`) after the books, marked «homebrew» with the system and credit. Picking one stores
      its copy in the draft (and the character); its mechanics fill the step like a book one (fixed skills, tools,
      named languages such as `thieves' cant`), its `choose` effects are asked on the same step (`effect_choices`
      → the character's `effect_choices`, optional: an unchosen one waits on the sheet), its other effects apply
      on the sheet, and the equipment step and the sheet's background tab read `starting_equipment` from the copy.
- [x] «A newer version exists» hints: `GET /api/v1/characters/{id}/homebrew/updates` asks
      `/api/v1/versions/latest` for every copy (features, spells, items, species, subclass, feat) and the
      sheet lists those with a newer library version. Copies never change by themselves.

API: `GET /api/v1/characters/{id}/homebrew` → `{status: ok|off|no_id|unavailable, entries}` (each
with `taken`); `POST /api/v1/characters/{id}/homebrew` `{key, version}` adds a copy of exactly that
version (404 if the library has a different one, 422 if the entry is already there, 503 if homebrew
is down).

**The «Показати homebrew» checkbox** (owner's decision, 2026-12-02): the wizard and level-up list only
dnd's books until the player ticks it above the list. Unticked, the server doesn't ask homebrew at all and
answers `homebrew_status: hidden` (species step, subclass on level-up, `homebrew_feats`); ticked, the client
adds `?homebrew=1` to the step and level-up requests. A homebrew copy the draft already took is listed either
way. The choice lives in the player's browser (`localStorage` `dnd.homebrew.shown`), so it holds on every
step. «+ Додати з homebrew» on the sheet already loads the library only when pressed.

**The book chip** (owner's decision, 2026-12-02): every element shows which book it is from — species,
subspecies, background, subclass, feat, spell and item, in the wizard, on level-up, on the sheet and in the
knowledge base lists (`components/BookChip.tsx`). dnd's own books: the short name of `source_id` or of the
id's first segment (`labels.SOURCE_SHORT`; the backend mirror `sheets/domain/labels.SOURCE_SHORT` is kept equal
by a test); homebrew: `source.document_short` (credit `chip`, falling back to `document_title`), a player's own
entry: «homebrew». MCP answers carry the same label as `book`; `get_creation_step` and `level_up_options` take
`homebrew: true` to list homebrew options like the site's checkbox.

**Own languages** (owner's decision, 2026-12-02): a homebrew species, subspecies or background may name its
own language (`mechanics.languages_custom: [{name_en, name_uk}]`, shown as `name_uk`) and ask for more
languages with the book's hint (`languages_custom_any: [{count, text_uk}]`, «мертві мови»); an effect may list
`{"custom": {name_en, name_uk}}` beside dnd keys in `keys` and `choose.from`. Every language choice takes the
player's own text too: the wizard's language fields always did, and a `choose: "any"` language effect now shows
«Інша мова…» (`custom: true` on the choice). `languages` keeps dnd keys only; older copies with other strings
are shown as they are. Form: `compendium-format.json` → `homebrew.languages`, `effects.rules`.

**Reference data for homebrew** (`contract/dnd-reference.json`, `scripts/dnd_reference.py`): the corpus and
translations are git-crypt encrypted, so homebrew pins this file instead — book species numbers from
`origin-mechanics.json`, class keys, the `[name_uk, name_en]` pairs dnd shows for species, subclasses, feats, items,
backgrounds and spells, and the `labels.ts` labels. Names and numbers only, no book texts. Regenerate it after
content changes; `tests/contract/test_dnd_reference.py` fails when it is stale.
