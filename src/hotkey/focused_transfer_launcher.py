"""Non-blocking bridges from global hotkeys to ACC focused-window actions.

Transfer, prompt-copy, and prompt-history actions share the same worker dispatch
path. Focused actions probe a title; the STOPPED batch action needs no title.
Prompt history reads ACC's JSON response for Phrase's floating overlay; prompt
copy adds an Enter-confirmation callback.

``FocusedTransferLauncher`` keeps both the X11 focus probe and process spawn
off the exclusively grabbed evdev thread. The worker passes the title as one
argv value to Agent Command Center, which validates that it belongs to a
registered session before opening the shared receiving-agent menu.
"""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Callable
from typing import Any

from ..debug_logger import get_logger

LOGGER = get_logger("focused_transfer_launcher", "focused_transfer_launcher.log")


class FocusedWindowCommandLauncher:
    """Launch one title-scoped ACC command on daemon workers."""

    def __init__(
        self,
        *,
        title_provider: Callable[[], str | None] | None,
        action: str,
        worker_name: str,
        title_ready: Callable[..., None] | None = None,
        title_unavailable: Callable[[], None] | None = None,
        process_launcher: Callable[..., Any] = subprocess.Popen,
        thread_factory: Callable[..., Any] = threading.Thread,
        logger: Any = LOGGER,
    ) -> None:
        """Store injected focus, dispatch, process, and logging boundaries."""
        self._title_provider = title_provider
        self._action = action
        self._worker_name = worker_name
        self._title_ready = title_ready
        self._title_unavailable = title_unavailable
        self._process_launcher = process_launcher
        self._thread_factory = thread_factory
        self._logger = logger or LOGGER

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
        """Dispatch a session id or resolve the focused Kitty title.

        Parameters: self - launcher; session_id - exact hovered ACC id or empty; title - optional hover label.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} session_id={session_id} title={title}")
        if session_id:
            if self._title_ready is not None:
                self._title_ready(title or session_id, session_id=session_id)
            else:
                self._dispatch_title(title, session_id=session_id)
        else:
            try:
                title = self._title_provider() if self._title_provider is not None else ""
            except Exception as error:  # pragma: no cover - defensive X11 boundary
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
        """Build the existing ACC command with the selected source.

        Parameters: self - launcher; title - fallback exact focused title; session_id - hovered ACC id.
        Returns: command arguments.
        """
        print(f"self={object.__repr__(self)} title={title} session_id={session_id}")
        argv = ["agent-command-center", self._action]
        if session_id:
            argv.extend(["--session-id", session_id])
        elif title:
            argv.extend(["--title", title])
        print(argv)
        return argv

    def _dispatch_title(self, title: str, *, session_id: str = "") -> None:
        """Invoke ACC with the selected source as one argv value.

        Parameters: self - launcher; title - focused console title; session_id - optional hovered ACC id.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} title={title} session_id={session_id}")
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
    """Launch ACC's focused-session transfer bridge on a daemon worker."""

    def __init__(
        self,
        *,
        title_provider: Callable[[], str | None],
        process_launcher: Callable[..., Any] = subprocess.Popen,
        thread_factory: Callable[..., Any] = threading.Thread,
        logger: Any = LOGGER,
    ) -> None:
        """Configure the shared launcher for the existing transfer action."""
        super().__init__(
            title_provider=title_provider,
            action="transfer-window",
            worker_name="phrase-focused-transfer",
            process_launcher=process_launcher,
            thread_factory=thread_factory,
            logger=logger,
        )


class StoppedCodexBatchTransferLauncher(FocusedWindowCommandLauncher):
    """Open ACC's F7 batch picker without blocking the evdev loop."""

    def __init__(
        self,
        *,
        process_launcher: Callable[..., Any] = subprocess.Popen,
        thread_factory: Callable[..., Any] = threading.Thread,
        logger: Any = LOGGER,
    ) -> None:
        """Reuse the existing daemon worker for the title-free ACC command."""
        super().__init__(
            title_provider=None,
            action="transfer-stopped",
            worker_name="phrase-stopped-codex-batch-transfer",
            process_launcher=process_launcher,
            thread_factory=thread_factory,
            logger=logger,
        )


class FocusedPromptCopyLauncher(FocusedWindowCommandLauncher):
    """Resolve a focused title, then copy its ACC prompt after confirmation."""

    def __init__(
        self,
        *,
        title_provider: Callable[[], str | None],
        title_ready: Callable[..., None],
        process_launcher: Callable[..., Any] = subprocess.Popen,
        thread_factory: Callable[..., Any] = threading.Thread,
        logger: Any = LOGGER,
    ) -> None:
        """Configure the shared launcher for the non-destructive copy action."""
        super().__init__(
            title_provider=title_provider,
            action="copy-window",
            worker_name="phrase-focused-prompt-copy",
            title_ready=title_ready,
            process_launcher=process_launcher,
            thread_factory=thread_factory,
            logger=logger,
        )


class FocusedPromptHistoryLauncher(FocusedWindowCommandLauncher):
    """Fetch focused ACC history on a worker for Phrase's own overlay."""

    def __init__(
        self,
        *,
        title_provider: Callable[[], str | None],
        history_ready: Callable[[str, list, str | None, tuple[int, int] | tuple[int, int, int, int] | None], None],
        center_provider: Callable[[], tuple[int, int] | tuple[int, int, int, int] | None] | None = None,
        process_runner: Callable[..., Any] = subprocess.run,
        thread_factory: Callable[..., Any] = threading.Thread,
        logger: Any = LOGGER,
    ) -> None:
        """Configure the shared title worker and a machine-readable ACC query.

        Parameters: self - instance receiving the operation;
        title_provider - focused console title provider;
        history_ready - callback receiving heading, turns, error and focused geometry;
        center_provider - worker-side probe returning center with optional window dimensions;
        process_runner - subprocess runner for the ACC history JSON query;
        thread_factory - background worker thread factory;
        logger - diagnostic logger
        Returns: None.
        """
        print(f"self={object.__repr__(self)} title_provider={title_provider} history_ready={history_ready} center_provider={center_provider} process_runner={process_runner} thread_factory={thread_factory} logger={logger}")
        super().__init__(
            title_provider=title_provider,
            action="prompt-history",
            worker_name="phrase-focused-prompt-history",
            title_unavailable=lambda: history_ready(
                "Prompt history", [], "Focus an ACC agent console to view its prompts.", None
            ),
            thread_factory=thread_factory,
            logger=logger,
        )
        self._history_ready = history_ready
        self._center_provider = center_provider
        self._process_runner = process_runner
        print(None)

    def _dispatch_title(self, title: str, *, session_id: str = "") -> None:
        """Query the selected ACC history and pass its turns to the overlay.

        Parameters: self - launcher; title - focused console title; session_id - optional hovered ACC id.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} title={title} session_id={session_id}")
        try:
            center = self._center_provider() if self._center_provider is not None and not session_id else None
        except Exception as error:  # pragma: no cover - defensive X11 boundary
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
            if not isinstance(prompts, list) or not all(isinstance(p, str) for p in prompts):
                raise ValueError("invalid prompt-history response")
            turns = data.get("turns", prompts)
            if not isinstance(turns, list) or not all(
                isinstance(turn, str) or (
                    isinstance(turn, dict) and turn.get("role") in {"user", "agent", "work"}
                    and isinstance(turn.get("text"), str)
                ) for turn in turns
            ):
                raise ValueError("invalid conversation response")
            heading = str(data.get("title") or "Prompt history")
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            self._logger.warning("focused prompt-history query failed: %s", error)
            self._history_ready("Prompt history", [], "Prompt history unavailable for this console.", center)
            print(None)
            return
        self._logger.info("focused prompt-history loaded count=%d", len(turns))
        self._history_ready(heading, turns, None, center)
        print(None)
