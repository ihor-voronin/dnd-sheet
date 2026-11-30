# Error reporting

Errors go to GlitchTip on stats.voronin.app through the Sentry SDK (voronin.app.stats
`docs/errors.md`). Grafana shows them on «Помилки» and «Нові помилки за 24 год».

| Part | Project | Where it's set up | When it reports |
| --- | --- | --- | --- |
| Backend (FastAPI) | `dnd-api` | `api/app.py` `_configure_errors`; DSN `DNDSHEET_SENTRY_DSN` in `deploy/secrets/prod.env` | unhandled exceptions (the 500 page / problem+json); 4xx never |
| Frontend (React) | `dnd-web` | `frontend/src/errors.ts`, started from `main.tsx`; DSN `DNDSHEET_SENTRY_WEB_DSN` in `prod.env`, handed to the SPA by `/api/v1/auth/config` (`errors_dsn`) | only on dnd.voronin.app when the server gives a DSN; the SDK loads as a separate chunk after the app starts |

- No personal data: `send_default_pii` / `sendDefaultPii` false, no tracing, no Replay. Don't put
  names, emails, id `sub`, Telegram ids or character names into contexts, tags or exception texts;
  GlitchTip strips what leaks anyway.
- Release = the git sha of the build: `Dockerfile` takes `ARG GIT_SHA` (→ `VITE_RELEASE`,
  `DNDSHEET_RELEASE`); deploy.yml asks vps-infra's deploy-app.yml (v1) for it with `git-sha: true`.
- Locally and in tests nothing is sent (no DSN, not the production host). DSNs live only in the
  encrypted `prod.env` (the secrets scanner rejects them in plain files).
