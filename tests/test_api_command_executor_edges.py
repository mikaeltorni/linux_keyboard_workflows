"""Public differentials for the asynchronous API-command executor."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from types import SimpleNamespace
from threading import Barrier, Event, get_ident
import threading
from unittest.mock import MagicMock

import pytest

from src.hotkey.api_command_executor import ApiCommandExecutor
from src.openrouter_client import (
    CommandResult,
    STATUS_EMPTY,
    STATUS_HTTP_ERROR,
    STATUS_NO_KEY,
    STATUS_OK,
    STATUS_OUT_OF_CREDITS,
    STATUS_RATE_LIMITED,
)


class _StubClient:
    """Provide deterministic injectable generation results."""

    def __init__(self, result=None, error=None):
        """Store one result or exception and record calls.
        Parameters: self - provider instance; result - optional CommandResult; error - optional exception.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} result_status={getattr(result, 'status', None)} error_type={type(error).__name__}")
        self.result = result
        self.error = error
        self.calls = []
        self.threads = []
        print(None)

    def generate_commands(self, prompt, *, use_cache=True):
        """Record a generation call and return or raise the configured outcome.
        Parameters: self - provider instance; prompt - private normalized prompt; use_cache - client cache flag.
        Returns: the configured CommandResult.
        """
        print(f"self={object.__repr__(self)} prompt=<private> use_cache={use_cache}")
        self.calls.append(prompt)
        self.threads.append(get_ident())
        if self.error is not None:
            raise self.error
        print(f"result_status={self.result.status}")
        return self.result


class _ConcurrentClient:
    """Gate two named generation calls independently."""

    def __init__(self, second_status=STATUS_OK):
        """Create start/release events for first and second prompts.
        Parameters: self - provider instance; second_status - status returned for second.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} second_status={second_status}")
        self.started = {name: Event() for name in ("first", "second")}
        self.release = {name: Event() for name in ("first", "second")}
        self.second_status = second_status
        self.calls = []
        print(None)

    def generate_commands(self, prompt, *, use_cache=True):
        """Wait for the prompt's release event before returning its configured result.
        Parameters: self - provider instance; prompt - synthetic first/second prompt; use_cache - client cache flag.
        Returns: a successful first result and the configured second result.
        """
        print(f"self={object.__repr__(self)} prompt=<private> use_cache={use_cache}")
        self.calls.append(prompt)
        self.started[prompt].set()
        if not self.release[prompt].wait(timeout=2):
            raise TimeoutError("generation release was not set")
        status = self.second_status if prompt == "second" else STATUS_OK
        commands = [f"echo {prompt}"] if status == STATUS_OK else []
        result = CommandResult(status, commands)
        print(f"result_status={result.status}")
        return result


def _make_executor(client, events=None):
    """Build an executor with injectable emitter and overlay providers.
    Parameters: client - generation provider; events - optional ordered callback log.
    Returns: executor, emitter mock and overlay mock.
    """
    print(f"client={type(client).__name__} events={'yes' if events is not None else 'no'}")
    emitter = MagicMock()
    overlay = MagicMock()
    if events is not None:
        emitter.type_text.side_effect = lambda ui, text, append_enter, key_delay_seconds: events.append(("type", text, append_enter, key_delay_seconds, get_ident()))
        overlay.present_corner_toast.side_effect = lambda text, **kwargs: events.append(("toast", text, kwargs["corner"], kwargs["color"], get_ident()))
    executor = ApiCommandExecutor(
        emitter=emitter,
        overlay=overlay,
        logger=MagicMock(),
        client=client,
        key_delay_seconds=0,
    )
    if events is not None:
        executor.set_overlay_hooks(
            lambda status: events.append(("status", status, get_ident())),
            lambda: events.append(("finish", get_ident())),
        )
    print(f"result={type(executor).__name__},{type(emitter).__name__},{type(overlay).__name__}")
    return executor, emitter, overlay


def test_prompt_normalization_and_empty_prompt_differential():
    """Match CPython splitting, including C0 separators and lone surrogates.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    cases = [
        (None, None),
        ("", None),
        (" \t\n\r\v\f\x1c\x1f ", None),
        ("  list\u00a0the\u3000largest\x1cfiles  ", "list the largest files"),
        ("i\u0307   §İ\n▶", "i\u0307 §İ ▶"),
        ("\u180e\u200b", "\u180e\u200b"),
        ("\U0001f642   cafe\u0301", "\U0001f642 cafe\u0301"),
        ("\ud800  x", "\ud800 x"),
    ]
    for raw, expected in cases:
        client = _StubClient(CommandResult(STATUS_NO_KEY, []))
        executor, emitter, overlay = _make_executor(client)
        wakeup = Event()
        executor.set_wakeup(lambda: wakeup.set())
        executor.submit(raw, binding=object())
        if expected is None:
            assert client.calls == [], repr(raw)
            assert not wakeup.is_set(), repr(raw)
            assert overlay.present_corner_toast.call_args.args[0] == "§ac: empty prompt"
        else:
            assert wakeup.wait(timeout=2), repr(raw)
            assert client.calls == [expected], repr(raw)
        emitter.type_text.assert_not_called()
    print(None)


def test_describe_error_status_differential():
    """Preserve the compatibility-sensitive private status formatter.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    cases = {
        STATUS_OK: "§ac: error (ok)",
        STATUS_NO_KEY: "§ac: no OPENROUTER_API_KEY",
        STATUS_RATE_LIMITED: "§ac: rate limited",
        STATUS_OUT_OF_CREDITS: "§ac: out of credits",
        STATUS_EMPTY: "§ac: no commands generated",
        STATUS_HTTP_ERROR: "§ac: error (http_error)",
        "mystery": "§ac: error (mystery)",
    }
    for status, expected in cases.items():
        actual = ApiCommandExecutor._describe_error(SimpleNamespace(status=status))
        assert actual == expected, status
    print(None)


def test_error_statuses_and_callback_order():
    """Map every error status and preserve error callback ordering.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    cases = {
        STATUS_NO_KEY: "§ac: no OPENROUTER_API_KEY",
        STATUS_RATE_LIMITED: "§ac: rate limited",
        STATUS_OUT_OF_CREDITS: "§ac: out of credits",
        STATUS_EMPTY: "§ac: no commands generated",
        STATUS_HTTP_ERROR: "§ac: error (http_error)",
        "mystery": "§ac: error (mystery)",
    }
    for status, expected in cases.items():
        events = []
        client = _StubClient(CommandResult(status, []))
        executor, emitter, overlay = _make_executor(client, events)
        wakeup = Event()
        executor.set_wakeup(lambda: wakeup.set())
        executor.submit("  prompt  ")
        assert wakeup.wait(timeout=2), status
        executor.drain(MagicMock())
        assert [event[0] for event in events] == ["toast", "status", "toast", "finish"], status
        assert events[0][1] == "§ac: generating…"
        assert events[1][1] == expected
        assert events[2][1] == expected
        emitter.type_text.assert_not_called()
    print(None)


def test_success_callback_order_and_thread_identity():
    """Keep generation off-thread and success effects on the drain thread.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    client = _StubClient(CommandResult(STATUS_OK, ["ls -la", "pwd"]))
    executor, emitter, overlay = _make_executor(client, events)
    wakeup = Event()
    executor.set_wakeup(lambda: wakeup.set())
    executor.submit(" prompt ")
    assert wakeup.wait(timeout=2)
    executor.drain(MagicMock())
    assert [event[0] for event in events] == ["toast", "status", "type", "toast", "finish"]
    assert events[1][1] == "§ac: pasted"
    assert events[2][1:4] == ("ls -la && pwd", False, 0)
    assert events[2][4] == get_ident()
    assert events[3][1] == "§ac: pasted"
    assert client.threads[0] != get_ident()
    print(None)


def test_noop_and_repeated_drain():
    """Make empty and already-drained results complete no-ops.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    client = _StubClient(CommandResult(STATUS_NO_KEY, []))
    executor, emitter, overlay = _make_executor(client, events)
    executor.drain(MagicMock())
    executor.drain(MagicMock())
    assert events == []
    wakeup = Event()
    executor.set_wakeup(lambda: wakeup.set())
    executor.submit("prompt")
    assert wakeup.wait(timeout=2)
    executor.drain(MagicMock())
    settled = list(events)
    executor.drain(MagicMock())
    assert events == settled
    assert [event[0] for event in settled] == ["toast", "status", "toast", "finish"]
    print(None)


def test_wakeup_observes_committed_state():
    """Allow a wakeup callback to drain without deadlock or a missing result.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    client = _StubClient(CommandResult(STATUS_OK, ["pwd"]))
    executor, emitter, overlay = _make_executor(client, events)
    woke = Event()

    def wakeup():
        """Drain synchronously from the worker's wakeup callback.
        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        events.append(("wakeup_before", get_ident()))
        executor.drain(MagicMock())
        events.append(("wakeup_after", get_ident()))
        woke.set()
        print(None)

    executor.set_wakeup(wakeup)
    executor.submit("prompt")
    assert woke.wait(timeout=2)
    assert [event[0] for event in events] == [
        "toast", "wakeup_before", "status", "type", "toast", "finish", "wakeup_after"
    ]
    assert events[3][4] == client.threads[0]
    print(None)


def test_worker_exception_has_no_wakeup_or_drain_result(monkeypatch):
    """Preserve thread termination when the injectable client raises.
    Parameters: monkeypatch - pytest fixture restoring threading.excepthook.
    Returns: None.
    """
    print(f"parameters=monkeypatch:{type(monkeypatch).__name__}")
    events = []
    failures = []
    terminated = Event()
    client = _StubClient(error=RuntimeError("synthetic generation failure"))
    executor, emitter, overlay = _make_executor(client, events)
    wakeup = Event()
    executor.set_wakeup(lambda: wakeup.set())

    def capture_exception(args):
        """Capture the worker's terminal exception without global output.
        Parameters: args - threading.ExceptHookArgs for the failed worker.
        Returns: None.
        """
        print(f"parameters=args exc_type={args.exc_type.__name__}")
        failures.append(args)
        terminated.set()
        print(None)

    monkeypatch.setattr(threading, "excepthook", capture_exception)
    executor.submit("prompt")
    assert terminated.wait(timeout=2)
    assert failures[0].exc_type is RuntimeError
    assert not wakeup.is_set()
    executor.drain(MagicMock())
    assert [event[0] for event in events] == ["toast"]
    emitter.type_text.assert_not_called()
    print(None)


def test_overlapping_submits_keep_last_completion_wins():
    """Preserve completion-order behavior for two overlapping submissions.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    client = _ConcurrentClient()
    executor, emitter, overlay = _make_executor(client, events)
    wakeups = Queue()
    executor.set_wakeup(lambda: wakeups.put(None))
    executor.submit("first")
    assert client.started["first"].wait(timeout=2)
    executor.submit("second")
    assert client.started["second"].wait(timeout=2)
    client.release["second"].set()
    wakeups.get(timeout=2)
    executor.drain(MagicMock())
    client.release["first"].set()
    wakeups.get(timeout=2)
    executor.drain(MagicMock())
    typed = [event[1] for event in events if event[0] == "type"]
    assert typed == ["echo second", "echo first"]
    assert client.calls == ["first", "second"]
    print(None)


def test_concurrent_drains_apply_result_once():
    """Atomically award one completed result to only one draining thread.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    client = _StubClient(CommandResult(STATUS_OK, ["pwd"]))
    executor, emitter, overlay = _make_executor(client, events)
    wakeup = Event()
    executor.set_wakeup(lambda: wakeup.set())
    executor.submit("prompt")
    assert wakeup.wait(timeout=2)
    events.clear()
    barrier = Barrier(4)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: (barrier.wait(), executor.drain(MagicMock()))[1], range(4)))
    assert results == [None, None, None, None]
    assert [event[0] for event in events] == ["status", "type", "toast", "finish"]
    print(None)


def test_emitter_exception_clears_result_and_skips_finish():
    """Preserve drain state and callback behavior when typing raises.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    client = _StubClient(CommandResult(STATUS_OK, ["pwd"]))
    executor, emitter, overlay = _make_executor(client, events)
    wakeup = Event()
    executor.set_wakeup(lambda: wakeup.set())
    executor.submit("prompt")
    assert wakeup.wait(timeout=2)
    events.clear()

    def fail_type(ui, text, append_enter, key_delay_seconds):
        """Raise a synthetic emitter failure after recording entry.
        Parameters: ui - unused device; text - private command; append_enter - Enter flag; key_delay_seconds - typing delay.
        Returns: None; always raises RuntimeError.
        """
        print(f"parameters=ui:{type(ui).__name__} text=<private> append_enter={append_enter} key_delay_seconds={key_delay_seconds}")
        raise RuntimeError("synthetic emitter failure")

    emitter.type_text.side_effect = fail_type
    with pytest.raises(RuntimeError, match="synthetic emitter failure"):
        executor.drain(MagicMock())
    assert [event[0] for event in events] == ["status"]
    executor.drain(MagicMock())
    assert [event[0] for event in events] == ["status"]
    print(None)


def test_describe_error_override_controls_worker_error():
    """Preserve instance overrides of the compatibility-sensitive formatter.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    client = _StubClient(CommandResult(STATUS_HTTP_ERROR, []))
    executor, emitter, overlay = _make_executor(client, events)
    executor._describe_error = lambda result: "§ac: injected description"
    wakeup = Event()
    executor.set_wakeup(lambda: wakeup.set())
    executor.submit("prompt")
    assert wakeup.wait(timeout=2)
    executor.drain(MagicMock())
    assert [event[0] for event in events] == ["toast", "status", "toast", "finish"]
    assert events[1][1] == "§ac: injected description"
    assert events[2][1] == "§ac: injected description"
    emitter.type_text.assert_not_called()
    print(None)


def test_error_formatter_exception_clears_older_completed_result(monkeypatch):
    """Preserve completion-start cleanup when a later error formatter raises.
    Parameters: monkeypatch - pytest fixture restoring threading.excepthook.
    Returns: None.
    """
    print(f"parameters=monkeypatch:{type(monkeypatch).__name__}")
    events = []
    failures = []
    terminated = Event()
    client = _ConcurrentClient(second_status=STATUS_HTTP_ERROR)
    executor, emitter, overlay = _make_executor(client, events)
    wakeups = Queue()
    executor.set_wakeup(lambda: wakeups.put(None))

    def fail_describe(result):
        """Raise a synthetic error-formatter failure.
        Parameters: result - failed generation result.
        Returns: None; always raises RuntimeError.
        """
        print(f"parameters=result:{type(result).__name__}")
        raise RuntimeError("synthetic description failure")

    def capture_exception(args):
        """Capture the second worker's terminal exception.
        Parameters: args - threading.ExceptHookArgs for the failed worker.
        Returns: None.
        """
        print(f"parameters=args exc_type={args.exc_type.__name__}")
        failures.append(args)
        terminated.set()
        print(None)

    executor._describe_error = fail_describe
    monkeypatch.setattr(threading, "excepthook", capture_exception)
    executor.submit("first")
    assert client.started["first"].wait(timeout=2)
    executor.submit("second")
    assert client.started["second"].wait(timeout=2)
    events.clear()
    client.release["first"].set()
    wakeups.get(timeout=2)
    client.release["second"].set()
    assert terminated.wait(timeout=2)
    assert failures[0].exc_type is RuntimeError
    assert wakeups.empty()
    executor.drain(MagicMock())
    assert events == []
    emitter.type_text.assert_not_called()
    print(None)
