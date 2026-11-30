# Sign-in: Telegram widget and id.voronin.app

The site has two ways in, and one variable picks which one the page offers:

| `DNDSHEET_LOGIN` | The "Увійти" panel shows | Rollback |
| --- | --- | --- |
| `telegram` (default) | the Telegram Login Widget, as before | — |
| `id` | one button, "Увійти через id.voronin.app" | set `telegram` and deploy |

`id` takes effect only when `DNDSHEET_ID_CLIENT_ID` is set too; otherwise `/api/v1/auth/config`
keeps saying `"login": "telegram"`. Players, characters, sessions and connected MCP apps are the
same in both modes: switching back and forth signs nobody out (the session cookie stays
`dndsheet_session`). The Mini App in Telegram signs in with `initData` in both modes, and the
development sign-in by name (`DNDSHEET_DEV_LOGIN=1`) stays for local work.

## id.voronin.app

[id.voronin.app](https://id.voronin.app) (repository `voronin.app.id`: ZITADEL and a small
`id-bridge`) is the single account for the voronin.app sites: Telegram and Google sign-in, one
account per person, linking and merging on `id.voronin.app/account`. dnd-sheet is its first client:
the ZITADEL project `dnd.voronin.app`, app `dnd-web`, a **public client with PKCE** (no secret).

| Variable | Default | What |
| --- | --- | --- |
| `DNDSHEET_LOGIN` | `telegram` | `telegram` or `id` (above) |
| `DNDSHEET_ID_ISSUER` | `https://id.voronin.app` | the issuer; endpoints come from its discovery document |
| `DNDSHEET_ID_CLIENT_ID` | empty | the client id of `dnd-web` (printed by `id-configure` in voronin.app.id; not a secret) |

Registered at id: redirect `https://dnd.voronin.app/api/v1/auth/callback`, post-logout
`https://dnd.voronin.app/`, back-channel logout `https://dnd.voronin.app/api/v1/auth/backchannel-logout`.

With the client id set, `/api/v1/auth/login` and back-channel logout work even in `telegram` mode:
the owner can try the id sign-in on production by opening
`https://dnd.voronin.app/api/v1/auth/login` while everyone else still sees the widget.

### The flow (OpenID Connect, authorization code + PKCE)

1. The button opens `GET /api/v1/auth/login?next=<this page>` (`&existing_only=1` on the app
   consent screen). The server makes `state`, `nonce` and a PKCE verifier, keeps them with `next`
   in a short HMAC-signed cookie `dndsheet_login` (10 minutes, HttpOnly, SameSite=Lax, path
   `/api/v1/auth/callback` only) and redirects (303) to id's `authorization_endpoint`.
2. id signs the person in and returns to `GET /api/v1/auth/callback?code=…&state=…`.
3. The server checks `state` against the cookie, exchanges the code at `token_endpoint` with the
   verifier, and verifies the id_token itself: signature by id's JWKS (cached, re-read on an
   unknown `kid` at most once a minute), `iss`, `aud` (and `azp` when there are several audiences),
   `exp`, `iat`, `nonce`.
4. It finds the player (below), starts the usual session (`dndsheet_session`, 30 days) remembering
   id's `sid` and the id_token itself, and redirects (303) to `next` — only a path of this site; anything else becomes `/`.

A wrong `state`, a foreign `nonce`, a missing, forged or stale flow cookie, or a token that fails
the checks gives a short 401 page and no session. When the person cancels at id, or the consent
screen finds no account, the browser goes back to `next` with `?login_error=cancelled` or
`?login_error=no_account`, and the page says why (and drops the parameter from the address).

The flow cookie's key is random per process: a restart in the middle of a sign-in just asks to
sign in again.

### Who signs in (`AuthService.login_id`)

The id_token claims used: `sub`, `sid`, `given_name`, `family_name`, `preferred_username`,
`picture`, and from id's `preuserinfo`: `telegram_id` (decimal string, absent without Telegram)
and `merged_subs` (old `sub`s id merged into this account). A dnd user is found by
`users.subject` (= id's `sub`):

1. **`merged_subs`**: every dnd user whose `subject` is listed is merged into the user of this
   `sub`; when this `sub` has no user yet, the first of them takes the new `subject` (nothing is
   copied) and the rest merge into it.
2. **By `subject`.**
3. **An existing player of the site** — a user with this `telegram_id` and no `subject` yet: the
   first id sign-in of someone who used the widget. It takes the `subject`; if step 2 already
   found a user (the person signed in with Google first), it is merged into that one.
4. **Nobody**: a new user — but not from the app consent screen (`existing_only`): apps don't
   create players, the screen says "спершу увійдіть на сайті".
5. Name, photo and `telegram_id` are taken from the claims on every sign-in. A `telegram_id`
   that id gave to this account is taken away from any other dnd user; when the claim is gone
   (Telegram unlinked at id), `telegram_id` becomes NULL and Telegram features are off for the
   player.

**Merging** two dnd users moves characters, drafts, MCP tokens and authorization codes to the
remaining user, moves `telegram_id` (and the welcome mark) when the remaining user has none, and
deletes the merged row with its sessions — in one transaction. Each step of the list is its own
atomic store operation and leaves the database consistent; an interrupted sign-in repeats
cleanly.

**A player who used Telegram before and comes through id with Google only** gets a new, empty
user, and the home page says "Привʼяжіть Telegram на id.voronin.app/account…". After linking
Telegram at id, the next sign-in carries `telegram_id`, and step 3 merges the old user into the
new one: the old characters appear.

### Logout

- **On the site** in `id` mode: the local session ends, and the browser goes on to id's
  `end_session_endpoint` (`client_id`, `post_logout_redirect_uri=https://dnd.voronin.app/`), so the
  next "Увійти" doesn't silently sign the same person in. "Sign out everywhere" is id's own page.
  The session's id_token goes along as `id_token_hint`: id then ends exactly that id session and
  comes straight back, with no page asking which session to end (ZITADEL accepts an expired
  id_token as a hint). Sessions without one (the Telegram widget, or issued before migration 0004)
  get that page, as before.
- **Back-channel** (OpenID Connect Back-Channel Logout 1.0): id posts a signed `logout_token` to
  `POST /api/v1/auth/backchannel-logout` (form field `logout_token`). The token is verified like an
  id_token (`iss`, `aud`, signature) plus: the back-channel logout event in `events`, no `nonce`.
  With `sid`, the sessions issued from that id session end; without it, all sessions of the
  account (`sub`). 200 on success, 400 on a bad token. Server to server: no cookies, no CSRF —
  trust comes only from the signature.

### MCP

The MCP connector (claude.ai and others) keeps working unchanged: `/mcp`, its OAuth metadata,
tokens and connected apps don't depend on the sign-in mode. Only the consent screen's sign-in
changes: in `id` mode it is the same id button with `existing_only=1`, and it comes back to the
consent screen.

## Schema

Migration `0003_id_login.sql`: `users.subject text UNIQUE` (NULL until the first id sign-in),
`users.telegram_id` without NOT NULL (UNIQUE stays; NULLs don't collide), `sessions.sid` with an
index. Migration `0004_session_id_token.sql`: `sessions.id_token text` (NULL outside id sign-ins), the
hint for logout. The SQLite store (development, tests) rebuilds its `users` table in place for old files.

## Code

| Where | What |
| --- | --- |
| `identity/infrastructure/id_oidc.py` | `IdClient`: discovery, authorize URL, code exchange, id_token and logout_token checks, end-session URL |
| `identity/domain/user.py` | `IdProfile` and `id_profile(claims)` |
| `identity/application/auth.py` | `AuthService.login_id`, `logout_id_session` |
| `identity/api/router.py` | `/login`, `/callback`, `/backchannel-logout`, `/config` (`login`, `id_account_url`), `/logout` (`end_session`) |
| `frontend/src/features/auth/Login.tsx` | the id button, `?login_error=`, the "link Telegram" hint |
| `backend/tests/identity/test_id_login.py` | a fake id with a real RSA key: every branch above |
