# Active task clock coverage

From this checkout run `/home/mk/projects/phrase_automation/.venv/bin/python -m pytest -q tests/test_active_task_clock.py tests/test_agent_monitor.py tests/test_published_status.py`.

| Public interface | Rule | Assertion |
| --- | --- | --- |
| format_agent_status_prefix / badge / badge_parts | RUNNING with missing start | test_running_badges_always_use_clock_text: --:-- and no RUNNING in visible text; internal RUNNING color key preserved |
| Same interfaces | Known task start, goal or ordinary | Same case: 0:17 then 0:19, identical goal/plain clock text |
| Same interfaces | Idle/no linked run | Existing agent-monitor phase checks; DONE, ATTN and transfer behavior retained |

No operand parsing, new commands, or notes-storage writes. All status objects are fresh, in-memory fixtures. Earlier literal RUNNING expectations in monitor/published tests are replaced by the clock placeholder; all their other assertions remain.
