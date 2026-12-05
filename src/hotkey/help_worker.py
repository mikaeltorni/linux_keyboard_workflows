"""Run potentially verbose help-page formatting outside the input process."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from collections.abc import Callable
from queue import Queue


def _render_in_child(request: dict) -> dict:
    """Render one Notes or terminal help request in the child process.

    Parameters: request - page, row budget, search state and catalog selection.
    Returns: rendered page text and page count.
    """
    print(f"request={request}")
    from . import notes_help
    from .notes_help import (
        help_page_count,
        render_help_page,
        render_terminal_help_page,
        terminal_help_page_count,
    )

    notes_help._HELP_CELL_WIDTH = 21
    rows = request["rows"]
    page = request["page"]
    if request["terminal"]:
        result = {
            "text": render_terminal_help_page(page, rows),
            "pages": terminal_help_page_count(rows),
        }
    else:
        query = request["query"]
        active = request["active"]
        result = {
            "text": render_help_page(page, rows, query, active),
            "pages": help_page_count(rows, query, active),
        }
    print(result)
    return result


def _run_help_render(request: dict, results: Queue, wakeup: Callable[[], None]) -> None:
    """Collect one child-process render and signal the waiting controller.

    Parameters: request - help render settings; results - result queue; wakeup - completion notifier.
    Returns: None.
    """
    print(f"request={request}, results={results}, wakeup={wakeup}")
    try:
        child = subprocess.run(
            [sys.executable, "-m", "src.hotkey.help_worker", "--child"],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        if child.returncode:
            result = {"error": f"help renderer exited {child.returncode}"}
        else:
            result = json.loads(child.stdout.splitlines()[-1])
            if (not isinstance(result, dict) or not isinstance(result.get("text"), str)
                    or not isinstance(result.get("pages"), int) or result["pages"] < 1):
                raise ValueError("invalid help renderer response")
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError) as error:
        result = {"error": str(error)}
    results.put(result)
    wakeup()
    print(None)


def start_help_render(request: dict, results: Queue, wakeup: Callable[[], None]) -> threading.Thread:
    """Start rendering on a daemon worker without waiting on the input loop.

    Parameters: request - help render settings; results - result queue; wakeup - completion notifier.
    Returns: the started worker thread.
    """
    worker = threading.Thread(target=_run_help_render, args=(request, results, wakeup), name="notes-help-render", daemon=True)
    worker.start()
    return worker


class AsyncHelpView:
    """Coalesce help requests and prevent late renders from repainting a closed view."""

    def __init__(self, overlay) -> None:
        """Initialize a view using the overlay's nonblocking update surface.

        Parameters: self - new view; overlay - target overlay controller.
        Returns: None.
        """
        self._overlay = overlay
        self._lock = threading.Lock()
        self._generation = 0
        self._running = False
        self._pending = None
        self.pages = 0
        self.page = 0
        self._layout = None

    def request(self, request: dict) -> None:
        """Schedule the latest page while coalescing any pending render.

        Parameters: self - help view; request - page and filter settings.
        Returns: None.
        """
        with self._lock:
            self._generation += 1
            item = (self._generation, dict(request))
            layout = (request["rows"], request["query"], request["active"], request["terminal"])
            if layout != self._layout:
                self.pages = 0
                self._layout = layout
            if self._running:
                self._pending = item
                item = None
            else:
                self._running = True
        if item is not None:
            self._start(item)

    def close(self) -> None:
        """Invalidate current and pending renders before closing the overlay.

        Parameters: self - help view.
        Returns: None.
        """
        with self._lock:
            self._generation += 1
            self._pending = None

    def _start(self, item: tuple) -> None:
        """Launch one request and connect its result to the view.

        Parameters: self - help view; item - generation and render request.
        Returns: None.
        """
        from functools import partial

        generation, request = item
        results = Queue()
        start_help_render(request, results, partial(self._complete, generation, request["page"], results))

    def _complete(self, generation: int, page: int, results: Queue) -> None:
        """Apply a current result and start the newest waiting request.

        Parameters: self - help view; generation - completed request generation; page - requested page; results - result queue.
        Returns: None.
        """
        result = results.get_nowait()
        with self._lock:
            if generation == self._generation:
                if "error" in result:
                    self._overlay.update("Could not load hotkey help. Close and retry.")
                else:
                    self.pages = result["pages"]
                    self.page = max(0, min(page, self.pages - 1))
                    self._overlay.update(result["text"])
            item = self._pending
            self._pending = None
            self._running = item is not None
        if item is not None:
            self._start(item)


if __name__ == "__main__" and sys.argv[1:] == ["--child"]:
    print(json.dumps(_render_in_child(json.load(sys.stdin))))
