"""Console output for the running service: show messages, drop routine traces.

Functions trace their parameters and results with ``print``. In the always-on
service that is megabytes per minute through tmux and its recorder, so the
service discards those traces and shows messages sent through ``show_message``.
"""

from __future__ import annotations

from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import sys
import threading
import traceback
from typing import Any, Iterator, TextIO

# Set while routine traces are dropped, so messages still have a console.
_message_stream: TextIO | None = None


class _DiscardedText(io.TextIOBase):
    """Text stream that drops everything without a system call."""

    def writable(self) -> bool:
        """Report that text is accepted.

        Parameters: self - sink; must not print, because print writes here.
        Returns: True.
        """
        return True

    def write(self, text: str) -> int:
        """Drop text.

        Parameters: self - sink, must not print; text - discarded text.
        Returns: number of characters accepted.
        """
        return len(text)


def show_message(*parts: object) -> None:
    """Print a message that must stay visible in the running service.

    Parameters: parts - message values, joined like ``print``; the message is the only output.
    Returns: None.
    """
    if _message_stream is None:
        print(*parts)
    else:
        print(*parts, file=_message_stream, flush=True)


def _show_thread_crash(args: Any) -> None:
    """Show an uncaught worker exception while traces are dropped.

    Parameters: args - ``threading.excepthook`` arguments.
    Returns: None.
    """
    print(f"exc_type={args.exc_type}")
    if args.exc_type is not SystemExit:
        name = args.thread.name if args.thread else "unknown"
        details = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        show_message(f"Exception in thread {name}:\n{details.rstrip()}")
    print(None)


@contextmanager
def drop_routine_traces() -> Iterator[None]:
    """Discard stdout and stderr traces while messages and crashes stay visible.

    Parameters: none.
    Returns: context restoring the streams and thread crash hook on exit.
    """
    global _message_stream
    print("parameters=none")
    previous, hook = _message_stream, threading.excepthook
    _message_stream = previous or sys.stdout
    threading.excepthook = _show_thread_crash
    sink = _DiscardedText()
    try:
        with redirect_stdout(sink), redirect_stderr(sink):
            yield
    finally:
        threading.excepthook = hook
        _message_stream = previous
    print(None)
