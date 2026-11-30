"""WeasyPrint у короткоживучому дочірньому процесі: HTML туди, PDF назад.

Навіщо. Рендер PDF — найбільший пік памʼяті застосунку (заміри в docs/deploy.md § Memory):
у самому процесі сервера WeasyPrint після першого PDF лишається завантаженим (+~75 МБ),
а CPython пам'ять системі майже не віддає. У дочірньому процесі весь пік (80–100 МБ)
зникає разом із процесом, а сервер WeasyPrint не імпортує взагалі.

Як:

* Окремий `multiprocessing.Process` на кожен рендер: процес живе лише під час рендеру,
  між рендерами нема ні його, ні запасного (пул процесів тримав би запасний напоготові).
* Контекст `forkserver` без попереднього імпорту: сервер-розвилка стартує ліниво (при
  першому PDF) і нічого не тримає, тож дочірній процес не успадковує ~150 МБ сервера.
  Де `forkserver` нема (Windows) — `spawn`.
* Цей модуль імпортує лише стандартну бібліотеку: дочірній процес імпортує його, щоб
  знайти `_write_pdf`, і не мусить тягнути застосунок.
* Тайм-аут (60 с): завислий рендер вбивається, наступний PDF іде в новий процес —
  інакше один завислий рендер заблокував би всі наступні.
* Замок: рендери стоять у черзі й не множать пік; тайм-аут рахується від початку власного
  рендеру, а не від постановки в чергу.
"""

from __future__ import annotations

import multiprocessing
import threading
from collections.abc import Callable
from multiprocessing.connection import Connection

#: Скільки чекати на один PDF. Найважчий аркуш (мультиклас 14, з поясненнями) — ~3 с.
TIMEOUT_SECONDS = 60.0


class PdfUnavailable(Exception):
    """У середовищі нема WeasyPrint (або його системних бібліотек)."""


class PdfFailed(Exception):
    """WeasyPrint не зміг зробити PDF, процес упав або не встиг за тайм-аут."""


def _write_pdf(html: str, base_url: str) -> bytes:
    """Виконується в дочірньому процесі. Винятки — прості, щоб їх можна було передати назад."""
    try:
        from weasyprint import HTML
    except ImportError as exc:  # pragma: no cover — у робочому образі WeasyPrint є
        raise PdfUnavailable(str(exc)) from None
    try:
        return HTML(string=html, base_url=base_url).write_pdf()
    except Exception as exc:  # noqa: BLE001 — помилки WeasyPrint різнорідні й не завжди серіалізуються
        raise PdfFailed(f"{type(exc).__name__}: {exc}") from None


def _run(connection: Connection, target: Callable[[str, str], bytes], html: str, base_url: str) -> None:
    """Тіло дочірнього процесу: результат або виняток — назад через канал."""
    try:
        connection.send(("ok", target(html, base_url)))
    except PdfUnavailable as exc:  # pragma: no cover — у робочому образі WeasyPrint є
        connection.send(("unavailable", str(exc)))
    except Exception as exc:  # noqa: BLE001 — будь-яка помилка рендеру стає PdfFailed у батьківському процесі
        connection.send(("failed", str(exc)))
    finally:
        connection.close()


def _context() -> multiprocessing.context.BaseContext:
    if "forkserver" in multiprocessing.get_all_start_methods():
        context = multiprocessing.get_context("forkserver")
        # Без попереднього імпорту `__main__`: сервер-розвилка лишається порожнім інтерпретатором.
        context.set_forkserver_preload([])
        return context
    return multiprocessing.get_context("spawn")  # pragma: no cover — Windows


class PdfProcess:
    """Рендерить PDF в окремому процесі; один рендер за раз."""

    def __init__(self, timeout: float = TIMEOUT_SECONDS, target: Callable[[str, str], bytes] = _write_pdf) -> None:
        self.timeout = timeout
        self._target = target
        self._lock = threading.Lock()

    def write_pdf(self, html: str, base_url: str) -> bytes:
        with self._lock:
            context = _context()
            receive, send = context.Pipe(duplex=False)
            process = context.Process(target=_run, args=(send, self._target, html, base_url), daemon=True)
            process.start()
            send.close()
            try:
                if not receive.poll(self.timeout):
                    process.kill()
                    raise PdfFailed(f"PDF не згенерувався за {self.timeout:g} с")
                try:
                    status, payload = receive.recv()
                except EOFError:
                    raise PdfFailed("процес рендеру PDF несподівано завершився") from None
            finally:
                receive.close()
                process.join(5)
                if process.is_alive():  # pragma: no cover — процес не вийшов сам після відповіді
                    process.kill()
                    process.join()
        if status == "ok":
            return payload
        if status == "unavailable":  # pragma: no cover
            raise PdfUnavailable(payload)
        raise PdfFailed(payload)


#: Спільний для застосунку: один рендер за раз на весь процес сервера.
PDF_PROCESS = PdfProcess()
