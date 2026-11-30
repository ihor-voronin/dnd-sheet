# Error reporting

Errors go to Sentry (SaaS, EU region, organization voronin-app; owner's decision 2026-11-30, rules in
voronin.app.brand `docs/guide/analytics.md`, setup in voronin.app.stats `docs/errors.md`). They don't
depend on analytics consent: technical data, no cookies, no data of people.

| Part | Project | Where it's set up | When it reports |
| --- | --- | --- | --- |
| Backend (FastAPI) | `dnd-api` | `api/app.py` `_configure_errors`; DSN `DNDSHEET_SENTRY_DSN` in `deploy/secrets/prod.env` | unhandled exceptions (the 500 page / problem+json); 4xx never |
| Frontend (React) | `dnd-web` | `frontend/src/errors.ts`, started from `main.tsx`; DSN `DNDSHEET_SENTRY_WEB_DSN` in `prod.env`, handed to the SPA by `/api/v1/auth/config` (`errors_dsn`) | only on dnd.voronin.app when the server gives a DSN; the SDK loads as a separate chunk after the app starts |

- No personal data: `send_default_pii` / `sendDefaultPii` false, no tracing, no Replay. Don't put
  names, emails, id `sub`, Telegram ids or character names into contexts, tags or exception texts;
  the organization's Data Scrubber (IPs not stored, emails and our keys like `telegram_id`,
  `character_name`, `sub` stripped, Enhanced Privacy) removes what leaks anyway; dnd-web also drops
  errors from localhost, browser extensions and bots.
- Release = the git sha of the build: `Dockerfile` takes `ARG GIT_SHA` (→ `VITE_RELEASE`,
  `DNDSHEET_RELEASE`); deploy.yml asks vps-infra's deploy-app.yml (v1) for it with `git-sha: true`.
- Locally and in tests nothing is sent (no DSN, not the production host). DSNs live only in the
  encrypted `prod.env` (the secrets scanner rejects them in plain files).
- The site sends no Content-Security-Policy; if one appears, `connect-src` needs
  `https://o4512520735293440.ingest.de.sentry.io`.
