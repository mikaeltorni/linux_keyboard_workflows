"""Tests for test_code_review_controller: held scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_held_arrow_coalesces_to_one_presentation_worker_and_latest_frame(tmp_path):
    """Measure coalescing after the first diff frame has reached the overlay.

    Parameters: tmp_path - isolated review checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _state, repository, *_ = _controller(tmp_path, submit=None)
    repository.workspace = _paged_workspace(tmp_path, line_count=500)
    controller.open()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if any(call[0] == "update" and "line 1/500" in call[1] for call in overlay.calls):
            break
        time.sleep(0.01)
    assert controller.loading is False
    assert "line 1/500" in overlay.last_text()

    started = threading.Event()
    release = threading.Event()

    def blocked_update(text):
        """Pause delivery of the first navigation frame.
        Parameters: text - private overlay contents.
        Returns: None.
        """
        print(f"text={len(text)} chars")
        started.set()
        release.wait(2.0)
        overlay.calls.append(("update", text))
        print(None)

    render_calls = 0
    original_render = controller._render

    def counted_render():
        """Count frames rendered during navigation.
        Parameters: none.
        Returns: the private review frame.
        """
        print("parameters=none")
        nonlocal render_calls
        render_calls += 1
        frame = original_render()
        print(f"frame={len(frame)} chars")
        return frame

    controller._render = counted_render
    overlay.update = blocked_update
    workers_before = {
        thread.ident
        for thread in threading.enumerate()
        if thread.name == "phrase-automation-review-overlay"
    }
    controller.handle_key(ecodes.KEY_DOWN)
    assert started.wait(0.5)

    for _ in range(199):
        controller.handle_key(ecodes.KEY_DOWN)

    workers_after = {
        thread.ident
        for thread in threading.enumerate()
        if thread.name == "phrase-automation-review-overlay"
    }
    assert workers_after == workers_before
    assert controller._presentation_worker is not None
    assert controller._presentation_worker.ident in workers_after
    assert render_calls == 1
    assert controller.line_index == 200

    release.set()
    deadline = time.monotonic() + 2.0
    while "line 201/500" not in overlay.last_text() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "line 201/500" in overlay.last_text()
    print(None)
