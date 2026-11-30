# Analytics

dnd.voronin.app uses the voronin.app family's Umami on stats.voronin.app (rules: voronin.app.brand
`docs/guide/analytics.md`; how to connect: voronin.app.stats `docs/analytics.md`). No cookies, no IP,
no personal data, Do Not Track respected, query strings never sent; only on the production domain.

| Where | What |
| --- | --- |
| Compendium pages (`/kb`, guides) | page views (automatic; paths have no ids of people); `kb-search` once per page when someone types in the section filter (no text) |
| The app (SPA) | page views sent by the app with path templates: `/`, `/create`, `/character/:id`, `/character/:id/level-up`, `/s/:token`, `/bugs`, `/mcp`, `/404` — never real ids or tokens (`src/analytics.ts`, `analyticsPath` in `App.tsx`) |
| Wizard | `wizard-step` `{step}` on every step shown (the funnel), `character-create` on finish |
| Sheet | `pdf-export` (owner and shared view), `share-create` |
| Not tracked | OAuth consent, error pages (404/500 from the server), sign-in (id.voronin.app) |

Data lives a year. A new event needs a row in the brand's table in the same PR.
