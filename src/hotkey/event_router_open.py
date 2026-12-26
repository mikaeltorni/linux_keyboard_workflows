"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): open.

The facade event_router.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

from ..hotkey_binding import HotkeyBinding

from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "event_router")


def _impl_EventRouter_reset_after_input_loss(self, *, reason: str):
    """Cancel capture state whose release events were lost with a device.

    Parameters: self - router, reason - cause of the device reset.
    Returns: None.

    Keep stdout silent on the input thread to avoid blocking device forwarding.
    """
    self.logger.info(
        "event_router.py_input_state_reset",
        reason=reason,
        capture_active=self._context.active,
        command_mode=self._command_mode.active,
        notes_mode=self._notes is not None and self._notes.active,
        bind_directory_mode=(
            self._bind_directory is not None and self._bind_directory.active
        ),
    )
    self._close_focused_prompt_history()
    self._reset()
    self._context.question.reset()
    self._modifiers.reset_after_input_loss()
    self._acc_hover_expiry = 0.0


def _impl_EventRouter_open_acc_session_close(self, tmux_name: str):
    """Open the F4 close flow for the explicitly selected taskbar terminal.

    Parameters: self - key router; tmux_name - exact registered terminal.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} tmux_name={tmux_name}")
    if self._review is not None and not self._context.active and not self._review.active:
        self._review.open_for_title(tmux_name, tmux_name=tmux_name)
    print(None)


def _impl_EventRouter_open_queued_push_review(self):
    """Forward the taskbar batch gesture to the review owner.

    Parameters: self - keyboard input dispatcher.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    if self._notes is not None and not self._context.active:
        self._notes.open_queued_push_review()
    print(None)


def _impl_EventRouter_open_acc_session_review(self, outline_id: str):
    """Route one ACC frame request to the review entrypoint.

    Parameters: self - input handler; outline_id - stable ACC frame identity.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} outline_id={outline_id}")
    if self._notes is not None and not self._context.active:
        self._notes.open_acc_session_review(outline_id)
    print(None)


def _impl_EventRouter_queue_github_activity_poll_complete(self, entries):
    """Queue a completed scan for repaint on the input loop."""
    if self._notes is not None:
        self._notes.queue_github_activity_poll_complete(entries)


def _impl_EventRouter_request_focused_note_refresh(self):
    """Queue a notes repaint after the active-window mapping changes."""
    if self._notes is not None:
        self._notes.request_focused_note_refresh()


def _impl_EventRouter_request_agent_monitor_refresh(self):
    """Queue a browse refresh after background agent-status changes."""
    if self._notes is not None:
        self._notes.request_agent_monitor_refresh()


def _impl_EventRouter__review_input_passthrough(self):
    """Return whether the visible review result should not capture input."""
    review = self._review
    return (
        review is not None
        and review.active
        and getattr(review, "input_passthrough", False) is True
    )


def _impl_EventRouter__render_focused_prompt_history(self):
    """Render one scrollable page without exceeding the overlay viewport.

    Parameters: self - instance receiving the operation
    Returns: the formatted visible history page.
    """
    print(f"self={object.__repr__(self)}")
    rows = self._prompt_history_lines[
        self._prompt_history_offset:self._prompt_history_offset + self._prompt_history_page_rows
    ]
    above = self._prompt_history_offset
    below = max(len(self._prompt_history_lines) - above - len(rows), 0)
    lines = [self._prompt_history_title, "─" * self._prompt_history_width]
    if above:
        above_unit = "line" if above == 1 else "lines"
        lines.append(
            f"{_facade().PROMPT_HISTORY_COUNTER_ROW_MARKER}… {above} "
            f"{above_unit} available above"
        )
    lines.extend(rows)
    if below:
        below_unit = "line" if below == 1 else "lines"
        lines.append(
            f"{_facade().PROMPT_HISTORY_COUNTER_ROW_MARKER}… {below} {below_unit} below"
        )
    lines.extend([
        "", "Ctrl+↑/↓ block  ↑/↓ wheel  PgUp/PgDn page  F3 "
        + ("split code" if self._prompt_history_merge_adjacent else "merge code")
        + "  Esc close",
    ])
    result = '\n'.join(lines)
    print(result)
    return result


def _impl_EventRouter__queue_section_help_update(self):
    """Queue the terminal help page without waiting on the input loop.

    Parameters: self - event router.
    Returns: None.
    """
    from .help_worker import AsyncHelpView

    view = getattr(self, "_async_section_help", None)
    if view is None:
        view = AsyncHelpView(self.overlay)
        self._async_section_help = view
    view.request({"page": self._section_help_page, "rows": self._section_help_row_budget(),
                  "query": "", "active": False, "terminal": True})


def _impl_EventRouter__open_compose_from_capture(self):
    """Abandon the in-progress sequence and open a fresh note compose editor.

    Returns:
        The compose-open decision, or ``None`` when notes are disabled so the
        Left key falls through to normal (charless) sequence flushing.
    """
    if self._notes is None:
        return None
    self.log_entry("event_router.py__open_compose_from_capture")
    self._context.active = False
    self._context.buffer = ""
    self._context.captured_keycodes = []
    self._context.selection = None
    return self._notes.enter_compose()


def _impl_EventRouter__render_overlay(self, matching_bindings: list[HotkeyBinding]):
    """Render the overlay text: the typed prefix plus matching suggestions.

    The first line echoes the captured prefix so the user sees what has been
    typed (those keystrokes are suppressed from the focused app). Subsequent
    lines list every binding whose sequence starts with that prefix, so the
    full set of matches is shown with no overflow hint. An empty prefix renders an
    empty string so nothing is shown before the user commits to a letter.

    When a usage store is configured, recently used bindings float to the
    top (most recent first) and their compact last-used age (e.g.
    ``5m ago``) is right-aligned in a shared column a fixed gap past the
    longest description, so the ages line up on the right. Never-used
    bindings follow in their configuration order with no age.

    Args:
        matching_bindings: Bindings whose sequence starts with the current
            capture buffer (already computed by the caller).

    Returns:
        The multi-line overlay text, or ``""`` when the buffer is empty.
    """
    buffer = self._context.buffer
    if not buffer:
        return ""
    lines = [buffer]
    shown = (
        self._sort_by_recency(matching_bindings)
        if self.MAX_SUGGESTIONS is None
        else self._sort_by_recency(matching_bindings)[: self.MAX_SUGGESTIONS]
    )
    suggestion_lines = self._aligned_suggestion_lines(shown)
    # Once the user arrow-navigates, prefix a ▶ marker on the highlighted row
    # (and a matching indent on the rest) so the selection is visible.
    if self._context.selection is not None and suggestion_lines:
        selected = min(self._context.selection, len(suggestion_lines) - 1)
        suggestion_lines = [
            ("▶ " if index == selected else "  ") + line
            for index, line in enumerate(suggestion_lines)
        ]
    lines.extend(suggestion_lines)
    self.log_entry(
        "event_router.py__render_overlay",
        buffer=buffer,
        matches=len(matching_bindings),
        shown=len(shown),
    )
    return "\n".join(lines)


def _impl_EventRouter__reset(self):
    """Clear capture state, invalidate pending help, and hide the overlay.

    Parameters: self - event router.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    view = getattr(self, "_async_section_help", None)
    if self._review is not None and getattr(self._review, "preparing_open", False) is True:
        self._review.close()
    if view is not None:
        view.close()
    self.log_entry("event_router.py__reset")
    if self._pending_focused_prompt_copy_title is not None:
        self._pending_focused_prompt_copy_title = None
        self._pending_prompt_copy_session_id = ""
        self._hide_focused_prompt_copy_popup()
    self._section_help_active = False
    self._section_help_page = 0
    self._context.active = False
    self._context.buffer = ""
    self._context.captured_keycodes = []
    self._context.selection = None
    if self._command_mode.active:
        self._command_mode.reset()
    elif self._notes is not None and self._notes.active:
        self._notes.reset()
    elif self._bind_directory is not None and self._bind_directory.active:
        self._bind_directory.reset()
    elif self._saved_command_search is not None and self._saved_command_search.active:
        self._saved_command_search.reset()
    elif self.show_sequence_overlay:
        self.overlay.hide()
    print(None)
