# Notes task timer age coverage

Request sentence: “it shouldnt say in the notes menu 59 seconds ago if the task timer is running”

## Public rendering cases

| Behavior | Saved case | Independently expected result |
| --- | --- | --- |
| A scheduled task has a future countdown | `test_scheduled_task_timer_hides_notes_row_age` | The row still shows `Sch:` and has no trailing age suffix. |
| An In Progress task has a live agent run timer and activity last occurred 59 seconds ago | `test_running_agent_timer_hides_age_in_notes_row` | The row still shows its run clock and contains no `59s ago` label or trailing age suffix. |
| An active `/goal` run uses the purple timer | `test_goal_run_renders_only_its_purple_timer_in_the_notes_row` | The timer remains purple, with no adjacent activity age. |
| A task has no active timer and was edited three minutes ago | `test_notes_row_keeps_age_when_no_timer_runs` | The row retains its `3m` suffix. |

All notes data for these cases is created under pytest's `tmp_path`; the running notes store is never opened or modified.

## Shared input validation

No command dispatcher, operand parser, or input validation path changes in this revision. Empty/unknown commands and missing/extra operands are inapplicable.

## Runner

From the project root, run `uv run pytest tests/test_notes_mode.py -q -k 'scheduled_task_timer_hides_notes_row_age or running_agent_timer_hides_age_in_notes_row or notes_row_keeps_age_when_no_timer_runs or in_progress_row'` and `uv run pytest tests/test_agent_goal_timer.py tests/test_agent_run_timer.py -q`. The notes cases construct fresh controller state from their own temporary `notes.json` files.
