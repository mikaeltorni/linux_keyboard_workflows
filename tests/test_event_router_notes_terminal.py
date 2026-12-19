"""Tests for test_event_router_notes: terminal scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_terminal_help_routes_paging_and_backspace(tmp_path):
    """Page terminal help and close it using the public event router.

    Parameters: tmp_path - isolated notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _ = _router(tmp_path, overlay=_RecordingOverlay())
    router._queue_section_help_update = MagicMock()
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_F1, 1))
    assert router.in_section_help_mode
    router.route(_event(ecodes.KEY_RIGHT, 1))
    assert router._section_help_page == 1
    router.route(_event(ecodes.KEY_LEFT, 1))
    assert router._section_help_page == 0
    router.route(_event(ecodes.KEY_BACKSPACE, 1))
    assert not router.in_section_help_mode
    print(None)




def test_terminal_f1_forwards_previously_forwarded_modifier_release(tmp_path, monkeypatch):
    """Keep a forwarded modifier from sticking while terminal help is open.

    Parameters: tmp_path - isolated notes directory; monkeypatch - help worker replacement.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    overlay = _RecordingOverlay()
    router, _store = _router(tmp_path, notes=["task"], overlay=overlay)

    def hold_render(request, results, wakeup):
        """Keep the render pending without starting a real background process.

        Parameters: request - render settings; results - result queue; wakeup - completion callback.
        Returns: None.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        print(None)

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", hold_render)
    router.route(_event(SECTION, 1))
    router.route(_event(ecodes.KEY_F1, 1))
    router._modifiers.forwarded_down.add(ecodes.KEY_LEFTCTRL)
    assert router.route(_event(ecodes.KEY_LEFTCTRL, 0)) == (True, None, None)
    assert ecodes.KEY_LEFTCTRL not in router._modifiers.forwarded_down
    router.route(_event(ecodes.KEY_ESC, 1))
    print(None)




def test_terminal_help_input_does_not_print_synchronously(tmp_path, monkeypatch):
    """Keep terminal help input responsive when output cannot accept writes.

    Parameters: tmp_path - isolated notes directory; monkeypatch - fixture replacing the output stream.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import builtins
    import threading

    router, _ = _router(tmp_path, notes=["task"])
    router.route(_event(SECTION, 1))
    original_print = builtins.print
    input_thread = threading.current_thread()
    reject_input_print = lambda *args, **kwargs: (  # noqa: E731
        (_ for _ in ()).throw(AssertionError("terminal help attempted synchronous output"))
        if threading.current_thread() is input_thread else original_print(*args, **kwargs)
    )
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "print", reject_input_print)
        router.route(_event(ecodes.KEY_F1, 1))
        assert router.in_section_help_mode
        router.route(_event(ecodes.KEY_RIGHT, 1))
        router.route(_event(ecodes.KEY_ESC, 1))
        assert not router.in_section_help_mode
    print(None)
