"""Tests for review-overlay monitor selection."""

import subprocess

import pytest
from types import SimpleNamespace

from src.code_review import review_monitor
from src.code_review.review_monitor import (
    REVIEW_MONITOR_ENV,
    REVIEW_MONITOR_PRIMARY,
    REVIEW_MONITOR_VERTICAL,
    ReviewTarget,
    is_vertical_output,
    parse_review_monitor_mode,
    probe_review_target,
    review_target_center,
    select_vertical_output,
)
from src.notes.xrandr_current import ConnectedOutput, cached_connected_outputs

LANDSCAPE_ONLY = """Screen 0: current 5760 x 2160
HDMI-1 connected 1920x1080+3840+0 (normal left inverted right x axis y axis) 344mm x 194mm
DP-1 connected primary 3840x2160+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
DP-2 disconnected (normal left inverted right x axis y axis)
   1920x1080     60.00 +
"""

VERTICAL_PRESENT = """Screen 0: current 4920 x 2160
DP-1 connected primary 3840x2160+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
DP-3 connected 1080x1920+3840+120 (normal left inverted right x axis y axis) 294mm x 523mm
HDMI-1 connected 1920x1080+1920+1080 (normal left inverted right x axis y axis) 344mm x 194mm
"""

TWO_VERTICAL = """Screen 0: current 6000 x 2560
DP-1 connected primary 3840x2160+0+0 (normal) 600mm x 340mm
DP-3 connected 1080x1920+3840+120 (normal) 294mm x 523mm
DP-4 connected 1440x2560+4920+0 (normal) 320mm x 570mm
"""


@pytest.fixture(autouse=True)
def isolated_monitor_home(tmp_path, monkeypatch):
    """Keep local monitor preferences out of simulated display tests.
    Parameters: tmp_path - isolated home; monkeypatch - temporary environment.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv("HOME", str(tmp_path))
    print(None)


def _fake_run(stdout="", error=None, calls=None):
    """Build a subprocess.run replacement returning canned xrandr output.

    Parameters: stdout - canned query output; error - exception to raise;
        calls - optional list collecting each argv.
    Returns: the replacement callable.
    """
    print(f"stdout={stdout!r} error={error!r} calls={calls!r}")

    def run(argv, **_kwargs):
        """Simulate a monitor query.
        Parameters: argv - command arguments; _kwargs - subprocess options.
        Returns: canned process output.
        """
        print(f"argv={argv} _kwargs={_kwargs}")
        if calls is not None:
            calls.append(argv)
        if error is not None:
            raise error
        result = SimpleNamespace(stdout=stdout)
        print(result)
        return result

    print(run)
    return run


def test_parse_mode_defaults_to_vertical_when_unset(monkeypatch):
    """An unset preference selects portrait when available.

    Parameters: monkeypatch - pytest fixture clearing the variable.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.delenv(REVIEW_MONITOR_ENV, raising=False)
    mode = parse_review_monitor_mode()
    assert mode == REVIEW_MONITOR_VERTICAL
    print(None)


def test_parse_mode_accepts_known_values_case_insensitively(monkeypatch):
    """Known values normalize to lowercase mode constants.

    Parameters: monkeypatch - pytest fixture setting the variable.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    for raw, expected in [
        ("primary", REVIEW_MONITOR_PRIMARY),
        (" Vertical ", REVIEW_MONITOR_VERTICAL),
    ]:
        monkeypatch.setenv(REVIEW_MONITOR_ENV, raw)
        assert parse_review_monitor_mode() == expected
    print(None)


def test_parse_mode_falls_back_to_primary_on_unknown_value(monkeypatch):
    """An unrecognized value (including the retired 'auto') keeps primary.

    Parameters: monkeypatch - pytest fixture setting the variable.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    for raw in ("sideways", "auto"):
        monkeypatch.setenv(REVIEW_MONITOR_ENV, raw)
        assert parse_review_monitor_mode() == REVIEW_MONITOR_PRIMARY
    print(None)


def test_cached_connected_outputs_lists_active_outputs(monkeypatch):
    """Only active connected outputs parse, with the primary flag kept.

    Parameters: monkeypatch - unused fixture for signature symmetry.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    outputs = cached_connected_outputs(VERTICAL_PRESENT)
    assert outputs == [
        ConnectedOutput("DP-1", True, 0, 0, 3840, 2160),
        ConnectedOutput("DP-3", False, 3840, 120, 1080, 1920),
        ConnectedOutput("HDMI-1", False, 1920, 1080, 1920, 1080),
    ]
    print(None)


def test_is_vertical_output_compares_height_to_width():
    """An output is vertical when its active height exceeds its width.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert is_vertical_output(ConnectedOutput("DP-3", False, 3840, 120, 1080, 1920))
    assert not is_vertical_output(ConnectedOutput("DP-1", True, 0, 0, 3840, 2160))
    assert not is_vertical_output(ConnectedOutput("SQ", False, 0, 0, 1000, 1000))
    print(None)


def test_select_vertical_output_prefers_the_tallest():
    """The tallest vertical output wins; none yields None.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    outputs = cached_connected_outputs(TWO_VERTICAL)
    selected = select_vertical_output(outputs)
    assert selected == ConnectedOutput("DP-4", False, 4920, 0, 1440, 2560)
    assert select_vertical_output(cached_connected_outputs(LANDSCAPE_ONLY)) is None
    print(None)


def test_review_target_center_is_the_geometry_middle():
    """The anchor center is the middle of the monitor rectangle.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    center = review_target_center((3840, 120, 1080, 1920))
    assert center == (3840 + 1080 // 2, 120 + 1920 // 2)
    print(None)


def test_probe_default_uses_portrait(monkeypatch):
    """Use the portrait display by default.

    Parameters: monkeypatch - fixture clearing env and stubbing subprocess.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.delenv(REVIEW_MONITOR_ENV, raising=False)
    calls = []
    target = probe_review_target(run=_fake_run(VERTICAL_PRESENT, calls=calls))
    assert calls == [["xrandr", "--current", "--query"]]
    assert target.mode == REVIEW_MONITOR_VERTICAL
    assert target.source == "vertical"
    assert target.geometry == (3840, 120, 1080, 1920)
    assert target.anchor_center == (4380, 1080)
    print(None)


def test_probe_vertical_mode_uses_vertical_monitor(monkeypatch):
    """vertical mode anchors the review at the vertical monitor centre.

    Parameters: monkeypatch - fixture setting env and stubbing subprocess.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.setenv(REVIEW_MONITOR_ENV, "vertical")
    target = probe_review_target(run=_fake_run(VERTICAL_PRESENT))
    assert target.mode == REVIEW_MONITOR_VERTICAL
    assert target.source == "vertical"
    assert target.geometry == (3840, 120, 1080, 1920)
    assert target.anchor_center == (4380, 1080)
    print(None)


def test_probe_primary_mode_always_stays_on_primary(monkeypatch):
    """primary mode never anchors away, even with a vertical monitor present.

    Parameters: monkeypatch - fixture setting env and stubbing subprocess.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.setenv(REVIEW_MONITOR_ENV, "primary")
    target = probe_review_target(run=_fake_run(VERTICAL_PRESENT))
    assert target.mode == REVIEW_MONITOR_PRIMARY
    assert target.source == "primary"
    assert target.geometry == (0, 0, 3840, 2160)
    assert target.anchor_center is None
    print(None)


def test_probe_vertical_mode_falls_back_to_primary_without_vertical(monkeypatch):
    """vertical mode without a vertical monitor keeps the primary fallback.

    Parameters: monkeypatch - fixture setting env and stubbing subprocess.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.setenv(REVIEW_MONITOR_ENV, "vertical")
    target = probe_review_target(run=_fake_run(LANDSCAPE_ONLY))
    assert target.mode == REVIEW_MONITOR_VERTICAL
    assert target.source == "primary"
    assert target.geometry == (0, 0, 3840, 2160)
    assert target.anchor_center is None
    print(None)


def test_probe_failure_keeps_primary_fallback(monkeypatch):
    """A failed probe yields no geometry and no anchor (helper primary path).

    Parameters: monkeypatch - fixture clearing env and stubbing subprocess.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.delenv(REVIEW_MONITOR_ENV, raising=False)
    target = probe_review_target(run=_fake_run(error=OSError("no xrandr")))
    assert target.geometry is None
    assert target.anchor_center is None
    assert target.source == "probe-failed"
    assert target.mode == REVIEW_MONITOR_VERTICAL
    print(None)


def test_probe_treats_subprocess_failure_like_missing_xrandr(monkeypatch):
    """A nonzero xrandr exit also falls back to the primary placement path.

    Parameters: monkeypatch - fixture clearing env and stubbing subprocess.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.delenv(REVIEW_MONITOR_ENV, raising=False)
    error = subprocess.CalledProcessError(1, ["xrandr"])
    target = probe_review_target(run=_fake_run(error=error))
    assert target.geometry is None
    assert target.anchor_center is None
    print(None)


def test_review_monitor_env_constant_matches_drift_guard_name():
    """The env constant carries the documented PHRASE_AUTOMATION_ name.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert REVIEW_MONITOR_ENV == "PHRASE_AUTOMATION_REVIEW_MONITOR"
    assert review_monitor.REVIEW_MONITOR_ENV == REVIEW_MONITOR_ENV
    print(None)


def test_review_target_fields():
    """ReviewTarget carries geometry, anchor, mode and source.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    target = ReviewTarget((0, 0, 3840, 2160), None, REVIEW_MONITOR_PRIMARY, "primary")
    assert target.geometry == (0, 0, 3840, 2160)
    assert target.anchor_center is None
    print(None)
