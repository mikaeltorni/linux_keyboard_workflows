"""Private, local editor recovery independent of the Git-backed note document."""

import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from ..notes.document_merge import NOTE_COLLECTIONS
from ..notes.notes_store import NotesStore
from .notes_draft_journal import DraftJournal

_COMPOSE_FIELDS = (
    "_compose_priority", "_compose_pinned", "_compose_project", "_compose_daily",
    "_compose_agent_harness", "_compose_agent_model", "_compose_agent_effort",
    "_compose_night_mode", "_compose_cannot_one_agent", "_compose_notify",
    "_compose_tags", "_compose_images", "_todo_quick", "_brain_dump",
)
_DATES = ("_deadline_value", "_event_value")
_DURATIONS = ("_notify_before_value", "_schedule_value")


class NotesDrafts:
    """Save editor changes to shared pages and recover them before browsing."""

    def __init__(self, path: Path):
        """Read the local draft cache for one Notes destination.
        Parameters: self - draft cache; path - private file outside the Notes repository.
        Returns: None
        """
        print(f"self={object.__repr__(self)} path={path}", file=sys.stderr)
        self.base = None
        self.journal = DraftJournal(path.with_suffix(".draft-journal"))
        self.entries = self.journal.read()
        if self.entries is None:
            self.entries = {}
            if path.exists():
                try:
                    legacy = json.loads(path.read_bytes())
                except ValueError:
                    legacy = None
                if isinstance(legacy, dict):
                    self.entries = legacy
                    self.journal.publish(legacy)
                    path.unlink()
        print(None, file=sys.stderr)

    def recover_edits(self, path: Path) -> bool:
        """Apply interrupted edits by stable ID without sending Git notifications.
        Parameters: self - local drafts; path - pulled document under the session locks.
        Returns: whether to checkpoint the reduced draft set after successful seeding.
        """
        print(f"self={object.__repr__(self)} path={path}", file=sys.stderr)
        recovered = False
        if path.exists() and any(key.startswith("edit:") for key in self.entries):
            document = json.loads(path.read_bytes())
            for collection in NOTE_COLLECTIONS:
                for note in document.get(collection, []):
                    if not isinstance(note, dict) or not note.get("id"):
                        continue
                    key = f"edit:{note['id']}"
                    draft = self.entries.get(key)
                    if draft is None or not matches_edit(draft, note.get("text")):
                        continue
                    if draft["text"] != note["text"]:
                        store = NotesStore(path=path, collection=collection)
                        if store.update_text_by_id(note["id"], draft["text"], multiline=True) is None:
                            continue
                    del self.entries[key]
                    recovered = True
        print(recovered, file=sys.stderr)
        return recovered

    def restore(self, editor, note_id=None, compose=None, *, summary_session=None):
        """Restore a note or linked summary by ID, or resume a new note with compose settings.
        Parameters: self - draft cache; editor - multiline editor; note_id - inline target; compose - new note settings owner; summary_session - linked summary ID.
        Returns: None
        """
        print(f"self={object.__repr__(self)} editor={object.__repr__(editor)} note_id={note_id} "
              f"compose={None if compose is None else object.__repr__(compose)} summary_session={summary_session}", file=sys.stderr)
        key = "compose"
        if summary_session:
            key = f"summary:{summary_session}"
        elif note_id:
            key = f"edit:{note_id}"
            self.base = hashlib.sha256(editor.buffer.encode()).hexdigest()
        entry = self.entries.get(key)
        if isinstance(entry, dict) and isinstance(entry.get("text"), str):
            editor.reset(entry["text"])
            if compose is not None:
                for name in _COMPOSE_FIELDS:
                    if name in entry:
                        value = entry[name]
                        setattr(compose, name, value.copy() if isinstance(value, list) else value)
                for name in _DATES:
                    if entry.get(name):
                        setattr(compose, name, datetime.fromisoformat(entry[name]))
                for name in _DURATIONS:
                    if entry.get(name) is not None:
                        setattr(compose, name, timedelta(seconds=entry[name]))
        print(None, file=sys.stderr)

    def capture(self, controller, previous_mode, previous_id):
        """Checkpoint changed text and settings, clearing accepted edits on editor exit.
        Parameters: self - draft cache; controller - current Notes editor state; previous_mode - screen before input; previous_id - previous note or linked session ID.
        Returns: None
        """
        # Keep synchronous output off the input thread.
        key = None
        entry = None
        if previous_mode == "summary_edit" and controller._suspended_session is None:
            if controller.mode in ("summary_edit", "view"):
                key = f"summary:{previous_id}"
                if controller.mode == "summary_edit":
                    entry = {"text": controller._editor.buffer}
        elif controller.mode == "text_edit" and previous_mode == "text_edit":
            key = f"edit:{controller._editing_note_id}"
            entry = {"text": controller._editor.buffer, "base": self.base}
        elif controller.mode == "compose":
            key = "compose"
            entry = {"text": controller._editor.buffer}
            for name in _COMPOSE_FIELDS:
                value = getattr(controller, name)
                entry[name] = value.copy() if isinstance(value, list) else value
            for name in _DATES:
                value = getattr(controller, name)
                entry[name] = value.isoformat() if value is not None else None
            for name in _DURATIONS:
                value = getattr(controller, name)
                entry[name] = value.total_seconds() if value is not None else None
        elif controller._suspended_session is None:
            if previous_mode == "text_edit" and controller._editing_note_id is None:
                key = f"edit:{previous_id}"
            elif previous_mode == "compose" and (not controller.active or (
                controller.mode in {"agent", "view", "agent_untagged_confirm", "cannot_one_agent_confirm"}
                and not controller._draft_pending
            )):
                key = "compose"
        if key and self.entries.get(key) != entry:
            if entry is None:
                self.entries.pop(key, None)
            else:
                self.entries[key] = entry
            self.journal.publish(self.entries)


def matches_edit(draft, saved: str | None) -> bool:
    """Protect independently edited notes and recognize older append-only drafts.
    Parameters: draft - optional private checkpoint; saved - current stored note text.
    Returns: whether the draft can be applied without overwriting a competing edit.
    """
    print(f"draft={None if draft is None else '<private>'} saved=<private>", file=sys.stderr)
    matches = False
    if isinstance(saved, str) and isinstance(draft, dict) and isinstance(draft.get("text"), str):
        text = draft["text"]
        base = draft.get("base")
        unchanged = (
            text.startswith(saved) if base is None
            else base == hashlib.sha256(saved.encode()).hexdigest()
        )
        matches = bool(text.strip()) and (text == saved or unchanged)
    print(matches, file=sys.stderr)
    return matches
