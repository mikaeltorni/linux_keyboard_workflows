"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): aligned.

The facade event_router.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

from typing import Callable
from evdev import InputEvent
from ..hotkey_binding import HotkeyBinding

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "event_router")


def _impl_EventRouter_attach_external_edit_wakeup(self, wakeup: Callable[[], None] | None):
    """Wire the notes controller to wake the hotkey thread after VS Code closes."""
    if self._notes is not None:
        self._notes.set_external_edit_wakeup(wakeup)


def _impl_EventRouter_clear_failed_jobs(self):
    """Forward the taskbar failed-jobs cleanup request to Notes push management.

    Parameters: self - keyboard input dispatcher.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if self._notes is not None:
        self._notes.clear_failed_jobs()
    print(None)


def _impl_EventRouter_drain_external_edit_completion(self):
    """Apply finished Notes workers on the hotkey thread.

    The compatibility method name predates project-prompt generation. VS
    Code edit completion, project-prompt progress, goal-refinement progress
    and task-split results all share the same interceptor wakeup pipe so no
    worker touches the GTK overlay directly.

    Goal refinement must drain here and not only from ``handle``: its
    worker spends minutes in git reads and two OpenRouter calls, and
    without a wakeup-driven drain the overlay keeps repainting only on key
    events, so the bar freezes on whatever percent the last keystroke
    painted (the F8 "stuck at 9% / Reading existing prompt…" hang) even
    though the pipeline already finished.
    """
    if self._notes is not None:
        self._notes.drain_external_edit_completion()
        self._notes.drain_focused_note_refresh()
        self._notes.drain_project_prompt_progress()
        self._notes.drain_goal_refinement_progress()
        self._notes.drain_task_split_progress()
        self._notes.drain_brain_dump_progress()
        self._notes.drain_date_phrase_result()
        self._notes.drain_github_activity_poll_complete()


def _impl_EventRouter_drain_agent_monitor_refresh(self):
    """Apply a queued agent-monitor browse refresh on the hotkey thread."""
    if self._notes is not None:
        self._notes.drain_agent_monitor_refresh()


def _impl_EventRouter__forward(self, event: InputEvent):
    """Forward an event and track its press/release so releases never get stuck.

    A keycode whose press is forwarded to the OS is recorded as held; its
    release clears the record. This lets :meth:`_handle_captured_event`
    recognise releases of keys (e.g. a held AltGr) that were pressed before
    capture began and must be forwarded even while a sequence is active.

    Args:
        event: The evdev key event being forwarded to the OS.

    Returns:
        A decision tuple instructing the caller to forward the event.
    """
    self.log_verbose("event_router.py__forward", event=event)
    self._modifiers.note_forwarded(event)
    return True, None, None


def _impl_EventRouter__capture_character(self, keycode: int):
    """Add a key's character to the capture and act on the matches.

    Parameters: self - router; keycode - the captured key.
    Returns: a decision that completes a binding, flushes the captured keys or waits.
    """
    char = self.translator.keycode_to_char(keycode)
    self._context.captured_keycodes.append(keycode)
    if not char:
        self.log_entry(
            "event_router.py_empty_buffer_charless_flush",
            keycode=keycode,
        )
        return self._flush_captured()

    self._context.buffer += char
    # A newly typed character refilters and reorders the list, so any prior
    # arrow highlight no longer refers to a stable row. Reset to the top hit
    # so the selector is immediately visible on the first row without the
    # user having to press an arrow key first.
    self._context.selection = 0
    matching_bindings = self._matching_bindings()
    # ``§e`` is intentionally reserved for saved-command search only when
    # no configured binding begins with e, preserving existing custom
    # bindings that already claim that prefix.
    if (
        self._context.buffer == "e"
        and not matching_bindings
        and self._saved_command_search is not None
    ):
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        self._context.selection = None
        return self._saved_command_search.enter()
    if self.show_sequence_overlay:
        self.overlay.update(self._render_overlay(matching_bindings))
    if not matching_bindings:
        return self._flush_captured()

    exact_matches = [binding for binding in matching_bindings if binding.sequence == self._context.buffer]
    longer_matches = [binding for binding in matching_bindings if len(binding.sequence) > len(self._context.buffer)]

    if exact_matches and not longer_matches:
        return self._complete_sequence(exact_matches[0])

    return False, None, None


def _impl_EventRouter__arm_focused_prompt_copy(self, title: str, *, session_id: str=''):
    """Show the Enter-confirm prompt for the selected console.

    Parameters: self - key router; title - console title; session_id - hovered ACC id when available.
    Returns: None.
    """
    if not title:
        return
    self._pending_focused_prompt_copy_title = title
    self._pending_prompt_copy_session_id = session_id
    overlay = self._confirm_overlay or self.overlay
    overlay.set_color("rgba(24, 78, 119, 0.95)")
    overlay.show("", centered=True)
    overlay.update(
        f"📋 copy the {'hovered' if session_id else 'focused'} agent prompt to clipboard?  "
        "enter-confirm  esc-cancel"
    )
    self.log_entry("event_router.py__arm_focused_prompt_copy")


def _impl_EventRouter__build_focused_prompt_history(self, prompts: list[str | dict[str, str]], error: str | None):
    """Build conversation rows using the current code merge mode.

    Parameters: self - router; prompts - original transcript turns; error - query failure or None.
    Returns: display rows, message offsets and model metadata row count.
    """
    print(f"self={object.__repr__(self)} prompts={prompts} error={error}")
    lines: list[str] = []
    message_starts: list[int] = []
    settings_rows = 0
    if error:
        lines.append(error)
    elif not prompts:
        lines.append("No user prompts were found for this session.")
    now = _facade().datetime.now(_facade().timezone.utc)
    previous_role: str | None = None
    for turn in prompts:
        prompt = turn if isinstance(turn, str) else turn["text"]
        role = "user" if isinstance(turn, str) else turn["role"]
        # A finish header and its following reply form one visual block
        # and one navigation stop, with their existing colors intact.
        if not (previous_role == "work" and role == "agent"):
            if lines:
                lines.append("")
            message_starts.append(len(lines))
        if isinstance(turn, dict) and role == "work":
            settings: list[str] = []
            model = turn.get("model")
            if isinstance(model, str) and model.strip():
                option = _facade().model_option_for("ca", model)
                settings.append(" ".join((option.label if option else model).split()))
            effort = turn.get("effort")
            if isinstance(effort, str) and effort.strip():
                settings.append(" ".join(effort.split()))
            if settings:
                settings_rows += 1
                prompt = f"{prompt} | {' '.join(settings)}"
        side = "\t" if role == "user" else ""
        marker = (
            _facade().HISTORY_USER_ROW_MARKER if role == "user"
            else _facade().HISTORY_FINISH_ROW_MARKER if role == "work" else ""
        )
        lines.extend(_facade().render_history_lines(
            prompt, self._prompt_history_width, marker, side, self._prompt_history_merge_adjacent,
        ))
        if isinstance(turn, dict) and isinstance(stamp := turn.get("at"), str) and stamp:
            if label := _facade()._format_history_timestamp(
                stamp, now, include_relative_age=role != "agent",
            ):
                if lines[-1].startswith(_facade().CODE_ROW_START):
                    lines.append(marker + side + _facade().format_history_timestamp_suffix(label))
                else:
                    lines[-1] += _facade().format_history_timestamp_suffix(label)
        previous_role = role
    result = lines, message_starts, settings_rows
    print(result)
    return result


def _impl_EventRouter__close_focused_prompt_history(self):
    """Dismiss the floating popup or cancel a pending title query."""
    with self._prompt_history_lock:
        active = self._prompt_history_active
        self._prompt_history_active = False
        self._prompt_history_pending = False
        self._prompt_history_lines = []
        self._prompt_history_message_starts = []
        if active:
            overlay = self._confirm_overlay or self.overlay
            overlay.hide()
            overlay.set_color(None)
    self.log_entry("event_router.py__close_focused_prompt_history", visible=active)


def _impl_EventRouter__displayed_suggestions(self):
    """Return the suggestions as rendered: recency-sorted.

    Kept in one place so arrow navigation and :meth:`_render_overlay` index
    the same ordered list. When :data:`MAX_SUGGESTIONS` is set, the list is
    truncated to that many entries; ``None`` returns every match so nothing
    is hidden behind an overflow hint.
    """
    matches = self._sort_by_recency(self._matching_bindings())
    if self.MAX_SUGGESTIONS is None:
        return matches
    return matches[: self.MAX_SUGGESTIONS]


def _impl_EventRouter__aligned_suggestion_lines(self, bindings: list[HotkeyBinding]):
    """Render suggestion lines with last-used ages right-aligned in a column.

    Each binding's description is rendered first; any binding with a recorded
    last-used time gets an ``"<age> ago"`` label placed in a shared column a
    fixed :data:`AGE_COLUMN_GAP` past the longest description, so the ages
    line up on the far right regardless of description length.

    Args:
        bindings: The suggestions to render, already ordered for display.

    Returns:
        One formatted line per binding.
    """
    descriptions = [self._suggestion_description(binding) for binding in bindings]
    ages = [self._suggestion_age(binding) for binding in bindings]
    if not any(ages):
        return descriptions
    age_column = max(len(description) for description in descriptions) + self.AGE_COLUMN_GAP
    lines = []
    for description, age in zip(descriptions, ages):
        if age:
            lines.append(f"{description.ljust(age_column)}{age}")
        else:
            lines.append(description)
    return lines


def _impl_EventRouter__complete_sequence(self, binding: HotkeyBinding):
    """Return a decision to execute the matched binding and reset state.

    Args:
        binding: The hotkey binding whose sequence was matched exactly.

    Returns:
        A decision tuple: open command mode for command-entry bindings,
        or hand the binding back to the caller for execution.
    """
    self.log_entry("event_router.py__complete_sequence", sequence=binding.sequence)
    if self.usage_store is not None:
        self.usage_store.record(binding.sequence)
    if binding.action in ("command_overlay", "api_command", "save_project_command", "save_global_command"):
        self._context.active = False
        self._context.buffer = ""
        self._context.captured_keycodes = []
        return self._command_mode.enter(binding)
    if _facade()._is_acc_worktree_list_binding(binding):
        return self._show_acc_worktrees()
    self._reset()
    return False, binding, None


def _impl_EventRouter_buffer(self):
    """Return the active sequence or command-entry buffer."""
    if self._command_mode.active:
        return self._command_mode.buffer
    if self.in_saved_command_search_mode:
        return self._saved_command_search.query
    return self._context.buffer


def _impl_EventRouter_consume_submitted_command(self):
    """Return and clear the command submitted from the colored overlay.

    Returns:
        The submitted command string, or ``None`` when none is pending.
    """
    return self._command_mode.consume_submitted_command()


def _impl_EventRouter_drain_api_command(self, ui):
    """Apply a finished API-command generation on the hotkey thread."""
    if self._api_command_executor is not None:
        self._api_command_executor.drain(ui)


def _impl_EventRouter_finish_api_command_overlay(self):
    """Close the api_command overlay after generation completes."""
    self._command_mode.finish_awaiting()


def _impl_EventRouter__flush_captured(self):
    """Replay captured key codes when no binding matches.

    Returns:
        A decision tuple carrying the captured key codes to replay to the OS.
    """
    # The section trigger that opened the capture is never replayed: the
    # user pressed it as a hotkey prefix, not as text, so emitting it types
    # a literal § into the focused app on every aborted capture.
    captured = [
        keycode
        for keycode in self._context.captured_keycodes
        if not self._is_section_keycode(keycode)
    ]
    self.log_entry(
        "event_router.py__flush_captured",
        captured=captured,
        dropped_section_triggers=len(self._context.captured_keycodes) - len(captured),
    )
    self._reset()
    return False, None, captured if captured else None
