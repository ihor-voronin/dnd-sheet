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
- [ ] A character's homebrew: the choice to use the player's library, homebrew options in the
      wizard and on level-up, a copy of each taken version (`hb:<id>@<n>`) kept in the character,
      «a newer version exists» hints.
