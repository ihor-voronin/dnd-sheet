"""Вітання від бота: картинка й короткий опис того, що можна в Telegram, і відповіді на /start.

Автоматично вітання надсилається один раз — коли акаунт щойно створено (перший вхід через
віджет на сайті чи з Mini App). Позначка `welcomed_at` у користувача ставиться *до*
надсилання, тож двоє одночасних викликів не надішлють двох вітань; не дійшло — позначку знято
(NULL означає «вітання не отримав»). Будь-яка помилка лише пишеться в журнал: на вхід вона
не впливає.

Telegram не дає ботові писати першим тому, хто його не запускав і не дозволив повідомлення
(галочка у віджеті входу — `data-request-access="write"`). Тоді Bot API відповідає 403 —
це звичайний випадок, а не збій. Такий гравець отримає вітання, коли натисне «Start» у боті:
`/start` надходить вебхуком (identity/api/telegram_webhook.py) і завжди відповідає вітанням.
Якщо акаунта ще немає, `/start` його створює (без фото — його дасть перший вхід), тож
перше відкриття Mini App після «Start» уже не вітає вдруге."""

from __future__ import annotations

import hashlib
import hmac
import html
import logging
from dataclasses import dataclass

from dndsheet.identity.domain.ports import BotCannotWrite, UserStore, WelcomeBot
from dndsheet.identity.domain.user import TelegramProfile, User

log = logging.getLogger(__name__)

#: Текст кнопки, що відкриває сайт як Mini App. Без емодзі: голос сім'ї voronin.app.
BUTTON = "Відкрити лист персонажа"

#: Підпис до картинки: Telegram приймає до 1024 символів (без HTML-розмітки).
CAPTION_LIMIT = 1024

#: Куди Telegram надсилає оновлення.
WEBHOOK_PATH = "/api/v1/telegram/webhook"

#: Меню команд бота.
COMMANDS = [("start", "Привітання й кнопка листа персонажа")]

#: Відповідь на будь-яке інше повідомлення боту.
HELP = "Лист персонажа відкривається кнопкою нижче або кнопкою меню бота.\nКоманда /start покаже привітання ще раз."


def webhook_secret(bot_token: str) -> str:
    """Секрет вебхука (`X-Telegram-Bot-Api-Secret-Token`), виведений із токена бота.

    Окремого секрету в середовищі не треба, а без токена бота його не вгадати. Лише [0-9a-f]:
    Telegram дозволяє в секреті A-Z, a-z, 0-9, `_` і `-`.
    """
    return hmac.new(bot_token.encode("utf-8"), b"dndsheet-telegram-webhook", hashlib.sha256).hexdigest()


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

    def welcome(self, user: User, *, again: bool = False) -> bool:
        """Надіслати вітання; `True` — надіслано. Ніколи не кидає винятків.

        `again` — гравець сам попросив (`/start`): надіслати, навіть якщо вітання вже було.
        """
        # Користувачі входу для розробки мають відʼємний id, а гравці id.voronin.app без Telegram — жодного.
        if not user.has_telegram or user.telegram_id is None:
            return False
        try:
            claimed = self.users.claim_welcome(user.id)
        except Exception:
            log.exception("вітання: не вдалося позначити користувача %s", user.id)
            return False
        if not claimed and not again:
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
        if claimed:
            try:
                self.users.release_welcome(user.id)
            except Exception:
                log.exception("вітання: не вдалося зняти позначку з користувача %s", user.id)
        return False

    def start(self, profile: TelegramProfile) -> bool:
        """`/start` у боті: завести акаунт, якщо його немає, і надіслати вітання (щоразу)."""
        try:
            user, created = self.users.ensure_telegram(profile)
        except Exception:
            log.exception("/start: не вдалося завести користувача")
            return False
        if created:
            log.info("/start: новий користувач %s", user.id)
        return self.welcome(user, again=True)

    def help(self, chat_id: int) -> None:
        """Будь-яке інше повідомлення: куди натиснути. Помилка — лише в журнал."""
        try:
            self.bot.send_message(chat_id, HELP, self._button())
        except Exception as exc:
            log.warning("бот: підказку не надіслано: %s", exc)

    def register(self, bot_token: str) -> bool:
        """Вказати Telegram адресу вебхука й меню команд; `True` — вдалося.

        Лише для https-адреси сайту: локальний запуск із токеном справжнього бота не має
        перехопити його вебхук на `http://localhost`.
        """
        if not self.site_url.startswith("https://"):
            log.info("бот: адреса сайту не https — вебхук не реєструю")
            return False
        try:
            self.bot.set_webhook(f"{self.site_url}{WEBHOOK_PATH}", webhook_secret(bot_token))
            self.bot.set_commands(COMMANDS)
        except Exception as exc:
            log.warning("бот: вебхук не зареєстровано: %s", exc)
            return False
        log.info("бот: вебхук %s%s зареєстровано", self.site_url, WEBHOOK_PATH)
        return True

    def _button(self) -> tuple[str, str] | None:
        # Mini App відкривається лише за https-адресою; локально (http://localhost) кнопки немає.
        if not self.site_url.startswith("https://"):
            return None
        return BUTTON, f"{self.site_url}/"
