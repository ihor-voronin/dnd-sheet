"""PDF у дочірньому процесі: свіжий процес на кожен рендер, тайм-аут і відновлення після збою."""

from __future__ import annotations

import multiprocessing
import os
import time
from pathlib import Path

import pytest
from dndsheet.export.domain.renderer import RendererError
from dndsheet.export.infrastructure import pdf_process
from dndsheet.export.infrastructure.pdf_process import PdfFailed, PdfProcess
from dndsheet.export.infrastructure.pdf_renderer import PdfRenderer


# Цілі для дочірнього процесу — на рівні модуля, щоб їх можна було передати туди.
def _pid(html: str, base_url: str) -> bytes:
    return f"{os.getpid()}|{html}|{base_url}".encode()


def _slow(html: str, base_url: str) -> bytes:
    time.sleep(30)
    return b""


def _crash(html: str, base_url: str) -> bytes:
    os._exit(3)


def _fails(html: str, base_url: str) -> bytes:
    raise PdfFailed("зламаний шаблон")


def test_every_render_runs_in_a_fresh_child_process() -> None:
    process = PdfProcess(target=_pid)
    first = process.write_pdf("<p>1</p>", "/templates").decode().split("|")
    second = process.write_pdf("<p>2</p>", "/templates").decode().split("|")
    assert first[1:] == ["<p>1</p>", "/templates"]
    assert int(first[0]) != os.getpid()
    # max_tasks_per_child=1: кожен PDF — новий процес, пік памʼяті йде разом із ним.
    assert first[0] != second[0]


def test_a_hung_render_is_killed_and_the_next_one_gets_a_new_process() -> None:
    process = PdfProcess(timeout=1, target=_slow)
    started = time.monotonic()
    with pytest.raises(PdfFailed, match="за 1 с"):
        process.write_pdf("<p/>", "/")
    assert time.monotonic() - started < 10
    process._target = _pid  # noqa: SLF001 — той самий обʼєкт, наступний рендер у новому процесі
    assert int(process.write_pdf("<p/>", "/").split(b"|")[0]) != os.getpid()


def test_a_crashed_child_is_reported_and_the_pool_recovers() -> None:
    process = PdfProcess(target=_crash)
    with pytest.raises(PdfFailed, match="несподівано"):
        process.write_pdf("<p/>", "/")
    process._target = _pid  # noqa: SLF001
    assert b"|<p/>|/" in process.write_pdf("<p/>", "/")


def test_a_weasyprint_error_comes_back_as_pdf_failed() -> None:
    with pytest.raises(PdfFailed, match="зламаний шаблон"):
        PdfProcess(target=_fails).write_pdf("<p/>", "/")


def test_the_child_body_sends_the_result_or_the_error_back() -> None:
    receive, send = multiprocessing.Pipe(duplex=False)
    pdf_process._run(send, _pid, "<p/>", "/")  # noqa: SLF001
    status, payload = receive.recv()
    assert status == "ok" and payload.endswith(b"|<p/>|/")
    receive, send = multiprocessing.Pipe(duplex=False)
    pdf_process._run(send, _fails, "<p/>", "/")  # noqa: SLF001
    assert receive.recv() == ("failed", "зламаний шаблон")


class _FailingProcess:
    def write_pdf(self, html: str, base_url: str) -> bytes:
        raise PdfFailed("не встиг")


def test_the_renderer_turns_a_failed_render_into_a_renderer_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(PdfRenderer, "available", lambda self: True)
    renderer = PdfRenderer(process=_FailingProcess())  # type: ignore[arg-type]
    with pytest.raises(RendererError, match="не встиг"):
        renderer._write_pdf("<p/>")  # noqa: SLF001


def test_write_pdf_makes_a_pdf_and_wraps_weasyprint_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    weasyprint = pytest.importorskip("weasyprint", reason="WeasyPrint недоступний у цьому середовищі")
    assert pdf_process._write_pdf("<p>Привіт</p>", str(tmp_path)).startswith(b"%PDF")  # noqa: SLF001

    class Broken:
        def __init__(self, **_: object) -> None:
            raise ValueError("bad css")

    monkeypatch.setattr(weasyprint, "HTML", Broken)
    with pytest.raises(PdfFailed, match="ValueError: bad css"):
        pdf_process._write_pdf("<p/>", str(tmp_path))  # noqa: SLF001
