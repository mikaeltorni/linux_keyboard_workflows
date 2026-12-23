"""Test the auto-hide behavior shared by the toast presenters."""

from types import SimpleNamespace

import pytest

from src.notes.copy_notifier import NotesCopyNotifier
from src.notes.workflow_notifier import WorkflowNotifier


@pytest.mark.parametrize("notifier_class", [NotesCopyNotifier, WorkflowNotifier])
def test_stop_cancels_the_timer_and_shuts_the_overlay_down(notifier_class):
    """Stopping must cancel the timer once, then hide and close the overlay.

    Parameters: notifier_class - toast presenter.
    Returns: None.
    """
    print(f"notifier_class={notifier_class}")
    calls = []
    overlay = SimpleNamespace(
        hide=lambda: calls.append("hide"), shutdown=lambda: calls.append("shutdown")
    )
    notifier = notifier_class(overlay)
    notifier._hide_timer = SimpleNamespace(
        cancel=lambda: calls.append("cancel"),
        join=lambda timeout: calls.append(("join", timeout)),
    )
    notifier.wait_for_dismiss(2)
    notifier.wait_for_dismiss()
    notifier.stop()
    notifier.wait_for_dismiss()
    notifier.stop()
    assert calls == [
        ("join", 2),
        ("join", notifier.hide_seconds + 0.5),
        "cancel",
        "hide",
        "shutdown",
        "hide",
        "shutdown",
    ]
    print(None)
