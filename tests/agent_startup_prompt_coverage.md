# Agent startup prompt coverage

Run the launch coverage from the Notes task checkout with `/home/mk/projects/phrase_automation/.venv/bin/python -m pytest tests/test_agent_startup_prompt.py tests/test_notes_mode.py -k 'startup or existing_worktree or launch or send or schedule or retry or handoff or argv or alt_enter or images or backing_out_of_cca or prompt'`.

Run the component contracts with `/home/mk/projects/phrase_automation/.venv/bin/python -m pytest tests/test_notes_mode_components.py -k 'not controller_init_stays_below_the_extraction_budget'`. The complete initial suite found two existing failures, independently reproduced on the unchanged live checkout: the controller constructor exceeds its old line budget, and the unpushed overview expects the older upstream label. Neither is caused by launch prompt changes. All runnable launch checks use fresh fixtures.

| Public interface | Requirement | Assertion |
| --- | --- | --- |
| NotesAgentLaunchMixin._build_agent_argv | Every configured harness preserves one task argument and images, explicitly establishes/verifies editing checkout before detailed planning | test_notes_launch_requires_checkout_before_planning for ca/cca/ga/oa/na/qa/oca/cla |
| _worktree_agent_prompt / _wip_worktree_prompt | Verify assigned existing checkout first; preserve branch/path, do not duplicate checkout; retire removed skill name | test_existing_worktree_prompts_verify_checkout_before_plan |

Read-only tasks do not require checkout creation. Git probes and launcher receiver are injected; tests launch no terminals and never read or mutate live notes. Existing suite covers model/reasoning flags, dispatch skills, images and no-model paths; this change preserves their flags and adds only a startup suffix to the one prompt operand.
