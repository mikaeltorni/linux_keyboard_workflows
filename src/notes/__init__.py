"""Persistent note/prompt stash backing the § notes overlay.

Components:
    - NotesStore: Reads and writes the gitignored notes file.
"""

from .notes_store import NotesStore
from .git_sync import NotesGitConfig, NotesGitSync

__all__ = ["NotesGitConfig", "NotesGitSync", "NotesStore"]
"""Structured notes storage and deadline notification services."""

from .deadline_notifier import DeadlineNotificationConfig, DeadlineNotifier
from .notes_store import NoteEntry, NotesStore

__all__ = ["DeadlineNotificationConfig", "DeadlineNotifier", "NoteEntry", "NotesStore"]
