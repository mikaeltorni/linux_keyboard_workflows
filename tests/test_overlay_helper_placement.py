"""Placement behavior for the GTK overlay helper."""

import builtins
import sys
from types import ModuleType

import pytest

from src.overlay.caret_locator import CaretPosition  # noqa: E402
from src.overlay.notes_display import (
    clamp_overlay_x,
    format_notes_overlay_text,
    overlay_window_width_px,
    required_content_width_px,
    longest_selected_line,
    notes_overlay_window_width_px,
    selected_line_start_visible_in_viewport,
    selected_line_visible_in_viewport,
)


def _load_overlay_helper():
    """Load overlay modules without requiring a real PyGObject at test time."""

    class FakeRepository:
        Gtk = type("Gtk", (), {})()
        Gdk = type("Gdk", (), {})()
        GLib = type(
            "GLib",
            (),
            {
                # Hover-dim poll: tests never drive the GTK loop, so just
                # hand out a dummy source id and accept its removal.
                "timeout_add": staticmethod(lambda interval, callback: 1),
                "source_remove": staticmethod(lambda source_id: True),
            },
        )()

    fake_gi = ModuleType("gi")

    def require_version(*args, **kwargs):
        pass

    fake_gi.require_version = require_version
    repo = FakeRepository()
    fake_gi.repository = repo

    original_gi_module = sys.modules.get("gi")
    original_repository_module = sys.modules.get("gi.repository")
    sys.modules["gi"] = fake_gi
    sys.modules["gi.repository"] = repo
    original_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "gi":
            return fake_gi
        return original_import(name, globals, locals, fromlist, level)

    builtins.__import__ = fake_import
    try:
        import src.overlay.caret_locator as caret_locator_mod  # noqa: E402
        import src.overlay.notes_display as notes_display_mod  # noqa: E402
        import src.overlay.overlay_window as overlay_window_mod  # noqa: E402
        import src.overlay.overlay_helper as overlay_helper_mod  # noqa: E402
    finally:
        if original_gi_module is None:
            sys.modules.pop("gi", None)
        else:
            sys.modules["gi"] = original_gi_module
        if original_repository_module is None:
            sys.modules.pop("gi.repository", None)
        else:
            sys.modules["gi.repository"] = original_repository_module
        builtins.__import__ = original_import

    return (
        caret_locator_mod.CaretPosition,
        overlay_helper_mod.OverlayHelper,
        overlay_window_mod.SequenceOverlayWindow,
        overlay_helper_mod,
    )


(
    CaretPosition,
    OverlayHelper,
    SequenceOverlayWindow,
    OverlayHelperModule,
) = _load_overlay_helper()


def test_consecutive_pipe_updates_coalesce_to_latest_frame():
    """GTK must not render stale large frames already buffered in its pipe."""
    lines = [
        "SHOW CENTER",
        "UPDATE frame 1",
        "UPDATE frame 2",
        "UPDATE frame 3",
        "COLOR rgba(1,2,3,0.9)",
        "UPDATE toast 1",
        "UPDATE toast 2",
        "HIDE",
    ]
    assert OverlayHelperModule._coalesce_consecutive_updates(lines) == [
        "SHOW CENTER",
        "UPDATE frame 3",
        "COLOR rgba(1,2,3,0.9)",
        "UPDATE toast 2",
        "HIDE",
    ]


def test_stdin_watch_coalesces_complete_updates_and_keeps_partial_line(monkeypatch):
    """The pipe boundary must skip stale frames without losing split commands."""
    chunks = iter(
        [
            b"UPDATE frame 1\nUPDATE frame 2\nPOSI",
            b"TION center\nUPDATE frame 3\nHIDE\n",
        ]
    )
    handled: list[str] = []

    class RecordingHelper:
        def handle_line(self, line: str) -> bool:
            handled.append(line)
            return True

    monkeypatch.setattr(
        OverlayHelperModule.os,
        "read",
        lambda _fd, _size: next(chunks),
    )
    monkeypatch.setattr(OverlayHelperModule.GLib, "IO_HUP", 2, raising=False)
    monkeypatch.setattr(OverlayHelperModule.GLib, "IO_ERR", 4, raising=False)
    callback = OverlayHelperModule._make_stdin_watch(RecordingHelper(), 9)

    assert callback(None, 1) is True
    assert callback(None, 1) is True
    assert handled == [
        "UPDATE frame 2",
        "POSITION center",
        "UPDATE frame 3",
        "HIDE",
    ]


class FakeSize:
    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height


class FakeWindow:
    def __init__(self, *, preferred_width: int = 120, preferred_height: int = 40):
        self.preferred_size = FakeSize(preferred_width, preferred_height)
        self.max_width = None
        self.text = ""
        self.moves: list[tuple[int, int]] = []
        self.move_records: list[tuple[int, int, int, int]] = []
        self._visible = False

    @property
    def width(self) -> int:
        return self.preferred_size.width

    @property
    def height(self) -> int:
        return self.preferred_size.height

    def preferred_width(self) -> int:
        return self.width

    def preferred_height(self) -> int:
        return self.height

    def set_text(self, text: str) -> None:
        self.text = text
        self._resize_for_text(text)

    def _resize_for_text(self, text: str) -> None:
        pass

    def set_color(self, color=None) -> None:
        pass

    def set_max_width(self, width: int | None) -> None:
        self.max_width = width

    def move_to(self, x: int, y: int) -> None:
        self.moves.append((x, y))
        self.move_records.append(
            (x, y, self.preferred_width(), self.preferred_height()),
        )

    def show(self) -> None:
        self._visible = True

    def hide(self) -> None:
        self._visible = False

    def is_visible(self) -> bool:
        return self._visible


class ResizingFakeWindow(FakeWindow):
    def _resize_for_text(self, text: str) -> None:
        lines = text.splitlines() or [text]
        width = max(120, max(len(line) for line in lines) * 8)
        if self.max_width is not None:
            width = min(width, int(self.max_width))
        height = max(40, len(lines) * 20)
        self.preferred_size = FakeSize(width, height)


class PostShowResizeWindow(FakeWindow):
    """Simulate GTK realizing a larger natural size after the window is mapped."""

    def show(self) -> None:
        self._visible = True
        self.preferred_size = FakeSize(180, 52)


def _assert_final_placement_matches_window(window: FakeWindow) -> None:
    """The last move must centre the window at its post-layout dimensions."""
    x, y = window.moves[-1]
    width = window.preferred_width()
    height = window.preferred_height()
    assert abs(x + width // 2 - MONITOR_CENTER_X) <= CENTER_TOLERANCE_PX
    assert abs(y + height // 2 - MONITOR_CENTER_Y) <= CENTER_TOLERANCE_PX


MONITOR_CENTER_X = 350
MONITOR_CENTER_Y = 240
CENTER_TOLERANCE_PX = 1


def _window_center_at_move(record: tuple[int, int, int, int]) -> tuple[int, int]:
    x, y, width, height = record
    return (x + width // 2, y + height // 2)


def _assert_all_moves_keep_monitor_center(
    window: FakeWindow,
    *,
    center_x: int = MONITOR_CENTER_X,
    center_y: int = MONITOR_CENTER_Y,
    tolerance: int = CENTER_TOLERANCE_PX,
) -> None:
    for record in window.move_records:
        actual_x, actual_y = _window_center_at_move(record)
        assert abs(actual_x - center_x) <= tolerance, record
        assert abs(actual_y - center_y) <= tolerance, record


class FakeLocator:
    def locate_overlay_monitor_center(self):
        return CaretPosition(350, 240, centered=True)

    def overlay_monitor_rect(self):
        return (100, 90, 500, 300)


def _set_gdk_monitor_at_point(monkeypatch, bounds):
    """Make the overlay helper resolve a fake monitor for an absolute anchor."""
    x, y, width, height = bounds
    geometry = type(
        "Rectangle",
        (),
        {"x": x, "y": y, "width": width, "height": height},
    )()
    monitor = type(
        "Monitor",
        (),
        {"get_geometry": lambda self: geometry},
    )()
    display = type(
        "Display",
        (),
        {"get_monitor_at_point": lambda self, point_x, point_y: monitor},
    )()
    gdk_display = type("GdkDisplay", (), {"get_default": staticmethod(lambda: display)})
    monkeypatch.setattr(OverlayHelperModule.Gdk, "Display", gdk_display, raising=False)


def test_center_at_clamps_history_inside_focused_monitor_near_screen_edges(monkeypatch):
    """A history page must stay inside the monitor when its window is edge-anchored."""
    bounds = (1000, 400, 500, 500)
    _set_gdk_monitor_at_point(monkeypatch, bounds)
    window = FakeWindow(preferred_width=420, preferred_height=320)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 1490 890")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE " + "history row\n" * 30)

    x, y = window.moves[-1]
    assert x >= bounds[0]
    assert y >= bounds[1]
    assert x + window.preferred_width() <= bounds[0] + bounds[2]
    assert y + window.preferred_height() <= bounds[1] + bounds[3]
    assert window.max_width == SequenceOverlayWindow.width_for_monitor_geometry(bounds)


def _expected_centered_move(window: FakeWindow) -> tuple[int, int]:
    width = window.preferred_width()
    height = window.preferred_height()
    x = clamp_overlay_x(
        center_x=350,
        window_width=width,
        monitor_min_x=100,
        monitor_width=500,
    )
    y = 240 - height // 2
    min_y = 90
    max_y = 90 + 300 - height
    y = max(min_y, min(y, max_y))
    return (x, y)


def test_show_center_places_overlay_at_monitor_center():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")

    assert window.moves[-1] == _expected_centered_move(window)
    _assert_all_moves_keep_monitor_center(window)


def test_center_at_places_overlay_on_focused_window_center_not_primary(monkeypatch):
    """CENTER_AT (focused kitty) must win over the primary-monitor centre."""
    _set_gdk_monitor_at_point(monkeypatch, (600, 400, 500, 500))
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")

    # FakeLocator primary centre is (350, 240); focused window centre is (900, 700).
    assert helper._center_anchor is not None
    assert (helper._center_anchor.x, helper._center_anchor.y) == (900, 700)
    last = window.moves[-1]
    assert last[0] == 900 - 100 // 2
    assert last[1] == 700 - 40 // 2


def test_center_at_does_not_leak_into_later_primary_show_center(monkeypatch):
    """After a focused-window confirm, plain SHOW CENTER must use primary again.

    Regression: §+0 vibe confirm issues CENTER_AT for the focused kitty (often
    on a second monitor). That absolute anchor used to stick forever, so the
    next notes browse SHOW CENTER stayed pinned off-primary and skipped clamp.
    """
    _set_gdk_monitor_at_point(monkeypatch, (600, 400, 500, 500))
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    # Vibe-style confirm on a secondary-monitor kitty.
    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Send to done?")
    vibe_last = window.moves[-1]
    assert vibe_last[0] == 900 - 100 // 2
    assert vibe_last[1] == 700 - 40 // 2

    # Close path used after confirm / Esc.
    helper.handle_line("HIDE")

    # Notes browse (and other primary-centered consumers) open with plain SHOW CENTER.
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE notes list body")

    assert helper._center_anchor_absolute is False
    assert window.moves[-1] == _expected_centered_move(window)
    # Must clamp inside primary bounds (FakeLocator rect 100,90,500x300).
    x, y = window.moves[-1]
    assert x >= 100
    assert y >= 90
    assert x + window.preferred_width() <= 100 + 500
    assert y + window.preferred_height() <= 90 + 300


def test_center_at_does_not_leak_when_notes_show_center_without_hide():
    """A later primary SHOW CENTER without HIDE must still drop absolute stickiness.

    Notes can take over the shared overlay while a confirm frame is still up;
    that second SHOW CENTER must not keep the kitty-window anchor.
    """
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Send to done?")

    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE notes list body")

    assert helper._center_anchor_absolute is False
    assert window.moves[-1] == _expected_centered_move(window)


def test_center_at_same_session_updates_keep_absolute_until_next_show(monkeypatch):
    """UPDATEs after CENTER_AT+SHOW must stay on the focused-window centre."""
    _set_gdk_monitor_at_point(monkeypatch, (600, 400, 500, 500))
    window = FakeWindow(preferred_width=100, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("CENTER_AT 900 700")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Send to done?")
    helper.handle_line("UPDATE Moved to Done.")

    last = window.moves[-1]
    assert last[0] == 900 - 100 // 2
    assert last[1] == 700 - 40 // 2
    assert helper._center_anchor_absolute is True


def test_centered_notes_overlay_does_not_start_hover_poll():
    """Centered notes UI stays fully opaque even while the pointer is over it."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")

    assert helper._hover_poll_id is None


def test_notification_hover_poll_requires_explicit_opt_in():
    """Corner notifications opt into hover polling through the protocol."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION top-center")
    helper.handle_line("SHOW")
    assert helper._hover_poll_id is None

    helper.handle_line("HOVER ON")
    assert helper._hover_poll_id == 1

    helper.handle_line("HOVER OFF")
    assert helper._hover_poll_id is None


def test_show_center_repositions_after_window_realizes():
    """Placement must use the mapped window size, not the pre-show estimate."""
    window = PostShowResizeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")

    _assert_final_placement_matches_window(window)


def test_update_repositions_after_hidden_window_realizes():
    window = PostShowResizeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("UPDATE §git")

    assert window._visible is True
    _assert_final_placement_matches_window(window)


def _assert_top_center_placement(window: FakeWindow) -> None:
    """The last move must horizontally centre the toast on the monitor."""
    x, _y = window.moves[-1]
    width = window.preferred_width()
    assert abs(x + width // 2 - MONITOR_CENTER_X) <= CENTER_TOLERANCE_PX, (
        window.moves,
        width,
    )


def test_top_center_show_repositions_after_window_realizes():
    """A corner toast must not anchor its left edge at the monitor centre.

    Regression: pre-map preferred width of ~1px made ``top-center`` compute
    x = (monitor_width - 1) // 2, so the toast started at the screen centre
    and "leaned right".
    """
    window = PostShowResizeWindow(preferred_width=1, preferred_height=1)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION top-center")
    helper.handle_line("SHOW")

    _assert_top_center_placement(window)


def test_top_center_update_repositions_after_window_realizes():
    window = PostShowResizeWindow(preferred_width=1, preferred_height=1)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION top-center")
    helper.handle_line("UPDATE deadline in 5m")

    assert window._visible is True
    _assert_top_center_placement(window)


def test_update_after_hide_does_not_resurrect_overlay():
    """A stray UPDATE after HIDE must not remap the popup on screen."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    helper.handle_line("HIDE")
    assert window._visible is False

    helper.handle_line("UPDATE stale notes list")
    assert window._visible is False
    assert window.text == "stale notes list"


def test_update_width_and_height_changes_keep_monitor_center():
    """Every move_to after SHOW CENTER and growing UPDATEs keeps window centre fixed."""
    window = ResizingFakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE §")
    helper.handle_line(
        "UPDATE § git\n  gcm — commit message\n  gpush — push branch",
    )
    helper.handle_line(
        "UPDATE § git\n  gcm — commit message\n  gpush — push branch\n  gst — status",
    )

    assert window.preferred_width() > 120
    assert window.preferred_height() > 40
    _assert_all_moves_keep_monitor_center(window)


def test_show_center_resets_stale_corner_position():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-left")
    helper.handle_line("SHOW CENTER")

    assert window.moves[-1] == _expected_centered_move(window)


def test_plain_show_keeps_corner_position_for_notifications():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-left")
    helper.handle_line("SHOW")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.moves[-1] == (100 + margin, 90 + 300 - 40 - margin)


def test_update_recenters_when_content_grows():
    window = ResizingFakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    assert window.moves[-1] == _expected_centered_move(window)
    moves_after_show = len(window.moves)

    helper.handle_line("UPDATE w\n  wa — Window left\n  wb — Window right")

    assert window.preferred_height() > 40
    assert len(window.moves) > moves_after_show
    assert window.moves[-1] == _expected_centered_move(window)


def test_wrapped_overlay_width_runs_to_monitor_edge():
    margin = 2 * SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert SequenceOverlayWindow.width_for_monitor_geometry(
        (1920, 0, 3840, 2160),
    ) == 3840 - margin
    assert SequenceOverlayWindow.width_for_monitor_geometry((0, 0, 512, 288)) == 512 - margin


def test_overlay_monitor_bounds_set_window_wrap_width():
    window = FakeWindow(preferred_width=320, preferred_height=64)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    bounds = helper._overlay_monitor_bounds()

    assert bounds == (100, 90, 500, 300)
    assert window.max_width == SequenceOverlayWindow.width_for_monitor_geometry(
        (100, 90, 500, 300),
    )


def test_update_clamps_wrapped_overlay_inside_current_monitor():
    window = FakeWindow(preferred_width=700, preferred_height=400)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("UPDATE abcdefghijklmnopqrstuvwxyz")

    assert window.max_width == 500 - 2 * SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.text == "abcdefghijklmnopqrstuvwxyz"
    assert window.moves[-1] == (100, 90)


def test_position_command_places_notification_in_primary_monitor_corner():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-left")
    helper.handle_line("UPDATE due note")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.moves[-1] == (100 + margin, 90 + 300 - 40 - margin)


def test_bottom_center_position_centers_status_at_bottom_of_primary_monitor():
    """The devbuild status uses a bottom-center placement rather than a corner."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("POSITION bottom-center")
    helper.handle_line("UPDATE Loaded commit: abc123")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.moves[-1] == (100 + (500 - 120) // 2, 90 + 300 - 40 - margin)


def test_top_right_notification_stays_within_overlay_monitor_bounds():
    window = ResizingFakeWindow()
    helper = OverlayHelper(window=window, locator=FakeLocator())
    long_text = "workflow status " * 40

    helper.handle_line("POSITION top-right")
    helper.handle_line(f"UPDATE {long_text}")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    max_width = 500 - 2 * margin
    assert window.max_width == max_width
    x, y = window.moves[-1]
    width = window.preferred_width()
    assert width <= max_width
    assert x >= 100 + margin
    assert x + width <= 100 + 500 - margin


def test_centered_update_keeps_full_primary_monitor_wrap_width():
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE wide notes list row")

    margin = SequenceOverlayWindow.MONITOR_EDGE_MARGIN_PX
    assert window.max_width == 500 - 2 * margin


class FakeStyleContext:
    def __init__(self):
        self.removed_providers = []
        self.added_providers = []

    def remove_provider(self, provider):
        self.removed_providers.append(provider)

    def add_provider(self, provider, priority):
        self.added_providers.append((provider, priority))

    def add_class(self, name):
        pass


class FakeLabel:
    def __init__(self):
        self.text = ""
        self.markup = None
        self.style_context = FakeStyleContext()

    def get_style_context(self):
        return self.style_context

    def set_text(self, text):
        self.text = text

    def set_markup(self, markup):
        self.markup = markup

    def get_text(self):
        return self.text

    def set_line_wrap(self, enabled):
        self.line_wrap = enabled


class FakeReusableWindow:
    def __init__(self):
        self.show_all_calls = 0
        self.hide_calls = 0

    def show_all(self):
        self.show_all_calls += 1

    def hide(self):
        self.hide_calls += 1


class FakeScrolled:
    def __init__(self):
        self.max_content_width = None
        self._h_value = 0.0

    def set_policy(self, h_policy, v_policy):
        self.policy = (h_policy, v_policy)

    def set_overlay_scrolling(self, enabled):
        self.overlay_scrolling = enabled

    def set_shadow_type(self, shadow_type):
        self.shadow_type = shadow_type

    def get_hscrollbar(self):
        return None

    def get_vscrollbar(self):
        return None

    def set_max_content_width(self, width):
        self.max_content_width = width

    def get_hadjustment(self):
        return self

    def set_value(self, value):
        self._h_value = value


def _make_reusable_overlay():
    overlay = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    overlay._window = FakeReusableWindow()
    overlay._scrolled = FakeScrolled()
    overlay._label = FakeLabel()
    overlay._color_provider = None
    overlay._last_color = None
    overlay._max_width = None
    overlay._wrap_char_count = None
    overlay._applied_max_width = None
    overlay._pixels_per_char = 8.0
    overlay._viewport_width_px = None
    overlay._content_width_px = None
    overlay._visible = False
    overlay._drain_gtk_events = lambda: None
    return overlay


def test_text_update_after_hide_does_not_remap_window():
    """A stray UPDATE after HIDE must not resurrect a stale popup."""
    overlay = _make_reusable_overlay()

    overlay.show()
    assert overlay._window.show_all_calls == 1

    overlay.set_text("cd /home")
    assert overlay._window.show_all_calls == 2

    overlay.hide()
    assert overlay._window.hide_calls == 1
    assert overlay._visible is False

    overlay.set_text("stray late update")
    assert overlay._window.show_all_calls == 2
    assert overlay._label.text == "stray late update"


def test_selected_row_update_uses_markup_for_unchanged_plain_text():
    """Selected-row styling must reach GTK when only markup changes."""
    overlay = _make_reusable_overlay()

    overlay.set_text("▶ selected note")

    assert overlay._label.markup is not None
    assert 'background_alpha="16384"' in overlay._label.markup


def test_text_update_preserves_unchanged_background_provider(monkeypatch):
    """Text-only review frames must not expose the default background mid-paint."""
    overlay = _make_reusable_overlay()
    provider = object()
    overlay._color_provider = provider
    overlay._last_color = "rgba(66, 45, 92, 0.96)"
    reapplied_colors: list[str | None] = []
    monkeypatch.setattr(overlay, "set_color", reapplied_colors.append)

    overlay.set_text("next review frame")

    context = overlay._label.style_context
    assert context.removed_providers == []
    assert context.added_providers == []
    assert overlay._color_provider is provider
    assert reapplied_colors == []


def test_show_marks_window_visible_again():
    """Showing after a hide re-enables text-driven remaps."""
    overlay = _make_reusable_overlay()

    overlay.show()
    overlay.hide()
    overlay.show()
    assert overlay._visible is True

    overlay.set_text("visible again")
    assert overlay._window.show_all_calls == 3


def test_wrap_request_keeps_window_natural_width():
    class FakeRequestedWindow:
        def __init__(self):
            self.requests: list[tuple[int, int]] = []

        def set_size_request(self, width: int, height: int) -> None:
            self.requests.append((width, height))

    window = FakeRequestedWindow()
    overlay = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    overlay._window = window
    overlay._max_width = 640

    overlay._apply_wrap_request()

    assert window.requests == [(-1, -1)]


def test_wrapped_text_keeps_fitting_words_on_one_line():
    """Text within the wrap width must not break the trailing word onto row 2."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 40

    assert overlay._wrapped_display_text("hello world") == "hello world"
    assert overlay._wrapped_display_text("one two three") == "one two three"


def test_wrapped_text_breaks_only_on_overflow():
    """Overflowing text still wraps at the last whitespace within the width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 8

    assert overlay._wrapped_display_text("one two three") == "one two \nthree"
    assert overlay._wrapped_display_text("abcdefghijklmnop") == "abcdefgh\nijklmnop"


def test_collapsed_selected_note_row_truncates_at_width():
    """Collapsed ▶ rows are single lines cut with an ellipsis at the width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    long = "sel-" + "a" * 30
    long_other = "oth-" + "b" * 30
    raw = f"📝 notes 1/2\n▶ {long}\n  {long_other}\nhint"
    wrapped = overlay._wrapped_display_text(raw)
    selected = next(line for line in wrapped.splitlines() if line.startswith("▶ "))
    assert selected == ("▶ " + long)[:11] + "…"
    unselected = next(line for line in wrapped.splitlines() if line.startswith("  "))
    assert unselected == ("  " + long_other)[:11] + "…"
    assert all(len(line) <= 12 for line in wrapped.splitlines())


def test_expanded_selected_note_row_continues_below_marker_line():
    """Expanded ▶⤷ rows continue the note below without repeating any text."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    long = "sel-" + "a" * 30
    raw = f"📝 notes 1/1\n▶⤷ {long}\nhint"
    wrapped = overlay._wrapped_display_text(raw)
    rows = [line for line in wrapped.splitlines() if line[:2] in ("▶ ", "  ")]
    assert rows[0].startswith("▶ sel-")
    # Concatenating the marker line and its continuations reproduces the note
    # exactly once — the expansion continues the text, never duplicates it.
    assert "".join(line[2:] for line in rows) == long


def test_format_notes_overlay_text_matches_overlay_window():
    long = "sel-" + "a" * 34
    raw = f"▶ {long}\n  short"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    assert overlay._wrapped_display_text(raw) == format_notes_overlay_text(raw, 12)


def test_preferred_width_fits_short_selected_note_inside_monitor():
    long = "sel-" + "a" * 40
    raw = f"▶ {long}"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 500
    shipped = overlay._wrapped_display_text(raw)
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    assert overlay.preferred_width() == notes_overlay_window_width_px(
        shipped,
        overlay._content_width_px,
        500,
        pixels_per_char=overlay._pixels_per_char,
    )
    assert overlay.preferred_width() <= 500


def test_preferred_width_stays_inside_monitor_for_wide_selected_note():
    """Wide notes truncate or wrap below, so the popup never outgrows the monitor."""
    huge_note = "z" * 400
    raw = f"▶ {huge_note}"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 500
    shipped = overlay._wrapped_display_text(raw)
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    assert all(len(line) <= 12 for line in shipped.splitlines())
    assert overlay.preferred_width() <= 500


def test_helper_clamp_uses_monitor_width_not_max_with_window():
    window = FakeWindow(preferred_width=500, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())
    helper.handle_line("UPDATE notes")
    assert window.moves[-1][0] == clamp_overlay_x(
        center_x=350,
        window_width=500,
        monitor_min_x=100,
        monitor_width=500,
    )


def test_long_selected_note_visible_on_realistic_monitor():
    long = "sel-" + "a" * 72
    shipped = format_notes_overlay_text(f"▶ {long}", 12)
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=8.0,
        base_max_width_px=640,
        monitor_width_px=1920,
        horizontal_scroll_offset=0,
    )


def test_ensure_selected_note_visible_with_wrapped_wide_note():
    """Expanded wide rows wrap below the marker and stay fully in the viewport."""
    huge_note = "z" * 400
    huge = f"▶⤷ {huge_note}"
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 500
    shipped = overlay._wrapped_display_text(huge)
    overlay._label.set_text(shipped)
    overlay._content_width_px = overlay._measure_content_width(shipped)
    overlay._scrolled._h_value = 999.0
    overlay._scrolled.set_max_content_width(overlay.preferred_width())

    overlay.ensure_selected_note_visible()

    assert overlay._scrolled._h_value == 0.0
    assert huge_note in "".join(
        line[2:] for line in shipped.splitlines() if line[:2] in ("▶ ", "  ")
    )
    assert overlay.preferred_width() <= 500
    assert selected_line_start_visible_in_viewport(int(overlay._scrolled._h_value))
    assert selected_line_visible_in_viewport(
        shipped,
        pixels_per_char=overlay._pixels_per_char,
        base_max_width_px=overlay._max_width,
        monitor_width_px=overlay._viewport_width_px,
        horizontal_scroll_offset=int(overlay._scrolled._h_value),
    )


def test_ensure_selected_note_resets_scroll_when_line_fits():
    long = "sel-" + "a" * 30
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 12
    overlay._viewport_width_px = 1920
    shipped = overlay._wrapped_display_text(f"▶ {long}")
    overlay._label.set_text(shipped)
    overlay._scrolled._h_value = 99.0

    overlay.ensure_selected_note_visible()

    assert overlay._scrolled._h_value == 0.0


def test_wrapped_unselected_note_row_truncates_to_single_line():
    """Unselected rows stay single lines, cut with an ellipsis at the width."""
    overlay = _make_reusable_overlay()
    overlay._max_width = 640
    overlay._wrap_char_count = 10
    long = "oth-" + "b" * 24
    wrapped = overlay._wrapped_display_text(f"  {long}")
    assert wrapped == ("  " + long)[:9] + "…"


def test_update_after_hide_stays_hidden_without_explicit_show():
    """A bare UPDATE must never resurrect a popup dismissed by HIDE.

    This latch is why presenters have to queue an explicit ``SHOW`` before the
    ``UPDATE`` that carries a toast body (see
    ``OverlayController.present_corner_toast``).
    """
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW")
    helper.handle_line("HIDE")
    helper.handle_line("UPDATE 1.00  Add")

    assert window.is_visible() is False


def test_show_then_update_remaps_window_after_hide():
    """The SHOW+UPDATE pair used by corner toasts makes the popup visible."""
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())

    helper.handle_line("SHOW")
    helper.handle_line("HIDE")
    helper.handle_line("POSITION top-center")
    helper.handle_line("SHOW")
    helper.handle_line("UPDATE 1.00  Add")

    assert window.is_visible() is True
    assert window.text == "1.00  Add"


def test_week_token_draw_paints_background_before_layout_and_keeps_default_path(monkeypatch):
    from types import SimpleNamespace
    import src.overlay.overlay_window as module
    from src.overlay.token_meter import TokenMeterRegion
    overlay = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    assert overlay._draw_week_token_meters(None, None) is False
    events = []
    for name in ("render_background", "render_frame", "render_layout"):
        monkeypatch.setattr(module.Gtk, name,
                            lambda *args, name=name: events.append(name), raising=False)
    monkeypatch.setattr(module, "paint_token_meter_regions",
                        lambda *args: events.append("meter"))
    label = SimpleNamespace(get_style_context=lambda: object(),
                            get_allocation=lambda: SimpleNamespace(width=100, height=50),
                            get_layout=lambda: object(), get_layout_offsets=lambda: (8, 4))
    overlay._token_meter_regions = [TokenMeterRegion(0, 13, .1)]
    assert overlay._draw_week_token_meters(label, object()) is True
    assert events == ["render_background", "render_frame", "meter", "render_layout"]
    overlay._token_meter_regions = []
    assert overlay._draw_week_token_meters(label, object()) is False


def test_history_viewport_protocol_size_is_scoped_to_one_presentation(monkeypatch):
    """Apply fixed history dimensions until hide or a fresh ordinary show.

    Parameters: monkeypatch - fixture restoring focused monitor lookup.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from unittest.mock import Mock
    window = FakeWindow(preferred_width=900, preferred_height=540)
    window.set_viewport_size = Mock()
    helper = OverlayHelper(window, FakeLocator())
    monkeypatch.setattr(helper, "_monitor_rect_at_point", lambda center, **kwargs: (0, 0, 2400, 1600))
    assert helper.handle_line("CENTER_AT 700 400 900 540") is True
    assert helper.handle_line("SHOW CENTER") is True
    assert helper.handle_line("UPDATE short history") is True
    window.set_viewport_size.assert_called_with((900, 540))
    assert window.max_width == 884
    assert window.moves[-1] == (250, 130)
    for rejected in ("", "700", "700 400 900", "700 400 900 540 extra",
                     "invalid 400 900 540", "700 400 bad 540", "700 400 0 540",
                     "700 400 -1 540", "700 400 900 0", "700 400 900 -1"):
        assert helper.handle_line("CENTER_AT " + rejected) is True
        helper.handle_line("UPDATE unchanged viewport")
        window.set_viewport_size.assert_called_with((900, 540))
        assert window.moves[-1] == (250, 130)
    assert helper.handle_line("HIDE") is True
    window.set_viewport_size.assert_called_with(None)
    helper.handle_line("CENTER_AT 700 400 900 540")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("SHOW CENTER")
    window.set_viewport_size.assert_called_with(None)
    print(None)


def test_history_window_fixed_size_survives_content_updates(monkeypatch):
    """Constrain the GTK viewport independently of text's natural size.

    Parameters: monkeypatch - fixture restoring the headless GTK policy stub.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from unittest.mock import Mock
    from types import SimpleNamespace
    monkeypatch.setattr(OverlayHelperModule.Gtk, "PolicyType", SimpleNamespace(AUTOMATIC=1, NEVER=0), raising=False)
    window = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    window._window = Mock()
    window._scrolled = Mock()
    window.set_viewport_size((900, 540))
    window._apply_sticky_size()
    assert window.preferred_width() == 900
    assert window.preferred_height() == 540
    window._window.set_size_request.assert_called_with(900, 540)
    window._scrolled.set_propagate_natural_height.assert_called_with(False)
    window.set_viewport_size(None)
    window._scrolled.set_propagate_natural_height.assert_called_with(True)
    window._window.set_size_request.assert_called_with(-1, -1)
    print(None)


def test_history_background_fills_the_fixed_viewport(monkeypatch):
    """Apply the history color to the scroll viewport as well as its text.

    Parameters: monkeypatch - fixture restoring GTK CSS stubs.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from unittest.mock import Mock
    provider = Mock()
    monkeypatch.setattr(OverlayHelperModule.Gtk, "CssProvider", lambda: provider, raising=False)
    monkeypatch.setattr(OverlayHelperModule.Gtk, "STYLE_PROVIDER_PRIORITY_USER", 1, raising=False)
    window = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    window._label = Mock()
    window._scrolled = Mock()
    window._color_provider = None
    window.set_color("rgba(24, 62, 126, 0.94)")
    window._label.get_style_context().add_provider.assert_called_with(provider, 1)
    window._scrolled.get_style_context().add_provider.assert_called_with(provider, 1)
    window.set_color(None)
    window._scrolled.get_style_context().remove_provider.assert_called_with(provider)
    print(None)


def test_review_insets_and_reset():
    """Limit centered review on an offset odd monitor, then restore other overlays.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.code_review.controller import CODE_REVIEW_OVERLAY_COLOR

    locator = FakeLocator()
    locator.overlay_monitor_rect = lambda: (-1921, 200, 1921, 1081)
    locator.locate_overlay_monitor_center = lambda: CaretPosition(-961, 740, centered=True)
    window = FakeWindow(preferred_width=1845, preferred_height=1037)
    limits = []
    window.set_review_limits = limits.append
    helper = OverlayHelper(window=window, locator=locator)
    helper.handle_line(f"COLOR {CODE_REVIEW_OVERLAY_COLOR}")
    helper.handle_line("SHOW CENTER")
    for title in ("Single review", "Queued review 2/35"):
        helper.handle_line(f"UPDATE {title}")
        assert limits[-1] == (1845, 1037)
        assert window.moves[-1] == (-1883, 222)
    helper.handle_line("HIDE")
    helper.handle_line("COLOR default")
    helper.handle_line("SHOW CENTER")
    assert limits[-1] is None
    print(None)


def test_review_fills_inset_viewport(monkeypatch):
    """Keep the viewport fixed for short and oversized review content.
    Parameters: monkeypatch - restore headless policy stubs.
    Returns: None.
    """
    print(f"{monkeypatch=}")
    from unittest.mock import Mock
    from types import SimpleNamespace
    monkeypatch.setattr(OverlayHelperModule.Gtk, "PolicyType", SimpleNamespace(AUTOMATIC=1, NEVER=0), raising=False)
    window = SequenceOverlayWindow.__new__(SequenceOverlayWindow)
    window._window = Mock()
    window._scrolled = Mock()
    for size in ((3686, 2074), (1845, 1037)):
        window._window.get_preferred_size.return_value = (None, SimpleNamespace(width=480, height=240))
        window.set_review_limits(size)
        helper = OverlayHelper(window=window, locator=FakeLocator())
        helper.handle_line("CENTER_AT 4920 3464")
        window.set_review_limits(size)
        window._apply_sticky_size()
        window._window.set_size_request.assert_called_with(*size)
        assert (window.preferred_width(), window.preferred_height()) == size
    window.set_review_limits(None)
    window._window.set_size_request.assert_called_with(-1, -1)
    print(None)


def test_review_text_never_gets_a_font_size_override():
    """Preserve default typography even for an oversized incoming frame.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from types import SimpleNamespace
    from src.overlay.notes_display import REVIEW_CONTEXT_ROW_MARKER

    overlay = _make_reusable_overlay()
    overlay._review_limits = (1092, 614)
    overlay._label.get_layout = lambda: SimpleNamespace(get_pixel_size=lambda: (2100, 1800))
    overlay.set_text(REVIEW_CONTEXT_ROW_MARKER + "review content")
    assert "review content" in overlay._label.markup
    assert "size=" not in overlay._label.markup
    print(None)


@pytest.mark.parametrize("anchored", [True, False])
def test_review_uses_full_screen_with_panel(monkeypatch, anchored):
    """Measure all four margins against display pixels including the desktop panel.
    Parameters: monkeypatch - restore GDK display; anchored - explicitly target portrait or use primary.
    Returns: None.
    """
    print(f"{monkeypatch=} {anchored=}")
    from types import SimpleNamespace
    from src.overlay.review_button import CODE_REVIEW_OVERLAY_COLOR

    screen = SimpleNamespace(x=3840, y=1544, width=2160, height=3840)
    area = SimpleNamespace(x=3840, y=1594, width=2160, height=3790)
    monitor = SimpleNamespace(get_geometry=lambda: screen, get_workarea=lambda: area)
    display = SimpleNamespace(get_monitor_at_point=lambda x, y: monitor)
    monkeypatch.setattr(OverlayHelperModule.Gdk, "Display",
                        SimpleNamespace(get_default=lambda: display), raising=False)
    locator = FakeLocator()
    locator.overlay_monitor_rect = lambda: (3840, 1594, 2160, 3790)
    locator.locate_overlay_monitor_center = lambda: CaretPosition(4920, 3489, centered=True)
    window = FakeWindow(preferred_width=2074, preferred_height=3686)
    limits = []
    window.set_review_limits = limits.append
    helper = OverlayHelper(window, locator)
    if anchored:
        helper.handle_line("CENTER_AT 4920 3464")
    helper.handle_line(f"COLOR {CODE_REVIEW_OVERLAY_COLOR}")
    helper.handle_line("SHOW CENTER")
    helper.handle_line("UPDATE Review")
    assert limits[-1] == (2074, 3686)
    assert window.moves[-1] == (3883, 1621)
    helper.handle_line("HIDE")
    helper.handle_line("COLOR default")
    helper.handle_line("CENTER_AT 4920 1594")
    helper.handle_line("SHOW CENTER")
    assert limits[-1] is None
    assert window.moves[-1][1] == 1594
    print(None)
