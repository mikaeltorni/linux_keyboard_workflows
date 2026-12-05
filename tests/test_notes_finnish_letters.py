"""Finnish/Swedish letters must type into notes compose and inline edit.

The interceptor never sees X11 compose; notes text-entry resolves characters
through a real ``KeyTranslator`` merged with the curated fi/se keymap. These
tests drive that shipped path (not a mocked ``keycode_to_char``).
"""

from evdev import ecodes

from src.keyboard.resolver_localectl import LocalectlResolver
from src.keyboard.translator import KeyTranslator
from tests.test_notes_mode import _controller, _event


def _finnish_notes_controller(tmp_path, notes=()):
    """Build a notes controller whose translator uses the shipped fi keymap."""
    controller, overlay, store = _controller(tmp_path, notes=notes)
    keymap = LocalectlResolver()._build_keymap("fi")
    controller.translator = KeyTranslator(system_keymap=keymap)
    return controller, overlay, store


def test_compose_inserts_finnish_letters_from_dedicated_keys(tmp_path):
    """Unshifted ö/ä/å keys insert those letters; Shift inserts Ö/Ä/Å."""
    controller, _, _ = _finnish_notes_controller(tmp_path)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_APOSTROPHE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SEMICOLON), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFTBRACE), shift_down=set())
    assert controller._editor.buffer == "äöå"

    controller.handle(
        _event(ecodes.KEY_APOSTROPHE), shift_down={ecodes.KEY_LEFTSHIFT}
    )
    controller.handle(
        _event(ecodes.KEY_SEMICOLON), shift_down={ecodes.KEY_LEFTSHIFT}
    )
    controller.handle(
        _event(ecodes.KEY_LEFTBRACE), shift_down={ecodes.KEY_LEFTSHIFT}
    )
    assert controller._editor.buffer == "äöåÄÖÅ"


def test_compose_apostrophe_key_still_inserts_apostrophe(tmp_path):
    """The Finnish apostrophe (backslash position) still types ``'``, not ``ä``."""
    controller, _, _ = _finnish_notes_controller(tmp_path)
    controller.enter_compose()

    controller.handle(_event(ecodes.KEY_BACKSLASH), shift_down=set())
    controller.handle(_event(ecodes.KEY_APOSTROPHE), shift_down=set())
    assert controller._editor.buffer == "'ä"


def test_inline_edit_inserts_finnish_letters_from_dedicated_keys(tmp_path):
    """F2 inline edit inserts äöå / ÄÖÅ from the dedicated Nordic keys."""
    controller, _, store = _finnish_notes_controller(tmp_path, notes=["x"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_F2), shift_down=set())
    assert controller.mode == "text_edit"

    controller.handle(_event(ecodes.KEY_APOSTROPHE), shift_down=set())
    controller.handle(_event(ecodes.KEY_SEMICOLON), shift_down=set())
    controller.handle(_event(ecodes.KEY_LEFTBRACE), shift_down=set())
    controller.handle(
        _event(ecodes.KEY_APOSTROPHE), shift_down={ecodes.KEY_LEFTSHIFT}
    )
    controller.handle(
        _event(ecodes.KEY_SEMICOLON), shift_down={ecodes.KEY_LEFTSHIFT}
    )
    controller.handle(
        _event(ecodes.KEY_LEFTBRACE), shift_down={ecodes.KEY_LEFTSHIFT}
    )
    assert controller._editor.buffer == "xäöåÄÖÅ"

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert store.read_entries_sorted()[0].text == "xäöåÄÖÅ"
