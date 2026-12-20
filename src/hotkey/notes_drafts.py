"""Private, local editor recovery independent of the Git-backed note document."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from ..notes.session_recovery import replace_bytes

_COMPOSE_FIELDS = (
    "_compose_priority", "_compose_pinned", "_compose_project", "_compose_daily",
    "_compose_agent_harness", "_compose_agent_model", "_compose_agent_effort",
    "_compose_night_mode", "_compose_cannot_one_agent", "_compose_notify",
    "_compose_tags", "_compose_images", "_todo_quick", "_brain_dump",
)
_DATES = ("_deadline_value", "_event_value")
_DURATIONS = ("_notify_before_value", "_schedule_value")
_WRITER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="notes-drafts")


class NotesDrafts:
    """Load drafts before input starts and serialize updates off the input thread."""

    def __init__(self, path: Path):
        """Read the local draft cache for one Notes destination.
        Parameters: self - draft cache; path - private file outside the Notes repository.
        Returns: None
        """
        print(f"self={object.__repr__(self)} path={path}", file=sys.stderr)
        self.path = path
        self.pending = None
        self.entries = {}
        try:
            entries = json.loads(path.read_bytes())
            if isinstance(entries, dict):
                self.entries = entries
        except (OSError, ValueError):
            pass
        print(None, file=sys.stderr)

    def restore(self, editor, note_id=None, compose=None):
        """Restore text by stable ID or resume a new note with its compose settings.
        Parameters: self - draft cache; editor - multiline editor; note_id - inline target; compose - new note settings owner.
        Returns: None
        """
        print(f"self={object.__repr__(self)} editor={object.__repr__(editor)} note_id={note_id} "
              f"compose={None if compose is None else object.__repr__(compose)}", file=sys.stderr)
        entry = self.entries.get(f"edit:{note_id}" if note_id else "compose")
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
        """Queue changed text and settings, clearing accepted edits on editor exit.
        Parameters: self - draft cache; controller - current Notes editor state; previous_mode - screen before input; previous_id - previous inline target.
        Returns: None
        """
        print(f"self={object.__repr__(self)} controller={object.__repr__(controller)} "
              f"previous_mode={previous_mode} previous_id={previous_id}", file=sys.stderr)
        key = None
        entry = None
        if controller.mode == "text_edit" and previous_mode == "text_edit":
            key = f"edit:{controller._editing_note_id}"
            entry = {"text": controller._editor.buffer}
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
            if self.pending is not None:
                self.pending.cancel()
            self.pending = _WRITER.submit(self._publish, self.entries.copy())
        print(None, file=sys.stderr)

    def _publish(self, entries):
        """Write the latest editor snapshot atomically.
        Parameters: self - draft cache; entries - detached editor snapshots.
        Returns: None
        """
        print(f"self={object.__repr__(self)} entries=<private:{len(entries)}>", file=sys.stderr)
        if entries:
            replace_bytes(self.path, json.dumps(entries, ensure_ascii=False).encode())
        else:
            self.path.unlink(missing_ok=True)
        print(None, file=sys.stderr)
