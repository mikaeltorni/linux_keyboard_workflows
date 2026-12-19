"""Sibling module of src/cli.py (SRP split): commands.

The facade cli.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

import argparse
from contextlib import redirect_stdout
import json
import os
import sys
from pathlib import Path
from typing import Any
from .base_component import BaseComponent
from .command_list_formatter import format_command_list
from .env_reference import (
    ENVIRONMENT_VARIABLES,
    environment_reference_payload,
    render_environment_reference,
)
from .fast_archive import run_fast_archive, run_fast_archive_test
from .notes.dupecheck_settings import (
    MAX_DUPECHECK_INTERVAL_SECONDS,
    MIN_DUPECHECK_INTERVAL_SECONDS,
    dupecheck_settings_path,
    read_dupecheck_interval,
    write_dupecheck_interval,
)
from .notes.agent_task_audit import format_conflicts
from .notes.agent_task_cli import audit_agent_tasks, conflicts_payload
from .notes.duplicate_cli import find_duplicate_clusters, format_clusters
from .notes.duplicate_detection import DEFAULT_THRESHOLD as DUPLICATE_THRESHOLD
from .notes.git_sync import (
    notes_git_config_path,
    read_notes_auto_push,
    write_notes_auto_push,
)
from .notes.in_progress_cli import (
    add_in_progress_note,
    mark_in_progress_done,
    mark_in_progress_transferred,
    register_project_for_path,
)
from .notes.taskbar_completion import complete_registered_task, request_registered_task_review
from .notes.tool_cli import add_note_for_agent, update_note_for_agent

import importlib as _importlib


def _facade():
    """Return the facade module src.cli (lazy import avoids a cycle).

    Parameters: none.
    Returns: the src.cli module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'cli')


# Non-interactive notes project registration (path-tagged project catalog entry).
ADD_PROJECT_COMMAND = "add-project"

# Agent-callable, additive-only notes command.  There is intentionally no
# sibling delete command: agents may create and (separately) edit notes, never
# remove the user's note data through this surface.
NOTE_ADD_COMMAND = "note-add"

NOTE_UPDATE_COMMAND = "note-update"

NOTE_LAUNCH_COMMAND = "note-launch"

MARK_TRANSFERRED_COMMAND = "mark-in-progress-transferred"

# Subcommand printing the CLI usage overview, or one subcommand's own usage when
# a topic is given (``pa help env``). Exported so the parser, the
# machine-command detection, and the dispatch in ``app.py`` share one spelling.
HELP_COMMAND = "help"

# Subcommand printing the documented environment-variable reference. Exported so
# the parser, the machine-command detection, and the dispatch in ``app.py`` share
# one spelling.
ENV_COMMAND = "env"

# Short command that prints the configured change-directory shortcut for the
# current directory. Exported so the parser and ``app.py`` dispatch share one
# spelling for "Phrase Automation shortcut".
PROJECT_SHORTCUT_COMMAND = "sc"

FAST_ARCHIVE_PARTIAL_COMMAND = "fast-archive-partial"

# Subcommand that reads/writes the live duplicate-check refresh interval used by
# the compose editor. Exported so the parser, the machine-command detection, and
# the dispatch in ``app.py`` share one spelling.
DUPECHECK_INTERVAL_COMMAND = "dupecheck_interval"

# Short subcommand that shows or toggles notes-commit autopush (``auto_push`` in
# notes-git.conf). Exported so the parser, machine-command detection, and
# dispatch in ``app.py`` share one spelling.
AP_COMMAND = "ap"

# Tokens accepted by ``pa ap <mode>`` (case-insensitive) mapped to enabled.
_AP_ENABLE_TOKENS = frozenset({"on", "enable", "true", "1", "yes"})

_AP_DISABLE_TOKENS = frozenset({"off", "disable", "false", "0", "no"})

# Canonical spelling of the duplicate scan plus its short aliases. Exported as
# one tuple so the parser, the machine-command detection, and the dispatch in
# ``app.py`` all recognize exactly the same names instead of repeating literals.
FIND_DUPLICATES_COMMAND = "find-duplicates"

FIND_DUPLICATES_ALIASES = ("fd",)

FIND_DUPLICATES_NAMES = (FIND_DUPLICATES_COMMAND, *FIND_DUPLICATES_ALIASES)

# Canonical spelling of the AI-task-summary ownership audit plus its short
# alias, shared by the parser, machine-command detection, and dispatch.
AUDIT_AGENT_TASKS_COMMAND = "audit-agent-tasks"

AUDIT_AGENT_TASKS_ALIASES = ("ata",)

AUDIT_AGENT_TASKS_NAMES = (AUDIT_AGENT_TASKS_COMMAND, *AUDIT_AGENT_TASKS_ALIASES)

