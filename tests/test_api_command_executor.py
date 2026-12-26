"""Tests for the §ac API-command executor (off-thread generation + safe paste)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from evdev import UInput

from src.hotkey.api_command_executor import ApiCommandExecutor, join_commands_for_paste
from src.keyboard.translator import KeyTranslator
from src.keystroke_emitter import KeystrokeEmitter
from src.openrouter_client import CommandResult, STATUS_OK, STATUS_NO_KEY


class _StubClient:
    """Injectable OpenRouter client recording generate_commands calls.

    When ``gate`` is supplied, generate_commands blocks until the gate is set,
    so tests can deterministically observe the no-op-before-completion state.
    ``done`` is set right before the result is returned.
    """

    def __init__(self, result: CommandResult, done=None, gate=None):
        self.result = result
        self.calls: list[str] = []
        self._done = done
        self._gate = gate

    def generate_commands(self, prompt: str, *, use_cache: bool = True) -> CommandResult:
        self.calls.append(prompt)
        if self._gate is not None:
            self._gate.wait(timeout=5.0)
        if self._done is not None:
            self._done.set()
        return self.result


def _wait(done, timeout=2.0):
    import time
    deadline = time.time() + timeout
    while not done.is_set() and time.time() < deadline:
        time.sleep(0.005)


def _chars_typeable_by_emitter(translator: KeyTranslator, text: str) -> str:
    """Return the substring KeystrokeEmitter.type_text would actually emit."""
    return "".join(char for char in text if translator.char_to_keycode(char))


def _make_executor(client, overlay=None):
    emitter = MagicMock()
    overlay = overlay or MagicMock()
    executor = ApiCommandExecutor(
        emitter=emitter,
        overlay=overlay,
        logger=MagicMock(),
        client=client,
        key_delay_seconds=0,
    )
    return executor, emitter, overlay


def test_submit_runs_off_thread_and_drain_types_commands():
    """The network call runs on a worker thread; drain types on the hotkey thread."""
    import time
    import threading
    gate = threading.Event()
    done = threading.Event()
    client = _StubClient(CommandResult(STATUS_OK, ["ls -la", "pwd"]), done=done, gate=gate)
    executor, emitter, overlay = _make_executor(client)

    executor.submit("list the biggest files")

    # The worker is gated, so submit returns immediately and nothing is typed
    # yet. Drain before the generation completes is a guaranteed no-op.
    ui = MagicMock(spec=UInput)
    executor.drain(ui)
    emitter.type_text.assert_not_called()
    # Give the worker a moment to reach the gate (proves it did not complete).
    time.sleep(0.05)
    executor.drain(ui)
    emitter.type_text.assert_not_called()

    # Release the gate, let the worker finish, then drain types the result on
    # the hotkey thread (this very call), never touching the network here.
    gate.set()
    _wait(done)
    assert client.calls == ["list the biggest files"]
    executor.drain(ui)
    emitter.type_text.assert_called_once()
    typed_text = emitter.type_text.call_args.args[1]
    assert typed_text == "ls -la && pwd"
    assert emitter.type_text.call_args.kwargs["append_enter"] is False


def test_multi_command_paste_join_is_fully_typeable():
    """Newline joins concatenate when typed; `` && `` survives the real emitter."""
    translator = KeyTranslator()
    commands = ["ls -la", "pwd"]
    newline_join = "\n".join(commands)
    assert _chars_typeable_by_emitter(translator, newline_join) == "ls -lapwd"

    joined = join_commands_for_paste(commands)
    assert joined == "ls -la && pwd"
    assert _chars_typeable_by_emitter(translator, joined) == joined


def test_drain_uses_real_emitter_for_multi_command_paste():
    """Drain must paste through KeystrokeEmitter so every separator is emitted."""
    import threading

    done = threading.Event()
    client = _StubClient(CommandResult(STATUS_OK, ["ls -la", "pwd"]), done=done)
    translator = KeyTranslator()
    emitter = KeystrokeEmitter(translator=translator, key_delay_seconds=0)
    captured: list[str] = []
    base_type_text = emitter.type_text

    def recording_type_text(ui, text, append_enter=False, key_delay_seconds=None):
        captured.append(text)
        return base_type_text(
            ui, text, append_enter=append_enter, key_delay_seconds=key_delay_seconds
        )

    emitter.type_text = recording_type_text
    overlay = MagicMock()
    executor = ApiCommandExecutor(
        emitter=emitter,
        overlay=overlay,
        logger=MagicMock(),
        client=client,
        key_delay_seconds=0,
    )
    executor.submit("list files then show cwd")
    _wait(done)
    ui = MagicMock()
    executor.drain(ui)
    assert captured == ["ls -la && pwd"]
    assert _chars_typeable_by_emitter(translator, captured[0]) == captured[0]
    assert ui.write.call_count > 0


def test_submit_spawns_a_daemon_worker_thread():
    """submit must not perform the network call on the calling (hotkey) thread."""
    client = _StubClient(CommandResult(STATUS_OK, ["echo hi"]))
    executor, emitter, overlay = _make_executor(client)

    import time
    main_thread = __import__("threading").current_thread().ident
    seen: dict[int, bool] = {}

    real_generate = client.generate_commands

    def tracing(prompt, *, use_cache=True):
        seen[__import__("threading").current_thread().ident] = True
        return real_generate(prompt, use_cache=use_cache)

    client.generate_commands = tracing
    executor.submit("anything")
    deadline = time.time() + 2.0
    while not seen and time.time() < deadline:
        time.sleep(0.005)
    assert main_thread not in seen, "generate_commands ran on the caller thread"
    executor.drain(MagicMock(spec=UInput))


def test_no_key_shows_error_toast_without_typing():
    """A missing API key surfaces an error toast and pastes nothing."""
    import threading
    done = threading.Event()
    client = _StubClient(CommandResult(STATUS_NO_KEY, []), done=done)
    executor, emitter, overlay = _make_executor(client)
    executor.submit("do a thing")
    _wait(done)
    ui = MagicMock(spec=UInput)
    executor.drain(ui)
    emitter.type_text.assert_not_called()
    toast_calls = [c.args[0] for c in overlay.present_corner_toast.call_args_list]
    assert any("no OPENROUTER_API_KEY" in t for t in toast_calls)


def test_empty_prompt_shows_toast_immediately():
    """An empty prompt is rejected on the submit (hotkey) thread, no worker."""
    client = _StubClient(CommandResult(STATUS_OK, ["echo x"]))
    executor, emitter, overlay = _make_executor(client)

    executor.submit("   ")
    ui = MagicMock(spec=UInput)
    executor.drain(ui)
    assert client.calls == []  # no network
    emitter.type_text.assert_not_called()
    toast_calls = [c.args[0] for c in overlay.present_corner_toast.call_args_list]
    assert any("empty prompt" in t for t in toast_calls)


def test_drain_updates_overlay_status_and_finishes():
    """Drain must push status into the green overlay and close it after paste."""
    import threading

    done = threading.Event()
    client = _StubClient(CommandResult(STATUS_OK, ["sudo ls"]), done=done)
    statuses: list[str] = []
    finished: list[bool] = []

    def set_status(status: str) -> None:
        statuses.append(status)

    def finish() -> None:
        finished.append(True)

    executor, emitter, overlay = _make_executor(client)
    executor.set_overlay_hooks(set_status, finish)
    executor.submit("generate sudo command")
    _wait(done)
    ui = MagicMock(spec=UInput)
    executor.drain(ui)
    assert statuses == ["§ac: pasted"]
    assert finished == [True]


def test_generating_toast_shown_on_submit():
    """submit shows an in-progress toast before the worker answers."""
    client = _StubClient(CommandResult(STATUS_OK, ["echo x"]))
    executor, emitter, overlay = _make_executor(client)
    import threading
    done = threading.Event()
    client = _StubClient(CommandResult(STATUS_OK, ["echo x"]), done=done)
    executor, emitter, overlay = _make_executor(client)
    executor.submit("real prompt")
    _wait(done)
    toast_calls = [c.args[0] for c in overlay.present_corner_toast.call_args_list]
    assert any("generating" in t for t in toast_calls)


def test_command_paste_join_preserves_empty_single_and_unicode():
    """Join only separate commands without altering their Unicode text.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert join_commands_for_paste([]) == ""
    assert join_commands_for_paste(["echo ▶"]) == "echo ▶"
    assert join_commands_for_paste(["echo ▶", "pwd"]) == "echo ▶ && pwd"
    print(None)
