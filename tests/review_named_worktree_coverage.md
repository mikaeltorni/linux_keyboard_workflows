# Named review worktree regression coverage

Runner: `/home/mk/projects/phrase_automation/.venv/bin/python -m pytest tests/test_review_named_worktree.py tests/test_code_review_worktree_resolver.py tests/test_code_review_sessions.py tests/test_code_review_repository.py tests/test_code_review_controller.py -q`.
Fixtures use fresh temporary Git repositories, synthetic structured rollout calls,
and read-only review loading; no GTK window, live notes writes or AI calls.

| Rule | Fixture and independent expected result | Executable case |
| --- | --- | --- |
| Exact reported review mismatch | Tracker launches in another repository, UUID absent; exact matched registry owns runtime UUID; screenshot title ends `·2`; expect named ACC worktree and task-owned file only | test_review_uses_named_foreign_worktree_and_its_diff |
| Count is display metadata | No suffix, `·2`, and `·2 [↑3 ↓1]`; expect same named worktree | test_review_uses_named_foreign_worktree_and_its_diff (parameterized) |
| Title beats later diagnostic worktree | Session log touches task then another linked checkout; expect named task, not most recent unrelated checkout | named-worktree fixture plus first case |
| Exact native home | Tracker omits home; registry CODEX_HOME points at temporary account home; same exact task resolves | test_registry_home_and_runtime_id_are_forwarded_without_mutation |
| No data mutation | After session building, original registry/agent dictionaries equal independent deep copies | test_registry_home_and_runtime_id_are_forwarded_without_mutation |
| Runtime session switches | Cached resolver first reads one native rollout; same launch receives a new runtime UUID and new named task; expect only the new task checkout | test_registry_runtime_change_refreshes_cached_session |
| No cross-launch borrowing | Tracker has an old account home/command and another registry row has a wrong runtime; exact launch selects its own home and rollout | test_exact_launch_runtime_wins_over_other_registry_rows |
| Non-Codex title resolution | Claude's registered task plus `·2` suffix; expect task path without transcript scan | test_registered_title_counter_resolves_for_claude |
| Earlier validation/filtering | Missing/deleted plan paths, malformed JSONL and prompt/output workdir spoofing retain launch fallback; title matching stays unique | existing test_code_review_worktree_resolver.py and test_code_review_sessions.py |

No command operand parser is introduced: input is cached tracker/registry metadata
and a live window title. Missing/malformed metadata uses existing safe fallback;
unknown transcript text cannot select a checkout. All fixture lifecycle assertions
and authored tests document and trace their inputs and normal returns.
