"""Desktop key ownership precedes modal keyboard capture."""

from . import notes_keymap


def desktop_key(event, modifiers, notes_active, review_or_question, hover):
    """Keep desktop chords paired across modifier and overlay transitions.
    Parameters: event - observed key, modifiers - physical and forwarded state,
    notes_active - Notes visible, review_or_question - higher priority overlay,
    hover - registered taskbar target.
    Returns: whether the router should forward the event immediately.

    Never print or perform blocking I/O on the grabbed input thread.
    """
    if event.value != 1:
        return modifiers.is_forwarded_down(event.code)
    # Shift can precede Super in GNOME's screenshot chord. Forward modifier
    # presses in either order so the desktop receives the entire combination.
    if (event.code in modifiers.shift_down or event.code in modifiers.ctrl_down
            or event.code in modifiers.alt_down):
        return True
    if not modifiers.meta_pressed:
        return False
    if review_or_question:
        return True
    if notes_active:
        return not notes_keymap.preset_chord(
            event.code, modifiers.ctrl_pressed, modifiers.meta_pressed,
            modifiers.shift_down, modifiers.alt_pressed,
        )
    # A hovered tile is a desktop target. The console dispatcher checks expiry
    # and preserves the exact session identity. All other Super keys pass.
    return not (hover and notes_keymap.console_function_key_action(event.code))
