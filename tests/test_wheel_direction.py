"""Tests for wheel-direction parsing from evdev REL events."""

from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.wheel_direction import parse_wheel_direction


def _rel_event(code, value):
    event = MagicMock()
    event.type = ecodes.EV_REL
    event.code = code
    event.value = value
    return event


def test_positive_rel_wheel_is_up():
    assert parse_wheel_direction(_rel_event(ecodes.REL_WHEEL, 1)) == "up"
    assert parse_wheel_direction(_rel_event(ecodes.REL_WHEEL, 120)) == "up"


def test_negative_rel_wheel_is_down():
    assert parse_wheel_direction(_rel_event(ecodes.REL_WHEEL, -1)) == "down"
    assert parse_wheel_direction(_rel_event(ecodes.REL_WHEEL, -120)) == "down"


def test_zero_rel_wheel_returns_none():
    assert parse_wheel_direction(_rel_event(ecodes.REL_WHEEL, 0)) is None


def test_non_wheel_rel_event_returns_none():
    assert parse_wheel_direction(_rel_event(ecodes.REL_HWHEEL, 1)) is None


def test_non_rel_event_returns_none():
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = ecodes.KEY_A
    event.value = 1
    assert parse_wheel_direction(event) is None