"""Public overlay commands with fake GTK and injected callbacks."""
import pytest

from tests.test_overlay_helper_placement_support import (
    FakeLocator, FakeWindow, OverlayHelper, OverlayHelperModule,
)


@pytest.mark.parametrize("invalid", ["", "1", "x 2", "1 2 3", "1 2 0 4", "1 2 3 -1", "1 2 3 4 5"])
def test_invalid_anchor_preserves_pending_viewport(invalid):
    """Keep the previous anchor and viewport after malformed commands.
    Parameters: invalid - invalid center operands.
    Returns: None.
    """
    print(f"invalid={invalid}")
    window = FakeWindow(preferred_width=120, preferred_height=40)
    sizes = []
    window.set_viewport_size = sizes.append
    helper = OverlayHelper(window=window, locator=FakeLocator())
    assert helper.handle_line("above_taskbar_at -12 +20 300 160")
    assert helper.handle_line("CENTER_AT " + invalid)
    assert (helper._center_anchor.x, helper._center_anchor.y) == (-12, 20)
    assert helper._above_taskbar and helper._center_at_pending
    assert sizes == [(300, 160)]
    assert helper.handle_line("HIDE")
    assert sizes == [(300, 160), None]
    assert not helper._center_at_pending and not helper._above_taskbar
    print(None)


def test_update_preserves_callback_and_payload(monkeypatch, capsys):
    """Forward exact text to the injected decoder and keep the pipe silent.
    Parameters: monkeypatch - temporary callback replacement; capsys - captured output.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} capsys={capsys}")
    window = FakeWindow(preferred_width=120, preferred_height=40)
    helper = OverlayHelper(window=window, locator=FakeLocator())
    monkeypatch.setattr(OverlayHelperModule, "unescape_overlay_text", lambda text: "decoded" + text)
    capsys.readouterr()
    assert helper.handle_line("uPDate  漢字 🎉 ")
    assert window.text == "decoded 漢字 🎉 "
    assert helper.handle_line("HOVER invalid")
    assert not helper._hover_enabled
    assert helper.handle_line("POSITION bad")
    assert helper._position == "center"
    assert helper.handle_line("QUIT") is False
    output = capsys.readouterr()
    assert "漢字" not in output.out + output.err
    print(None)
