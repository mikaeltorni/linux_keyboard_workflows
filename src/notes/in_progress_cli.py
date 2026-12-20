"""Bridge terminal agent launches into the shared in-progress notes store.

Console agent launches (``pa add-in-progress``) record the user prompt and match
the launch directory to a configured project tag. When the path is unknown, a
modal dialog asks for a project identifier (Enter to confirm); a random color
is assigned and the path is bound so the note is tagged without the notes UI.
Known paths never open the dialog.
"""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from ..debug_logger import DebugLogger
from ..keyboard_passthrough import (
    disable_keyboard_passthrough,
    enable_keyboard_passthrough,
)
from .browse_filter import FILTER_NONE, BrowseFilterState
from .git_sync import NotesGitConfig, NotesGitSync
from .notes_store import NotesStore
from .session_working_copy import (
    flush_session_working_copy,
    resolve_session_working_copy_path,
    seed_session_working_copy,
)

from .in_progress_cli_add import _build_store, _canonical_project_path, _default_prompt_project_identifier, _ensure_terminal_note_visible, _env_project_dir, _git_common_root, _gtk_project_identifier_dialog, _hotkey_config_path, _jump_sequence_from_identifier, add_in_progress_note, default_project_display_name
from .in_progress_cli_constants import ConfirmAddProject, IN_PROGRESS_COLLECTION, PHRASE_AUTOMATION_NOTES_FILE_ENV, PromptProjectIdentifier, RandomColor, _JUMP_SEQUENCE_RE, _PROJECT_IDENTIFIER_DIALOG_TIMEOUT_S
from .in_progress_cli_linked import _linked_in_progress_store, _offer_new_project_for_path, _package_checkout_root, _project_id_for_path, _random_project_color, _register_project_jump_binding, mark_in_progress_done, mark_in_progress_transferred, register_project_for_path
from .in_progress_cli_resolve import _resolve_notes_storage, _resolve_project_id_for_launch, _soft_reload_app_bindings, _suggest_jump_sequence, _tmux_active_project_dir, _tmux_environment_dir, _tmux_interceptor_project_dir, _zenity_project_identifier_dialog, resolve_project_dir

