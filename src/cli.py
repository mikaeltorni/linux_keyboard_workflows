"""Command-line argument parsing for the hotkey interceptor."""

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

from .cli_commands import ADD_PROJECT_COMMAND, AP_COMMAND, AUDIT_AGENT_TASKS_ALIASES, AUDIT_AGENT_TASKS_COMMAND, AUDIT_AGENT_TASKS_NAMES, DUPECHECK_INTERVAL_COMMAND, ENV_COMMAND, FAST_ARCHIVE_PARTIAL_COMMAND, FIND_DUPLICATES_ALIASES, FIND_DUPLICATES_COMMAND, FIND_DUPLICATES_NAMES, HELP_COMMAND, MARK_TRANSFERRED_COMMAND, NOTE_ADD_COMMAND, NOTE_LAUNCH_COMMAND, NOTE_UPDATE_COMMAND, PROJECT_SHORTCUT_COMMAND, _AP_DISABLE_TOKENS, _AP_ENABLE_TOKENS
from .cli_handlers import _find_project_shortcut, _format_ap_status, _print_similar_notes, _resolved_binding_path, handle_add_in_progress_note, handle_add_project, handle_ap, handle_audit_agent_tasks, handle_dupecheck_interval, handle_env, handle_fast_archive, handle_fast_archive_test, handle_find_duplicates, handle_help, handle_mark_in_progress_done, handle_mark_in_progress_transferred, handle_note_add, handle_note_launch, handle_note_update, handle_print_commands, handle_project_shortcut
from .cli_parser import _impl_CLIArgumentsParser___init__, _impl_CLIArgumentsParser__build_parser, _impl_CLIArgumentsParser_command_names, _impl_CLIArgumentsParser_format_help, _impl_CLIArgumentsParser_parse



class CLIArgumentsParser(BaseComponent):
    """Constructs and parses command-line arguments for the interceptor."""
    def __init__(self, logger=None, bindings=None):
        return _impl_CLIArgumentsParser___init__(self, logger, bindings)
    def _build_parser(self):
        return _impl_CLIArgumentsParser__build_parser(self)
    def parse(self):
        return _impl_CLIArgumentsParser_parse(self)
    def command_names(self):
        return _impl_CLIArgumentsParser_command_names(self)
    def format_help(self, topic: str | None=None):
        return _impl_CLIArgumentsParser_format_help(self, topic)
