# Completed direct-launch review discovery

Authoritative capability ledger: `/home/mk/projects/agent_command_center/tmp/workflow/fb9aee10357943eea0b336cc4326e25e.md`, row 1.

Original evidence: registry `68758d42fec543c68a29582948603087` and tmux `acc-codex-68758d42fec5` are live; Phrase log at 2026-10-09 14:46:43 and 14:46:47 reports `tokens=[]` for `Restore cursor pointer - linux_window_selection_indicator_fix-restore-pointer ·2`. Tracker has `active_turn=False` and no note link. The idle filter rejects it before title/worktree resolution.

| Operation | Rejection class | Rejected public input | Validation owner | Expected rejection | Test and immediate public observations |
| --- | --- | --- | --- | --- | --- |
| build_review_sessions | Success, Codex/Claude/Grok idle and active Codex | Exact live unlinked launch | build_review_sessions eligibility | One target even after turn completion | test_direct_live_launch_remains_reviewable: exact token, empty note, task path, launch root; match screenshot title; inspect resolver identity; inputs equal independent deep copy |
| build_review_sessions | Nonlive pane | tmux_sessions=[] | _live_registry_session_for_agent | [] | test_direct_idle_review_requires_exact_live_launch[nonlive]: [] then unchanged copied metadata and resolver not called |
| build_review_sessions | Launch mismatch | Wrong feature, kind, project or missing tracker token | _live_registry_session_for_agent / builder metadata | [] | same test[wrong-feature/wrong-kind/wrong-project/missing-token]: [] then unchanged metadata and no resolution |
| build_review_sessions | Ambiguous ownership | Two exact live rows for same launch | _live_registry_session_for_agent | [] | same test[ambiguous]: [] then unchanged metadata and no resolution |
| build_review_sessions | Linked note outside In Progress | Idle linked-note with empty progress membership | build_review_sessions eligibility | [] | test_idle_linked_note_still_requires_in_progress_membership: [] then same fixture yields correct note only with explicit In Progress membership |
| open_for_title | Focused title success | Exact screenshot title | match_sessions_for_title | Correct session and loading job | test_reported_title_opens_focused_review_without_gui_or_notes_edits: exact token and worktree, queued background work loads exact task checkout |
| open_for_title | Unrelated title | Unrelated terminal - no worktree | match_sessions_for_title | No session/job | same test: sessions=[] and no repository load before close |

Typed metadata APIs introduce no numeric or raw command operands; conversion and command-operand shape checks are inapplicable. They reject by empty results, not expected exceptions. No public query is added, and no mutable application state is changed. Existing checks in test_code_review_sessions.py retain linked-note eligibility, active/nonlive filtering and ambiguous title handling; retained resolver/controller/monitor checks cover exact worktree ownership, safe input return and no unintended completion. All new fixtures are independent; GUI, controller jobs and resolver effects are injected. No live notes are written or user terminals closed.

Runner: `/home/mk/projects/phrase_automation/.venv/bin/python -m pytest -q tests/test_review_unlinked_sessions.py tests/test_code_review_sessions.py` from the Phrase task worktree.

Post-repair controller fixture correction: rendering also queues background work. Run captured jobs against a mocked repository and assert its one exact checkout load, rather than incorrectly assuming the submitter only receives a single load job. Unknown titles may queue rendering but never load a repository. This changes a test assumption, not the contract expectation.

Observed verification: pre-repair 4 failed / 19 passed for the focused builder/controller suite. After repair, the focused plus retained session, resolver, named-worktree, controller, cleanup and monitor suites passed: 227 tests. Repeating the new file twice in the same process passed all 24 cases. Real registry/agent/title/transcript replay selected the exact reported token and linux_window_selection_indicator_fix-restore-pointer worktree. No real window was opened or closed by verification.
