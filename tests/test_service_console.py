"""The running service keeps failures visible but drops routine function traces."""

import os
import sys
import threading
from unittest.mock import Mock

import pytest

from src import app
from src.debug_logger import DebugLogger


def _run_service(monkeypatch, tmp_path, debug: str) -> tuple[str, bool]:
    """Run the service entry point once on a private terminal.

    Parameters: monkeypatch - pytest patcher; tmp_path - private log directory;
        debug - KBW_DEBUG value for this run.
    Returns: terminal text and whether the original streams were restored.
    """
    print(f"{monkeypatch=} {tmp_path=} {debug=}")
    from src.service_console import show_message

    monkeypatch.setenv("KBW_DEBUG", debug)
    monkeypatch.setattr(sys, "argv", ["pa"])
    logger = DebugLogger(enabled=False, log_path=tmp_path / "service.log")
    monkeypatch.setattr(app, "build_debug_logger", Mock(return_value=logger))
    settings = Mock()
    settings.get_bindings.return_value = []
    monkeypatch.setattr(app, "HotkeySettings", lambda logger: settings)

    def crash() -> None:
        """Fail like a broken service worker.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        raise ValueError("worker-crash-visible")

    def run() -> None:
        """Write one of each message kind the service produces.

        Parameters: none.
        Returns: None.
        """
        print("routine-stdout-trace")
        print("routine-stderr-trace", file=sys.stderr)
        show_message("failure-visible")
        logger.info("service", state="log-record-visible")
        worker = threading.Thread(target=crash)
        worker.start()
        worker.join(timeout=2)
        print(None)

    monkeypatch.setattr(app, "build_interceptor", lambda _logger: Mock(run=run))
    # Pytest collects thread crashes itself; use the hook the real service starts with.
    monkeypatch.setattr(threading, "excepthook", threading.__excepthook__)
    master, slave = os.openpty()
    original = sys.stdout, sys.stderr, threading.excepthook
    chunks: list[bytes] = []

    def drain() -> None:
        """Read the terminal until it closes so writers never block.

        Parameters: none; must not print, because stdout is the drained terminal.
        Returns: None.
        """
        while True:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                return
            if not chunk:
                return
            chunks.append(chunk)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    with os.fdopen(slave, "w", buffering=1) as terminal:
        monkeypatch.setattr(sys, "stdout", terminal)
        monkeypatch.setattr(sys, "stderr", terminal)
        app.main()
        restored = sys.stdout is terminal and sys.stderr is terminal and threading.excepthook is original[2]
        monkeypatch.setattr(sys, "stdout", original[0])
        monkeypatch.setattr(sys, "stderr", original[1])
    reader.join(timeout=5)
    assert not reader.is_alive()
    os.close(master)
    result = b"".join(chunks).decode(), restored
    print(result)
    return result


@pytest.mark.parametrize(("debug", "traces_shown"), [("", False), ("1", True)])
def test_service_drops_routine_traces_and_keeps_failures(monkeypatch, tmp_path, debug, traces_shown):
    """Show routine traces only in debug mode, and always show failures.

    Parameters: monkeypatch - pytest patcher; tmp_path - private log directory;
        debug - KBW_DEBUG value; traces_shown - whether traces must be visible.
    Returns: None.
    """
    print(f"{monkeypatch=} {tmp_path=} {debug=} {traces_shown=}")
    text, restored = _run_service(monkeypatch, tmp_path, debug)
    assert restored
    for visible in ("failure-visible", "log-record-visible", "worker-crash-visible"):
        assert visible in text
    for trace in ("routine-stdout-trace", "routine-stderr-trace"):
        assert (trace in text) is traces_shown
    print(None)


def test_failures_use_current_stdout_outside_the_service(capsys):
    """Keep failure output on stdout for command-line use.

    Parameters: capsys - captured output.
    Returns: None.
    """
    print(f"{capsys=}")
    from src.service_console import show_message

    capsys.readouterr()
    show_message("cli-failure")
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("cli-failure\n", "")
    print(None)
