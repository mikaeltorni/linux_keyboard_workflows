"""Review actions exercised through the keyboard controller."""

from dataclasses import replace

from evdev import ecodes

from tests.test_code_review_controller import _controller


def test_jump_to_selected_agent(tmp_path, monkeypatch):
    """Focus the selected session asynchronously and recover when it disappears.
    Parameters: tmp_path - isolated checkout; monkeypatch - desktop substitutes.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    jobs, calls = [], []
    review, overlay, *_ = _controller(tmp_path, submit=jobs.append)
    first, second = review.session_provider()
    sessions = [replace(first, tmux_name="acc-first"), replace(second, tmux_name="acc-second")]
    review.set_session_provider(lambda: sessions)
    monkeypatch.setattr("src.notes.workspace_runtime.resolve_tmux_kitty_platform_window_id",
                        lambda name, **kw: calls.append(name) or 42)
    monkeypatch.setattr("src.notes.workspace_monitor_placement.activate_window",
                        lambda window, **kw: calls.append(window) or True)
    review.open()
    while jobs:
        jobs.pop(0)()
    review.handle_key(ecodes.KEY_A, ctrl_down=True)
    assert review.active and not calls
    review.handle_key(ecodes.KEY_A)
    assert not calls and jobs
    while jobs:
        jobs.pop(0)()
    assert calls == ["acc-first", "42"]
    assert not review.active and review.return_to_review()
    sessions.clear()
    review.handle_key(ecodes.KEY_A)
    while jobs:
        jobs.pop(0)()
    assert review.active and "Cannot focus" in overlay.last_text()
    assert calls == ["acc-first", "42"]
    print(None)
