"""Shared helpers for tests/test_notes_mode_components_*.py (split from tests/test_notes_mode_components.py)."""
from __future__ import annotations



import importlib



import pytest



# module path (relative to ``src.hotkey``) -> names it owns and notes_mode re-exports
COMPONENT_REEXPORTS: dict[str, tuple[str, ...]] = {
    "notes_repo_discovery": (
        "_REPO_SCAN_MAX_DEPTH",
        "_SHARED_WORKTREES_DIRNAME",
        "_WORKTREE_GIT_TIMEOUT",
        "_git_common_dir_for_checkout",
        "_git_lines",
        "_one_line_preview",
        "discover_git_repos",
        "is_under_shared_worktrees_store",
        "list_repo_worktrees",
        "main_checkout_for_path",
        "resolve_default_project_checkout",
    ),
    "notes_agent_launch": (
        "_TMUX_NESTED_ENV_KEYS",
        "_agent_launch_env",
        "_default_agent_launcher",
        "_dispatch_prompt_body",
        "_prepend_dispatch_skills",
        "_wip_worktree_prompt",
        "_worktree_agent_prompt",
        "DISPATCH_PROMPT_TEMPLATE",
        "WIP_WORKTREE_PROMPT_TEMPLATE",
        "WORKTREE_AGENT_PROMPT_TEMPLATE",
    ),
    # Constants and small shared helpers. ``_VISIBLE_ROWS_CACHE`` is rebound by
    # ``visible_rows_for_primary_monitor`` and therefore deliberately absent:
    # only the owning module sees its current value.
    "notes_mode_constants": (
        "BRAIN_DUMP_OVERLAY_COLOR",
        "EXTERNAL_EDIT_PERSIST_FAILED",
        "MAX_VISIBLE_ROWS",
        "NAV_JUMP_SIZE",
        "NOTES_OVERLAY_COLOR",
        "PAGE_SIZE",
        "PHRASE_AUTOMATION_NOTES_FILE_ENV",
        "RouteDecision",
        "SEARCH_QUERY_MARKER",
        "TIMELINE_DEFAULT_HOURS",
        "VIBE_MODE_TAG",
        "WorktreeBreakdownRow",
        "_EXTERNAL_EDIT_PENDING",
        "_PROJECT_CONFIG_FIELDS",
        "_color_hex",
        "_commit_log_window_start",
        "_menu_window_start",
        "_normalize",
        "_worktree_session_line",
        "visible_rows_for_primary_monitor",
    ),
    # The screen builders moved into a mixin the controller inherits; only the
    # mixin class itself is re-exported (the methods stay bound to the
    # controller).
    "notes_mode_rendering": ("NotesRenderingMixin",),
    "notes_mode_browse": ("NotesBrowseMixin",),
    "notes_mode_clipboard": ("NotesClipboardMixin",),
    "notes_mode_clone": ("NotesCloneMixin",),
    "notes_mode_duplicates": ("NotesDuplicatesMixin",),
    "notes_mode_editing": ("NotesEditingMixin",),
    "notes_mode_input": ("NotesInputMixin",),
    "notes_mode_screens": ("NotesScreensMixin",),
    "notes_mode_projects": ("NotesProjectsMixin",),
    "notes_mode_push": ("NotesPushMixin", "UnpushedPushCandidate"),
    "notes_mode_merge": ("NotesMergeMixin",),
    "notes_mode_codex_instance": ("NotesCodexInstanceMixin",),
    "notes_mode_worktree": ("NotesWorktreeMixin",),
    "notes_mode_scheduling": ("NotesSchedulingMixin",),
    "notes_mode_selection": ("NotesSelectionMixin",),
    "notes_mode_shutdown": ("NotesShutdownMixin",),
    "notes_mode_original_restore": ("NotesOriginalRestoreMixin",),
    "notes_mode_agent_monitor": ("NotesAgentMonitorMixin",),
    "notes_mode_views": ("NotesViewsMixin",),
    "notes_mode_lifecycle": ("NotesLifecycleMixin",),
    "notes_mode_hints": ("NotesHintsMixin",),
    "notes_mode_agent_config": (
        "NotesAgentConfigMixin",
        "_AGENT_EFFORTS",
        "_AGENT_EFFORTS_BY_CLI",
        "_AGENT_EFFORT_CLIS",
        "_AGENT_FIXED_DEFAULTS",
        "_AGENT_MODELS",
        "_AGENT_MODEL_EFFORTS",
        "_MODEL_CYCLE",
        "_compat_model_rows",
    ),
}



# Model/effort-named controller methods that deliberately stay in
# ``notes_mode.py``: they belong to other features (browse filters, transfer
# routing, provider wiring) and only *read* the agent catalogs.
AGENT_CONFIG_EXEMPT_METHODS = frozenset(
    {
        "_filter_effort_choices",
        "_filter_model_choices",
        "_stay_in_transfer_after_model_edit",
        "set_agent_model_provider",
    }
)




# Copy/paste/image-named methods that belong to *other* features and therefore
# stay with their own mixin: the key-dispatch handlers (input mixin) and the
# clone/project screens that merely read or write the clipboard in passing.
CLIPBOARD_EXEMPT_METHODS = frozenset(
    {
        "_copy_project_prompt_body_to_clipboard",
        "_handle_image_confirmation",
        "_handle_images",
        "_handle_paste_confirmation",
        "_paste_clone_owner_from_clipboard",
    }
)




# Duplicate-named methods that belong to *other* features and therefore stay
# with their own mixin: note duplication (clone a note) is a lifecycle mutation,
# not part of the live duplicate-detection scan.
DUPLICATES_EXEMPT_METHODS = frozenset(
    {
        "_duplicate_marked",
        "_duplicate_selected",
    }
)




def _cases() -> list[tuple[str, str]]:
    return [
        (module, name)
        for module, names in COMPONENT_REEXPORTS.items()
        for name in names
    ]




# Cursor/section/marking methods that make up the selection subsystem. Listed
# explicitly because plenty of *other* features have ``selected`` in their name
# (``_edit_selected``, ``_toggle_selected_pin``) while owning different state.
SELECTION_METHODS = (
    "_active_store_for_cursor",
    "_clear_multi_select",
    "_consume_marked",
    "_cursor_section",
    "_entry_at_unified_index",
    "_jump",
    "_jump_to_section_edge",
    "_keep_cursor_in_section",
    "_marked_display_indices",
    "_marked_note_ids",
    "_marked_texts",
    "_move_down",
    "_move_up",
    "_multi_select_navigation",
    "_navigation_indices",
    "_refresh_shift_range",
    "_section_bounds",
    "_section_entries",
    "_section_for_index",
    "_section_local_index",
    "_select",
    "_select_history",
    "_shift_select_move",
    "_store_for_any_note_id",
    "_store_for_note_id",
    "_store_for_section",
    "_store_index",
    "_store_index_for_section",
    "_store_index_of_id",
    "_sync_combined_notes",
    "_toggle_mark",
    "_unified_index_for_note_id",
)



# ``*section*`` methods that belong to other features and stay put: the notify
# section helper reads screen geometry rather than moving the cursor.
SELECTION_EXEMPT_METHODS = frozenset(
    {
        # Reads screen geometry, not the cursor.
        "_notification_is_on_screen",
        # Mutate note collections (todo/in-progress/blocked moves) rather than
        # the cursor; they belong to the note-mutation feature, not selection.
        "_move_marked_to_section",
        "_move_section_at",
    }
)




# Note lifecycle mutations: duplicate, delete, archive/pin, section moves and
# the todo/in-progress/blocked/done transitions. Listed explicitly because the
# names have no single shared token -- they are grouped by the state they own
# (the note collections), not by spelling.
LIFECYCLE_METHODS = (
    "_archive_active_at",
    "_delete_marked",
    "_delete_selected",
    "_demote_in_progress_to_todo",
    "_demote_marked_to_todo",
    "_duplicate_marked",
    "_duplicate_selected",
    "_execute_pending_delete",
    "_mark_done",
    "_move_marked_to_section",
    "_move_section_at",
    "_multi_delete_preview",
    "_notify_done",
    "_notify_in_progress",
    "_permanently_delete_active_at",
    "_promote_marked_to_in_progress",
    "_promote_todo_to_in_progress",
    "_promote_todo_to_in_progress_route",
    "_toggle_blocked",
    "_toggle_selected_pin",
    "_toggle_used_archive",
    "_unblock_to_todo_route",
)



# ``*delete*``/``*duplicate*`` methods owned by other features and left in
# place: project/repo and clone screens delete their own domain objects, not
# notes, and the input mixin routes the keys.
LIFECYCLE_EXEMPT_METHODS = frozenset(
    {
        # The project subsystem deletes projects, not notes.
        "_arm_project_delete",
        "_execute_project_delete",
        "_project_delete_confirmation_line",
        "_show_project_delete_confirm_popup",
        # Group/tag maintenance owns its own removal flows.
        "_delete_selected_group",
        "_delete_selected_tag",
        # Footer hint builder: lives with its sibling ``*_confirmation_line``
        # formatters, not with the mutation that arms the prompt.
        "_delete_confirmation_line",
        # Live duplicate *detection* across running instances -- a background
        # scan, not a note duplication mutation.
        "_drain_live_duplicate_result",
        "_live_duplicate_block",
        "_reset_live_duplicates",
        "_run_live_duplicate_scan",
    }
)




HINT_METHODS = (
    "_compose_hint",
    "_in_progress_header",
    "_todo_header",
    "_agent_config_badge",
    "_scheduled_header",
    "_blocked_header",
    "_chain_pick_hint",
    "_pinned_top_lines",
    "_with_event_timeline",
    "_event_timeline_line_count",
    "_append_event_edit_help_panel",
    "_append_chain_preview",
    "_text_edit_hint",
    "_time_edit_hint",
    "_notify_before_edit_hint",
    "_event_edit_hint",
    "_schedule_edit_hint",
    "_completion_max_line_chars",
    "_empty_text",
    "_header",
    "_append_view_footer",
    "_delete_confirmation_line",
    "_show_confirm_popup",
    "_show_confirmation_popup",
    "_hide_confirm_popup",
    "_hint",
    "_viewport",
)



# ``*_hint``/``*_header``/``*_confirm_popup`` builders that legitimately live
# with their own subsystem rather than in the shared chrome module -- the domain
# that computes the value keeps its own formatter (clipboard paste/image
# prompts, project merge, unpushed push, agent launch).
HINTS_ALLOWED_OWNERS = (
    "notes_mode_hints",
    "notes_mode_agent_launch",
    "notes_mode_clipboard",
    "notes_mode_projects",
    "notes_mode_push",
)




def _controller_methods(controller: type, predicate) -> list[str]:
    """Return controller method names matching ``predicate``.

    Screen builders (``_render_*``/``_paint_*``) and key handlers are owned by
    the rendering/input mixins and have their own guards, so they are skipped
    here.

    :param controller: the ``NotesModeController`` class to inspect.
    :param predicate: callable taking a method name, returning whether it is
        in scope for the calling guard.
    """
    import inspect

    return [
        name
        for name in dir(controller)
        if predicate(name)
        and not name.startswith(("_render", "_paint"))
        and not name.lstrip("_").startswith("handle")
        and inspect.isfunction(getattr(controller, name))
    ]




def _assert_owned_by(
    module_name: str,
    predicate,
    *,
    exempt: frozenset[str] = frozenset(),
) -> None:
    """Assert matching controller methods are defined by ``module_name``.

    :param module_name: component module under ``src.hotkey`` that must own
        the matching methods.
    :param predicate: name filter selecting the methods the module owns.
    :param exempt: method names that intentionally stay in ``notes_mode``.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    component = importlib.import_module(f"src.hotkey.{module_name}")
    controller = notes_mode.NotesModeController

    methods = [
        name
        for name in _controller_methods(controller, predicate)
        if name not in exempt
    ]
    assert methods, f"controller must still expose {module_name} methods"
    stragglers = [
        name
        for name in methods
        if inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not stragglers, f"{module_name} methods left in notes_mode: {stragglers}"




# Dispatch/launch-named methods that intentionally stay with their own screen
# concern: entering a screen belongs to ``notes_mode_screens``, key handling to
# ``notes_mode_input``, and drawing to ``notes_mode_rendering``. Only the launch
# *flow* itself lives in ``notes_mode_agent_launch``.
AGENT_LAUNCH_EXEMPT_METHODS = frozenset(
    {
        "_enter_dispatch_prompt",
        "_enter_dispatch_prompt_for_project",
        "_enter_dispatch_skills",
        "_handle_dispatch_prompt",
        "_handle_dispatch_skills",
        "_render_dispatch_prompt",
        "_render_dispatch_skills",
    }
)




# Project-named helpers that intentionally stay in ``notes_mode``: they belong to
# the agent-picker concern rather than to the project menu/export/prompt
# subsystem.  The slot-assignment and workspace helpers that used to sit here
# now live in the mixin alongside the rest of the project behavior.
PROJECTS_EXEMPT_METHODS = frozenset(
    {
        "_persist_agent_project_pick",
    }
)



# Group/workspace helpers extracted with the slot-assignment cluster.  They do
# not carry "project" in their names, so the token filter above cannot see
# them; assert their home explicitly.
PROJECT_SLOT_METHODS = (
    "_assign_compose_project_by_slot",
    "_assign_project_by_slot",
    "_delete_selected_group",
    "_leave_group_menu",
    "_leave_project_repo",
    "_on_visibility_cache_update",
    "_project_for_entry",
    "_save_group_config",
    "_slot_page_indicator",
    "_workspace_env_for_entry",
    "_workspace_placement_labels",
    "_workspace_project_ids",
)




# Inline time-field editors moved into ``notes_mode_timefields``. Grouped by the
# state they own (the note's deadline/notify-before/duration fields), so the
# names share no single token and are listed explicitly.
TIMEFIELD_METHODS = (
    "_adjust_datetime",
    "_adjust_deadline",
    "_adjust_duration",
    "_adjust_notify_before",
    "_adjust_notify_before_duration",
    "_bracketed_date_fields",
    "_bracketed_duration_fields",
    "_bracketed_time_fields",
    "_format_duration",
    "_recompute_compose_time_focus",
    "_remove_time",
    "_toggle_inline_edit_help",
)




# Goal-refinement and brain-dump background work moved into
# ``notes_mode_goals``. Both flows share the same shape (queue a worker, drain
# its progress, apply the result), so they are guarded together.
GOALS_METHODS = (
    "_goal_selected_targets",
    "_queue_goal_apply",
    "_queue_goal_generation",
    "_queue_goal_refinement_progress",
    "_save_brain_dump",
    "_start_brain_dump",
    "_start_goal_refinement",
    "_queue_brain_dump_progress",
    "drain_brain_dump_progress",
    "drain_goal_refinement_progress",
    "enter_brain_dump_compose",
)




# Idle-agent auto-shutdown arming, the countdown formatter, and the pinned
# top-of-menu banner moved into ``notes_mode_shutdown``.
SHUTDOWN_METHODS = (
    "_format_shutdown_countdown",
    "_shutdown_banner_lines",
    "_shutdown_snapshot",
    "_toggle_auto_shutdown",
    "_warn_shutdown",
    "set_auto_shutdown_controller",
)




# Agent-monitor provider wiring, status prefixes/badges, and external-edit
# completion draining moved into ``notes_mode_agent_monitor``.
AGENT_MONITOR_METHODS = (
    "_agent_status_badge_for_entry",
    "_agent_status_prefix_for_entry",
    "_agent_title_for_entry",
    "_apply_agent_prefix_overlay_refresh",
    "_current_agent_prefix_snapshot",
    "_external_edit_selected",
    "drain_agent_monitor_refresh",
    "drain_external_edit_completion",
    "request_agent_monitor_refresh",
    "set_agent_model_provider",
    "set_agent_session_provider",
    "set_agent_status_provider",
    "set_agent_title_provider",
    "set_external_edit_wakeup",
    "set_live_tmux_provider",
    "set_session_cleanup",
)



# View entry/exit (browse, compose, history, done, daily), the daily box, and
# post-mutation list reloads moved into ``notes_mode_views``.
VIEW_METHODS = (
    "enter_view",
    "enter_compose",
    "enter_todo_quick_compose",
    "enter_history_view",
    "enter_done_view",
    "enter_daily_view",
    "_refresh_daily_box",
    "_hide_daily_box",
    "_mark_daily_slot",
    "_toggle_history",
    "_toggle_last_edited",
    "_toggle_daily_view",
    "_refresh_after_mutation",
    "_reload_active_selection",
    "_reload_active_lists",
    "_reload_preserving_selection",
    "_restore_view_after_text_edit",
    "_return_to_edited_view",
    "_reselect_editing_note",
    "_focus_note_id",
)




TAG_METHODS = (
    "_tag_marker_for_id",
    "_assign_tag_by_slot",
    "_apply_tag_sweep",
    "_selected_entry_tags",
    "_delete_selected_tag",
    "_toggle_tag",
    "_leave_tag_menu",
    "_save_tag_config",
    "_assign_compose_tag_by_slot",
)




SESSION_METHODS = (
    "_entry_has_resolvable_repo",
    "_resolve_session_window",
    "_open_all_in_progress_sessions",
    "_open_in_progress_session_jobs",
    "_run_chat_handoff",
    "_clear_handoff_state",
    "_alt_enter_instasend",
    "_instasend_entry",
    "_deactivate_linked_session",
)




STATE_INITIALIZERS = (
    "init_background_job_state",
    "init_interaction_state",
    "init_clone_transfer_state",
    "init_agent_catalog_state",
)




ATTRIBUTE_METHODS = (
    "_chronotype_sort_now",
    "_current_sort_band",
    "_toggle_chronotype_sort",
    "_read_persisted_chronotype_sort",
    "_persist_chronotype_sort",
    "_toggle_selected_notification",
    "_toggle_selected_night_mode",
    "_toggle_selected_cannot_one_agent",
    "_set_selected_priority",
    "_cycle_selected_chronotype",
    "_apply_to_marked",
    "_apply_sweep",
    "_clear_sweep",
    "_exclude_benched",
    "_toggle_selected_bench",
    "_toggle_bench_reveal",
    "_read_persisted_bench_reveal",
    "_persist_bench_reveal",
    "_bench_footer_line",
)




TRANSFER_METHODS = (
    "_start_commit_log_read",
    "_drain_commit_log",
    "_leave_commit_log",
    "_confirm_transfer",
    "_mark_note_transferred",
    "_leave_transfer_mode",
)




# The F9 original-text restore flow and the "no saved original" warning banner
# moved into ``notes_mode_original_restore``.
ORIGINAL_RESTORE_METHODS = (
    "_arm_original_restore",
    "_cancel_missing_original_timer",
    "_dismiss_missing_original_warning",
    "_flash_missing_original_warning",
    "_original_restore_confirmation_line",
    "_show_original_restore_popup",
)




# Inline text editing and compose persistence are named after the action they
# perform (edit / recover / save), not after a shared prefix, so the guarded
# method names are listed explicitly.
EDITING_METHODS = (
    "_edit_selected",
    "_apply_text_edit_metadata_key",
    "_selected_note_extra_lines",
    "_append_multiline_affordance",
    "_empty_keep_keys",
    "_recover_selected",
    "_save_compose",
)




CHAIN_METHODS = (
    "_chain_pick_up",
    "_chain_confirm",
)




AUTOREPEAT_METHODS = ("_autorepeat_allowed",)




SECTION_GEOMETRY_METHODS = (
    "_in_progress_count",
    "_blocked_count",
    "_notification_is_on_screen",
)




OVERLAY_STATE_METHODS = (
    "_resumed_overlay_color",
    "_compose_overlay_color",
    "_compose_draft_in_flight",
    "_text_entry_active",
    "_restore_overlay_for_mode",
    "_help_row_budget",
)
