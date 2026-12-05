"""Module-level constants and small helpers for the notes overlay controller.

Extracted from the ``src/hotkey/notes_mode.py`` monolith so the controller file
holds behavior instead of configuration. Everything here is data (overlay
colors, page sizes, row markers, environment-variable names) or a small pure
helper shared by several notes screens.

``notes_mode`` re-exports every name below, so ``notes_mode.<NAME>`` keeps
working for existing call sites and for tests that monkeypatch it. The
re-export identity is enforced by ``tests/test_notes_mode_components.py``.
"""

from __future__ import annotations

import os
import re
import subprocess
import unicodedata
from dataclasses import dataclass

from evdev import ecodes

from ..hotkey_binding import HotkeyBinding
from ..notes.agent_worktree_sessions import AgentWorktreeSession
from ..notes.hint_line import join_hint_segments
from ..notes.project_diffstat import WorktreeDiff
from ..notes.xrandr_current import xrandr_current_argv


RouteDecision = tuple[bool, HotkeyBinding | None, list[int] | None]

# Sentinel: no external-editor result is waiting to be applied on the hotkey thread.
_EXTERNAL_EDIT_PENDING = object()

EXTERNAL_EDIT_PERSIST_FAILED = (
    "Could not save the note from VS Code — try again or use inline E."
)

# F9 feedback when the highlighted note carries no pre-rewrite form to restore:
# only notes rewritten by an F8 goal refinement (since that feature landed) keep
# one, and a restore consumes it. Saying so beats a silent, broken-looking key.
NO_ORIGINAL_TEXT_MESSAGE = (
    "No saved original for this note — only F8-rewritten notes can be restored."
)

# How long the red "no saved original" popup stays up before it dismisses
# itself. Long enough to read one sentence, short enough that the warning never
# needs a keypress or hides the notes list for meaningful time.
MISSING_ORIGINAL_FLASH_SECONDS = 3.0

# Dark teal progress surface for project-prompt generation. It keeps the Notes
# UI's light text readable and follows the high-contrast overlay requirement.
PROJECT_PROMPT_OVERLAY_COLOR = "rgba(18, 105, 92, 0.94)"

# Dark blue-teal behind light text for the project export (I) progress screen.
PROJECT_EXPORT_OVERLAY_COLOR = "rgba(18, 78, 120, 0.94)"

# Dedicated clone progress / project-identifier window (P→G → Enter).
# Deep indigo keeps light text readable while separating clone work from
# export/prompt surfaces.
CLONE_PROGRESS_OVERLAY_COLOR = "rgba(22, 48, 110, 0.95)"

# Dark indigo keeps the multi-stage Goal refinement UI distinct while retaining
# the Notes overlay's required light-text contrast.
GOAL_REFINEMENT_OVERLAY_COLOR = "rgba(45, 54, 120, 0.95)"

# Dark blue keeps the shared date/time editor legible while distinguishing the
# temporary field editor from the browse list and destructive confirmations.
DATE_EDITOR_OVERLAY_COLOR = "rgba(24, 88, 120, 0.95)"

# Dark plum keeps the Alt+Left brain dump capture visually distinct from the
# plain compose, quick-add, and goal refinement overlays while staying dark
# enough for the overlay's light text.
BRAIN_DUMP_OVERLAY_COLOR = "rgba(92, 40, 110, 0.94)"

# How many notes §Home reveals per page.
PAGE_SIZE = 10

# How many rows Ctrl+↑/↓ jumps in one press on long lists.
NAV_JUMP_SIZE = 10

# Fallback list-window size when the monitor height cannot be determined. On a
# real session the window is derived from the configured primary monitor height so the
# list can reach the bottom of the main monitor before it starts scrolling.
MAX_VISIBLE_ROWS = 12

# Estimated pixels per rendered overlay row (13pt monospace plus line spacing, ~24px at typical DPI)
# and rows reserved for the header, pagination markers, expanded continuation
# lines, and the hint row.
_ROW_PIXELS_ESTIMATE = 24

_NON_LIST_ROWS_RESERVE = 8

# Pixels kept free above and below the browse overlay so the full-height list
# never spans the monitor edge to edge: the bottom margin keeps the desktop
# task bar (dash-to-panel, 48px by default) uncovered, and because the overlay
# is vertically centred by ``centered_top_left`` the same margin appears at the
# top. Mirrors ``OverlayWindow.MONITOR_EDGE_MARGIN_PX`` for the horizontal axis.
_VERTICAL_MARGIN_PIXELS = 72

# Monitor geometry never changes within one service run; probe xrandr once
# with --current so NVIDIA X11 does not hardware-walk every DFP.
_VISIBLE_ROWS_CACHE: int | None = None

# Digit keys that pick a weekday inside the inline event editor: ``1`` is Monday
# … ``7`` is Sunday, matching ``datetime.weekday()`` (and therefore the stored
# recurrence codes). Digits are used instead of letters because the event editor
# already spends its letters on other actions and because a number row is
# identical on every keyboard layout the emitter supports. ``0`` clears the rule.
_EVENT_WEEKDAY_KEYCODES: dict[int, int] = {
    ecodes.KEY_1: 0,
    ecodes.KEY_2: 1,
    ecodes.KEY_3: 2,
    ecodes.KEY_4: 3,
    ecodes.KEY_5: 4,
    ecodes.KEY_6: 5,
    ecodes.KEY_7: 6,
}


def visible_rows_for_primary_monitor(logger=None) -> int:
    """Return how many list rows fit the configured primary monitor.

    Resolution order: the ``PHRASE_AUTOMATION_LIST_ROWS`` environment variable
    (explicit override, also used by tests), then the primary monitor height
    reported by authenticated ``xrandr`` minus :data:`_VERTICAL_MARGIN_PIXELS`
    at the top and the bottom, then :data:`MAX_VISIBLE_ROWS`.
    Successful monitor discovery is cached, but the fallback is not: a service
    can start before the login display is ready and must retry when notes is
    first opened.
    """
    global _VISIBLE_ROWS_CACHE
    override = os.environ.get("PHRASE_AUTOMATION_LIST_ROWS")
    if override:
        try:
            return max(int(override), 1)
        except ValueError:
            pass
    if _VISIBLE_ROWS_CACHE is not None:
        return _VISIBLE_ROWS_CACHE
    try:
        result = subprocess.run(
            xrandr_current_argv("--query"),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        match = re.search(r"\bprimary (\d+)x(\d+)", result.stdout)
        if match:
            height = int(match.group(2))
            usable_height = max(height - 2 * _VERTICAL_MARGIN_PIXELS, 1)
            rows = usable_height // _ROW_PIXELS_ESTIMATE - _NON_LIST_ROWS_RESERVE
            _VISIBLE_ROWS_CACHE = max(rows, MAX_VISIBLE_ROWS)
            if logger is not None:
                logger.info(
                    "notes_mode.py_visible_rows_monitor_selected",
                    monitor_source="primary",
                    height=height,
                    max_visible_rows=_VISIBLE_ROWS_CACHE,
                )
            return _VISIBLE_ROWS_CACHE
        if logger is not None:
            logger.warn(
                "notes_mode.py_visible_rows_monitor_unavailable",
                returncode=result.returncode,
            )
    except (OSError, subprocess.SubprocessError) as error:
        if logger is not None:
            logger.warn(
                "notes_mode.py_visible_rows_monitor_probe_failed",
                error=str(error),
            )
    return MAX_VISIBLE_ROWS


# Distinct, calm color so the notes overlay is visually separable from the
# default sequence overlay and the warm command-overlay colors.
NOTES_OVERLAY_COLOR = "rgba(74, 95, 173, 0.92)"

# The Ctrl+Left quick-add-straight-to-in-progress compose variant reuses the
# same compose editor but recolors its overlay so the "added straight to the
# In Progress list" intent is unmistakable at a glance. A warm amber stands
# apart from the everyday blue notes overlay, the teal daily box, and the
# priority colors. Kept deliberately dark (matching the luminance of the blue
# notes overlay) so the fixed light #f5f5f5 overlay text stays readable no
# matter what — the earlier bright amber washed the text out.
TODO_QUICK_OVERLAY_COLOR = "rgba(150, 82, 12, 0.93)"

# The right-side daily-task box uses a distinct teal so it reads as a separate
# panel from the blue notes overlay it sits beside.
DAILY_BOX_COLOR = "rgba(38, 122, 118, 0.92)"

# Destructive and clipboard-import confirmations are shown in a dedicated,
# centred popup overlay (its own GTK helper) so they stand apart from the notes
# list instead of sitting as footer lines at the bottom of that window. A
# danger red, kept dark enough that the fixed light overlay text stays
# readable — the earlier bright red washed the text out.
CONFIRM_OVERLAY_COLOR = "rgba(153, 27, 27, 0.95)"

# Post-push result popup: darkened green so white/light overlay text stays
# readable (same contrast rule as CONFIRM_OVERLAY_COLOR / TODO_QUICK).
PUSH_RESULT_OVERLAY_COLOR = "rgba(22, 101, 52, 0.94)"

# Ctrl+Alt+C "copied + queued for an outside harness" popup: a dark cyan/teal,
# distinct from both the red destructive prompts and the green push result, so
# the hand-off to Cursor/another harness reads as its own action. Dark for the
# same fixed light-text contrast rule as the colors above.
TODO_HANDOFF_OVERLAY_COLOR = "rgba(14, 90, 110, 0.95)"

# How long that Ctrl+Alt+C popup stays up before dismissing itself. The user's
# next move is pasting into the other harness, so the popup must never wait for
# a keypress; it only has to survive long enough to read one line.
TODO_HANDOFF_FLASH_SECONDS = 3.0

# F9 restore-original confirmation: deep purple, so recovering a note's earlier
# wording never looks like the red destructive prompts it sits next to. Kept
# dark for the same fixed light-text contrast rule as the colors above.
RESTORE_ORIGINAL_OVERLAY_COLOR = "rgba(88, 28, 135, 0.95)"

# Optional "repeat from/until day" question asked right after a recurrence rule
# is created: a dark teal, distinct from the red destructive prompts, since it
# is a harmless question the user may simply skip with Esc. Dark for the same
# fixed light-text contrast rule as the colors above.
RECURRENCE_WINDOW_OVERLAY_COLOR = "rgba(15, 82, 87, 0.95)"

# Private-use marker carried through the text protocol for the temporary Ctrl+F
# search box. It is invisible to the user (the GTK boundary strips it before
# set_markup) and never collides with note content; the line it prefixes becomes
# the live search input row with the typed query shown inline.
SEARCH_QUERY_MARKER = "\ue008"

# Readable, high-contrast toast background for the effort-change confirmation
# (darkened per the overlay/toast readability rule; light text stays legible).
REASONING_EFFORT_TOAST_RGB = (150, 82, 12)

# The concrete model cycle list (``_MODEL_CYCLE``) is assembled just after
# ``_AGENT_MODELS`` is defined below, because it is derived from that mapping.
# Each entry is ``(model_id, cli)`` where ``model_id`` is the canonical model id
# stored on the note (``None`` for the cleared slot), and ``cli`` is the owning
# launcher (``None`` for cleared). The keys that drive it live in
# :mod:`.notes_keymap` (``MODEL_CYCLE_*`` / ``MODEL_PROVIDER_*`` /
# ``MODEL_CLEAR_KEYCODE``).
# Readable, high-contrast toast background for the model-change confirmation
# (darkened per the overlay/toast readability rule; light text stays legible).
MODEL_CYCLE_TOAST_RGB = (40, 90, 130)

TIMELINE_WINDOW_STEP_HOURS = 24

TIMELINE_WINDOW_MAX_HOURS = 168  # seven days; keeps the fixed-width ruler legible

TIMELINE_DEFAULT_DIRECTION = "next"

TIMELINE_DEFAULT_HOURS = 24

# Plain ↑/↓ on the notify-before *minute* field moves in whole 5-minute steps
# instead of single minutes: reminders are picked as "10 / 15 / 30 minutes
# before the event", so single-minute stepping only made the field slow to
# reach a useful value. The hour and second fields keep their 1-unit step.
NOTIFY_BEFORE_MINUTE_STEP = 5

# Width of the per-row completion gauge drawn inside the project selector
# submenu. It is narrower than the bottom footer's 12-cell bar so the row still
# fits the project name, workspace placement and the ✓ tag on one line.
_MENU_PROGRESS_BAR_WIDTH = 8

# Commit-log submenu (P → C) geometry. The window is deliberately shorter than
# the 30-commit read so the overlay never grows past the project menu it is
# opened from; the rest is reachable by scrolling.
_COMMIT_LOG_ROWS = 12

_COMMIT_LOG_SUBJECT_WIDTH = 60

# Clone browser (P → G) geometry. The list owns the whole monitor (same idea as
# Alt+W), so its row budget is derived per render from
# :attr:`NotesModeController._max_visible_rows` minus header/status/hint chrome
# rather than a tiny fixed window. Floor only for short-monitor probes.
_CLONE_MENU_MIN_ROWS = 12

# Worktree-diff submenu (Alt+W) geometry. The breakdown owns the whole screen,
# so its row budget is computed per render from the monitor's row budget minus
# the submenu's own chrome (header, notices, project list, hint row) instead of
# a fixed window; this floor only applies when the monitor probe reports an
# unusably short screen.
_WORKTREE_DIFF_MIN_ROWS = 6

# How many "↳ task" detail lines the selected row may spend.
_WORKTREE_DIFF_SESSION_LINES = 2


@dataclass(frozen=True)
class WorktreeBreakdownRow:
    """One rendered line of the Alt+W per-checkout breakdown.

    A row is either a real checkout (``entry`` set) or a placeholder that
    explains why a project contributes no checkout yet (``status`` set), so
    every project the notes app knows about stays visible in the submenu
    instead of silently disappearing while its scan is pending.

    Attributes:
        project_name: The owning project's display name, used for the group
            header line.
        project_id: The owning project's store id, used by the digit filter.
        entry: The checkout this row describes, or ``None`` for a placeholder.
        status: Placeholder text shown when ``entry`` is ``None``.
        sessions: Live agent sessions running in this checkout, so a dirty
            worktree can name who is writing it.
    """

    project_name: str
    project_id: str
    entry: WorktreeDiff | None = None
    status: str = ""
    sessions: tuple[AgentWorktreeSession, ...] = ()


#: Longest AI task description rendered under a selected breakdown row. The
#: Alt+W breakdown holds the full monitor width (see :func:`full_width_rule`),
#: so the description can run much further than the old shrink-wrapped body.
_WORKTREE_SESSION_DESC_CHARS = 110


def _worktree_session_tag(sessions: tuple[AgentWorktreeSession, ...]) -> str:
    """Return the inline ``⟳`` agent tag for a checkout row.

    Args:
        sessions: Live agent sessions running in that checkout.

    Returns:
        A leading-space tag such as ``"  ⟳ claude"`` (``"⟳ claude,codex"`` for
        several), or an empty string when no agent runs there.
    """
    if not sessions:
        return ""
    harnesses = []
    for session in sessions:
        name = session.harness or session.session
        if name not in harnesses:
            harnesses.append(name)
    return "  ⟳ " + ",".join(harnesses)


def _worktree_session_line(session: AgentWorktreeSession) -> str:
    """Return the detail line describing one agent session.

    Args:
        session: The live session running in the selected checkout.

    Returns:
        ``"<harness>: <task description>"`` with the description clipped to
        :data:`_WORKTREE_SESSION_DESC_CHARS` so the row cannot wrap.
    """
    harness = session.harness or session.session
    description = session.description or "(no description)"
    if len(description) > _WORKTREE_SESSION_DESC_CHARS:
        description = description[: _WORKTREE_SESSION_DESC_CHARS - 1] + "…"
    return f"{harness}: {description}"


def _menu_window_start(cursor: int, total: int, height: int) -> int:
    """Return the first visible row for ``cursor`` in a ``height``-tall window.

    Shared scrolling math for the read-only submenus (commit log, worktree
    diffs): the window only slides once the cursor would leave it — no
    re-centering on every step — and it never scrolls past the end of the list.

    Args:
        cursor: Zero-based index of the selected row.
        total: Number of rows available.
        height: How many rows the submenu renders at once.

    Returns:
        Zero-based index of the first row to render (0 when everything fits).
    """
    if height <= 0 or total <= height:
        return 0
    highest = total - height
    # Park the cursor one third into the window so context stays visible above.
    start = cursor - height // 3
    return max(0, min(start, highest))


def _commit_log_window_start(cursor: int, total: int) -> int:
    """Return the first visible commit row for ``cursor`` in a list of ``total``.

    Args:
        cursor: Zero-based index of the selected commit row.
        total: Number of commit rows available.

    Returns:
        Zero-based index of the first row to render (0 when everything fits).
    """
    return _menu_window_start(cursor, total, _COMMIT_LOG_ROWS)


# Default color offered when configuring a brand-new project tag.
_PROJECT_DEFAULT_COLOR = (90, 141, 214)

# Editable fields of the project config submenu, in Up/Down cycle order.
_PROJECT_CONFIG_FIELDS = ("name", "R", "G", "B")

# Project config adds an editable external label field between name and
# color; tags reuse _PROJECT_CONFIG_FIELDS (no label), so the project variant
# stays separate to avoid growing the tag editor.
_PROJECT_CONFIG_FIELDS_WITH_LABEL = ("name", "label", "R", "G", "B")

# Leading tag prepended to a project's name inside the projects submenu when it
# is in vibe mode, so the state is unmistakable there. The tag is intentionally
# NOT applied elsewhere (note rows, review overlay, session labels) so vibe state
# is only surfaced in the projects submenu, per the feature's scope.
# Code review (``§`` + Right) is suppressed for vibe-mode projects unless the
# user holds Ctrl to force a review override.
VIBE_MODE_TAG = "VIBE MODE"

# Longest hovering-note preview shown under the highlighted row in chain mode.
_CHAIN_PREVIEW_MAX_CHARS = 60


def _join_hint_segments(*segments: str) -> str:
    """Join toolbar hint tokens in display order with a double-space separator.

    Thin alias kept so this module's many footer builders (and existing
    ``from src.hotkey.notes_mode import _join_hint_segments`` call sites) keep
    working now that the formatter lives in :mod:`src.notes.hint_line`.
    """
    return join_hint_segments(*segments)


def _normalize(text: str) -> str:
    """Lower-case and strip accents so search matches loosely.

    The Ctrl+F box filters the currently visible list, so matches stay
    forgiving: both the query and each note are folded to NFC, lower-cased,
    and stripped of diacritics so ``Resume`` finds ``résumé``.
    """
    text = unicodedata.normalize("NFC", text or "")
    return "".join(
        char for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    ).lower()


# Unified browse-list filter dimensions shown in the S filter menu.
_FILTER_CATEGORY_LABELS = (
    ("projects", "projects"),
    ("groups", "groups"),
    ("tags", "tags"),
    ("harness", "harness"),
    ("model", "model"),
    ("effort", "effort"),
)

PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV = "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID"

PHRASE_AUTOMATION_NOTES_FILE_ENV = "PHRASE_AUTOMATION_NOTES_FILE"


def _color_hex(color: tuple[int, int, int]) -> str:
    """Return the ``RRGGBB`` hex form of an RGB triple."""
    return "".join(f"{channel:02x}" for channel in color)


# Coding-agent launchers offered by the Enter send-note flow, in menu
# order: (label, launcher executable on PATH). The launchers are the acc
# wrappers; they already prepend /goal to the prompt themselves whenever the
# tracker's automatic goal setting (`acc goal-default on`) is enabled, so this
# flow passes the note text through untouched and never manages goals.
_AGENT_CLIS = (
    ("ca — Codex", "ca"),
    ("cca — Claude Code", "cca"),
    ("ga — Grok", "ga"),
    ("cla — Cline", "cla"),
    ("oa — OpenRouter", "oa"),
    ("na — NVIDIA", "na"),
    ("qa — Local/Qwen", "qa"),
    ("oca — OpenCode", "oca"),
)
