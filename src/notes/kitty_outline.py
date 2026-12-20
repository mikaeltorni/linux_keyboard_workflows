"""Live visible edge outlines on In Progress Kitty terminals.

Colors match the notes UI In Progress identity: the primary project RGB square
when the note has a project, otherwise the same agent-phase badge palette used
in browse rows (RUNNING/ATTN/DONE/DRAFT/STOPPED/INTERRUPTED/UNKNOWN).

Implementation notes:
    - Pure helpers resolve color and build remote-control argv lists so unit
      tests can drive the shipped builders without a display.
    - Visible outlines are drawn by a system-Python GTK helper
      (:mod:`src.notes.kitty_outline_helper`) as four click-through strips
      *outside* each Kitty OS window (true RGBA, raised above clients).
      That never resizes or moves the Kitty window.
    - Kitty ``set-colors`` border colors are a secondary hint only when a real
      per-process listen socket is known — never the shared dead default.
    - I/O is injectable and intended for the agent-monitor background thread
      only — never block the § hotkey/evdev loop with these subprocess calls.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO
from ..overlay.notes_display import AGENT_PHASE_BADGE_COLORS

from .kitty_outline_KittyOutlineSync import KittyOutlineSync
from .kitty_outline_KittyOutlineTarget import KittyOutlineTarget
from .kitty_outline_OutlineColor import OutlineColor
from .kitty_outline_OutlineCommand import OutlineCommand
from .kitty_outline_OutlineFrameController import OutlineFrameController
from .kitty_outline_OutlineNoteInput import OutlineNoteInput
from .kitty_outline_OutlineSpec import OutlineSpec
from .kitty_outline_OutlineSyncPlan import OutlineSyncPlan
from .kitty_outline_assert import _assert_no_geometry, _find_outline_helper_interpreter, _is_no_match_stderr, _kitty_base, build_frame_remove_line, build_frame_upsert_line, build_outline_commands, build_outline_spec, edge_strip_rects, environ_from_pid, frame_geometry_from_client_and_extents, frame_geometry_from_parent, frame_geometry_from_xwininfo, geometry_delta_large, list_tmux_client_pids
from .kitty_outline_constants import ALL_DESKTOPS, DEFAULT_KITTY_LISTEN_ON, MIN_VISIBLE_OPACITY, OUTLINE_MARGIN, OUTLINE_OPACITY, OUTLINE_SELECT_MIN_TIMEOUT, OUTLINE_THICKNESS, PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV, _GEOMETRY_VERBS, _PYTHON_CANDIDATES
from .kitty_outline_log import _log, _match_clause, _run_outline_for_note, opacity_is_visibly_present, outline_notes_from_stores, outline_poll_seconds, outline_select_timeout, outline_visible_on_workspace, parse_xrandr_max_refresh_hz, plan_outline_sync, previous_targets_fallback, resolve_kitty_targets_for_tmux, resolve_outline_color, resolve_platform_window_id, resolve_toplevel_ancestor
from .kitty_outline_run import _run_outline_spec, sync_kitty_outlines

