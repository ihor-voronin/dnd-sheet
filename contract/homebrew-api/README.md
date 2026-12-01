# homebrew.voronin.app → dnd: pinned API description

A byte copy of `api/` in voronin.app.homebrew at **3c0e30f** (#31). homebrew owns these files; dnd pins them
so its client (`compendium/infrastructure/homebrew_library.py`: `catalog`, `record`) is tested against the
same shapes. To update: copy the files again from homebrew's `api/` and change the commit above.

- `dnd-catalog.md`: the two endpoints (`GET /api/v1/dnd/catalog`, `GET /api/v1/dnd/entries/{id}?version=n`),
  auth (`sub = "dnd-catalog"`), caching and errors.
- `catalog.schema.json`, `entry.schema.json`: the answers.
- `fixtures/catalog-species.json`: a real list answer.
