# Agent startup prompt coverage

Run the launch coverage from the Notes task checkout with `/home/mk/projects/linux_keyboard_workflows/.venv/bin/python -m pytest tests/test_agent_startup_prompt.py tests/test_note_launch_cli.py tests/test_notes_mode_*.py -k 'startup or existing_worktree or launch or send or schedule or retry or handoff or argv or alt_enter or images or backing_out_of_cca or prompt or night'`.

Run the component contracts with `/home/mk/projects/linux_keyboard_workflows/.venv/bin/python -m pytest tests/test_notes_mode_components.py -k 'not controller_init_stays_below_the_extraction_budget'`.

| Public interface | Requirement | Assertion |
| --- | --- | --- |
| NotesAgentLaunchMixin._build_agent_argv | Every configured harness preserves one task argument and images without appending `Session startup:` / `AGENTS.md` / `CLAUDE.md` suffix text | test_notes_launch_omits_session_startup_suffix for ca/cca/ga/oa/na/qa/oca/cla |
| _worktree_agent_prompt / _wip_worktree_prompt | Verify assigned existing checkout first; preserve branch/path, do not duplicate checkout; retire removed skill name | test_existing_worktree_prompts_verify_checkout_before_plan |

Git probes and launcher receiver are injected; tests launch no terminals and never read or mutate live notes. Existing suite covers model/reasoning flags, dispatch skills, images, night mode, and no-model paths; this change preserves their flags and passes the task prompt directly without an appended session startup suffix.
