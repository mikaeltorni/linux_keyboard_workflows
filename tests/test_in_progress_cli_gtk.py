"""Tests for test_in_progress_cli: gtk scenarios (moved from tests/test_in_progress_cli.py)."""
from __future__ import annotations

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401



def test_gtk_dialog_builds_window_with_focus_and_selection(monkeypatch):
    """GTK dialog keeps above, selects suggestion text, Enter confirms."""
    created: dict[str, object] = {}

    class FakeEntry:
        def __init__(self) -> None:
            self._text = ""
            self.selected: tuple[int, int] | None = None
            self.focused = False

        def set_text(self, text: str) -> None:
            self._text = text

        def get_text(self) -> str:
            return self._text

        def set_activates_default(self, *_: object) -> None:
            return None

        def set_visibility(self, *_: object) -> None:
            return None

        def set_can_focus(self, *_: object) -> None:
            return None

        def grab_focus(self) -> None:
            self.focused = True

        def select_region(self, start: int, end: int) -> None:
            self.selected = (start, end)

        def connect(self, *_: object) -> None:
            return None

    class FakeButton:
        def __init__(self, label: str = "") -> None:
            self.label = label

        def get_style_context(self) -> object:
            return type("Ctx", (), {"add_class": lambda *a, **k: None})()

        def set_can_default(self, *_: object) -> None:
            return None

        def connect(self, *_: object) -> None:
            return None

    class FakeLabel:
        def __init__(self, label: str = "") -> None:
            self.label = label

        def set_markup(self, *_: object) -> None:
            return None

        def set_halign(self, *_: object) -> None:
            return None

        def set_line_wrap(self, *_: object) -> None:
            return None

        def set_max_width_chars(self, *_: object) -> None:
            return None

    class FakeBox:
        def __init__(self, **_: object) -> None:
            self.children: list[object] = []

        def set_margin_top(self, *_: object) -> None:
            return None

        def set_margin_bottom(self, *_: object) -> None:
            return None

        def set_margin_start(self, *_: object) -> None:
            return None

        def set_margin_end(self, *_: object) -> None:
            return None

        def set_halign(self, *_: object) -> None:
            return None

        def pack_start(self, child: object, *_: object) -> None:
            self.children.append(child)

    class FakeWindow:
        def __init__(self, **_: object) -> None:
            created["window"] = self
            self.keep_above = False
            self.modal = False
            self.default = None
            self.handlers: dict[str, object] = {}

        def set_title(self, *_: object) -> None:
            return None

        def set_modal(self, value: bool) -> None:
            self.modal = value

        def set_keep_above(self, value: bool) -> None:
            self.keep_above = value

        def set_resizable(self, *_: object) -> None:
            return None

        def set_default_size(self, *_: object) -> None:
            return None

        def set_position(self, *_: object) -> None:
            return None

        def set_type_hint(self, *_: object) -> None:
            return None

        def set_urgency_hint(self, *_: object) -> None:
            return None

        def set_accept_focus(self, *_: object) -> None:
            return None

        def set_focus_on_map(self, *_: object) -> None:
            return None

        def set_skip_taskbar_hint(self, *_: object) -> None:
            return None

        def add(self, *_: object) -> None:
            return None

        def set_default(self, widget: object) -> None:
            self.default = widget

        def connect(self, name: str, handler: object) -> None:
            self.handlers[name] = handler

        def show_all(self) -> None:
            return None

        def present(self) -> None:
            return None

        def destroy(self) -> None:
            return None

    entry = FakeEntry()

    class FakeGtk:
        Window = FakeWindow
        WindowType = type("WT", (), {"TOPLEVEL": 0})()
        WindowPosition = type("WP", (), {"CENTER": 0})()
        Box = FakeBox
        Label = FakeLabel
        Entry = lambda *a, **k: entry  # noqa: E731
        Button = FakeButton
        Orientation = type("O", (), {"VERTICAL": 0, "HORIZONTAL": 1})()
        Align = type("A", (), {"START": 0, "END": 1})()

        @staticmethod
        def main() -> None:
            # Simulate user replacing the suggestion with kwad and confirming.
            entry.set_text("kwad")
            handler = created["window"].handlers.get("key-press-event")
            assert created["window"].keep_above is True
            assert created["window"].modal is True
            assert entry.focused is True
            assert entry.selected == (0, -1)
            # Call OK via activate path stored on entry.connect - use ok_btn via default
            created["window"].default  # exists
            # Directly invoke finish by calling the activate handler registered on entry
            # Entry.connect was no-op; trigger via ok button's first connect is also no-op.
            # Drive through _gtk by patching Entry.connect to capture activate.

        @staticmethod
        def main_quit() -> None:
            return None

    # Re-run dialog with connect capturing activate
    activate_handlers: list = []

    def entry_connect(name: str, handler: object) -> None:
        if name == "activate":
            activate_handlers.append(handler)

    entry.connect = entry_connect  # type: ignore[method-assign]

    class FakeGtk2(FakeGtk):
        @staticmethod
        def main() -> None:
            assert created["window"].keep_above is True
            assert entry.focused is True
            assert entry.selected == (0, -1)
            entry.set_text("kwad")
            assert activate_handlers
            activate_handlers[0](entry)

    class FakeGdk:
        WindowTypeHint = type("WTH", (), {"DIALOG": 0})()
        KEY_Escape = 65307

    class FakeGLib:
        @staticmethod
        def idle_add(fn):  # noqa: ANN001
            fn()
            return 0

        @staticmethod
        def timeout_add(_ms, fn):  # noqa: ANN001
            fn()
            return 0

        @staticmethod
        def timeout_add_seconds(_s, fn):  # noqa: ANN001
            return 0

    import sys
    import types

    gi_mod = types.ModuleType("gi")
    gi_mod.require_version = lambda *a, **k: None  # type: ignore[attr-defined]
    repo = types.ModuleType("gi.repository")
    repo.Gtk = FakeGtk2  # type: ignore[attr-defined]
    repo.Gdk = FakeGdk  # type: ignore[attr-defined]
    repo.GLib = FakeGLib  # type: ignore[attr-defined]
    gi_mod.repository = repo  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "gi", gi_mod)
    monkeypatch.setitem(sys.modules, "gi.repository", repo)

    got = in_progress_cli._gtk_project_identifier_dialog(
        "/home/mk/projects/webar-demo", "webar-demo"
    )
    assert got == "kwad"
    assert entry._text == "kwad"
