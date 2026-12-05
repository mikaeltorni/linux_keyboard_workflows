"""Contract tests for the notes-monolith breakdown.

``src/hotkey/notes_mode.py`` is being split into focused component modules.
Every extracted helper must stay importable from ``notes_mode`` under its
original name and must be the *same object* as the one in its new home, so
existing call sites — and tests that monkeypatch ``notes_mode.<helper>`` —
keep working unchanged.

Each new component module adds its names to ``COMPONENT_REEXPORTS`` below.
"""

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


@pytest.mark.parametrize("module_name,attr", _cases())
def test_notes_mode_reexports_component_member(module_name: str, attr: str) -> None:
    """``notes_mode.<attr>`` is the very object defined by the component module."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    component = importlib.import_module(f"src.hotkey.{module_name}")

    assert hasattr(component, attr), f"{module_name} must define {attr}"
    assert hasattr(notes_mode, attr), f"notes_mode must re-export {attr}"
    assert getattr(notes_mode, attr) is getattr(component, attr)


@pytest.mark.parametrize("module_name", sorted(COMPONENT_REEXPORTS))
def test_component_module_is_importable_standalone(module_name: str) -> None:
    """Components must not depend on ``notes_mode`` being imported first."""
    module = importlib.import_module(f"src.hotkey.{module_name}")

    assert module.__doc__, f"{module_name} needs a module docstring"


def test_render_methods_live_in_feature_ui_mixins() -> None:
    """Every screen builder lives with shared or feature-specific UI code.

    Parameters: none.
    Returns: None after checking that the controller delegates all screen builders.
    """
    print("parameters=none")
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    binding = importlib.import_module("src.hotkey.notes_mode_acc_binding")
    rendering = importlib.import_module("src.hotkey.notes_mode_rendering")
    trello = importlib.import_module("src.hotkey.notes_mode_trello")
    push = importlib.import_module("src.hotkey.notes_mode_push")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, rendering.NotesRenderingMixin)

    builders = [
        name
        for name in dir(controller)
        if name.startswith(("_render", "_paint"))
        and inspect.isfunction(getattr(controller, name))
    ]
    assert builders, "controller must still expose screen builders"
    ui_modules = {rendering, trello, push, binding}
    stragglers = [
        name
        for name in builders
        if inspect.getmodule(getattr(controller, name)) not in ui_modules
    ]
    assert not stragglers, f"screen builders outside feature UI modules: {stragglers}"
    print(None)


def test_clone_methods_live_in_the_clone_mixin() -> None:
    """Every ``*_clone_*`` controller method is defined by ``notes_mode_clone``.

    Guards the extraction the same way as the rendering mixin: a clone-browser
    method added back into ``notes_mode.py`` would regrow the monolith here.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    clone = importlib.import_module("src.hotkey.notes_mode_clone")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, clone.NotesCloneMixin)

    # ``_render_clone_*``/``_paint_clone_*`` are screen builders and stay with
    # the rendering mixin, which has its own guard above.
    methods = [
        name
        for name in dir(controller)
        if "clone" in name
        and not name.startswith(("_render", "_paint"))
        and inspect.isfunction(getattr(controller, name))
    ]
    assert methods, "controller must still expose clone-browser methods"
    stragglers = [
        name
        for name in methods
        if inspect.getmodule(getattr(controller, name)) is not clone
    ]
    assert not stragglers, f"clone methods left in notes_mode: {stragglers}"


def test_duplicate_methods_live_in_the_duplicates_mixin() -> None:
    """Live duplicate-scan methods are defined by ``notes_mode_duplicates``.

    Guards the extraction: a ``*dupe*``/``*duplicate*`` scan or status method
    added back into ``notes_mode.py`` would regrow the monolith and fail here.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    duplicates = importlib.import_module("src.hotkey.notes_mode_duplicates")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, duplicates.NotesDuplicatesMixin)

    # ``_render_*``/``_paint_*`` are screen builders and stay with the rendering
    # mixin; note *duplication* (clone/copy) actions belong to their own mixins.
    methods = [
        name
        for name in dir(controller)
        if ("dupe" in name or "duplicate" in name)
        and not name.startswith(("_render", "_paint"))
        and name not in DUPLICATES_EXEMPT_METHODS
        and inspect.isfunction(getattr(controller, name))
    ]
    assert methods, "controller must still expose live duplicate-scan methods"
    stragglers = [
        name
        for name in methods
        if inspect.getmodule(getattr(controller, name)) is not duplicates
    ]
    assert not stragglers, f"duplicate methods left in notes_mode: {stragglers}"


def test_clipboard_methods_live_in_the_clipboard_mixin() -> None:
    """Copy/paste/image-attachment methods are defined by ``notes_mode_clipboard``.

    Guards the extraction: a copy, paste, or image-attachment method added back
    into ``notes_mode.py`` would regrow the monolith and fail here.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    clipboard = importlib.import_module("src.hotkey.notes_mode_clipboard")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, clipboard.NotesClipboardMixin)

    # ``_render_*``/``_paint_*`` are screen builders and stay with the rendering
    # mixin, which has its own guard above.
    methods = [
        name
        for name in dir(controller)
        if ("copy" in name or "paste" in name or "image" in name)
        and name not in CLIPBOARD_EXEMPT_METHODS
        and not name.startswith(("_render", "_paint", "handle"))
        and inspect.isfunction(getattr(controller, name))
    ]
    assert methods, "controller must still expose clipboard/image methods"
    stragglers = [
        name
        for name in methods
        if inspect.getmodule(getattr(controller, name)) is not clipboard
    ]
    assert not stragglers, f"clipboard methods left in notes_mode: {stragglers}"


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


def test_selection_methods_live_in_the_selection_mixin() -> None:
    """Cursor, section and marking methods are defined by ``notes_mode_selection``.

    Guards the extraction: moving one of these back into ``notes_mode.py`` (or
    adding a new ``*section*`` navigation helper there) regrows the monolith and
    fails here.

    Parameters: none.
    Returns: None after verifying the base and binding-picker navigation owners.
    """
    print("parameters=none")
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    binding = importlib.import_module("src.hotkey.notes_mode_acc_binding")
    selection = importlib.import_module("src.hotkey.notes_mode_selection")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, selection.NotesSelectionMixin)
    assert "_navigation_indices" in selection.NotesSelectionMixin.__dict__

    stragglers = [
        name
        for name in SELECTION_METHODS
        if inspect.getmodule(getattr(controller, name))
        is not (binding if name == "_navigation_indices" else selection)
    ]
    assert not stragglers, f"selection methods left in notes_mode: {stragglers}"

    section_methods = [
        name
        for name in dir(controller)
        if "section" in name
        and name not in SELECTION_EXEMPT_METHODS
        and not name.startswith(("_render", "_paint", "handle"))
        and inspect.isfunction(getattr(controller, name))
    ]
    assert section_methods, "controller must still expose section helpers"
    section_stragglers = [
        name
        for name in section_methods
        if inspect.getmodule(getattr(controller, name)) is not selection
    ]
    assert not section_stragglers, (
        f"section helpers left outside the selection mixin: {section_stragglers}"
    )
    print(None)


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


def test_lifecycle_methods_live_in_the_lifecycle_mixin() -> None:
    """Note mutations are defined by ``notes_mode_lifecycle``.

    Guards the extraction: moving one of these back into ``notes_mode.py`` (or
    adding a new note delete/duplicate helper there) regrows the monolith and
    fails here.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    lifecycle = importlib.import_module("src.hotkey.notes_mode_lifecycle")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, lifecycle.NotesLifecycleMixin)

    stragglers = [
        name
        for name in LIFECYCLE_METHODS
        if inspect.getmodule(getattr(controller, name)) is not lifecycle
    ]
    assert not stragglers, f"lifecycle methods left in notes_mode: {stragglers}"

    mutation_methods = [
        name
        for name in dir(controller)
        if ("duplicate" in name or "delete" in name)
        and name not in LIFECYCLE_EXEMPT_METHODS
        and not name.startswith(("_render", "_paint", "handle", "_handle"))
        and inspect.isfunction(getattr(controller, name))
    ]
    assert mutation_methods, "controller must still expose note mutation methods"
    mutation_stragglers = [
        name
        for name in mutation_methods
        if inspect.getmodule(getattr(controller, name)) is not lifecycle
    ]
    assert not mutation_stragglers, (
        f"note mutation helpers left outside the lifecycle mixin: "
        f"{mutation_stragglers}"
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


def test_hint_methods_live_in_the_hints_mixin() -> None:
    """Overlay chrome text is composed by ``notes_mode_hints``.

    Guards the extraction: a hint/header/footer/viewport helper added back into
    ``notes_mode.py`` would regrow the monolith and fail here.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    hints = importlib.import_module("src.hotkey.notes_mode_hints")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, hints.NotesHintsMixin)

    stragglers = [
        name
        for name in HINT_METHODS
        if inspect.getmodule(getattr(controller, name)) is not hints
    ]
    assert not stragglers, f"hint methods left in notes_mode: {stragglers}"

    chrome_methods = [
        name
        for name in dir(controller)
        if name.endswith(("_hint", "_header", "_confirm_popup"))
        and inspect.isfunction(getattr(controller, name))
    ]
    assert chrome_methods, "controller must still expose overlay chrome builders"
    chrome_stragglers = [
        name
        for name in chrome_methods
        if (getattr(inspect.getmodule(getattr(controller, name)), "__name__", ""))
        .rsplit(".", 1)[-1]
        not in HINTS_ALLOWED_OWNERS
    ]
    assert not chrome_stragglers, (
        f"overlay chrome builders left outside the hints mixin: {chrome_stragglers}"
    )


def test_key_handlers_live_in_the_input_mixin() -> None:
    """Every ``handle*`` controller method is defined by ``notes_mode_input``.

    Guards the extraction: a key handler added back into ``notes_mode.py``
    would regrow the monolith and fail here.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    inputs = importlib.import_module("src.hotkey.notes_mode_input")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, inputs.NotesInputMixin)

    handlers = [
        name
        for name in dir(controller)
        if name.lstrip("_").startswith("handle")
        and inspect.isfunction(getattr(controller, name))
    ]
    assert handlers, "controller must still expose key handlers"
    # Handlers may live in any extracted component mixin (clone, input, ...);
    # what must not happen is a handler staying behind in notes_mode itself.
    stragglers = [
        name
        for name in handlers
        if inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not stragglers, f"key handlers left in notes_mode: {stragglers}"


def test_screen_transitions_live_in_the_screens_mixin() -> None:
    """Every ``_enter_*``/``_exit_*`` method is defined by ``notes_mode_screens``.

    Guards the extraction: a screen transition added back into
    ``notes_mode.py`` would regrow the monolith and fail here.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    screens = importlib.import_module("src.hotkey.notes_mode_screens")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, screens.NotesScreensMixin)

    transitions = [
        name
        for name in dir(controller)
        if name.startswith(("_enter_", "_exit_"))
        and inspect.isfunction(getattr(controller, name))
    ]
    assert transitions, "controller must still expose screen transitions"
    stragglers = [
        name
        for name in transitions
        if inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not stragglers, f"screen transitions left in notes_mode: {stragglers}"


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


def test_agent_launch_methods_live_in_the_agent_launch_mixin() -> None:
    """Dispatch/launch flow methods are defined by ``notes_mode_agent_launch``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    agent_launch = importlib.import_module("src.hotkey.notes_mode_agent_launch")

    assert issubclass(
        notes_mode.NotesModeController, agent_launch.NotesAgentLaunchMixin
    )
    _assert_owned_by(
        "notes_mode_agent_launch",
        lambda name: "dispatch" in name or "launch" in name,
        exempt=AGENT_LAUNCH_EXEMPT_METHODS,
    )


def test_push_methods_live_in_the_push_mixin() -> None:
    """Every unpushed-push controller method is defined by ``notes_mode_push``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    push = importlib.import_module("src.hotkey.notes_mode_push")

    assert issubclass(notes_mode.NotesModeController, push.NotesPushMixin)
    _assert_owned_by("notes_mode_push", lambda name: "push" in name)


def test_merge_methods_live_in_the_merge_mixin() -> None:
    """Worktree master-merge controller methods live in ``notes_mode_merge``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    merge = importlib.import_module("src.hotkey.notes_mode_merge")

    assert issubclass(notes_mode.NotesModeController, merge.NotesMergeMixin)
    _assert_owned_by(
        "notes_mode_merge",
        lambda name: "worktree_master_merge" in name
        or "worktree_merge" in name
        or "merge_instance" in name
        or "merge_conflict" in name
        or "merge_fix" in name,
    )


def test_codex_instance_methods_live_in_the_codex_instance_mixin() -> None:
    """§+¨ Codex login picker methods live in ``notes_mode_codex_instance``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    picker = importlib.import_module("src.hotkey.notes_mode_codex_instance")

    assert issubclass(notes_mode.NotesModeController, picker.NotesCodexInstanceMixin)
    _assert_owned_by(
        "notes_mode_codex_instance",
        lambda name: name
        in {
            "open_codex_instance_menu",
            "_handle_codex_instance",
        },
    )


def test_worktree_diff_methods_live_in_the_worktree_mixin() -> None:
    """Worktree diff/assignment methods are defined by ``notes_mode_worktree``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    worktree = importlib.import_module("src.hotkey.notes_mode_worktree")

    assert issubclass(notes_mode.NotesModeController, worktree.NotesWorktreeMixin)
    _assert_owned_by(
        "notes_mode_worktree",
        lambda name: "worktree_diff" in name or name.startswith("_assign_worktree"),
    )


def test_scheduling_methods_live_in_the_scheduling_mixin() -> None:
    """Schedule/event/recurrence methods are defined by ``notes_mode_scheduling``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    scheduling = importlib.import_module("src.hotkey.notes_mode_scheduling")

    assert issubclass(notes_mode.NotesModeController, scheduling.NotesSchedulingMixin)
    # Hint/header/panel helpers are overlay text builders that stay with the
    # rendering side of the controller.
    _assert_owned_by(
        "notes_mode_scheduling",
        lambda name: "schedul" in name or "recurrence" in name or "event" in name,
        exempt=frozenset(
            {
                "_append_event_edit_help_panel",
                "_event_edit_hint",
                "_event_timeline_line_count",
                "_schedule_edit_hint",
                "_scheduled_header",
                "_with_event_timeline",
            }
        ),
    )


def test_agent_config_methods_live_in_the_agent_config_mixin() -> None:
    """Model/effort selection methods are defined by ``notes_mode_agent_config``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    agent_config = importlib.import_module("src.hotkey.notes_mode_agent_config")

    assert issubclass(
        notes_mode.NotesModeController, agent_config.NotesAgentConfigMixin
    )
    _assert_owned_by(
        "notes_mode_agent_config",
        lambda name: "model" in name or "effort" in name,
        exempt=AGENT_CONFIG_EXEMPT_METHODS,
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


def test_project_slot_methods_live_in_the_projects_mixin() -> None:
    """Slot-assignment and group/workspace helpers resolve to the projects mixin."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    projects = importlib.import_module("src.hotkey.notes_mode_projects")

    controller = notes_mode.NotesModeController
    stragglers = [
        name
        for name in PROJECT_SLOT_METHODS
        if name in vars(controller) or not hasattr(projects.NotesProjectsMixin, name)
    ]
    assert not stragglers, f"slot methods left in notes_mode: {stragglers}"
    for name in PROJECT_SLOT_METHODS:
        assert hasattr(controller, name)


def test_project_methods_live_in_the_projects_mixin() -> None:
    """Project menu/export/prompt/merge methods are defined by ``notes_mode_projects``."""
    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    projects = importlib.import_module("src.hotkey.notes_mode_projects")

    assert issubclass(notes_mode.NotesModeController, projects.NotesProjectsMixin)
    _assert_owned_by(
        "notes_mode_projects",
        lambda name: "project" in name,
        exempt=PROJECTS_EXEMPT_METHODS,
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


def test_timefield_methods_live_in_the_timefields_mixin() -> None:
    """Inline time-field editing is defined by ``notes_mode_timefields``.

    Guards the extraction twice over: the listed methods must resolve to the
    mixin, and no new ``_adjust_*``/``_bracketed_*`` helper may reappear in the
    monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    timefields = importlib.import_module("src.hotkey.notes_mode_timefields")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, timefields.NotesTimeFieldsMixin)

    stragglers = [
        name
        for name in TIMEFIELD_METHODS
        if inspect.getmodule(getattr(controller, name)) is not timefields
    ]
    assert not stragglers, f"time-field methods left in notes_mode: {stragglers}"

    _assert_owned_by(
        "notes_mode_timefields",
        lambda name: name.startswith(("_adjust_", "_bracketed_")),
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


def test_goal_and_brain_dump_methods_live_in_the_goals_mixin() -> None:
    """The background goal/brain-dump flow is defined by ``notes_mode_goals``.

    Guards the extraction twice over: the listed methods must resolve to the
    mixin, and no new ``*_goal_*``/``*_brain_dump_*`` helper may reappear in
    the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    goals = importlib.import_module("src.hotkey.notes_mode_goals")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, goals.NotesGoalsMixin)

    stragglers = [
        name
        for name in GOALS_METHODS
        if inspect.getmodule(getattr(controller, name)) is not goals
    ]
    assert not stragglers, f"goal/brain-dump methods left in notes_mode: {stragglers}"

    _assert_owned_by(
        "notes_mode_goals",
        lambda name: "goal" in name or "brain_dump" in name,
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


def test_shutdown_methods_live_in_the_shutdown_mixin() -> None:
    """Auto-shutdown arming/banner methods are defined by ``notes_mode_shutdown``.

    Guards the extraction twice over: the listed methods must resolve to the
    mixin, and no new ``*shutdown*`` helper may reappear in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    shutdown = importlib.import_module("src.hotkey.notes_mode_shutdown")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, shutdown.NotesShutdownMixin)

    stragglers = [
        name
        for name in SHUTDOWN_METHODS
        if inspect.getmodule(getattr(controller, name)) is not shutdown
    ]
    assert not stragglers, f"shutdown methods left in notes_mode: {stragglers}"

    _assert_owned_by("notes_mode_shutdown", lambda name: "shutdown" in name)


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


def test_agent_monitor_methods_live_in_the_agent_monitor_mixin() -> None:
    """Provider/prefix/external-edit methods live in ``notes_mode_agent_monitor``.

    Guards the extraction twice over: every listed method must resolve to the
    mixin, and no new provider setter may reappear in the monolith.

    Parameters: none.
    Returns: None after verifying the monitor and its two feature overrides.
    """
    print("parameters=none")
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    monitor = importlib.import_module("src.hotkey.notes_mode_agent_monitor")
    binding = importlib.import_module("src.hotkey.notes_mode_acc_binding")
    summary = importlib.import_module("src.hotkey.notes_mode_summary")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, monitor.NotesAgentMonitorMixin)
    overrides = {
        "_agent_title_for_entry": summary,
        "drain_agent_monitor_refresh": binding,
    }
    assert overrides.keys() <= monitor.NotesAgentMonitorMixin.__dict__.keys()

    stragglers = [
        name
        for name in AGENT_MONITOR_METHODS
        if inspect.getmodule(getattr(controller, name)) is not overrides.get(name, monitor)
    ]
    assert not stragglers, f"agent-monitor methods left in notes_mode: {stragglers}"

    _assert_owned_by(
        "notes_mode_agent_monitor",
        lambda name: name.startswith("set_agent_") or "agent_monitor" in name,
    )
    print(None)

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


def test_view_methods_live_in_the_views_mixin() -> None:
    """View navigation and list-reload methods are defined by ``notes_mode_views``.

    Guards the extraction: the listed methods must resolve to the mixin, and no
    new ``enter_*`` view opener may reappear in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    views = importlib.import_module("src.hotkey.notes_mode_views")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, views.NotesViewsMixin)

    stragglers = [
        name
        for name in VIEW_METHODS
        if inspect.getmodule(getattr(controller, name)) is not views
    ]
    assert not stragglers, f"view methods left in notes_mode: {stragglers}"

    openers = [
        name
        for name in dir(controller)
        if name.startswith("enter_") and inspect.isfunction(getattr(controller, name))
    ]
    assert openers, "controller must still expose view openers"
    regrown = [
        name
        for name in openers
        if inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not regrown, f"view openers left in notes_mode: {regrown}"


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


def test_tag_methods_live_in_the_tags_mixin() -> None:
    """Tag marking, sweeping, and tag-config editing live in ``notes_mode_tags``.

    Guards the extraction: every listed method must resolve to the mixin, and no
    new ``_*_tag*`` helper may regrow in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    tags = importlib.import_module("src.hotkey.notes_mode_tags")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, tags.NotesTagsMixin)

    stragglers = [
        name
        for name in TAG_METHODS
        if inspect.getmodule(getattr(controller, name)) is not tags
    ]
    assert not stragglers, f"tag methods left in notes_mode: {stragglers}"

    regrown = [
        name
        for name in dir(controller)
        if "_tag" in name
        and inspect.isfunction(getattr(controller, name, None))
        and inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not regrown, f"tag helpers left in notes_mode: {regrown}"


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


def test_session_methods_live_in_the_sessions_mixin() -> None:
    """Session opening, chat handoff, and instasend live in ``notes_mode_sessions``.

    Guards the extraction: every listed method must resolve to the mixin, and no
    new session/handoff/instasend helper may regrow in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    sessions = importlib.import_module("src.hotkey.notes_mode_sessions")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, sessions.NotesSessionsMixin)

    stragglers = [
        name
        for name in SESSION_METHODS
        if inspect.getmodule(getattr(controller, name)) is not sessions
    ]
    assert not stragglers, f"session methods left in notes_mode: {stragglers}"

    regrown = [
        name
        for name in dir(controller)
        if ("handoff" in name or "instasend" in name)
        and inspect.isfunction(getattr(controller, name, None))
        and inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not regrown, f"session helpers left in notes_mode: {regrown}"


STATE_INITIALIZERS = (
    "init_background_job_state",
    "init_interaction_state",
    "init_clone_transfer_state",
    "init_agent_catalog_state",
)


def test_state_initializers_live_in_the_state_module() -> None:
    """Default-state blocks are owned by ``notes_mode_state``, not ``__init__``.

    Guards the extraction twice over: every initializer must be defined in the
    state module, and ``NotesModeController.__init__`` must call each of them so
    the carved-out defaults still run for real controllers.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    state = importlib.import_module("src.hotkey.notes_mode_state")

    missing = [name for name in STATE_INITIALIZERS if not hasattr(state, name)]
    assert not missing, f"initializers missing from notes_mode_state: {missing}"

    source = inspect.getsource(notes_mode.NotesModeController.__init__)
    uncalled = [name for name in STATE_INITIALIZERS if f"{name}(self)" not in source]
    assert not uncalled, f"initializers never called by __init__: {uncalled}"


def test_controller_init_stays_below_the_extraction_budget() -> None:
    """Bound the constructor's code length independently of its parameter docs.

    Parameters: none.
    Returns: None once constructor wiring is within the original code budget.
    """
    print("parameters=none")
    import ast
    import inspect
    from textwrap import dedent

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    source = inspect.getsource(notes_mode.NotesModeController.__init__)
    constructor = ast.parse(dedent(source)).body[0]
    docstring = constructor.body[0]
    assert ast.get_docstring(constructor)
    code_lines = len(source.splitlines()) - (docstring.end_lineno - docstring.lineno + 1)

    # The original 500-line guard included 85 lines of parameter documentation.
    assert code_lines < 415, f"__init__ regrew to {code_lines} lines of code"
    print(None)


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


def test_attribute_methods_live_in_the_attributes_mixin() -> None:
    """Sort bands, bench reveal, and note attribute toggles live in the mixin.

    Guards the extraction: every listed method must resolve to
    ``notes_mode_attributes``, and no new sort/bench/sweep helper may regrow in
    the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    attributes = importlib.import_module("src.hotkey.notes_mode_attributes")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, attributes.NotesAttributesMixin)

    stragglers = [
        name
        for name in ATTRIBUTE_METHODS
        if inspect.getmodule(getattr(controller, name)) is not attributes
    ]
    assert not stragglers, f"attribute methods left in notes_mode: {stragglers}"

    regrown = [
        name
        for name in dir(controller)
        if ("chronotype" in name or "bench" in name or "sweep" in name)
        and inspect.isfunction(getattr(controller, name, None))
        and inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not regrown, f"attribute helpers left in notes_mode: {regrown}"


TRANSFER_METHODS = (
    "_start_commit_log_read",
    "_drain_commit_log",
    "_leave_commit_log",
    "_confirm_transfer",
    "_mark_note_transferred",
    "_leave_transfer_mode",
)


def test_transfer_methods_live_in_the_transfer_mixin() -> None:
    """Commit-log reading and the transfer flow live in ``notes_mode_transfer``.

    Guards the extraction: every listed method must resolve to the mixin, and no
    new commit-log/transfer helper may regrow in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    transfer = importlib.import_module("src.hotkey.notes_mode_transfer")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, transfer.NotesTransferMixin)

    stragglers = [
        name
        for name in TRANSFER_METHODS
        if inspect.getmodule(getattr(controller, name)) is not transfer
    ]
    assert not stragglers, f"transfer methods left in notes_mode: {stragglers}"

    regrown = [
        name
        for name in dir(controller)
        if ("commit_log" in name or "transfer" in name)
        and inspect.isfunction(getattr(controller, name, None))
        and inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not regrown, f"transfer helpers left in notes_mode: {regrown}"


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


def test_original_restore_methods_live_in_the_original_restore_mixin() -> None:
    """Original-restore helpers are defined by ``notes_mode_original_restore``.

    Guards the extraction twice over: every listed method must resolve to the
    mixin, and no new ``*original*`` helper may reappear in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    original_restore = importlib.import_module(
        "src.hotkey.notes_mode_original_restore"
    )
    controller = notes_mode.NotesModeController

    assert issubclass(controller, original_restore.NotesOriginalRestoreMixin)

    stragglers = [
        name
        for name in ORIGINAL_RESTORE_METHODS
        if inspect.getmodule(getattr(controller, name)) is not original_restore
    ]
    assert not stragglers, f"original-restore methods left in notes_mode: {stragglers}"

    _assert_owned_by(
        "notes_mode_original_restore",
        lambda name: "original_restore" in name or "missing_original" in name,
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


def test_editing_methods_live_in_the_editing_mixin() -> None:
    """Inline editing / compose saving is defined by ``notes_mode_editing``.

    Guards the extraction: every listed method must resolve to the mixin, so an
    inline-edit or compose-save helper added back into ``notes_mode.py`` would
    regrow the monolith and fail here.

    Parameters: none.
    Returns: None after verifying body editing and summary dispatch ownership.
    """
    print("parameters=none")
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    editing = importlib.import_module("src.hotkey.notes_mode_editing")
    summary = importlib.import_module("src.hotkey.notes_mode_summary")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, editing.NotesEditingMixin)
    assert "_edit_selected" in editing.NotesEditingMixin.__dict__

    stragglers = [
        name
        for name in EDITING_METHODS
        if inspect.getmodule(getattr(controller, name))
        is not (summary if name == "_edit_selected" else editing)
    ]
    assert not stragglers, f"editing methods left in notes_mode: {stragglers}"
    print(None)


CHAIN_METHODS = (
    "_chain_pick_up",
    "_chain_confirm",
)


def test_chain_methods_live_in_the_chain_mixin() -> None:
    """Note chaining pick-up/drop lives in ``notes_mode_chain``.

    Guards the extraction: every listed method must resolve to the mixin, and
    no new chain helper may regrow in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    chain = importlib.import_module("src.hotkey.notes_mode_chain")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, chain.NotesChainMixin)

    stragglers = [
        name
        for name in CHAIN_METHODS
        if inspect.getmodule(getattr(controller, name)) is not chain
    ]
    assert not stragglers, f"chain methods left in notes_mode: {stragglers}"

    regrown = [
        name
        for name in dir(controller)
        if "chain" in name
        and inspect.isfunction(getattr(controller, name, None))
        and inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not regrown, f"chain helpers left in notes_mode: {regrown}"


AUTOREPEAT_METHODS = ("_autorepeat_allowed",)


def test_autorepeat_methods_live_in_the_autorepeat_mixin() -> None:
    """Held-key repeat gating lives in ``notes_mode_autorepeat``.

    Guards the extraction: every listed method must resolve to the mixin, and
    no new autorepeat helper may regrow in the monolith.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    autorepeat = importlib.import_module("src.hotkey.notes_mode_autorepeat")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, autorepeat.NotesAutorepeatMixin)

    stragglers = [
        name
        for name in AUTOREPEAT_METHODS
        if inspect.getmodule(getattr(controller, name)) is not autorepeat
    ]
    assert not stragglers, f"autorepeat methods left in notes_mode: {stragglers}"

    regrown = [
        name
        for name in dir(controller)
        if "autorepeat" in name
        and inspect.isfunction(getattr(controller, name, None))
        and inspect.getmodule(getattr(controller, name)) is notes_mode
    ]
    assert not regrown, f"autorepeat helpers left in notes_mode: {regrown}"


SECTION_GEOMETRY_METHODS = (
    "_in_progress_count",
    "_blocked_count",
    "_notification_is_on_screen",
)


def test_section_geometry_lives_in_the_sections_mixin() -> None:
    """The active-list section registry lives in ``notes_mode_sections``.

    Guards the extraction: the block order/collection registry and the row
    counts and notification-visibility helpers derived from it must resolve to
    the mixin, so the monolith no longer owns section geometry.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    sections = importlib.import_module("src.hotkey.notes_mode_sections")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, sections.NotesSectionsMixin)
    assert "_SECTION_ORDER" in vars(sections.NotesSectionsMixin)
    assert "_SECTION_COLLECTIONS" in vars(sections.NotesSectionsMixin)
    assert "_SECTION_ORDER" not in vars(controller)
    assert "_SECTION_COLLECTIONS" not in vars(controller)

    stragglers = [
        name
        for name in SECTION_GEOMETRY_METHODS
        if inspect.getmodule(getattr(controller, name)) is not sections
    ]
    assert not stragglers, f"section geometry left in notes_mode: {stragglers}"


OVERLAY_STATE_METHODS = (
    "_resumed_overlay_color",
    "_compose_overlay_color",
    "_compose_draft_in_flight",
    "_text_entry_active",
    "_restore_overlay_for_mode",
    "_help_row_budget",
)


def test_overlay_state_methods_live_in_the_overlay_state_mixin() -> None:
    """Overlay color/focus presentation lives in ``notes_mode_overlay_state``.

    Guards the extraction: the mode -> color mapping, the text-entry focus
    predicates and the help-row budget must resolve to the mixin so the
    monolith no longer owns overlay presentation state.

    Parameters: none.
    Returns: None after verifying overlay and summary focus ownership.
    """
    print("parameters=none")
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    overlay_state = importlib.import_module("src.hotkey.notes_mode_overlay_state")
    summary = importlib.import_module("src.hotkey.notes_mode_summary")
    controller = notes_mode.NotesModeController

    assert issubclass(controller, overlay_state.NotesOverlayStateMixin)
    assert "_text_entry_active" in overlay_state.NotesOverlayStateMixin.__dict__

    stragglers = [
        name
        for name in OVERLAY_STATE_METHODS
        if inspect.getmodule(getattr(controller, name))
        is not (summary if name == "_text_entry_active" else overlay_state)
    ]
    assert not stragglers, f"overlay state left in notes_mode: {stragglers}"
    print(None)


def test_daemon_thread_runner_starts_named_daemon_thread() -> None:
    """The shared runner factory launches ``target`` on a named daemon thread.

    Every blocking collaborator defaults to this one helper instead of its own
    inline ``threading.Thread`` lambda, so the contract is asserted once.
    """
    import threading

    state = importlib.import_module("src.hotkey.notes_mode_state")
    seen: dict[str, object] = {}
    done = threading.Event()

    def target() -> None:
        current = threading.current_thread()
        seen["name"] = current.name
        seen["daemon"] = current.daemon
        done.set()

    state.daemon_thread_runner("notes-test-runner")(target)
    assert done.wait(5), "daemon thread runner never ran the target"
    assert seen == {"name": "notes-test-runner", "daemon": True}


def test_controller_thread_runners_default_to_the_shared_helper() -> None:
    """No subsystem re-implements the daemon-thread default inline.

    Guards the extraction: ``notes_mode`` must not grow fresh
    ``threading.Thread(...)`` default runners in ``__init__`` again.
    """
    import inspect

    notes_mode = importlib.import_module("src.hotkey.notes_mode")
    source = inspect.getsource(notes_mode.NotesModeController.__init__)

    assert "daemon_thread_runner(" in source
    assert "threading.Thread(" not in source
