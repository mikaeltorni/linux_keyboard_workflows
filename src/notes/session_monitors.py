"""Reuse ACC's saved physical monitor identity when Notes reopens terminals."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from .session_open_batch import SessionOpenJob
from .workspace_runtime import read_session_registry_rows


@lru_cache(maxsize=1)
def backend():
    """Find ACC's installed monitor resolver or its sibling source checkout.

    Parameters: none.
    Returns: the shared monitor module, or None when ACC is unavailable.
    """
    print('parameters=none', file=sys.stderr)
    candidates = [Path.home() / '.local/bin/acc_session_monitors.py']
    candidates.extend(parent / 'agent_command_center/scripts/acc_session_monitors.py'
                      for parent in Path(__file__).resolve().parents)
    result = None
    for path in candidates:
        if not path.is_file():
            continue
        spec = importlib.util.spec_from_file_location('phrase_acc_session_monitors', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module
        break
    print(result, file=sys.stderr)
    return result


def restore_session_monitor_choices(
    jobs: list[SessionOpenJob], *, registry_rows: list[dict] | None = None,
) -> list[SessionOpenJob]:
    """Apply saved connected display identities on the session-open worker.

    Workspace and tile retain their project assignment. The same ACC resolver
    handles renumbered, disconnected and venv-launched displays for both apps.
    A missing preference or resolver preserves the existing placement fallback.

    Parameters: jobs - parsed session reopen jobs; registry_rows - optional registry snapshot.
    Returns: jobs with a remembered connected monitor taking precedence.
    """
    print(f'jobs={object.__repr__(jobs)} registry_rows={object.__repr__(registry_rows)}', file=sys.stderr)
    rows = registry_rows if registry_rows is not None else read_session_registry_rows()
    saved = {str(row.get('id') or ''): row.get('terminal_monitor') for row in rows
             if isinstance(row, dict) and row.get('terminal_monitor')}
    shared = backend() if any(job.session_id in saved for job in jobs) else None
    result = []
    for job in jobs:
        monitor = None
        if shared is not None and job.session_id in saved:
            try:
                monitor = shared.saved_monitor_target(saved[job.session_id])
            except (OSError, ValueError):
                monitor = None
        result.append(replace(job, monitor=monitor) if monitor is not None else job)
    print(object.__repr__(result), file=sys.stderr)
    return result
