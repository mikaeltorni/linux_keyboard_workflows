"""Atomic JSON persistence and migration for structured notes.

The optional top-level ``version`` value is legacy metadata, not a
compatibility gate. Readers validate only the fields they own and preserve
additive fields written by other worktrees.

Schema version 20 adds a private ``images`` filename list to every note. The
copied files are stored beside the notes document, never embedded in JSON or
accepted as arbitrary paths.

Project records may also carry an optional 1-10 ``workspace`` field. It is
backward-compatible with schema version 20: old project records remain
unassigned until the user selects a workspace.

Schema version 18 adds ``schedule_duration`` and ``schedule_started_at`` to
every note. The duration is relative (``HH:MM:SS``); the wall-clock start makes
missed expiries recover after a reboot, while a chained child's unset start
keeps its timer frozen until its parent releases it.

Schema version 17 adds the top-level ``agent_presets`` catalog. Each reusable
preset stores a harness, model, and reasoning effort; applying one to a draft
copies those values into that note only when the draft is saved.

Schema version 15 adds the top-level ``browse_filters`` object holding the
active browse-list filter selections (projects, groups, tags, agent harness,
model, and reasoning effort) so the unified **S** filter menu survives overlay
close and service restarts. Version 14 documents default to empty lists for
every dimension on migration.

Schema version 14 adds the per-project ``hidden`` flag: a hidden project stays
listed (dimmed) in the project submenu and keeps its 1-10 quick-assign slot so
notes already tagged with it keep their tag and remain filterable, but it stops
appearing in the bottom-of-screen project completion bars on the main notes
browse list. Bound to the stable project id so the state survives renames and
reorders. Documents written before version 14 omit the key and default to
``False`` at load, so the migration passes the project list through unchanged.

Schema version 5 stores note objects so deadlines, notification state, the
optional high/medium/low priority, and the optional project tag can be updated
without encoding metadata into the note text. Projects live in their own
top-level ``projects`` section (ordered; the list position is the 1-10 quick
assign number) and each carries a name plus an RGB color (0-255 channels).
Version 5 adds the ``done_notes`` collection holding tasks marked done from
the browse list (distinct from the pasted/deleted ``used_notes`` history).
Version 6 adds the per-note ``daily`` flag (recurring daily tasks shown in the
right-side daily box) and ``daily_done_at`` timestamp; a daily task counts as
done only until the next 6 AM local reset boundary, computed at read time so no
background job is needed. Version-1 string arrays, version-2 objects without a
priority, version-3 objects without projects, version-4 documents without
``done_notes``, version-5 documents without the daily fields, and the original
text files are migrated in place and retained losslessly. Version 6 adds the per-note ``daily`` flag and ``daily_done_at`` timestamp (see above). Version 7 adds the ``tags`` section (lightweight, user-defined labels with a name, color, and optional 1-10 quick-assign slot) and a per-note ``tags`` list, mirroring the project feature but without the git-repository binding; tags reuse the same color-randomizing config component as projects. Version-1 string arrays, version-2 objects without a priority, version-3 objects without projects, version-4 documents without ``done_notes``, version-5 documents without the daily fields, version-6 documents without tags, version-7 documents without ``event_date``, and the original text files are migrated in place and retained losslessly. Version 8 adds the per-note ``event_date`` field: a note with an event date but no deadline is an *event*, and one with both an event date and a deadline is a *scheduled task* (doable from that date onward, due by the deadline). Version 9 adds the ``in_progress_notes`` collection holding tasks actively being worked on (distinct from the ``current_notes`` todo list). Version 10 adds the per-note ``notify_before`` duration (``HH:MM:SS``) for events: the notification fires when ``now >= event_date − notify_before``; notes with an ``event_date`` can never carry a ``deadline`` (scheduled tasks lose their deadline on migration). Version 11 adds the ``groups`` section: each group is a named filter collection holding an unbounded list of project ids (groups narrow the browse list by project membership but are not stored on individual notes). Version 12 adds the per-note agent launch configuration (``agent_harness``/``agent_model``/``agent_effort``) so a note can be sent straight to a coding agent from the browse list. Version 13 adds the ``blocked_notes`` collection holding tasks that cannot be started yet (distinct from the todo list and the in-progress list, reachable as a third tab on the active browse overlay). Version 16 adds the per-note ``blocked_on`` chain link: a blocked note carrying the stable id of another active note is *chained* — it is freed back into the ``current_notes`` todo list (link cleared) automatically when that parent is completed, archived, or deleted, so arbitrarily long task chains unlock one link at a time.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields as dataclass_fields, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from collections.abc import Iterable, Mapping
from typing import Any, Callable, Iterator
from ..base_component import BaseComponent
from .backup import create_notes_backup
from .agent_title import is_agent_title
from .browse_filter import BrowseFilterState, FILTER_CATEGORIES, FILTER_NONE
from .acc_projects import ProjectDocument, attach_projects, persist_projects
from .document_lock import document_lock
from .duplicate_detection import (
    DEFAULT_MIN_REPORT_SCORE as DUPLICATE_MIN_REPORT_SCORE,
    DEFAULT_RANK_LIMIT as DUPLICATE_RANK_LIMIT,
    DEFAULT_THRESHOLD as DUPLICATE_THRESHOLD,
    find_near_duplicates as _find_near_duplicates,
    rank_similar as _rank_similar,
    similarity as _text_similarity,
)
from .workspace_monitor_placement import normalize_monitor, normalize_tile_mode
from .workspace_runtime import WORKSPACE_COUNT, normalize_workspace

from .notes_store_AgentPreset import AgentPreset
from .notes_store_EventOccurrence import EventOccurrence
from .notes_store_GithubActivityEntry import GithubActivityEntry
from .notes_store_GroupEntry import GroupEntry
from .notes_store_NoteDuplicate import NoteDuplicate
from .notes_store_NoteEntry import NoteEntry
from .notes_store_ProjectCompletion import ProjectCompletion
from .notes_store_ProjectEntry import ProjectEntry
from .notes_store_RecurrenceRule import RecurrenceRule
from .notes_store_TagEntry import TagEntry
from .notes_store_WorkspacePlacement import WorkspacePlacement
from .notes_store_acknowledge import _impl_NotesStore__cached_document, _impl_NotesStore_acknowledge_notification_at, _impl_NotesStore_add, _impl_NotesStore_add_agent_preset, _impl_NotesStore_add_group, _impl_NotesStore_add_image_by_id, _impl_NotesStore_add_project, _impl_NotesStore_add_tag, _impl_NotesStore_append_github_activity, _impl_NotesStore_apply_github_activity_poll, _impl_NotesStore_begin_sync_batch
from .notes_store_active import _active_priority_deadline_key, _active_sort_key, _document_cache_key, _document_file_token, _edit_stamp, _github_activity_from_value, _github_activity_identity, _group_from_value, _merge_record, _new_entry, _normalize_deadline, _normalize_dispatch_skills, _normalize_event_date, _normalize_recurrence_bound, chain_note_after, chronotype_distance, current_chronotype, daily_reset_boundary, github_positive_star_days, normalize_project_label
from .notes_store_clear import _impl_NotesStore__document_from_texts, _impl_NotesStore__emit_notification_dismissed, _impl_NotesStore__entry_at, _impl_NotesStore__legacy_document, _impl_NotesStore_clear_agent_task_by_id, _impl_NotesStore_clear_schedule_at, _impl_NotesStore_clear_workspace_placement, _impl_NotesStore_duplicate_at, _impl_NotesStore_end_sync_batch, _impl_NotesStore_ensure_exists, _impl_NotesStore_find_duplicate_clusters, _impl_NotesStore_find_near_duplicates, _impl_NotesStore_mark_daily_done, _impl_NotesStore_merge_projects
from .notes_store_constants import CHRONOTYPES, COLLECTIONS, DAILY_RESET_HOUR, LEGACY_SCHEMA_VERSION, MAX_PROJECTS, MAX_TAGS, NOTIFICATION_COLLECTIONS, PRIORITIES, RECURRENCE_WEEKDAY_CODES, RECURRENCE_WEEKDAY_LABELS, RESERVED_SYSTEM_TAGS, SCHEMA_VERSION, TRANSFER_NOTE_SYSTEM_TAG, V10_SCHEMA_VERSION, V11_SCHEMA_VERSION, V12_SCHEMA_VERSION, V13_SCHEMA_VERSION, V14_SCHEMA_VERSION, V15_SCHEMA_VERSION, V16_SCHEMA_VERSION, V17_SCHEMA_VERSION, V18_SCHEMA_VERSION, V19_SCHEMA_VERSION, V20_SCHEMA_VERSION, V21_SCHEMA_VERSION, V22_SCHEMA_VERSION, V2_SCHEMA_VERSION, V3_SCHEMA_VERSION, V4_SCHEMA_VERSION, V5_SCHEMA_VERSION, V6_SCHEMA_VERSION, V7_SCHEMA_VERSION, V8_SCHEMA_VERSION, V9_SCHEMA_VERSION, _ACTIVE_COLLECTIONS, _AGENT_EFFORT_LEVELS, _CHRONOTYPE_START_HOURS, _DOCUMENT_CACHE, _DOCUMENT_CACHE_GUARD, _MAX_PROJECT_LABEL_CHARS, _NOTE_ENTRY_FIELDS, _PRIORITY_RANK, _RECURRENCE_MONTHLY_PREFIX, _RECURRENCE_WEEKLY_PREFIX, _RECURRENCE_YEARLY_PREFIX, _UNSET, _V22_CHRONOTYPE_RENAMES
from .notes_store_migrate import _impl_NotesStore__migrate_v1, _impl_NotesStore__migrate_v10, _impl_NotesStore__migrate_v11, _impl_NotesStore__migrate_v12, _impl_NotesStore__migrate_v13, _impl_NotesStore__migrate_v14, _impl_NotesStore__migrate_v15, _impl_NotesStore__migrate_v16, _impl_NotesStore__migrate_v17, _impl_NotesStore__migrate_v18, _impl_NotesStore__migrate_v19, _impl_NotesStore__migrate_v2, _impl_NotesStore__migrate_v20, _impl_NotesStore__migrate_v21, _impl_NotesStore__migrate_v22, _impl_NotesStore__migrate_v3, _impl_NotesStore__migrate_v4, _impl_NotesStore__migrate_v5, _impl_NotesStore__migrate_v6, _impl_NotesStore__migrate_v7, _impl_NotesStore__migrate_v8, _impl_NotesStore__migrate_v9, _impl_NotesStore_move_agent_preset, _impl_NotesStore_move_at_to, _impl_NotesStore_move_by_id
from .notes_store_move import _impl_NotesStore__move_value_by_id, _impl_NotesStore__normalize, _impl_NotesStore__project_slot_map, _impl_NotesStore_move_project, _impl_NotesStore_move_tag, _impl_NotesStore_mutation_transaction, _impl_NotesStore_project_completion, _impl_NotesStore_rank_similar_notes, _impl_NotesStore_read_agent_presets, _impl_NotesStore_read_due, _impl_NotesStore_read_entries_sorted, _impl_NotesStore_read_events, _impl_NotesStore_read_newest_first, _impl_NotesStore_read_recurring_events, _impl_NotesStore_read_upcoming_deadlines, _impl_NotesStore_read_upcoming_events
from .notes_store_normalize import _normalize_notify_before, _normalize_recurrence, _note_entry_from_value, _parse_datetime, _parse_notify_before, _parse_recurrence, _parse_recurrence_bound, _parse_recurrence_rule, _project_from_value, _prune_browse_filters, _prune_workspace_filters, _ranked_duplicates, _release_chained_children, _rewrite_project_id_in_filters, _tag_from_value, recurrence_label, recurrence_window_label, sort_by_chronotype, sort_by_last_edited
from .notes_store_read import _impl_NotesStore__read_document, _impl_NotesStore__read_legacy_lines, _impl_NotesStore__record_change, _impl_NotesStore_read_bench_revealed, _impl_NotesStore_read_browse_filters, _impl_NotesStore_read_chronotype_sort, _impl_NotesStore_read_daily_entries, _impl_NotesStore_read_github_activity, _impl_NotesStore_read_github_activity_snapshots, _impl_NotesStore_read_groups, _impl_NotesStore_read_past_deadlines, _impl_NotesStore_read_past_events, _impl_NotesStore_read_projects, _impl_NotesStore_read_tags, _impl_NotesStore_read_workspace_filter, _impl_NotesStore_read_workspace_filter_modes, _impl_NotesStore_read_workspace_placement, _impl_NotesStore_read_workspace_placements, _impl_NotesStore_recurring_occurrences
from .notes_store_remember import _impl_NotesStore__remember_document, _impl_NotesStore__replace, _impl_NotesStore__report_similar_notes, _impl_NotesStore_remove_agent_preset, _impl_NotesStore_remove_at, _impl_NotesStore_remove_group, _impl_NotesStore_remove_image_by_id, _impl_NotesStore_remove_project, _impl_NotesStore_remove_tag, _impl_NotesStore_rename_project, _impl_NotesStore_replace_with_children_by_id, _impl_NotesStore_restore_original_by_id
from .notes_store_retarget import _impl_NotesStore__sanitized_project_vibe, _impl_NotesStore__scan_candidates, _impl_NotesStore_retarget_transferred_agent_by_id, _impl_NotesStore_set_chronotype_at, _impl_NotesStore_set_dispatch_skills_at, _impl_NotesStore_set_priority_at, _impl_NotesStore_set_project_by_id, _impl_NotesStore_set_project_path, _impl_NotesStore_set_project_workspace, _impl_NotesStore_set_watched_acc_session_by_id, _impl_NotesStore_set_workspace_monitor, _impl_NotesStore_set_workspace_tile
from .notes_store_set import _impl_NotesStore_set_agent_transferred_at, _impl_NotesStore_set_agent_transferred_by_id, _impl_NotesStore_set_agent_worktree_at, _impl_NotesStore_set_daily_at, _impl_NotesStore_set_project_at, _impl_NotesStore_set_project_cannot_one_agent, _impl_NotesStore_set_project_codex_instance, _impl_NotesStore_set_project_hidden, _impl_NotesStore_set_project_vibe, _impl_NotesStore_set_tags_at
from .notes_store_sort import _impl_NotesStore__sort_active_entries, _impl_NotesStore__tag_slot_map, _impl_NotesStore_subscribe_notification_dismissed, _impl_NotesStore_sync_github_activity, _impl_NotesStore_terminal_launch_ids, _impl_NotesStore_toggle_benched_at, _impl_NotesStore_toggle_cannot_one_agent_at, _impl_NotesStore_toggle_group_project, _impl_NotesStore_toggle_night_mode_at, _impl_NotesStore_toggle_notification_at, _impl_NotesStore_toggle_pin_at, _impl_NotesStore_toggle_tag_at, _impl_NotesStore_touch_at, _impl_NotesStore_update_agent_preset, _impl_NotesStore_update_text_and_metadata_at
from .notes_store_transfer import _transfer_system_tags, _valid_image_name, _validate_agent_preset, _validate_color, _validate_metadata
from .notes_store_update import _impl_NotesStore_update_agent_codex_instance_by_id, _impl_NotesStore_update_agent_model_by_id, _impl_NotesStore_update_agent_task_by_id, _impl_NotesStore_update_deadline_at, _impl_NotesStore_update_event_date_at, _impl_NotesStore_update_event_end_at, _impl_NotesStore_update_group, _impl_NotesStore_update_notify_before_at, _impl_NotesStore_update_project, _impl_NotesStore_update_recurrence_at, _impl_NotesStore_update_recurrence_window_at, _impl_NotesStore_update_schedule_at, _impl_NotesStore_update_text_at, _impl_NotesStore_update_text_by_id, _impl_NotesStore_update_tool_fields_by_id
from .notes_store_update2 import _impl_NotesStore__validate_document, _impl_NotesStore__write_workspace_placement_entry, _impl_NotesStore_update_tag, _impl_NotesStore_write_bench_revealed, _impl_NotesStore_write_browse_filters, _impl_NotesStore_write_chronotype_sort, _impl_NotesStore_write_workspace_filter, _impl_NotesStore_write_workspace_filter_modes
from .notes_store_write import _impl_NotesStore__write_document



class NotesStore(BaseComponent):
    """Read and mutate one collection in the shared structured notes document."""
    def __init__(
        self,
        path: str | os.PathLike[str],
        max_entries: int | None = None,
        logger=None,
        sync=None,
        *,
        collection: str = "current_notes",
        legacy_current_path: str | os.PathLike[str] | None = None,
        legacy_used_path: str | os.PathLike[str] | None = None,
    ):
        """Initialize a collection-backed store.

        Args:
            path: Path to the shared ``notes.json`` document.
            max_entries: Optional oldest-entry retention cap for this collection.
            logger: Repository debug logger.
            sync: Optional Git synchronization collaborator notified after writes.
            collection: ``current_notes`` or ``used_notes``.
            legacy_current_path: Old active-notes text file to import once.
            legacy_used_path: Old used-notes text file to import once.
        """
        if collection not in COLLECTIONS:
            raise ValueError(f"unknown notes collection: {collection}")
        self.path = Path(path)
        self.collection = collection
        self.max_entries = max_entries
        self.sync = sync
        self.legacy_current_path = Path(legacy_current_path) if legacy_current_path else None
        self.legacy_used_path = Path(legacy_used_path) if legacy_used_path else None
        self._notification_dismissed_listeners: list[Callable[[str], None]] = []
        # Closest matches found by the always-on similarity check during the
        # most recent add(); read by callers that want to show the user how
        # near the new note landed to an existing one.
        self.last_similar_notes: list[NoteDuplicate] = []
        self._lock = document_lock(self.path)
        super().__init__(logger)
        self.log_entry(
            "notes_store.py_NotesStore.__init__",
            path=str(self.path),
            collection=collection,
            max_entries=max_entries,
        )

    def read_newest_first(self):
        return _impl_NotesStore_read_newest_first(self)
    @contextmanager
    def mutation_transaction(self):
        yield from _impl_NotesStore_mutation_transaction(self)
    def read_agent_presets(self):
        return _impl_NotesStore_read_agent_presets(self)
    def add_agent_preset(self, harness: str, model: str | None, effort: str | None, *, after_id: str | None=None):
        return _impl_NotesStore_add_agent_preset(self, harness, model, effort, after_id=after_id)
    def update_agent_preset(self, preset_id: str, harness: str, model: str | None, effort: str | None):
        return _impl_NotesStore_update_agent_preset(self, preset_id, harness, model, effort)
    def remove_agent_preset(self, preset_id: str):
        return _impl_NotesStore_remove_agent_preset(self, preset_id)
    def move_agent_preset(self, preset_id: str, offset: int):
        return _impl_NotesStore_move_agent_preset(self, preset_id, offset)
    def _project_slot_map(self, document: dict[str, Any]):
        return _impl_NotesStore__project_slot_map(self, document)
    def _tag_slot_map(self, document: dict[str, Any]):
        return _impl_NotesStore__tag_slot_map(self, document)
    def _sort_active_entries(self, entries: list[NoteEntry]):
        return _impl_NotesStore__sort_active_entries(self, entries)
    def read_entries_sorted(self):
        return _impl_NotesStore_read_entries_sorted(self)
    def rank_similar_notes(self, text: str, *, limit: int=DUPLICATE_RANK_LIMIT, min_score: float=DUPLICATE_MIN_REPORT_SCORE, collections: Iterable[str] | None=None):
        return _impl_NotesStore_rank_similar_notes(self, text, limit=limit, min_score=min_score, collections=collections)
    def _report_similar_notes(self, document: dict[str, Any], text: str, threshold: float, *, limit: int=DUPLICATE_RANK_LIMIT, min_score: float=DUPLICATE_MIN_REPORT_SCORE):
        return _impl_NotesStore__report_similar_notes(self, document, text, threshold, limit=limit, min_score=min_score)
    def _scan_candidates(self, document: dict[str, Any], collections: Iterable[str] | None):
        return _impl_NotesStore__scan_candidates(self, document, collections)
    def find_near_duplicates(self, text: str, *, threshold: float=DUPLICATE_THRESHOLD, collections: Iterable[str] | None=None, exclude_id: str | None=None):
        return _impl_NotesStore_find_near_duplicates(self, text, threshold=threshold, collections=collections, exclude_id=exclude_id)
    def find_duplicate_clusters(self, *, threshold: float=DUPLICATE_THRESHOLD, collections: Iterable[str] | None=None):
        return _impl_NotesStore_find_duplicate_clusters(self, threshold=threshold, collections=collections)
    def ensure_exists(self):
        return _impl_NotesStore_ensure_exists(self)
    def subscribe_notification_dismissed(self, listener: Callable[[str], None]):
        return _impl_NotesStore_subscribe_notification_dismissed(self, listener)
    def add(self, note: str, *, dedupe: bool=False, terminal_launch: bool=False, deadline: str | datetime | None=None, event_date: str | datetime | None=None, event_end: str | datetime | None=None, recurrence: str | Iterable[int] | None=None, notify_before: str | timedelta | None=None, notify: bool=True, priority: str | None=None, pinned: bool=False, project: str | None=None, daily: bool=False, tags: list[str] | None=None, agent_harness: str | None=None, agent_model: str | None=None, agent_effort: str | None=None, dispatch_skills: Iterable[str] | None=None, night_mode: bool=False, cannot_one_agent: bool=False, schedule_duration: str | timedelta | None=None, images: list[str] | None=None, note_id: str | None=None, multiline: bool=False, detect_duplicates: bool=True, duplicate_threshold: float=DUPLICATE_THRESHOLD):
        return _impl_NotesStore_add(self, note, dedupe=dedupe, terminal_launch=terminal_launch, deadline=deadline, event_date=event_date, event_end=event_end, recurrence=recurrence, notify_before=notify_before, notify=notify, priority=priority, pinned=pinned, project=project, daily=daily, tags=tags, agent_harness=agent_harness, agent_model=agent_model, agent_effort=agent_effort, dispatch_skills=dispatch_skills, night_mode=night_mode, cannot_one_agent=cannot_one_agent, schedule_duration=schedule_duration, images=images, note_id=note_id, multiline=multiline, detect_duplicates=detect_duplicates, duplicate_threshold=duplicate_threshold)
    def update_text_and_metadata_at(self, sorted_index: int, note: str, *, deadline: str | datetime | None, event_date: str | datetime | None=None, notify_before: str | timedelta | None=None, notify: bool, priority: str | None, project: str | None=None, daily: bool=False, tags: list[str] | None=None, agent_harness: str | None=None, agent_model: str | None=None, agent_effort: str | None=None, night_mode: bool | object=_UNSET, cannot_one_agent: bool | object=_UNSET, schedule_duration: str | timedelta | None | object=_UNSET, images: list[str] | None=None, multiline: bool=False):
        return _impl_NotesStore_update_text_and_metadata_at(self, sorted_index, note, deadline=deadline, event_date=event_date, notify_before=notify_before, notify=notify, priority=priority, project=project, daily=daily, tags=tags, agent_harness=agent_harness, agent_model=agent_model, agent_effort=agent_effort, night_mode=night_mode, cannot_one_agent=cannot_one_agent, schedule_duration=schedule_duration, images=images, multiline=multiline)
    def remove_at(self, sorted_index: int):
        return _impl_NotesStore_remove_at(self, sorted_index)
    def replace_with_children_by_id(self, parent: NoteEntry, child_texts: Iterable[str], *, backup: Callable[[Path], Path] | None=None):
        return _impl_NotesStore_replace_with_children_by_id(self, parent, child_texts, backup=backup)
    def duplicate_at(self, sorted_index: int):
        return _impl_NotesStore_duplicate_at(self, sorted_index)
    def move_at_to(self, sorted_index: int, target_collection: str, target_cap: int | None=None, *, clear_schedule: bool=False):
        return _impl_NotesStore_move_at_to(self, sorted_index, target_collection, target_cap, clear_schedule=clear_schedule)
    def terminal_launch_ids(self):
        return _impl_NotesStore_terminal_launch_ids(self)
    def move_by_id(self, note_id: str, target_collection: str, target_cap: int | None=None, *, clear_schedule: bool=False):
        return _impl_NotesStore_move_by_id(self, note_id, target_collection, target_cap, clear_schedule=clear_schedule)
    def touch_at(self, sorted_index: int):
        return _impl_NotesStore_touch_at(self, sorted_index)
    def clear_schedule_at(self, sorted_index: int):
        return _impl_NotesStore_clear_schedule_at(self, sorted_index)
    def update_schedule_at(self, sorted_index: int, schedule_duration: str | timedelta | None):
        return _impl_NotesStore_update_schedule_at(self, sorted_index, schedule_duration)
    def update_deadline_at(self, sorted_index: int, deadline: str | datetime | None):
        return _impl_NotesStore_update_deadline_at(self, sorted_index, deadline)
    def update_notify_before_at(self, sorted_index: int, notify_before: str | timedelta | None):
        return _impl_NotesStore_update_notify_before_at(self, sorted_index, notify_before)
    def update_event_date_at(self, sorted_index: int, event_date: str | datetime | None):
        return _impl_NotesStore_update_event_date_at(self, sorted_index, event_date)
    def update_recurrence_at(self, sorted_index: int, weekdays: str | Iterable[int] | None):
        return _impl_NotesStore_update_recurrence_at(self, sorted_index, weekdays)
    def update_recurrence_window_at(self, sorted_index: int, start: str | date | datetime | None, end: str | date | datetime | None):
        return _impl_NotesStore_update_recurrence_window_at(self, sorted_index, start, end)
    def update_event_end_at(self, sorted_index: int, event_end: str | datetime | None):
        return _impl_NotesStore_update_event_end_at(self, sorted_index, event_end)
    def update_text_at(self, sorted_index: int, note: str, *, multiline: bool=False):
        return _impl_NotesStore_update_text_at(self, sorted_index, note, multiline=multiline)
    def update_text_by_id(self, note_id: str, note: str, *, multiline: bool=False, record_original: bool=False):
        return _impl_NotesStore_update_text_by_id(self, note_id, note, multiline=multiline, record_original=record_original)
    def update_tool_fields_by_id(self, note_id: str, *, text: str | object=_UNSET, deadline: str | datetime | None | object=_UNSET, notify: bool | object=_UNSET, priority: str | None | object=_UNSET, project: str | None | object=_UNSET, dispatch_skills: Iterable[str] | object=_UNSET):
        return _impl_NotesStore_update_tool_fields_by_id(self, note_id, text=text, deadline=deadline, notify=notify, priority=priority, project=project, dispatch_skills=dispatch_skills)
    def restore_original_by_id(self, note_id: str):
        return _impl_NotesStore_restore_original_by_id(self, note_id)
    def update_agent_model_by_id(self, note_id: str, model: str):
        return _impl_NotesStore_update_agent_model_by_id(self, note_id, model)
    def update_agent_codex_instance_by_id(self, note_id: str, instance_id: int | None):
        return _impl_NotesStore_update_agent_codex_instance_by_id(self, note_id, instance_id)
    def set_project_by_id(self, note_id: str, project_id: str | None):
        return _impl_NotesStore_set_project_by_id(self, note_id, project_id)
    def set_watched_acc_session_by_id(self, note_id, session_id, tmux_name, name, key):
        return _impl_NotesStore_set_watched_acc_session_by_id(self, note_id, session_id, tmux_name, name, key)
    def update_agent_task_by_id(self, note_id: str, task: str):
        return _impl_NotesStore_update_agent_task_by_id(self, note_id, task)
    def clear_agent_task_by_id(self, note_id: str):
        return _impl_NotesStore_clear_agent_task_by_id(self, note_id)
    def add_image_by_id(self, note_id: str, image_name: str):
        return _impl_NotesStore_add_image_by_id(self, note_id, image_name)
    def remove_image_by_id(self, note_id: str, image_name: str):
        return _impl_NotesStore_remove_image_by_id(self, note_id, image_name)
    def set_priority_at(self, sorted_index: int, priority: str | None):
        return _impl_NotesStore_set_priority_at(self, sorted_index, priority)
    def set_chronotype_at(self, sorted_index: int, chronotype: str | None):
        return _impl_NotesStore_set_chronotype_at(self, sorted_index, chronotype)
    def toggle_notification_at(self, sorted_index: int):
        return _impl_NotesStore_toggle_notification_at(self, sorted_index)
    def toggle_night_mode_at(self, sorted_index: int):
        return _impl_NotesStore_toggle_night_mode_at(self, sorted_index)
    def toggle_cannot_one_agent_at(self, sorted_index: int):
        return _impl_NotesStore_toggle_cannot_one_agent_at(self, sorted_index)
    def set_dispatch_skills_at(self, sorted_index: int, skills: Iterable[str]):
        return _impl_NotesStore_set_dispatch_skills_at(self, sorted_index, skills)
    def toggle_pin_at(self, sorted_index: int):
        return _impl_NotesStore_toggle_pin_at(self, sorted_index)
    def toggle_benched_at(self, sorted_index: int):
        return _impl_NotesStore_toggle_benched_at(self, sorted_index)
    def read_due(self, now: datetime | None=None):
        return _impl_NotesStore_read_due(self, now)
    def read_events(self):
        return _impl_NotesStore_read_events(self)
    def read_recurring_events(self):
        return _impl_NotesStore_read_recurring_events(self)
    def recurring_occurrences(self, start: datetime, end: datetime):
        return _impl_NotesStore_recurring_occurrences(self, start, end)
    def read_upcoming_events(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
        return _impl_NotesStore_read_upcoming_events(self, now, within)
    def read_upcoming_deadlines(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
        return _impl_NotesStore_read_upcoming_deadlines(self, now, within)
    def read_past_events(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
        return _impl_NotesStore_read_past_events(self, now, within)
    def read_past_deadlines(self, now: datetime | None=None, within: timedelta=timedelta(hours=24)):
        return _impl_NotesStore_read_past_deadlines(self, now, within)
    def acknowledge_notification_at(self, sorted_index: int, now: datetime | None=None):
        return _impl_NotesStore_acknowledge_notification_at(self, sorted_index, now)
    def read_projects(self):
        return _impl_NotesStore_read_projects(self)
    def _sanitized_project_vibe(self, entry: ProjectEntry):
        return _impl_NotesStore__sanitized_project_vibe(self, entry)
    def read_github_activity(self):
        return _impl_NotesStore_read_github_activity(self)
    def append_github_activity(self, entries: Iterable[GithubActivityEntry], *, limit: int=200):
        return _impl_NotesStore_append_github_activity(self, entries, limit=limit)
    def read_github_activity_snapshots(self):
        return _impl_NotesStore_read_github_activity_snapshots(self)
    def apply_github_activity_poll(self, repository: str, stars: Mapping[str, str], forks: Mapping[str, str], entries: Iterable[GithubActivityEntry], *, limit: int=200):
        return _impl_NotesStore_apply_github_activity_poll(self, repository, stars, forks, entries, limit=limit)
    def sync_github_activity(self):
        return _impl_NotesStore_sync_github_activity(self)
    def project_completion(self):
        return _impl_NotesStore_project_completion(self)
    def add_project(self, name: str, color: tuple[int, int, int], label: str=''):
        return _impl_NotesStore_add_project(self, name, color, label)
    def update_project(self, project_id: str, *, name: str, color: tuple[int, int, int], label: str=''):
        return _impl_NotesStore_update_project(self, project_id, name=name, color=color, label=label)
    def rename_project(self, project_id: str, name: str):
        return _impl_NotesStore_rename_project(self, project_id, name)
    def remove_project(self, project_id: str):
        return _impl_NotesStore_remove_project(self, project_id)
    def merge_projects(self, source_id: str, destination_id: str):
        return _impl_NotesStore_merge_projects(self, source_id, destination_id)
    def set_project_path(self, project_id: str, path: str | None):
        return _impl_NotesStore_set_project_path(self, project_id, path)
    def set_project_workspace(self, project_id: str, workspace: int | None):
        return _impl_NotesStore_set_project_workspace(self, project_id, workspace)
    def read_workspace_placement(self, workspace: int):
        return _impl_NotesStore_read_workspace_placement(self, workspace)
    def read_workspace_placements(self):
        return _impl_NotesStore_read_workspace_placements(self)
    def _write_workspace_placement_entry(self, workspace: int, placement: WorkspacePlacement):
        return _impl_NotesStore__write_workspace_placement_entry(self, workspace, placement)
    def set_workspace_monitor(self, workspace: int, monitor: int | None):
        return _impl_NotesStore_set_workspace_monitor(self, workspace, monitor)
    def set_workspace_tile(self, workspace: int, tile: str | None):
        return _impl_NotesStore_set_workspace_tile(self, workspace, tile)
    def clear_workspace_placement(self, workspace: int):
        return _impl_NotesStore_clear_workspace_placement(self, workspace)
    def move_project(self, project_id: str, offset: int, *, to_edge: bool=False):
        return _impl_NotesStore_move_project(self, project_id, offset, to_edge=to_edge)
    def set_project_hidden(self, project_id: str, hidden: bool):
        return _impl_NotesStore_set_project_hidden(self, project_id, hidden)
    def set_project_vibe(self, project_id: str, vibe: bool, *, override_public: bool=False):
        return _impl_NotesStore_set_project_vibe(self, project_id, vibe, override_public=override_public)
    def set_project_cannot_one_agent(self, project_id: str, cannot_one_agent: bool):
        return _impl_NotesStore_set_project_cannot_one_agent(self, project_id, cannot_one_agent)
    def set_project_codex_instance(self, project_id: str, instance_id: int | None):
        return _impl_NotesStore_set_project_codex_instance(self, project_id, instance_id)
    def set_project_at(self, sorted_index: int, project_id: str | None):
        return _impl_NotesStore_set_project_at(self, sorted_index, project_id)
    def read_groups(self):
        return _impl_NotesStore_read_groups(self)
    def read_chronotype_sort(self):
        return _impl_NotesStore_read_chronotype_sort(self)
    def write_chronotype_sort(self, enabled: bool):
        return _impl_NotesStore_write_chronotype_sort(self, enabled)
    def read_bench_revealed(self):
        return _impl_NotesStore_read_bench_revealed(self)
    def write_bench_revealed(self, revealed: bool):
        return _impl_NotesStore_write_bench_revealed(self, revealed)
    def read_browse_filters(self):
        return _impl_NotesStore_read_browse_filters(self)
    def write_browse_filters(self, filters: BrowseFilterState):
        return _impl_NotesStore_write_browse_filters(self, filters)
    def read_workspace_filter_modes(self):
        return _impl_NotesStore_read_workspace_filter_modes(self)
    def write_workspace_filter_modes(self, modes: Mapping[int, bool]):
        return _impl_NotesStore_write_workspace_filter_modes(self, modes)
    def read_workspace_filter(self, workspace: int):
        return _impl_NotesStore_read_workspace_filter(self, workspace)
    def write_workspace_filter(self, workspace: int, project_ids: set[str]):
        return _impl_NotesStore_write_workspace_filter(self, workspace, project_ids)
    def add_group(self, name: str):
        return _impl_NotesStore_add_group(self, name)
    def update_group(self, group_id: str, *, name: str):
        return _impl_NotesStore_update_group(self, group_id, name=name)
    def remove_group(self, group_id: str):
        return _impl_NotesStore_remove_group(self, group_id)
    def toggle_group_project(self, group_id: str, project_id: str):
        return _impl_NotesStore_toggle_group_project(self, group_id, project_id)
    def read_tags(self):
        return _impl_NotesStore_read_tags(self)
    def add_tag(self, name: str, color: tuple[int, int, int]):
        return _impl_NotesStore_add_tag(self, name, color)
    def update_tag(self, tag_id: str, *, name: str, color: tuple[int, int, int]):
        return _impl_NotesStore_update_tag(self, tag_id, name=name, color=color)
    def remove_tag(self, tag_id: str):
        return _impl_NotesStore_remove_tag(self, tag_id)
    def move_tag(self, tag_id: str, offset: int):
        return _impl_NotesStore_move_tag(self, tag_id, offset)
    def set_tags_at(self, sorted_index: int, tag_ids: list[str]):
        return _impl_NotesStore_set_tags_at(self, sorted_index, tag_ids)
    def toggle_tag_at(self, sorted_index: int, tag_id: str):
        return _impl_NotesStore_toggle_tag_at(self, sorted_index, tag_id)
    def read_daily_entries(self):
        return _impl_NotesStore_read_daily_entries(self)
    def set_daily_at(self, sorted_index: int, daily: bool):
        return _impl_NotesStore_set_daily_at(self, sorted_index, daily)
    def set_agent_worktree_at(self, sorted_index: int, worktree: str | None):
        return _impl_NotesStore_set_agent_worktree_at(self, sorted_index, worktree)
    def set_agent_transferred_at(self, sorted_index: int, transferred: bool=True):
        return _impl_NotesStore_set_agent_transferred_at(self, sorted_index, transferred)
    def set_agent_transferred_by_id(self, note_id: str, transferred: bool=True):
        return _impl_NotesStore_set_agent_transferred_by_id(self, note_id, transferred)
    def retarget_transferred_agent_by_id(self, note_id: str, *, harness: str, model: str | None=None, effort: str | None=None, codex_instance: int | None=None, worktree: str | None=None):
        return _impl_NotesStore_retarget_transferred_agent_by_id(self, note_id, harness=harness, model=model, effort=effort, codex_instance=codex_instance, worktree=worktree)
    def mark_daily_done(self, note_id: str, done: bool, now: datetime | None=None):
        return _impl_NotesStore_mark_daily_done(self, note_id, done, now)
    def _entry_at(self, document: dict[str, Any], sorted_index: int):
        return _impl_NotesStore__entry_at(self, document, sorted_index)
    def _move_value_by_id(self, document: dict[str, Any], note_id: str, target_collection: str, *, target_cap: int | None, clear_schedule: bool):
        return _impl_NotesStore__move_value_by_id(self, document, note_id, target_collection, target_cap=target_cap, clear_schedule=clear_schedule)
    def _replace(self, document: dict[str, Any], updated: NoteEntry):
        return _impl_NotesStore__replace(self, document, updated)
    def _cached_document(self):
        return _impl_NotesStore__cached_document(self)
    def _remember_document(self, document: dict[str, Any]):
        return _impl_NotesStore__remember_document(self, document)
    def _read_document(self):
        return _impl_NotesStore__read_document(self)
    def _legacy_document(self):
        return _impl_NotesStore__legacy_document(self)
    def _migrate_v1(self, document: dict[str, Any]):
        return _impl_NotesStore__migrate_v1(self, document)
    @staticmethod
    def _migrate_v2(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v2(document)
    @staticmethod
    def _migrate_v3(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v3(document)
    @staticmethod
    def _migrate_v4(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v4(document)
    @staticmethod
    def _migrate_v5(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v5(document)
    @staticmethod
    def _migrate_v6(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v6(document)
    @staticmethod
    def _migrate_v7(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v7(document)
    @staticmethod
    def _migrate_v8(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v8(document)
    @staticmethod
    def _migrate_v10(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v10(document)
    @staticmethod
    def _migrate_v11(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v11(document)
    @staticmethod
    def _migrate_v12(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v12(document)
    @staticmethod
    def _migrate_v13(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v13(document)
    @staticmethod
    def _migrate_v14(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v14(document)
    @staticmethod
    def _migrate_v15(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v15(document)
    @staticmethod
    def _migrate_v16(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v16(document)
    @staticmethod
    def _migrate_v17(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v17(document)
    @staticmethod
    def _migrate_v18(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v18(document)
    @staticmethod
    def _migrate_v19(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v19(document)
    @staticmethod
    def _migrate_v20(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v20(document)
    @staticmethod
    def _migrate_v21(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v21(document)
    @staticmethod
    def _migrate_v22(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v22(document)
    @staticmethod
    def _migrate_v9(document: dict[str, Any]):
        return _impl_NotesStore__migrate_v9(document)
    @staticmethod
    def _document_from_texts(current: list[str], used: list[str]):
        return _impl_NotesStore__document_from_texts(current, used)
    def _read_legacy_lines(self, path: Path | None):
        return _impl_NotesStore__read_legacy_lines(self, path)
    def _write_document(self, document: dict[str, Any], *, validate: bool=True):
        return _impl_NotesStore__write_document(self, document, validate=validate)
    @staticmethod
    def _validate_document(document: Any):
        return _impl_NotesStore__validate_document(document)
    def _record_change(self, message: str):
        return _impl_NotesStore__record_change(self, message)
    def begin_sync_batch(self):
        return _impl_NotesStore_begin_sync_batch(self)
    def end_sync_batch(self):
        return _impl_NotesStore_end_sync_batch(self)
    def _emit_notification_dismissed(self, note_id: str):
        return _impl_NotesStore__emit_notification_dismissed(self, note_id)
    @staticmethod
    def _normalize(note: str, *, multiline: bool=False):
        return _impl_NotesStore__normalize(note, multiline=multiline)
