#!/usr/bin/env python3
"""Send the bot's welcome (picture, caption, button) to one Telegram chat: to see how it looks.

    $env:DNDSHEET_TELEGRAM_BOT_TOKEN = "<token>"
    .venv/Scripts/python.exe scripts/send_telegram_welcome.py <telegram id>

The same message a new player gets (identity/application/welcome.py), sent straight through
the Bot API: no database, no `welcomed_at` flag. The bot can write only to someone who started
it or allowed messages in the login widget; otherwise Telegram answers 403. The token comes
only from the environment and is never printed. DNDSHEET_PUBLIC_URL sets the site address
(default https://dnd.voronin.app).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from dndsheet.identity.application.welcome import BUTTON, welcome_caption  # noqa: E402
from dndsheet.identity.infrastructure.telegram_bot import TelegramBot, welcome_photo  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not argv[1].lstrip("-").isdigit():
        print(__doc__)
        return 2
    token = os.environ.get("DNDSHEET_TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("set DNDSHEET_TELEGRAM_BOT_TOKEN first")
        return 2
    site = os.environ.get("DNDSHEET_PUBLIC_URL", "https://dnd.voronin.app").strip().rstrip("/")
    button = (BUTTON, f"{site}/") if site.startswith("https://") else None
    TelegramBot(token).send_photo(int(argv[1]), welcome_photo(), welcome_caption(site), button)
    print(f"sent to {argv[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
