"""Трекери кампанії: межі, рівні, відновлення на відпочинку і готові шаблони систем."""

from __future__ import annotations

import pytest
from dndsheet.characters.domain.tracker_presets import PRESETS, preset
from dndsheet.characters.domain.trackers import Tracker, tracker_from_json
from dndsheet.shared.errors import NotFoundError, ValidationError


def contamination(value: int = 0) -> Tracker:
    return tracker_from_json("c1", {**preset("drakkenheim-contamination").trackers[0]}, value=value)


def test_every_preset_builds_valid_trackers() -> None:
    keys = [item.key for item in PRESETS]
    assert len(keys) == len(set(keys))
    systems = {item.system for item in PRESETS}
    assert {"Загальні", "Посібник Майстра (DMG)", "Theros (MOT)"} <= systems
    for item in PRESETS:
        assert item.trackers, item.key
        for index, definition in enumerate(item.trackers):
            tracker = tracker_from_json(f"t{index}", definition)
            assert tracker.value == tracker.start


def test_track_shows_reached_and_next_level() -> None:
    tracker = contamination(0)
    assert tracker.level is None and tracker.next_level.at == 1
    tracker = tracker.moved(+3)
    assert tracker.level.label == "Рівень 3" and tracker.next_level.at == 4
    final = tracker.moved(+10)
    assert final.value == 6 and final.level.mark == "final" and final.next_level is None


def test_value_stays_inside_bounds() -> None:
    tracker = contamination(2)
    assert tracker.moved(-5).value == 0
    with pytest.raises(ValidationError):
        tracker.with_value(7)
    with pytest.raises(ValidationError):
        tracker_from_json("x", {"name": "Пусте", "kind": "pips", "min": 0, "max": 21})
    with pytest.raises(ValidationError):
        tracker_from_json("x", {"name": "Доріжка", "kind": "track", "min": 0, "max": None})
    with pytest.raises(ValidationError):
        tracker_from_json(
            "x", {"name": "Рівні", "kind": "track", "levels": [{"at": 2, "label": "a"}, {"at": 1, "label": "b"}]}
        )
    with pytest.raises(ValidationError):
        tracker_from_json("x", {"name": "Зайве", "colour": "red"})


def test_unbounded_counter_goes_negative() -> None:
    faction = tracker_from_json("f", preset("drakkenheim-factions").trackers[0])
    assert faction.min is None and faction.max is None
    assert faction.moved(-3).value == -3


def test_score_has_a_modifier() -> None:
    honor = tracker_from_json("h", preset("dmg-honor").trackers[0])
    assert (honor.value, honor.modifier) == (10, 0)
    assert honor.with_value(15).modifier == 2 and honor.with_value(7).modifier == -2


def test_rest_recharges_only_what_it_should() -> None:
    torch = tracker_from_json("t", {"name": "Факел", "max": 60, "start": 60, "recharge": "long"}, value=20)
    uses = tracker_from_json("u", preset("pips").trackers[0], value=3)
    stepwise = tracker_from_json(
        "s",
        {"name": "Втома", "kind": "pips", "max": 5, "recharge": "long", "recharge_to": "min", "recharge_by": 1},
        value=4,
    )
    assert torch.recharges_on("long") and not torch.recharges_on("short")
    assert torch.recharged().value == 60
    assert uses.recharged().value == 0
    assert stepwise.recharged().value == 3
    assert not contamination(4).recharges_on("long")


def test_print_rule_keeps_what_survives_the_session() -> None:
    assert contamination(4).prints_value
    assert not tracker_from_json("u", preset("pips").trackers[0]).prints_value
    forced = tracker_from_json("u", {**preset("pips").trackers[0], "print": "value"})
    assert forced.prints_value


def test_json_round_trip() -> None:
    tracker = contamination(5)
    again = tracker_from_json(tracker.id, tracker.to_json())
    assert again == tracker


def test_unknown_preset() -> None:
    with pytest.raises(NotFoundError):
        preset("nope")
