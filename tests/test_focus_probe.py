"""Tests for FocusProbe and focused-Kitty X11 identity lookup."""

import sys
from types import SimpleNamespace

from src.hotkey.focus_probe import (
    FocusProbe,
    xprop_active_kitty_window,
    xprop_active_window_id,
)


def test_desktop_shell_window_blocks():
    probe = FocusProbe(active_window_provider=lambda: (["gjs", "gjs"], 1234))
    assert probe.editable_text_focused() is False


def test_gnome_shell_window_blocks():
    probe = FocusProbe(
        active_window_provider=lambda: (["gnome-shell", "Gnome-shell"], None)
    )
    assert probe.editable_text_focused() is False


def test_unknown_when_no_active_window():
    probe = FocusProbe(active_window_provider=lambda: None)
    assert probe.editable_text_focused() is None


def test_unknown_when_provider_raises():
    def broken():
        raise RuntimeError("no display")

    probe = FocusProbe(active_window_provider=broken)
    assert probe.editable_text_focused() is None


def test_unknown_for_app_not_in_atspi_registry(monkeypatch):
    """Report unknown for an app the accessibility registry does not list.

    The registry is a fake: the real library aborts Python without its bus.

    Parameters: monkeypatch - fixture installing the fake registry.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    asked = []
    other = SimpleNamespace(get_process_id=lambda: 7)
    desktop = SimpleNamespace(
        get_child_count=lambda: 1, get_child_at_index=lambda index: other
    )
    atspi = SimpleNamespace(get_desktop=lambda index: asked.append(index) or desktop)
    repository = SimpleNamespace(Atspi=atspi)
    monkeypatch.setitem(
        sys.modules, "gi", SimpleNamespace(require_version=lambda *_: None, repository=repository)
    )
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    probe = FocusProbe(active_window_provider=lambda: (["kitty", "kitty"], 8))
    assert probe.editable_text_focused() is None
    assert asked == [0]
    print(None)


def test_xprop_active_kitty_window_returns_title_pid_and_window_id(monkeypatch):
    """The identity probe exposes data needed to map focus to a tmux client."""
    responses = iter(
        [
            SimpleNamespace(stdout="_NET_ACTIVE_WINDOW(WINDOW): window id # 0x460000b\n"),
            SimpleNamespace(
                stdout=(
                    'WM_CLASS(STRING) = "kitty", "kitty"\n'
                    '_NET_WM_NAME(UTF8_STRING) = "Human ACC title"\n'
                    "_NET_WM_PID(CARDINAL) = 44698\n"
                )
            ),
        ]
    )
    monkeypatch.setattr(
        "src.hotkey.focus_probe.subprocess.run",
        lambda *_args, **_kwargs: next(responses),
    )

    focused = xprop_active_kitty_window()

    assert focused is not None
    assert focused.window_id == int("460000b", 16)
    assert focused.pid == 44698
    assert focused.title == "Human ACC title"


def test_xprop_active_window_id_reads_the_active_window(monkeypatch):
    monkeypatch.setattr(
        "src.hotkey.focus_probe.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(
            stdout="_NET_ACTIVE_WINDOW(WINDOW): window id # 0x460000b\n"
        ),
    )

    assert xprop_active_window_id() == int("460000b", 16)


def test_focused_kitty_title_preserves_unicode_and_xprop_escapes(monkeypatch):
    """UTF-8 count badges and Nordic names must survive the exact-title bridge."""
    title = 'Workspace highlight boundary — ääkköset - wt ·2'
    responses = iter([
        SimpleNamespace(stdout="_NET_ACTIVE_WINDOW(WINDOW): window id # 0x460000b\n"),
        SimpleNamespace(stdout=(
            'WM_CLASS(STRING) = "kitty", "kitty"\n'
            f'_NET_WM_NAME(UTF8_STRING) = "{title} \\"quoted\\" \\\\ path\\nnext"\n'
            '_NET_WM_PID(CARDINAL) = 44698\n'
        )),
    ])
    monkeypatch.setattr("src.hotkey.focus_probe.subprocess.run", lambda *args, **kwargs: next(responses))
    assert xprop_active_kitty_window().title == title + ' "quoted" \\ path\nnext'


def test_focused_history_geometry_retains_window_dimensions(monkeypatch):
    """Probe real X11 response shapes without touching the desktop.

    Parameters: monkeypatch - fixture replacing subprocess responses.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey.focus_probe import xprop_active_kitty_window_geometry, xprop_active_kitty_window_center
    for info, expected in [
        ("Absolute upper-left X: -1000\nAbsolute upper-left Y: 100\nWidth: 1000\nHeight: 600", (-500, 400, 1000, 600)),
        ("Absolute upper-left X: 0\nWidth: 1000", None),
        ("Absolute upper-left X: 0\nAbsolute upper-left Y: 0\nWidth: bad\nHeight: 600", None),
        ("Absolute upper-left X: 0\nAbsolute upper-left Y: 0\nWidth: 0\nHeight: 600", None),
    ]:
        responses = iter([
            SimpleNamespace(stdout="_NET_ACTIVE_WINDOW(WINDOW): window id # 0x123"),
            SimpleNamespace(stdout='WM_CLASS(STRING) = "kitty", "kitty"'),
            SimpleNamespace(stdout=info),
        ] * 2)
        monkeypatch.setattr("src.hotkey.focus_probe.subprocess.run", lambda *args, **kwargs: next(responses))
        assert xprop_active_kitty_window_geometry() == expected
        assert xprop_active_kitty_window_center() == (expected[:2] if expected else None)
    print(None)
