"""Unit tests for command-entry mode independent of sequence routing."""

from unittest.mock import MagicMock

from evdev import ecodes

from src.hotkey.command_mode import CommandModeController
from src.hotkey_binding import HotkeyBinding


class RecordingOverlay:
    """Overlay double recording command-mode lifecycle calls."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("set_color", color))


def _event(code: int, value: int):
    event = MagicMock()
    event.code = code
    event.value = value
    return event


def _binding() -> HotkeyBinding:
    return HotkeyBinding(
        sequence="ki",
        action="command_overlay",
        description="Kitty instance",
        script="scripts/kitty_single_launcher.py",
        overlay_color="rgba(255, 111, 60, 0.9)",
        sound="sounds/kitten.mp3",
    )


def _controller():
    translator = MagicMock()
    translator.keycode_to_char.side_effect = {
        ecodes.KEY_L: "l",
        ecodes.KEY_S: "s",
    }.get
    translator.keycode_to_shifted_char.side_effect = {
        ecodes.KEY_L: "L",
    }.get
    overlay = RecordingOverlay()
    sound_player = MagicMock()
    controller = CommandModeController(
        translator=translator,
        overlay=overlay,
        sound_player=sound_player,
    )
    return controller, overlay, sound_player


def test_enter_starts_colored_command_capture_and_plays_sound():
    controller, overlay, sound_player = _controller()
    binding = _binding()

    controller.enter(binding)

    assert controller.active is True
    assert controller.buffer == ""
    sound_player.play.assert_called_once_with(binding.sound)
    assert overlay.calls == [
        ("set_color", binding.overlay_color),
        ("show", "", True),
    ]


def test_handle_buffers_edits_and_submits_command():
    controller, overlay, _ = _controller()
    binding = _binding()
    controller.enter(binding)

    controller.handle(_event(ecodes.KEY_L, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_S, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_BACKSPACE, 1), shift_down=set())
    decision = controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())

    assert decision == (False, binding, None)
    assert controller.consume_submitted_command() == "l"
    assert controller.active is False
    assert ("update", "ls█") in overlay.calls
    assert ("update", "l█") in overlay.calls
    assert overlay.calls[-2:] == [("set_color", None), ("hide",)]


def test_handle_uses_shifted_character_when_shift_is_held():
    controller, _, _ = _controller()
    binding = _binding()
    controller.enter(binding)

    controller.handle(
        _event(ecodes.KEY_L, 1),
        shift_down={ecodes.KEY_LEFTSHIFT},
    )
    controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())

    assert controller.consume_submitted_command() == "L"


def test_escape_and_empty_enter_cancel_without_submission():
    for cancel_code in (ecodes.KEY_ESC, ecodes.KEY_ENTER):
        controller, _, _ = _controller()
        controller.enter(_binding())

        decision = controller.handle(_event(cancel_code, 1), shift_down=set())

        assert decision == (False, None, None)
        assert controller.active is False
        assert controller.consume_submitted_command() is None


def test_release_forwarding_is_delegated_for_previously_forwarded_key():
    controller, _, _ = _controller()
    controller.enter(_binding())
    forward = MagicMock(return_value=(True, None, None))
    event = _event(ecodes.KEY_RIGHTALT, 0)

    decision = controller.handle(
        event,
        shift_down=set(),
        forwarded_down={ecodes.KEY_RIGHTALT},
        forward=forward,
    )

    assert decision == (True, None, None)
    forward.assert_called_once_with(event)


def test_unmapped_key_press_is_swallowed_without_changing_buffer():
    controller, overlay, _ = _controller()
    controller.enter(_binding())

    decision = controller.handle(_event(ecodes.KEY_F12, 1), shift_down=set())

    assert decision == (False, None, None)
    assert controller.buffer == ""
    assert overlay.calls[-1] == ("show", "", True)


# --- Console-style line editing -------------------------------------------

# A small letter/space keymap so editing tests can type real words. Maps each
# evdev key code to the character it produces in the curated layout.
_TYPING_KEYS = {
    ecodes.KEY_A: "a",
    ecodes.KEY_B: "b",
    ecodes.KEY_C: "c",
    ecodes.KEY_D: "d",
    ecodes.KEY_E: "e",
    ecodes.KEY_L: "l",
    ecodes.KEY_O: "o",
    ecodes.KEY_R: "r",
    ecodes.KEY_S: "s",
    ecodes.KEY_W: "w",
    ecodes.KEY_SPACE: " ",
}


def _editing_controller():
    """Controller whose translator can type arbitrary words for edit tests."""
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    controller = CommandModeController(
        translator=translator,
        overlay=RecordingOverlay(),
        sound_player=MagicMock(),
    )
    controller.enter(_binding())
    return controller


def _type(controller, text, value=1):
    """Type each character of ``text`` by replaying its key event."""
    reverse = {char: code for code, char in _TYPING_KEYS.items()}
    for char in text:
        controller.handle(_event(reverse[char], value), shift_down=set())


def test_characters_insert_at_the_cursor_not_only_at_the_end():
    controller = _editing_controller()
    _type(controller, "ls")
    # Move the cursor between 'l' and 's', then insert 'o'.
    controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set())
    _type(controller, "o")

    assert controller.buffer == "los"
    assert controller.cursor == 2


def test_render_places_caret_at_cursor_position():
    controller = _editing_controller()
    _type(controller, "abc")
    controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set())

    assert controller._render() == "ab█c"


def test_arrow_keys_clamp_at_the_buffer_edges():
    controller = _editing_controller()
    _type(controller, "ab")
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set())
    assert controller.cursor == 0
    for _ in range(5):
        controller.handle(_event(ecodes.KEY_RIGHT, 1), shift_down=set())
    assert controller.cursor == 2


def test_home_and_end_jump_to_line_edges():
    controller = _editing_controller()
    _type(controller, "abc")
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_END, 1), shift_down=set())
    assert controller.cursor == 3


def test_ctrl_a_and_ctrl_e_jump_to_line_edges():
    controller = _editing_controller()
    _type(controller, "abc")
    controller.handle(_event(ecodes.KEY_A, 1), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 0
    controller.handle(_event(ecodes.KEY_E, 1), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 3
    # The Ctrl shortcut must not have inserted a literal 'a' or 'e'.
    assert controller.buffer == "abc"


def test_ctrl_arrows_move_by_word():
    controller = _editing_controller()
    _type(controller, "cd ros")
    controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 3  # start of "ros"
    controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 0  # start of "cd"
    controller.handle(_event(ecodes.KEY_RIGHT, 1), shift_down=set(), ctrl_down=True)
    assert controller.cursor == 2  # end of "cd"


def test_delete_key_removes_character_after_cursor():
    controller = _editing_controller()
    _type(controller, "abc")
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE, 1), shift_down=set())
    assert controller.buffer == "bc"
    assert controller.cursor == 0


def test_backspace_deletes_before_cursor_in_the_middle():
    controller = _editing_controller()
    _type(controller, "abc")
    controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_BACKSPACE, 1), shift_down=set())
    assert controller.buffer == "ac"
    assert controller.cursor == 1


def test_ctrl_w_deletes_word_before_cursor():
    controller = _editing_controller()
    _type(controller, "cd ros")
    controller.handle(_event(ecodes.KEY_W, 1), shift_down=set(), ctrl_down=True)
    assert controller.buffer == "cd "
    assert controller.cursor == 3


def test_ctrl_backspace_deletes_word_before_cursor():
    controller = _editing_controller()
    _type(controller, "cd ros")
    controller.handle(_event(ecodes.KEY_BACKSPACE, 1), shift_down=set(), ctrl_down=True)
    assert controller.buffer == "cd "


def test_ctrl_delete_deletes_word_after_cursor():
    controller = _editing_controller()
    _type(controller, "cd ros")
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_DELETE, 1), shift_down=set(), ctrl_down=True)
    assert controller.buffer == " ros"
    assert controller.cursor == 0


def test_ctrl_u_deletes_to_start_of_line():
    controller = _editing_controller()
    _type(controller, "cd ros")
    controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_U, 1), shift_down=set(), ctrl_down=True)
    assert controller.buffer == "s"
    assert controller.cursor == 0


def test_ctrl_k_deletes_to_end_of_line():
    controller = _editing_controller()
    _type(controller, "cd ros")
    controller.handle(_event(ecodes.KEY_HOME, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_RIGHT, 1), shift_down=set())
    controller.handle(_event(ecodes.KEY_K, 1), shift_down=set(), ctrl_down=True)
    assert controller.buffer == "c"
    assert controller.cursor == 1


def test_autorepeat_navigation_moves_the_cursor():
    controller = _editing_controller()
    _type(controller, "abc")
    # value 2 is an autorepeat event; holding Left must still move the cursor.
    controller.handle(_event(ecodes.KEY_LEFT, 2), shift_down=set())
    assert controller.cursor == 2


def test_edited_buffer_is_submitted_verbatim_without_the_caret():
    controller = _editing_controller()
    _type(controller, "cd ros")
    controller.handle(_event(ecodes.KEY_LEFT, 1), shift_down=set(), ctrl_down=True)
    _type(controller, "abc")  # insert before "ros"
    decision = controller.handle(_event(ecodes.KEY_ENTER, 1), shift_down=set())

    binding = decision[1]
    assert binding is not None
    assert controller.consume_submitted_command() == "cd abcros"
