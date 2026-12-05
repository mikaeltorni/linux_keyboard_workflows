# Focused completion session cleanup

Runner (from project root, using the existing environment):
`/home/mk/projects/phrase_automation/.venv/bin/python -m pytest -q tests/test_review_session_cleanup.py tests/test_code_review_state.py tests/test_code_review_controller.py tests/test_project_workspaces.py tests/test_interceptor_builder.py`

All stores and backups are temporary. Window resolution, tmux kills and window
closure are injected; no real desktop or user notes are modified by these checks.

| Public operation / rule | Executable case | Independent expectation |
| --- | --- | --- |
| Focused §+0 then Enter, recovered session without launch note link | test_confirmed_window_action_closes_recovered_session[complete] | Selected note moves to Done; resolve selected tmux, kill selected tmux, close its window 111; sibling remains in progress and window 222 stays untouched. |
| Monitor cache expires during move | same parametrized case | Session provider runs before the source entry disappears; captured id is used afterward. |
| Other shared window actions: archive, delete, todo | test_confirmed_window_action_closes_recovered_session[archive/delete/todo] | Correct destination or removal; same captured-session cleanup; sibling preserved. |
| Cancel confirmation | test_cancel_keeps_note_and_sessions | Escape leaves populated source and empty Done unchanged; zero cleanup calls. |
| Unknown title | test_unmatched_title_keeps_note_and_sessions | No selected note, no job, no mutation, no cleanup. |
| Missing source note | test_missing_note_does_not_close_cached_session | Completion returns None; no cleanup; unrelated populated source unchanged. |
| Legacy direct launch note link | test_direct_link_cleanup_remains_available | No cached id falls back to existing note-id cleanup. |
| Cleanup dependency failure | test_cleanup_failure_preserves_successful_move | Successful Done move remains successful; sibling is preserved. |
| Runtime monitor wiring | test_monitor_wires_completion_session_provider | Completion uses the same monitor provider as Notes, including recovered identities. |

Shared validation: these APIs accept typed note ids/actions, not numeric operand
commands; numeric conversion and missing/extra command operands are inapplicable.
Existing controller tests retain unknown-action, ambiguous-title, cancellation,
job-queue/input-return and failed completion checks. Existing workspace tests
retain resolve-before-kill ordering, missing-window handling and single-window scope.
