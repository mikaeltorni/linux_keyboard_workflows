"""Browse-list filtering, search, and browse-overlay navigation for notes mode.

Splits the browse subsystem out of :mod:`notes_mode`: the filter draft/apply/
persist cycle, the ``/`` search overlay, workspace filtering, and the
hold-to-move browse navigation plus the overlay suppress/restore helpers used
around external edits.  :class:`NotesBrowseMixin` carries no state of its own —
it is mixed into ``NotesModeController``, which owns every attribute it reads.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from evdev import ecodes

from ..notes.browse_filter import (
    FILTER_CATEGORIES,
    FILTER_NONE,
    BrowseFilterState,
    any_filter_active,
    filter_browse_entries,
)
from ..notes.notes_store import (
    NoteEntry,
    sort_by_chronotype,
    sort_by_last_edited,
)
from ..notes import trello_sync
from ..notes.trello_config import TrelloBinding, binding_for_workspace
from ..notes.workspace_runtime import current_workspace
from .model_catalog import MODEL_CATALOGS
from .notes_keymap import TODO_DONE_KEYCODE
from .notes_mode_agent_config import (
    _AGENT_EFFORTS,
    _AGENT_FIXED_DEFAULTS,
    _AGENT_MODEL_EFFORTS,
)
from .notes_mode_constants import (
    _AGENT_CLIS,
    PAGE_SIZE,
    _normalize,
    RouteDecision,
)


class NotesBrowseMixin:
    """Browse-list filters, search, and browse-overlay navigation."""

    # Repeat guard for browse movement keys mirrored by multiple grabbed
    # interfaces: a second device may echo the same physical press.
    _BROWSE_MOVE_COOLDOWN_S = 0.28
    # Second grabbed interface may mirror the same physical key only in this
    # window after the first press; later value-1 spam does not raise depth.
    _BROWSE_MOVE_MULTI_DEVICE_JOIN_S = 0.05

    def _resume_browse_overlay(self) -> None:
        """Re-allow browse overlay UPDATEs when notes mode opens."""
        resume = getattr(self.overlay, "resume_browse_updates", None)
        if resume is not None:
            resume()

    def _trello_binding(self, workspace: int | None = None) -> TrelloBinding | None:
        """Return the Trello board bound to a desktop workspace.

        Args:
            workspace: Workspace number to look up; the current desktop when
                omitted.

        Returns:
            The stored binding, or ``None`` when this desktop has no board (or
            the desktop cannot be identified — the notes list then behaves
            exactly as it did before Trello existed).
        """
        if workspace is None:
            workspace = current_workspace(logger=self.logger)
        if workspace is None:
            return None
        try:
            return binding_for_workspace(workspace)
        except Exception as exc:  # pragma: no cover - defensive config read
            self.logger.debug("notes_mode.py:trello_binding_failed %s", exc)
            return None

    def _trello_entries(self, *, done: bool = False) -> list[NoteEntry]:
        """Mirror the bound board's cards as ephemeral notes for the browse list.

        The cards are never written to ``notes.json``: they are rebuilt from the
        cached board snapshot on every reload, so the shared document (and the
        git-tracked configuration) stays free of Trello content.

        Args:
            done: Return the Done list's cards instead of every other list's.

        Returns:
            Ephemeral :class:`NoteEntry` values, oldest board list first.
        """
        # Reuse the desktop captured when this overlay opened, just as the
        # In Progress sorter does. Model/CX changes rebuild the list on the
        # evdev thread; querying xdotool here can stall all grabbed input.
        workspace = getattr(self, "_session_workspace", None)
        if workspace is None:
            return []
        binding = self._trello_binding(workspace)
        if binding is None:
            return []
        snapshot = trello_sync.snapshot_for_workspace(binding)
        project_id = None
        if workspace is not None:
            assigned = sorted(
                self._workspace_project_ids(workspace, include_unprojected=False)
            )
            project_id = assigned[0] if assigned else None
        return trello_sync.entries_for_snapshot(
            snapshot, project_id=project_id, done=done
        )

    def _suppress_browse_overlay(self) -> None:
        """Drop stray browse UPDATEs after an intentional close hide."""
        suppress = getattr(self.overlay, "suppress_browse_updates", None)
        if suppress is not None:
            suppress()

    def _suspend_browse_for_external_edit(self) -> None:
        """Hide the browse UI and release keyboard/wheel capture for VS Code."""
        self._external_edit_suspended_browse = True
        self._suppress_browse_overlay()
        self.overlay.hide()
        self.active = False
        self.logger.info("notes_mode.py:external_edit_suspend")

    def _restore_browse_after_external_edit_failure(self) -> None:
        """Bring the browse list back when a Ctrl+Shift+E round-trip fails."""
        if not self._external_edit_suspended_browse:
            return
        self._external_edit_suspended_browse = False
        self.active = True
        self._resume_browse_overlay()
        self.logger.info("notes_mode.py:external_edit_restore")

    def _is_browse_collection_move_key(
        self,
        code: int,
        *,
        shift_down: set[int],
        ctrl_down: bool,
        alt_down: bool,
    ) -> bool:
        """Return whether ``code`` changes note collection membership in browse.

        Parameters: self - controller; code - evdev key; shift_down - held Shift keys; ctrl_down - Ctrl state; alt_down - Alt state.
        Returns: whether the key moves a note.
        """
        print(f"self={object.__repr__(self)} code={code} shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down}")
        if self.mode != "view" or ctrl_down or alt_down:
            result = False
            print(result)
            return result
        if code == ecodes.KEY_RIGHT:
            result = True
            print(result)
            return result
        if code == ecodes.KEY_DELETE:
            result = True
            print(result)
            return result
        if self.list_kind in ("history", "done"):
            # Shift+R on a done note only toggles a continue-resume schedule; it
            # moves the note nowhere, so it must stay immediately re-pressable
            # (pressing it again disarms) instead of being hold-suppressed.
            if self.list_kind == "done" and shift_down and code == ecodes.KEY_R:
                result = False
                print(result)
                return result
            result = code == ecodes.KEY_R
            print(result)
            return result
        if code == TODO_DONE_KEYCODE:
            result = True
            print(result)
            return result
        if code == ecodes.KEY_B:
            result = True
            print(result)
            return result
        if code == ecodes.KEY_LEFT and shift_down:
            result = self._cursor_section() in ("in_progress", "blocked")
            print(result)
            return result
        result = False
        print(result)
        return result

    def _note_browse_move_press(self, code: int) -> bool:
        """Register a value-1 press for a collection-moving browse key.

        Parameters: self - controller; code - evdev key.
        Returns: whether the move is suppressed.
        """
        print(f"self={object.__repr__(self)} code={code}")
        now = time.monotonic()
        if code in self._browse_move_fired or now < self._browse_move_cool_until.get(
            code, 0.0
        ):
            # Parallel interface joining before any release: raise depth so the
            # first device's value-0 cannot re-arm while the other is mid-hold.
            if (
                code in self._browse_move_fired
                and self._browse_move_press_depth.get(code, 0) == 1
                and (now - self._browse_move_first_press_at.get(code, now))
                <= self._BROWSE_MOVE_MULTI_DEVICE_JOIN_S
            ):
                self._browse_move_press_depth[code] = 2
            # Extend cooldown while the stack keeps emitting press-shaped spam
            # so a press/release/press "repeat" cannot re-fire after key-up.
            self._browse_move_cool_until[code] = now + self._BROWSE_MOVE_COOLDOWN_S
            # Depth still positive means another interface has not released yet.
            if self._browse_move_press_depth.get(code, 0) > 0:
                self._browse_move_fired.add(code)
            result = True
            print(result)
            return result
        self._browse_move_fired.add(code)
        self._browse_move_press_depth[code] = 1
        self._browse_move_first_press_at[code] = now
        self._browse_move_cool_until[code] = now + self._BROWSE_MOVE_COOLDOWN_S
        result = False
        print(result)
        return result

    def _note_browse_move_repeat(self, code: int) -> None:
        """Treat value-2 as proof the key is still down after a partial release.

        Parameters: self - controller; code - evdev key.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} code={code}")
        now = time.monotonic()
        if (
            code not in self._browse_move_fired
            and code not in self._browse_move_press_depth
            and now >= self._browse_move_cool_until.get(code, 0.0)
        ):
            print(None)
            return
        self._browse_move_fired.add(code)
        if self._browse_move_press_depth.get(code, 0) <= 0:
            self._browse_move_press_depth[code] = 1
            self._browse_move_first_press_at[code] = now
        self._browse_move_cool_until[code] = now + self._BROWSE_MOVE_COOLDOWN_S
        print(None)

    def _note_browse_move_release(self, code: int) -> None:
        """Drop one unmatched press; clear the latch only when depth hits zero.

        Parameters: self - controller; code - evdev key.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} code={code}")
        depth = self._browse_move_press_depth.get(code, 0) - 1
        if depth <= 0:
            self._browse_move_press_depth.pop(code, None)
            self._browse_move_first_press_at.pop(code, None)
            self._browse_move_fired.discard(code)
            self._browse_move_suppression_logged.discard(code)
        else:
            # Another grabbed interface still has the key down.
            self._browse_move_press_depth[code] = depth
        print(None)

    def _clear_browse_move_hold_state(self) -> None:
        """Reset single-fire latch/cooldown state for collection-moving keys.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._browse_move_fired.clear()
        self._browse_move_press_depth.clear()
        self._browse_move_first_press_at.clear()
        self._browse_move_cool_until.clear()
        self._browse_move_suppression_logged.clear()
        print(None)

    def _esc_close_active_browse(self) -> RouteDecision:
        """Close the main active browse list — the Esc path users expect.

        Ctrl+Shift+E save uses this same helper so VS Code return closes the session
        identically to pressing Esc in the browse menu.

        Parameters: self - controller.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        if self._draft_pending:
            result = self.enter_compose(preserve=True)
            print("result=<private>")
            return result
        self.reset()
        result = False, None, None
        print(result)
        return result

    def _refresh_live_browse_ticks(self) -> None:
        """Re-render browse rows whose Sch: or agent elapsed prefixes use wall-clock time.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if not self.active or self.mode != "view" or self.list_kind != "active":
            print(None)
            return
        needs_tick = False
        for entry in self.in_progress_entries:
            if entry.schedule_due_at() is not None:
                needs_tick = True
                break
            if self._agent_status_prefix_for_entry(entry):
                needs_tick = True
                break
        if not needs_tick:
            for entry in self.entries:
                if entry.schedule_due_at() is not None:
                    needs_tick = True
                    break
        if not needs_tick:
            print(None)
            return
        self._agent_monitor_prefix_snapshot = self._current_agent_prefix_snapshot()
        self._reload_active_lists()
        self.overlay.update(self._render_view())
        print(None)

    def _browse_from_compose(self, from_top: bool) -> RouteDecision:
        """Open the browse list from compose while holding the current draft.

        Parameters: self - controller; from_top - start at newest row.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)} from_top={from_top}")
        self.log_entry("notes_mode.py__browse_from_compose", from_top=from_top)
        if not self.store.read_newest_first():
            result = False, None, None
            print(result)
            return result
        self._draft_pending = True
        result = self.enter_view(from_top=from_top, paginated=False)
        print("result=<private>")
        return result

    def _filter_entries(
        self,
        entries: list[NoteEntry],
        *,
        preserve_due_notifications: bool = False,
    ) -> list[NoteEntry]:
        """Filter one active section, then apply the current list ordering.

        This is the single boundary every active section (in progress,
        scheduled, todo, blocked) passes through in :meth:`_reload_active_lists`,
        so it is where the F10 last-edited sort is applied. Because each section
        is filtered and ordered separately, the sort re-orders rows *within* a
        section only — notes never move between sections and the section counts
        and headers are unaffected.

        Args:
            entries: Sorted entries from one active collection.
            preserve_due_notifications: Keep active notification cards outside
                the browse-filter result. Callers enable this only for Todo and
                Blocked collections.
        """
        filtered = self._apply_browse_filters(
            entries,
            preserve_due_notifications=preserve_due_notifications,
        )
        if self._chronotype_sort:
            # F11 sort mode: the part of the day is the only term, so the notes
            # matching the user's current energy band lead each section and the
            # ones with no band set fall to its end.
            return sort_by_chronotype(filtered, now=self._chronotype_sort_now())
        if not self._last_edited_sort:
            return filtered
        # F10 sort mode: recency is the only term, so a pinned or high-priority
        # note no longer jumps the queue ahead of what was actually touched last.
        return sort_by_last_edited(filtered)

    def _apply_browse_filters(
        self,
        entries: list[NoteEntry],
        *,
        preserve_due_notifications: bool = False,
    ) -> list[NoteEntry]:
        """Restrict active-list entries to the active browse filters.

        Ctrl+F deliberately bypasses the S browse filter and searches every
        non-daily active entry. Clearing the query restores the S-filtered view.
        When ``preserve_due_notifications`` is true, enabled, unacknowledged
        notifications whose trigger time has passed remain visible even if the
        browse filters exclude them.

        Args:
            entries: Sorted entries from one active collection.
            preserve_due_notifications: Keep active notification cards outside
                the browse-filter result. Callers enable this only for Todo and
                Blocked collections.
        """
        entries = self._apply_workspace_filter(entries)
        if self._search_query:
            return self._apply_search([entry for entry in entries if not entry.daily])
        filtered = filter_browse_entries(
            entries,
            project_filter=self._project_filter,
            group_filter=self._group_filter,
            tag_filter=self._tag_filter,
            harness_filter=self._harness_filter,
            model_filter=self._model_filter,
            effort_filter=self._effort_filter,
            groups=self._groups,
            agent_defaults=_AGENT_FIXED_DEFAULTS,
        )
        if not preserve_due_notifications:
            return filtered
        visible_ids = {entry.id for entry in filtered}
        now = datetime.now(timezone.utc)
        bypassed = [
            entry
            for entry in entries
            if not entry.daily
            and entry.id not in visible_ids
            and entry.notification_is_due(now)
        ]
        if not bypassed:
            return filtered
        bypassed_ids = {entry.id for entry in bypassed}
        self.log_entry(
            "notes_mode.py__due_notification_filter_bypass",
            note_ids=sorted(bypassed_ids),
            browse_filter=self._active_filter_label(),
        )
        return [
            entry
            for entry in entries
            if not entry.daily
            and (entry.id in visible_ids or entry.id in bypassed_ids)
        ]

    def _any_filter_active(self) -> bool:
        """Return whether any browse-list filter dimension is active."""
        return any_filter_active(
            project_filter=self._project_filter,
            group_filter=self._group_filter,
            tag_filter=self._tag_filter,
            harness_filter=self._harness_filter,
            model_filter=self._model_filter,
            effort_filter=self._effort_filter,
        )

    def _active_filter_label(self, *, include_projects: bool = True) -> str | None:
        """Return a readable summary of the active filter dimensions.

        Args:
            include_projects: Whether selected project names belong in the
                summary. The Todo header omits them to keep the main menu
                compact; other callers retain the complete filter summary.
        """
        parts: list[str] = []
        if include_projects and self._project_filter:
            names = [p.name for p in self._projects if p.id in self._project_filter]
            if FILTER_NONE in self._project_filter:
                names.append("none")
            if names:
                parts.append(f"proj:{', '.join(names)}")
        if self._group_filter:
            names = [g.name for g in self._groups if g.id in self._group_filter]
            if FILTER_NONE in self._group_filter:
                names.append("none")
            if names:
                parts.append(f"grp:{', '.join(names)}")
        if self._tag_filter:
            names = [t.name for t in self._tags if t.id in self._tag_filter]
            if FILTER_NONE in self._tag_filter:
                names.append("none")
            if names:
                parts.append(f"tag:{', '.join(names)}")
        if self._harness_filter:
            labels = []
            for _label, value in _AGENT_CLIS:
                if value in self._harness_filter:
                    labels.append(value)
            if FILTER_NONE in self._harness_filter:
                labels.append("none")
            if labels:
                parts.append(f"harness:{', '.join(labels)}")
        if self._model_filter:
            labels = []
            for _label, model_id in self._filter_model_choices():
                if model_id in self._model_filter:
                    labels.append(model_id)
            if FILTER_NONE in self._model_filter:
                labels.append("none")
            if labels:
                parts.append(f"model:{', '.join(labels)}")
        if self._effort_filter:
            labels = [
                label
                for label, _value in self._filter_effort_choices()
                if label in self._effort_filter
            ]
            if FILTER_NONE in self._effort_filter:
                labels.append("none")
            if labels:
                parts.append(f"effort:{', '.join(labels)}")
        if not parts:
            return None
        return " · ".join(parts)

    def _toggle_search(self) -> RouteDecision:
        """Open or close the temporary search box.

        Opening seeds the box from the current visible query (so it reopens
        where you left off) and keeps the caret at the end. Closing with a
        non-empty query keeps the filter applied; closing with an empty query
        clears the search entirely so the S browse filter shows through.

        Returns:
            A route decision swallowing the key while the list re-renders.
        """
        if self.mode == "search":
            if not self._search_query:
                self.mode = "view"
                self.overlay.update(self._render_view())
                return False, None, None
            # Keep the applied query but leave the box; Esc/Enter exit it too.
            self.mode = "view"
            self.overlay.update(self._render_view())
            return False, None, None
        if self.mode != "view":
            # Only the browse list supports the temporary search box.
            return False, None, None
        self.mode = "search"
        self._search_caret = len(self._search_query)
        self.log_entry(
            "notes_mode.py__toggle_search",
            query=self._search_query,
            browse_filter_active=self._any_filter_active(),
        )
        self.overlay.update(self._render_view())
        return False, None, None

    def _apply_search(self, entries: list[NoteEntry]) -> list[NoteEntry]:
        """Narrow entries by the active Ctrl+F query, if any.

        Matches case- and accent-insensitively against the note text, its
        project name, and every tag label. An empty query returns the entries
        unchanged so the S browse filter stays in effect on its own.

        Args:
            entries: Entries already filtered by the S browse filter.

        Returns:
            The subset whose searchable text contains the normalized query.
        """
        if not self._search_query:
            return entries
        query = _normalize(self._search_query)
        tags_by_id = {tag.id: tag.name for tag in self._tags}
        projects_by_id = {project.id: project.name for project in self._projects}

        def matches(entry: NoteEntry) -> bool:
            project_name = projects_by_id.get(entry.project or "") or ""
            tag_names = " ".join(
                tags_by_id.get(tag_id, "") for tag_id in entry.tags
            )
            haystack = _normalize(" ".join([entry.text, project_name, tag_names]))
            return query in haystack

        return [entry for entry in entries if matches(entry)]

    @staticmethod
    def _filter_model_choices() -> tuple[tuple[str, str], ...]:
        """Return deduplicated (label, model_id) rows for the model filter."""
        seen: set[str] = set()
        rows: list[tuple[str, str]] = []
        for models in MODEL_CATALOGS.values():
            for option in models:
                if option.model_id in seen:
                    continue
                seen.add(option.model_id)
                rows.append((option.label, option.model_id))
        return tuple(rows)

    @staticmethod
    def _filter_effort_choices() -> tuple[tuple[str, str], ...]:
        """Return deduplicated (label, effort) rows for the effort filter."""
        seen: set[str] = set()
        rows: list[tuple[str, str]] = []
        for label, _flag in _AGENT_EFFORTS:
            if label not in seen:
                seen.add(label)
                rows.append((label, label))
        # Collect every level across the per-model ladders (deduped); a model
        # only contributes the levels it actually supports.
        for _model, _rows in _AGENT_MODEL_EFFORTS.items():
            for label, _flag in _rows:
                if label not in seen:
                    seen.add(label)
                    rows.append((label, label))
        return tuple(rows)

    def _load_applied_filters_from_store(self) -> None:
        """Load persisted browse filters and apply them to the active list.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        state = self.store.read_browse_filters()
        sets = state.as_sets()
        self._project_filter = sets["projects"]
        self._group_filter = sets["groups"]
        self._tag_filter = sets["tags"]
        self._harness_filter = sets["harness"]
        self._model_filter = sets["model"]
        self._effort_filter = sets["effort"]
        self.log_entry(
            "notes_mode.py__load_applied_filters_from_store",
            projects=sorted(self._project_filter),
            groups=sorted(self._group_filter),
            tags=sorted(self._tag_filter),
            harness=sorted(self._harness_filter),
            model=sorted(self._model_filter),
            effort=sorted(self._effort_filter),
        )
        print(None)

    def _persist_applied_filters(self) -> None:
        """Write the applied browse filters back to ``notes.json``.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        state = BrowseFilterState.from_sets(
            {
                "projects": self._project_filter,
                "groups": self._group_filter,
                "tags": self._tag_filter,
                "harness": self._harness_filter,
                "model": self._model_filter,
                "effort": self._effort_filter,
            }
        )
        self.store.write_browse_filters(state)
        print(None)

    def _begin_filter_draft(self) -> None:
        """Snapshot the applied browse filters into the in-menu draft.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._filter_draft = {
            "projects": set(self._project_filter),
            "groups": set(self._group_filter),
            "tags": set(self._tag_filter),
            "harness": set(self._harness_filter),
            "model": set(self._model_filter),
            "effort": set(self._effort_filter),
        }
        print(None)

    def _commit_filter_draft(self) -> None:
        """Promote the in-menu draft to the applied browse filters.

        Parameters: self - controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._project_filter = set(self._filter_draft["projects"])
        self._group_filter = set(self._filter_draft["groups"])
        self._tag_filter = set(self._filter_draft["tags"])
        self._harness_filter = set(self._filter_draft["harness"])
        self._model_filter = set(self._filter_draft["model"])
        self._effort_filter = set(self._filter_draft["effort"])
        print(None)

    def _filter_set_for_category(self, category: str, *, draft: bool = False) -> set[str]:
        """Return the applied or in-menu draft filter set for ``category``.

        Parameters: self - controller; category - filter dimension; draft - use pending choices.
        Returns: selected IDs.
        """
        print(f"self={object.__repr__(self)} category={category} draft={draft}")
        if draft:
            result = self._filter_draft[category]
            print("result=<private>")
            return result
        result = {
            "projects": self._project_filter,
            "groups": self._group_filter,
            "tags": self._tag_filter,
            "harness": self._harness_filter,
            "model": self._model_filter,
            "effort": self._effort_filter,
        }[category]
        print("result=<private>")
        return result

    def _filter_rows_for_category(self, category: str) -> list[tuple[str, str, str]]:
        """Return ``(row_id, label, kind)`` rows for the active filter category.

        ``kind`` is ``"clear"`` for the all-notes row, ``"none"`` for the unset
        agent-metadata row, or ``"item"`` for a selectable value.
        """
        if category == "projects":
            return [
                ("", "✻ all notes", "clear"),
                (FILTER_NONE, "∅ none (untagged)", "none"),
                *[(p.id, p.name, "item") for p in self._projects],
            ]
        if category == "groups":
            return [
                ("", "✻ all notes", "clear"),
                (FILTER_NONE, "∅ none (untagged)", "none"),
                *[(g.id, g.name, "item") for g in self._groups],
            ]
        if category == "tags":
            return [
                ("", "✻ all notes", "clear"),
                (FILTER_NONE, "∅ none (untagged)", "none"),
                *[(t.id, t.name, "item") for t in self._tags],
            ]
        if category == "harness":
            return [
                ("", "✻ all notes", "clear"),
                (FILTER_NONE, "∅ none (unset)", "none"),
                *[(value, label, "item") for label, value in _AGENT_CLIS],
            ]
        if category == "model":
            return [
                ("", "✻ all notes", "clear"),
                (FILTER_NONE, "∅ none (unset)", "none"),
                *[(model_id, label, "item") for label, model_id in self._filter_model_choices()],
            ]
        if category == "effort":
            return [
                ("", "✻ all notes", "clear"),
                (FILTER_NONE, "∅ none (unset)", "none"),
                *[(effort, label, "item") for label, effort in self._filter_effort_choices()],
            ]
        return []



    def _toggle_filter_row(
        self,
        category: str,
        row_id: str,
        kind: str,
        *,
        ensure_present: bool = False,
    ) -> None:
        """Toggle a row in the active filter dimension.

        Parameters: self - controller; category - filter dimension; row_id - filter row; kind - row type; ensure_present - force selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} category={category} row_id=<private> kind={kind} ensure_present={ensure_present}")
        if kind == "clear":
            self._set_filter_for_category(category, set(), draft=True)
            print(None)
            return
        active = self._filter_set_for_category(category, draft=True)
        if row_id in active and not ensure_present:
            active.discard(row_id)
        else:
            active.add(row_id)
        print(None)

    def _set_filter_for_category(
        self, category: str, values: set[str], *, draft: bool = False
    ) -> None:
        """Replace the applied or in-menu draft filter set for one dimension.

        Parameters: self - controller; category - filter dimension; values - selected IDs; draft - use pending choices.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} category={category} values=<private> draft={draft}")
        values = set(values)
        if draft:
            self._filter_draft[category] = values
            print(None)
            return
        if category == "projects":
            self._project_filter = values
        elif category == "groups":
            self._group_filter = values
        elif category == "tags":
            self._tag_filter = values
        elif category == "harness":
            self._harness_filter = values
        elif category == "model":
            self._model_filter = values
        elif category == "effort":
            self._effort_filter = values
        print(None)

    def _apply_filters(self) -> RouteDecision:
        """Apply every active filter dimension and return to the browse list.

        Parameters: self - controller.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        self._commit_filter_draft()
        self._projects = self.store.read_projects()
        self._groups = self.store.read_groups()
        self._tags = self.store.read_tags()
        self._persist_applied_filters()
        self.log_entry(
            "notes_mode.py__apply_filters",
            projects=sorted(self._project_filter),
            groups=sorted(self._group_filter),
            tags=sorted(self._tag_filter),
            harness=sorted(self._harness_filter),
            model=sorted(self._model_filter),
            effort=sorted(self._effort_filter),
        )
        self.mode = "view"
        self.list_kind = "active"
        self._reload_active_lists()
        total = len(self.notes)
        self.revealed = min(PAGE_SIZE, total) if self.paginated else total
        self.cursor = 0
        self.expanded = False
        self.overlay.update(self._render_view())
        result = False, None, None
        print(result)
        return result

    def _clear_all_filters(self) -> RouteDecision:
        """Clear every browse-list filter dimension and reopen the list.

        Parameters: self - controller.
        Returns: routing decision for the triggering key.
        """
        print(f"self={object.__repr__(self)}")
        self._filter_draft = {category: set() for category in FILTER_CATEGORIES}
        result = self._apply_filters()
        print("result=<private>")
        return result


    def _load_persisted_workspace_filter_modes(self) -> dict[int, bool]:
        """Load saved per-desktop Ctrl+W choices without breaking startup.

        A store that predates persistence simply has no reader/key yet. Any
        read problem degrades to no remembered views so the browse list always
        opens; toggling can still write new state afterwards.
        """
        reader = getattr(self.store, "read_workspace_filter_modes", None)
        if reader is None:
            return {}
        try:
            return dict(reader())
        except (OSError, ValueError) as error:
            self.log_entry(
                "notes_mode.py__load_persisted_workspace_filter_modes",
                error=str(error),
            )
            return {}

    def _persist_workspace_filter_modes(self) -> None:
        """Save the current per-desktop Ctrl+W choices, best effort.

        Persistence must never break the chord the user just pressed: a failed
        store write only costs the setting across the next app restart.
        """
        writer = getattr(self.store, "write_workspace_filter_modes", None)
        if writer is None:
            return
        try:
            writer(self._workspace_filter_modes)
        except (OSError, ValueError) as error:
            self.log_entry(
                "notes_mode.py__persist_workspace_filter_modes",
                error=str(error),
            )

    def _refresh_workspace_filter(self) -> None:
        """Re-resolve the workspace filter when the overlay opens.

        The chosen view is remembered *per workspace* in
        ``_workspace_filter_modes``, so opening the overlay restores whatever
        was last set on the desktop it opens on: leaving Ctrl+Shift+W on at
        workspace 2 and reopening at workspace 5 gives workspace 5 its own
        setting (usually off), not workspace 2's. The project assignments may
        also have changed in between, so the resolved view is always recomputed
        rather than reused. A failing desktop lookup falls back to no filter
        instead of filtering against a stale workspace, and deliberately leaves
        the remembered map untouched so the setting returns with the desktop.
        """
        workspace = current_workspace(logger=self.logger)
        # Cache the desktop for the whole open session: the workspace cannot
        # change while the overlay holds its grab, so the In Progress pinning
        # reuses this instead of querying the desktop on every list rebuild.
        self._session_workspace = workspace
        if workspace is None:
            if self._workspace_filter_modes:
                self.log_entry("notes_mode.py__workspace_filter_lost_workspace")
        elif (
            workspace not in self._workspace_filter_modes
            and self._trello_binding(workspace) is not None
        ):
            # A Trello-bound workspace is always in workspace-filter view: the
            # board is the workspace's list, so notes from other desktops must
            # never mix into it.
            self._workspace_filter_modes[workspace] = False
            self.log_entry(
                "notes_mode.py__workspace_filter_forced_trello",
                workspace=workspace,
            )
        if workspace is None or workspace not in self._workspace_filter_modes:
            self._workspace_filter_active = False
            self._workspace_filter = set()
            self._workspace_filter_workspace = None
            self._workspace_filter_include_unprojected = False
            return
        include_unprojected = self._workspace_filter_modes[workspace]
        self._workspace_filter_active = True
        self._workspace_filter_include_unprojected = include_unprojected
        self._workspace_filter_workspace = workspace
        self._workspace_filter = self._workspace_project_ids(
            workspace,
            include_unprojected=include_unprojected,
        )
        self.log_entry(
            "notes_mode.py__refresh_workspace_filter",
            workspace=workspace,
            project_ids=sorted(self._workspace_filter),
            include_unprojected=include_unprojected,
        )

    def _pin_current_workspace_in_progress(self) -> None:
        """Sort this desktop's In Progress tasks to the top of the block.

        The In Progress list mixes every desktop's work, so the tasks belonging
        to the workspace the user is actually on can sit anywhere in it. This
        reorders :attr:`in_progress_entries` so those tasks lead the block —
        their relative order (and every other task's) is preserved, nothing is
        hidden — and records how many of them there are in
        ``_workspace_top_count`` so the renderer can close the run with the
        dashed workspace rule.

        The pinning is skipped, leaving the store order untouched and the count
        at 0, when it would say nothing: while a workspace filter chord (Ctrl+W
        / Ctrl+Shift+W) is on, because then every visible row already belongs to
        this desktop; when the desktop the overlay opened on could not be identified; when it
        has no assigned projects; and when the split is degenerate (no task or
        every task matches), because a rule at the very top or the very bottom
        of the block separates nothing.
        """
        self._workspace_top_count = 0
        if self._workspace_filter_active:
            return
        if not self.in_progress_entries:
            return
        workspace = self._session_workspace
        if workspace is None:
            self.log_entry("notes_mode.py__workspace_top_no_workspace")
            return
        project_ids = self._workspace_project_ids(
            workspace, include_unprojected=False
        )
        project_ids = {
            project_id
            for project_id in project_ids
            if project_id != self._WORKSPACE_FILTER_MATCH_NOTHING
        }
        if not project_ids:
            return
        top = [
            entry
            for entry in self.in_progress_entries
            if entry.project in project_ids
        ]
        rest = [
            entry
            for entry in self.in_progress_entries
            if entry.project not in project_ids
        ]
        if not top or not rest:
            return
        self.in_progress_entries = top + rest
        self._workspace_top_count = len(top)
        self.log_entry(
            "notes_mode.py__workspace_top_pinned",
            workspace=workspace,
            pinned=len(top),
            rest=len(rest),
        )

    def _apply_workspace_filter(self, entries: list[NoteEntry]) -> list[NoteEntry]:
        """Restrict entries to the current workspace's assigned projects.

        Active only while either workspace-filter chord is on. It is a hard
        visibility wall: it applies before both the S browse filters and the
        Ctrl+F search so notes from other workspaces never leak into this one.
        The Ctrl+Shift+W variant adds FILTER_NONE; plain Ctrl+W does not.
        """
        if not self._workspace_filter_active or not self._workspace_filter:
            return entries
        return filter_browse_entries(
            entries,
            project_filter=self._workspace_filter,
            group_filter=set(),
            tag_filter=set(),
            harness_filter=set(),
            model_filter=set(),
            effort_filter=set(),
            groups=[],
            exclude_daily=False,
        )

    def _toggle_workspace_filter(self, *, include_unprojected: bool) -> RouteDecision:
        """Toggle one of the workspace-filter views on the browse list.

        Plain Left Ctrl+W shows only notes tagged to projects assigned to the
        current workspace. Left Ctrl+Shift+W uses the same workspace wall but
        includes notes with no project tag. Pressing the active chord again
        resets the restriction; pressing the other chord switches views. When
        the desktop cannot be identified the chord is swallowed and the list
        stays unfiltered.

        Whatever the press settles on is stored against the current workspace
        in ``_workspace_filter_modes``, so the setting is remembered per
        desktop rather than globally. The desktop is re-read on every press
        rather than trusting the resolved view, because a parked session can be
        resumed on a different workspace than the one it was resolved for;
        keying the toggle off stale state let a press on one desktop turn the
        filter off on another.
        """
        workspace = current_workspace(logger=self.logger)
        if workspace is None:
            self.log_entry("notes_mode.py__workspace_filter_no_workspace")
            self.overlay.update(self._render_view())
            return False, None, None
        bound = self._trello_binding(workspace) is not None
        if (
            self._workspace_filter_modes.get(workspace, None) == include_unprojected
            and not bound
        ):
            del self._workspace_filter_modes[workspace]
            self._workspace_filter_active = False
            self._workspace_filter = set()
            self._workspace_filter_workspace = None
            self._workspace_filter_include_unprojected = False
            self.log_entry(
                "notes_mode.py__workspace_filter_off",
                workspace=workspace,
                include_unprojected=include_unprojected,
            )
            self._persist_workspace_filter_modes()
        else:
            self._workspace_filter_modes[workspace] = include_unprojected
            self._workspace_filter_active = True
            self._workspace_filter_include_unprojected = include_unprojected
            self._workspace_filter_workspace = workspace
            self._workspace_filter = self._workspace_project_ids(
                workspace,
                include_unprojected=include_unprojected,
            )
            self.log_entry(
                "notes_mode.py__workspace_filter_on",
                workspace=workspace,
                project_ids=sorted(self._workspace_filter),
                include_unprojected=include_unprojected,
            )
            self._persist_workspace_filter_modes()
        self.mode = "view"
        self._reload_active_lists()
        total = len(self.notes)
        self.revealed = min(PAGE_SIZE, total) if self.paginated else total
        self.cursor = 0
        self.expanded = False
        self.overlay.update(self._render_view())
        return False, None, None
