"""Prompt-boundary compatibility differentials."""

from __future__ import annotations

import pytest

from src.openrouter_client import CommandResult, STATUS_NO_KEY
from tests.api_command_executor_test_helpers import _build


class Prompt(str):
    """A str subclass whose methods record the original lookup contract."""

    def __bool__(self):
        """Record and return configured truthiness. Parameters: self - prompt. Returns: configured boolean."""
        print(f"self={type(self).__name__}")
        self.log.append("bool")
        result = self.truth
        print(result)
        return result

    def split(self):
        """Return the override marker instead of built-in splitting. Parameters: self - prompt. Returns: one marker item."""
        print(f"self={type(self).__name__}")
        self.log.append("split")
        result = ["split-override"]
        print(result)
        return result

    def __iter__(self):
        """Yield characters of the iteration marker. Parameters: self - prompt. Returns: marker iterator."""
        print(f"self={type(self).__name__}")
        self.log.append("iter")
        result = iter("iter-override")
        print("result=<iterator>")
        return result


class SplitOnly:
    """A non-iterable duck-typed prompt accepted by the original split boundary."""

    __iter__ = None

    def __init__(self, log):
        """Store the event log. Parameters: self - prompt; log - ordered events. Returns: None."""
        print(f"self={object.__repr__(self)} log={type(log).__name__}")
        self.log = log
        print(None)

    def __bool__(self):
        """Record truthiness. Parameters: self - prompt. Returns: True."""
        print(f"self={object.__repr__(self)}")
        self.log.append("bool")
        print(True)
        return True

    def split(self):
        """Return the duck-type marker. Parameters: self - prompt. Returns: one marker item."""
        print(f"self={object.__repr__(self)}")
        self.log.append("split")
        result = ["split-only"]
        print(result)
        return result


class BadSplit(SplitOnly):
    """A prompt whose split result is not iterable."""

    def split(self):
        """Return a non-iterable integer. Parameters: self - prompt. Returns: 42."""
        print(f"self={object.__repr__(self)}")
        self.log.append("split")
        print(42)
        return 42


class BoolError:
    """A prompt whose truthiness check fails before method lookup."""

    def __init__(self, log):
        """Store the event log. Parameters: self - prompt; log - ordered events. Returns: None."""
        print(f"self={object.__repr__(self)} log={type(log).__name__}")
        self.log = log
        print(None)

    def __bool__(self):
        """Raise after recording the truthiness attempt. Parameters: self - prompt. Returns: None; always raises."""
        print(f"self={object.__repr__(self)}")
        self.log.append("bool")
        raise RuntimeError("bool failure")


def test_prompt_str_subclass_uses_split_not_iter():
    """Preserve truthiness, split lookup and normalized client payload.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    prompt = Prompt("raw")
    prompt.log = []
    prompt.truth = True
    executor, client, emitter, overlay, events, wakeup = _build(CommandResult(STATUS_NO_KEY, []))
    prompt.log = events
    executor.submit(prompt)
    assert client.started.wait(timeout=2)
    client.release.set()
    assert wakeup.wait(timeout=2)
    assert client.prompts == ["split-override"]
    assert type(client.prompts[0]) is str
    assert events[:2] == ["bool", "split"]
    assert "iter" not in events
    print(None)


def test_prompt_false_subclass_and_split_only_duck_type():
    """Preserve false truthiness and non-iterable split-only acceptance.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    prompt = Prompt("raw")
    prompt.truth = False
    executor, client, emitter, overlay, events, wakeup = _build(CommandResult(STATUS_NO_KEY, []))
    prompt.log = events
    executor.submit(prompt)
    assert client.prompts == []
    assert events[0] == "bool"
    assert "split" not in events and "iter" not in events
    assert overlay.present_corner_toast.call_args.args[0] == "§ac: empty prompt"

    executor, client, emitter, overlay, events, wakeup = _build(CommandResult(STATUS_NO_KEY, []))
    executor.submit(SplitOnly(events))
    assert client.started.wait(timeout=2)
    client.release.set()
    assert wakeup.wait(timeout=2)
    assert client.prompts == ["split-only"]
    assert events[:2] == ["bool", "split"]
    print(None)


def test_prompt_error_type_and_order():
    """Preserve split/join and truthiness exception ordering.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    events = []
    executor, client, emitter, overlay, events, wakeup = _build(CommandResult(STATUS_NO_KEY, []))
    with pytest.raises(TypeError):
        executor.submit(BadSplit(events))
    assert events == ["bool", "split"]
    assert client.prompts == []

    executor, client, emitter, overlay, events, wakeup = _build(CommandResult(STATUS_NO_KEY, []))
    with pytest.raises(RuntimeError, match="bool failure"):
        executor.submit(BoolError(events))
    assert events == ["bool"]
    assert client.prompts == []
    print(None)
