-- Вихід без зайвої сторінки на id.voronin.app (docs/auth.md).
--
-- `sessions.id_token` — id_token, з яким id видав цю сесію. На виході він іде в `end_session` як
-- `id_token_hint`: тоді id закриває саме цю свою сесію й одразу повертає на сайт, без сторінки
-- вибору сесії. NULL — сесії через Telegram і видані до цієї міграції: вихід як раніше.
ALTER TABLE sessions ADD COLUMN id_token text;
