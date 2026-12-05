# Instant push hotkey checks

Run from the task or live checkout with the existing interpreter:

```sh
/home/mk/projects/phrase_automation/.venv/bin/python -m pytest -q tests/test_unpushed_push_hotkey.py tests/test_project_unpushed.py tests/test_public_push_review.py tests/test_notes_help.py tests/test_notes_mode.py
```

All notes stores are temporary. All pushes are mocked; fixture Git commands use local repos only.

| Operation / rule | Executable case and independent expected result |
| --- | --- |
| Ctrl+Shift+P, private/public/unknown | `test_ctrl_shift_p_private_branch_pushes_without_selection_or_review`, `test_ctrl_shift_p_public_pushes_without_review_menu`, `test_ctrl_shift_p_unknown_visibility_pushes_without_confirmation`: one explicit main ref push after hotkey; mode remains view; no pending confirmation. |
| Ctrl+Alt+P privacy filter | `test_ctrl_alt_p_pushes_verified_private_branches_without_selection`, `test_direct_hotkey_pushes_unique_current_branches_and_excludes_worktrees[True]`: only verified-private repositories pushed; public and unknown excluded. |
| All visible projects; aliases; current topic branch; hidden/worktree exclusion | `test_direct_hotkey_pushes_unique_current_branches_and_excludes_worktrees[False]`: exactly priv/pub/mystery, one push per repo, only refs/heads/topic; temporary notes bytes unchanged. |
| Async handler; job queue | `test_hotkey_does_not_run_push_synchronously_on_handler`, `test_public_direct_push_also_off_thread`, `test_repo_scan_job_queues_each_current_project_branch_without_selection`: no push on handler; scan queues one job per current project. |
| Nothing to push | `test_nothing_to_push_when_counts_zero`, `test_ctrl_alt_p_with_only_public_repos_pushes_nothing`: no push and no confirmation. |
| Current branch selection and detached HEAD | `test_current_branch_plan_omits_inactive_branches_and_detached_head`: side only; detached yields no candidates; alias counted once. |
| Queued branch switches | `test_current_branch_push_rejects_branch_switch_after_scan`: failed result before push; local show-ref unchanged immediately afterward. |
| Worktree/behind/unknown ownership safeguards | Existing `test_branch_push_plan_ignores_linked_worktree_checkouts`, `test_branch_behind_existing_target_is_blocked_before_runner`, `test_branch_push_blocks_selected_branch_checked_out_in_linked_worktree`, `test_branch_push_fails_closed_when_worktree_state_is_unavailable`: no captured push; explanatory failure retained. |
| Failures and result feedback | `test_failed_push_job_raises_so_the_queue_marks_it_failed`, `test_push_result_popup_dismisses_on_any_key`: failures reported; result popup appears after push and dismisses on any key. |
| F1 discovery | `test_git_section_documents_direct_push_and_manual_review_controls`, `test_direct_push_hotkeys_are_reachable_from_f1_help`, `test_help_catalog_documents_ctrl_shift_p`: documented instant current-branch behavior. |

## Shared validation

These entrypoints are keyboard chords with no text or numeric operands, so missing/extra arguments and numeric conversion are inapplicable. Existing notes input tests cover dispatch. Manual reviewer/menu tests remain independent and unchanged except where setup previously used the now-direct hotkey. Existing planner all-branch mode remains available to explicit callers; the hotkeys opt into current-branch mode. Superseded hotkey picker/review expectations last applied at 9a52d734; direct hotkey cases replace them in this revision.

## Baseline limitations

The full hotkey file contains an unrelated existing failure in
`test_project_menu_draws_a_graph_only_for_the_hovered_project`: its permitted
character set excludes the graph's `K` units. The same case fails in unchanged
live master at 9a52d734. The direct-push regressions passed alongside it.

The accumulated notes-input suite also has a pre-existing expectation mismatch
in `test_unpushed_overview_hotkey_reuses_parallel_prefetch`: it expects `↑2 ↓1`,
while the unchanged renderer prints `local-only 2 · ↓1`. That exact case also
fails in unchanged live master at 9a52d734.

Observed revision checks: the first four listed files ran together with 137
passes and the one baseline graph failure; the accumulated notes-input file ran
with 963 passes and the one baseline recap-label failure. The five mutable
current-branch/scope regressions passed twice in one process with fresh pytest
fixtures (`-k 'direct_hotkey_pushes_unique or current_branch_plan_omits or
current_branch_push_rejects'`). No application changes were needed for a clean
install: the existing installer installs this source tree as an editable
package, and this change adds no runtime files or dependencies.
