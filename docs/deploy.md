# Deploy: the shared VPS, CI and secrets

The site runs at **https://dnd.voronin.app** on a RackNerd VPS that several projects share.
The server itself (DNS in Cloudflare, Docker, firewall, swap, the shared Caddy, PostgreSQL,
backups) belongs to the **[vps-infra](https://github.com/ihor-voronin/vps-infra/blob/main/docs/platform.md)** repository. This repository
only says what dnd-sheet is: its image, `deploy/compose.yml`, `deploy/site.caddy` and
`deploy/project.toml`, plus its encrypted secrets.

- **Normally** GitHub Actions deploys: PR merged into `main` → CI green → `deploy.yml`
  calls vps-infra's reusable `deploy-app.yml@v1` (see [docs/ci.md](ci.md)).
- **By hand from Windows** the same script runs (vps-infra checked out next to this
  repository):

```powershell
.\deploy\deploy.ps1
```

## How it works

```
GitHub Actions: deploy.yml → vps-infra deploy-app.yml@v1     VPS (Ubuntu 24.04)
  docker build (runtime) ──► dndsheet:local                  ─────────────────────────────
  vps-infra scripts/deploy_app.py --project deploy/project.toml (SSH, deploy_ed25519)
     ├─ keep the running release: dndsheet:previous, /opt/dndsheet/previous/
     ├─ image: docker save + gzip ─────────────────────────► docker load (if the id is new)
     ├─ compose.yml, .env ─────────────────────────────────► /opt/dndsheet → compose -p dndsheet up -d
     └─ site.caddy ────────────────────────────────────────► /opt/edge/sites/dndsheet.caddy
                                                             ├─ edge-caddy :80/:443 (vps-infra, every site)
                                                             └─ dndsheet-app :8000 on the `edge` network
```

The script is stateless: every run brings the server to what's in the repository. The
image is uploaded only when its id changed (`/opt/dndsheet/IMAGE_ID`). The site file is
validated before Caddy reloads, so a broken one never takes the other sites down. The
script waits for the container's health and for `https://dnd.voronin.app/healthz`. If any
step fails it **rolls back** to the release that ran before (below, "A deploy failed").

**Infrastructure** (the DNS record, the server setup, the shared Caddy) changes only from
vps-infra: `python scripts/terraform.py plan|apply` and its manual platform deploy
([vps-infra docs/deploys.md](https://github.com/ihor-voronin/vps-infra/blob/main/docs/deploys.md)).

**Why the image isn't built on the server.** The compendium corpus (`content/compendium`,
`bestiary`, `index`) is book text: in git it exists only encrypted. CI (the
`GIT_CRYPT_KEY` secret) and your machine can unlock it; the server can't.

## Files

| Path | What it is | In git |
| --- | --- | --- |
| `deploy/project.toml` | what vps-infra deploys: image, compose, site, container, health URL, which secrets go where | plain |
| `deploy/compose.yml` | the app container on the `edge` network (no Caddy here any more) | plain |
| `deploy/site.caddy` | the site block in the shared Caddy: compression, caching of `/assets/*`, security headers | plain |
| `deploy/deploy.ps1` | Windows entry point: build, then vps-infra's `deploy_app.py` | plain |
| `.github/workflows/` | CI and deploy (docs/ci.md) | plain |
| `deploy/secrets/prod.env` | app variables → `/opt/dndsheet/.env` (mode 600) | encrypted |
| `deploy/secrets/server.toml` | server address, user, port | encrypted |
| `deploy/secrets/ssh/deploy_ed25519` | this project's deploy key (its public half is in vps-infra's `projects/dndsheet.toml`) | encrypted |
| `deploy/secrets/database.env`, `migrate.env` | the app role's and the owner role's database URLs | encrypted |
| `content/compendium`, `bestiary`, `index` | compendium corpus (book texts) | encrypted |
| `deploy/local/` | temporary: git-crypt key for the GitHub secret | no (`.gitignore`) |

Encryption is driven by the `.gitattributes` rules in `deploy/secrets/` and in the corpus
folders. File names are visible, contents are not. The `secrets-encrypted` hook (pre-commit
and CI) checks that all of it really is ciphertext in the index.

## Buttons

Two buttons here, the platform's in vps-infra. All of them run only from `main` and only
for the repository's owner. The full description of every button (and every platform
step): [vps-infra docs/buttons.md](https://github.com/ihor-voronin/vps-infra/blob/main/docs/buttons.md).

| Button | What it does | Downtime |
| --- | --- | --- |
| [**Deploy**](https://github.com/ihor-voronin/dnd-sheet/actions/workflows/deploy.yml) (`deploy.yml`) | the same as after a merge: build `main` with the corpus, ship the image if it's new, migrate, restart, check `/healthz`; roll back by itself if a step fails | seconds |
| [**Rollback**](https://github.com/ihor-voronin/dnd-sheet/actions/workflows/rollback.yml) (`rollback.yml`) | swap the running release with the previous one: no build, no upload. Press again to go forward. Data and migrations stay as they are | seconds |
| [**Platform**](https://github.com/ihor-voronin/vps-infra#buttons) (vps-infra) | the shared server: edge Caddy, deploy keys, PostgreSQL, backups; Terraform plan | per step |

**How to press.** In GitHub: open the link, **Run workflow**, keep `main`, **Run workflow**.
From a terminal (the GitHub CLI signed in as the owner):

```sh
gh workflow run deploy.yml -R ihor-voronin/dnd-sheet
gh workflow run rollback.yml -R ihor-voronin/dnd-sheet
gh run watch -R ihor-voronin/dnd-sheet
```

Without GitHub: `.\deploy\deploy.ps1` (deploy) or
`python ..\vps-infra\scripts\deploy_app.py --project deploy\project.toml --rollback` (rollback).

**Who can press.** GitHub lets only people with write access run workflows, and this
repository has no other collaborators. On top of that both workflows run only when
`github.triggering_actor` is the repository's owner (the job's `if`), and vps-infra's
`deploy-app.yml` checks it again in its first step, "Only the owner". In Settings →
Environments → `production` the owner can also limit deployments to `main` and add
Required reviewers (every Deploy and Rollback, the automatic one too, then waits for a click).

## Regular deploy

Through a PR: merge into `main` → CI → the deploy runs by itself. By hand from Windows:

```powershell
.\deploy\deploy.ps1            # build the image and deploy
.\deploy\deploy.ps1 -NoBuild   # deploy the dndsheet:local image as it is
.\deploy\deploy.ps1 -DryRun    # only print the steps
```

It expects vps-infra in `..\vps-infra` (or `-VpsInfra <path>`), and refuses to run while
anything it needs in `deploy/secrets/` is still encrypted.

### A deploy failed

Before it changes anything, the deploy tags the running image `dndsheet:previous` and
copies `compose.yml`, `IMAGE_ID`, `.env` and the site file to `/opt/dndsheet/previous/`.
When a later step fails (the app never gets healthy, a command on the server fails), it
puts them back, reloads Caddy and runs `up -d` again, so the site keeps the previous
release. The job still fails, and its last lines say whether the previous release is
healthy. By hand: [vps-infra docs/deploys.md](https://github.com/ihor-voronin/vps-infra/blob/main/docs/deploys.md#what-a-failure-does).
The SQLite database isn't touched by a rollback.

## First run on a new machine

1. Tools: `winget install --id AGWA.git-crypt -e`, Docker Desktop, Python 3, GnuPG with
   your key; `git clone https://github.com/ihor-voronin/vps-infra ..\vps-infra`.
2. Unlock secrets and the corpus:

   ```powershell
   git config gpg.program "C:/Program Files/GnuPG/bin/gpg.exe"
   git-crypt unlock
   ```

   `gpg.program` is needed because the key lives in GnuPG for Windows, not in the `gpg`
   bundled with Git Bash.
3. `.\deploy\deploy.ps1 -DryRun` prints every step without touching the server.

## Server access

```powershell
ssh -i deploy\secrets\ssh\deploy_ed25519 root@192.227.140.142
```

Password login over SSH is disabled. If the key is lost — the VNC console in the
RackNerd panel (credentials in vps-infra's [`secrets/racknerd.env`](https://github.com/ihor-voronin/vps-infra/blob/main/secrets)), root password.

On Windows, OpenSSH rejects a key with "foreign" permissions — once:
`icacls deploy\secrets\ssh\deploy_ed25519 /inheritance:r /grant:r "$env:USERNAME:R"`.
On Linux — `chmod 600`.

On the server:

| What | Where |
| --- | --- |
| app | `/opt/dndsheet` (`compose.yml`, `.env`, `previous/` for the rollback) |
| site in the shared Caddy | `/opt/edge/sites/dndsheet.caddy` (vps-infra's `/opt/edge`) |
| database | the shared PostgreSQL 18 (vps-infra `/opt/pg`), database `dndsheet`, since the 2026-11-28 cutover ([docs/database.md](database.md)). |
| backups | none yet: PostgreSQL backups to R2 are vps-infra's step 6, postponed by the owner |
| logs | `docker logs dndsheet-app`, `docker logs edge-caddy` |

The PostgreSQL data is a host folder (`/opt/pg/data`), so deploys, image changes and
`docker compose down -v` don't touch it. The SQLite file and its daily backups were removed
on 2026-11-28, after the cutover. **There are no database backups yet**: until vps-infra's
step 6, a lost server or a broken database means lost data. A one-off dump by hand:

```bash
docker exec pg pg_dump -U postgres -Fc dndsheet > /opt/pg/backups/dndsheet-$(date +%F).dump
```

## Domain and HTTPS

- DNS: Cloudflare, zone `voronin.app`; the record is managed by vps-infra's Terraform
  (`dns.tf`, the domain from its `projects/dndsheet.toml`).
  No Cloudflare proxy: Let's Encrypt issues the certificate through Caddy (HTTP-01),
  and the Telegram widget sees the real domain.
- The shared Caddy (vps-infra's `edge-caddy`) renews the certificate itself; `http://`
  and the bare IP redirect to `https://dnd.voronin.app`.
- To change the domain: `domain` in vps-infra's `projects/dndsheet.toml` and its
  Terraform apply, then the new name in `deploy/site.caddy`, `deploy/project.toml`
  (`health_url`), `DNDSHEET_PUBLIC_URL` in `prod.env`, and a deploy.

## Telegram sign-in and the Mini App

The bot is `@voronin_dnd_bot` («D&D · voronin.app»); its name and token are in `deploy/secrets/prod.env`
(`DNDSHEET_TELEGRAM_BOT`, `DNDSHEET_TELEGRAM_BOT_TOKEN`). There is no separate bot
server: the site widget and the Mini App work without one, and the bot's replies to `/start`
come through a webhook into the app itself.

A new player gets one welcome message from the bot (picture, what works in Telegram, a button
that opens the Mini App), and `/start` in the bot sends it again: [telegram-welcome.md](telegram-welcome.md).
The app registers the webhook itself on startup. `DNDSHEET_TELEGRAM_WELCOME=off` turns both off.

**On the site** — the "Log in with Telegram" widget. In @BotFather: `/setdomain` →
`dnd.voronin.app`. With `DNDSHEET_LOGIN=id` (and `DNDSHEET_ID_CLIENT_ID`) the site signs in through
id.voronin.app instead; back to the widget is `DNDSHEET_LOGIN=telegram` and a deploy: [auth.md](auth.md).

**In Telegram (Mini App)** — the same site inside Telegram:

- sign-in without a button: Telegram passes a signed `initData`, the server verifies it
  (`POST /api/v1/auth/telegram-webapp`, key — HMAC "WebAppData" of the bot token) and
  returns a session token. Same Telegram id — same player, characters shared with the site;
- the session travels as `Authorization: Bearer …`: Telegram in a browser hosts the site
  in an iframe where cookies don't arrive;
- Telegram's theme and Back button; swiping down doesn't close the app mid-sheet;
- Telegram downloads the PDF itself (`downloadFile`), printing opens in the phone's
  browser — via a link with a short-lived `?link=…` token (5 minutes, GET only);
- "Share" also gives `https://t.me/voronin_dnd_bot?startapp=s_<token>` —
  the read-only sheet opens right inside Telegram.

The Telegram script (`telegram-web-app.js`) loads only when Telegram opened the page
(see `frontend/index.html`); the regular site doesn't contact telegram.org.

Setup in @BotFather (done by the bot owner):

1. `/mybots` → bot → **Bot Settings → Configure Mini App → Enable Mini App** →
   URL `https://dnd.voronin.app` — the bot profile gets an "Open" button.
2. **Bot Settings → Menu Button** → URL `https://dnd.voronin.app`, text
   "Лист персонажа" — a button next to the message field.
3. Link to the app: `https://t.me/voronin_dnd_bot?startapp`.
4. Bot avatar: `/setuserpic` → bot → send `assets/projects/dnd/telegram-avatar.png` from voronin.app.brand
   (formerly `branding/bot-avatar.png`)
   (640×640, the same d20 as the site icon; all icons are generated by
   `scripts/make_icons.py`).

**Testing locally without Telegram**: `.claude/launch.json` → `miniapp-check`
(test token `123456:TEST-TOKEN`). Sign `initData` with that token (as
`backend/tests/identity/test_auth.py::_init_data` does) and open
`http://localhost:8021/?x=1#tgWebAppData=<initData>&tgWebAppVersion=8.0&tgWebAppPlatform=android`.

## Secrets

- **Add a person** (so they can deploy): import their public GPG key and run
  `git-crypt add-gpg-user --trusted <fingerprint>` — the command commits by itself.
- **Revoking** can't go "back in time": whoever had the key could keep the old
  secrets. Rotate them: a new Cloudflare token, a new SSH key (update
  `authorized_keys` on the server), a new bot token.
- **Before committing** — `git-crypt status -e`: everything in `deploy/secrets/` must be
  `encrypted` (the `secrets-encrypted` hook checks this too).
- A secret that has ever been committed in plain text stays in history — it is rotated,
  not encrypted retroactively.

## Image

| | Size |
| --- | --- |
| on the server's disk | ~270 MB |
| upload archive | ~90 MB |

What keeps it at that size: python:3.12-slim (~120 MB), WeasyPrint with fontTools
(~60 MB), Pango/HarfBuzz and the DejaVu font for PDF (~25 MB), the compendium corpus
(~46 MB). Python dependencies are installed in a separate stage without `.pyc` and
without backend sources; uvicorn without `[standard]`.

## Memory

The container's `mem_limit` is in [deploy/compose.yml](../deploy/compose.yml); the VPS budget for all
projects is in vps-infra's `docs/platform.md` § 3. Measured on 2026-11-30 in the production image
(Python 3.12, heavy PDFs: multiclass 14, wizard 4, cleric 5, warlock 5, short and detailed, two rounds):

| Stage | RSS |
| --- | --- |
| app created | 98 MB |
| compendium loaded (3 818 entries, on first use) | 155 MB |
| during a PDF | peak 240 MB (cgroup peak 221 MB) |
| after PDFs | ~230 MB: WeasyPrint stays loaded; more renders don't add |

In production the idle process is ~190 MB (server, threads, caches). `MALLOC_ARENA_MAX=2` showed no
difference in this probe and stays as cheap insurance for the threadpool.

**PDFs render in a short-lived child process** (`export/infrastructure/pdf_process.py`): the server
builds the HTML, a fresh `forkserver` process (no preloaded modules) imports WeasyPrint, writes the PDF
and exits. The server never imports WeasyPrint; renders queue one at a time; a render that takes
longer than 60 s is killed and the next one gets a new process. Measured with uvicorn in the image
(5 PDFs, then 3 at once):

| | before | after |
| --- | --- | --- |
| server RSS after PDFs | 225–246 MB, grows with parallel PDFs | 178 MB, flat |
| cgroup anon after PDFs | +50 MB over idle | +21 MB (forkserver + resource tracker) |
| heavy PDF (multiclass 14, detailed) | peak 240 MB in the server | server 165 MB + child 80–100 MB, given back |
| time per PDF | ~0.4 s | ~1.0 s (the child imports WeasyPrint) |

Worst case in production ≈ 190 + 100 ≈ 290 MB → `mem_limit` can go to 384m after a week of real numbers.

## Pitfalls (already worked around)

- **Terraform `local-exec` on Windows**: the `external` provider can't reach Docker
  Desktop, and `cmd` breaks quotes in paths. That's why the app deploy is a Python script
  (now vps-infra's `deploy_app.py`), not Terraform.
- **PowerShell 5 reads `.ps1` without a BOM as cp1251** — Cyrillic breaks parsing; the
  `fix-byte-order-marker` hook leaves `.ps1` files alone.
- **Files for the server must have LF**: vps-infra's scripts strip `\r` before
  uploading.
- **`deploy/local/` is temporary only**: credentials and keys belong in `deploy/secrets/`.

## When something goes wrong

| Symptom | Where to look |
| --- | --- |
| `deploy.ps1` or CI: "… is encrypted" | `git-crypt unlock`; in CI — the `GIT_CRYPT_KEY` secret |
| "did not become healthy" … "rolled back" | the new release failed and the previous one runs again: the logs are in the output |
| HTTPS doesn't answer yet | `docker logs edge-caddy`: DNS not propagated yet or port 80 closed |
| SSH: `Permission denied (publickey)` | key permissions (see above) or the wrong key |
