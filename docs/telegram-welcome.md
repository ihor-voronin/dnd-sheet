# Welcome message from the bot

When someone signs in to the site for the first time (a new account, through the login widget on
the site or through the Mini App), or presses **Start** in the bot, the bot (@DnD_Sheet_VoroninAppBot) sends them one message: a
picture, a short caption in Ukrainian and a **"🎲 Відкрити лист персонажа"** button that opens the
site as a Mini App.

![The welcome picture](../backend/src/dndsheet/identity/infrastructure/telegram-welcome.png)

## What it says

The caption lists only what already works inside Telegram: it is the same site, opened as a
Mini App with automatic sign-in.

- creating a character step by step (2014 rules);
- the sheet in play: hit points, hit dice, rests, death saves, spells and slots, equipment and money;
- levelling up;
- PDF and printing;
- "Поділитися": send the read-only sheet to a chat, it opens right in Telegram;
- the Ukrainian compendium.

The text is `welcome_caption()` in `backend/src/dndsheet/identity/application/welcome.py`
(Telegram allows up to 1024 characters in a photo caption; a test checks it).

## When it is sent

- Only when the account is **created** (`LoginResult.created`): existing players never get it,
  and neither do dev-login users (negative ids) nor the "existing accounts only" sign-in of the
  MCP consent screen, which never creates accounts.
- **Once.** `users.welcomed_at` is set before sending (`UPDATE … WHERE welcomed_at IS NULL`), so
  two parallel calls can't send two messages. If sending fails, the flag is cleared again:
  `welcomed_at IS NULL` means "never received a welcome". Old accounts have `NULL` too; nothing
  resends to them.
- **After the response** (FastAPI `BackgroundTasks`): the sign-in doesn't wait for Telegram and
  can't fail because of it. Errors only go to the log (`dndsheet.identity.application.welcome`).

## When Telegram refuses

A bot can't write first to someone who never started it. So:

- the login widget now asks for it (`data-request-access="write"`: the "allow the bot to message
  you" tick in Telegram's sign-in window);
- in the Mini App opened from the bot's chat, the player has already started the bot.

If the player unticked it, or opened a `t.me/…?startapp` link without ever starting the bot,
the Bot API answers 403 ("bot can't initiate conversation with a user"). That is logged at
INFO level and the flag is cleared. The player gets the welcome as soon as they press
**Start** in the bot (next section).

## /start and the webhook

Telegram posts what players write to the bot to `POST /api/v1/telegram/webhook`
(`identity/api/telegram_webhook.py`). Only private chats with people are handled:

- **`/start`** (also `/start@bot payload`): the welcome, every time it's asked for. If the player
  has no account yet, `/start` creates one from Telegram's name and username (no photo: the
  first sign-in fills it in) and never overwrites an existing account's name or photo. Since
  the account then exists, opening the Mini App after Start doesn't send a second welcome, and
  `welcomed_at` is set, so nothing is sent automatically later.
- **any other text**: a short hint ("the sheet opens with the button below or the menu button;
  /start shows the welcome again") with the same button.
- everything else (groups, bots, stickers, edits) is ignored with 200.

The request is genuine only with the `X-Telegram-Bot-Api-Secret-Token` header the server gave
Telegram; otherwise 403. The secret is derived from the bot token (HMAC-SHA256), so there is no
extra secret to keep. The reply goes out after the HTTP response (Telegram retries anything
that isn't a quick 200).

**Registration is automatic**: on startup the app calls `setWebhook` (only `message` updates)
and `setMyCommands` (`/start`) in a background thread, but only when `DNDSHEET_PUBLIC_URL` is
https. A local run with the real bot's token therefore never steals the production webhook.
Several workers or restarts just set the same webhook again.

A bot has either a webhook or `getUpdates` (long polling), not both: once the webhook is set,
anything that polls this bot with `getUpdates` gets 409 Conflict. Nothing in this project polls;
don't point another tool (a chat bridge, a test script) at this bot's token.

## Turning it off

- `DNDSHEET_TELEGRAM_WELCOME=off` in the app's environment (vps-infra app env /
  `deploy/secrets/prod.env`): sign-in works as before, nothing is sent, the webhook answers 404
  and isn't registered. Telegram keeps the old webhook until it's removed:
  `https://api.telegram.org/bot<token>/deleteWebhook` (or BotFather), otherwise it keeps
  retrying and giving up.
- No `DNDSHEET_TELEGRAM_BOT_TOKEN` → no welcome either (and no Telegram sign-in at all).
- Tests: `backend/tests/conftest.py` sets `off` for the whole run; the welcome tests turn it on
  and swap in a fake bot, so no test talks to Telegram.

## The picture

`scripts/make_telegram_welcome.py` (Pillow, the site's fonts from `@fontsource`, theme.css
colors) draws 1280×720: the text on the left, and on the right a phone with the real sheet as it
looks on a phone (`branding/sheet-mobile.png`, the demo character in a local build, taken with
`scripts/mobile_screenshot.mjs`) in front of the printed sheet. The PNG lives next to the code
that sends it and ships in the wheel (`package-data`). The bot uploads it once per process, then
reuses Telegram's `file_id`.

## Seeing it yourself

```powershell
$env:DNDSHEET_TELEGRAM_BOT_TOKEN = "<token>"
.venv/Scripts/python.exe scripts/send_telegram_welcome.py <your telegram id>
```

That sends the same message straight through the Bot API, without touching the database.
