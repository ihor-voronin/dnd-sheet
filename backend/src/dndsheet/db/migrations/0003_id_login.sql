-- Вхід через id.voronin.app (OIDC, docs/auth.md).
--
-- `subject` — `sub` акаунта id.voronin.app; NULL, доки гравець не ввійшов через id. Старого гравця
-- (лише `telegram_id`) звʼязує з акаунтом id перший вхід за claim'ом `telegram_id`.
-- `telegram_id` більше не обовʼязковий: гравець, що входить через id лише Google, Telegram не має.
-- UNIQUE лишається, а NULL-и в Postgres між собою не конфліктують.
-- `sessions.sid` — сесія id.voronin.app, з якої видано нашу: за ним вихід із id (back-channel
-- logout) закриває саме її.
ALTER TABLE users ADD COLUMN subject text UNIQUE;
ALTER TABLE users ALTER COLUMN telegram_id DROP NOT NULL;
ALTER TABLE sessions ADD COLUMN sid text;
CREATE INDEX sessions_sid ON sessions (sid);
