"""Shared sanitizer for AI-generated agent window/task titles.

The ACC window title is the only AI-written, compressed description a note
carries (persisted on ``NoteEntry.agent_task``). Both the notes browse rows
(:mod:`src.hotkey.notes_mode`) and the workflow corner toasts
(:mod:`src.notes.workflow_notifier`) render it, so the parsing rules live here
instead of inside the notes-mode module — importing notes_mode from a notifier
would be circular.

Public surface:

- :data:`ACC_MAIN_CHECKOUT_WORKTREE_LABEL` — ACC's main-checkout placeholder.
- :func:`split_acc_title` — parse current and legacy dash-separated titles.
- :func:`sanitize_agent_title` — title text to display for one note/session.
- :func:`is_agent_title` — whether a window title is an ACC-published one at
  all, so plain shell titles (``bash``) are never persisted as a note's AI
  task summary.

:mod:`src.hotkey.notes_mode` re-exports both names, so existing
``from src.hotkey.notes_mode import sanitize_agent_title`` call sites and tests
keep working.
"""

from __future__ import annotations

import re

# Selected worktree skills publish <project-or-instance>_<type>-<feature>.
# Keep the structure explicit so ordinary two-part prose is not a session link.
_SKILL_WORKTREE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_.-]*_"
    r"(?:feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)-"
    r"[A-Za-z0-9][A-Za-z0-9_.-]*"
)

# ACC ``build_window_title`` uses this multi-word label for main-checkout
# sessions (when the worktree basename equals the project basename). It is the
# only worktree segment allowed to contain a space when parsing titles.
ACC_MAIN_CHECKOUT_WORKTREE_LABEL = "no worktree"


def split_acc_title(raw: str) -> tuple[str, str | None, str] | None:
    """Split a current or legacy dash-separated ACC title into its fields.

    ACC currently publishes ``ai - worktree``; older titles include the
    project as ``ai - project - worktree``. The AI summary itself may contain
    `` - ``, so trailing fields are split from the right. Projectless titles
    require a legacy worktree marker (``wt-`` / ``-wt-``), the selected skill's
    ``<project-or-instance>_<type>-<feature>`` basename, or the main-checkout
    placeholder. Ordinary two-part prose is not a durable note→session link.

    Parameters: raw - candidate ACC window title, optionally with its count badge.
    Returns: ``(ai, project_or_none, worktree)`` for an ACC title, else ``None``.
    """
    print(f"raw={raw}")
    title = "".join(character for character in raw if character.isprintable())
    title = " ".join(title.split()).removeprefix("🪟").strip()
    title = re.sub(r" ·[1-9][0-9]*(?=(?: \[[^\]]*\])?$)", "", title)
    if not title:
        print(None)
        return None
    parts = title.rsplit(" - ", 2)
    if len(parts) == 3:
        ai, project, worktree = (part.strip() for part in parts)
        if ai and project and " " not in project:
            clean_worktree = worktree.split(" [", 1)[0].strip()
            if clean_worktree and (
                " " not in clean_worktree
                or clean_worktree == ACC_MAIN_CHECKOUT_WORKTREE_LABEL
            ):
                result = ai, project, clean_worktree
                print(result)
                return result
    ai, separator, worktree = title.rpartition(" - ")
    clean_worktree = worktree.split(" [", 1)[0].strip()
    if separator and ai.strip() and (
        clean_worktree == ACC_MAIN_CHECKOUT_WORKTREE_LABEL
        or clean_worktree.startswith("wt-")
        or "-wt-" in clean_worktree
        or _SKILL_WORKTREE.fullmatch(clean_worktree) is not None
    ):
        result = ai.strip(), None, clean_worktree
        print(result)
        return result
    print(None)
    return None


def is_agent_title(raw: str) -> bool:
    """Return whether ``raw`` is an ACC-published agent window title.

    ``agent_task`` is the persisted note→session→worktree link, so only the
    title shapes ACC publishes may be stored on a note:

    - current ``ai - worktree`` (``no worktree`` for a live checkout),
    - legacy ``ai - project - worktree``, and
    - the Kitty ``🪟ai · project · branch`` form.

    A pane that has not been titled yet reports its shell command instead
    (``bash``, ``zsh``, ``monitor``). Persisting those overwrote real AI
    summaries with ``bash`` and made the stored worktree link unreadable, so
    they are rejected here rather than at each call site.

    Args:
        raw: Live tmux/Kitty title or candidate ``agent_task`` text.

    Returns:
        ``True`` when the text carries ACC's title structure.
    """
    title = "".join(character for character in raw if character.isprintable())
    title = " ".join(title.split())
    if not title:
        return False
    if title.startswith("🪟") or " · " in title:
        return True
    return split_acc_title(title) is not None


def sanitize_agent_title(raw: str) -> str:
    """Sanitize an agent window/task title for notes-row display.

    ACC publishes harness-agnostic titles as current ``ai - worktree`` or
    legacy ``ai - project - worktree``. The notes overlay drops a legacy
    project segment and keeps a real linked-worktree basename as
    ``ai - worktree``.

    Main-checkout sessions arrive with either:

    - the ACC placeholder ``no worktree`` (preferred; multi-word), or
    - a worktree segment equal to the project basename (legacy / rare).

    Both map to the AI summary alone so rows never show a leftover
    `` - project - no worktree`` or `` - project - project`` tail.

    Hyphenated AI prose that is *not* in the ACC shape is left intact: the
    project segment must be a space-free basename, and the worktree segment
    must either be space-free or exactly :data:`ACC_MAIN_CHECKOUT_WORKTREE_LABEL`.

    Args:
        raw: Live tmux/Kitty title or persisted ``agent_task`` text.

    Returns:
        Display string, at most 255 characters.
    """
    title = "".join(character for character in raw if character.isprintable())
    title = " ".join(title.split()).removeprefix("🪟").strip()
    title, dot_separator, _context = title.partition(" · ")
    title = title.strip()
    if not dot_separator:
        segments = split_acc_title(title)
        if segments is not None:
            ai, project, worktree = segments
            if (
                worktree == ACC_MAIN_CHECKOUT_WORKTREE_LABEL
                or (project is not None and worktree == project)
            ):
                title = ai
            else:
                title = f"{ai} - {worktree}"
    return title[:255]


__all__ = [
    "ACC_MAIN_CHECKOUT_WORKTREE_LABEL",
    "is_agent_title",
    "sanitize_agent_title",
    "split_acc_title",
]
