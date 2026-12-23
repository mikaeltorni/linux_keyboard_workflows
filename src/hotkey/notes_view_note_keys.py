"""Browse-list keys that open, schedule, launch, copy, or flag the selected note.

Each handler either returns the routing decision for the key press or
``UNHANDLED``, which lets the next handler in the browse-list order try it.
"""

from __future__ import annotations

from ..lazy_facade import facade_loader
from .notes_key_routing import UNHANDLED

_facade = facade_loader(__package__, "notes_mode_input")


def open_images_or_export(self, key):
    """Paste or open images, or export the project notes.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Image paste intentionally uses Ctrl+Shift+V so the existing Ctrl+V
    # text-note paste and the note editor remain intact. Plain V is
    # reserved for vibe mode (projects submenu) and no longer opens the
    # event editor here.
    if key.ctrl_down and key.shift_down and key.code == _facade().ecodes.KEY_V:
        return self._open_images_for_selected(key.is_history, paste_clipboard=True)
    # Main browse list: I / Ctrl+I export the selected note's project
    # (LLM compress / full raw history). Shift+I keeps the card image
    # manager. Untagged notes without a single project filter still use
    # plain I for images so the old path is not fully removed.
    if key.code == _facade().ecodes.KEY_I and not key.alt_down:
        if key.shift_down and not key.ctrl_down:
            return self._open_images_for_selected(key.is_history)
        export_project = self._resolve_export_project()
        if export_project is not None:
            self.logger.info(
                "notes_mode.py:view_export_project",
                project_id=export_project.id,
                project_name=export_project.name,
                compress=not key.ctrl_down,
                full_history=bool(key.ctrl_down),
            )
            return self._export_project_notes(
                export_project,
                compress=not key.ctrl_down,
                full_history=bool(key.ctrl_down),
            )
        if not key.ctrl_down:
            return self._open_images_for_selected(key.is_history)
    return UNHANDLED


def edit_note_time(self, key):
    """Edit the event, deadline, or schedule of the selected note.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Plain T opens the inline time editor (deadline or notify-before
    # offset); Ctrl+T removes the configured time again straight from the
    # list, mirroring the compose editor. Plain N is an additional shortcut
    # for entering a deadline on a note that has neither a deadline nor an
    # event date; timed notes retain N's notification-bell toggle.
    if not key.is_history and key.code == _facade().ecodes.KEY_T and not key.ctrl_down and not key.alt_down:
        return self._enter_time_editor()
    if not key.is_history and key.ctrl_down and key.code == _facade().ecodes.KEY_T:
        return self._remove_time()
    # Ctrl+V adds a new note from the current clipboard text after a
    # confirmation. It must run before the plain-KEY_V event-editor handler
    # so the modifier is honoured.
    if key.is_active and key.ctrl_down and key.code == _facade().ecodes.KEY_V:
        return self._paste_from_clipboard()
    if not key.is_history and key.code == _facade().ecodes.KEY_E and not key.ctrl_down and not key.alt_down:
        # Plain E opens the inline event editor. V is reserved for vibe
        # mode (projects submenu) and must not open the event editor, so
        # it is no longer a compatibility alias here.
        return self._enter_event_editor()
    # Plain Y toggles the inline schedule editor on the selected note. With
    # no schedule it starts one at 01:00:00 (matching the compose editor);
    # with a schedule it clears it. The editor itself handles Alt+arrow
    # field/value edits and Delete clears, mirroring the T/V inline editors.
    # Ctrl+Y removes a configured schedule straight from the list.
    if not key.is_history and key.code == _facade().ecodes.KEY_Y and not key.ctrl_down and not key.alt_down:
        return self._enter_schedule_editor()
    if not key.is_history and key.ctrl_down and key.code == _facade().ecodes.KEY_Y:
        # Ctrl+Y toggles: an unscheduled note gains a 01:00:00 timer (and
        # hops into the Scheduled tab via the editor); a scheduled note is
        # cleared straight from the list, mirroring the compose editor.
        toggle_target = self._entry_at_unified_index(
            min(self.cursor, max(len(self.notes) - 1, 0))
        )
        if (
            toggle_target is not None
            and toggle_target.schedule_duration_value() is None
        ):
            return self._enter_schedule_editor()
        return self._remove_schedule()
    return UNHANDLED


def start_agent_workflow(self, key):
    """Review the backlog, or refine, split, or restore a note.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Ctrl+R re-tries an in-progress note's agent run: a small popup lets
    # the user type extra context, then Enter relaunches the note's stored
    # agent config with the original prompt plus that context. The model
    # can be retuned first via Alt+K/L (and effort via Alt+,/.), which now
    # work on in-progress rows precisely so the retry picks the change up.
    # Only meaningful on in-progress rows; elsewhere the chord is a silent
    # no-op swallow so it never leaks into the OS.
    if (
        key.is_active
        and not key.shift_down
        and key.ctrl_down
        and not key.alt_down
        and key.code == _facade().BACKLOG_REVIEW_KEYCODE
    ):
        return self._open_backlog_review()
    if (
        key.is_active
        and not key.shift_down
        and not key.ctrl_down
        and not key.alt_down
        and key.code == _facade().GOAL_REFINEMENT_KEYCODE
    ):
        return self._start_goal_refinement()
    if (
        key.is_active
        and not key.shift_down
        and not key.ctrl_down
        and not key.alt_down
        and key.code == _facade().TASK_SPLIT_KEYCODE
    ):
        return self._start_task_split()
    # F9 shows the highlighted note's pre-refinement text in a centred popup
    # and restores it on Enter. Unlike F8 it is allowed in every list
    # (including used/done history), because a rewrite can be undone long
    # after the note left the todo block.
    if (
        not key.shift_down
        and not key.ctrl_down
        and not key.alt_down
        and key.code == _facade().ORIGINAL_RESTORE_KEYCODE
    ):
        return self._arm_original_restore()
    return UNHANDLED


def retry_or_schedule_reset(self, key):
    """Retry an agent turn, or arm the usage-limit reset.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Ctrl+Shift+R reopens every in-progress session through the same
    # project-workspace placement path as Enter. It must run before the
    # plain Ctrl+R retry prompt so the Shift chord is honoured.
    if (
        key.is_active
        and key.ctrl_down
        and key.shift_down
        and not key.alt_down
        and key.code == _facade().ecodes.KEY_R
    ):
        return self._open_all_in_progress_sessions()
    if (
        not key.is_history
        and key.ctrl_down
        and not key.shift_down
        and not key.alt_down
        and key.code == _facade().ecodes.KEY_R
    ):
        return self._enter_retry_prompt()
    # Plain R arms the selected note to fire the minute after its coding
    # agent's rate-limit next resets (data read from the agentic-cli-status
    # taskbar snapshot); pressing R again disarms it. Only offered when the
    # reset-schedule provider is wired — otherwise R is inert and hidden.
    if (
        not key.is_history
        and key.code == _facade().ecodes.KEY_R
        and not key.shift_down
        and not key.ctrl_down
        and not key.alt_down
        and self.reset_scheduling_available
    ):
        return self._toggle_reset_schedule()
    return UNHANDLED


def copy_note_or_open_planner(self, key):
    """Copy or duplicate the note, or open a calendar view.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # Ctrl+C copies the selected note's full text to the clipboard and
    # shows a clear confirmation toast, leaving the note in the list.
    # This must run before the plain-KEY_C calendar handler so the
    # modifier is honoured.
    # Ctrl+Alt+C copies the note *and* queues it in the todo list with the
    # robot+stop cannot-one-agent mark: the task is about to be pasted into
    # another harness (Cursor and friends), so it must be tracked here but
    # never launched here. Must run before the plain Ctrl+C copy below.
    if key.ctrl_down and key.alt_down and key.code == _facade().ecodes.KEY_C:
        return self._copy_selected_to_todo(key.is_history)
    if key.ctrl_down and not key.alt_down and key.code == _facade().ecodes.KEY_C:
        return self._copy_selected(key.is_history)
    if key.shift_down and not key.ctrl_down and not key.alt_down and key.code == _facade().PROMPT_COPY_KEYCODE:
        return self._copy_selected_prompt(key.is_history)
    # Ctrl+D duplicates the selected note as a fresh clone kept in the list
    # (active and daily views). It must run before the plain-D daily-view
    # toggle below so the modifier is honoured; in the used/done history
    # views duplication is unsupported and Ctrl+D is a silent no-op swallow.
    if key.ctrl_down and key.code == _facade().ecodes.KEY_D:
        return self._duplicate_selected()
    if key.code == _facade().ecodes.KEY_C:
        return self._enter_calendar()
    # F3 opens the recurring tab from any browse list: the weekly repeat
    # rules plus the instances they produce in the shown week.
    if key.code == _facade().RECURRING_TAB_KEYCODE:
        return self._enter_recurring()
    # Q / W cycle the pinned top event timeline's rolling past/next window
    # (24h steps). Adjacent plain letters, no modifiers — Nordic layouts can
    # press them unshifted. Shift+W / Ctrl+W / Ctrl+Shift+W keep their
    # worktree and workspace-filter chords. Only on the active browse list.
    if (
        key.is_active
        and not key.ctrl_down
        and not key.alt_down
        and not key.shift_down
        and key.code
        in (_facade().TIMELINE_CYCLE_PAST_KEYCODE, _facade().TIMELINE_CYCLE_NEXT_KEYCODE)
    ):
        side = (
            "past"
            if key.code == _facade().TIMELINE_CYCLE_PAST_KEYCODE
            else "next"
        )
        return self._cycle_timeline_window(side)
    return UNHANDLED


def configure_note_flags(self, key):
    """Open the agent editors or toggle a flag on the selected note.

    Parameters: self - controller; key - browse-list key press.
    Returns: the routing decision, or UNHANDLED.
    """
    # u opens the per-note agent configuration editor (harness/model/effort)
    # for the selected todo or in-progress note. It reuses the same selector
    # as the send flow but saves the picks back onto the note instead of
    # launching, so a later Enter can send it straight to that agent.
    if not key.is_history and key.ctrl_down and key.code == _facade().ecodes.KEY_U:
        return self._enter_agent_presets()
    # Ctrl+Shift+M configures which models remain visible to the shared
    # agent selector and Alt+K/L cycle. The Shift modifier is required so
    # plain Ctrl+M stays free to set medium priority in the main list,
    # mirroring the Ctrl+H/M/L priority chord used in the inline editor
    # (and matching Ctrl+H / Ctrl+L, which already set priority here).
    if not key.is_history and key.ctrl_down and key.shift_down and key.code == _facade().ecodes.KEY_M:
        return self._enter_model_catalog()
    if not key.is_history and key.code == _facade().ecodes.KEY_U:
        return self._enter_agent_config_menu()
    if (
        not key.is_history
        and key.code == _facade().ecodes.KEY_N
        and not key.ctrl_down
        and not key.alt_down
    ):
        selected = self._entry_at_unified_index(
            min(self.cursor, max(len(self.notes) - 1, 0))
        )
        if (
            selected is not None
            and selected.deadline_datetime() is None
            and selected.event_date_datetime() is None
        ):
            return self._enter_time_editor()
    if not key.is_history and key.code == _facade().ecodes.KEY_N:
        return self._toggle_selected_notification(sweep_code=key.code)
    # Plain K toggles autonomous night mode on the selected active note:
    # when on, the launched/handed-off agent finishes the work without
    # asking the user any architecture or approach questions. The flag is
    # additive metadata, so the shared notes document is never re-versioned
    # and other worktrees preserve it untouched (see AGENTS.md).
    if not key.is_history and key.code == _facade().ecodes.KEY_K and not key.ctrl_down and not key.alt_down:
        return self._toggle_selected_night_mode(sweep_code=key.code)
    # Ctrl+X toggles the durable "cannot be done with one agent" mark. When
    # set, send-to-agent paths first open a danger-red confirmation. X is
    # unshifted on Nordic ISO and is intentionally not Ctrl+O (easy to
    # confuse with Ctrl+0 = project slot 10 / IRL on this install).
    if (
        not key.is_history
        and key.ctrl_down
        and not key.alt_down
        and not key.shift_down
        and key.code == _facade().CANNOT_ONE_AGENT_KEYCODE
    ):
        return self._toggle_selected_cannot_one_agent(sweep_code=key.code)
    # Plain J toggles pin on the selected active note (todo / in-progress /
    # blocked / scheduled share the active sort key). Pinned notes lead
    # every unpinned note in the same collection; done and archive views
    # never enter this branch (is_history). Additive metadata only.
    if not key.is_history and key.code == _facade().ecodes.KEY_J and not key.ctrl_down and not key.alt_down:
        return self._toggle_selected_pin(sweep_code=key.code)
    return UNHANDLED
