"""Asynchronous API-command generation with native state and Python effects.

OpenRouter runs on daemon workers; drain performs emitter/uinput and overlay
callbacks on its calling thread. The native owner returns actions without
calling back into Python.
"""

from __future__ import annotations

import sys
import threading
from typing import Callable
import weakref

from evdev import UInput

from .. import native
from ..base_component import BaseComponent
from ..hotkey_binding import HotkeyBinding
from ..keystroke_emitter import KeystrokeEmitter
from ..openrouter_client import OpenRouterClient
from ..overlay.css_color import css_rgba
from ..overlay.overlay_protocol import OverlayController

# Darkened backgrounds keep white toast text readable.
RESULT_RGB = (22, 138, 90)
ERROR_RGB = (150, 82, 12)


def _call(operation, **arguments):
    """Call the focused native owner. Parameters: operation - transition name; arguments - safe typed fields. Returns: decoded native action."""
    print(f"operation={operation} arguments={sorted(arguments)}", file=sys.stderr)
    result = native.call("api_command_executor", quiet=True, operation=operation, **arguments)
    print(f"result={type(result).__name__}", file=sys.stderr)
    return result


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
    """Generate commands on workers and paste outcomes on the drain thread."""

    def __init__(self, emitter: KeystrokeEmitter, overlay: OverlayController, logger=None, *,
                 client: OpenRouterClient | None = None, key_delay_seconds: float = 0.004,
                 overlay_set_status: Callable[[str], None] | None = None,
                 overlay_finish: Callable[[], None] | None = None):
        """Store injectable boundaries. Parameters: self - executor; emitter - text emitter; overlay - toast provider; logger - debug logger; client - generation provider; key_delay_seconds - typing delay; overlay_set_status - status hook; overlay_finish - finish hook. Returns: None."""
        print(f"self={object.__repr__(self)} emitter={type(emitter).__name__} overlay={type(overlay).__name__} logger={type(logger).__name__} client={client is not None} key_delay_seconds={key_delay_seconds} overlay_set_status={overlay_set_status is not None} overlay_finish={overlay_finish is not None}", file=sys.stderr)
        super().__init__(logger)
        self.emitter, self.overlay = emitter, overlay
        self._client = client or OpenRouterClient(logger=self.logger)
        self._key_delay_seconds = key_delay_seconds
        self._overlay_set_status, self._overlay_finish = overlay_set_status, overlay_finish
        self._lock = threading.Lock()
        self._error = self._wakeup = None
        self._handle = _call("new")
        weakref.finalize(self, native.call, "api_command_executor", operation="free", quiet=True, handle=self._handle)
        self.log_entry("api_command_executor.py_ApiCommandExecutor.__init__")
        print(None, file=sys.stderr)

    def set_overlay_hooks(self, overlay_set_status: Callable[[str], None] | None,
                          overlay_finish: Callable[[], None] | None) -> None:
        """Register overlay hooks. Parameters: self - executor; overlay_set_status - status hook; overlay_finish - finish hook. Returns: None."""
        print(f"self={object.__repr__(self)} overlay_set_status={overlay_set_status is not None} overlay_finish={overlay_finish is not None}", file=sys.stderr)
        self._overlay_set_status, self._overlay_finish = overlay_set_status, overlay_finish
        print(None, file=sys.stderr)

    def set_wakeup(self, wakeup: Callable[[], None] | None) -> None:
        """Register event-loop wakeup. Parameters: self - executor; wakeup - interceptor callback. Returns: None."""
        print(f"self={object.__repr__(self)} wakeup={wakeup is not None}", file=sys.stderr)
        self._wakeup = wakeup
        print(None, file=sys.stderr)

    def submit(self, prompt: str, binding: HotkeyBinding | None = None) -> None:
        """Start asynchronous generation. Parameters: self - executor; prompt - private request; binding - unused matched binding. Returns: None."""
        print(f"self={object.__repr__(self)} prompt=<private type={type(prompt).__name__}> binding={binding is not None}", file=sys.stderr)
        source = prompt or ""
        points = _call("normalize", points=[ord(character) for character in source]) if type(source) is str else [ord(character) for character in " ".join(source.split())]
        normalized = "".join(chr(point) for point in points)
        self.log_entry("api_command_executor.py_submit", prompt="<private>")
        if not normalized:
            self.overlay.present_corner_toast(
                "§ac: empty prompt", corner="top-center", color=css_rgba(ERROR_RGB),
            )
            print(None, file=sys.stderr)
            return
        with self._lock:
            self._error = _call("submit", handle=self._handle, points=points)
        self.overlay.present_corner_toast(
            "§ac: generating…", corner="top-center", color=css_rgba(RESULT_RGB),
        )

        def _run() -> None:
            """Commit one worker outcome. Parameters: none. Returns: None."""
            print("parameters=none", file=sys.stderr)
            result = self._client.generate_commands(normalized)
            with self._lock:
                _call("begin", handle=self._handle)
                if result.status == "ok":
                    self._error = _call("complete_ok", handle=self._handle, result=join_commands_for_paste(result.commands))
                    self.log_entry("api_command_executor.py_generation_complete", status=result.status, commands=len(result.commands))
                else:
                    _call("clear_result", handle=self._handle)
                    self._error = self._describe_error(result)
                    _call("complete_error", handle=self._handle)
                    self.log_entry("api_command_executor.py_generation_complete", status=result.status, error=self._error)
            if self._wakeup is not None:
                self._wakeup()
            print(None, file=sys.stderr)

        threading.Thread(target=_run, name="phrase-automation-api-command", daemon=True).start()
        print(None, file=sys.stderr)

    @staticmethod
    def _describe_error(result) -> str:
        """Format one failure. Parameters: result - client result with status. Returns: exact user-facing error text."""
        print(f"result={type(result).__name__} status=<private>", file=sys.stderr)
        status = result.status
        if type(status) is str:
            error = "".join(chr(point) for point in _call("describe_error", points=[ord(character) for character in status]))
        else:
            error = ("§ac: no OPENROUTER_API_KEY" if status == "no_key" else
                     "§ac: rate limited" if status == "rate_limited" else
                     "§ac: out of credits" if status == "out_of_credits" else
                     "§ac: no commands generated" if status == "empty" else
                     f"§ac: error ({status})")
        print(f"error=<private chars={len(error)}>", file=sys.stderr)
        return error

    def drain(self, ui: UInput) -> None:
        """Apply one completed outcome. Parameters: self - executor; ui - live uinput device. Returns: None."""
        print(f"self={object.__repr__(self)} ui={type(ui).__name__}", file=sys.stderr)
        with self._lock:
            action, error = _call("drain", handle=self._handle), self._error
            self._error = None
        if action["kind"] == "none":
            print(action, file=sys.stderr)
            return
        text = action.get("text", error)
        if action["kind"] == "error":
            if self._overlay_set_status is not None:
                self._overlay_set_status(text)
            self.overlay.present_corner_toast(
                text, corner="top-center", color=css_rgba(ERROR_RGB),
            )
            if self._overlay_finish is not None:
                self._overlay_finish()
            print(None, file=sys.stderr)
            return
        self.log_entry("api_command_executor.py_drain", chars=len(text), pasted="<private>")
        if self._overlay_set_status is not None:
            self._overlay_set_status("§ac: pasted")
        self.emitter.type_text(
            ui, text, append_enter=False, key_delay_seconds=self._key_delay_seconds,
        )
        self.overlay.present_corner_toast(
            "§ac: pasted", corner="top-center", color=css_rgba(RESULT_RGB),
        )
        if self._overlay_finish is not None:
            self._overlay_finish()
        print(None, file=sys.stderr)
