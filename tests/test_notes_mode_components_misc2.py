"""Tests for test_notes_mode_components: misc2 scenarios (moved from tests/test_notes_mode_components.py)."""
from __future__ import annotations

from tests.test_notes_mode_components_support import *  # noqa: F401,F403
from tests.test_notes_mode_components_support import _assert_owned_by, _cases, _controller_methods  # noqa: F401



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
