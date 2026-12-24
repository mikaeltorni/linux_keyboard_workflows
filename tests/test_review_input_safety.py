"""Public review and service checks with synthetic changes and an isolated terminal."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import os
import select
import sys
import termios
from unittest.mock import Mock

from evdev import ecodes
import pytest

from src import app
from src.service_console import show_message
from tests.test_code_review_controller import _controller


@pytest.mark.parametrize("line_count", [1, 20000, 1_000_000])
def test_focused_review_keeps_patch_in_overlay(tmp_path, capsys, line_count):
    """Opening a review must not send visible or offscreen patch contents to tmux.
    Parameters: tmp_path - isolated checkout; capsys - captured console; line_count - patch size.
    Returns: None.
    """
    print(f"{tmp_path=} {capsys=} {line_count=}")
    review, overlay, _, repo, _, completed = _controller(tmp_path)
    file = repo.workspace.files[0]
    row = replace(file.lines[-1], text="private-review-canary")
    repo.workspace = replace(repo.workspace, files=(replace(file, lines=(row,) * line_count),))
    capsys.readouterr()

    review.open_for_title("first - Demo - feature/review")
    assert "private-review-canary" in overlay.last_text()
    assert len(review.workspace.files[0].lines) == line_count
    assert review.handle_key(ecodes.KEY_ESC) == (False, None, None)
    assert not review.active and not completed and not repo.commits
    output = capsys.readouterr()
    assert len(output.out) < 65536
    assert "private-review-canary" not in output.out + output.err
    print(None)


@pytest.mark.parametrize("reopen", [True, False])
def test_escape_while_service_terminal_is_stopped(tmp_path, monkeypatch, reopen):
    """The service must close review even when the terminal stops accepting output.
    Parameters: tmp_path - temporary checkout; monkeypatch - isolated app dependencies;
        reopen - whether the service can reopen its terminal.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=} {reopen=}")
    review, _, _, repo, _, completed = _controller(tmp_path)
    review.open_for_title("first - Demo - feature/review")
    assert review.active
    monkeypatch.setattr(sys, "argv", ["pa"])
    settings = Mock()
    settings.get_bindings.return_value = []
    monkeypatch.setattr(app, "HotkeySettings", lambda logger: settings)
    monkeypatch.setattr(app, "build_debug_logger", Mock())
    master, slave = os.openpty()

    def run_review():
        """Stop just this test terminal before handling the close key.
        Parameters: none.
        Returns: None.
        """
        print("parameters=none", flush=True)
        if reopen:
            show_message("review-ready")
            received = b""
            while b"review-ready" not in received:
                assert select.select([master], [], [], 0.5)[0]
                received += os.read(master, 4096)
        assert os.get_blocking(slave)
        termios.tcflow(slave, termios.TCOOFF)
        # A concurrent worker writes while the event loop needs the same stream.
        with ThreadPoolExecutor(max_workers=1) as loader:
            writing = loader.submit(show_message, "x" * 2048)
            print("background diagnostics", file=sys.stderr, flush=True)
            decision = review.handle_key(ecodes.KEY_ESC)
            writing.result()
        termios.tcflow(slave, termios.TCOON)
        assert decision == (False, None, None)
        print(None)

    monkeypatch.setattr(app, "build_interceptor", lambda logger: Mock(run=run_review))
    with os.fdopen(master, "rb"), os.fdopen(slave, "w", buffering=1) as terminal:
        with redirect_stdout(terminal), redirect_stderr(terminal), ThreadPoolExecutor(max_workers=1) as worker:
            if not reopen:
                monkeypatch.setattr(terminal, "fileno", Mock(side_effect=OSError("unavailable")))
            future = worker.submit(app.main)
            try:
                future.result(timeout=1)
            finally:
                termios.tcflow(slave, termios.TCOON)
            assert sys.stdout is sys.stderr is terminal and os.get_blocking(slave)
    assert not review.active and not completed and not repo.commits
    print(None)
