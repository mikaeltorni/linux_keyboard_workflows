"""Tests for test_notes_mode_components: misc1 scenarios (moved from tests/test_notes_mode_components.py)."""
from __future__ import annotations

from tests.test_notes_mode_components_support import *  # noqa: F401,F403
from tests.test_notes_mode_components_support import _assert_owned_by, _cases, _controller_methods  # noqa: F401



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
