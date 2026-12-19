"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/interceptor_builder.py (SRP split): constants.

The facade interceptor_builder.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

import atexit
import os
import threading
from collections.abc import Callable
from pathlib import Path
from .base_component import BaseComponent
from .feature_flags import (
    API_COMMANDS,
    DEADLINE_NOTIFICATIONS,
    DEVBUILD_STATUS,
    KITTY_OVERLAYS,
    NOTES_OVERLAY,
    SEQUENCE_OVERLAY,
    SOUND_EFFECTS,
    FeatureFlags,
)
from .notes.deadline_notifier import DeadlineNotificationConfig, DeadlineNotifier
from .notes.agent_task_audit import repair_agent_task_conflicts
from .notes.copy_notifier import NotesCopyNotifier
from .notes.github_activity_notifier import GithubActivityNotifier
from .notes.github_activity_monitor import GithubActivityMonitor
from .notes.job_panel import JobCoordinator, JobPanel
from .notes.job_queue import JobQueue
from .notes.workflow_notifier import WorkflowNotifier, _css_color
from functools import partial
from .hotkey.notes_mode_acc_binding import read_taskbar_payload
from .notes.acc_completion import AccCompletionPoller, read_note_bindings, read_done_session_snapshot
from .agent_monitor.auto_shutdown import AutoShutdownConfig, AutoShutdownController
from .agent_monitor.focused_note import FocusedNoteTracker
from .agent_monitor.handoff_notes import handoff_notes_from_stores
from .agent_monitor.runner import AgentMonitorRunner
from .agent_monitor.tracker_state import all_tracker_agents, read_session_registry, read_tracker_state
from .notes.schedule_runner import ScheduleRunner
from .notes.reset_schedule import ResetScheduleProvider
from .notes.git_sync import NotesGitConfig, NotesGitSync
from .notes.session_working_copy import (
    flush_session_working_copy,
    resolve_session_working_copy_path,
    seed_session_working_copy,
)
from .command_usage_store import CommandUsageStore
from .code_review.commit_message import OpenRouterCommitMessageGenerator
from .code_review.controller import CodeReviewController
from .code_review.cursor import launch_cursor
from .code_review.notes_completion import NotesCompletionService
from .code_review.repository import GitReviewRepository
from .code_review.state import ReviewStateStore
from .saved_command_store import SavedCommandStore
from .notes.notes_store import NoteEntry, NotesStore
from .notes.workspace_runtime import (
    claim_startup_open_for_boot,
    deactivate_session_by_note_id,
    deactivate_session_by_id,
)
from .notes.session_startup import open_in_progress_sessions_on_startup
from .output.clipboard_manager import ClipboardManager
from .clipboard_name_transformer import ClipboardNameTransformer
from .keyboard.scorer import DeviceScorer
from .hotkey.action_executor import HotkeyActionExecutor
from .hotkey.api_command_executor import ApiCommandExecutor
from .hotkey.handler import HotkeyHandler
from .hotkey.sequence_tracker import HotkeySequenceTracker
from .hotkey.settings import HotkeySettings
from .interceptor import HotkeyInterceptor
from .keyboard.translator import KeyTranslator
from .keystroke_emitter import KeystrokeEmitter
from .keyboard.finder import KeyboardFinder
from .keyboard.pointer_finder import PointerFinder
from .keyboard.section_keycode_resolver import SectionKeycodeResolver
from .keyboard.keymap_resolver import ResolvedKeymap, SystemKeymapResolver
from .overlay.overlay_controller import build_overlay_controller
from .overlay.overlay_protocol import NullOverlayController, OverlayController
from .sound_player import SoundPlayer
from .devbuild_status import DevbuildStatusNotifier
from .notes.vibe_auto_push import VibeAutoPush

import importlib as _importlib


def _facade():
    """Return the facade module src.interceptor_builder (lazy import avoids a cycle).

    Parameters: none.
    Returns: the src.interceptor_builder module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'interceptor_builder')


# How many used/deleted notes the § Home view retains. Old entries fall off the
# bottom once the history exceeds this, keeping the file small and the view
# focused on recently used notes.
NOTES_HISTORY_LIMIT = 200

# Dark danger red for the imminent-shutdown toast, matching the notes overlay's
# confirmation styling. Kept darkened so the white toast text stays readable.
SHUTDOWN_WARNING_RGB: tuple[int, int, int] = (153, 27, 27)

