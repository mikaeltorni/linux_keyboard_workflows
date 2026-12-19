"""Shared helpers for tests/test_overlay_helper_placement_*.py (split from tests/test_overlay_helper_placement.py)."""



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




def _assert_top_center_placement(window: FakeWindow) -> None:
    """The last move must horizontally centre the toast on the monitor."""
    x, _y = window.moves[-1]
    width = window.preferred_width()
    assert abs(x + width // 2 - MONITOR_CENTER_X) <= CENTER_TOLERANCE_PX, (
        window.moves,
        width,
    )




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
