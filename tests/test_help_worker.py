"""Tests for help rendering away from the grabbed input thread."""

import json
import subprocess
import threading
from queue import Queue
from types import SimpleNamespace

from src.hotkey.help_worker import AsyncHelpView, start_help_render


def test_help_worker_returns_immediately_and_publishes_render(monkeypatch):
    """Publish the worker result without waiting for its child process.

    Parameters: monkeypatch - subprocess replacement isolated from the desktop.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    results = Queue()

    def fake_run(argv, **kwargs):
        """Pause a child render and return an independently specified payload.

        Parameters: argv - child command; kwargs - child process options.
        Returns: successful completed-process stand-in.
        """
        print(f"argv={argv}, kwargs={kwargs}")
        started.set()
        release.wait(3)
        result = SimpleNamespace(returncode=0, stdout=json.dumps({'text': 'page text', 'pages': 3}) + '\n', stderr='')
        print(result)
        return result

    def wakeup():
        """Record that a completed render is ready for the input loop.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        finished.set()
        print(None)

    monkeypatch.setattr(subprocess, "run", fake_run)
    worker = start_help_render({"page": 1, "rows": 40, "query": "agent", "active": False, "terminal": False}, results, wakeup)
    try:
        assert started.wait(1), "child render did not start"
        assert worker.is_alive(), "worker should still be waiting for the child"
    finally:
        release.set()
        worker.join(timeout=3)
    assert not worker.is_alive()
    assert finished.wait(1)
    assert results.get_nowait() == {"text": "page text", "pages": 3}
    print(None)


def test_help_worker_runs_real_child_without_leaking_trace(capsys):
    """Render a filtered real help page and keep bulk traces in the child.

    Parameters: capsys - output capture for parent-process trace inspection.
    Returns: None.
    """
    print(f"capsys={capsys}")
    results = Queue()
    finished = threading.Event()
    worker = start_help_render({"page": 0, "rows": 40, "query": "previous / next model", "active": True, "terminal": False}, results, finished.set)
    worker.join(timeout=10)
    assert not worker.is_alive()
    assert finished.wait(1)
    result = results.get_nowait()
    assert "Alt+K / Alt+L" in result["text"]
    assert result["pages"] >= 1
    captured = capsys.readouterr()
    assert len(captured.out) < 8000
    print(None)


def test_help_worker_reports_child_failure(monkeypatch):
    """Wake the caller with an error if the child renderer fails.

    Parameters: monkeypatch - subprocess replacement isolated from the desktop.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    results = Queue()
    finished = threading.Event()

    def fail_run(argv, **kwargs):
        """Return a failed child result.

        Parameters: argv - child command; kwargs - child process options.
        Returns: unsuccessful completed-process stand-in.
        """
        print(f"argv={argv}, kwargs={kwargs}")
        result = SimpleNamespace(returncode=2, stdout='', stderr='render failed')
        print(result)
        return result

    monkeypatch.setattr(subprocess, "run", fail_run)
    worker = start_help_render({"page": 0, "rows": 40, "query": "", "active": False, "terminal": False}, results, finished.set)
    worker.join(timeout=3)
    assert not worker.is_alive()
    assert finished.wait(1)
    assert "error" in results.get_nowait()
    print(None)


def test_help_view_coalesces_requests_and_rejects_stale_results(monkeypatch):
    """Show only the newest page and never repaint after help closes.

    Parameters: monkeypatch - replacement for launching background workers.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from unittest.mock import MagicMock

    pending = []
    overlay = MagicMock()

    def fake_start(request, results, wakeup):
        """Capture one worker request for controlled completion.

        Parameters: request - requested page settings; results - result queue; wakeup - completion callback.
        Returns: None.
        """
        print(f"request={request}, results={results}, wakeup={wakeup}")
        pending.append((request, results, wakeup))
        print(None)

    monkeypatch.setattr("src.hotkey.help_worker.start_help_render", fake_start)
    view = AsyncHelpView(overlay)
    view.request({"page": 0, "rows": 40, "query": "a", "active": True, "terminal": False})
    view.request({"page": 0, "rows": 40, "query": "agent", "active": True, "terminal": False})
    assert len(pending) == 1
    pending[0][1].put({"text": "old", "pages": 1})
    pending[0][2]()
    overlay.update.assert_not_called()
    assert len(pending) == 2
    pending[1][1].put({"text": "new", "pages": 2})
    pending[1][2]()
    overlay.update.assert_called_once_with("new")
    view.request({"page": 1, "rows": 40, "query": "agent", "active": False, "terminal": False})
    view.close()
    pending[2][1].put({"text": "late", "pages": 2})
    pending[2][2]()
    overlay.update.assert_called_once_with("new")
    print(None)


def test_missing_renderer_shows_a_message(monkeypatch, tmp_path):
    """Keep the overlay usable when the native renderer is not installed.

    Parameters: monkeypatch - renderer path replacement; tmp_path - folder without the renderer.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} tmp_path={tmp_path}")
    from src.hotkey import notes_help

    monkeypatch.setattr(notes_help, "_RENDERER", tmp_path / "kbw-help")
    assert notes_help.render_help_page(0, 40) == notes_help.HELP_UNAVAILABLE
    assert notes_help.render_terminal_help_page(0, 40) == notes_help.HELP_UNAVAILABLE
    print(None)


def test_help_worker_rejects_incomplete_child_response(monkeypatch):
    """Report malformed child output rather than stranding the help view.

    Parameters: monkeypatch - subprocess replacement isolated from the desktop.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    results = Queue()
    finished = threading.Event()

    def incomplete_run(argv, **kwargs):
        """Return a successful child response lacking its required page count.

        Parameters: argv - child command; kwargs - child process options.
        Returns: completed-process stand-in with incomplete JSON.
        """
        print(f"argv={argv}, kwargs={kwargs}")
        result = SimpleNamespace(returncode=0, stdout='{"text":"incomplete"}\n', stderr='')
        print(result)
        return result

    monkeypatch.setattr(subprocess, "run", incomplete_run)
    worker = start_help_render({"page": 0, "rows": 40, "query": "", "active": False, "terminal": False}, results, finished.set)
    worker.join(timeout=3)
    assert not worker.is_alive()
    assert finished.wait(1)
    assert "error" in results.get_nowait()
    print(None)


def test_real_help_worker_uses_compact_layout_for_narrow_overlays():
    """Keep every worker-rendered row visible at a 100-cell overlay width.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from contextlib import redirect_stdout
    from io import StringIO

    from src.overlay.notes_display import format_notes_overlay_text

    results = Queue()
    finished = threading.Event()
    worker = start_help_render({"page": 0, "rows": 40, "query": "", "active": False, "terminal": False}, results, finished.set)
    worker.join(timeout=10)
    assert not worker.is_alive() and finished.wait(1)
    raw = results.get_nowait()["text"]
    with redirect_stdout(StringIO()):
        displayed = format_notes_overlay_text(raw, 100)
    assert all(row in displayed.splitlines() for row in raw.splitlines())
    print(None)
