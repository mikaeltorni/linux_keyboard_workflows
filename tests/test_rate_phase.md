# RATE checks
Run: /home/mk/projects/phrase_automation/.venv/bin/python -m pytest -q tests/test_rate_phase.py tests/test_agent_monitor.py

The public ACC snapshot reader must accept RATE and the public Notes badge formatter must retain its name (`test_published_rate_badge`). No new commands or parsers. Existing state/draft checks remain in test_agent_monitor.py.

Public badge renderer paints RATE f472b6: test_rate_badge_color.
