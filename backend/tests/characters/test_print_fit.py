"""Головна сторінка аркуша не розростається: зміст умінь, трекери й примітки — скільки влазить."""

from __future__ import annotations

from typing import Any

from dndsheet.characters.api.print_fit import fit_main_page, toc_entries


def tracker(name: str) -> dict[str, Any]:
    return {"title": name, "unit": "", "group": "", "meta": "", "marks": "", "big": "0"}


def view(features: int = 4, trackers: int = 0, attacks: int = 2, resources: int = 1, notes: int = 0) -> dict[str, Any]:
    return {
        "features": [
            {
                "title": "Воїн",
                "items": [
                    {"title": f"Уміння {index}", "meta": f"{index + 1} рівень · Книга гравця"}
                    for index in range(features)
                ]
                + [
                    {"title": "Покращення характеристик", "meta": f"{level} рівень · Книга гравця"}
                    for level in (4, 6, 8)
                ],
            }
        ],
        "species_traits": [{"title": "Темний зір"}],
        "background": {"feature": {"title": "Військове звання"}},
        "attacks": [{"title": "Меч", "notes": "Універсальна (1d10)"}] * attacks,
        "resources": [{"title": "Друге дихання", "en": "Second Wind", "recharge": "короткий відпочинок"}] * resources,
        "trackers": {"main": [tracker(f"Т{index}") for index in range(min(trackers, 4))], "more": [], "notes": []},
        "skills": [{}] * 18,
        "proficiencies": [("Броня", "легка броня, середня броня, щити"), ("Мови", "спільна")],
        "senses": [],
        "effect_notes": [
            f"Примітка {index}: перевага на рятівні кидки проти страху — від виду" for index in range(notes)
        ],
    }


def test_repeated_features_merge_into_one_line_with_levels() -> None:
    entries = toc_entries(view(features=2))
    assert entries[:3] == [
        {"title": "Уміння 0", "meta": "1 рівень"},
        {"title": "Уміння 1", "meta": "2 рівень"},
        {"title": "Покращення характеристик", "meta": "4, 6, 8 рівні"},
    ]
    assert entries[-2:] == [
        {"title": "Темний зір", "meta": "вид"},
        {"title": "Військове звання", "meta": "передісторія"},
    ]


def test_a_small_sheet_keeps_everything() -> None:
    page = view(trackers=2, notes=2)
    fit_main_page(page)
    assert page["toc_more"] == 0 and len(page["toc"]) == 7
    assert len(page["trackers"]["main"]) == 2 and page["effect_notes_more"] == 0


def test_too_many_features_end_with_and_n_more() -> None:
    page = view(features=60)
    fit_main_page(page)
    shown, more = len(page["toc"]), page["toc_more"]
    assert more > 0 and shown + more == len(toc_entries(view(features=60)))
    assert (shown + 1) % 2 == 0  # дві колонки по рівній кількості рядків, останній — «…і ще N»


def test_trackers_leave_the_main_page_when_features_would_not_fit() -> None:
    page = view(features=60, trackers=4, attacks=8, resources=6)
    fit_main_page(page)
    assert len(page["trackers"]["main"]) < 4
    assert len(page["trackers"]["more"]) == 4 - len(page["trackers"]["main"])


def test_notes_that_do_not_fit_go_to_the_extra_sheets() -> None:
    page = view(notes=40)
    fit_main_page(page)
    assert 0 < len(page["effect_notes"]) < 40
    assert page["effect_notes_more"] == 40 - len(page["effect_notes"])
    assert len(page["effect_notes_all"]) == 40
