"""Key autorepeat gating for the notes overlay.

Decides whether a held key may fire again while the notes overlay is open,
keeping list navigation and time-field editing repeatable while blocking
repeat on destructive or one-shot actions.
"""

from __future__ import annotations

from evdev import (
    ecodes,
)
from .notes_keymap import (
    PRIORITY_KEYS,
    _AUTOREPEAT_TIME_EDITOR_MODES,
    _AUTOREPEAT_VERTICAL_LIST_MODES,
    _PROJECT_DIGIT_SLOTS,
    _line_editor_autorepeat_allowed,
)


class NotesAutorepeatMixin:
    """Autorepeat policy for keys held down while the notes overlay is open."""

    def _autorepeat_allowed(
        self,
        code: int,
        *,
        shift_down: set[int],
        ctrl_down: bool,
        alt_down: bool,
        meta_down: bool = False,
        caps_lock: bool,
    ) -> bool:
        """Return whether an autorepeat (``event.value == 2``) may reach handlers.

        Navigation-only keys repeat while held; every path that mutates notes,
        toggles marks/filters, confirms submenu actions, launches agents, pastes,
        or saves is single-fire. The armed hold-to-sweep key is blocked earlier
        in :meth:`handle`; plain ↑/↓ autorepeat still applies sweep on repeats.
        Parameters: self - Notes controller, code - keycode, shift_down - held Shift keys, ctrl_down - Ctrl state, alt_down - Alt state, meta_down - Super state, caps_lock - Caps Lock state.
        Returns: whether to repeat.
        """
        mode = self.mode
        if (
            self._pending_delete is not None
            or self._pending_project_delete is not None
            or self._pending_project_merge is not None
            or self._pending_paste is not None
            or self._pending_prompt_copy is not None
            or self._pending_agent_untagged is not None
            or self._pending_unpushed_push is not None
            or self._pending_push_result is not None
            or self._pending_reset_warning is not None
        ):
            # Type-name project delete still needs LineEditor autorepeat for
            # backspace/cursor while the red confirm is open.
            if self._pending_project_delete is not None:
                if _line_editor_autorepeat_allowed(code, ctrl_down):
                    return True
                return self._resolve_char(code, shift_down, caps_lock) is not None
            # Destination pick for project merge: hold ↑/↓ to walk the list.
            if (
                self._pending_project_merge is not None
                and self._pending_project_merge.get("stage") == "pick_dest"
                and not alt_down
                and code in (ecodes.KEY_UP, ecodes.KEY_DOWN)
            ):
                return True
            return False
        if mode in _AUTOREPEAT_VERTICAL_LIST_MODES:
            return not alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN)
        if mode in _AUTOREPEAT_TIME_EDITOR_MODES:
            # Alt+←/→ cycle fields and Alt+↑/↓ adjust the active field; holding
            # an Alt+arrow keeps cycling or adjusting so the value can be edited
            # fast without tapping the key once per step. Plain ↑/↓ (no Alt)
            # leave the editor and resume list navigation, so they stay
            # single-fire to avoid skipping past notes while held.
            if alt_down and code in (
                ecodes.KEY_LEFT,
                ecodes.KEY_RIGHT,
                ecodes.KEY_UP,
                ecodes.KEY_DOWN,
            ):
                return True
            return False
        if mode in ("calendar", "recurring"):
            # Held arrows browse months (calendar) or weeks (recurring tab);
            # neither mutates a note, so autorepeat is safe.
            return code in (
                ecodes.KEY_LEFT,
                ecodes.KEY_RIGHT,
                ecodes.KEY_UP,
                ecodes.KEY_DOWN,
            )
        if mode == "text_edit":
            # Metadata hotkeys (priority/project/tag/model/effort/preset) are
            # single-fire so a held chord never ripples the change; only caret
            # movement, deletion and plain typing repeat while held.
            if alt_down or meta_down:
                return False
            if ctrl_down:
                # Ctrl+H/M/L are priority (single-fire); Ctrl+digit is a project
                # slot (single-fire). Word-wise motion/deletion may still repeat.
                if code in PRIORITY_KEYS or code in _PROJECT_DIGIT_SLOTS:
                    return False
                return _line_editor_autorepeat_allowed(code, ctrl_down)
            if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
                return True
            if _line_editor_autorepeat_allowed(code, ctrl_down):
                return True
            # Digits repeat as text like any other character; slot assignments
            # are only reachable under a modifier (handled above).
            return self._resolve_char(code, shift_down, caps_lock) is not None
        if mode == "search":
            # Let the caret blink-forward and char autorepeat while a key is
            # held, exactly like the compose editor's single-line input.
            if _line_editor_autorepeat_allowed(code, ctrl_down):
                return True
            return self._resolve_char(code, shift_down, caps_lock) is not None
        if mode == "task_split_prompt":
            if _line_editor_autorepeat_allowed(code, ctrl_down):
                return True
            return self._resolve_char(code, shift_down, caps_lock) is not None
        if mode == "goal_refinement":
            result = self._goal_refinement_result
            if result is not None and result.status == "questions":
                if _line_editor_autorepeat_allowed(code, ctrl_down):
                    return True
                return self._resolve_char(code, shift_down, caps_lock) is not None
            return False
        if mode == "compose":
            if meta_down:
                # Ctrl+Super+digit is the agent-preset slot (single-fire), matching
                # the browse list and inline text editor so a held chord never
                # re-toggles the draft's preset.
                return False
            if ctrl_down:
                # Word-wise cursor motion and word deletes may repeat while
                # held; every other Ctrl chord stays single-fire.
                return _line_editor_autorepeat_allowed(code, ctrl_down)
            if alt_down:
                if code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
                    return True
                # ↑/↓ adjust the active time field in the centered date popup.
                # Hold the arrow to keep adjusting so the value edits fast
                # without tapping once per step. Only repeat while a time block
                # is actually shown; with no time block the arrow remains normal
                # compose navigation.
                if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
                    return self._compose_time_focus is not None
                return False
            if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
                # Hold ↑/↓ to keep moving between lines of a multi-line note;
                # at the first/last line the move falls through to peeking the
                # notes list (which leaves compose mode after the first press).
                return True
            if _line_editor_autorepeat_allowed(code, ctrl_down):
                return True
            return self._resolve_char(code, shift_down, caps_lock) is not None
        if mode in ("project_config", "tag_config"):
            if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
                return True
            field = (
                self._project_field if mode == "project_config" else self._tag_field
            )
            text_fields = (0, 1) if mode == "project_config" else (0,)
            if field not in text_fields:
                return False
            if _line_editor_autorepeat_allowed(code, ctrl_down):
                return True
            return self._resolve_char(code, shift_down, caps_lock) is not None
        if mode == "group_config":
            if _line_editor_autorepeat_allowed(code, ctrl_down):
                return True
            return self._resolve_char(code, shift_down, caps_lock) is not None
        return False
