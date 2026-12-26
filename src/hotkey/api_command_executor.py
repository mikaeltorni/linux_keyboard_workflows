"""Execute the Sac API command: generate shell commands and paste them.

The component is intentionally input-safe: it never blocks the § hotkey
interceptor's single evdev event loop. When a command is submitted, the
OpenRouter call runs on a worker thread; the result is stashed and the
interceptor is woken so the *hotkey thread* performs the uinput paste and the
toast. All synthetic keystrokes therefore happen on the loop thread (matching
type_command / paste_command), and a slow network call can never freeze
keyboard or pointer input.

Components:
    - ApiCommandExecutor: Owns the pending request/result and the paste logic.

Usage example:
    executor = ApiCommandExecutor(emitter=emitter, overlay=overlay, logger=logger)
    executor.submit("list the ten largest files here")
    # ... later, on the hotkey thread, with the live uinput device:
    executor.drain(ui)
"""

from __future__ import annotations

import sys
import threading
from typing import Callable

from evdev import UInput

from .. import native
from ..base_component import BaseComponent
from ..hotkey_binding import HotkeyBinding
from ..keystroke_emitter import KeystrokeEmitter
from ..openrouter_client import OpenRouterClient
from ..overlay.css_color import css_rgba
from ..overlay.overlay_protocol import OverlayController

# Darkened green so white toast text stays readable. Mirrors the darkened
# corners used elsewhere (IN_PROGRESS_RGB) rather than a bright fill that would
# wash out light text. See AGENTS.md overlay-color readability guidance.
RESULT_RGB = (22, 138, 90)
ERROR_RGB = (150, 82, 12)


def join_commands_for_paste(commands: list[str]) -> str:
    """Join shell commands for uinput paste with a typeable separator.
    Parameters: commands - private shell command strings.
    Returns: commands separated by `` && ``, or an empty string for no commands.
    """
    print(f"commands=<private> count={len(commands)}", file=sys.stderr)
    result = native.call("join_commands_for_paste", quiet=True, commands=commands)
    print(f"result=<private> chars={len(result)}", file=sys.stderr)
    return result


class ApiCommandExecutor(BaseComponent):
    """Generate commands via OpenRouter and paste them into the focused window."""

    def __init__(
        self,
        emitter: KeystrokeEmitter,
        overlay: OverlayController,
        logger=None,
        *,
        client: OpenRouterClient | None = None,
        key_delay_seconds: float = 0.004,
        overlay_set_status: Callable[[str], None] | None = None,
        overlay_finish: Callable[[], None] | None = None,
    ):
        """Initialize the executor.

        Args:
            emitter: Keystroke emitter used to paste the generated commands.
            overlay: Overlay controller used for status/result toasts.
            logger: Debug logger instance used for entry logs.
            client: Injectable OpenRouter client (tests provide a stub).
            key_delay_seconds: Per-character delay used when pasting commands.
            overlay_set_status: Hotkey-thread callback updating the green overlay
                status line below the submitted prompt.
            overlay_finish: Hotkey-thread callback that closes the green overlay
                after paste or error.
        """
        super().__init__(logger)
        self.emitter = emitter
        self.overlay = overlay
        self._client = client or OpenRouterClient(logger=self.logger)
        self._key_delay_seconds = key_delay_seconds
        self._overlay_set_status = overlay_set_status
        self._overlay_finish = overlay_finish
        self._lock = threading.Lock()
        self._pending: str | None = None  # prompt awaiting an LLM response
        self._result: str | None = None  # generated command(s), ready to paste
        self._error: str | None = None  # human-readable failure detail
        self._wakeup: Callable[[], None] | None = None
        self.log_entry("api_command_executor.py_ApiCommandExecutor.__init__")

    def set_overlay_hooks(
        self,
        overlay_set_status: Callable[[str], None] | None,
        overlay_finish: Callable[[], None] | None,
    ) -> None:
        """Register overlay lifecycle hooks after the sequence tracker exists."""
        self._overlay_set_status = overlay_set_status
        self._overlay_finish = overlay_finish

    def set_wakeup(self, wakeup: Callable[[], None] | None) -> None:
        """Register the interceptor's event-loop wakeup.

        Calling it after a worker thread finishes the network call makes
        :meth:`drain` run on the hotkey thread, keeping all uinput writes (and
        therefore input forwarding) safe.
        """
        self._wakeup = wakeup

    def submit(self, prompt: str, binding: HotkeyBinding | None = None) -> None:
        """Start an asynchronous command generation for ``prompt``.

        Runs on the hotkey thread: validates the prompt, shows a "generating"
        toast, then launches a daemon worker that performs the (possibly slow)
        OpenRouter call. The result is applied later via :meth:`drain`, which
        the interceptor invokes on the hotkey thread after the worker wakes it.

        Args:
            prompt: Free-form natural-language description of the task.
            binding: The matched ``api_command`` binding (kept for parity with
                command_overlay call sites; unused for the payload today).
        """
        normalized = " ".join((prompt or "").split())
        self.log_entry("api_command_executor.py_submit", prompt=normalized)
        if not normalized:
            self.overlay.present_corner_toast(
                "§ac: empty prompt", corner="top-center", color=css_rgba(ERROR_RGB),
            )
            return
        with self._lock:
            self._pending = normalized
            self._result = None
            self._error = None
        self.overlay.present_corner_toast(
            "§ac: generating…", corner="top-center", color=css_rgba(RESULT_RGB),
        )

        def _run() -> None:
            result = self._client.generate_commands(normalized)
            with self._lock:
                self._pending = None
                if result.status == "ok":
                    self._result = join_commands_for_paste(result.commands)
                    self._error = None
                    self.log_entry(
                        "api_command_executor.py_generation_complete",
                        status=result.status,
                        commands=len(result.commands),
                    )
                else:
                    self._result = None
                    self._error = self._describe_error(result)
                    self.log_entry(
                        "api_command_executor.py_generation_complete",
                        status=result.status,
                        error=self._error,
                    )
            if self._wakeup is not None:
                self._wakeup()

        threading.Thread(
            target=_run, name="phrase-automation-api-command", daemon=True
        ).start()

    @staticmethod
    def _describe_error(result) -> str:
        """Return a user-facing toast body for a failed generation."""
        status = result.status
        if status == "no_key":
            return "§ac: no OPENROUTER_API_KEY"
        if status == "rate_limited":
            return "§ac: rate limited"
        if status == "out_of_credits":
            return "§ac: out of credits"
        if status == "empty":
            return "§ac: no commands generated"
        return f"§ac: error ({status})"

    def drain(self, ui: UInput) -> None:
        """Apply a finished generation on the hotkey thread.

        Called from the interceptor's event loop after the worker thread wakes
        it, with the live uinput device so the paste goes through evdev. Pastes
        the commands into the focused window (or shows an error toast) and
        resets pending state. No-ops when nothing is ready.

        Args:
            ui: The uinput device used to emit synthetic keystrokes.
        """
        with self._lock:
            result = self._result
            error = self._error
            self._result = None
            self._error = None
        if result is None and error is None:
            return
        if error is not None:
            if self._overlay_set_status is not None:
                self._overlay_set_status(error)
            self.overlay.present_corner_toast(
                error, corner="top-center", color=css_rgba(ERROR_RGB),
            )
            if self._overlay_finish is not None:
                self._overlay_finish()
            return
        self.log_entry("api_command_executor.py_drain", chars=len(result), pasted=result)
        if self._overlay_set_status is not None:
            self._overlay_set_status("§ac: pasted")
        self.emitter.type_text(
            ui, result, append_enter=False,
            key_delay_seconds=self._key_delay_seconds,
        )
        self.overlay.present_corner_toast(
            "§ac: pasted", corner="top-center", color=css_rgba(RESULT_RGB),
        )
        if self._overlay_finish is not None:
            self._overlay_finish()
