# §+0 review skip coverage

Runner: `python3 -m pytest -q tests/test_code_review_skip.py tests/test_code_review_controller.py` from the Phrase Automation worktree root.

| Surface | Case | Saved assertion and expected result |
| --- | --- | --- |
| Scoped task review | Ctrl+Enter / keypad Enter | `test_ctrl_enter_skips_scoped_review_and_enters_completion_confirmation` opens with `open_for_title`, forbids all subsequent repository/generator calls, checks the footer and immediate Done confirmation without accepting/committing, then confirms only the selected note. This reproduces the logged Git staging timeout and lock failure by making the Git boundary fail if reached. |
| Cancellation | Esc, Backspace, Left | `test_skip_review_can_be_cancelled_without_commit_or_completion` asserts no commits and no completion before and immediately after each cancellation, plus the closed overlay or kept-in-progress message. |
| Input responsiveness | Deferred workers | `test_skip_returns_before_any_background_or_state_io` leaves workers queued, asserts immediate pending confirmation, zero Git/state clear calls, and Esc closes without waiting for a worker. |
| Runtime completion | Confirmed selected task | `test_skip_completion_uses_runtime_job_and_closes_only_selected_session` uses temporary notes and the runtime builder, observes both populated source and empty Done before confirmation, checks queuing alone changes neither, then runs the captured job and verifies only the selected task moves and its captured session/window closes. |
| Help catalog | F1 | `test_skip_shortcut_is_in_f1_help` asserts the chord and Git-preservation wording exist in the help entries. |
| Ordinary review | Ctrl+Enter | `test_ctrl_enter_does_not_skip_an_unscoped_review` opens the normal review and confirms the chord does not commit or mark the review complete. |
| Existing acceptance | Enter | `test_scoped_review_enter_finishes_after_every_file_is_reviewed` remains the regression for the normal file-by-file review and completion path. |

Each test gets a fresh temporary controller/workspace from the existing `_controller` test fixture. The new tests exercise `CodeReviewController.open_for_title` and `handle_key`; no live notes data is read or changed.

The old commit-on-skip expectation last held at cab3130; it is replaced by immediate confirmation with zero Git calls. Ordinary reviewed acceptance retains its snapshot guards and existing commit checks.
