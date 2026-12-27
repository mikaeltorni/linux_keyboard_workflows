"""Edit persisted time fields through the popup's keyboard interface."""
from datetime import datetime

import pytest
from evdev import ecodes

from tests.test_notes_mode_support_1 import _controller, _event


@pytest.mark.parametrize(("keys", "expected"), [
    (("1", "8"), "2032-01-31T18:30:00+00:00"),
    (("2", "7"), "2032-01-31T02:30:00+00:00"),
    (("RIGHT", "RIGHT", "RIGHT", "UP"), "2032-02-29T14:30:00+00:00"),
    (("RIGHT", "RIGHT", "RIGHT", "UP", "RIGHT", "UP"), "2033-02-28T14:30:00+00:00"),
])
def test_deadline_popup_fields(tmp_path, keys, expected):
    """Check typed hours, invalid digit recovery and month-end adjustment.
    Parameters: tmp_path - isolated store; keys - popup key sequence; expected - final deadline.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} keys={keys} expected={expected}")
    controller, _, store = _controller(tmp_path, notes=["meeting"])
    store.update_deadline_at(0, "2032-01-31T14:30:00+00:00")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    for key in ("T", *keys):
        controller.handle(_event(getattr(ecodes, f"KEY_{key}")), shift_down=set())
    assert datetime.fromisoformat(store.read_entries_sorted()[0].deadline) == datetime.fromisoformat(expected)
    print(None)
