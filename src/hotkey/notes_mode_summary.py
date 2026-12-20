"""Inline AI summary editing and nonblocking ACC persistence."""
import subprocess
import threading
from evdev import ecodes


def save_summary_worker(session_id: str, summary: str) -> None:
    """Save an ACC title on a worker, leaving keyboard interception free.

    Parameters: session_id - stable ACC session id; summary - replacement text.
    Returns: None.
    """
    print(f'session_id={session_id} summary={summary}')
    try:
        subprocess.run(['agent-command-center', 'sessions', 'rename', session_id, summary],
                       timeout=10, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    print(None)


class NotesSummaryEditingMixin:
    """Route title editing independently from note body editing."""
    def _edit_selected(self, is_history):
        """Open a summary editor on a selected task with a registered title.

        Parameters: self - Notes controller; is_history - archived view flag.
        Returns: a swallowed key decision or existing note editor decision.
        """
        print(f'self={object.__repr__(self)} is_history={is_history}')
        target = self._entry_at_unified_index(self.cursor) if self.notes else None
        eligible = (not is_history and target is not None
                    and self._cursor_section() == 'in_progress')
        provider = self._agent_session_provider
        session_id = provider(target.id) if eligible and provider is not None else None
        if session_id:
            self._summary_session_id = session_id
            self._summary_note_id = target.id
            self._editor.reset(self._agent_title_for_entry(target))
            drafts = getattr(self.store, "drafts", None)
            if drafts is not None:
                drafts.restore(self._editor, summary_session=session_id)
            self.mode = 'summary_edit'
            self.overlay.update(self._render_view())
            result = (False, None, None)
        else:
            result = super()._edit_selected(is_history)
        print(result)
        return result

    def _handle_view(self, event, shift_down, ctrl_down=False, alt_down=False,
                     meta_down=False, left_ctrl_down=None, right_ctrl_down=False):
        """Delegate parsed browse keys or route the active summary editor.

        Parameters: self - Notes controller; event - key event; shift_down - held
            Shift keys; ctrl_down - Ctrl state; alt_down - Alt state; meta_down -
            Super state; left_ctrl_down - left Ctrl state; right_ctrl_down - right Ctrl state.
        Returns: the input route decision.
        """
        print(f'self={object.__repr__(self)} event={event} shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down} meta_down={meta_down} left_ctrl_down={left_ctrl_down} right_ctrl_down={right_ctrl_down}')
        if self.mode == 'summary_edit':
            result = self._handle_summary_key(event, shift_down, ctrl_down, alt_down, meta_down)
        else:
            result = super()._handle_view(event, shift_down, ctrl_down, alt_down, meta_down,
                                         left_ctrl_down=left_ctrl_down, right_ctrl_down=right_ctrl_down)
        print(result)
        return result

    def _handle_summary_key(self, event, shift_down, ctrl_down, alt_down, meta_down):
        """Edit the draft, save with Enter, or discard with Escape.

        Parameters: self - Notes controller; event - key event; shift_down - held
            Shift keys; ctrl_down - Ctrl state; alt_down - Alt state; meta_down - Super state.
        Returns: a swallowed key decision.
        """
        print(f'self={object.__repr__(self)} event={event} shift_down={shift_down} ctrl_down={ctrl_down} alt_down={alt_down} meta_down={meta_down}')
        if event.code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER, ecodes.KEY_ESC):
            draft = ' '.join(self._editor.buffer.split())
            if event.code != ecodes.KEY_ESC and draft:
                self._save_summary_async(self._summary_session_id, draft)
            self.mode = 'view'
            self._summary_note_id = None
            self._editor.reset('')
        elif not alt_down and not meta_down:
            if not self._editor.apply_editing_key(event.code, ctrl_down):
                char = self._resolve_char(event.code, shift_down, False)
                if char and not ctrl_down and char.isprintable():
                    self._editor.insert(char)
        self.overlay.update(self._render_view())
        result = (False, None, None)
        print(result)
        return result

    def _agent_title_for_entry(self, entry):
        """Render the live draft in the selected row's summary position.

        Parameters: self - Notes controller; entry - displayed note or None.
        Returns: draft with caret, or the normal AI summary.
        """
        print(f'self={object.__repr__(self)} entry={entry}')
        if self.mode == 'summary_edit' and entry is not None and entry.id == self._summary_note_id:
            result = '✎ ' + self._editor.render()
        else:
            result = super()._agent_title_for_entry(entry)
        print(result)
        return result

    def _save_summary_async(self, session_id, summary):
        """Schedule persistence without subprocess or disk I/O on the input thread.

        Parameters: self - Notes controller; session_id - ACC identity; summary - draft.
        Returns: None.
        """
        print(f'self={object.__repr__(self)} session_id={session_id} summary={summary}')
        threading.Thread(target=save_summary_worker, args=(session_id, summary),
                         name='notes-summary-save', daemon=True).start()
        print(None)

    def _text_entry_active(self):
        """Keep global browse shortcuts out of the summary typing field.

        Parameters: self - Notes controller.
        Returns: whether a text editor owns the current key.
        """
        result = self.mode == 'summary_edit' or super()._text_entry_active()
        return result
