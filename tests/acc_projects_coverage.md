# ACC project integration

Runner: `ACC_PROJECTS_BACKEND=/home/mk/projects/.worktrees/agent_command_center/agent_command_center_feat-workspace-controls/scripts/acc_project_registry.py /home/mk/projects/phrase_automation/.venv/bin/python -m pytest -q tests/test_acc_projects.py tests/test_project_workspaces.py tests/test_workspace_placements_store.py tests/test_project_registry_capacity.py tests/test_notes_store.py tests/test_project_codex_instance.py tests/test_project_cannot_one_agent.py tests/test_project_rename.py` from the task checkout. The backend source is supplied by ACC_PROJECTS_BACKEND in these tests, and all metadata and notes use temporary paths.

| Behavior | Input and independent observation | Case |
| --- | --- | --- |
| inherited display | project workspace None => W6 (default); saved default 8 => W8 (default) | test_inherited_labels |
| explicit display | project W4 => W4 without default marker | test_inherited_labels |
| inherited launch | no assignment => PHRASE_AUTOMATION_WORKSPACE=6; W6 placement has monitor 2/tile right | test_inherited_launch |
| explicit launch | assigned W4 overrides default 6 | test_explicit_launch |
| notes preservation | reading/displaying metadata leaves notes file bytes unchanged | test_inherited_labels |

Plain sends and startup reopen: test_unassigned_fresh_and_startup_launch asserts W6 through the captured launcher and live-session callback. Deferred attaches retain None at the first launch, and the owning attach worker performs their placement.

Retained session-reopen tests now capture the defining module's workspace switch/move and require W6 while preserving note data and attach-only behavior. Existing unrelated `test_unpushed_overview_hotkey_reuses_parallel_prefetch` fails on the live baseline for its older ↑2 label expectation; exclude it from workspace verification.

Row 3: test_shared_workspace_roundtrip sets W3 via ACC and observes W3 through NotesStore, its project menu, and launch env without changing notes bytes. A Phrase workspace update to W4 and clear is immediately observed through the ACC backend; the legacy W2 assignment cannot revive after clear.

Row 4: test_catalog_shared_with_phrase tests menu add/update/reorder/delete against the ACC catalog, stable identities and unknown metadata preservation, and CLI-added projects read without notes writes. test_external_catalog_edit_during_note_write checks unrelated note changes preserve newer ACC project edits. test_unrelated_notes_catalog_stays_local checks an exported store does not adopt or overwrite the main catalog. Existing project merge, capacity, rename, Codex instance, cannot-one-agent, notes-store and Notes menu suites cover retained functionality.

Verification: the runner above passed 271 checks. The retained interface runner `ACC_PROJECTS_BACKEND=/home/mk/projects/.worktrees/agent_command_center/agent_command_center_feat-workspace-controls/scripts/acc_project_registry.py /home/mk/projects/phrase_automation/.venv/bin/python -m pytest -q tests/test_notes_mode.py tests/test_project_export.py tests/test_project_binding_generator.py tests/test_project_worktrees.py -k "not test_unpushed_overview_hotkey_reuses_parallel_prefetch"` passed 1026 checks, with the baseline case above deselected. All ten shared-project cases also passed twice in the same process with fresh fixtures. Compatibility checks preserve additions from older checkouts and prevent deleted projects from reappearing; launch traces redact credentials while retaining the actual launch environment.
