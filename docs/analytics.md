# Analytics

dnd.voronin.app counts visits with Google Analytics 4 — **only after «Дозволити аналітику»** in the
voronin.app family's consent banner (owner's decision, 2026-11-30; rules: voronin.app.brand
`docs/guide/analytics.md` and `docs/components/Consent.md`; the stream: voronin.app.stats
`docs/analytics.md`). Measurement id `G-R4FJXTZ27P` (property «voronin.app», stream dnd).

- **The banner** is the brand's `components/consent.js`, copied byte for byte to
  `frontend/public/static/consent.js` (served at `/static/consent.js`; update it by copying the
  brand's file, the copy's commit is in `frontend/.prettierignore`). Styles in dnd's look:
  `frontend/public/static/consent.css`. Both pages load them: `frontend/index.html` (the app) and
  `backend/src/dndsheet/site/api/templates/base.html.jinja` (compendium and guides).
- **Until consent nothing goes to Google:** gtag.js isn't loaded and the app queues nothing. The choice
  is the cookie `vo_consent` on `.voronin.app` for a year (one answer for the whole family);
  «Налаштування cookies» in both footers reopens the banner (`[data-consent-open]`).
- **Off the production domain** GA's own opt-out flag (`ga-disable-G-R4FJXTZ27P`) is set before
  consent.js: local runs and tests send nothing even after a click.
- **No personal data:** no names, emails, ids, character names, texts or query strings. The app's
  hash routes carry character ids, share tokens and Telegram's launch data, so the app runs with
  `data-pageview="manual"` and sends its own page views: `page_location` is the origin plus a path
  template, `page_title` a generic name (`document.title` holds character names) —
  `frontend/src/analytics.ts` (through consent.js's `VoConsent.page()` / `VoConsent.event()`, which also
  reset the defaults every later GA4 event inherits), `analyticsPath` in `App.tsx`.
- **Enhanced measurement** is on for the stream (owner's decision): scrolls, outbound links, site
  search, forms, downloads. Nothing of ours leaks through it: no query strings anywhere; the PDF links
  (`/export/pdf`) have no file extension, so GA doesn't count them as downloads (`pdf_export` does);
  the only `<form>` is the local dev login.

| Where | What |
| --- | --- |
| Compendium pages (`/kb`, guides) | page view from consent.js (path without query; paths have no ids of people); `search` `{search_term}` when someone stops typing in the section filter (1.5 s): up to 100 characters, never anything that looks like an email or a phone number |
| The app (SPA) | `page_view` with templates `/`, `/create`, `/character/:id`, `/character/:id/level-up`, `/s/:token`, `/bugs`, `/mcp`, `/404`; again for the current page when consent comes mid-session (`vo:consent`) |
| Wizard | `wizard_step` `{step}` on every step shown (the funnel), `character_create` on finish |
| Sheet | `pdf_export` (owner and shared view), `share_create` |
| Not tracked | OAuth consent, error pages (404/500 from the server), sign-in (id.voronin.app) |

The site sends no Content-Security-Policy; if one appears, it needs `https://www.googletagmanager.com`
and `https://*.google-analytics.com` in `script-src` and `connect-src`.

A new event needs a row in the brand's table (snake_case) in the same PR.
