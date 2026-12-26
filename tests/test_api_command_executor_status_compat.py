"""Status formatting and transport compatibility differentials."""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from src.hotkey.api_command_executor import ApiCommandExecutor
from tests.api_command_executor_test_helpers import StatusText, StatusValue, EqError, StatusResult, _build, _status_case, _status_values


def test_describe_error_direct_values_and_access_count():
    """Preserve direct formatter values, Python methods and one property read.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for value, expected, custom in _status_values():
        events = []
        if isinstance(value, StatusText):
            value.log = events
        elif isinstance(value, StatusValue):
            value.log = events
        result = _status_case(value, events)
        actual = ApiCommandExecutor._describe_error(result)
        assert actual == expected
        assert result.status_reads == 1
        assert events[0] == "status"
        assert sum(event == "status" for event in events) == 1
        if custom:
            assert sum(isinstance(event, tuple) and event[0] == "eq" for event in events) == 4
            assert sum(isinstance(event, tuple) and event[0] == "format" for event in events) == 1
    print(None)


def test_describe_error_comparison_exception():
    """Preserve comparison exception type and ordering.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    value = EqError(events)
    result = _status_case(value, events)
    with pytest.raises(RuntimeError, match="comparison failure"):
        ApiCommandExecutor._describe_error(result)
    assert result.status_reads == 1
    assert events == ["status", ("eq", "no_key")]
    print(None)


def test_worker_drain_status_values_and_access_count():
    """Preserve full worker/drain behavior for every status transport case.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for value, expected, custom in _status_values():
        result = _status_case(value, [])
        if isinstance(value, StatusText):
            value.log = result.events
        elif isinstance(value, StatusValue):
            value.log = result.events
        executor, client, emitter, overlay, events, wakeup = _build(result)
        executor.submit("prompt")
        assert client.started.wait(timeout=2)
        events.clear()
        client.release.set()
        assert wakeup.wait(timeout=2)
        executor.drain(MagicMock())
        statuses = [event[1] for event in events if event[0] == "status_ui"]
        assert statuses == [expected]
        assert result.status_reads == 3
        emitter.type_text.assert_not_called()
    print(None)
