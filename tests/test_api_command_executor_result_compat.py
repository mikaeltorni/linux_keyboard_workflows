"""Result property and formatter-payload compatibility differentials."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
import threading
from unittest.mock import MagicMock

from src.openrouter_client import STATUS_HTTP_ERROR, STATUS_NO_KEY, STATUS_OK
from tests.api_command_executor_test_helpers import StatusResult, _build, _kinds


def test_ok_property_access_and_logging_order():
    """Preserve ok status/commands reads and their logging order.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    result = StatusResult(STATUS_OK, [], ["pwd"])
    executor, client, emitter, overlay, events, wakeup = _build(result)
    client.expect_next()
    executor.submit("prompt")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    assert _kinds(events) == ["status", "commands", "status", "commands", "log"]
    assert result.status_reads == 2
    assert result.command_reads == 2
    assert events[-1][2]["status"] == STATUS_OK
    assert events[-1][2]["commands"] == 1
    executor.drain(MagicMock())
    assert ("type", "pwd") in events
    print(None)


def test_error_property_formatter_and_logging_order():
    """Preserve default and overridden formatter property/logging order.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    result = StatusResult(STATUS_NO_KEY, [])
    executor, client, emitter, overlay, events, wakeup = _build(result)
    client.expect_next()
    executor.submit("prompt")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    assert _kinds(events) == ["status", "status", "status", "log"]
    assert result.status_reads == 3

    result = StatusResult(STATUS_HTTP_ERROR, [])
    executor, client, emitter, overlay, events, wakeup = _build(result)

    def formatter(value):
        """Record an override call and return custom text.
        Parameters: value - failed result.
        Returns: custom error text.
        """
        print(f"value={type(value).__name__}")
        events.append("formatter")
        result_text = "custom"
        print(result_text)
        return result_text

    executor._describe_error = formatter
    client.expect_next()
    executor.submit("prompt")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    assert _kinds(events) == ["status", "formatter", "status", "log"]
    assert result.status_reads == 2
    executor.drain(MagicMock())
    assert ("status_ui", "custom") in events
    print(None)


def test_status_exception_after_success_commit_preserves_drain(monkeypatch):
    """Preserve exception priority after an ok result has been committed.
    Parameters: monkeypatch - fixture restoring threading.excepthook.
    Returns: None.
    """
    print(f"parameters=monkeypatch:{type(monkeypatch).__name__}")
    failures = []
    terminated = Event()
    result = StatusResult(STATUS_OK, [], ["pwd"], fail_status_at=2)
    executor, client, emitter, overlay, events, wakeup = _build(result)

    def capture(args):
        """Capture the worker exception. Parameters: args - exception hook arguments. Returns: None."""
        print(f"args={type(args).__name__}")
        failures.append(args)
        terminated.set()
        print(None)

    monkeypatch.setattr(threading, "excepthook", capture)
    client.expect_next()
    executor.submit("prompt")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert terminated.wait(timeout=2)
    assert failures[0].exc_type is RuntimeError
    assert not wakeup.is_set()
    assert _kinds(events) == ["status", "commands", "status"]
    executor.drain(MagicMock())
    assert ("type", "pwd") in events
    print(None)


class ErrorText(str):
    """A str-subclass formatter payload whose identity must survive drain."""


class Sentinel:
    """A non-iterable formatter payload that must not be transported by iteration."""

    __iter__ = None


def _return_formatter(payload, events):
    """Build an instance formatter returning the identical payload.
    Parameters: payload - object to return; events - ordered callback log.
    Returns: instance-compatible formatter callable.
    """
    print(f"payload={type(payload).__name__} events={type(events).__name__}")

    def formatter(value):
        """Record and return the payload. Parameters: value - failed result. Returns: identical payload."""
        print(f"value={type(value).__name__}")
        events.append("formatter")
        print(f"result={type(payload).__name__}")
        return payload

    print(f"result={formatter.__name__}")
    return formatter


def test_override_str_subclass_identity_and_callback_order():
    """Deliver the identical str-subclass object to both overlay callbacks.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    payload = ErrorText("payload")
    result = StatusResult(STATUS_HTTP_ERROR, [])
    executor, client, emitter, overlay, events, wakeup = _build(result)
    executor._describe_error = _return_formatter(payload, events)
    client.expect_next()
    executor.submit("prompt")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    executor.drain(MagicMock())
    assert _kinds(events) == ["status", "formatter", "status", "log", "status_ui", "toast", "finish"]
    assert events[-3][1] is payload
    assert events[-2][1] is payload
    assert type(events[-3][1]) is ErrorText
    assert type(events[-2][1]) is ErrorText
    emitter.type_text.assert_not_called()
    print(None)


def test_override_non_iterable_sentinel_identity():
    """Drain a non-iterable sentinel without iterating or reconstructing it.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    payload = Sentinel()
    result = StatusResult(STATUS_HTTP_ERROR, [])
    executor, client, emitter, overlay, events, wakeup = _build(result)
    executor._describe_error = _return_formatter(payload, events)
    client.expect_next()
    executor.submit("prompt")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    executor.drain(MagicMock())
    assert _kinds(events) == ["status", "formatter", "status", "log", "status_ui", "toast", "finish"]
    assert events[-3][1] is payload
    assert events[-2][1] is payload
    emitter.type_text.assert_not_called()
    print(None)


def test_formatter_failure_and_later_result_do_not_deliver_stale_payload(monkeypatch):
    """Clear an undrained payload on submit and preserve formatter failure cleanup.
    Parameters: monkeypatch - fixture restoring threading.excepthook.
    Returns: None.
    """
    print(f"parameters=monkeypatch:{type(monkeypatch).__name__}")
    results = [
        StatusResult(STATUS_HTTP_ERROR, []),
        StatusResult(STATUS_HTTP_ERROR, []),
        StatusResult(STATUS_OK, [], ["fresh"]),
    ]
    executor, client, emitter, overlay, events, wakeup = _build(results)
    failures = []
    terminated = Event()

    def formatter(value):
        """Return stale text once, then raise for the second result.
        Parameters: value - current failed result.
        Returns: stale text for the first result; raises for the second.
        """
        print(f"value={type(value).__name__}")
        events.append("formatter")
        if value is results[1]:
            raise RuntimeError("formatter failure")
        print("result=stale")
        return "stale"

    def capture(args):
        """Capture formatter failure. Parameters: args - exception hook arguments. Returns: None."""
        print(f"args={type(args).__name__}")
        failures.append(args)
        terminated.set()
        print(None)

    executor._describe_error = formatter
    monkeypatch.setattr(threading, "excepthook", capture)
    client.expect_next()
    executor.submit("first")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)

    wakeup.clear()
    client.expect_next()
    executor.submit("second")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert terminated.wait(timeout=2)
    assert failures[0].exc_type is RuntimeError
    assert not wakeup.is_set()
    executor.drain(MagicMock())
    assert not [event for event in events if event[0] in ("status_ui", "toast", "type")]

    wakeup.clear()
    client.expect_next()
    executor.submit("third")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    executor.drain(MagicMock())
    assert ("type", "fresh") in events
    assert not [event for event in events if event[0] in ("status_ui", "toast") and event[1] == "stale"]
    print(None)


def test_concurrent_error_drains_deliver_identical_payload_once():
    """Award one identical error object to one drain and no stale object later.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    payload = Sentinel()
    results = [StatusResult(STATUS_HTTP_ERROR, []), StatusResult(STATUS_OK, [], ["fresh"])]
    executor, client, emitter, overlay, events, wakeup = _build(results)
    executor._describe_error = _return_formatter(payload, events)
    client.expect_next()
    executor.submit("first")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    events.clear()
    barrier = Barrier(4)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: (barrier.wait(), executor.drain(MagicMock()))[1], range(4)))
    assert _kinds(events) == ["status_ui", "toast", "finish"]
    assert events[0][1] is payload
    assert events[1][1] is payload

    wakeup.clear()
    client.expect_next()
    executor.submit("later")
    assert client.started.wait(timeout=2)
    events.clear()
    client.release.set()
    assert wakeup.wait(timeout=2)
    executor.drain(MagicMock())
    assert ("type", "fresh") in events
    assert not [event for event in events if event[0] in ("status_ui", "toast") and event[1] is payload]
    print(None)
