"""Shared fixtures for API-command compatibility tests."""

from __future__ import annotations

from threading import Event
from unittest.mock import MagicMock

from src.hotkey.api_command_executor import ApiCommandExecutor


class StatusText(str):
    """A status subclass with observable comparison and formatting methods."""

    def __eq__(self, other):
        """Record and reject one comparison. Parameters: self - status; other - comparison string. Returns: False."""
        print(f"self={type(self).__name__} other={other!r}")
        self.log.append(("eq", other))
        print(False)
        return False

    def __format__(self, spec):
        """Return an observable formatted status. Parameters: self - status; spec - format specifier. Returns: formatted marker."""
        print(f"self={type(self).__name__} spec={spec!r}")
        self.log.append(("format", spec))
        result = "formatted"
        print(result)
        return result


class StatusValue:
    """A non-string status accepted by original comparisons and f-string."""

    def __init__(self, log):
        """Store the event log. Parameters: self - status; log - ordered events. Returns: None."""
        print(f"self={object.__repr__(self)} log={type(log).__name__}")
        self.log = log
        print(None)

    def __eq__(self, other):
        """Record and reject one comparison. Parameters: self - status; other - comparison string. Returns: False."""
        print(f"self={object.__repr__(self)} other={other!r}")
        self.log.append(("eq", other))
        print(False)
        return False

    def __format__(self, spec):
        """Return an observable formatted value. Parameters: self - status; spec - format specifier. Returns: value marker."""
        print(f"self={object.__repr__(self)} spec={spec!r}")
        self.log.append(("format", spec))
        result = "value-format"
        print(result)
        return result


class EqError:
    """A status whose first comparison raises."""

    def __init__(self, log):
        """Store the event log. Parameters: self - status; log - ordered events. Returns: None."""
        print(f"self={object.__repr__(self)} log={type(log).__name__}")
        self.log = log
        print(None)

    def __eq__(self, other):
        """Raise after recording comparison. Parameters: self - status; other - comparison string. Returns: None; always raises."""
        print(f"self={object.__repr__(self)} other={other!r}")
        self.log.append(("eq", other))
        raise RuntimeError("comparison failure")


class StatusResult:
    """An injectable result with counted status/commands property access."""

    def __init__(self, status, events, commands=None, fail_status_at=None):
        """Configure property outcomes. Parameters: self - result; status - status value; events - ordered log; commands - command list; fail_status_at - failing status read number. Returns: None."""
        print(f"self={object.__repr__(self)} status={type(status).__name__} events={type(events).__name__} commands={commands is not None} fail_status_at={fail_status_at}")
        self.status_value = status
        self.events = events
        self.command_values = commands
        self.fail_status_at = fail_status_at
        self.status_reads = 0
        self.command_reads = 0
        print(None)

    @property
    def status(self):
        """Record and return status or raise at the configured read. Parameters: self - result. Returns: configured status value."""
        print(f"self={object.__repr__(self)}")
        self.status_reads += 1
        self.events.append("status")
        if self.status_reads == self.fail_status_at:
            raise RuntimeError("status property failure")
        result = self.status_value
        print(f"result={type(result).__name__}")
        return result

    @property
    def commands(self):
        """Record and return commands. Parameters: self - result. Returns: configured command list."""
        print(f"self={object.__repr__(self)}")
        self.command_reads += 1
        self.events.append("commands")
        result = self.command_values
        print(f"result=<commands count={len(result)}>")
        return result


class _Client:
    """Gate one or a sequence of injectable generation results."""

    def __init__(self, result, events):
        """Configure the result and synchronization. Parameters: self - client; result - injectable result or sequence; events - ordered log. Returns: None."""
        print(f"self={object.__repr__(self)} result={type(result).__name__} events={type(events).__name__}")
        self.result = result
        self.events = events
        self.prompts = []
        self.started = Event()
        self.release = Event()
        print(None)

    def expect_next(self):
        """Reset synchronization before the parent submits the next request.
        Parameters: self - client.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self.started.clear()
        self.release.clear()
        print(None)

    def generate_commands(self, prompt, *, use_cache=True):
        """Record prompt and wait before returning the next result. Parameters: self - client; prompt - normalized payload; use_cache - cache flag. Returns: injectable result."""
        print(f"self={object.__repr__(self)} prompt=<private> use_cache={use_cache}")
        index = len(self.prompts)
        self.prompts.append(prompt)
        self.events.append(("generate", prompt))
        self.started.set()
        if not self.release.wait(timeout=2):
            raise TimeoutError("client release missing")
        result = self.result[index] if isinstance(self.result, list) else self.result
        print(f"result={type(result).__name__}")
        return result


def _build(result):
    """Build an executor and recording providers around one result or sequence.
    Parameters: result - injectable generation result or sequence.
    Returns: executor, client, emitter, overlay, events and wakeup event.
    """
    print(f"result={type(result).__name__}")
    events = []
    for item in result if isinstance(result, list) else [result]:
        if isinstance(item, StatusResult):
            item.events = events
            if isinstance(item.status_value, (StatusText, StatusValue)):
                item.status_value.log = events
    client = _Client(result, events)
    emitter = MagicMock()
    overlay = MagicMock()
    emitter.type_text.side_effect = lambda ui, text, **kwargs: events.append(("type", text))
    overlay.present_corner_toast.side_effect = lambda text, **kwargs: events.append(("toast", text))
    executor = ApiCommandExecutor(emitter=emitter, overlay=overlay, logger=MagicMock(), client=client, key_delay_seconds=0)
    executor.log_entry = lambda source, **kwargs: events.append(("log", source, kwargs))
    executor.set_overlay_hooks(lambda text: events.append(("status_ui", text)), lambda: events.append(("finish",)))
    wakeup = Event()
    executor.set_wakeup(lambda: wakeup.set())
    print("result=<executor providers>")
    return executor, client, emitter, overlay, events, wakeup


def _kinds(events):
    """Project events to strings or their first tuple item.
    Parameters: events - ordered event values.
    Returns: comparable event-kind list.
    """
    print(f"events=<count={len(events)}>")
    result = [event if isinstance(event, str) else event[0] for event in events]
    print(result)
    return result


def _status_case(value, events):
    """Wrap one status value in a counted result.
    Parameters: value - status value; events - property log.
    Returns: counted StatusResult.
    """
    print(f"value={type(value).__name__} events={type(events).__name__}")
    result = StatusResult(value, events)
    print(f"result={type(result).__name__}")
    return result


def _status_values():
    """Build independent direct/worker status cases.
    Parameters: none.
    Returns: status value, expected text and custom-method flag tuples.
    """
    print("parameters=none")
    text = StatusText("raw")
    text.log = []
    value = StatusValue([])
    result = [
        ("mystery", "§ac: error (mystery)", False),
        ("bad\ud800", "§ac: error (bad\ud800)", False),
        (text, "§ac: error (formatted)", True),
        (value, "§ac: error (value-format)", True),
    ]
    print(f"result=<cases count={len(result)}>")
    return result
