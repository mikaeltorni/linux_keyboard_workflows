"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): constants.

The facade event_router.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""


# Keep the conversation wide and tall while leaving room for monitor edges and
# the popup's title/navigation rows. Long histories remain keyboard-scrollable.
_PROMPT_HISTORY_WIDTH = 120

# Reserve two rows for the above/below counters within the existing viewport.
_PROMPT_HISTORY_PAGE_ROWS = 28
