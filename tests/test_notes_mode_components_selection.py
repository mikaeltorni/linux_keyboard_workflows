"""Tests for test_notes_mode_components: selection scenarios (moved from tests/test_notes_mode_components.py)."""
from __future__ import annotations

from tests.test_notes_mode_components_support import *  # noqa: F401,F403
from tests.test_notes_mode_components_support import _assert_owned_by, _cases, _controller_methods  # noqa: F401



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
