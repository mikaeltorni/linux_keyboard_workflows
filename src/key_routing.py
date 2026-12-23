"""Ordered key routing shared by the notes and review screens.

A screen lists its handlers in the order the keys must be tried. Each handler
returns a routing decision or :data:`UNHANDLED`. A sentinel is used instead of
``None`` so a handler that returns ``None`` still ends the search.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Final

UNHANDLED: Final = object()


def route_key(
    controller: Any,
    handlers: Iterable[Callable[[Any, Any], Any]],
    key: Any,
    default: Any = (False, None, None),
) -> Any:
    """Return the first decision made by the ordered handlers.

    Parameters: controller - notes controller; handlers - handlers in priority
        order; key - key press passed to every handler; default - decision when
        no handler takes the key.
    Returns: the first result that is not UNHANDLED, else the default.
    """
    # No trace here: this runs for every key press in notes mode.
    for handler in handlers:
        decision = handler(controller, key)
        if decision is not UNHANDLED:
            return decision
    return default
