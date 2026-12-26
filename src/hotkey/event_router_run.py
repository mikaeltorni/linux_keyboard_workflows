"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/event_router.py (SRP split): run.

The facade event_router.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

from typing import Callable
from ..hotkey_binding import HotkeyBinding
from .api_command_executor import ApiCommandExecutor

from ..lazy_facade import facade_loader
from ..service_console import show_message

_facade = facade_loader(__package__, "event_router")


def _impl_EventRouter_update_section_keycodes(self, section_keycodes: list[int]):
    """Replace the active section key codes after device-specific resolution.

    Args:
        section_keycodes: Numeric evdev key codes representing the section hotkey.
    """
    self.log_entry(
        "event_router.py_update_section_keycodes",
        section_keycodes=section_keycodes,
    )
    self.section_keycodes = set(section_keycodes)


def _impl_EventRouter_run_due_schedules(self):
    """Run expired note schedules outside the keyboard event loop."""
    if self._notes is None:
        return 0
    return self._notes.run_due_schedules()


def _impl_EventRouter_set_acc_hover_target(self, target: dict[str, str]):
    """Remember the latest live taskbar target for console shortcut routing.

    Parameters: self - key router; target - exact hovered session or an empty mapping.
    Returns: None.
    """
    # This is called by the evdev loop for recurring hover messages.
    self._acc_hover_target = target
    self._acc_hover_expiry = _facade().time.monotonic() + 1.5


def _impl_EventRouter_set_github_activity_refresh(self, request: Callable[[], None] | None):
    """Let the activity screen request a scan without blocking input."""
    if self._notes is not None:
        self._notes.set_github_activity_refresh(request)


def _impl_EventRouter_set_agent_status_provider(self, provider):
    """Register the monitor snapshot provider on the notes controller."""
    if self._notes is not None:
        self._notes.set_agent_status_provider(provider)


def _impl_EventRouter_set_focused_note_id_provider(self, provider):
    """Register the cached note id associated with the focused window."""
    if self._notes is not None:
        self._notes.set_focused_note_id_provider(provider)


def _impl_EventRouter_set_auto_shutdown_controller(self, controller):
    """Register the idle-agent shutdown controller on the notes controller.

    Args:
        controller: The ``AutoShutdownController`` backing the Alt+S toggle
            and the pinned countdown banner, or ``None`` to unwire it.
    """
    if self._notes is not None:
        self._notes.set_auto_shutdown_controller(controller)


def _impl_EventRouter_set_agent_title_provider(self, provider):
    """Register cached generated Kitty titles on the notes controller."""
    if self._notes is not None:
        self._notes.set_agent_title_provider(provider)


def _impl_EventRouter_set_agent_model_provider(self, provider):
    """Register cached live Claude/Codex model ids on the notes controller."""
    if self._notes is not None:
        self._notes.set_agent_model_provider(provider)


def _impl_EventRouter_set_agent_session_provider(self, provider):
    """Register cached attachable ACC session ids on the notes controller."""
    if self._notes is not None:
        self._notes.set_agent_session_provider(provider)


def _impl_EventRouter_set_live_tmux_provider(self, provider):
    """Register cached live ``acc-*`` tmux names on the notes controller."""
    if self._notes is not None:
        self._notes.set_live_tmux_provider(provider)


def _impl_EventRouter_set_review_session_provider(self, provider):
    """Register cached live worktree sessions on the notes controller."""
    if self._notes is not None:
        self._notes.set_review_session_provider(provider)


def _impl_EventRouter_set_reset_schedule_provider(self, provider):
    """Register the agentic-cli-status reset reader on the notes controller."""
    if self._notes is not None:
        self._notes.set_reset_schedule_provider(provider)


def _impl_EventRouter_set_acc_completion_poller(self, poller):
    """Connect the completion poller to the notes controller.

    Parameters: self - event router; poller - background completion poller.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} poller={poller}")
    if self._notes is not None:
        self._notes.set_acc_completion_poller(poller)
    print(None)


def _impl_EventRouter_update_acc_completion_alerts(self, alerts):
    """Pass pending completion alerts to the notes controller.

    Parameters: self - event router; alerts - pending alerts keyed by note id.
    Returns: None.
    """
    print(f"self={object.__repr__(self)} alerts={alerts}")
    if self._notes is not None:
        self._notes.update_acc_completion_alerts(alerts)
    print(None)


def _impl_EventRouter__show_focused_prompt_history(self, title: str, prompts: list[str | dict[str, str]], error: str | None, center: tuple[int, int] | tuple[int, int, int, int] | None):
    """Render a centered conversation with compact per-turn model settings.

    Each completed-work description carries the catalog display name and
    recorded effort for that turn, without repeating metadata on its prompt row.

    Parameters: self - instance receiving the operation;
    title - history popup heading;
    prompts - ordered conversation turns;
    error - history query error or None;
    center - focused window center, optionally followed by width and height
    Returns: None.

    """
    print(f"self={object.__repr__(self)} title={title} prompts={prompts} error={error} center={center}")
    with self._prompt_history_lock:
        if not self._prompt_history_pending:
            print(None)
            return
        self._prompt_history_pending = False
        self._prompt_history_active = True
        self._prompt_history_title = title
        self._prompt_history_offset = 0
        viewport = None
        self._prompt_history_width = _facade()._PROMPT_HISTORY_WIDTH
        self._prompt_history_page_rows = _facade()._PROMPT_HISTORY_PAGE_ROWS
        if center is not None and len(center) == 4:
            viewport = (max(1, int(center[2] * 0.9)), max(1, int(center[3] * 0.9)))
            # Reserve padding and header/footer rows; conservative character
            # metrics keep content readable even in a small focused console.
            self._prompt_history_width = max(8, (viewport[0] - 16) // 12)
            self._prompt_history_page_rows = max(1, (viewport[1] - 16) // 26 - 7)
        self._prompt_history_merge_adjacent = True
        self._prompt_history_prompts = prompts
        self._prompt_history_error = error
        lines, message_starts, settings_rows = self._build_focused_prompt_history(prompts, error)
        self._prompt_history_lines = lines
        self._prompt_history_message_starts = message_starts
        overlay = self._confirm_overlay or self.overlay
        if center is not None and hasattr(overlay, "set_center_at"):
            if viewport is not None:
                overlay.set_center_at(*center[:2], *viewport)
            else:
                overlay.set_center_at(*center)
        overlay.set_color("rgba(24, 62, 126, 0.94)")
        overlay.show("", centered=True)
        overlay.update(self._render_focused_prompt_history())
    self.log_entry(
        "event_router.py__show_focused_prompt_history",
        prompt_count=len(prompts), model_settings_rows=settings_rows, error=bool(error),
    )
    print(None)


def _impl_EventRouter__toggle_focused_prompt_history_merge(self):
    """Toggle code merging without fetching history or losing the current message.

    Parameters: self - router with an open history view.
    Returns: None.
    """
    print(f"self={object.__repr__(self)}")
    with self._prompt_history_lock:
        starts = self._prompt_history_message_starts
        current = max((index for index, start in enumerate(starts)
                       if start <= self._prompt_history_offset), default=0)
        relative = self._prompt_history_offset - (starts[current] if starts else 0)
        self._prompt_history_merge_adjacent = not self._prompt_history_merge_adjacent
        lines, starts, _ = self._build_focused_prompt_history(
            self._prompt_history_prompts, self._prompt_history_error,
        )
        self._prompt_history_lines = lines
        self._prompt_history_message_starts = starts
        start = starts[current] if starts else 0
        end = starts[current + 1] if current + 1 < len(starts) else len(lines)
        self._prompt_history_offset = start + min(relative, max(0, end - start - 1))
        (self._confirm_overlay or self.overlay).update(self._render_focused_prompt_history())
    print(None)


def _impl_EventRouter__scroll_focused_prompt_history(self, delta: int):
    """Move the page and redraw only when its visible rows change.

    Parameters: self - instance receiving the operation;
    delta - number of history rows to move
    Returns: None.
    """
    print(f"self={object.__repr__(self)} delta={delta}")
    with self._prompt_history_lock:
        if not self._prompt_history_active:
            print(None)
            return
        # Allow a short last message to align with the top after a jump.
        last_message = (self._prompt_history_message_starts[-1]
                        if self._prompt_history_message_starts else 0)
        offset = min(max(self._prompt_history_offset + delta, 0),
                     max(len(self._prompt_history_lines) - self._prompt_history_page_rows,
                         last_message, 0))
        if offset != self._prompt_history_offset:
            self._prompt_history_offset = offset
            (self._confirm_overlay or self.overlay).update(
                self._render_focused_prompt_history())
    print(None)


def _impl_EventRouter__section_help_row_budget(self):
    """Return the existing overlay row budget without opening notes.

    Notes mode computes the monitor-aware budget during controller setup;
    reuse that cached value when available. The fallback keeps the direct
    desktop entry point independent in configurations without notes.
    """
    return max(getattr(self._notes, "_max_visible_rows", 40), 1)


def _impl_EventRouter__start_capture(self, keycode: int):
    """Begin capturing keys after the section hotkey has been pressed.

    Args:
        keycode: The section-trigger key code that opened the capture.

    Returns:
        A decision tuple swallowing the trigger key while capture begins.
    """
    self.log_entry("event_router.py__start_capture", keycode=keycode)
    if self.on_capture_started is not None:
        try:
            self.on_capture_started()
        except Exception as error:  # pragma: no cover - defensive callback boundary
            self.logger.warn("event_router.py_capture_started_callback_failed", error=str(error))
    self._context.active = True
    self._context.buffer = ""
    self._context.captured_keycodes = [keycode]
    self._context.selection = None
    if self._saved_command_search is not None:
        self._saved_command_search.prepare()
    # The overlay is centred on the configured primary monitor (rather than
    # anchored at the text caret) so the live suggestion list stays in a
    # stable place as it grows. It opens empty: with no prefix typed yet
    # every binding would match, so the list is intentionally suppressed
    # until the first key.
    if self.show_sequence_overlay:
        self.overlay.show("", centered=True)
    show_message("§ prefix detected. Type your sequence (e.g., w or pa).")
    return False, None, None


def _impl_EventRouter__sort_by_recency(self, matching_bindings: list[HotkeyBinding]):
    """Order suggestions with the most recently used bindings on top.

    Bindings the usage store has seen sort first, newest use first; bindings
    never used keep their existing (configuration) order after them. With no
    usage store configured the list is returned unchanged.

    Args:
        matching_bindings: Bindings whose sequence starts with the current
            capture buffer, in configuration order.

    Returns:
        The suggestions reordered for display.
    """
    if self.usage_store is None:
        return matching_bindings
    used: list[tuple[float, _facade().HotkeyBinding]] = []
    unused: list[_facade().HotkeyBinding] = []
    for binding in matching_bindings:
        timestamp = self.usage_store.last_used_at(binding.sequence)
        if timestamp is None:
            unused.append(binding)
        else:
            used.append((timestamp, binding))
    used.sort(key=lambda pair: pair[0], reverse=True)
    return [binding for _, binding in used] + unused


def _impl_EventRouter__suggestion_description(binding: HotkeyBinding):
    """Return the description part of a suggestion line for ``binding``.

    ``change_directory`` bindings show only ``"<sequence> — <project>"``
    because the project name already identifies the target and the prose
    description is redundant (e.g. ``cm — installation_scripts``). Other
    bindings keep their full ``"<sequence> — [<project> —] <description>"``.

    Args:
        binding: The matching hotkey binding to describe.

    Returns:
        The sequence label with no age suffix.
    """
    if binding.action == "change_directory" and binding.project_name:
        return f"{binding.sequence} — {binding.project_name}"
    description = binding.description or binding.action
    if binding.project_name:
        return f"{binding.sequence} — {binding.project_name} — {description}"
    return f"{binding.sequence} — {description}"


def _impl_EventRouter__suggestion_age(self, binding: HotkeyBinding):
    """Return the ``"<age> ago"`` label for ``binding``, or an empty string.

    Args:
        binding: The matching hotkey binding to describe.

    Returns:
        A label like ``"5m ago"`` when the usage store has a record for the
        sequence, otherwise ``""``.
    """
    if self.usage_store is None:
        return ""
    timestamp = self.usage_store.last_used_at(binding.sequence)
    if timestamp is None:
        return ""
    return f"{_facade().format_relative_age(_facade().time.time() - timestamp)} ago"


def _impl_EventRouter__show_acc_worktrees(self):
    """Keep the § overlay open and fill it with the ACC worktree list."""
    self.log_entry("event_router.py__show_acc_worktrees")
    self._context.active = False
    self._context.buffer = ""
    self._context.captured_keycodes = []
    self._context.selection = None
    title = ""
    try:
        title = str(self._kitty_title_provider() or "").strip()
    except Exception as exc:
        self.log_entry("event_router.py__show_acc_worktrees_title_failed", error=str(exc))
    self.overlay.show("Linked worktrees…", centered=True)
    listing = _facade().fetch_acc_worktree_list(title=title or None)
    self.overlay.update(f"Linked worktrees\n{listing}")
    return False, None, None


def _impl_EventRouter_wheel_capture_active(self):
    """Return whether a § interaction currently needs vertical wheel input.

    Pointer devices are grabbed only for these wheel-navigable states; all
    other § modes leave normal mouse scrolling entirely to the desktop.
    """
    return (
        self._prompt_history_active
        or self._context.active
        or (
            self.in_review_mode
            and not self._review_input_passthrough()
            and getattr(self._review, "preparing_open", False) is not True
        )
        or self.in_saved_command_search_mode
        or (
        self._notes is not None and self._notes.wheel_navigation_active
        )
    )


def _impl_EventRouter_set_api_command_executor(self, executor: ApiCommandExecutor):
    """Register the API-command executor used by the drain step."""
    self._api_command_executor = executor


def _impl_EventRouter_set_api_command_status(self, status: str):
    """Update the in-overlay status line for an active api_command prompt."""
    self._command_mode.set_status(status)
