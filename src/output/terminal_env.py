"""Compatibility entrypoint for native terminal detection."""
import sys

from ..native import review_module


def in_kitty_terminal() -> bool:
    """Check whether kitty clipboard commands can be offered.
    Parameters: none.
    Returns: true for kitty sessions.
    """
    print("parameters=none", file=sys.stderr)
    result = review_module().in_kitty_terminal()
    print(result, file=sys.stderr)
    return result
