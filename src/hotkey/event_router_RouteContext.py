"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): RouteContext.

The facade event_router.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

from dataclasses import dataclass, field
from .code_question import Question


@dataclass
class RouteContext:
    """Holds mutable sequence-capture state for the event routing pipeline."""

    active: bool = False
    buffer: str = ""
    captured_keycodes: list[int] = field(default_factory=list)
    # Highlighted suggestion index in the live list. Defaults to ``0`` (the top
    # hit) as soon as a prefix character is typed so the selector is visible
    # without an arrow press; ``None`` only before the first character. Reset to
    # ``0`` whenever the buffer changes.
    selection: int | None = None
    question: Question = field(default_factory=Question)
