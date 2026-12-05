"""Tests verifying EventRouter drives the overlay through the capture lifecycle.

The overlay must be shown when the section trigger starts a capture, updated as
each sequence character is buffered, and hidden whenever capture ends (match,
flush, or cancel).
"""

import os
import sys
from unittest.mock import MagicMock

from evdev import ecodes

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.event_router import EventRouter  # noqa: E402
from src.hotkey_binding import HotkeyBinding  # noqa: E402


class RecordingOverlay:
    """Overlay double that records the order of lifecycle calls."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def shutdown(self):
        self.calls.append(("shutdown",))

    def set_color(self, color):
        self.calls.append(("set_color", color))


def _event(code, value):
    ev = MagicMock()
    ev.type = ecodes.EV_KEY
    ev.code = code
    ev.value = value
    return ev


# Fixed keycodes used as stand-ins for the typed characters.
SECTION = ecodes.KEY_GRAVE
KEY_W = ecodes.KEY_W
KEY_A = ecodes.KEY_A


def _make_router(overlay, bindings):
    """Build a router whose translator maps KEY_W->'w' and KEY_A->'a'."""
    translator = MagicMock()
    char_map = {KEY_W: "w", KEY_A: "a"}
    translator.keycode_to_char.side_effect = lambda code: char_map.get(code)
    return EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=bindings,
        translator=translator,
        overlay=overlay,
    )


def _make_router_without_sequence_overlay(overlay, bindings):
    """Build a router with normal sequence suggestion popups disabled."""
    translator = MagicMock()
    char_map = {KEY_W: "w", KEY_A: "a"}
    translator.keycode_to_char.side_effect = lambda code: char_map.get(code)
    return EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=bindings,
        translator=translator,
        overlay=overlay,
        show_sequence_overlay=False,
    )


def test_overlay_shown_centered_when_capture_starts():
    """Pressing the section key must show the overlay centred and empty.

    The overlay opens empty so the (otherwise enormous) command list is not
    rendered before the user types a prefix, and centred so the live suggestion
    list grows from a stable on-screen location.
    """
    overlay = RecordingOverlay()
    router = _make_router(overlay, bindings=[HotkeyBinding(sequence="wa", action="noop", description="")])
    router.route(_event(SECTION, 1))
    assert overlay.calls[0] == ("show", "", True)


def test_capture_start_dismisses_transient_status_without_showing_suggestions():
    """A new § command clears §d even if normal sequence UI was deselected."""
    overlay = RecordingOverlay()
    dismiss = MagicMock()
    translator = MagicMock()
    translator.keycode_to_char.return_value = None
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
        overlay=overlay,
        show_sequence_overlay=False,
        on_capture_started=dismiss,
    )

    router.route(_event(SECTION, 1))

    dismiss.assert_called_once_with()
    assert overlay.calls == []


def test_overlay_lists_matching_commands_as_prefix_is_typed():
    """Typing a prefix must show the prefix plus the bindings it could complete."""
    overlay = RecordingOverlay()
    router = _make_router(
        overlay,
        bindings=[
            HotkeyBinding(sequence="wa", action="noop", description="Window left"),
            HotkeyBinding(sequence="wb", action="noop", description="Window right"),
            HotkeyBinding(sequence="zz", action="noop", description="Unrelated"),
        ],
    )
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))
    updates = [text for tag, *rest in overlay.calls if tag == "update" for text in rest]
    assert updates  # an update was emitted for the typed character
    rendered = updates[-1]
    assert rendered.startswith("w\n")
    assert "wa — Window left" in rendered
    assert "wb — Window right" in rendered
    assert "zz" not in rendered  # non-matching bindings are excluded


def test_overlay_hidden_on_exact_match():
    """Completing a binding must hide the overlay."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, bindings=[HotkeyBinding(sequence="w", action="noop", description="")])
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))
    assert overlay.calls[-1] == ("hide",)


def test_overlay_hidden_on_flush_when_no_match():
    """An unmatched sequence must hide the overlay when it flushes."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, bindings=[HotkeyBinding(sequence="zz", action="noop", description="")])
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))  # 'w' matches nothing -> flush
    assert overlay.calls[-1] == ("hide",)


def test_router_defaults_to_null_overlay_when_unspecified():
    """Omitting the overlay must not break routing (uses a no-op default)."""
    translator = MagicMock()
    translator.keycode_to_char.return_value = None
    router = EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=[],
        translator=translator,
    )
    # Should not raise even though no overlay was provided.
    router.route(_event(SECTION, 1))


def test_sequence_overlay_can_be_suppressed_without_breaking_capture():
    """Disabling the sequence overlay should only suppress suggestion UI."""
    overlay = RecordingOverlay()
    router = _make_router_without_sequence_overlay(
        overlay,
        bindings=[HotkeyBinding(sequence="w", action="noop", description="")],
    )

    router.route(_event(SECTION, 1))
    forward, binding, flush = router.route(_event(KEY_W, 1))

    assert overlay.calls == []
    assert forward is False
    assert binding is not None
    assert binding.sequence == "w"
    assert flush is None


def _make_router_with_usage(overlay, bindings, usage_path):
    """Build a router with a real CommandUsageStore backed by *usage_path*."""
    from src.command_usage_store import CommandUsageStore

    translator = MagicMock()
    char_map = {KEY_W: "w", KEY_A: "a"}
    translator.keycode_to_char.side_effect = lambda code: char_map.get(code)
    return EventRouter(
        section_keycodes=[SECTION],
        section_chars=[],
        bindings=bindings,
        translator=translator,
        overlay=overlay,
        usage_store=CommandUsageStore(usage_path),
    )


def test_completed_sequence_is_recorded_in_usage_store(tmp_path):
    """Executing a binding must persist its last-used timestamp."""
    overlay = RecordingOverlay()
    router = _make_router_with_usage(
        overlay,
        bindings=[HotkeyBinding(sequence="w", action="noop", description="")],
        usage_path=tmp_path / "usage.json",
    )
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))
    assert router.usage_store.last_used_at("w") is not None


def test_recently_used_suggestions_sort_first_with_age(tmp_path):
    """Used bindings must float to the top (newest first) with a right age."""
    overlay = RecordingOverlay()
    bindings = [
        HotkeyBinding(sequence="wa", action="noop", description="Window left"),
        HotkeyBinding(sequence="wb", action="noop", description="Window right"),
        HotkeyBinding(sequence="wc", action="noop", description="Window center"),
    ]
    router = _make_router_with_usage(overlay, bindings, tmp_path / "usage.json")
    # wb used most recently, wc earlier, wa never.
    router.usage_store._timestamps = {"wc": 1000.0, "wb": 2000.0}

    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))

    rendered = [text for tag, *rest in overlay.calls if tag == "update" for text in rest][-1]
    lines = rendered.splitlines()
    assert lines[0] == "w"
    # The top hit is highlighted by default (▶); the rest are indented to match.
    assert lines[1].startswith("▶ wb — Window right")
    assert lines[1].rstrip().endswith(" ago")
    assert lines[2].startswith("  wc — Window center")
    assert lines[2].rstrip().endswith(" ago")
    # Never-used bindings follow in configuration order without an age.
    assert lines[3] == "  wa — Window left"


def test_age_labels_are_right_aligned_in_a_shared_column(tmp_path):
    """Ages must line up in one column a fixed gap past the longest description."""
    import re

    overlay = RecordingOverlay()
    bindings = [
        HotkeyBinding(sequence="wa", action="noop", description="Short"),
        HotkeyBinding(sequence="wb", action="noop", description="A much longer description"),
    ]
    router = _make_router_with_usage(overlay, bindings, tmp_path / "usage.json")
    router.usage_store._timestamps = {"wa": 1000.0, "wb": 2000.0}

    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))

    rendered = [text for tag, *rest in overlay.calls if tag == "update" for text in rest][-1]
    # Strip the 2-char selection marker prefix (▶ / spaces) that precedes each
    # suggestion line so the age column is measured against the description text.
    lines = [line[2:] for line in rendered.splitlines()[1:]]
    # Each aged line ends in "<age> ago"; that label starts at the same column.
    age_starts = {re.search(r"\d+[smhdwy] ago$", line).start() for line in lines}
    assert len(age_starts) == 1
    # The column sits a fixed gap past the longest description.
    longest = max(len(EventRouter._suggestion_description(b)) for b in bindings)
    assert age_starts.pop() == longest + EventRouter.AGE_COLUMN_GAP


def test_unused_suggestions_keep_configuration_order(tmp_path):
    """With no recorded usage the overlay keeps plain configuration order."""
    overlay = RecordingOverlay()
    bindings = [
        HotkeyBinding(sequence="wb", action="noop", description="Second"),
        HotkeyBinding(sequence="wa", action="noop", description="First"),
    ]
    router = _make_router_with_usage(overlay, bindings, tmp_path / "usage.json")

    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))

    rendered = [text for tag, *rest in overlay.calls if tag == "update" for text in rest][-1]
    assert rendered.splitlines()[1:] == ["▶ wb — Second", "  wa — First"]


def test_change_directory_suggestion_shows_only_project_name():
    """cd bindings drop the redundant description, showing sequence — project."""
    binding = HotkeyBinding(
        sequence="cm",
        action="change_directory",
        project_name="installation_scripts",
        description="Open installation scripts project",
    )
    assert EventRouter._suggestion_description(binding) == "cm — installation_scripts"


def test_non_cd_suggestion_keeps_full_description():
    """Non-cd bindings keep their sequence — [project —] description form."""
    with_project = HotkeyBinding(
        sequence="ki",
        action="command_overlay",
        project_name="kitty",
        description="Open a kitty terminal",
    )
    assert (
        EventRouter._suggestion_description(with_project)
        == "ki — kitty — Open a kitty terminal"
    )
    without_project = HotkeyBinding(
        sequence="tn",
        action="transform_clipboard_name",
        description="Format clipboard text as an identifier",
    )
    assert (
        EventRouter._suggestion_description(without_project)
        == "tn — Format clipboard text as an identifier"
    )


def test_down_highlights_a_suggestion_with_a_marker():
    """Arrow-navigating the live list marks the highlighted row with ▶."""
    overlay = RecordingOverlay()
    router = _make_router(
        overlay,
        bindings=[
            HotkeyBinding(sequence="wa", action="noop", description="Window left"),
            HotkeyBinding(sequence="wb", action="noop", description="Window right"),
        ],
    )
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))  # buffer "w" -> both suggestions shown

    # The top row is highlighted immediately, before any arrow press.
    rendered = [text for tag, *rest in overlay.calls if tag == "update" for text in rest][-1]
    lines = rendered.splitlines()
    assert lines[0] == "w"
    assert lines[1] == "▶ wa — Window left"
    assert lines[2] == "  wb — Window right"

    # Down (first press) moves the highlight to the next row.
    forward, binding, flush = router.route(_event(ecodes.KEY_DOWN, 1))
    assert (forward, binding, flush) == (False, None, None)
    rendered = [text for tag, *rest in overlay.calls if tag == "update" for text in rest][-1]
    lines = rendered.splitlines()
    assert lines[1] == "  wa — Window left"
    assert lines[2] == "▶ wb — Window right"

    # Down again wraps back to the top row.
    router.route(_event(ecodes.KEY_DOWN, 1))
    rendered = [text for tag, *rest in overlay.calls if tag == "update" for text in rest][-1]
    lines = rendered.splitlines()
    assert lines[1] == "▶ wa — Window left"
    assert lines[2] == "  wb — Window right"


def test_right_selects_the_highlighted_suggestion():
    """Right executes the highlighted binding without typing its full sequence."""
    overlay = RecordingOverlay()
    target = HotkeyBinding(sequence="wb", action="noop", description="Window right")
    router = _make_router(
        overlay,
        bindings=[
            HotkeyBinding(sequence="wa", action="noop", description="Window left"),
            target,
        ],
    )
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))  # highlight wa (top) by default
    router.route(_event(ecodes.KEY_DOWN, 1))  # highlight wb

    forward, binding, flush = router.route(_event(ecodes.KEY_RIGHT, 1))

    assert forward is False and flush is None
    assert binding is target
    assert overlay.calls[-1] == ("hide",)


def test_enter_accepts_the_highlighted_suggestion():
    """Enter accepts the highlighted binding just like Right does."""
    overlay = RecordingOverlay()
    target = HotkeyBinding(sequence="wb", action="noop", description="Window right")
    router = _make_router(
        overlay,
        bindings=[
            HotkeyBinding(sequence="wa", action="noop", description="Window left"),
            target,
        ],
    )
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))  # highlight wa (top) by default
    router.route(_event(ecodes.KEY_DOWN, 1))  # highlight wb

    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))

    assert forward is False and flush is None
    assert binding is target
    assert overlay.calls[-1] == ("hide",)


def test_enter_accepts_top_hit_without_navigating():
    """Enter with no highlight moved accepts the top suggestion (like Right)."""
    overlay = RecordingOverlay()
    top = HotkeyBinding(sequence="wa", action="noop", description="Window left")
    router = _make_router(
        overlay,
        bindings=[
            top,
            HotkeyBinding(sequence="wb", action="noop", description="Window right"),
        ],
    )
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))

    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))

    assert forward is False and flush is None
    assert binding is top


def test_enter_without_active_capture_is_forwarded():
    """A plain Enter (no § capture) is still forwarded untouched."""
    overlay = RecordingOverlay()
    router = _make_router(overlay, bindings=[HotkeyBinding(sequence="w", action="noop", description="")])

    forward, binding, flush = router.route(_event(ecodes.KEY_ENTER, 1))

    assert forward is True
    assert binding is None and flush is None


def test_typing_another_character_resets_the_highlight_to_the_top():
    """A newly typed prefix character re-highlights the top row after refilter."""
    overlay = RecordingOverlay()
    router = _make_router(
        overlay,
        bindings=[
            HotkeyBinding(sequence="wa", action="noop", description="Window left"),
            HotkeyBinding(sequence="wab", action="noop", description="Window deeper"),
        ],
    )
    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))  # move highlight off the top
    router.route(_event(KEY_A, 1))  # buffer "wa" -> refilter, highlight back to top

    rendered = [text for tag, *rest in overlay.calls if tag == "update" for text in rest][-1]
    lines = rendered.splitlines()
    assert lines[0] == "wa"
    assert lines[1] == "▶ wa — Window left"  # top row highlighted again


def test_command_overlay_still_uses_overlay_when_sequence_overlay_is_off():
    """Kitty command entry remains visible even without prefix suggestions."""
    overlay = RecordingOverlay()
    binding = HotkeyBinding(
        sequence="w",
        action="command_overlay",
        description="Open command overlay",
        script="scripts/kitty_single_launcher.py",
        overlay_color="rgba(255, 111, 60, 0.88)",
    )
    router = _make_router_without_sequence_overlay(overlay, bindings=[binding])

    router.route(_event(SECTION, 1))
    router.route(_event(KEY_W, 1))

    assert ("show", "", True) in overlay.calls
