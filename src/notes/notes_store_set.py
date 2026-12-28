"""Keep note mutations under the store lock and publish changes after persistence."""
from __future__ import annotations

import sys
import threading

from ..lazy_facade import facade_loader
from ..native import review_module

_facade = facade_loader(__package__, "notes_store")


def _require_consent(path, override_public):
    """Enforce explicit permission before enabling public repository automation.
    Parameters: path - repository path; override_public - explicit user approval.
    Returns: None.
    """
    if not threading.current_thread().daemon:
        print(f"path=<private> override_public={override_public}", file=sys.stderr)
    from .vibe_auto_push import grant_public_vibe_consent, public_vibe_blocked

    if public_vibe_blocked(path):
        if not override_public:
            raise ValueError(
                f"public repository {path} cannot enter vibe mode"
                " without an explicit override (Shift+V in the project menu)"
            )
        grant_public_vibe_consent(path)
    if not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _require_account(instance_id):
    """Accept an optional positive integer account id before opening the document.
    Parameters: instance_id - requested account or None.
    Returns: None.
    """
    if not threading.current_thread().daemon:
        print(f"instance_id={instance_id}", file=sys.stderr)
    if instance_id is not None and (type(instance_id) is not int or instance_id < 1):
        raise ValueError("Codex instance id must be a positive integer or None")
    if not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _persist(store, operation, *arguments):
    """Write a changed record once under its owning store's lock.
    Parameters: store - notes store; operation - native mutation; arguments - typed setting inputs.
    Returns: updated record, or None for a missing target.
    """
    if not threading.current_thread().daemon:
        print("store=<private> operation=<mutation> arguments=<private>", file=sys.stderr)
    with store._lock:
        document = store._read_document()
        updated = operation(_facade(), document, *arguments)
        if updated is not None:
            store._write_document(document)
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_hidden(self, project_id: str, hidden: bool):
    """Toggle whether a project is hidden from the completion footer.
    Parameters: self - notes store; project_id - project identifier; hidden - footer visibility flag.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> hidden={hidden}", file=sys.stderr)
    updated = _persist(
        self, review_module().project_flag, project_id, "hidden", bool(hidden),
        _require_consent, False,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_project_hidden",
            project_id=project_id,
            hidden=updated.hidden,
        )
        self._record_change("Toggle project hidden")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_vibe(self, project_id: str, vibe: bool, *, override_public: bool=False):
    """Toggle or set the vibe-mode flag of a project tag.
    Parameters: self - notes store; project_id - project identifier; vibe - vibe mode flag; override_public - explicit public repository consent.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> vibe={vibe} override_public={override_public}", file=sys.stderr)
    updated = _persist(
        self, review_module().project_flag, project_id, "vibe", bool(vibe),
        _require_consent, override_public,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_project_vibe",
            project_id=project_id,
            vibe=updated.vibe,
        )
        self._record_change("Toggle project vibe mode")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_cannot_one_agent(self, project_id: str, cannot_one_agent: bool):
    """Toggle or set the project-wide cannot-one-agent default.
    Parameters: self - notes store; project_id - project identifier; cannot_one_agent - require multiple agents.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> cannot_one_agent={cannot_one_agent}", file=sys.stderr)
    updated = _persist(
        self, review_module().project_flag, project_id, "cannot_one_agent", bool(cannot_one_agent),
        _require_consent, False,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_project_cannot_one_agent",
            project_id=project_id,
            cannot_one_agent=updated.cannot_one_agent,
        )
        self._record_change("Toggle project cannot-one-agent default")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_codex_instance(self, project_id: str, instance_id: int | None):
    """Set a project's Codex launch default where None restores ACC's default.
    Parameters: self - notes store; project_id - project identifier; instance_id - account identifier or None.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> project_id=<private> instance_id={instance_id}", file=sys.stderr)
    _require_account(instance_id)
    with self._lock:
        document = self._read_document()
        updated, changed = review_module().project_account(
            _facade(), document, project_id, instance_id
        )
        if changed:
            self._write_document(document)
    if changed:
        self.logger.info(
            "notes_store.py:set_project_codex_instance",
            project_id=project_id, instance_id=instance_id,
        )
        self._record_change("Set project Codex account default")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_project_at(self, sorted_index: int, project_id: str | None):
    """Tag or untag the selected note with a project.
    Parameters: self - notes store; sorted_index - visible note index; project_id - project identifier.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} project_id=<private>", file=sys.stderr)
    updated = _persist(
        self, review_module().note_setting, self, sorted_index, "project", project_id,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_project_at",
            note_id=updated.id,
            project_id=project_id,
        )
        self._record_change("Tag note project")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_tags_at(self, sorted_index: int, tag_ids: list[str]):
    """Set the selected note's complete tag list (tags not present are cleared).
    Parameters: self - notes store; sorted_index - visible note index; tag_ids - ordered tag identifiers.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} tag_ids=<private>", file=sys.stderr)
    updated = _persist(
        self, review_module().note_setting, self, sorted_index, "tags", tag_ids,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_tags_at",
            note_id=updated.id,
            tags=updated.tags,
        )
        self._record_change("Set note tags")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_daily_at(self, sorted_index: int, daily: bool):
    """Set or clear the daily flag on the selected note.
    Parameters: self - notes store; sorted_index - visible note index; daily - daily flag.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} daily={daily}", file=sys.stderr)
    updated = _persist(
        self, review_module().note_setting, self, sorted_index, "daily", daily,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_daily_at", note_id=updated.id, daily=updated.daily
        )
        self._record_change("Set note daily flag")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_agent_worktree_at(self, sorted_index: int, worktree: str | None):
    """Assign or clear the work-in-progress worktree on the selected note.
    Parameters: self - notes store; sorted_index - visible note index; worktree - checkout path or None.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} worktree=<private>", file=sys.stderr)
    updated = _persist(
        self, review_module().note_setting, self, sorted_index, "agent_worktree", worktree,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_agent_worktree_at",
            note_id=updated.id,
            worktree=updated.agent_worktree,
        )
        self._record_change("Assign note worktree")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_agent_transferred_at(self, sorted_index: int, transferred: bool=True):
    """Mark (or clear) the worktree-transfer flag on the selected note.
    Parameters: self - notes store; sorted_index - visible note index; transferred - transfer status.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> sorted_index={sorted_index} transferred={transferred}", file=sys.stderr)
    updated = _persist(
        self, review_module().note_setting, self, sorted_index, "agent_transferred", transferred,
    )
    if updated is not None:
        self.logger.info(
            "notes_store.py:set_agent_transferred_at",
            note_id=updated.id,
            transferred=updated.agent_transferred,
        )
        self._record_change("Mark note transferred")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated


def _impl_NotesStore_set_agent_transferred_by_id(self, note_id: str, transferred: bool=True):
    """Mark (or clear) transfer status by stable note id.
    Parameters: self - notes store; note_id - stable note identifier; transferred - transfer status.
    Returns: updated record or None when no target matches.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> note_id=<private> transferred={transferred}", file=sys.stderr)
    wanted = (note_id or "").strip()
    updated = None
    if wanted:
        with self._lock:
            document = self._read_document()
            updated = review_module().note_transfer(
                _facade(), document.get(self.collection, []), wanted, transferred
            )
            if updated is not None:
                self._write_document(document)
                self.logger.info(
                    "notes_store.py:set_agent_transferred_by_id",
                    note_id=updated.id, transferred=updated.agent_transferred,
                )
                self._record_change("Mark note transferred")
    if not threading.current_thread().daemon:
        print("result=<private record>", file=sys.stderr)
    return updated
