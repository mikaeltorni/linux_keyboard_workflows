"""Controller double that names the action a notes key reaches."""

from __future__ import annotations

from types import SimpleNamespace

PENDING_STATES = (
    "_pending_reset_warning",
    "_pending_push_result",
    "_pending_delete",
    "_pending_paste",
    "_pending_prompt_copy",
    "_pending_agent_untagged",
    "_pending_cannot_one_agent",
    "_pending_original_restore",
    "_pending_unpushed_push",
    "_pending_project_delete",
    "_pending_project_merge",
    "_chain_pick",
    "_date_editor_popup",
)


class KeyRecorder:
    """Return ``method name`` from every controller method a key handler calls."""

    def __init__(self, **state):
        """Set the controller state the handler under test reads.

        Parameters: self - recorder; state - controller attributes.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} state={sorted(state)}")
        for name in PENDING_STATES:
            setattr(self, name, None)
        for name, value in state.items():
            setattr(self, name, value)
        print(None)

    def __getattr__(self, name):
        """Stand in for one controller method.

        Parameters: self - recorder; name - missing attribute name.
        Returns: a callable returning that name.
        """
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kwargs: name


def key_event(code, value=1):
    """Build the event fields the handlers read.

    Parameters: code - evdev key code; value - press state.
    Returns: an event stand-in.
    """
    print(f"code={code} value={value}")
    event = SimpleNamespace(code=code, value=value, type=1)
    print(event)
    return event
