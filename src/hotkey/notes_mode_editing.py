"""Inline text editing and compose saving for the notes overlay.

Covers editing a note in place inside the open list (with the multi-line
affordance and metadata hotkeys the inline editor accepts), recovering a
note after a failed external edit, and persisting a composed draft into the
right collection.
"""

from __future__ import annotations

import sys
import uuid

from evdev import (
    ecodes,
)
from ..overlay.notes_display import (
    note_extra_line_count,
    note_extra_lines,
)
from .notes_keymap import (
    BENCH_REVEAL_KEYCODE,
    CHRONOTYPE_SORT_KEYCODE,
    LAST_EDITED_KEYCODE,
    MODEL_CYCLE_BACK_KEYCODE,
    MODEL_CYCLE_FWD_KEYCODE,
    MODEL_PROVIDER_BACK_KEYCODE,
    MODEL_PROVIDER_FWD_KEYCODE,
    PRIORITY_KEYS,
    REASONING_EFFORT_DOWN_KEYCODE,
    REASONING_EFFORT_UP_KEYCODE,
    TIMELINE_CYCLE_NEXT_KEYCODE,
    TIMELINE_CYCLE_PAST_KEYCODE,
    _ALT_DIGIT_SLOTS,
    _PROJECT_DIGIT_SLOTS,
    project_quick_assign_slot,
)
from .notes_mode_constants import (
    RouteDecision,
)


class NotesEditingMixin:
    """Inline note editing and compose persistence."""

    def _edit_selected(self, is_history: bool) -> RouteDecision:
        """Edit the selected note's text inline, in place, within the open list.

        The whole notes list stays on screen; only the highlighted row turns
        into a live multi-line text editor (📝). Shift+Enter inserts a line
        break, the arrows move the caret, and Enter/Esc save the text and stop
        editing — the note is never lifted into a separate compose box, so the
        surrounding notes remain visible the entire time. Metadata is edited
        with the same universal, typing-safe keymap the list uses, but under a
        modifier so number/letter keys still type text: Ctrl+H/M/L priority,
        LCtrl/RCtrl+digit project slot (1–10 / 11–20), Super+digit agent-preset
        (model) slot, Alt+digit tag slot, Alt+K/L model, Alt+I/O provider,
        Alt+,/. effort. The text is saved by stable id
        (:meth:`NotesStore.update_text_by_id`) so it survives the list re-sorting
        when metadata changes mid-edit.
        Parameters: self - controller; is_history - select the history collection.
        Returns: swallowed routing decision.
        """
        print(f"self={object.__repr__(self)} is_history={is_history}", file=sys.stderr)
        if not self.notes:
            print((False, None, None), file=sys.stderr)
            return False, None, None
        index = min(self.cursor, len(self.notes) - 1)
        if is_history:
            self._editing_store = self._aux_store()
            self._editing_index = index
            target = self.entries[index]
        else:
            section = self._cursor_section()
            self._editing_store = self._store_for_section(section)
            self._editing_index = self._store_index(index)
            target = self._entry_at_unified_index(index)
            if target is None:
                print((False, None, None), file=sys.stderr)
                return False, None, None
        self._editing_note_id = target.id
        self._editor.reset(target.text)
        drafts = getattr(self.store, "drafts", None)
        if drafts is not None:
            drafts.restore(self._editor, note_id=target.id)
        self.mode = "text_edit"
        self.log_entry(
            "notes_mode.py__edit_selected", index=index, is_history=is_history
        )
        self.overlay.update(self._render_view())
        print((False, None, None), file=sys.stderr)
        return False, None, None

    def _apply_text_edit_metadata_key(
        self,
        code: int,
        ctrl_down: bool,
        alt_down: bool,
        meta_down: bool,
        left_ctrl_down: bool | None = None,
        right_ctrl_down: bool = False,
    ) -> RouteDecision | None:
        """Apply an inline-edit metadata hotkey to the note under the cursor.

        The keymap mirrors the browse list's instant operations but every entry
        is modifier-guarded so it never collides with typing note text:

            Ctrl+H/M/L           set/clear priority
            LCtrl+1-0            assign/clear project in slots 1–10
            RCtrl+1-0            assign/clear project in slots 11–20
            Super+1-0            apply/clear the agent preset (model) in that slot
            Alt+1-0              assign/clear the tag in that slot
            Alt+K / Alt+L        step the agent model back / forward
            Alt+I / Alt+O        step the provider back / forward
            Alt+, / Alt+.        nudge the reasoning effort down / up

        Args:
            code: The pressed key code.
            ctrl_down: Whether Ctrl is held.
            alt_down: Whether Alt is held.
            meta_down: Whether Super/Meta is held.
            left_ctrl_down: Whether Left Ctrl is held (project bank 1–10);
                omitted callers infer it from Ctrl/Right Ctrl.
            right_ctrl_down: Whether Right Ctrl is held (project bank 11–20).

        Returns:
            The route decision when a metadata key was handled, otherwise
            ``None`` so the caller falls through to text editing.
        """
        # Super+digit → agent-preset/model slot (kept off Shift+digit, which
        # types "!" "@" … into the note text).
        if meta_down and not ctrl_down and not alt_down and code in _PROJECT_DIGIT_SLOTS:
            return self._apply_agent_preset_by_slot(_PROJECT_DIGIT_SLOTS[code])
        if ctrl_down and not alt_down and not meta_down:
            if code in PRIORITY_KEYS:
                # Single-fire (no sweep_code) so a held Ctrl+H cannot ripple the
                # priority onto neighbouring notes while editing text.
                return self._set_selected_priority(PRIORITY_KEYS[code])
            if code in _PROJECT_DIGIT_SLOTS:
                left_ctrl = (
                    ctrl_down and not right_ctrl_down
                    if left_ctrl_down is None
                    else left_ctrl_down
                )
                slot = project_quick_assign_slot(
                    _PROJECT_DIGIT_SLOTS[code],
                    left_ctrl_down=left_ctrl,
                    right_ctrl_down=right_ctrl_down,
                )
                self.logger.info(
                    "notes_mode.py:text_edit_project_slot_bank",
                    digit_slot=_PROJECT_DIGIT_SLOTS[code],
                    absolute_slot=slot,
                    left_ctrl=left_ctrl,
                    right_ctrl=right_ctrl_down,
                )
                return self._assign_project_by_slot(slot, code)
        if alt_down and not ctrl_down and not meta_down:
            if code in _ALT_DIGIT_SLOTS:
                return self._assign_tag_by_slot(_ALT_DIGIT_SLOTS[code], code)
            if code in (MODEL_CYCLE_BACK_KEYCODE, MODEL_CYCLE_FWD_KEYCODE):
                direction = "back" if code == MODEL_CYCLE_BACK_KEYCODE else "forward"
                return self._cycle_selected_model(direction)
            if code in (MODEL_PROVIDER_BACK_KEYCODE, MODEL_PROVIDER_FWD_KEYCODE):
                direction = (
                    "back" if code == MODEL_PROVIDER_BACK_KEYCODE else "forward"
                )
                return self._skip_selected_provider(direction)
            if code in (REASONING_EFFORT_DOWN_KEYCODE, REASONING_EFFORT_UP_KEYCODE):
                direction = "down" if code == REASONING_EFFORT_DOWN_KEYCODE else "up"
                return self._nudge_selected_reasoning_effort(direction)
        return None

    def _selected_note_extra_lines(self) -> int:
        """Return how many lines follow the first in the selected note."""
        if not self.notes:
            return 0
        index = min(self.cursor, len(self.notes) - 1)
        return note_extra_line_count(self.notes[index])

    def _append_multiline_affordance(
        self, lines: list[str], index: int, *, is_history: bool
    ) -> None:
        """Append expanded multiline body lines below the selected row."""
        if index != self.cursor:
            return
        text = self.notes[index]
        if note_extra_line_count(text) <= 0:
            return
        if self.multiline_expanded:
            for line in note_extra_lines(text):
                lines.append(f"  {line}")

    def _empty_keep_keys(self) -> set[int]:
        """Return keys that keep an empty list open instead of closing it.

        Returns:
            The set of key codes that should be handled (view switching, or
            composing from the active list) even when the list has no entries.
        """
        # F10 switches views from anywhere, so it keeps every empty list open —
        # including the empty last-edited view itself, whose hint promises
        # "F10/← back".
        if self.list_kind in ("history", "done"):
            return {
                ecodes.KEY_HOME,
                ecodes.KEY_LEFT,
                ecodes.KEY_PAGEDOWN,
                ecodes.KEY_ESC,
                ecodes.KEY_BACKSPACE,
                ecodes.KEY_D,
                ecodes.KEY_C,
                LAST_EDITED_KEYCODE,
                CHRONOTYPE_SORT_KEYCODE,
            }
        if self.list_kind == "daily":
            # An empty daily list (all done, or none) still backs out cleanly.
            return {
                ecodes.KEY_LEFT,
                ecodes.KEY_HOME,
                ecodes.KEY_D,
                ecodes.KEY_C,
                ecodes.KEY_ESC,
                ecodes.KEY_BACKSPACE,
                LAST_EDITED_KEYCODE,
                CHRONOTYPE_SORT_KEYCODE,
            }
        # S keeps an empty list open so the filter can be cleared even when the
        # active filter currently hides every note. P opens the projects menu
        # and its GitHub activity log even when there is no selected note.
        # C opens the calendar even when there are no notes to browse. Q / W
        # cycle the pinned timeline window so an empty list still shows titled
        # empty frames while stepping.
        # F7 reveals the bench from an empty active list too — benching every
        # task is exactly the case where the reveal toggle has to stay reachable.
        return {
            ecodes.KEY_LEFT,
            ecodes.KEY_HOME,
            ecodes.KEY_PAGEDOWN,
            BENCH_REVEAL_KEYCODE,
            ecodes.KEY_S,
            ecodes.KEY_G,
            ecodes.KEY_M,
            ecodes.KEY_D,
            ecodes.KEY_C,
            ecodes.KEY_P,
            LAST_EDITED_KEYCODE,
            CHRONOTYPE_SORT_KEYCODE,
            TIMELINE_CYCLE_PAST_KEYCODE,
            TIMELINE_CYCLE_NEXT_KEYCODE,
        }

    def _recover_selected(self) -> RouteDecision:
        """Move the selected used/done note back to the active notes collection."""
        aux_store = self._aux_store()
        if not self.entries or aux_store is None:
            return False, None, None
        index = min(self.cursor, len(self.entries) - 1)
        target = self.entries[index]
        self.log_entry(
            "notes_mode.py__recover_selected", index=index, note_id=target.id
        )
        aux_store.move_at_to(index, "current_notes")
        self._refresh_after_mutation(is_history=True)
        return False, None, None

    def _save_compose(self, *, send_to_agent: bool = False) -> RouteDecision:
        """Persist a new note, or replace an edit and return to its source menu.

        Args:
            send_to_agent: When ``True`` (Alt+Enter) the saved note is handed to
                the browse list's agent-send flow instead of closing the
                overlay: a fully configured note insta-launches, anything else
                opens the interactive selector. Brain dumps ignore the flag —
                a dump has no single note to send.

        Returns:
            A route decision swallowing the key; the send flow's decision when
            ``send_to_agent`` reached an agent path.
        """
        note = self._editor.buffer
        self.log_entry(
            "notes_mode.py__save_compose", note=note, send_to_agent=send_to_agent
        )
        edited = None
        added = False
        note_id: str | None = None
        editing_store = self._editing_store
        editing_index = self._editing_index
        if note.strip():
            if editing_store is not None and editing_index is not None:
                edited = editing_store.update_text_and_metadata_at(
                    editing_index,
                    note,
                    multiline=True,
                    deadline=self._deadline_value,
                    event_date=self._event_value,
                    notify_before=self._notify_before_value,
                    notify=self._compose_notify,
                    priority=self._compose_priority,
                    project=self._compose_project,
                    daily=self._compose_daily,
                    tags=self._compose_tags,
                    agent_harness=self._compose_agent_harness,
                    agent_model=self._compose_agent_model,
                    agent_effort=self._compose_agent_effort,
                    night_mode=self._compose_night_mode,
                    cannot_one_agent=self._compose_cannot_one_agent,
                    schedule_duration=self._schedule_value,
                    images=self._compose_images,
                )
            elif self._brain_dump:
                self._save_brain_dump(note)
                self._compose_images = []
                self.reset()
                return False, None, None
            else:
                quick_in_progress = (
                    self._todo_quick and self.in_progress_store is not None
                )
                target_store = (
                    self.in_progress_store if quick_in_progress else self.store
                )
                if self._todo_quick and self.in_progress_store is None:
                    self.log_entry(
                        "notes_mode.py__save_compose_in_progress_unavailable",
                    )
                # On a Trello-bound desktop a plain new note becomes a card on
                # that board instead of a row in notes.json.
                if not quick_in_progress and self._trello_push_note(note):
                    self._compose_images = []
                    self.reset()
                    return False, None, None
                # A stable id is generated up front so an Alt+Enter send can
                # find this exact note again after the list reloads, instead of
                # re-matching on text (which duplicates would break).
                note_id = str(uuid.uuid4())
                added = target_store.add(
                    note,
                    note_id=note_id,
                    multiline=True,
                    deadline=self._deadline_value,
                    event_date=self._event_value,
                    notify_before=self._notify_before_value,
                    notify=self._compose_notify,
                    priority=self._compose_priority,
                    project=self._compose_project,
                    daily=self._compose_daily,
                    tags=self._compose_tags,
                    agent_harness=self._compose_agent_harness,
                    agent_model=self._compose_agent_model,
                    agent_effort=self._compose_agent_effort,
                    night_mode=self._compose_night_mode,
                    cannot_one_agent=self._compose_cannot_one_agent,
                    pinned=self._compose_pinned,
                    schedule_duration=self._schedule_value,
                    images=self._compose_images,
                )
                if quick_in_progress and added:
                    newest = self.in_progress_store.read_newest_first()
                    if newest:
                        saved_text = newest[0]
                        for entry in self.in_progress_store.read_entries_sorted():
                            if entry.text == saved_text:
                                self._notify_in_progress(entry)
                                break
        if edited is not None and editing_store is not None:
            self._compose_images = []
            self._return_to_edited_view(editing_store, edited.id)
            if send_to_agent:
                return self._send_saved_note_to_agent(edited.id)
            return False, None, None
        if note.strip() and added:
            self._compose_images = []
            if send_to_agent and note_id is not None:
                return self._send_saved_note_to_agent(note_id)
        self.reset()
        return False, None, None
