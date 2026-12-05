# F2 Notes summary editor
| Form | Success | Rejection / preservation | Owner |
| --- | --- | --- | --- |
| F2 selected AI summary | test_f2_edits_summary_without_rewriting_note | missing AI summary retains text editor: test_f2_without_summary_keeps_note_editor | NotesSummaryEditingMixin._edit_selected |
| Enter | test_f2_edits_summary_without_rewriting_note | blank draft does not save | handle_summary_key |
| Esc | test_summary_edit_cancels_without_saving | public store reads show unchanged text/summary | handle_summary_key |
No command operands or numeric conversion in key interface. All stores temporary. Existing note-text tests remain current; no new public state query introduced. Parser is existing key-to-character translator; summary effects owned by save worker; key dispatcher delegates. Worker uses subprocess on background thread, never evdev thread.
Blank draft preserves both public fields: test_blank_summary_preserves_store. Global typing classification delegates to the existing predicate plus summary_edit; no storage or subprocess on key thread.

F2 repair: success, blank, and Esc use actual public typing/Ctrl+U rather than private editor reset; baseline raises AttributeError from incorrect editor method; fixed to existing apply_editing_key owner.

F3 — In Progress: test_f2_renames_in_progress_live_summary covers a live title before persistence, real typed key reflected in row, Enter worker request, unchanged task body. Existing F2/blank/Escape cases retained.

F4 — only In Progress summaries: all earlier summary edit/cancel/blank bodies now seed in_progress_notes. test_f2_non_progress_keeps_task_text_editor parametrizes todo, blocked, scheduled, done, history; public F2/type/Enter leaves summary unchanged and preserves existing text-edit behavior.

F5 synchronization: test_summary_sync.py/test_cli_rename_updates_linked_notes_summary uses real ACC registry rename, mocked tmux boundary, public monitor.poll_once and NotesStore reads; all state temporary. Exact note id and notes path linkage survive; task text and title worktree suffix preserved.
