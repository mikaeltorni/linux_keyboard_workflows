"""Shared native sanitizer for AI-generated agent window and task titles."""

from __future__ import annotations

from .. import native

ACC_MAIN_CHECKOUT_WORKTREE_LABEL = "no worktree"


def _code_points(raw: str) -> list[int]:
    """Convert public input to the native Unicode transport.
    Parameters: raw - candidate title or compatible iterable.
    Returns: Unicode code points preserving Python's input behavior.
    """
    # No trace: each public caller retains its established diagnostics.
    if not isinstance(raw, str):
        raw = "".join(character for character in raw if character.isprintable())
    return [ord(character) for character in raw]


def split_acc_title(raw: str) -> tuple[str, str | None, str] | None:
    """Split a current or legacy ACC title into its fields.
    Parameters: raw - candidate ACC window title, optionally with its count badge.
    Returns: ``(ai, project_or_none, worktree)`` for an ACC title, else None.
    """
    print(f"raw={raw}")
    result = native.call("notes_agent_title", operation="split", raw=_code_points(raw), quiet=True)
    decoded = None if result is None else tuple(result)
    print(decoded)
    return decoded


def is_agent_title(raw: str) -> bool:
    """Return whether raw has an ACC-published agent-title shape.
    Parameters: raw - live tmux/Kitty title or candidate agent task text.
    Returns: True when the text carries ACC's title structure.
    """
    # No additional trace: only the original delegated split emits diagnostics.
    reply = native.call("notes_agent_title", operation="is_agent_detail", raw=_code_points(raw), quiet=True)
    diagnostic = reply["diagnostic"]
    if diagnostic is not None:
        print(f"raw={diagnostic['raw']}")
        result = diagnostic["result"]
        print(None if result is None else tuple(result))
    return reply["result"]


def sanitize_agent_title(raw: str) -> str:
    """Sanitize an agent title for notes-row and toast display.
    Parameters: raw - live tmux/Kitty title or persisted agent task text.
    Returns: display string, at most 255 Unicode code points.
    """
    # No additional trace: only the original delegated split emits diagnostics.
    reply = native.call("notes_agent_title", operation="sanitize_detail", raw=_code_points(raw), quiet=True)
    diagnostic = reply["diagnostic"]
    if diagnostic is not None:
        print(f"raw={diagnostic['raw']}")
        result = diagnostic["result"]
        print(None if result is None else tuple(result))
    return reply["result"]


__all__ = [
    "ACC_MAIN_CHECKOUT_WORKTREE_LABEL",
    "is_agent_title",
    "sanitize_agent_title",
    "split_acc_title",
]
