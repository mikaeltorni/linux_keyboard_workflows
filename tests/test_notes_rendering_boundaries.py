"""Public rendering boundaries for sparse notes screens."""

from types import SimpleNamespace

import pytest

from src.hotkey.notes_mode_rendering import CARET, NotesRenderingMixin


@pytest.mark.parametrize(("query", "notes", "status"), [
    ("å💫", [], "no matches"),
    ("å", ["å"], "1 match"),
])
def test_search_caret_counts_characters(query, notes, status):
    """Keep the caret between complete characters while filtering.
    Parameters: query - typed text; notes - visible matches; status - expected count.
    Returns: None.
    """
    print(f"query=<private> notes=<private> status={status}")
    controller = SimpleNamespace(_search_query=query, _search_caret=1, notes=notes)
    screen = NotesRenderingMixin._render_search_box(controller)
    assert screen.endswith(f"🔎 å{CARET}{query[1:]} ({status})")
    print(None)


def test_empty_backlog_review():
    """Show the close hint when no task can be reviewed.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    controller = SimpleNamespace(_backlog_review_entries=[], _backlog_review_index=0)
    screen = NotesRenderingMixin._render_backlog_review(controller)
    assert screen == "📋 Backlog review\nNo todo tasks to review.\nesc-close"
    print(None)


def test_daemon_render_does_not_write_to_buffered_stderr(monkeypatch):
    """Keep background redraws from holding the stderr lock at interpreter shutdown.
    Parameters: monkeypatch - temporary stream replacement.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    import io
    import threading

    controller = SimpleNamespace(_backlog_review_entries=[], _backlog_review_index=0)
    screens = []
    worker = threading.Thread(
        target=lambda: screens.append(NotesRenderingMixin._render_backlog_review(controller)),
        daemon=True,
    )
    output = io.StringIO()
    with monkeypatch.context() as patch:
        patch.setattr("sys.stderr", output)
        worker.start()
        worker.join(timeout=5)
    assert screens == ["📋 Backlog review\nNo todo tasks to review.\nesc-close"]
    assert output.getvalue() == ""
    print(None)
