"""Non-blocking focused ACC launchers with native argv/history validation."""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Callable
from typing import Any

from .. import native
from ..debug_logger import get_logger

Center = tuple[int, int] | tuple[int, int, int, int] | None
HistoryReady = Callable[[str, list, str | None, Center], None]
CenterProvider = Callable[[], Center]
LOGGER = get_logger("focused_transfer_launcher", "focused_transfer_launcher.log")


def _scalar(value):
    """Project one value safely. Parameters: value - original JSON value. Returns: transport-safe value."""
    print(f"value={type(value).__name__}")
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            result = {"__kbw_surrogate_string__": True}
        else:
            result = value
    elif isinstance(value, (dict, list)):
        result = {"__kbw_non_string__": True}
    else:
        result = value
    print(f"result={type(result).__name__}")
    return result


def _validation_value(value):
    """Project history shapes. Parameters: value - prompts or turns. Returns: nonrecursive validation projection."""
    print(f"value={type(value).__name__}")
    if isinstance(value, list):
        result = [
            {key: _scalar(item.get(key)) for key in ("role", "text")}
            if isinstance(item, dict) else _scalar(item)
            for item in value
        ]
    else:
        result = _scalar(value)
    print(f"result={type(result).__name__}")
    return result


class FocusedWindowCommandLauncher:
    """Launch one title-scoped ACC command on daemon workers."""

    def __init__(self, *, title_provider: Callable[[], str | None] | None, action: str, worker_name: str,
                 title_ready: Callable[..., None] | None = None, title_unavailable: Callable[[], None] | None = None,
                 process_launcher: Callable[..., Any] = subprocess.Popen,
                 thread_factory: Callable[..., Any] = threading.Thread, logger: Any = LOGGER) -> None:
        """Store boundaries. Parameters: self - launcher; title_provider - focus probe; action - ACC action; worker_name - thread name; title_ready - ready callback; title_unavailable - missing-title callback; process_launcher - process injectable; thread_factory - thread injectable; logger - diagnostic logger. Returns: None."""
        print(f"self={object.__repr__(self)} title_provider={title_provider is not None} action={action!r} worker_name={worker_name!r} title_ready={title_ready is not None} title_unavailable={title_unavailable is not None} process_launcher={process_launcher.__class__.__name__} thread_factory={thread_factory.__class__.__name__} logger={logger.__class__.__name__}")
        self._title_provider = title_provider
        self._action = action
        self._worker_name = worker_name
        self._title_ready = title_ready
        self._title_unavailable = title_unavailable
        self._process_launcher = process_launcher
        self._thread_factory = thread_factory
        self._logger = logger or LOGGER
        print(None)

    def launch(self, *, session_id: str = "", title: str = "") -> None:
        """Schedule command dispatch without blocking input routing.

        Parameters: self - launcher; session_id - exact hovered ACC id, if supplied; title - optional hover label.
        Returns: None.
        """
        # Scheduling runs on the input thread. The worker owns I/O.
        thread = self._thread_factory(
            target=lambda: self._launch_worker(session_id, title),
            name=self._worker_name,
            daemon=True,
        )
        thread.start()
        self._logger.info("focused %s worker scheduled", self._action)

    def _launch_worker(self, session_id: str = "", title: str = "") -> None:
        """Resolve and dispatch. Parameters: self - launcher; session_id - hovered id; title - optional label. Returns: None."""
        print(f"self={object.__repr__(self)} session_id=<redacted chars={len(session_id)}> title=<redacted chars={len(title)}>")
        if session_id:
            if self._title_ready is not None:
                self._title_ready(title or session_id, session_id=session_id)
            else:
                self._dispatch_title(title, session_id=session_id)
        else:
            try:
                title = self._title_provider() if self._title_provider is not None else ""
            except Exception as error:
                self._logger.warning("focused %s title probe failed: %s", self._action, error)
                title = ""
            if not title and self._title_provider is not None:
                self._logger.info("focused %s skipped: no Kitty title", self._action)
                if self._title_unavailable is not None:
                    self._title_unavailable()
            elif self._title_ready is not None:
                self._title_ready(title)
                self._logger.info("focused %s title ready", self._action)
            else:
                self._dispatch_title(title)
        print(None)

    def confirm(self, title: str, *, session_id: str = "") -> None:
        """Schedule the already-selected ACC source after user confirmation.

        Parameters: self - launcher; title - console title; session_id - exact hovered id, if supplied.
        Returns: None.
        """
        # This runs on the input thread. The worker owns I/O.
        thread = self._thread_factory(
            target=lambda: self._dispatch_title(title, session_id=session_id),
            name=f"{self._worker_name}-confirmed",
            daemon=True,
        )
        thread.start()
        self._logger.info("focused %s confirmation dispatched", self._action)

    def _command(self, title: str, session_id: str) -> list[str]:
        """Build argv. Parameters: self - launcher; title - focused title; session_id - hovered id. Returns: ordered arguments."""
        print(f"self={object.__repr__(self)} title=<redacted chars={len(title)}> session_id=<redacted chars={len(session_id)}>")
        argv = native.call(
            "focused_launcher_argv", quiet=True,
            action=self._action, title=title, session_id=session_id,
        )
        print(f"argv=<redacted items={len(argv)}>")
        return argv

    def _dispatch_title(self, title: str, *, session_id: str = "") -> None:
        """Invoke ACC. Parameters: self - launcher; title - focused title; session_id - hovered id. Returns: None."""
        print(f"self={object.__repr__(self)} title=<redacted chars={len(title)}> session_id=<redacted chars={len(session_id)}>")
        try:
            self._process_launcher(
                self._command(title, session_id),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as error:
            self._logger.warning("focused %s ACC launch failed: %s", self._action, error)
        else:
            self._logger.info("focused %s ACC bridge launched", self._action)
        print(None)


class FocusedTransferLauncher(FocusedWindowCommandLauncher):
    """Launch ACC's focused-session transfer bridge."""

    def __init__(self, *, title_provider: Callable[[], str | None],
                 process_launcher: Callable[..., Any] = subprocess.Popen,
                 thread_factory: Callable[..., Any] = threading.Thread, logger: Any = LOGGER) -> None:
        """Configure transfer. Parameters: self - launcher; title_provider - focus probe; process_launcher - process injectable; thread_factory - thread injectable; logger - diagnostic logger. Returns: None."""
        print(f"self={object.__repr__(self)} title_provider={title_provider is not None} process_launcher={process_launcher.__class__.__name__} thread_factory={thread_factory.__class__.__name__} logger={logger.__class__.__name__}")
        super().__init__(title_provider=title_provider, action="transfer-window", worker_name="phrase-focused-transfer",
                         process_launcher=process_launcher, thread_factory=thread_factory, logger=logger)
        print(None)


class StoppedCodexBatchTransferLauncher(FocusedWindowCommandLauncher):
    """Open ACC's title-free F7 batch picker."""

    def __init__(self, *, process_launcher: Callable[..., Any] = subprocess.Popen,
                 thread_factory: Callable[..., Any] = threading.Thread, logger: Any = LOGGER) -> None:
        """Configure batch transfer. Parameters: self - launcher; process_launcher - process injectable; thread_factory - thread injectable; logger - diagnostic logger. Returns: None."""
        print(f"self={object.__repr__(self)} process_launcher={process_launcher.__class__.__name__} thread_factory={thread_factory.__class__.__name__} logger={logger.__class__.__name__}")
        super().__init__(title_provider=None, action="transfer-stopped", worker_name="phrase-stopped-codex-batch-transfer",
                         process_launcher=process_launcher, thread_factory=thread_factory, logger=logger)
        print(None)


class FocusedPromptCopyLauncher(FocusedWindowCommandLauncher):
    """Resolve a title before confirmed prompt copy."""

    def __init__(self, *, title_provider: Callable[[], str | None], title_ready: Callable[..., None],
                 process_launcher: Callable[..., Any] = subprocess.Popen,
                 thread_factory: Callable[..., Any] = threading.Thread, logger: Any = LOGGER) -> None:
        """Configure copy. Parameters: self - launcher; title_provider - focus probe; title_ready - confirmation callback; process_launcher - process injectable; thread_factory - thread injectable; logger - diagnostic logger. Returns: None."""
        print(f"self={object.__repr__(self)} title_provider={title_provider is not None} title_ready={title_ready is not None} process_launcher={process_launcher.__class__.__name__} thread_factory={thread_factory.__class__.__name__} logger={logger.__class__.__name__}")
        super().__init__(title_provider=title_provider, action="copy-window", worker_name="phrase-focused-prompt-copy",
                         title_ready=title_ready, process_launcher=process_launcher,
                         thread_factory=thread_factory, logger=logger)
        print(None)


class FocusedPromptHistoryLauncher(FocusedWindowCommandLauncher):
    """Fetch focused ACC history for Phrase's overlay."""

    def __init__(self, *, title_provider: Callable[[], str | None], history_ready: HistoryReady,
                 center_provider: CenterProvider | None = None,
                 process_runner: Callable[..., Any] = subprocess.run,
                 thread_factory: Callable[..., Any] = threading.Thread, logger: Any = LOGGER) -> None:
        """Configure history. Parameters: self - launcher; title_provider - focus probe; history_ready - result callback; center_provider - geometry probe; process_runner - process injectable; thread_factory - thread injectable; logger - diagnostic logger. Returns: None."""
        print(f"self={object.__repr__(self)} title_provider={title_provider is not None} history_ready={history_ready is not None} center_provider={center_provider is not None} process_runner={process_runner.__class__.__name__} thread_factory={thread_factory.__class__.__name__} logger={logger.__class__.__name__}")
        super().__init__(title_provider=title_provider, action="prompt-history", worker_name="phrase-focused-prompt-history",
                         title_unavailable=lambda: history_ready("Prompt history", [], "Focus an ACC agent console to view its prompts.", None),
                         thread_factory=thread_factory, logger=logger)
        self._history_ready, self._center_provider, self._process_runner = history_ready, center_provider, process_runner
        print(None)

    def _dispatch_title(self, title: str, *, session_id: str = "") -> None:
        """Query history. Parameters: self - launcher; title - focused title; session_id - hovered id. Returns: None."""
        print(f"self={object.__repr__(self)} title=<redacted chars={len(title)}> session_id=<redacted chars={len(session_id)}>")
        try:
            center = self._center_provider() if self._center_provider is not None and not session_id else None
        except Exception as error:
            self._logger.warning("focused prompt-history center probe failed: %s", error)
            center = None
        try:
            result = self._process_runner(
                [*self._command(title, session_id), "--json"],
                capture_output=True, text=True, timeout=10, check=False,
            )
            if result.returncode != 0:
                raise ValueError("no matching ACC session")
            data = json.loads(result.stdout)
            prompts = data.get("prompts") if isinstance(data, dict) else None
            turns = data.get("turns", prompts) if isinstance(data, dict) else None
            native.call(
                "focused_prompt_history_validate", quiet=True,
                prompts=_validation_value(prompts), turns=_validation_value(turns),
            )
            heading = str(data.get("title") or "Prompt history") if isinstance(data, dict) else "Prompt history"
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            self._logger.warning("focused prompt-history query failed: %s", error)
            self._history_ready("Prompt history", [], "Prompt history unavailable for this console.", center)
            print(None)
            return
        self._logger.info("focused prompt-history loaded count=%d", len(turns))
        self._history_ready(heading, turns, None, center)
        print(None)
