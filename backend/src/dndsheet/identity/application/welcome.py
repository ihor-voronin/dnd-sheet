"""Вітання від бота новому гравцеві: картинка й короткий опис того, що можна в Telegram.

Надсилається один раз — коли акаунт щойно створено (перший вхід через віджет на сайті чи
з Mini App). Позначка `welcomed_at` у користувача ставиться *до* надсилання, тож двоє
одночасних викликів не надішлють двох вітань; не дійшло — позначку знято (NULL означає
«вітання не отримав»). Будь-яка помилка лише пишеться в журнал: на вхід вона не впливає.

Telegram не дає ботові писати першим тому, хто його не запускав і не дозволив повідомлення
(галочка у віджеті входу — `data-request-access="write"`). Тоді Bot API відповідає 403 —
це звичайний випадок, а не збій.
"""

from __future__ import annotations

import html
import logging
from dataclasses import dataclass

from dndsheet.identity.domain.ports import BotCannotWrite, UserStore, WelcomeBot
from dndsheet.identity.domain.user import User

log = logging.getLogger(__name__)

#: Текст кнопки, що відкриває сайт як Mini App.
BUTTON = "🎲 Відкрити лист персонажа"

#: Підпис до картинки: Telegram приймає до 1024 символів (без HTML-розмітки).
CAPTION_LIMIT = 1024


def welcome_caption(site_url: str) -> str:
    """Що можна робити з персонажем у Telegram — лише те, що вже працює в Mini App."""
    host = site_url.split("://", 1)[-1]
    link = f'<a href="{html.escape(site_url, quote=True)}">{html.escape(host)}</a>'
    return "\n".join(
        [
            "<b>Вітаємо в «Листі персонажа» D&amp;D 5e!</b>",
            "",
            "Тепер усе з персонажами можна робити просто тут, у Telegram: кнопка нижче "
            "(або кнопка меню бота) відкриває лист як застосунок, і входити вдруге не треба.",
            "",
            "<b>Що там є:</b>",
            "• створення героя крок за кроком за правилами 2014 року;",
            "• лист у грі: хіти, кістки хітів, відпочинки, рятівні кидки від смерті, "
            "заклинання й комірки, спорядження й гроші;",
            "• підвищення рівня;",
            "• PDF і друк листа;",
            "• «Поділитися»: лист можна надіслати в чат друзям чи майстрові — "
            "він відкриється одразу в Telegram, лише для перегляду;",
            "• довідник українською: заклинання, класи, предмети, правила.",
            "",
            f"Персонажі ті самі, що й на {link}: змінили тут — видно там.",
        ]
    )


@dataclass(slots=True)
class WelcomeService:
    users: UserStore
    bot: WelcomeBot
    photo: bytes
    site_url: str

    def welcome(self, user: User) -> bool:
        """Надіслати вітання; `True` — надіслано. Ніколи не кидає винятків."""
        # Користувачі входу для розробки мають відʼємний id: у Telegram їх немає.
        if user.telegram_id <= 0:
            return False
        try:
            if not self.users.claim_welcome(user.id):
                return False
        except Exception:
            log.exception("вітання: не вдалося позначити користувача %s", user.id)
            return False
        try:
            self.bot.send_photo(user.telegram_id, self.photo, welcome_caption(self.site_url), self._button())
        except BotCannotWrite as exc:
            log.info("вітання: бот не може написати користувачу %s першим (%s)", user.id, exc)
        except Exception as exc:
            log.warning("вітання: не надіслано користувачу %s: %s", user.id, exc)
        else:
            log.info("вітання: надіслано користувачу %s", user.id)
            return True
        try:
            self.users.release_welcome(user.id)
        except Exception:
            log.exception("вітання: не вдалося зняти позначку з користувача %s", user.id)
        return False

    def _button(self) -> tuple[str, str] | None:
        # Mini App відкривається лише за https-адресою; локально (http://localhost) кнопки немає.
        if not self.site_url.startswith("https://"):
            return None
        return BUTTON, f"{self.site_url}/"
