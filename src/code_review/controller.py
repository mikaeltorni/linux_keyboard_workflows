"""Nonblocking keyboard controller for worktree code review.

Git, Cursor, OpenRouter, commit operations, state I/O, and overlay transport
are submitted to workers. The grabbed evdev thread only updates small in-memory
selections.
"""

from __future__ import annotations

import bisect
from collections import deque
from dataclasses import dataclass, replace
from functools import partial
import re
import subprocess
import threading
from pathlib import Path
from typing import Callable

from evdev import ecodes

from ..notes.default_branch_review import approved_session_delivery, record_default_review
from ..notes.default_review_queue import (
    advance_review_push_queue, next_queued_review, request_review_push,
)
from ..notes.project_unpushed import (
    UnpushedPushCandidate, build_session_review_candidates, build_unpushed_push_plan,
    compute_unpushed_count, push_unpushed_repos,
)
from ..notes.job_panel import JobCoordinator
from ..notes.job_queue import KIND_TASK_COMPLETE, KIND_REPO_PUSH
from ..notes.stack_review_policy import stack_review_required
from ..overlay.review_button import (
    CODE_REVIEW_OVERLAY_COLOR, DECLINE_BUTTON, EDITOR_BUTTON, REVIEW_FOOTER,
    review_frame, review_inset,
)
from ..overlay.notes_display import (
    REVIEW_ADDED_ROW_MARKER,
    REVIEW_CONTEXT_ROW_MARKER,
    REVIEW_HUNK_ROW_MARKER,
    REVIEW_REMOVED_ROW_MARKER,
    display_width_cut,
    format_review_map_text,
    text_display_width,
)
from . import editor_changes
from .decline import decline_file
from .progress import Totals, already_reviewed, external_summary, progress_row
from .session_review import SessionReview
from .local_range import LocalRange
from .completion_scope import CompletionScope, SummaryAction, advance_summary, completion_label, settled
from .dismissed_merge import apply_close_dismissal
from .worktree_sidebar import close_prompt, empty_review_frame, presentation_style, worktree_rows
from .commit_message import OpenRouterCommitMessageGenerator
from .review_monitor import ReviewTarget, probe_review_target
from .models import (
    DiffFile,
    DiffLine,
    ReviewPosition,
    ReviewSession,
    ReviewWorkspace,
    WorktreeInfo,
)
from .repository import CompletionReviewUnavailableError, GitReviewRepository, WorktreeChangedError
from .sessions import match_note_ids_for_agent_title, match_sessions_for_title
from .state import ReviewStateStore
from .resume import initial_target, matching_position, saved_positions

# Darkened green for the F4 vibe "send to done" confirm (readable white text;
# matches the done-toast family without a bright neon fill).
VIBE_COMPLETE_OVERLAY_COLOR = "rgba(22, 110, 55, 0.94)"
# Darkened amber for the §+Backspace "move to archive" confirm: clearly not
# the green completion, without the red reserved for destructive deletes.
VIBE_ARCHIVE_OVERLAY_COLOR = "rgba(140, 92, 16, 0.94)"
# Darkened red reserved for the §+Delete warning: the only window-scoped action
# that destroys the note instead of moving it somewhere it can be found again.
VIBE_DELETE_OVERLAY_COLOR = "rgba(140, 26, 26, 0.94)"
# The notes overlay's own blue for §+Home: the task simply returns to the todo
# list it came from, so the card reads as a move rather than an ending.
VIBE_TODO_OVERLAY_COLOR = "rgba(24, 62, 126, 0.94)"
# Keep the completed F4 result visible long enough to read, then close it
# without making the user dismiss the review window manually.
VIBE_COMPLETE_RESULT_HIDE_SECONDS = 5.0

# Window-scoped actions on the in-progress note linked to the focused kitty
# console. Each is confirmed on the window itself before it runs, because every
# one of them also kills the task's ACC tmux session and closes its window.
WINDOW_ACTION_COMPLETE = "complete"
WINDOW_ACTION_ARCHIVE = "archive"
WINDOW_ACTION_DELETE = "delete"
WINDOW_ACTION_TODO = "todo"


@dataclass(frozen=True)
class WindowNoteActionSpec:
    """Confirm-card chrome and wording for one window-scoped note action.

    Attributes:
        color: Overlay background for the confirm, progress, and result frames.
        prompt: Confirm question; formatted with ``display``.
        progress: In-flight message; formatted with ``display``.
        success: Result headline for moved notes; formatted with ``display``.
        failure: Result headline when nothing moved; formatted with ``display``.
        allows_push: Whether the ``P`` side-push control applies to this action.
    """

    color: str
    prompt: str
    progress: str
    success: str
    failure: str
    allows_push: bool


WINDOW_NOTE_ACTION_SPECS: dict[str, WindowNoteActionSpec] = {
    WINDOW_ACTION_COMPLETE: WindowNoteActionSpec(
        color=VIBE_COMPLETE_OVERLAY_COLOR,
        prompt="Send “{display}” to done?",
        progress="Moving “{display}” to Done…",
        success="✓ Moved “{display}” to Done",
        failure="Could not complete “{display}”.",
        allows_push=True,
    ),
    WINDOW_ACTION_ARCHIVE: WindowNoteActionSpec(
        color=VIBE_ARCHIVE_OVERLAY_COLOR,
        prompt="Move “{display}” to the archive?",
        progress="Archiving “{display}”…",
        success="✓ Archived “{display}”",
        failure="Could not archive “{display}”.",
        allows_push=False,
    ),
    WINDOW_ACTION_DELETE: WindowNoteActionSpec(
        color=VIBE_DELETE_OVERLAY_COLOR,
        prompt=(
            "⚠ Delete “{display}” permanently?\n"
            "It is not archived — only the notes backup can recover it."
        ),
        progress="Deleting “{display}”…",
        success="✓ Deleted “{display}”",
        failure="Could not delete “{display}”.",
        allows_push=False,
    ),
    WINDOW_ACTION_TODO: WindowNoteActionSpec(
        color=VIBE_TODO_OVERLAY_COLOR,
        prompt="Move “{display}” back to the todo list?",
        progress="Moving “{display}” back to todo…",
        success="✓ Moved “{display}” back to the todo list",
        failure="Could not move “{display}” back to todo.",
        allows_push=False,
    ),
}
# Fallback when the screen height is unknown (probe pending or headless).
MAX_VISIBLE_DIFF_ROWS = 24
# Estimated vertical advance of one overlay monospace row in pixels, including
# label padding, at the default overlay font. Deliberately slightly generous so
# a derived budget never overflows the monitor.
DIFF_ROW_PIXELS = 22
# Rows reserved for non-diff chrome: header, task description, worktree scope,
# branch/path, file summary, more-lines counters, footer hints, and margins.
REVIEW_CHROME_ROWS = 15
# Label and viewport borders, padding and a possible horizontal scrollbar.
REVIEW_PADDING_PX = 40
# Lines skipped per Ctrl+↑/↓ press or Ctrl+wheel notch while browsing a diff.
FAST_SCROLL_LINES = 10
# Monospace column budgets for the full-height diff and its right-side map.
# Together they stay within a 1920px monitor at the overlay's default font;
# larger monitors retain generous unused margin instead of stretching code.
REVIEW_DIFF_COLUMN_CHARS = 140
REVIEW_MAP_COLUMN_CHARS = 64
# Leading glyphs that color a review diff row; continuation rows repeat them.
REVIEW_ROW_MARKERS = frozenset(
    {
        REVIEW_ADDED_ROW_MARKER,
        REVIEW_REMOVED_ROW_MARKER,
        REVIEW_CONTEXT_ROW_MARKER,
        REVIEW_HUNK_ROW_MARKER,
    }
)
# Wrapped continuation rows start with this many tabulators; ``expandtabs(4)``
# turns each tab into spaces so the column stays aligned.
REVIEW_WRAP_TABS = 3
REVIEW_WRAP_INDENT_CHARS = REVIEW_WRAP_TABS * 4
REVIEW_WORKTREE_INDICATOR_WIDTH = 112
REVIEW_NAVIGATION = (
    REVIEW_CONTEXT_ROW_MARKER + "Navigate   ↑/↓ or wheel · Ctrl+↑/↓ ×10 · Ctrl+Shift+↑/↓ top/bottom"
    "    PgUp/PgDn pages · Shift+PgUp/PgDn hunks    Alt+←/→ files"
)
RouteDecision = tuple[bool, None, None]


def visible_diff_rows_for_height(screen_height_px: int | None) -> int:
    """Fit default-size rows within the inset viewport, falling back only without geometry.
    Parameters: screen_height_px - selected monitor height or None before discovery.
    Returns: number of diff lines on each page.
    """
    print(f"{screen_height_px=}")
    if not screen_height_px or screen_height_px <= 0:
        print(MAX_VISIBLE_DIFF_ROWS)
        return MAX_VISIBLE_DIFF_ROWS
    height = screen_height_px - 2 * review_inset(screen_height_px)
    rows = (height - REVIEW_PADDING_PX) // DIFF_ROW_PIXELS - REVIEW_CHROME_ROWS
    result = max(rows, 1)
    print(result)
    return result



def _session_vibe_keys(session: ReviewSession) -> set[str]:
    """Return lower-cased comparison keys linking a session to a project.

    Covers the project display name, its full repository path, and the path's
    final directory component, including the original tracker repository before
    worktree resolution. Humanized tracker names need not match Notes names.
    """
    keys: set[str] = set()
    for raw in (session.project_name, session.project_path, session.source_project_path):
        text = (raw or "").strip()
        if not text:
            continue
        keys.add(text.casefold())
        if "/" in text:
            keys.add(text.rsplit("/", 1)[-1].casefold())
    return keys


def _classify_vibe(
    sessions: list[ReviewSession],
    vibe_project_names: set[str],
) -> tuple[list[ReviewSession], list[ReviewSession]]:
    """Split sessions into vibe-mode and non-vibe groups by project match.

    A session is vibe-mode when any of its name/path/tail keys matches a project
    tagged with vibe mode. The two lists preserve the caller's input ordering;
    the non-vibe list comes first so normal review work is unaffected when
    nothing is tagged.

    Args:
        sessions: Live review sessions to classify.
        vibe_project_names: Lower-cased vibe project names and path tails.

    Returns:
        ``(vibe_sessions, normal_sessions)`` in the original relative order.
    """
    vibe: list[ReviewSession] = []
    normal: list[ReviewSession] = []
    for session in sessions:
        if _session_vibe_keys(session) & vibe_project_names:
            vibe.append(session)
        else:
            normal.append(session)
    return vibe, normal


def _session_requires_stack_review(session: ReviewSession) -> bool:
    """Identify a stack session by its current checkout or tracked project root.

    Parameters: session - selected tracked review session.
    Returns: whether the stack close policy applies.
    """
    print(f"session={session}")
    result = stack_review_required(session.project_path) or (
        session.source_project_path != session.project_path
        and stack_review_required(session.source_project_path)
    )
    print(result)
    return result


class CodeReviewController:
    """Drive session/worktree/file review and asynchronous acceptance."""

    queued_review_hint = None
    review_sessions_ready: threading.Event | None = None
    _push_closes_task = False
    _accepted_worktrees: set[str] | None = None

    _required_close = False
    _presented_color: str | None = None
    apply_reviewed_note: Callable[[str, str, str], object] | None = None
    _close_push_candidate: UnpushedPushCandidate | None = None
    _close_push_reviewed = False
    _session_plan: SessionReview | None = None
    _scope: CompletionScope | None = None
    _scope_progress: dict[Path, ReviewPosition] | None = None

    def __init__(
        self,
        *,
        overlay,
        session_provider: Callable[[], list[ReviewSession]] | None = None,
        repository: GitReviewRepository | None = None,
        state_store: ReviewStateStore | None = None,
        commit_message_generator: OpenRouterCommitMessageGenerator | None = None,
        cursor_launcher: Callable[[Path, int], object] | None = None,
        complete_note: Callable[[str], object] | None = None,
        archive_note: Callable[[str], object] | None = None,
        delete_note: Callable[[str], object] | None = None,
        todo_note: Callable[[str], object] | None = None,
        job_coordinator: JobCoordinator | None = None,
        submit: Callable[[Callable[[], None]], object] | None = None,
        vibe_project_provider: Callable[[], set[str]] | None = None,
        resolve_note_ids_for_title: Callable[[str], list[str]] | None = None,
        focused_window_center_provider: Callable[[], tuple[int, int] | None]
        | None = None,
        logger=None,
    ):
        """Initialize review collaborators and empty UI state.

        Parameters: self - review controller; overlay - shared overlay controller.
            session_provider: Cached, I/O-free live session snapshot provider.
            repository: Git worktree/diff service used only on workers.
            state_store: Persistent Cursor handoff position store.
            commit_message_generator: Shared OpenRouter/Qwen CLI adapter.
            cursor_launcher: Non-waiting ``(path, line)`` editor launcher.
            complete_note: Callback moving a linked in-progress note to done.
            archive_note: Callback moving a linked in-progress note into the
                used-notes archive. ``None`` leaves § + Backspace inert
                instead of silently falling back to completion.
            delete_note: Callback permanently removing a linked in-progress
                note. ``None`` leaves § + Delete inert.
            todo_note: Callback moving a linked in-progress note back to the
                todo list. ``None`` leaves § + Home on its browse-list opener.
            job_coordinator: Shared corner-panel queue for confirmed completion.
                Without it, standalone consumers retain their inline result UI.
            submit: Optional worker scheduler; defaults to a daemon thread.
            vibe_project_provider: Optional callable returning the current set of
                lower-cased vibe-mode project names (and repo path tails). When
                provided, :meth:`open` refreshes the filter from live notes data
                so toggling vibe mode in the projects submenu takes effect on the
                next § + Right without a restart.
            resolve_note_ids_for_title: Optional lookup from a focused kitty
                window title to in-progress note ids (via ``agent_task``). Fills
                the gap when tracker sessions lack ``phrase_automation_note_id``.
            focused_window_center_provider: Optional ``(x, y)`` centre of the
                focused kitty window for the green vibe confirm placement.
            logger: Central project logger.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} overlay={overlay} session_provider={session_provider} "
              f"repository={repository} state_store={state_store} commit_message_generator={commit_message_generator} "
              f"cursor_launcher={cursor_launcher} complete_note={complete_note} archive_note={archive_note} "
              f"delete_note={delete_note} todo_note={todo_note} job_coordinator={job_coordinator} submit={submit} "
              f"vibe_project_provider={vibe_project_provider} resolve_note_ids_for_title={resolve_note_ids_for_title} "
              f"focused_window_center_provider={focused_window_center_provider} logger={logger}")
        self.overlay = overlay
        self.session_provider = session_provider or (lambda: [])
        self.repository = repository or GitReviewRepository()
        self.state_store = state_store or ReviewStateStore()
        self.commit_message_generator = commit_message_generator or OpenRouterCommitMessageGenerator()
        self.cursor_launcher = cursor_launcher or (lambda _path, _line: None)
        self.complete_note = complete_note or (lambda _note_id: None)
        # Optional on purpose: an unconfigured archive must report itself
        # rather than route § + Backspace into a different destination.
        self.archive_note = archive_note
        self.delete_note = delete_note
        self.todo_note = todo_note
        self.job_coordinator = job_coordinator
        self._completion_jobs: set[str] = set()
        self._completion_without_review = False
        self._vibe_push_session: ReviewSession | None = None
        self.submit = submit
        self.logger = logger
        # Lower-cased names (and path tails) of projects tagged with vibe mode.
        # Sessions whose project matches one of these are skipped by the § + Right
        # review unless the user holds Ctrl to force a review. Matches are
        # case-insensitive and tolerate both the project display name and the
        # basename of its repository path.
        self.vibe_project_names: set[str] = set()
        self._vibe_project_provider = vibe_project_provider
        self.resolve_note_ids_for_title = resolve_note_ids_for_title
        self.focused_window_center_provider = focused_window_center_provider
        self._included_vibe = False
        self.active = False
        self.loading = False
        self.accepting = False
        self.sessions: list[ReviewSession] = []
        self.session_index = 0
        self.workspace: ReviewWorkspace | None = None
        self.worktree_index = 0
        self.file_index = 0
        self.line_index = 0
        self.reviewed_files: set[str] = set()
        # Zero-based pages that were actually displayed for each file. Kept
        # separate from ``reviewed_files`` because a file earns its check only
        # after all of its pages have been seen and the user presses Right.
        self.visited_pages: dict[str, set[int]] = {}
        # Memoized wrapped visual rows for the current workspace, keyed by
        # file path; entries keep strong refs to the workspace and file so a
        # reused object id can never serve stale segments.
        self._visual_cache: tuple[object | None, dict[str, tuple[DiffFile, tuple[str, ...], tuple[int, ...]]]] = (None, {})
        self._review_notice = ""
        self.confirm_accept = False
        # Scoped opens (F4 on a focused kitty window, Right from the notes
        # menu) ask before moving the linked feature to Done because completing
        # it also tears down the session's tmux window. The plain § + Right
        # review keeps its established auto-complete behavior.
        self._confirm_completion = False
        self._completion_review = False
        self._completion_on_close: Callable[[], object] | None = None
        # ``(note_id, commit, subject, result_label)`` awaits Done confirmation.
        self.pending_completion: tuple[str, str, str, str] | None = None
        # F4 vibe path: note ids awaiting the green "send to done" confirm.
        self.pending_vibe_complete: tuple[str, ...] | None = None
        # Which window-scoped action the pending confirm will run.
        self._window_action = WINDOW_ACTION_COMPLETE
        # Public-push review state. The notes menu supplies nonblocking
        # callbacks so this controller owns diff navigation while the notes
        # controller owns queueing and result reporting.
        self._push_review = False
        self._push_candidate: UnpushedPushCandidate | LocalRange | None = None
        self._push_on_project: Callable[[UnpushedPushCandidate], object] | None = None
        self._push_on_reviewed: Callable[[UnpushedPushCandidate], object] | None = None
        self._push_on_close: Callable[[], object] | None = None
        self._push_review_notified = False
        self._vibe_confirm_display_title = ""
        # Absolute screen centre used for the green vibe confirm (focused kitty).
        self._vibe_confirm_center: tuple[int, int] | None = None
        # True while the green single-window confirm/result UI is up. The
        # confirmation blocks review navigation; the result is input-passive.
        self._vibe_confirm_ui = False
        # Timer for the completed F4 result card; only that terminal result
        # auto-closes, while the confirmation remains user-controlled.
        self._vibe_result_timer: threading.Timer | None = None
        # True only while the completed result card is visible. The router uses
        # this state to forward all input while the card waits to disappear.
        self._vibe_result_visible = False
        self.message = ""
        self._generation = 0
        self._lock = threading.RLock()
        self.preparing_open = False
        self._open_request: tuple[int, Callable[[], Callable[[int], RouteDecision]]] | None = None
        self._open_worker_running = False
        self._presentation_generation = 0
        self._presentation_lock = threading.Lock()
        # Runtime presentation uses one permanent worker and a coalescing
        # in-memory queue. Held-key autorepeat can otherwise create hundreds of
        # daemon threads, each waiting to paint a frame that is already stale.
        # Tests that inject ``submit`` keep their deterministic inline path.
        self._presentation_condition = threading.Condition()
        self._presentation_queue: deque[tuple[Callable[[], None], bool]] = deque()
        self._presentation_worker: threading.Thread | None = None
        if self.submit is None:
            self._presentation_worker = threading.Thread(
                target=self._presentation_loop,
                name="phrase-automation-review-overlay",
                daemon=True,
            )
            self._presentation_worker.start()
        # Whether the review overlay window is currently shown; lets ``work``
        # in :meth:`_present` update text in place instead of re-showing the
        # window (which blanks it and reads as flashing) on every repaint.
        self._overlay_presented = False
        # Screen height cached off-thread so ``_render`` (hotkey thread) never
        # blocks on the RandR probe; until the probe lands the row budget
        # falls back to :data:`MAX_VISIBLE_DIFF_ROWS`.
        self._screen_height_px: int | None = None
        # Resolved review-monitor placement (geometry plus the optional CENTER_AT
        # anchor). Refreshed off-thread at init and on every review open so a
        # plugged/unplugged vertical monitor is picked up without blocking input.
        self._review_target: ReviewTarget | None = None
        threading.Thread(
            target=self._probe_review_target,
            name="phrase-automation-review-monitor-probe",
            daemon=True,
        ).start()
        print(None)

    def _probe_review_target(self) -> None:
        """Cache the review monitor target for placement and the row budget.

        Parameters: self - review controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        try:
            target = probe_review_target(logger=self.logger)
        except Exception as error:
            # Placement is optional. Keep the last target so a failed refresh
            # cannot strand the review worker with keyboard input bypassed.
            self._log("review_target_failed", level="warn", error=type(error).__name__)
            print(None)
            return
        with self._lock:
            self._review_target = target
            # A failed probe keeps the last known height (falling back to
            # MAX_VISIBLE_DIFF_ROWS only when no probe ever succeeded).
            if target.geometry is not None:
                self._screen_height_px = target.geometry[3]
        self._log(
            "review_target_probed",
            mode=target.mode,
            monitor_source=target.source,
            geometry=target.geometry,
            anchor=target.anchor_center,
        )
        print(None)

    def _visible_diff_rows(self) -> int:
        """Return the current diff row budget for the overlay window.
        Parameters: self - review controller with monitor geometry.
        Returns: visible diff rows after accounting for the worktree header.
        """
        print(f"self={object.__repr__(self)}")
        rows = visible_diff_rows_for_height(self._screen_height_px)
        if self.workspace is None or self._push_review or self._multiple_cli_worktrees():
            print(rows)
            return rows
        indicator_rows = len(self._review_worktree_indicator())
        extra_rows = max(indicator_rows - 1, 0)
        result = max(rows - extra_rows, 1)
        print(result)
        return result

    def set_session_provider(self, provider: Callable[[], list[ReviewSession]]) -> None:
        """Replace the cached live-session provider after monitor wiring."""
        self.session_provider = provider

    def _queue_open(
        self, prepare: Callable[[], Callable[[int], RouteDecision]],
        *, on_close: Callable[[], object] | None = None,
    ) -> RouteDecision:
        """Queue the latest review preparation without waiting for its data.

        Parameters: self - review controller; prepare - worker operation returning
            an in-memory state update; on_close - optional underlying view restoration.
        Returns: a decision swallowing the review shortcut.
        """
        print(f"self={object.__repr__(self)} prepare={prepare} on_close={on_close}")
        with self._lock:
            self._cancel_vibe_result_timer()
            self._generation += 1
            self._edits = self._baseline = None
            self.pending_completion = None
            self._open_request = (self._generation, prepare)
            self.preparing_open = True
            self.active = True
            self.loading = True
            self._push_review = False
            self._completion_on_close = on_close
            start_worker = not self._open_worker_running
            self._open_worker_running = True
            if self.review_sessions_ready is not None and not self.review_sessions_ready.is_set():
                self._present(reopen=True)
        if start_worker:
            self._submit(self._prepare_open_requests, name="phrase-automation-review-open")
        result = (False, None, None)
        print(result)
        return result

    def _prepare_open_requests(self) -> None:
        """Resolve current review requests and ignore cancelled or older ones.

        Parameters: self - review controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        # Runs on the open worker (never the hotkey thread), so the cached
        # RandR query can run synchronously and pick up layout changes before
        # the first review frame is placed.
        self._probe_review_target()
        while True:
            with self._lock:
                request = self._open_request
                self._open_request = None
                if request is None:
                    self._open_worker_running = False
                    break
            generation, prepare = request
            try:
                # The providers can wait on another Notes process or the X server.
                # They must run without the controller lock held.
                ready = self.review_sessions_ready
                if ready is not None and not ready.wait(timeout=30):
                    self._open_scoped(
                        generation, sessions=[], origin="monitor_timeout",
                        empty_message="Session list unavailable. Press Esc and retry.",
                        on_close=self._completion_on_close,
                    )
                    continue
                if generation == self._generation:
                    prepare()(generation)
            except Exception as error:
                self._log("prepare_open_failed", error=type(error).__name__, level="warn")
                self._open_scoped(
                    generation, sessions=[], origin="prepare_failed",
                    empty_message="Could not load the review. Press Esc to close.",
                    on_close=self._completion_on_close,
                )
        print(None)

    def _read_vibe_project_names(self) -> set[str]:
        """Read current project flags off the input thread.

        Parameters: self - review controller.
        Returns: refreshed names or the last known set if the provider fails.
        """
        print(f"self={object.__repr__(self)}")
        result = self.vibe_project_names
        if self._vibe_project_provider is not None:
            try:
                refreshed = self._vibe_project_provider()
                if isinstance(refreshed, (set, frozenset, list, tuple)):
                    result = {str(item).casefold() for item in refreshed}
            except Exception:  # pragma: no cover - best-effort live refresh
                pass
        print(result)
        return result

    def open(self, *, force: bool = False) -> RouteDecision:
        """Open global review after fetching live targets and project flags.

        Parameters: self - review controller; force - include vibe-mode projects.
        Returns: a decision swallowing the review shortcut.
        """
        print(f"self={object.__repr__(self)} force={force}")
        result = self._queue_open(partial(self._prepare_global_review, force))
        print(result)
        return result

    def _prepare_global_review(self, force: bool) -> Callable[[int], RouteDecision]:
        """Collect the live targets for global review on the worker.

        Parameters: self - review controller; force - include vibe-mode projects.
        Returns: operation that shows the prepared global review.
        """
        print(f"self={object.__repr__(self)} force={force}")
        vibe_names = self._read_vibe_project_names()
        result = partial(
            self._show_global_review,
            all_sessions=[
                replace(session, project_path=path)
                for session in self.session_provider()
                for path in (session.review_worktrees if session.review_worktrees is not None
                             else (session.project_path,))
            ],
            vibe_names=vibe_names, force=force,
        )
        print(result)
        return result

    def _show_global_review(
        self, generation: int, *,
        all_sessions: list[ReviewSession], vibe_names: set[str], force: bool,
    ) -> RouteDecision:
        """Open immediately with a loading state and scan Git on a worker.

        Parameters: self - review controller; generation - current request id;
            all_sessions - resolved live sessions;
            vibe_names - refreshed vibe projects; force - include vibe-mode projects.
        Returns: a decision swallowing the review shortcut.
        """
        print(f"self={object.__repr__(self)} generation={generation} all_sessions={all_sessions} vibe_names={vibe_names} force={force}")
        result = (False, None, None)
        with self._lock:
            if generation != self._generation:
                print(result)
                return result
            self.vibe_project_names = vibe_names
            self._cancel_vibe_result_timer()
            self._push_review = False
            self._push_candidate = None
            self._push_on_project = None
            self._push_on_reviewed = None
            self._push_on_close = None
            self._push_review_notified = False
            if force:
                vibe_sessions, normal_sessions = _classify_vibe(
                    all_sessions, self.vibe_project_names
                )
                # Honor vibe ordering but keep matched sessions reachable.
                self.sessions = normal_sessions + vibe_sessions
                self._included_vibe = bool(vibe_sessions)
            else:
                _vibe, self.sessions = _classify_vibe(all_sessions, self.vibe_project_names)
                self._included_vibe = False
            self.session_index = 0
            self.active = True
            self.loading = bool(self.sessions)
            self.accepting = False
            self.confirm_accept = False
            self._confirm_completion = False
            self._completion_review = False
            self._required_close = False
            self._completion_on_close = None
            self.pending_completion = None
            self.reviewed_files.clear()
            self.visited_pages.clear()
            self._review_notice = ""
            self._vibe_confirm_ui = False
            self._vibe_confirm_center = None
            self._vibe_result_visible = False
            if not self.sessions:
                if _vibe_and_skipped(all_sessions, self.vibe_project_names):
                    self.message = (
                        "No reviewable sessions — vibe-mode projects are skipped. "
                        "Hold Ctrl + Right to force a review."
                    )
                else:
                    self.message = "No live in-progress agent sessions to review."
            else:
                self.message = "Loading exact worktree diff…"
            self._present(reopen=True)
            if self.sessions:
                self._queue_initial_load()
            self.preparing_open = False
        self._log("open", sessions=len(self.sessions), force=force)
        print(result)
        return result

    def open_for_note(
        self,
        note_id: str,
        *,
        on_close: Callable[[], object] | None = None,
    ) -> RouteDecision:
        """Open a review scoped to the session linked to one in-progress note.

        Entered with Right from the notes menu after the caller has excluded
        vibe-mode projects. Completion asks for confirmation because moving
        the feature to Done also closes its tmux session.

        Parameters: self - review controller; note_id - in-progress note to review;
            on_close - optional callback restoring the notes list after review.
        Returns: a decision swallowing the review shortcut.
        """
        print(f"self={object.__repr__(self)} note_id={note_id} on_close={on_close}")
        result = self._queue_open(partial(self._prepare_note_review, note_id, on_close), on_close=on_close)
        print(result)
        return result

    def _prepare_note_review(
        self, note_id: str, on_close: Callable[[], object] | None,
    ) -> Callable[[int], RouteDecision]:
        """Collect live sessions and flags for a review scoped to a Notes entry.

        Parameters: self - review controller; note_id - in-progress note to review;
            on_close - optional Notes view restoration.
        Returns: operation that shows the prepared review.
        """
        print(f"self={object.__repr__(self)} note_id={note_id} on_close={on_close}")
        sessions = [
            session
            for session in list(self.session_provider())
            if session.note_id == note_id
        ]
        required = any(session.review_worktrees is not None or _session_requires_stack_review(session)
                       for session in sessions)
        result = partial(
            self._open_scoped,
            sessions=[] if required and len(sessions) != 1 else sessions,
            origin="note",
            empty_message=(
                "Use F4 on the exact stack session you want to close."
                if required else "No live agent session is linked to this task."
            ),
            required_close=required,
            on_close=on_close,
            vibe_names=self._read_vibe_project_names(),
        )
        print(result)
        return result

    def open_for_unpushed_project(
        self,
        candidate: UnpushedPushCandidate | LocalRange,
        *,
        on_push: Callable[[UnpushedPushCandidate], object],
        on_reviewed: Callable[[UnpushedPushCandidate], object],
        on_close: Callable[[], object],
        closes_task: bool = False,
        batch_position: tuple[int, int] | None = None,
        following: Totals = Totals(),
        session_plan: SessionReview | None = None,
        save_submission: Callable[[UnpushedPushCandidate], object] | None = None,
    ) -> RouteDecision:
        """Open the exact committed patch on the shared review worker.

        Parameters: self - review controller; candidate - pinned push or review-only range;
            on_push - callback for the approved target; on_reviewed - callback for the reviewed range;
            on_close - restore the caller on exit; closes_task - submitting also closes the initiating CLI;
            batch_position - optional current and total queued patch counts; following - later workload;
            session_plan - ordered ranges for one terminal, including the first candidate;
            save_submission - optional worker callback to persist a batch request before advancing.
        Returns: the key routing decision after scheduling the review.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path} on_push={on_push} on_reviewed={on_reviewed} on_close={on_close} closes_task={closes_task} batch_position={batch_position} following={following} session_plan={object.__repr__(session_plan) if session_plan else None} save_submission={save_submission}")
        with self._lock:
            self._cancel_vibe_result_timer()
            self.preparing_open = False
            self._open_request = None
            self._edits = self._baseline = None
            self._push_review = True
            self._push_closes_task = closes_task
            self._save_submission = save_submission
            self._batch_position = batch_position
            self._session_plan = session_plan
            self._push_on_project = on_push
            self._push_on_reviewed = on_reviewed
            self._push_on_close = on_close
            self._load_push_candidate(candidate, following, reopen=not batch_position or batch_position[0] == 1)
        self._log(
            "open_unpushed_project",
            project=candidate.project_name,
            path=candidate.repo_path,
            branch=candidate.branch_name or "",
            commits=candidate.count,
        )
        print(False, None, None)
        return False, None, None

    def _load_push_candidate(self, candidate: UnpushedPushCandidate | LocalRange, following: Totals, *, reopen: bool) -> None:
        """Reset patch-specific state and load one pinned range in this overlay.
        Parameters: self - review controller; candidate - selected range; following - remaining totals;
            reopen - show the overlay for a new review.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path} following={following} reopen={reopen}")
        self._edits = self._baseline = None
        self._following = following
        self._select_push_candidate(candidate)
        self._push_review_notified = False
        self.sessions = [
            ReviewSession(
                token=f"push:{candidate.repo_path}:{candidate.branch_name or 'HEAD'}",
                note_id="",
                project_path=candidate.repo_path,
                project_name=candidate.project_name,
                kind="push",
                instance_number=0,
                task_description="",
            )
        ]
        self.session_index = 0
        self.active = True
        self.loading = True
        self.accepting = False
        self.confirm_accept = False
        self._confirm_completion = False
        self._completion_review = False
        self._required_close = False
        self._completion_on_close = None
        self.pending_completion = None
        self.pending_vibe_complete = None
        self._included_vibe = False
        self._vibe_confirm_ui = False
        self._vibe_confirm_center = None
        self._vibe_result_visible = False
        self.workspace = None
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self.message = "Loading committed branch diff…"
        # Leave the previous frame visible until the next diff or load error replaces it.
        if reopen:
            self._present(reopen=True)
        self._queue_unpushed_load(candidate)
        print(None)

    def open_for_title(self, title: str, *, tmux_name: str = "") -> RouteDecision:
        """Resolve §+0 on a worker and open review or the vibe confirmation.

        Parameters: self - review controller; title - console title; tmux_name - exact hovered tmux name, if supplied.
        Returns: a decision swallowing the review shortcut.
        """
        print(f"self={object.__repr__(self)} title={title} tmux_name={tmux_name}")
        result = self._queue_open(partial(self._prepare_title_review, title, tmux_name=tmux_name))
        print(result)
        return result

    def _prepare_title_review(self, title: str, *, tmux_name: str = "") -> Callable[[int], RouteDecision]:
        """Resolve the title against live sessions and Notes on the review worker.

        Parameters: self - review controller; title - console title; tmux_name - exact hovered tmux name, if supplied.
        Returns: operation that shows the scoped review or completion confirmation.
        """
        print(f"self={object.__repr__(self)} title={title} tmux_name={tmux_name}")
        all_sessions = list(self.session_provider())
        compact = " ".join(title.split())
        empty_message = (
            "No live agent session matches the focused kitty window\n"
            f"“{compact[:80]}”."
        )
        vibe_names = self._read_vibe_project_names()
        if tmux_name:
            sessions = self._sessions_for_tmux(all_sessions, tmux_name)
            title_note_ids = [session.note_id for session in sessions if session.note_id]
        else:
            title_note_ids = self._note_ids_for_title(compact)
            sessions = self._sessions_for_title_notes(all_sessions, title_note_ids) if title_note_ids else (
                match_sessions_for_title(all_sessions, title)
            )
        self._log("focused_target_resolved", title=compact,
                  tokens=[s.token for s in sessions], note_ids=[s.note_id for s in sessions])
        vibe_sessions, normal_sessions = _classify_vibe(sessions, vibe_names)
        sessions_are_vibe = bool(vibe_sessions) and not normal_sessions
        # Recovered vibe notes without edits retain their normal confirmation.
        empty_vibe_note = (
            len(sessions) == 1 and sessions_are_vibe
            and sessions[0].review_worktrees == () and bool(sessions[0].note_id)
        )
        if any((session.review_worktrees is not None and not empty_vibe_note)
               or _session_requires_stack_review(session) for session in sessions):
            result = partial(
                self._open_scoped, sessions=sessions if len(sessions) == 1 else [],
                origin="kitty_title", empty_message="Select one exact ACC session to review and close.",
                vibe_names=vibe_names, required_close=True,
            )
            print(result)
            return result
        self._log(
            "title_mode_resolved",
            vibe_sessions=len(vibe_sessions),
            normal_sessions=len(normal_sessions),
            source_projects=[session.source_project_path for session in sessions],
        )
        title_only_vibe = (
            not sessions
            and len(title_note_ids) == 1
            and any(key and key in compact.casefold() for key in vibe_names)
        )
        if sessions_are_vibe or title_only_vibe:
            result = partial(
                self._vibe_confirm_matched_sessions,
                sessions=sessions if sessions else vibe_sessions,
                title=compact,
                note_ids=title_note_ids,
                center=None if tmux_name else self._read_focused_window_center(),
                vibe_names=vibe_names,
            )
        else:
            result = partial(
                self._open_scoped, sessions=sessions, origin="kitty_title",
                empty_message=empty_message, vibe_names=vibe_names,
            )
        print(result)
        return result

    def _sessions_for_tmux(self, sessions: list[ReviewSession], tmux_name: str) -> list[ReviewSession]:
        """Resolve only a uniquely owned tmux session for taskbar review.

        Parameters: self - review controller; sessions - live review sessions; tmux_name - exact tmux name.
        Returns: one session, or an empty list when missing or ambiguous.
        """
        print(f"self={object.__repr__(self)} sessions={sessions} tmux_name={tmux_name}")
        matches = [session for session in sessions if session.tmux_name == tmux_name]
        result = matches if len(matches) == 1 else []
        print(result)
        return result

    def _sessions_for_title_notes(
        self,
        all_sessions: list[ReviewSession],
        title_note_ids: list[str],
    ) -> list[ReviewSession]:
        """Return the single live session owned by the focused window's note.

        A note identified by the focused title is authoritative: never fall back
        to another task just because its project name matches. An ambiguous
        match (several notes, or one note claimed by sessions in different
        checkouts) resolves to nothing so no action can hit the wrong task.

        Args:
            all_sessions: Every live review session in the snapshot.
            title_note_ids: Note ids resolved from the focused window title.

        Returns:
            A list holding at most one session.
        """
        linked = [s for s in all_sessions if s.note_id in title_note_ids]
        identities = {(s.note_id, s.project_path) for s in linked}
        if len(title_note_ids) == 1 and len(identities) == 1:
            return linked[:1]
        return []

    def open_for_title_action(self, title: str, action: str, *, tmux_name: str = "") -> RouteDecision | None:
        """Confirm a window-scoped store action on the focused console's note.

        Entered with a §-prefixed key while a kitty terminal is focused
        (§ + Backspace archives, § + Delete deletes for good, § + Home returns
        the task to the todo list). Stack sessions require review or a deliberate
        skip before the confirmation. The explicit action also closes the linked
        ACC tmux session and Kitty window.

        Parameters: self - review controller; title - console title; action - window note operation;
            tmux_name - exact hovered tmux name, if supplied.
        Returns: a route decision swallowing the trigger key, or ``None`` when the
            action is unknown, its store callback is not configured, or the
            focused window resolves to no in-progress note — the caller then
            falls back to that key's normal handling (so § + Home keeps opening
            the paginated browse list outside an agent console).
        """
        print(f"self={object.__repr__(self)} title={title} action={action} tmux_name={tmux_name}")
        if action not in WINDOW_NOTE_ACTION_SPECS:
            self._log("window_action_unknown", action=action, level="warn")
            print(None)
            return None
        # An unconfigured action must give the key back rather than run a
        # different one: no destination is better than the wrong destination.
        if self._window_action_callable(action) is None:
            self._log("window_action_unconfigured", action=action, level="warn")
            print(None)
            return None
        compact = " ".join(title.split())
        if tmux_name:
            sessions = self._sessions_for_tmux(list(self.session_provider()), tmux_name)
            note_ids = [session.note_id for session in sessions if session.note_id]
        else:
            note_ids = self._note_ids_for_title(compact)
            sessions = self._sessions_for_title_notes(list(self.session_provider()), note_ids) if note_ids else []
        if not note_ids:
            self._log("window_action_unresolved", action=action, title=compact)
            print(None)
            return None
        result = self._queue_open(partial(
            self._prepare_window_action, sessions, compact, note_ids, action, tmux_name,
        ))
        print(result)
        return result

    def _prepare_window_action(
        self, sessions: list[ReviewSession], title: str, note_ids: list[str], action: str, tmux_name: str,
    ) -> Callable[[int], RouteDecision]:
        """Determine off-thread whether an exact console action requires review.

        Parameters: self - review controller; sessions - resolved session matches;
            title - console title; note_ids - linked note identities;
            action - requested note operation; tmux_name - exact hovered target if supplied.
        Returns: an operation that opens review or the ordinary confirmation.
        """
        print(f"self={object.__repr__(self)} sessions={sessions} title={title} note_ids={note_ids} action={action} tmux_name={tmux_name}")
        if any(session.review_worktrees is not None or _session_requires_stack_review(session)
                       for session in sessions):
            result = partial(
                self._open_scoped, sessions=sessions if len(sessions) == 1 else [],
                origin="kitty_title", empty_message="Select one exact ACC session to review and close.",
                required_close=True, window_action=action,
            )
        else:
            result = partial(
                self._vibe_confirm_matched_sessions, sessions=sessions, title=title,
                note_ids=note_ids, action=action,
                center=None if tmux_name else self._read_focused_window_center(),
            )
        print(result)
        return result

    def _note_ids_for_title(self, title: str) -> list[str]:
        """Resolve in-progress note ids for the focused kitty window title.

        Uses :attr:`resolve_note_ids_for_title` only (``agent_task`` / live
        window title → one note). Does **not** expand to every session on the
        same project path — that produced multi-task cycle UIs for § + 0.

        Args:
            title: Compact focused window title.

        Returns:
            Ordered unique note ids for this window only, possibly empty.
        """
        note_ids: list[str] = []
        seen: set[str] = set()
        if self.resolve_note_ids_for_title is not None:
            try:
                resolved = self.resolve_note_ids_for_title(title)
            except Exception as error:  # pragma: no cover - defensive
                self._log(
                    "title_note_resolve_failed",
                    error=str(error),
                    level="warn",
                )
                resolved = []
            for note_id in resolved or []:
                normalized = str(note_id or "").strip()
                if normalized and normalized not in seen:
                    seen.add(normalized)
                    note_ids.append(normalized)
        return note_ids

    def _read_focused_window_center(self) -> tuple[int, int] | None:
        """Probe the desktop placement for a focused-window confirmation.

        Parameters: self - review controller.
        Returns: the window center when available.
        """
        print(f"self={object.__repr__(self)}")
        center = None
        if self.focused_window_center_provider is not None:
            try:
                center = self.focused_window_center_provider()
            except Exception as error:  # pragma: no cover - best-effort geometry
                self._log("vibe_confirm_center_failed", error=str(error), level="warn")
        print(center)
        return center

    def _vibe_confirm_matched_sessions(
        self,
        generation: int | None,
        *,
        sessions: list[ReviewSession],
        title: str,
        note_ids: list[str] | None = None,
        action: str = WINDOW_ACTION_COMPLETE,
        center: tuple[int, int] | None = None,
        vibe_names: set[str] | None = None,
    ) -> RouteDecision:
        """Show an on-window confirm before running a window-scoped action.

        Does not open the worktree diff. Enter runs the action's store callback
        (the same :attr:`complete_note` path as review acceptance for § + 0);
        Esc cancels.

        Parameters: self - review controller; generation - queued request id or
            None for a direct confirmation; sessions - matched vibe sessions;
            title - compact Kitty title; note_ids - optional exact linked note ids;
            action - confirmation kind; center - optional window center;
            vibe_names - optional refreshed vibe project set.
        Returns: a swallow decision with the confirmation active.
        """
        print(f"self={object.__repr__(self)} generation={generation} sessions={sessions} title={title} note_ids={note_ids} action={action} center={center} vibe_names={vibe_names}")
        spec = WINDOW_NOTE_ACTION_SPECS[action]
        resolved: list[str] = []
        seen: set[str] = set()
        for note_id in note_ids or []:
            normalized = (note_id or "").strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                resolved.append(normalized)
        # Fallback only when the title matched exactly one linked session note
        # (never bulk-complete every session on the project path).
        if not resolved:
            session_ids = [
                (session.note_id or "").strip()
                for session in sessions
                if (session.note_id or "").strip()
            ]
            unique = list(dict.fromkeys(session_ids))
            if len(unique) == 1:
                resolved = unique
        # Only the focused window's note — never every session on the project.
        display = _display_title_for_confirm(title, sessions)
        self._log(
            "vibe_confirm_title",
            action=action,
            title=title,
            display=display,
            note_count=len(resolved),
            center=center,
        )
        result = (False, None, None)
        with self._lock:
            if generation is not None and generation != self._generation:
                print(result)
                return result
            if vibe_names is not None:
                self.vibe_project_names = vibe_names
            self._window_action = action
            self._cancel_vibe_result_timer()
            # Empty sessions so _render cannot show multi-session review chrome.
            self._generation += 1
            self._completion_without_review = False
            self._vibe_push_session = sessions[0] if sessions else None
            self.sessions = []
            self._included_vibe = True
            self.session_index = 0
            self.active = True
            self.loading = False
            self.accepting = False
            self.confirm_accept = False
            self._confirm_completion = False
            self._completion_review = False
            self._required_close = False
            self._completion_on_close = None
            self.pending_completion = None
            self.workspace = None
            self.reviewed_files.clear()
            self.visited_pages.clear()
            self._review_notice = ""
            self._vibe_confirm_ui = True
            self._vibe_confirm_center = center
            self._vibe_confirm_display_title = display
            self._vibe_result_visible = False
            if resolved:
                self.pending_vibe_complete = tuple(resolved)
                self.message = (
                    f"{spec.prompt.format(display=display)}\n"
                    f"Enter = confirm · {self._side_push_hint()}Esc = cancel"
                )
            else:
                self.pending_vibe_complete = None
                self.message = (
                    f"No in-progress note for this window:\n“{display}”\n"
                    f"{self._side_push_hint()}Esc closes."
                )
            self._present(reopen=True, vibe_confirm=True)
            self.preparing_open = False
        print(result)
        return result

    def _window_action_callable(self, action: str) -> Callable[[str], object] | None:
        """Return the store callback backing one window-scoped action.

        Args:
            action: Key of :data:`WINDOW_NOTE_ACTION_SPECS`.

        Returns:
            The bound callback, or ``None`` when the consumer did not configure
            it (an archive-less build must not fall back to completion).
        """
        if action == WINDOW_ACTION_ARCHIVE:
            return self.archive_note
        if action == WINDOW_ACTION_DELETE:
            return self.delete_note
        if action == WINDOW_ACTION_TODO:
            return self.todo_note
        return self.complete_note

    def _handle_vibe_complete_confirm_key(self, code: int) -> RouteDecision:
        """Accept or cancel the on-window §-action confirm (lock held).

        Args:
            code: Evdev keycode.

        Returns:
            Swallow decision; may schedule the confirmed store work.
        """
        pending = self.pending_vibe_complete
        if pending is None:  # pragma: no cover - guarded by caller
            return False, None, None
        action = self._window_action
        spec = WINDOW_NOTE_ACTION_SPECS[action]
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            note_ids = list(pending)
            display = self._vibe_confirm_display_title or "feature"
            # Only completion is long-running (backup, commit walk, Done move),
            # so only it hands off to the shared background job panel. The other
            # actions are single store moves and report inline.
            if action == WINDOW_ACTION_COMPLETE and self.job_coordinator is not None:
                return self._queue_note_completion(note_ids, display)
            self.pending_vibe_complete = None
            self.accepting = True
            self.message = spec.progress.format(display=display)
            self._present(vibe_confirm=True)
            self._submit(
                lambda: self._run_window_action(note_ids, display, action),
                name="phrase-automation-vibe-complete-title",
            )
            self._log(
                "vibe_confirm_accepted", action=action, note_count=len(note_ids)
            )
            return False, None, None
        if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, ecodes.KEY_LEFT):
            self.pending_vibe_complete = None
            self._vibe_confirm_center = None
            self._log("vibe_confirm_cancelled", action=action)
            return self.close()
        return False, None, None

    def _run_window_action(
        self, note_ids: list[str], display: str, action: str, *, tmux_name: str = ""
    ) -> None:
        """Worker: run one confirmed window-scoped action and show the result.

        Parameters: self - review controller; note_ids - confirmed note ids;
            display - confirmation label; action - requested note operation;
            tmux_name - exact reviewed session, if supplied.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_ids={note_ids} display={display} action={action} tmux_name={tmux_name}")
        moved: list[str] = []
        errors: list[str] = []
        for note_id in note_ids:
            try:
                if self._apply_confirmed_note(action, note_id, tmux_name):
                    moved.append(note_id)
                else:
                    errors.append(f"{note_id}: already absent from In Progress")
            except Exception as error:
                errors.append(f"{note_id}: {error}")
                self._log(
                    "window_action_note_failed",
                    action=action,
                    note_id=note_id,
                    error=str(error),
                    level="warn",
                )
        self._apply_vibe_complete_result(display, moved, errors, action=action)
        print(None)

    def _apply_confirmed_note(self, action: str, note_id: str, tmux_name: str) -> object:
        """Apply a note action and retain the selected tmux identity when known.

        Parameters: self - review controller; action - note operation;
            note_id - confirmed note; tmux_name - captured reviewed terminal.
        Returns: the operation's result, or None without a configured callback.
        """
        print(f"self={object.__repr__(self)} action={action} note_id={note_id} tmux_name={tmux_name}")
        if tmux_name and self.apply_reviewed_note is not None:
            result = self.apply_reviewed_note(action, note_id, tmux_name)
        else:
            run = self._window_action_callable(action)
            result = run(note_id) if run is not None else None
        print(result)
        return result

    def _apply_vibe_complete_result(
        self,
        display: str,
        completed: list[str],
        errors: list[str],
        *,
        action: str = WINDOW_ACTION_COMPLETE,
    ) -> None:
        """Render the outcome of one window-scoped § action.

        Args:
            display: Human-facing task/title string shown in the confirm.
            completed: Note ids successfully moved out of In Progress.
            errors: Human-readable failures for ids that did not move.
            action: Key of :data:`WINDOW_NOTE_ACTION_SPECS`.
        """
        spec = WINDOW_NOTE_ACTION_SPECS[action]
        with self._lock:
            if not self.active:
                return
            self.accepting = False
            self.pending_vibe_complete = None
            self._vibe_result_visible = True
            dismiss_hint = (
                f"Auto-closes in {VIBE_COMPLETE_RESULT_HIDE_SECONDS:g} seconds · "
                "Input remains available · § reopens the notes menu."
            )
            headline = spec.success.format(display=display)
            if completed and not errors:
                self.message = (
                    f"{headline} "
                    f"({len(completed)} task(s); session closed).\n"
                    f"{dismiss_hint}"
                )
            elif completed and errors:
                self.message = (
                    f"{headline} ({len(completed)} task(s)).\n"
                    f"Also: {'; '.join(errors)}\n{dismiss_hint}"
                )
            else:
                self.message = (
                    f"{spec.failure.format(display=display)}\n"
                    f"{'; '.join(errors) or 'No linked note moved.'}\n"
                    f"{dismiss_hint}"
                )
            self._present(vibe_confirm=True)
            self._schedule_vibe_result_auto_close()
        self._log(
            "vibe_complete_title_done",
            action=action,
            display=display,
            completed=len(completed),
            errors=len(errors),
        )

    def _open_scoped(
        self,
        generation: int,
        *,
        sessions: list[ReviewSession],
        origin: str,
        empty_message: str,
        on_close: Callable[[], object] | None = None,
        vibe_names: set[str] | None = None,
        required_close: bool = False,
        window_action: str = WINDOW_ACTION_COMPLETE,
    ) -> RouteDecision:
        """Open the overlay restricted to explicitly targeted sessions.

        Unlike :meth:`open`, the caller supplies the exact session instead of
        requesting a global scan. Accepting asks before moving the linked
        feature to Done because completion closes its tmux session. A single
        session with no edited worktrees skips the overlay and completes or
        closes immediately for the normal review/close action; other window
        actions still confirm first.

        Parameters: self - review controller; generation - current request id;
            sessions - exact sessions to review;
            origin - shortcut label; empty_message - display text for no matches;
            on_close - optional view restoration; vibe_names - refreshed vibe projects;
            required_close - enforce review for a stack session; window_action - confirmed note operation.
        Returns: a decision swallowing the review shortcut.
        """
        print(f"self={object.__repr__(self)} generation={generation} sessions={len(sessions)} origin={origin} empty_message={len(empty_message)} chars on_close={on_close} vibe_names={vibe_names} required_close={required_close} window_action={window_action}")
        result = (False, None, None)
        with self._lock:
            if generation != self._generation:
                print(result)
                return result
            if vibe_names is not None:
                self.vibe_project_names = vibe_names
            self._cancel_vibe_result_timer()
            self._push_review = False
            self._push_candidate = None
            self._push_on_project = None
            self._push_on_reviewed = None
            self._push_on_close = None
            self._push_review_notified = False
            self._required_close = required_close
            self._window_action = window_action
            self._close_push_candidate = None
            self._accepted_worktrees = set()
            self._scope = CompletionScope()
            self._scope_progress = {}
            self.workspace = None
            self.sessions = [
                replace(session, project_path=session.review_worktrees[0])
                if session.review_worktrees else session
                for session in sessions
            ]
            self._included_vibe = bool(
                self.sessions
                and _classify_vibe(self.sessions, self.vibe_project_names)[0]
            )
            self.session_index = 0
            self.active = True
            self.loading = bool(self.sessions)
            self.accepting = False
            self.confirm_accept = False
            self._confirm_completion = True
            self._completion_review = True
            self._completion_on_close = on_close
            self.pending_completion = None
            self.reviewed_files.clear()
            self.visited_pages.clear()
            self._review_notice = ""
            self._vibe_confirm_ui = False
            self._vibe_confirm_center = None
            self._vibe_result_visible = False
            self.message = (
                "Loading complete task diff…" if self.sessions else empty_message
            )
            if len(self.sessions) == 1 and self.sessions[0].review_worktrees == ():
                session = self.sessions[0]
                self.loading = False
                if window_action == WINDOW_ACTION_COMPLETE:
                    result = self._complete_scoped_session(
                        session, result_label="No edited worktrees", silent=True,
                    )
                else:
                    self._completion_without_review = True
                    self.pending_completion = (session.note_id, "", "", "No edited worktrees")
                    self.message = f"No edited worktrees recorded for this session.\n{self._close_confirmation_text(session)}"
                    self._present(reopen=True)
            else:
                self._present(reopen=True)
                if self.sessions:
                    self._queue_initial_load()
            self.preparing_open = False
        self._log("open_scoped", origin=origin, sessions=len(self.sessions))
        print(result)
        return result

    def close(self) -> RouteDecision:
        """Cancel preparation or save the current position and hide.

        Parameters: self - review controller.
        Returns: a decision swallowing the close shortcut.
        """
        print(f"self={object.__repr__(self)}")
        with self._lock:
            self._cancel_vibe_result_timer()
            self._generation += 1
            position = None
            if not (self.preparing_open or self.loading or self.accepting):
                position = self._stage_current_review()
            self._edits = self._baseline = None
            self.preparing_open = False
            self._open_request = None
            self._completion_without_review = False
            self.active = False
            self.pending_vibe_complete = None
            self._vibe_confirm_center = None
            self._vibe_confirm_ui = False
            self._window_action = WINDOW_ACTION_COMPLETE
            self._vibe_result_visible = False
            on_close = (
                self._push_on_close
                if self._push_review
                else self._completion_on_close
            )
            self._session_plan = None
            self._scope = None
            self._scope_progress = None
            self._push_review = False
            self._push_candidate = None
            self._push_on_project = None
            self._push_on_reviewed = None
            self._push_on_close = None
            self._push_review_notified = False
            self._completion_review = False
            self._required_close = False
            self._close_push_candidate = None
            self._completion_on_close = None
            self._present(visible=False, after=on_close)
        if position is not None:
            self._submit(
                self.state_store.flush if isinstance(self.state_store, ReviewStateStore)
                else lambda: self._save_position_worker(position),
                name="phrase-automation-review-state-save",
            )
        self._log("close")
        result = (False, None, None)
        print(result)
        return result

    def _schedule_vibe_result_auto_close(self) -> None:
        """Arm the background timer that closes a completed F4 result.

        The timer is cancellable so a manual close or a new review cannot be
        interrupted by a stale completion callback. It runs outside the
        grabbed input thread and only invokes the controller's nonblocking
        close path.
        """
        self._cancel_vibe_result_timer()
        timer: threading.Timer

        def close_result() -> None:
            self._auto_close_vibe_result(timer)

        timer = threading.Timer(VIBE_COMPLETE_RESULT_HIDE_SECONDS, close_result)
        timer.daemon = True
        self._vibe_result_timer = timer
        timer.start()
        self._log(
            "vibe_complete_result_auto_close_scheduled",
            delay_seconds=VIBE_COMPLETE_RESULT_HIDE_SECONDS,
        )

    def _auto_close_vibe_result(self, timer: threading.Timer) -> None:
        """Close the still-current F4 result when its read window expires."""
        with self._lock:
            if (
                self._vibe_result_timer is not timer
                or not self.active
                or not self._vibe_confirm_ui
                or self.pending_vibe_complete is not None
                or self.accepting
            ):
                return
            self._vibe_result_timer = None
            self.close()
        self._log("vibe_complete_result_auto_closed")

    def _cancel_vibe_result_timer(self) -> None:
        """Cancel any pending F4 result auto-close callback."""
        timer = self._vibe_result_timer
        self._vibe_result_timer = None
        if timer is not None:
            timer.cancel()

    def handle_key(
        self,
        code: int,
        *,
        ctrl_down: bool = False,
        alt_down: bool = False,
        shift_down: bool = False,
    ) -> RouteDecision:
        """Handle a review key press without synchronous external work.

        Parameters: self - the review controller; code - evdev key code;
        ctrl_down - whether Ctrl is held; alt_down - whether Alt is held;
        shift_down - whether Shift is held.
        Returns: whether the event was consumed, its optional binding, and keycodes.
        """
        print(
            f"self={object.__repr__(self)} code={code} ctrl_down={ctrl_down} "
            f"alt_down={alt_down} shift_down={shift_down}"
        )
        # hotkey.__init__ imports this controller; resolve the catalog lazily.
        from ..hotkey.notes_keymap import (
            REVIEW_AGENT_KEYCODE, REVIEW_DECLINE_KEYCODE, REVIEW_CLOSE_KEYCODE,
            REVIEW_PUBLISHED_KEYCODE, REVIEW_PUSH_KEYCODE, REVIEW_SUBJECT_KEYCODE,
            REVIEW_WORKTREE_DIRECTIONS,
        )

        with self._lock:
            if not self.active:
                print(False, None, None)
                return False, None, None
            if self.preparing_open:
                if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
                    self.close()
                print(False, None, None)
                return False, None, None
            if self._decline_generation == self._generation:
                if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
                    self._decline_generation = None
                    self._present()
                elif code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER) and not (alt_down or ctrl_down or shift_down):
                    self._decline_generation = None
                    self.confirm_accept = False
                    self.accepting = True
                    self.message = "Committing file revert…"
                    self._present()
                    self._submit(partial(self._commit_decline, self._generation, self.workspace,
                                         self._baseline, self._file()), name="review-decline")
                print(False, None, None)
                return False, None, None
            if self._edits:
                enter = code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
                if self.accepting or enter or code not in (
                    ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, ecodes.KEY_PAGEUP, ecodes.KEY_PAGEDOWN,
                    ecodes.KEY_LEFT, ecodes.KEY_RIGHT, ecodes.KEY_UP, ecodes.KEY_DOWN,
                ) or (alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN)):
                    if enter and self.confirm_accept and not (self.accepting or ctrl_down or alt_down or shift_down):
                        self._approve_edits()
                    print(False, None, None)
                    return False, None, None
            workspace = self.workspace
            preview = bool(workspace and workspace.viewing_published)
            history_key = code == REVIEW_PUBLISHED_KEYCODE and not (ctrl_down or alt_down or shift_down)
            if workspace and (
                (preview and (history_key or code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE)))
                or (
                    history_key and workspace.published_files and not workspace.files
                    and not (self.loading or self.accepting)
                )
            ):
                self.workspace = replace(
                    workspace,
                    files=() if preview else workspace.published_files,
                    viewing_published=not preview,
                )
                self._warm_visual_cache()
                self.file_index = self.line_index = 0
                self._present()
                print(False, None, None)
                return False, None, None
            if preview and not (
                (code in (ecodes.KEY_UP, ecodes.KEY_DOWN) and not alt_down)
                or code in (ecodes.KEY_PAGEUP, ecodes.KEY_PAGEDOWN)
                or (code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT) and alt_down)
            ):
                print(False, None, None)
                return False, None, None
            ordered_candidate = (
                self._push_candidate if self._push_review else self._final_review_push_candidate()
            )
            if self._push_review and not self._edits:
                if code == REVIEW_SUBJECT_KEYCODE and not (alt_down or ctrl_down or shift_down):
                    self._next_subject()
                    print(False, None, None)
                    return False, None, None
                if alt_down and code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
                    print(False, None, None)
                    return False, None, None
                if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
                    result = self.close()
                    print(result)
                    return result
                enter = code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
                if isinstance(ordered_candidate, LocalRange) and (enter or code == REVIEW_PUSH_KEYCODE):
                    print(False, None, None)
                    return False, None, None
                ordered = bool(ordered_candidate and not isinstance(ordered_candidate, LocalRange)
                               and ordered_candidate.delivery_repo)
                if enter and ordered and (ctrl_down or alt_down or shift_down):
                    print(False, None, None)
                    return False, None, None
                if (enter and not alt_down) or (
                    ordered and code == REVIEW_PUSH_KEYCODE and not (ctrl_down or alt_down or shift_down)
                ):
                    if self._push_review_ready():
                        self._check_push_approval(push=True)
                    else:
                        self._block_unpushed_push()
                    print(False, None, None)
                    return False, None, None
            if self._vibe_result_visible:
                print(True, None, None)
                return True, None, None
            if not self._push_review and code == REVIEW_PUSH_KEYCODE and not (ctrl_down or alt_down or shift_down):
                if ordered_candidate is not None:
                    if not self.loading and not self.accepting:
                        self._push_from_close_confirmation(ordered_candidate)
                    print(False, None, None)
                    return False, None, None
                if not self.loading and not self.accepting:
                    result = self._start_side_push()
                    print(result)
                    return result
                print(False, None, None)
                return False, None, None
            if (
                ctrl_down and not alt_down and not shift_down
                and code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
                and self._required_close and self.sessions
                and self.pending_completion is None and not self.accepting
            ):
                self._skip_review()
                print(False, None, None)
                return False, None, None
            if self.loading:
                if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
                    result = self.close()
                    print(result)
                    return result
                print(False, None, None)
                return False, None, None
            # Green F4 confirmation owns only its confirm/cancel keys; the
            # completed result returns earlier so it cannot capture input.
            if self._vibe_confirm_ui:
                if self.pending_vibe_complete is not None:
                    result = self._handle_vibe_complete_confirm_key(code)
                    print(result)
                    return result
                if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
                    result = self.close()
                    print(result)
                    return result
                print(False, None, None)
                return False, None, None
            if self.pending_completion is not None:
                plain = not (ctrl_down or alt_down or shift_down)
                if ordered_candidate is not None and code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
                    if plain:
                        self._push_from_close_confirmation(ordered_candidate, close_after=True)
                    print(False, None, None)
                    return False, None, None
                if ordered_candidate is not None and plain and code == REVIEW_CLOSE_KEYCODE:
                    code = ecodes.KEY_ENTER
                result = self._handle_pending_completion_key(code)
                print(result)
                return result
            if code in (ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
                result = self.close()
                print(result)
                return result
            if self.accepting or self.loading:
                print(False, None, None)
                return False, None, None
            if (
                ctrl_down
                and not alt_down
                and not shift_down
                and code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
                and self._completion_review
                and self.workspace is not None
                and self.sessions
                and self.sessions[self.session_index].note_id
            ):
                self._skip_review()
                print(False, None, None)
                return False, None, None
            if (ctrl_down and code in REVIEW_WORKTREE_DIRECTIONS
                    and (alt_down or (not shift_down and self._multiple_cli_worktrees()))):
                self._switch_worktree(REVIEW_WORKTREE_DIRECTIONS[code])
                print(False, None, None)
                return False, None, None
            if alt_down and code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
                self._switch_session(-1 if code == ecodes.KEY_UP else 1)
                print(False, None, None)
                return False, None, None
            if self.workspace is None or not self.workspace.files:
                self._handle_empty_review(code, plain=not (ctrl_down or alt_down or shift_down))
                print(False, None, None)
                return False, None, None
            if code == REVIEW_DECLINE_KEYCODE and not (alt_down or ctrl_down or shift_down):
                self.request_decline()
                print(False, None, None)
                return False, None, None
            if code == REVIEW_AGENT_KEYCODE and not (alt_down or ctrl_down or shift_down):
                self._jump_to_agent()
                print(False, None, None)
                return False, None, None
            if alt_down and code in (ecodes.KEY_LEFT, ecodes.KEY_RIGHT):
                self._switch_file(-1 if code == ecodes.KEY_LEFT else 1)
                if not preview:
                    self._mark_current_page_visited()
                self._present()
                print(False, None, None)
                return False, None, None
            last_line = len(self._file().lines) - 1
            if ctrl_down and shift_down and code == ecodes.KEY_UP:
                self.line_index = 0
            elif ctrl_down and shift_down and code == ecodes.KEY_DOWN:
                self.line_index = max(last_line, 0)
            elif ctrl_down and code == ecodes.KEY_UP:
                self.line_index = max(self.line_index - FAST_SCROLL_LINES, 0)
            elif ctrl_down and code == ecodes.KEY_DOWN:
                self.line_index = min(self.line_index + FAST_SCROLL_LINES, max(last_line, 0))
            elif code == ecodes.KEY_UP:
                self.line_index = max(self.line_index - 1, 0)
            elif code == ecodes.KEY_DOWN:
                self.line_index = min(self.line_index + 1, len(self._file().lines) - 1)
            elif code == ecodes.KEY_PAGEUP:
                if shift_down:
                    self._jump_hunk(-1)
                else:
                    self._jump_page(-1)
            elif code == ecodes.KEY_PAGEDOWN:
                if shift_down:
                    self._jump_hunk(1)
                else:
                    self._jump_page(1)
            elif code == ecodes.KEY_LEFT:
                if self.confirm_accept:
                    self.confirm_accept = False
                else:
                    self.file_index = max(self.file_index - 1, 0)
                    self.line_index = 0
            elif self.confirm_accept and code in (
                ecodes.KEY_ENTER,
                ecodes.KEY_KPENTER,
            ):
                # Enter is reserved for finishing after every file/page has
                # been reviewed; Cursor uses its own deliberate chord below.
                self._accept()
                print(False, None, None)
                return False, None, None
            elif code == ecodes.KEY_RIGHT:
                self._advance_or_accept()
                print(False, None, None)
                return False, None, None
            elif (
                code == ecodes.KEY_E
                and ctrl_down
                and shift_down
                and not alt_down
            ):
                self.open_editor()
                print(False, None, None)
                return False, None, None
            if not preview:
                self._mark_current_page_visited()
                if self._current_file_pages_complete():
                    self._review_notice = ""
            self._present()
        print(False, None, None)
        return False, None, None

    def _summary_step(self) -> bool:
        """Identify a publication or external import card with a continue action.

        Parameters: self - review controller with its current selection.
        Returns: whether Right or Enter can leave this summary.
        """
        print(f"self={object.__repr__(self)}")
        result = bool(
            self._required_close and self.workspace
            and (self.workspace.published_ref or self.workspace.external_delta)
            and not self.workspace.files and self.pending_completion is None
            and self._multiple_cli_worktrees()
        )
        print(result)
        return result

    def _handle_empty_review(self, code: int, *, plain: bool) -> None:
        """Recheck empty task diffs before continuing without accepting published files.

        Parameters: self - review controller; code - pressed key; plain - no modifiers held.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} code={code} plain={plain}")
        if self.workspace is not None and self._completion_review:
            enter = code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            if self._summary_step():
                if plain and (enter or code == ecodes.KEY_RIGHT):
                    self.loading = True
                    self._queue_initial_load(resume=False, summary_action="continue")
            elif enter and (self.sessions[self.session_index].note_id or self._required_close):
                self._log("empty_completion_requested", note_id=self.sessions[self.session_index].note_id)
                self._accept()
        print(None)

    @property
    def input_passthrough(self) -> bool:
        """Return whether the visible result card must leave input untouched."""
        return self.active and self._vibe_result_visible

    def _load_selected_review(
        self, root: Path, completion: bool, required_close: bool,
    ) -> ReviewWorkspace:
        """Load the selected worktree without sweeping older default-branch deliveries into it.

        Parameters: self - review controller; root - selected checkout;
            completion - include task history; required_close - enforce the stack scope.
        Returns: the worktree review and snapshot.
        """
        print(f"self={object.__repr__(self)} root={root} completion={completion} required_close={required_close}")
        options = {}
        if required_close and (root / ".git").is_dir():
            candidates = build_session_review_candidates((root,))
            if candidates and candidates[0].delivery_head and candidates[0].delivery_repo == str(root):
                options["base_ref"] = candidates[0].review_base
        result = (
            self.repository.load_completion_workspace(root, **options)
            if completion else self.repository.load_workspace(root)
        )
        if required_close and completion:
            result = apply_close_dismissal(result)
        print(f"root={result.root} snapshot={result.snapshot} files={len(result.files)} published={len(result.published_files)}")
        return result

    def _scan_scope_files(
        self, scope: CompletionScope, paths: tuple[str, ...], positions: tuple[ReviewPosition, ...],
        required: bool,
    ) -> None:
        """Index sibling task files on the load worker while this review owns the checklist.

        Parameters: self - review controller; scope - originating review; paths - sibling roots;
            positions - saved task progress; required - enforce stack review.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} scope={object.__repr__(scope)} paths={paths} "
              f"positions={len(positions)} required={required}")
        for path in map(Path, paths):
            with self._lock:
                if scope is not self._scope or not self.active:
                    break
                if path in scope.files:
                    continue
            try:
                workspace = self._load_selected_review(path, True, required)
            except Exception:
                workspace = None
            with self._lock:
                if scope is self._scope and self.active and path not in scope.files:
                    scope.index(path, workspace)
                    if workspace and workspace.files:
                        saved = matching_position(positions, workspace)
                        if saved and saved.mode and self._scope_progress is not None:
                            self._scope_progress[path] = saved
                    self._present()
        print(None)

    def _queue_initial_load(self, *, resume: bool = True, summary_action: SummaryAction = "auto") -> None:
        """Load the selected worktree and restore safe navigation state on a worker.

        Parameters: self - review controller with the selected sessions; resume - select last active checkout;
            summary_action - traverse automatically, browse a checkout or continue after rechecking it.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} resume={resume} summary_action={summary_action}")
        scope = self._scope if resume and self._multiple_cli_worktrees() else None
        self._completion_without_review = False
        self._generation += 1
        generation = self._generation
        sessions = tuple(self.sessions)
        completion_review = self._completion_review
        required_close = self._required_close

        def work() -> None:
            """Load the intended checkout for this review generation.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            positions = saved_positions(self.state_store, "task" if completion_review else "working")
            if required_close:
                positions = tuple(item for item in positions if item.mode)
            session_index, requested = initial_target(sessions, positions if resume else (), completion_review)
            paths = sessions[session_index].review_worktrees or ()
            siblings = tuple(path for path in paths if path != str(requested)) if scope else ()
            try:
                workspace = self._load_selected_review(requested, completion_review, required_close)
            except Exception as error:
                self._apply_load_error(generation, error)
                if scope:
                    self._scan_scope_files(scope, siblings, positions, required_close)
                print(None)
                return
            # A settled first checkout can bypass navigation only after we know
            # whether the whole scope is settled. Pending diffs display immediately.
            scan_first = required_close and settled(workspace) and not workspace.external_delta
            if scope and scan_first:
                self._scan_scope_files(scope, siblings, positions, required_close)
            self._apply_workspace(
                generation,
                requested,
                workspace,
                restore=matching_position(positions, workspace),
                session_index=session_index,
                continue_published=advance_summary(workspace, summary_action),
            )
            if scope and not scan_first:
                self._scan_scope_files(scope, siblings, positions, required_close)
            print(None)

        self._submit(work, name="phrase-automation-review-initial-load")
        print(None)

    def _queue_load(self, path: str | Path) -> None:
        """Load the selected checkout on a worker.

        Parameters: self - review controller; path - target checkout.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} path={path}")
        self._completion_without_review = False
        self._generation += 1
        generation = self._generation
        completion_review = self._completion_review

        def work() -> None:
            """Run the scheduled review operation away from the input thread.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            positions = saved_positions(self.state_store, "task" if completion_review else "working")
            requested = Path(path).resolve()
            try:
                workspace = (
                    self.repository.load_completion_workspace(requested)
                    if completion_review
                    else self.repository.load_workspace(requested)
                )
            except Exception as error:  # worker boundary; error is surfaced in UI/log
                self._apply_load_error(generation, error)
                print(None)
                return
            self._apply_workspace(
                generation, requested, workspace, restore=matching_position(positions, workspace),
            )
            print(None)

        self._submit(work, name="phrase-automation-review-load")
        print(None)

    def _queue_unpushed_load(self, candidate: UnpushedPushCandidate | LocalRange) -> None:
        """Load a pinned outgoing or local branch diff on a background worker.

        Parameters: self - review controller; candidate - selected committed review range.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
        self._completion_without_review = False
        self._generation += 1
        generation = self._generation

        def work() -> None:
            """Load and publish the reviewed commit range.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                requested = Path(candidate.repo_path).resolve()
                ref = {"head_ref": candidate.review_head} if candidate.review_head else {}
                workspace = self.repository.load_unpushed_workspace(
                    requested,
                    branch=candidate.branch_name,
                    base_ref=candidate.review_base,
                    **ref,
                )
            except Exception as error:
                self._apply_load_error(generation, error)
                print(None)
                return
            positions = saved_positions(self.state_store, "push")
            self._apply_workspace(
                generation, requested, workspace, restore=matching_position(positions, workspace),
            )
            print(None)

        self._submit(work, name="phrase-automation-push-review-load")
        print(None)

    def _apply_workspace(
        self,
        generation: int,
        requested: Path,
        workspace: ReviewWorkspace,
        *,
        restore: ReviewPosition | None = None,
        session_index: int | None = None,
        continue_published: bool = False,
    ) -> None:
        """Display the selected worktree.
        Parameters: self - controller; generation - request; requested - path; workspace - diff; restore - position; session_index - selected session;
            continue_published - advance past revalidated published history.
        Returns: None.
        """
        print(f"{self=} {generation=} {requested=} workspace={workspace.root} {restore=} {session_index=} {continue_published=}")
        baseline = None
        push_candidate = None
        if workspace.reviewed_head and not workspace.files and self.job_coordinator is not None:
            push_candidate = approved_session_delivery(workspace.root, workspace.reviewed_head)
        if isinstance(self.repository, GitReviewRepository) and workspace.files:
            try:
                baseline = editor_changes.capture(workspace.root)
            except Exception as error:
                self._apply_load_error(generation, error)
                print(None)
                return
        with self._lock:
            if generation != self._generation or not self.active:
                print(None)
                return
            self._baseline = baseline
            self._edits = None
            if session_index is not None:
                self.session_index = session_index
                session = self.sessions[session_index]
                if session.review_worktrees and str(requested) in session.review_worktrees:
                    self.sessions[session_index] = replace(session, project_path=str(requested))
            if self._completion_review:
                if self._scope is not None:
                    if requested in self._scope.published and workspace.files:
                        self._accepted_worktrees.discard(str(requested))
                    self._scope.index(requested, workspace)
                workspace = replace(
                    workspace,
                    worktrees=self._task_review_worktrees(workspace),
                )
            self.workspace = workspace
            self._warm_visual_cache()
            self.loading = False
            self.message = ""
            self.worktree_index = next(
                (i for i, item in enumerate(workspace.worktrees) if item.path == requested),
                next((i for i, item in enumerate(workspace.worktrees) if item.path == workspace.root), 0),
            )
            self.file_index = 0
            self.line_index = 0
            if (self._required_close and self._completion_review and settled(workspace)
                    and self._advance_settled_workspace(workspace, push_candidate, continue_published)):
                print(None)
                return
            if self._push_review and self._session_plan:
                patch = self._session_plan.patches[self._session_plan.index]
                if patch.candidate == self._push_candidate:
                    if patch.position:
                        restore = matching_position((patch.position,), workspace)
                    self.confirm_accept = patch.ready and restore is not None
                    self._push_review_notified = patch.notified
                    # A save while viewing another checkout still needs the editor check.
                    self._baseline = patch.baseline or baseline
            if self._completion_review and self._multiple_cli_worktrees() and self._scope_progress is not None:
                saved = self._scope_progress.pop(requested, None)
                if saved:
                    restore = matching_position((saved,), workspace)
                    if restore is None and self._accepted_worktrees is not None:
                        self._accepted_worktrees.discard(str(requested))
            if restore and restore.worktree_path == str(workspace.root):
                self._restore_file_position(workspace, restore)
            # A matching Git approval survives a missing or partial cursor cache.
            if self._push_review and already_reviewed(self._push_candidate):
                self.reviewed_files = {file.path for file in workspace.files}
                self.confirm_accept = True
                self.message = "Already reviewed · confirm publication"
            self._mark_current_page_visited()
            self._present()
        self._log(
            "loaded",
            worktree=str(requested),
            files=len(workspace.files),
            deleted_files=sum(file.status == "deleted" for file in workspace.files),
        )
        print(None)

    def _restore_file_position(self, workspace: ReviewWorkspace, restore: ReviewPosition) -> None:
        """Restore file checks, valid pages and cursor for the matching snapshot.
        Parameters: self - review controller; workspace - loaded patch; restore - verified cursor.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} workspace={workspace.root} restore={restore}")
        if restore.mode and restore.page_size != self._visible_diff_rows():
            restore = replace(restore, visited_pages=())
        if restore.mode:
            self.confirm_accept = bool(workspace.files) and all(
                file.path in restore.reviewed_files for file in workspace.files
            )
        self.reviewed_files = set(restore.reviewed_files)
        restored_pages = {path: set(pages) for path, pages in restore.visited_pages}
        self.visited_pages = {
            file.path: {
                page
                for page in restored_pages.get(file.path, set())
                if 0 <= page < self._page_count(file)
            }
            for file in workspace.files
            if file.path in restored_pages
        }
        # Positions saved before page tracking only carried a reviewed
        # file set. Treat those files as fully seen so the additive
        # state format never revokes an earlier completed review.
        for file in workspace.files:
            if (
                file.path in self.reviewed_files
                and file.path not in self.visited_pages
            ):
                self.visited_pages[file.path] = set(
                    range(self._page_count(file))
                )
        file_index = next(
            (i for i, item in enumerate(workspace.files) if item.path == restore.file_path),
            None,
        )
        if file_index is not None:
            self.file_index = file_index
            self.line_index = min(
                restore.line_index,
                max(len(workspace.files[file_index].lines) - 1, 0),
            )
        print(None)

    def _advance_settled_workspace(
        self, workspace: ReviewWorkspace, push_candidate: UnpushedPushCandidate | None,
        continue_published: bool,
    ) -> bool:
        """Keep import summaries and published history selectable before moving to the next task or confirmation.

        Parameters: self - review controller; workspace - verified clean checkout;
            push_candidate - previously approved delivery; continue_published - skip this revalidated summary.
        Returns: whether the next checkout started loading.
        """
        print(f"self={object.__repr__(self)} workspace={workspace.root} "
              f"push_candidate={push_candidate.repo_path if push_candidate else None} "
              f"continue_published={continue_published}")
        session = self.sessions[self.session_index]
        if not continue_published and workspace.external_delta and self._multiple_cli_worktrees():
            print(False)
            return False
        if not continue_published and self._scope and self._scope.offer_history(
            workspace.root, session.review_worktrees or (), self._accepted_worktrees or set(),
        ):
            print(False)
            return False
        advanced = self._continue_scoped_worktree_review(session)
        if not advanced:
            label = completion_label(workspace)
            self.pending_completion = (session.note_id, workspace.review_base, "", label)
            if self._window_action == WINDOW_ACTION_COMPLETE:
                self._close_push_candidate = push_candidate
                self._close_push_reviewed = push_candidate is not None
            self.message = self._close_confirmation_text(session)
        print(advanced)
        return advanced

    def _task_review_worktrees(
        self, workspace: ReviewWorkspace
    ) -> tuple[WorktreeInfo, ...]:
        """Limit completion navigation to checkouts belonging to the selected tasks.

        Parameters: self - review controller; workspace - currently loaded checkout and its siblings.
        Returns: exact task worktrees for the navigation bar.
        """
        print(f"self={object.__repr__(self)} workspace.root={workspace.root}")
        if self.sessions and self.sessions[self.session_index].review_worktrees:
            paths = self.sessions[self.session_index].review_worktrees
            result = tuple(
                WorktreeInfo(Path(path), workspace.branch if Path(path) == workspace.root else Path(path).name)
                for path in paths
            )
            print(result)
            return result
        registered = {
            item.path.resolve(): item
            for item in workspace.worktrees
        }
        task_worktrees: list[WorktreeInfo] = []
        seen: set[Path] = set()
        for session in self.sessions:
            session_path = Path(session.project_path).resolve()
            containing = [
                path
                for path in registered
                if session_path == path or session_path.is_relative_to(path)
            ]
            worktree_path = (
                max(containing, key=lambda path: len(path.parts))
                if containing
                else session_path
            )
            if worktree_path in seen:
                continue
            seen.add(worktree_path)
            task_worktrees.append(
                registered.get(worktree_path)
                or WorktreeInfo(worktree_path, worktree_path.name or str(worktree_path))
            )
        result = tuple(task_worktrees) or (WorktreeInfo(workspace.root, workspace.branch),)
        print(result)
        return result

    def _apply_load_error(self, generation: int, error: Exception) -> None:
        """Report a load failure and retain the explicit skip gate for stack sessions.

        Parameters: self - review controller; generation - request being loaded;
            error - exception from the review worker.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} generation={generation} error={error}")
        with self._lock:
            if generation != self._generation or not self.active:
                print(None)
                return
            self.loading = False
            self.workspace = None
            self.message = f"Could not load worktree: {error}"
            if isinstance(error, CompletionReviewUnavailableError):
                self._completion_without_review = True
                session = self.sessions[self.session_index] if self.sessions else None
                if self._completion_review and not self._required_close and session is not None and session.note_id:
                    self.pending_completion = (
                        session.note_id, "", "No Git review performed", "Not reviewed",
                    )
                    self.message = (
                        f"{error}\nNo Git review performed; nothing committed or pushed.\n"
                        f"Move “{session.task_description or session.project_name}” to Done anyway?\n"
                        "Enter = move to Done (closes its tmux session) · Esc = cancel"
                    )
                    self._log("completion_without_review_offered", note_id=session.note_id,
                              reason=str(error))
            self._present()
        self._log("load_failed", error=str(error), level="warn")
        print(None)

    def _switch_session(self, offset: int) -> None:
        """Select another live session and load its checkout.

        Parameters: self - review controller; offset - signed selection step.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} offset={offset}")
        if len(self.sessions) < 2:
            print(None)
            return
        self._stage_current_review()
        self.session_index = (self.session_index + offset) % len(self.sessions)
        self.confirm_accept = False
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self.loading = True
        self.workspace = None
        self.message = "Loading session worktree diff…"
        self._present()
        self._queue_load(self.sessions[self.session_index].project_path)
        print(None)

    def _multiple_cli_worktrees(self) -> bool:
        """Check whether the current CLI owns multiple selectable ranges.
        Parameters: self - review controller.
        Returns: whether Ctrl arrows should switch checkouts.
        """
        print(f"self={object.__repr__(self)}")
        if self._push_review:
            result = bool(self._session_plan and len(self._session_plan.patches) > 1)
        else:
            result = bool(self._completion_review and self.sessions and
                          len(self.sessions[self.session_index].review_worktrees or ()) > 1)
        result = result and not self._edits
        print(result)
        return result

    def _navigation_hint(self) -> str:
        """Show the Ctrl arrow action for the current review.
        Parameters: self - review controller.
        Returns: navigation legend.
        """
        print(f"self={object.__repr__(self)}")
        result = REVIEW_NAVIGATION
        if self._multiple_cli_worktrees():
            result = result.replace("Ctrl+↑/↓ ×10", "Ctrl+↑/↓ worktrees")
        print(result)
        return result

    def _stage_current_review(self) -> ReviewPosition | None:
        """Hand off progress for the next load worker without input-thread I/O.

        Parameters: self - controller before changing checkout.
        Returns: captured position or None if no review can be saved.
        """
        print(f"self={object.__repr__(self)}")
        position = None if self._edits else self._position()
        if position and isinstance(self.state_store, ReviewStateStore):
            self.state_store.stage(position)
        print(position)
        return position

    def _remember_scoped_review(self, position: ReviewPosition | None) -> None:
        """Keep the current task checklist visible in the worktree sidebar.

        Parameters: self - review controller; position - outgoing checkout selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} position={position}")
        if position and self._scope_progress is not None:
            self._scope_progress[Path(position.worktree_path)] = position
        print(None)

    def _switch_worktree(self, offset: int) -> None:
        """Select a linked checkout and schedule its diff.
        Parameters: self - review controller; offset - signed movement in checkout order.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} offset={offset}")
        if self._push_review:
            if self._multiple_cli_worktrees():
                position = self._stage_current_review()
                plan = self._session_plan
                if self.workspace is not None:
                    plan.patches[plan.index].baseline = self._baseline
                    plan.remember(self._push_candidate, self.workspace, position,
                                  self.confirm_accept, self._push_review_notified)
                self._load_push_candidate(*plan.select(offset), reopen=False)
            print(None)
            return
        scoped = self._multiple_cli_worktrees()
        if scoped:
            self._remember_scoped_review(self._stage_current_review())
            session = self.sessions[self.session_index]
            paths = session.review_worktrees
            self.worktree_index = (paths.index(session.project_path) + offset) % len(paths)
            target = paths[self.worktree_index]
            self.sessions[self.session_index] = replace(session, project_path=target)
        elif self.workspace and len(self.workspace.worktrees) > 1:
            self._stage_current_review()
            worktrees = self.workspace.worktrees
            self.worktree_index = (self.worktree_index + offset) % len(worktrees)
            target = worktrees[self.worktree_index].path
        else:
            print(None)
            return
        self.confirm_accept = False
        self.workspace = None
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self._review_notice = ""
        self.loading = True
        self.message = "Loading linked worktree diff…"
        self._present()
        if self._required_close and scoped:
            self._queue_initial_load(resume=False, summary_action="browse")
        else:
            self._queue_load(target)
        print(None)

    def _advance_completed_worktree(self) -> bool:
        """Leave a fully checked worktree when another remains to review.

        Parameters: self - review controller with the current worktree confirmed.
        Returns: whether a transition to the next worktree was started.
        """
        print(f"self={object.__repr__(self)}")
        if self._edits or not self._multiple_cli_worktrees():
            print(False)
            return False
        if self._push_review:
            if isinstance(self._push_candidate, LocalRange):
                self._switch_worktree(1)
                print(True)
                return True
            self._check_push_approval(push=True)
            print(True)
            return True
        session = self.sessions[self.session_index]
        accepted = self._accepted_worktrees or set()
        current = str(self.workspace.root) if self.workspace else ""
        remaining = [
            path for path in (session.review_worktrees or ())
            if path not in accepted and path != current
        ]
        if not remaining:
            print(False)
            return False
        self._accept()
        print(True)
        return True

    def _advance_or_accept(self) -> None:
        """Review one fully seen file and advance to the next unchecked file.

        Parameters: self - review controller with the current file selection.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if self.workspace is None or not self.workspace.files:
            print(None)
            return
        if self.confirm_accept:
            self._advance_completed_worktree()
            print(None)
            return
        if not self._current_file_pages_complete():
            self._show_next_unvisited_page()
            print(None)
            return

        current = self._file()
        self.reviewed_files.add(current.path)
        self._log("file_reviewed", path=current.path, push_review=self._push_review)
        files = self.workspace.files
        indices = (*range(self.file_index + 1, len(files)), *range(self.file_index))
        next_file = next((index for index in indices if files[index].path not in self.reviewed_files), None)
        if next_file is None:
            self.confirm_accept = True
            if self._push_review and not self._edits:
                self._check_push_approval(push=False)
        else:
            self.file_index = next_file
            self.line_index = 0
            self._mark_current_page_visited()
        self._present()
        print(None)

    def _skip_review(self) -> None:
        """Offer the close confirmation immediately without Git or state-file I/O.

        Parameters: self - the scoped review controller with a selected session.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        session = self.sessions[self.session_index]
        if self.workspace is not None:
            self.sessions[self.session_index] = replace(
                session, project_path=str(self.workspace.root),
            )
        self._generation += 1
        self._completion_without_review = True
        self.pending_completion = (
            session.note_id, "", "No Git review performed", "Review skipped",
        )
        self.workspace = None
        self.confirm_accept = False
        self.accepting = False
        self.loading = False
        self.message = (
            "Review skipped; nothing committed or pushed.\n"
            "Existing checkout changes are left in place.\n"
            f"{self._close_confirmation_text(session)}"
        )
        self._present()
        self._log("review_skipped", note_id=session.note_id, git_work=False)
        print(None)

    def _accept(self) -> None:
        """Verify and accept the current review on a background worker.

        Parameters: self - review controller with the selected workspace.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        session = self.sessions[self.session_index]
        root = self._worktree_path()
        baseline = self._baseline
        full_base = self.workspace.review_base if self.workspace else ""
        accepted = self._position()
        reviewed_snapshot = self.workspace.snapshot if self.workspace is not None else ""
        reviewed_files = self.workspace.files if self.workspace is not None else ()
        completion_review = self._completion_review
        required_close = self._required_close
        offer_push = required_close and self._window_action == WINDOW_ACTION_COMPLETE
        generation = self._generation
        self.accepting = True
        self.confirm_accept = False
        self.message = (
            "Verifying the reviewed task diff…"
            if completion_review
            else "Qwen is generating a conventional commit message…"
        )
        self._present()

        def work() -> None:
            """Recheck the reviewed content and report acceptance.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            note_completed = False
            note_error = ""
            result_label = "Committed"
            try:
                if baseline and self._redirect_saved_changes(generation, baseline):
                    print(None)
                    return
                refreshed = (
                    self.repository.load_completion_workspace(root, base_ref=full_base)
                    if full_base else self._load_selected_review(root, completion_review, required_close)
                )
                if reviewed_snapshot and (
                    refreshed.snapshot != reviewed_snapshot or (required_close and refreshed.files != reviewed_files)
                ):
                    self._apply_review_refresh(
                        root,
                        refreshed,
                        "Worktree changed during review; the diff was refreshed. Review it again before accepting.",
                    )
                    print(None)
                    return
                dirty = self.repository.load_workspace(root)
                if (completion_review or full_base) and not dirty.files:
                    commit, subject = self.repository.head_identity(root)
                    result_label = "Reviewed"
                else:
                    diff = self.repository.diff_for_commit_message(root)
                    subject = self.commit_message_generator.generate(root, diff)
                    commit = self.repository.commit_all(
                        root,
                        subject,
                        expected_snapshot=refreshed.snapshot or None,
                    )
            except WorktreeChangedError as error:
                try:
                    refreshed = self._load_selected_review(root, completion_review, required_close)
                except Exception as reload_error:
                    self._apply_accept_error(reload_error)
                    print(None)
                    return
                self._apply_review_refresh(root, refreshed, str(error))
                print(None)
                return
            except Exception as error:  # Git/Qwen boundary; changes remain retryable
                self._apply_accept_error(error)
                print(None)
                return
            if accepted is not None and isinstance(self.state_store, ReviewStateStore):
                try:
                    if session.review_worktrees and completion_review and not dirty.files:
                        # Enter may advance to another checkout before the user closes the task.
                        self.state_store.save(accepted)
                    else:
                        self.state_store.discard(accepted)
                except OSError as error:
                    self._log("state_clear_failed", error=str(error), level="warn")
            if (session.note_id or required_close) and self._confirm_completion:
                # Scoped entry (F4 / notes-menu Right): completing the feature
                # also closes its tmux session, so ask before moving it to Done.
                push_candidate, push_reviewed = (
                    self._approved_close_delivery(root, refreshed.files) if offer_push else (None, False)
                )
                self._apply_accept_pending(
                    session,
                    commit,
                    subject,
                    result_label=result_label,
                    generation=generation,
                    push_candidate=push_candidate,
                    push_reviewed=push_reviewed,
                )
                print(None)
                return
            if session.note_id and session.review_worktrees is None:
                if self.job_coordinator is not None:
                    with self._lock:
                        self._queue_note_completion(
                            [session.note_id], session.task_description or session.project_name,
                        )
                    print(None)
                    return
                try:
                    note_completed = bool(self.complete_note(session.note_id))
                except Exception as error:  # Commit already exists; report note failure accurately
                    note_error = str(error)
                    self._log("note_completion_failed", error=note_error, level="warn")
            self._apply_accept_success(
                commit,
                subject,
                linked_note=bool(session.note_id and session.review_worktrees is None),
                note_completed=note_completed,
                note_error=note_error,
            )
            print(None)

        self._submit(work, name="phrase-automation-review-accept")
        self._log("accept_started", worktree=str(root), note_id=session.note_id)
        print(None)

    def _approved_close_delivery(
        self, root: Path, reviewed_files: tuple[DiffFile, ...],
    ) -> tuple[UnpushedPushCandidate | None, bool]:
        """Match a reviewed close diff to an immutable default-branch delivery.

        Parameters: self - review controller; root - selected checkout;
            reviewed_files - exact diff files accepted in the close review.
        Returns: the pinned push candidate, if available, and whether its complete diff was reviewed.
        """
        print(f"self={object.__repr__(self)} root={root} reviewed_files={len(reviewed_files)}")
        result = (None, False)
        try:
            candidates = build_session_review_candidates((root,))
            if candidates and candidates[0].delivery_repo:
                candidate = candidates[0]
                committed = self.repository.load_unpushed_workspace(
                    root, branch=candidate.branch_name, base_ref=candidate.review_base,
                    head_ref=candidate.review_head,
                )
                approved = all(file in reviewed_files for file in committed.files)
                if approved and candidate.delivery_head:
                    self._record_delivery_review(candidate)
                result = (candidate, approved)
        except (OSError, RuntimeError) as error:
            self._log("close_push_candidate_unavailable", error=str(error), level="warn")
        print(result)
        return result

    def _side_push_hint(self) -> str:
        """Return the separate push control when a target and job panel exist."""
        if self._completion_without_review or not self._window_action_allows_push():
            return ""
        target = self._vibe_push_session if self._vibe_confirm_ui else (
            self.sessions[self.session_index] if self.sessions else None
        )
        return "P = push committed changes · " if target and self.job_coordinator else ""

    def _window_action_allows_push(self) -> bool:
        """Check whether the current menu permits a side push.

        Parameters: self - review controller with the current menu state.
        Returns: whether the menu's P action is available.
        """
        print(f"self={object.__repr__(self)}")
        result = not self._required_close and (
            not self._vibe_confirm_ui or WINDOW_NOTE_ACTION_SPECS[self._window_action].allows_push
        )
        print(result)
        return result

    def _start_side_push(self) -> RouteDecision:
        """Prepare one session checkout's push off-thread; never complete its note.

        Called with the controller lock held. Vibe P explicitly approves a push;
        non-vibe P opens the shared upstream-diff reviewer even for private repos.
        Missing upstreams are reported, never invented. Esc invalidates the scan.
        """
        if self._completion_without_review or not self._window_action_allows_push():
            return False, None, None
        session = self._vibe_push_session if self._vibe_confirm_ui else (
            self.sessions[self.session_index] if self.sessions else None
        )
        if session is None or self.job_coordinator is None:
            return False, None, None
        path = str(self.workspace.root) if self.workspace else session.project_path
        vibe = bool(_classify_vibe([session], self.vibe_project_names)[0])
        self._generation += 1
        generation = self._generation
        self.loading = True
        self.message = f"Preparing push for {path}…\nEsc = cancel"
        self._present()
        self._log("side_push_requested", path=path, vibe=vibe)

        def prepare() -> None:
            try:
                count = compute_unpushed_count(path)
                if count is None:
                    raise RuntimeError("Checkout or upstream unavailable; configure its upstream before pushing.")
                if count == 0:
                    raise RuntimeError("No unpushed commits in this checkout. Uncommitted changes are not pushed.")
                plan = build_unpushed_push_plan(
                    [(session.project_name, path, count)], logger=self.logger,
                )
                if len(plan.candidates) != 1:
                    raise RuntimeError("Unable to prepare this checkout for push.")
                candidate = plan.candidates[0]
                with self._lock:
                    if not self.active or generation != self._generation:
                        return
                    self.loading = False
                    if vibe:
                        self.close()
                        self._queue_side_push(candidate)
                    else:
                        origin_close = self._completion_on_close
                        self.open_for_unpushed_project(
                            candidate,
                            on_push=self._queue_side_push,
                            on_reviewed=lambda item: None,
                            on_close=origin_close or (lambda: None),
                        )
            except Exception as error:
                with self._lock:
                    if self.active and generation == self._generation:
                        self.loading = False
                        self.message = f"Push not started: {error}\n{self._side_push_hint()}Enter = continue completion · Esc = close"
                        self._present()
                self._log("side_push_prepare_failed", path=path, error=str(error), level="warn")

        self._submit(prepare, name="phrase-automation-side-push-prepare")
        return False, None, None

    def _queue_side_push(self, candidate: UnpushedPushCandidate) -> None:
        """Queue an explicitly approved checkout on the shared corner job panel.

        Parameters: self - review controller; candidate - explicitly approved checkout or delivery.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate}")
        coordinator = self.job_coordinator
        if coordinator is None:
            print(None)
            return

        def work(progress) -> None:
            """Publish the explicitly approved target.

            Parameters: progress - progress reporting callback.
            Returns: None.
            """
            print(f"progress={progress}")
            progress(10, f"Pushing {candidate.identity}…")
            if candidate.delivery_repo:
                detail = request_review_push(candidate)
                progress(100, detail)
                if detail.startswith("Queued"):
                    self.refresh_queued_review_hint(candidate.delivery_repo, waiting=detail)
                print(None)
                return
            results = push_unpushed_repos((candidate,), logger=self.logger)
            if not results or not all(ok for _path, ok, _detail in results):
                detail = next((detail for _path, ok, detail in results if not ok), "No push result")
                raise RuntimeError(detail)
            progress(100, "Pushed; task remains in progress")
            self._log("side_push_done", path=candidate.repo_path)
            print(None)

        def enqueue() -> None:
            """Post the approved push to the background job coordinator.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                coordinator.enqueue(kind=KIND_REPO_PUSH, label=candidate.identity, work=work)
                self._log("side_push_queued", path=candidate.repo_path)
            except Exception as error:
                self._log("side_push_enqueue_failed", error=str(error), level="warn")
            print(None)

        self._submit(enqueue, name="phrase-automation-side-push-enqueue")
        print(None)

    def _open_close_side_review(
        self, candidate: UnpushedPushCandidate, *, close_after: bool = False,
    ) -> None:
        """Review one delivery and resume the original close prompt on exit.

        Parameters: self - review controller; candidate - pinned delivery to review;
            close_after - complete the original task after approving this patch.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate} close_after={close_after}")
        resume = self._push_on_close if self._push_review else None
        pending = self.pending_completion if self._required_close else None
        if pending is not None:
            session = self.sessions[self.session_index]
            origin_close = self._completion_on_close
            origin_action = self._window_action
            original_push = self._close_push_candidate
            original_reviewed = self._close_push_reviewed

            def resume_confirmation() -> None:
                """Restore only the initiating session's pending confirmation.

                Parameters: none.
                Returns: None.
                """
                print("parameters=none")
                with self._lock:
                    if not self.active and not self.preparing_open:
                        self.active = True
                        self.sessions = [session]
                        self.session_index = 0
                        self.workspace = None
                        self._required_close = True
                        self._completion_review = True
                        self._confirm_completion = True
                        self._completion_on_close = origin_close
                        self._window_action = origin_action
                        self.pending_completion = pending
                        _, commit, subject, label = pending
                        self._close_push_candidate = original_push
                        self._close_push_reviewed = original_reviewed
                        self.loading = False
                        self.message = f"✓ {label} {commit[:12]}\n{subject}\n{self._close_confirmation_text(session)}"
                        self._present(reopen=True)
                print(None)

            resume = resume_confirmation

        def push_and_resume(reviewed: UnpushedPushCandidate) -> None:
            """Queue the selected delivery and restore the pending prompt.

            Parameters: reviewed - delivery approved in the side review.
            Returns: None.
            """
            print(f"reviewed={reviewed}")
            if close_after and pending is not None:
                with self._lock:
                    self._queue_note_completion(
                        [session.note_id], session.task_description or session.project_name,
                        tmux_name=session.tmux_name, push_candidate=reviewed,
                    )
            else:
                self._queue_side_push(reviewed)
                if resume is not None:
                    resume()
            print(None)

        self.open_for_unpushed_project(
            candidate, on_push=push_and_resume,
            on_reviewed=self._record_delivery_review, on_close=resume or (lambda: None),
            closes_task=close_after and pending is not None,
        )
        print(None)

    def _record_delivery_review(self, candidate: UnpushedPushCandidate) -> None:
        """Record completed review and wake any already-authorized push.

        Parameters: self - review controller; candidate - reviewed delivery.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate}")

        def work() -> None:
            """Persist approval and recheck blocked requests.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            if record_default_review(candidate):
                published = advance_review_push_queue(candidate.delivery_repo)
                self.refresh_queued_review_hint(candidate.delivery_repo, published=bool(published))
            print(None)

        if candidate.delivery_head:
            self._submit(work, name="phrase-automation-save-delivery-review")
        print(None)

    def refresh_queued_review_hint(
        self, primary: str, *, waiting: str = "", published: bool = False, runner=subprocess.run,
    ) -> None:
        """Show the first blocker after a push request or a completed review.

        Parameters: self - controller; primary - owning checkout; waiting - queue result;
            published - whether a push succeeded; runner - Git subprocess runner.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} primary={primary} waiting={waiting} published={published} runner={runner}")
        panel = getattr(self.job_coordinator, "panel", None)
        if panel is not None:
            panel.sync_review_push(primary)
        hint = self.queued_review_hint
        if hint is not None:
            candidate = next_queued_review(primary, runner=runner)
            if candidate is not None:
                summary = candidate.commits[0].subject if candidate.commits else candidate.branch_name
                hint.show(
                    f"Push queued · next review for {candidate.display_target}\n"
                    f"{candidate.project_name} · {summary}\n{candidate.repo_path}",
                    candidate,
                )
            elif waiting or published:
                hint.show(waiting or f"Queued push published · {Path(primary).name}", None)
        print(None)

    def handle_queued_review_hint(self, code: int, *, allow_open: bool = True) -> bool:
        """Dismiss a hint or open its current blocker when the keyboard is available.

        Parameters: self - controller; code - unmodified key press;
            allow_open - whether surrounding UI permits opening a review.
        Returns: whether the hint consumed F5.
        """
        print(f"self={object.__repr__(self)} code={code} allow_open={allow_open}")
        from ..hotkey.notes_keymap import QUEUED_REVIEW_OPEN_KEYCODE

        hint = self.queued_review_hint
        if hint is not None and code == ecodes.KEY_ESC:
            hint.dismiss()
        elif hint is not None and code == QUEUED_REVIEW_OPEN_KEYCODE and allow_open:
            with self._lock:
                can_open = not self.preparing_open and (
                    not self.active or self._push_review_ready() or self.pending_completion is not None
                ) and not (self.active and (self.loading or self.accepting))
                candidate = hint.take() if can_open else None
                generation = self._generation
            if candidate is not None:
                self._submit(
                    partial(self._open_queued_review, candidate, generation),
                    name="phrase-automation-open-queued-review",
                )
                print(True)
                return True
        print(False)
        return False

    def _open_queued_review(self, hinted: UnpushedPushCandidate, generation: int) -> None:
        """Recheck the blocker and open its exact range after explicit F5.

        Parameters: self - controller; hinted - selected blocker; generation - originating UI state.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} hinted={hinted} generation={generation}")
        candidate = next_queued_review(hinted.delivery_repo)
        with self._lock:
            still_current = generation == self._generation
        if still_current and candidate is not None and candidate.delivery_head == hinted.delivery_head:
            self.focus_queued_review(candidate)
            with self._lock:
                if generation == self._generation:
                    self._open_close_side_review(candidate)
        elif still_current and candidate is not None:
            self.refresh_queued_review_hint(hinted.delivery_repo)
        print(None)

    def focus_queued_review(self, candidate: UnpushedPushCandidate) -> None:
        """Focus the unique live terminal for the selected checkout, when available.

        Parameters: self - controller; candidate - exact blocker and worktree.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate}")
        self._focus_agent(Path(candidate.repo_path), "")
        print(None)

    def _focus_agent(self, root: Path, preferred: str, *, frame: str = "") -> bool:
        """Activate a live owner of the displayed checkout without title matching.
        Parameters: self - review controller; root - displayed Git root; preferred - selected tmux identity; frame - exact ACC review source.
        Returns: whether the matching terminal was activated.
        """
        print(f"{self=} {root=} {preferred=} {frame=}")
        from ..notes.workspace_monitor_placement import activate_window
        from ..notes.workspace_runtime import resolve_tmux_kitty_platform_window_id

        name = frame
        if not name:
            path = root.resolve()
            names = {
                session.tmux_name for session in self.session_provider()
                if session.tmux_name.startswith("acc-") and any(
                    Path(checkout).resolve() == path for checkout in (
                        session.review_worktrees if session.review_worktrees is not None
                        else (session.project_path,) if session.project_path else ()
                    )
                )
            }
            name = preferred if preferred in names else ""
            if not preferred and len(names) == 1:
                name = next(iter(names))
        window = name and resolve_tmux_kitty_platform_window_id(name, logger=self.logger)
        focused = bool(window and activate_window(str(window), logger=self.logger))
        print(focused)
        return focused

    def _jump_to_agent(self) -> None:
        """Release keyboard capture for prompting and restore review on failure.
        Parameters: self - controller with an active file.
        Returns: None.
        """
        print(f"{self=}")
        root = self.workspace.root
        preferred = self.sessions[self.session_index].tmux_name if self.sessions else ""
        frame = self._session_plan.tmux_name if self._push_review and self._session_plan else ""
        generation = self._generation
        self._suspended_generation = generation
        self.active = False
        self._present(visible=False)

        def work() -> None:
            """Resolve the live window off the input thread.
            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            try:
                focused = self._focus_agent(root, preferred, frame=frame)
            except Exception:
                focused = False
            with self._lock:
                if not focused and self._suspended_generation == generation == self._generation:
                    self._review_notice = "Cannot focus a unique live agent for this worktree."
                    self.return_to_review()
            print(None)

        self._submit(work, name="review-focus-agent")
        print(None)

    def _request_unpushed_push(self) -> None:
        """Submit only the selected candidate, keeping a continuing batch visible.

        Parameters: self - review controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._notify_unpushed_reviewed()
        candidate = self._push_candidate
        callback = self._push_on_project
        if self._session_plan and len(self._session_plan.patches) > 1 and candidate is not None and callback is not None:
            callback(candidate)
            self._load_push_candidate(*self._session_plan.select(0, submitted=True), reopen=False)
        elif self._batch_position and candidate is not None and callback is not None:
            self.accepting = True
            self._submit(
                partial(self._save_batch_request, self._generation, candidate, self._save_submission, callback),
                name="review-save-request",
            )
        else:
            self._push_on_close = (
                (lambda: callback(candidate))
                if candidate is not None and callback is not None
                else None
            )
            self.close()
        if candidate is not None and callback is not None:
            self._log(
                "unpushed_push_project_requested",
                project=candidate.project_name,
                path=candidate.repo_path,
            )
        print(None)

    def _save_batch_request(self, generation, candidate, save, advance):
        """Hand off to the publisher only after local persistence succeeds.
        Parameters: self - review controller; generation - original review; candidate - submitted range;
            save - optional durable submission callback; advance - schedule publication and the next patch.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} generation={generation} candidate={candidate} save={save} advance={advance}")
        try:
            if save:
                save(candidate)
        except Exception as error:
            with self._lock:
                if generation == self._generation:
                    self.accepting = False
                    self._review_notice = f"Could not save submission: {error}"
                    self._present()
        else:
            with self._lock:
                if generation == self._generation:
                    self.accepting = False
                    advance(candidate)
                    if generation == self._generation:
                        self.close()
        print(None)

    def _push_review_ready(self) -> bool:
        """Return whether the visible committed diff has been fully reviewed."""
        if self.loading or self._push_candidate is None or self.workspace is None:
            return False
        return not self.workspace.files or self.confirm_accept

    def _block_unpushed_push(self) -> None:
        """Keep an early push gesture in the reviewer and explain the gate."""
        self.message = "Review every file with → before pushing."
        self._present()
        self._log(
            "unpushed_push_blocked_unreviewed",
            project=(self._push_candidate.project_name if self._push_candidate else ""),
        )

    def _notify_unpushed_reviewed(self) -> None:
        """Record one completed candidate review exactly once per open."""
        candidate = self._push_candidate
        callback = self._push_on_reviewed
        if self._push_review_notified or candidate is None or callback is None:
            return
        self._push_review_notified = True
        callback(candidate)
        self._log(
            "unpushed_review_completed",
            project=candidate.project_name,
            path=candidate.repo_path,
        )

    def _apply_review_refresh(
        self,
        root: Path,
        workspace: ReviewWorkspace,
        message: str,
    ) -> None:
        """Replace a stale review after concurrent worktree edits are detected."""
        with self._lock:
            if not self.active:
                return
            self.workspace = workspace
            self._warm_visual_cache()
            self.accepting = False
            self.loading = False
            self.confirm_accept = False
            self.reviewed_files.clear()
            self.visited_pages.clear()
            self._review_notice = ""
            self.file_index = 0
            self.line_index = 0
            self.worktree_index = next(
                (i for i, item in enumerate(workspace.worktrees) if item.path == root),
                0,
            )
            self._mark_current_page_visited()
            self.message = message
            self._present()
        self._log("review_refreshed", worktree=str(root), files=len(workspace.files))

    def _continue_scoped_worktree_review(self, session: ReviewSession) -> bool:
        """Load the next edited checkout before offering to close a multi-repo session.

        Parameters: self - review controller; session - selected tracked session.
        Returns: whether another checkout review was opened.
        """
        print(f"self={object.__repr__(self)} session={session}")
        if not session.review_worktrees or self.workspace is None or self._accepted_worktrees is None:
            print(False)
            return False
        self._accepted_worktrees.add(str(self.workspace.root))
        next_path = next((path for path in session.review_worktrees if path not in self._accepted_worktrees), "")
        if not next_path:
            print(False)
            return False
        self._remember_scoped_review(self._position())
        self.confirm_accept = False
        self.sessions[self.session_index] = replace(session, project_path=next_path)
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self.loading = True
        self.workspace = None
        self.message = f"Loading next edited worktree: {next_path}"
        self._present()
        self._queue_initial_load(resume=False)
        print(True)
        return True

    def _apply_accept_pending(
        self,
        session: ReviewSession,
        commit: str,
        subject: str,
        *,
        result_label: str = "Committed",
        generation: int | None = None,
        push_candidate: UnpushedPushCandidate | None = None,
        push_reviewed: bool = False,
    ) -> None:
        """Display the close confirmation for an accepted review.

        Parameters: self - review controller; session - reviewed target;
            commit - accepted revision; subject - commit subject; result_label - acceptance label;
            generation - review request that produced the result, if tracked;
            push_candidate - pinned delivery when available; push_reviewed - whether the delivery diff was reviewed.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} session={session} commit={commit} subject={subject} result_label={result_label} generation={generation} push_candidate={push_candidate} push_reviewed={push_reviewed}")
        with self._lock:
            if not self.active or (generation is not None and generation != self._generation):
                print(None)
                return
            self.accepting = False
            if self._continue_scoped_worktree_review(session):
                print(None)
                return
            self._close_push_candidate = push_candidate
            self._close_push_reviewed = push_reviewed
            # Preserve a manually selected sibling checkout after clearing the
            # diff below, so P cannot accidentally push the original session.
            if self.workspace is not None:
                from dataclasses import replace

                self.sessions[self.session_index] = replace(
                    session, project_path=str(self.workspace.root),
                )
            self.workspace = None
            self.reviewed_files.clear()
            self.visited_pages.clear()
            self._review_notice = ""
            self.pending_completion = (
                session.note_id,
                commit,
                subject,
                result_label,
            )
            self.message = (
                f"✓ {result_label} {commit[:12]}\n{subject}\n"
                f"{self._close_confirmation_text(session)}"
            )
            self._present()
        self._log(
            "accept_pending_completion",
            commit=commit,
            note_id=session.note_id,
        )
        print(None)

    def close_session(self, tmux_name: str) -> bool:
        """Deactivate one explicitly confirmed ACC session.

        Parameters: self - review controller; tmux_name - exact ACC tmux session.
        Returns: whether the session was deactivated.
        """
        print(f"self={object.__repr__(self)} tmux_name={tmux_name}")
        from ..notes.workspace_runtime import deactivate_session_by_id

        result = deactivate_session_by_id(tmux_name, logger=self.logger)
        print(result)
        return result

    def _final_review_push_candidate(self) -> UnpushedPushCandidate | None:
        """Get the delivery that the current final close review can submit.

        Parameters: self - active review controller.
        Returns: the pinned delivery when the push job is available.
        """
        print(f"self={object.__repr__(self)}")
        result = self._close_push_candidate if (
            self._required_close and self.pending_completion is not None
            and self.job_coordinator is not None
        ) else None
        print(result)
        return result

    def _push_from_close_confirmation(
        self, candidate: UnpushedPushCandidate, *, close_after: bool = False,
    ) -> None:
        """Submit a reviewed delivery or show the exact patch for approval.

        Parameters: self - active review controller; candidate - pinned delivery;
            close_after - complete the original task when the request is saved.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate} close_after={close_after}")
        if not self._close_push_reviewed:
            self._open_close_side_review(candidate, close_after=close_after)
        elif close_after:
            session = self.sessions[self.session_index]
            self._queue_note_completion(
                [session.note_id], session.task_description or session.project_name,
                tmux_name=session.tmux_name, push_candidate=candidate,
            )
        else:
            self._queue_side_push(candidate)
        print(None)

    def _close_confirmation_text(self, session: ReviewSession) -> str:
        """Describe closing the selected session or completing its linked task.

        Parameters: self - active review controller; session - selected session.
        Returns: confirmation and cancellation controls.
        """
        print(f"self={object.__repr__(self)} session={session}")
        name = session.task_description or session.project_name
        push_hint = self._side_push_hint()
        candidate = self._final_review_push_candidate()
        if self._window_action != WINDOW_ACTION_COMPLETE:
            spec = WINDOW_NOTE_ACTION_SPECS[self._window_action]
            result = f"{spec.prompt.format(display=name)}\nEnter = confirm and close session · Esc = cancel"
        elif candidate is not None:
            push_action = "push or queue" if self._close_push_reviewed else "review push to"
            close_action = "move to Done and close session" if session.note_id else "close session"
            result = (
                f"Enter = {push_action} {candidate.display_target} and close · P = push only\n"
                f"C = {close_action} · Esc = cancel"
            )
        elif session.note_id:
            result = (
                f"Move “{name}” from In Progress to Done?\n"
                "Enter = move to Done (closes its tmux session) · "
                f"{push_hint}"
                "←/Backspace = keep in progress · Esc = keep & close"
            )
        else:
            result = f"Close “{name}”?\nEnter = close session · {push_hint}Esc = cancel"
        print(result)
        return result

    def _handle_pending_completion_key(self, code: int) -> RouteDecision:
        """Resolve the move-to-Done confirmation shown after a scoped commit.

        Called with the lock held. Enter completes the linked feature on
        a worker; Left/Backspace keeps it in progress and stays open; Esc keeps
        it in progress and closes the overlay.

        Parameters: self - review controller; code - pressed evdev key.
        Returns: key routing decision after confirmation or cancellation.
        """
        print(f"self={object.__repr__(self)} code={code}")
        pending = self.pending_completion
        if pending is None:  # pragma: no cover - guarded by caller
            print(False, None, None)
            return False, None, None
        note_id, commit, subject, result_label = pending
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            session = self.sessions[self.session_index]
            tmux_name = session.tmux_name if self._required_close else ""
            if self._window_action != WINDOW_ACTION_COMPLETE:
                action = self._window_action
                self.pending_completion = None
                self._vibe_confirm_ui = True
                self.accepting = True
                self.message = WINDOW_NOTE_ACTION_SPECS[action].progress.format(display=session.task_description)
                self._present(vibe_confirm=True)
                self._submit(
                    partial(
                        self._run_window_action, [note_id], session.task_description, action,
                        tmux_name=tmux_name,
                    ),
                    name="phrase-automation-reviewed-window-action",
                )
                print(False, None, None)
                return False, None, None
            result = self._complete_scoped_session(
                session, commit=commit, subject=subject, result_label=result_label,
            )
            print(result)
            return result
        if code in (ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE, ecodes.KEY_ESC):
            self.pending_completion = None
            self._close_push_candidate = None
            self.message = (
                f"✓ {result_label} {commit[:12]}\n{subject}\n"
                "Feature kept in In Progress; its session stays live. "
                "Esc closes; Alt+↑/↓ reviews another session."
            )
            self._present()
            self._log("pending_completion_declined", note_id=note_id)
            if code == ecodes.KEY_ESC:
                result = self.close()
                print(result)
                return result
            print(False, None, None)
            return False, None, None
        print(False, None, None)
        return False, None, None

    def _complete_scoped_session(
        self,
        session: ReviewSession,
        *,
        commit: str = "",
        subject: str = "",
        result_label: str = "",
        silent: bool = False,
    ) -> RouteDecision:
        """Complete or close one reviewed session after its confirmation.

        Parameters: self - review controller; session - selected session; commit - reviewed revision;
            subject - review summary; result_label - acceptance label; silent - close without presenting progress or result.
        Returns: key routing decision after scheduling completion or closing.
        """
        print(f"self={object.__repr__(self)} session={session} commit={commit} subject={subject} result_label={result_label} silent={silent}")
        if not session.note_id:
            result = self.close()
            if session.tmux_name.startswith("acc-"):
                self._submit(partial(self.close_session, session.tmux_name), name="review-close-session")
            print(result)
            return result
        tmux_name = session.tmux_name if self._required_close else ""
        if self.job_coordinator is not None:
            result = self._queue_note_completion(
                [session.note_id], session.task_description or session.project_name,
                tmux_name=tmux_name,
            )
            print(result)
            return result
        self.pending_completion = None
        if silent:
            result = self.close()
        else:
            self.accepting = True
            self.message = "Moving the feature to Done…"
            self._present()
            result = (False, None, None)
        self._submit(
            lambda: self._complete_pending_note(
                session.note_id,
                commit,
                subject,
                result_label=result_label,
                tmux_name=tmux_name,
            ),
            name="phrase-automation-review-complete-note",
        )
        self._log("pending_completion_confirmed", note_id=session.note_id)
        print(result)
        return result

    def _queue_note_completion(
        self, note_ids: list[str], display: str, *, tmux_name: str = "",
        push_candidate: UnpushedPushCandidate | None = None,
    ) -> RouteDecision:
        """Release review input and enqueue confirmed notes in the shared panel.

        Called with the controller lock held. Enqueue/panel I/O runs on a
        worker. Jobs capture only their note ids and never repaint or reset a
        later review. Duplicate confirmations share the existing in-flight job.

        Parameters: self - review controller; note_ids - confirmed notes;
            display - job label; tmux_name - captured reviewed terminal, if known;
            push_candidate - optional approved delivery to persist before closing.
        Returns: key routing decision after scheduling completion.
        """
        print(f"self={object.__repr__(self)} note_ids={note_ids} display={display} tmux_name={tmux_name} push_candidate={push_candidate}")
        coordinator = self.job_coordinator
        assert coordinator is not None
        pending = [note_id for note_id in dict.fromkeys(note_ids) if (note_id or tmux_name) not in self._completion_jobs]
        self._completion_jobs.update(note_id or tmux_name for note_id in pending)
        self.pending_completion = None
        self.pending_vibe_complete = None
        self.accepting = False
        if self.active:
            self.close()

        def enqueue() -> None:
            """Enqueue each confirmed note without waiting on the input thread.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            for note_id in pending:
                def work(progress, target=note_id) -> None:
                    """Complete one note and close its chosen session.

                    Parameters: progress - progress callback; target - confirmed note.
                    Returns: None.
                    """
                    print(f"progress={progress} target={target}")
                    try:
                        waiting = request_review_push(push_candidate, publish=False) if push_candidate else ""
                        if target:
                            progress(10, "Backing up notes and moving task to Done…")
                            if not self._apply_confirmed_note(WINDOW_ACTION_COMPLETE, target, tmux_name):
                                raise RuntimeError("Task is no longer in In Progress")
                        elif not self.close_session(tmux_name):
                            raise RuntimeError("The reviewed session could not be closed")
                        self._log("completion_job_done", note_id=target, tmux_name=tmux_name)
                        if waiting.startswith("Queued") and push_candidate is not None:
                            primary = push_candidate.delivery_repo
                            published = advance_review_push_queue(primary)
                            self.refresh_queued_review_hint(primary, waiting="" if published else waiting)
                        progress(100, "Moved to Done" if target else "Session closed")
                    finally:
                        with self._lock:
                            self._completion_jobs.discard(target or tmux_name)
                    print(None)

                try:
                    coordinator.enqueue(kind=KIND_TASK_COMPLETE, label=display, work=work)
                except Exception as error:
                    with self._lock:
                        self._completion_jobs.discard(note_id or tmux_name)
                    self._log("completion_enqueue_failed", note_id=note_id, error=str(error), level="warn")
            print(None)

        self._submit(enqueue, name="phrase-automation-review-queue-completion")
        self._log("completion_jobs_requested", count=len(pending))
        print(False, None, None)
        return False, None, None

    def _complete_pending_note(
        self,
        note_id: str,
        commit: str,
        subject: str,
        *,
        result_label: str,
        tmux_name: str = "",
    ) -> None:
        """Move the confirmed feature to Done and report the outcome.

        Parameters: self - review controller; note_id - confirmed note; commit - reviewed revision;
            subject - summary; result_label - acceptance label; tmux_name - captured terminal.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_id={note_id} commit={commit} subject={subject} result_label={result_label} tmux_name={tmux_name}")
        note_completed = False
        note_error = ""
        try:
            note_completed = bool(self._apply_confirmed_note(WINDOW_ACTION_COMPLETE, note_id, tmux_name))
        except Exception as error:
            note_error = str(error)
            self._log("note_completion_failed", error=note_error, level="warn")
        self._apply_accept_success(
            commit,
            subject,
            linked_note=True,
            note_completed=note_completed,
            note_error=note_error,
            result_label=result_label,
        )
        print(None)

    def _apply_accept_success(
        self,
        commit: str,
        subject: str,
        *,
        linked_note: bool,
        note_completed: bool,
        note_error: str,
        result_label: str = "Committed",
    ) -> None:
        """Render the commit result and accurately report linked-note movement.

        Parameters: self - review controller; commit - reviewed revision; subject - review summary;
            linked_note - whether a note was linked; note_completed - whether the task moved to Done;
            note_error - completion error text; result_label - acceptance label.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} commit={commit} subject={subject} linked_note={linked_note} note_completed={note_completed} note_error={note_error} result_label={result_label}")
        if note_error:
            note_result = f"Commit succeeded, but moving the linked feature to Done failed: {note_error}"
        elif note_completed:
            note_result = "Feature moved to done."
        elif linked_note:
            note_result = "Linked feature was already absent from In Progress."
        else:
            note_result = "No Phrase Automation feature was linked to this session."
        with self._lock:
            self.accepting = False
            self.workspace = None
            self.reviewed_files.clear()
            self.visited_pages.clear()
            self._review_notice = ""
            self.message = (
                f"✓ {result_label} {commit[:12]}\n{subject}\n{note_result} "
                "Esc closes; Alt+↑/↓ reviews another session."
            )
            if self.active:
                self._present()
        self._log("accept_complete", commit=commit, subject=subject)
        print(None)

    def _apply_accept_error(self, error: Exception) -> None:
        with self._lock:
            self.accepting = False
            self.message = f"Acceptance failed; changes remain for retry.\n{error}"
            self._present()
        self._log("accept_failed", error=str(error), level="warn")

    _push_after_check = False

    def _check_push_approval(self, *, push: bool) -> None:
        """Check for saves before recording approval or forwarding a push.
        Parameters: self - controller; push - whether Enter also requested publication.
        Returns: None.
        """
        print(f"{self=} {push=}")
        if isinstance(self._push_candidate, LocalRange):
            print(None)
            return
        if self.accepting:
            self._push_after_check |= push
        elif self._baseline:
            self._push_after_check = push
            self.accepting = True
            self._submit(partial(self._verify_push, self._generation, self._baseline),
                         name="review-verify-saves")
        elif push:
            self._request_unpushed_push()
        else:
            self._notify_unpushed_reviewed()
        print(None)

    def _verify_push(self, generation: int, baseline: editor_changes.Snapshot) -> None:
        """Resume the normal push action only for unchanged reviewed files.
        Parameters: self - controller; generation - request; baseline - displayed checkout.
        Returns: None.
        """
        print(f"{self=} {generation=} {baseline=}")
        try:
            if not self._redirect_saved_changes(generation, baseline):
                with self._lock:
                    if generation == self._generation:
                        self.accepting = False
                        if self._push_after_check:
                            self._request_unpushed_push()
                        else:
                            self._notify_unpushed_reviewed()
        except Exception as error:
            self._editor_error(generation, error)
        print(None)

    def _redirect_saved_changes(self, generation: int, baseline: editor_changes.Snapshot) -> bool:
        """Send intervening saves through the same review as an editor return.
        Parameters: self - controller; generation - review request; baseline - displayed checkout.
        Returns: whether to abandon the previous acceptance.
        """
        print(f"{self=} {generation=} {baseline=}")
        current = editor_changes.capture(baseline.root)
        with self._lock:
            if generation != self._generation:
                print(True)
                return True
            changed = current != baseline
            if changed:
                self.active = self.accepting = False
                self._present(visible=False)
        if changed:
            self._inspect_return(generation, baseline, current)
        print(changed)
        return changed

    _baseline: editor_changes.Snapshot | None = None
    _edits: editor_changes.Edits | None = None
    _combined = False

    def _inspect_return(
        self, generation: int, before: editor_changes.Snapshot,
        current: editor_changes.Snapshot | None = None,
    ) -> None:
        """Check saved work and obtain a subject outside the input loop.
        Parameters: self - controller; generation - suspended request; before - review baseline; current - optional fresh checkout.
        Returns: None.
        """
        print(f"{self=} {generation=} {before=} {current=}")
        try:
            current = current or editor_changes.capture(before.root)
            with self._lock:
                if generation != self._generation:
                    print(None)
                    return
            changed = current != before
            if current.tree == before.tree and (changed or self._edits):
                editor_changes.require_branch(before, current)
                self._restart_full_review(generation, before)
                print(None)
                return
            edits = editor_changes.prepare(before, current) if changed else None
            with self._lock:
                if generation == self._generation:
                    if changed and edits is None:
                        self._suspended_generation = generation
                    else:
                        self.active = True
                        self.accepting = False
                        if edits and edits.files:
                            self._edits = edits
                            self._show_edits(combined=False)
                        else:
                            self._present(reopen=True)
        except Exception as error:
            self._editor_error(generation, error)
        print(None)

    def _editor_error(self, generation: int, error: Exception) -> None:
        """Keep failed Git and dialog operations retryable.
        Parameters: self - controller; generation - request; error - worker failure.
        Returns: None.
        """
        print(f"{self=} {generation=} {error=}")
        with self._lock:
            if generation == self._generation:
                self.active = True
                self.accepting = self.confirm_accept = False
                self.message = str(error)
                self._present(reopen=True)
        print(None)

    def _show_edits(self, *, combined: bool) -> None:
        """Start a fresh file and page walk of the editor changes.
        Parameters: self - controller; combined - include conflicting earlier work.
        Returns: None.
        """
        print(f"{self=} {combined=}")
        self._combined = combined
        files = self._edits.combined if combined else self._edits.files
        self.workspace = replace(self.workspace, files=files)
        self._warm_visual_cache()
        self.reviewed_files.clear()
        self.visited_pages.clear()
        self.file_index = self.line_index = 0
        self.confirm_accept = False
        self._review_notice = self.message = ""
        self._mark_current_page_visited()
        self._present(reopen=not combined)
        print(None)

    def _approve_edits(self) -> None:
        """Require a second review for overlapping changes, then commit asynchronously.
        Parameters: self - controller with a completed edit review.
        Returns: None.
        """
        print(f"{self=}")
        if self._edits.combined and not self._combined:
            self._show_edits(combined=True)
        else:
            self.accepting = True
            self.message = "Checking saved changes…"
            self._present()
            self._submit(partial(self._commit_edits, self._generation, self._edits),
                         name="review-commit-edits")
        print(None)

    def _commit_edits(self, generation: int, edits: editor_changes.Edits) -> None:
        """Commit reviewed changes or restart review if content drifted.
        Parameters: self - controller; generation - current request; edits - approved tree.
        Returns: None.
        """
        print(f"{self=} {generation=} {edits=}")
        try:
            before = self._baseline
            editor_changes.commit(edits)
            self._restart_full_review(generation, before)
        except WorktreeChangedError:
            with self._lock:
                if generation == self._generation:
                    self.active = self.accepting = False
                    self._present(visible=False)
                else:
                    print(None)
                    return
                before = self._baseline
            self._inspect_return(generation, before)
        except Exception as error:
            self._editor_error(generation, error)
        print(None)

    def _restart_full_review(self, generation: int, before: editor_changes.Snapshot) -> None:
        """Reload from the original base and clear all approval and navigation state.
        Parameters: self - review controller; generation - returning request; before - initial checkout.
        Returns: None.
        """
        print(f"{self=} {generation=} {before=}")
        with self._lock:
            if generation != self._generation:
                print(None)
                return
            base = self.workspace.review_base or before.head
            candidate = self._push_candidate if self._push_review else None
            self._edits = None
            self.active = self.loading = True
            self.accepting = self.confirm_accept = self._push_review_notified = False
            self.reviewed_files.clear()
            self.visited_pages.clear()
            self._review_notice = ""
            self.message = "Refreshing full review…"
            self._present(reopen=True)
        try:
            if candidate:
                revised = editor_changes.revised_candidate(candidate, before, base)
                with self._lock:
                    if generation == self._generation:
                        self._select_push_candidate(revised)
                        self._queue_unpushed_load(revised)
            else:
                workspace = self.repository.load_completion_workspace(before.root, base_ref=base)
                self._apply_workspace(generation, before.root, workspace)
        except Exception as error:
            self._apply_load_error(generation, error)
        print(None)

    def _render_edits(self) -> str:
        """Display only actions available in the isolated review.
        Parameters: self - controller.
        Returns: editor review text.
        """
        print(f"{self=}")
        title = "Review commit including earlier edits to overlapping files" if self._combined else "Review saved edits"
        action = "Enter commit" if self._edits.subject else "Enter continue"
        if self._edits.combined and not self._combined:
            action = "Enter review overlapping files"
        lines = [title, self._edits.subject or "Already committed or reverted", self.message,
                 *self._render_page_with_map(), self._review_notice]
        controls = (action if self.confirm_accept else "↑/↓ scroll · PgUp/PgDn pages · → review/next") + " · Esc cancel"
        result = "\n".join(filter(None, lines)) + REVIEW_FOOTER + controls
        print(f"review_chars={len(result)}")
        return result

    _suspended_generation: int | None = None

    def return_to_review(self) -> bool:
        """Reopen only the exact review suspended for the editor or agent.
        Parameters: self - controller holding the review selection and callbacks.
        Returns: whether a suspended review resumed.
        """
        print(f"{self=}")
        with self._lock:
            resumed = not self.active and self._suspended_generation == self._generation
            if resumed:
                self._suspended_generation = None
                if self._baseline:
                    self._submit(partial(self._inspect_return, self._generation, self._baseline),
                                 name="review-editor-changes")
                else:
                    self.active = True
                    self._present(reopen=True)
        print(resumed)
        return resumed

    _decline_generation: int | None = None

    def _can_decline(self) -> bool:
        """Gate both the clickable action and D to editable committed reviews.
        Parameters: self - review controller.
        Returns: whether a file can be offered for decline.
        """
        print(f"{self=}")
        allowed = bool(self.active and self.workspace and self.workspace.files and self.workspace.review_base
                       and self._baseline and self.workspace.branch == self._baseline.branch
                       and self.workspace.review_base != self._baseline.head
                       and not self.workspace.viewing_published and not isinstance(self._push_candidate, LocalRange)
                       and not (self._edits or self.loading or self.accepting or self.pending_completion
                                or self.preparing_open or self._vibe_confirm_ui))
        print(allowed)
        return allowed

    def request_decline(self) -> None:
        """Request confirmation from a click or keyboard without touching Git.
        Parameters: self - review controller.
        Returns: None.
        """
        print(f"{self=}")
        with self._lock:
            if self._can_decline():
                self._decline_generation = self._generation
                self._present()
        print(None)

    def _commit_decline(self, generation: int, workspace: ReviewWorkspace,
                        before: editor_changes.Snapshot, file: DiffFile) -> None:
        """Commit the confirmed file on the worker and renew the review range.
        Parameters: self - controller; generation - request identity; workspace - loaded diff;
            before - checkout baseline; file - confirmed change.
        Returns: None.
        """
        print(f"{self=} {generation=} workspace={workspace.root} {before=} file={file.path}")
        try:
            decline_file(workspace, before, file)
        except Exception as error:
            self._editor_error(generation, RuntimeError(f"Cannot decline {file.path}: {error}"))
        else:
            self._restart_full_review(generation, before)
        print(None)

    def open_editor(self) -> None:
        """Apply the same selection guards to keyboard and pointer requests.
        Parameters: self - controller.
        Returns: None.
        """
        print(f"{self=}")
        with self._lock:
            if self._can_suspend_for_editor():
                self._open_cursor()
        print(None)

    def _can_suspend_for_editor(self) -> bool:
        """Protect read-only ranges and pending review decisions from editor handoffs.
        Parameters: self - review controller with the lock held.
        Returns: whether the current review can be suspended safely.
        """
        print(f"self={object.__repr__(self)}")
        result = bool(self.active and self._decline_generation != self._generation
                      and not self._edits and self.workspace and self.workspace.files
                      and not isinstance(self._push_candidate, LocalRange)
                      and not self.workspace.viewing_published
                      and not (self.loading or self.accepting or self.pending_completion or self._vibe_confirm_ui))
        print(result)
        return result

    def _open_cursor(self) -> None:
        """Suspend for editing.
        Parameters: self - controller.
        Returns: None.
        """
        print(f"{self=}")
        line = self._selected_line()
        target = self._worktree_path() / self._file().path
        target_line = line.new_line or line.old_line or 1
        self._suspend_for_editor(target, target_line)
        print(None)

    def open_located_line(self, target: Path, target_line: int) -> bool:
        """Save the current review before opening an independently located line.
        Parameters: self - review, target - validated file, target_line - one-based destination.
        Returns: whether the review took responsibility for launching the editor.
        """
        print(f"self={object.__repr__(self)} {target=} {target_line=}")
        with self._lock:
            handled = self.active
            if handled and not self._can_suspend_for_editor():
                raise ValueError("Finish the current review decision before opening the editor")
            if handled:
                self._suspend_for_editor(target, target_line)
        print(handled)
        return handled

    def _suspend_for_editor(self, target: Path, target_line: int) -> None:
        """Preserve the review selection independently of the editor destination.
        Parameters: self - review, target - file to open, target_line - one-based line.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} {target=} {target_line=}")
        position = self._stage_current_review()
        generation = self._generation
        self._suspended_generation = generation
        self.active = False
        self._present(visible=False)

        def work() -> None:
            """Save position and launch editor.
            Parameters: none.
            Returns: None.
            """
            print(f"parameters=none")
            try:
                if position is not None:
                    if isinstance(self.state_store, ReviewStateStore):
                        self.state_store.flush()
                    else:
                        self.state_store.save(position)
                self.cursor_launcher(target, target_line)
            except Exception as error:
                with self._lock:
                    if self._suspended_generation == generation:
                        self._review_notice = f"Cannot open editor: {error}"
                        self.return_to_review()
            print(None)

        self._submit(work, name="phrase-automation-review-cursor")
        self._log("cursor_open", path=str(target), line=target_line)
        print(None)

    def _jump_hunk(self, offset: int) -> None:
        hunks = [i for i, line in enumerate(self._file().lines) if line.kind == "hunk"]
        if not hunks:
            return
        if offset > 0:
            self.line_index = next((i for i in hunks if i > self.line_index), hunks[-1])
        else:
            self.line_index = next((i for i in reversed(hunks) if i < self.line_index), hunks[0])

    def _jump_page(self, offset: int) -> None:
        """Move to the first wrapped row of the previous or next fixed diff page."""
        rows, owners = self._visual_diff_rows(self._file())
        if not rows:
            return
        page_size = self._visible_diff_rows()
        page_count = max((len(rows) + page_size - 1) // page_size, 1)
        position = bisect.bisect_left(owners, self.line_index)
        current_page = min(position // page_size, page_count - 1)
        target_page = min(max(current_page + offset, 0), page_count - 1)
        self.line_index = owners[min(target_page * page_size, len(owners) - 1)]

    def _switch_file(self, offset: int) -> None:
        """Cycle files without marking the current file reviewed."""
        if self.workspace is None or len(self.workspace.files) < 2:
            return
        self.file_index = (self.file_index + offset) % len(self.workspace.files)
        self.line_index = 0
        self.confirm_accept = False
        self._log(
            "file_switched",
            file_index=self.file_index,
            file_count=len(self.workspace.files),
        )

    def _page_count(self, file: DiffFile) -> int:
        """Return the number of fixed pages needed for ``file``'s wrapped rows."""
        page_size = self._visible_diff_rows()
        rows, _owners = self._visual_diff_rows(file)
        return max((len(rows) + page_size - 1) // page_size, 1)

    def _mark_current_page_visited(self) -> None:
        """Record the selected page as displayed without external I/O."""
        if self.workspace is None or not self.workspace.files:
            return
        file = self._file()
        _start, _end, page, _page_count = self._page_metrics(file)
        self.visited_pages.setdefault(file.path, set()).add(page)

    def _current_file_pages_complete(self) -> bool:
        """Return whether every page of the selected file has been displayed."""
        if self.workspace is None or not self.workspace.files:
            return False
        file = self._file()
        expected = set(range(self._page_count(file)))
        return expected.issubset(self.visited_pages.get(file.path, set()))

    def _show_next_unvisited_page(self) -> None:
        """Open the first unseen page and show a reminder while more pages remain.
        Parameters: self - active review and its tracked page visits.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        file = self._file()
        visited = self.visited_pages.get(file.path, set())
        unseen = next(
            (page for page in range(self._page_count(file)) if page not in visited),
            None,
        )
        if unseen is None:
            print(None)
            return
        _rows, owners = self._visual_diff_rows(file)
        self.line_index = owners[min(unseen * self._visible_diff_rows(), len(owners) - 1)] if owners else 0
        self._mark_current_page_visited()
        seen = len(self.visited_pages.get(file.path, set()))
        total = self._page_count(file)
        self._review_notice = (
            "" if self._current_file_pages_complete()
            else f"⚠ Visit every page before review ({seen}/{total} seen)."
        )
        self._present()
        self._log(
            "file_review_blocked_unseen_pages",
            path=file.path,
            seen=seen,
            pages=total,
        )
        print(None)

    def _position(self) -> ReviewPosition | None:
        """Capture the current review without disk access.

        Parameters: self - review controller.
        Returns: the selection or None if unavailable.
        """
        print(f"self={object.__repr__(self)}")
        if not self.sessions or not self.workspace or not self.workspace.files or self.workspace.viewing_published:
            print(None)
            return None
        pending = [
            file for file in self.workspace.files if file.path not in self.reviewed_files
        ] if self._push_review else []
        result = ReviewPosition(
            session_token=self.sessions[self.session_index].token,
            worktree_path=str(self.workspace.root),
            session_path=self.sessions[self.session_index].project_path,
            mode="push" if self._push_review else "task" if self._completion_review else "working",
            branch=self.workspace.branch,
            snapshot=self.workspace.snapshot,
            review_base=self.workspace.review_base,
            page_size=self._visible_diff_rows(),
            remaining_additions=sum(file.additions for file in pending),
            remaining_deletions=sum(file.deletions for file in pending),
            file_path=self._file().path,
            line_index=self.line_index,
            reviewed_files=tuple(sorted(self.reviewed_files)),
            visited_pages=tuple(
                (path, tuple(sorted(pages)))
                for path, pages in sorted(self.visited_pages.items())
            ),
        )
        print(result)
        return result

    def _save_position_worker(self, position: ReviewPosition) -> None:
        """Persist one captured position on a background worker."""
        try:
            self.state_store.save(position)
        except OSError as error:
            self._log("state_save_failed", error=str(error), level="warn")

    def _worktree_path(self) -> Path:
        if self.workspace and self.workspace.worktrees:
            return self.workspace.worktrees[self.worktree_index].path
        if self.workspace:
            return self.workspace.root
        return Path(self.sessions[self.session_index].project_path).resolve()

    def _worktree_branch(self) -> str:
        if self.workspace and self.workspace.worktrees:
            return self.workspace.worktrees[self.worktree_index].branch
        return self.workspace.branch if self.workspace else "loading"

    def _file(self) -> DiffFile:
        assert self.workspace is not None and self.workspace.files
        return self.workspace.files[self.file_index]

    def _selected_line(self) -> DiffLine:
        lines = self._file().lines
        if not lines:
            return DiffLine("context", "", 1, 1)
        return lines[min(self.line_index, len(lines) - 1)]

    def _page_metrics(self, file: DiffFile | None = None) -> tuple[int, int, int, int]:
        """Return ``(start, end, page, count)`` over wrapped rows for the selected page.

        ``start``/``end`` index visual (wrapped) rows, not logical diff lines,
        so a page never overflows its row budget when long lines wrap.
        """
        selected = file or self._file()
        page_size = self._visible_diff_rows()
        rows, owners = self._visual_diff_rows(selected)
        row_count = len(rows)
        page_count = max((row_count + page_size - 1) // page_size, 1)
        position = bisect.bisect_left(owners, self.line_index) if owners else 0
        page = min(position // page_size, page_count - 1)
        start = page * page_size
        end = min(start + page_size, row_count)
        return start, end, page, page_count

    def _render_fixed_page(self, file: DiffFile) -> list[str]:
        """Render one complete page of wrapped diff rows and pad it to full height."""
        page_size = self._visible_diff_rows()
        rows, owners = self._visual_diff_rows(file)
        start, end, _page, _page_count = self._page_metrics(file)
        page = list(rows[start:end])
        position = bisect.bisect_left(owners, self.line_index) if owners else 0
        # The memoized rows carry the unselected caret; stamp the selected one
        # on the selected line's first visual row (always on the current page).
        if start <= position < end and page[position - start][:1] in REVIEW_ROW_MARKERS:
            row = page[position - start]
            page[position - start] = row[:1] + "▶ " + row[3:]
        page.extend("" for _ in range(max(page_size - len(page), 0)))
        return page

    def _warm_visual_cache(self) -> None:
        """Precompute wrapped rows for every file of the current workspace.

        Warming runs on the loading worker, not on the presentation render
        path, so the first painted page never pays the whole-file wrap cost.

        Parameters: self - review controller owning the wrap cache.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        workspace = self.workspace
        if workspace is None:
            print(None)
            return
        for file in workspace.files:
            self._visual_diff_rows(file)
        print(None)

    def _visual_diff_rows(self, file: DiffFile) -> tuple[tuple[str, ...], tuple[int, ...]]:
        """Wrap every diff line of ``file`` into column-fitted visual rows, memoized.

        Parameters: self - review controller owning the per-workspace wrap cache; file - diff file to segment.
        Returns: fitted visual rows and the logical diff-line index owning each row.
        """
        print(f"self={object.__repr__(self)} file={file.path}")
        workspace = self.workspace
        cached_workspace, cache = self._visual_cache
        if cached_workspace is not workspace:
            cache = {}
            self._visual_cache = (workspace, cache)
        cached = cache.get(file.path)
        if cached is not None and cached[0] is file:
            print("cache_hit=True")
            return cached[1], cached[2]
        if file.binary and file.status != "deleted":
            rows: tuple[str, ...] = ("▶ binary file changed",)
            owners: tuple[int, ...] = (0,)
        else:
            rows, owners = self._fit_diff_rows(file.lines)
        if len(cache) > 128:
            cache.clear()
        cache[file.path] = (file, rows, owners)
        print(f"visual_rows={len(rows)}")
        return rows, owners

    @staticmethod
    def _short_review_path(path: str, *, width: int = 28) -> str:
        """Leading-truncate a review-map path while preserving its basename."""
        if len(path) <= width:
            return path
        tail = path[-(width - 1) :]
        return f"…{tail}"

    @staticmethod
    def _visited_page_summary(visited: set[int], page_count: int) -> str:
        """Return compact exact page coverage for one review-map file row."""
        if page_count <= 12:
            return "".join("●" if page in visited else "○" for page in range(page_count))
        ordered = sorted(page + 1 for page in visited if 0 <= page < page_count)
        ranges: list[str] = []
        start = previous = None
        for page in ordered:
            if start is None:
                start = previous = page
                continue
            if page == previous + 1:
                previous = page
                continue
            ranges.append(str(start) if start == previous else f"{start}-{previous}")
            start = previous = page
        if start is not None:
            ranges.append(str(start) if start == previous else f"{start}-{previous}")
        return f"seen {','.join(ranges) or 'none'}"

    def _cli_sidebar(self, active_rows: list[str] | None = None) -> list[str]:
        """Group the active checklist with other files from this CLI.
        Parameters: self - review controller; active_rows - selected checkout coverage cells.
        Returns: marked rows for a multi-worktree review.
        """
        print(f"self={object.__repr__(self)} active_rows={active_rows}")
        rows = []
        if self._multiple_cli_worktrees():
            published = set()
            if self._push_review:
                paths = tuple(Path(item.candidate.repo_path) for item in self._session_plan.patches)
                selected = self._session_plan.index
                inventory = {Path(p.candidate.repo_path): p.paths for p in self._session_plan.patches}
                checked = {
                    Path(p.candidate.repo_path): set(p.position.reviewed_files)
                    for p in self._session_plan.patches if p.position
                }
            else:
                session = self.sessions[self.session_index]
                paths = tuple(map(Path, session.review_worktrees))
                selected = session.review_worktrees.index(session.project_path)
                scope = self._scope or CompletionScope()
                inventory = scope.files
                published = scope.published
                checked = {path: set(saved.reviewed_files)
                           for path, saved in (self._scope_progress or {}).items()}
                for path in scope.reviewed:
                    checked[path] = set(inventory[path])
            if active_rows and self.workspace:
                inventory = {**inventory, paths[selected]: tuple(file.path for file in self.workspace.files)}
                checked[paths[selected]] = self.reviewed_files
            rows = worktree_rows(paths, selected, REVIEW_MAP_COLUMN_CHARS,
                                 self._visible_diff_rows() + 1, inventory, active_rows or [], checked, published)
        print(rows)
        return rows

    def _standalone_sidebar(self) -> list[str]:
        """Keep the selector visible when a checkout has no diff rows.
        Parameters: self - review controller.
        Returns: right-aligned rows alongside a blank diff column.
        """
        print(f"self={object.__repr__(self)}")
        result = [f"{' ' * REVIEW_DIFF_COLUMN_CHARS} │ {cell}" for cell in self._cli_sidebar()]
        print(result)
        return result

    def _review_map_lines(self) -> list[str]:
        """Build independently colored file/page coverage cells for this page.

        Parameters: self - active review and its page coverage.
        Returns: formatted map rows aligned with the visible diff.
        """
        print(f"self={object.__repr__(self)}")
        assert self.workspace is not None
        files = self.workspace.files
        grouped = self._multiple_cli_worktrees()
        page_size = self._visible_diff_rows()
        if grouped:
            page_size = max(1, page_size - 5)  # heading, group and one neighboring file
        done = sum(file.path in self.reviewed_files for file in files)
        lines = [format_review_map_text(
            f"REVIEW MAP   ✓ {done}/{len(files)} reviewed    ● seen  ○ unseen"
        )]
        if not files:
            print(lines)
            return lines
        slots = max(page_size - 3, 1)
        start = min(
            max(self.file_index - slots // 2, 0),
            max(len(files) - slots, 0),
        )
        end = min(start + slots, len(files))
        if start:
            lines.append(format_review_map_text(f"↑ {start} files"))
        for index in range(start, end):
            file = files[index]
            visited = self.visited_pages.get(file.path, set())
            page_count = self._page_count(file)
            pointer = "▶" if index == self.file_index else " "
            reviewed = "✓" if file.path in self.reviewed_files else " "
            coverage = self._visited_page_summary(visited, page_count)
            delta = "binary" if file.binary else f"+{file.additions} -{file.deletions}"
            row = (
                f"{pointer}{reviewed} {index + 1:02} {self._short_review_path(file.path, width=24):<24} "
                f"{delta:>11}  {len(visited)}/{page_count} {coverage}"
            )
            if grouped:
                row = "    " + row
            if len(row) > REVIEW_MAP_COLUMN_CHARS:
                row = row[: REVIEW_MAP_COLUMN_CHARS - 1] + "…"
            lines.append(format_review_map_text(row, reviewed=file.path in self.reviewed_files))
        if end < len(files):
            lines.append(format_review_map_text(f"↓ {len(files) - end} files"))
        result = self._cli_sidebar(lines[1:page_size + 1]) if grouped else lines[:page_size]
        print(result)
        return result

    def _fit_diff_rows(self, lines: tuple[DiffLine, ...]) -> tuple[tuple[str, ...], tuple[int, ...]]:
        """Fit one file to the diff column with indented continuation segments.
        Parameters: self - review renderer; lines - logical lines in the private patch.
        Returns: padded visual rows paired with their source line indices.
        """
        print(f"self={object.__repr__(self)} lines={len(lines)}")
        segments: list[str] = []
        owners: list[int] = []
        for index, line in enumerate(lines):
            row = self._render_diff_line(line, selected=False)
            marker = row[:1] if row[:1] in REVIEW_ROW_MARKERS else ""
            body = (row[1:] if marker else row).expandtabs(4)
            width = text_display_width(body)
            if width <= REVIEW_DIFF_COLUMN_CHARS:
                segments.append(marker + body + " " * (REVIEW_DIFF_COLUMN_CHARS - width))
                owners.append(index)
                continue
            remaining = body
            continuation = False
            while remaining:
                indent = ("\t" * REVIEW_WRAP_TABS).expandtabs(4) if continuation else ""
                budget = REVIEW_DIFF_COLUMN_CHARS - len(indent)
                cut = display_width_cut(remaining, budget)
                if cut < len(remaining):
                    # Reserve one cell for the continuation ellipsis and prefer a
                    # space boundary so words are not split when avoidable.
                    cut = display_width_cut(remaining, budget - 1)
                    boundary = remaining.rfind(" ", max(0, cut - 40), cut)
                    if boundary > 0:
                        cut = boundary
                chunk = remaining[:cut].rstrip() or remaining[:cut]
                if cut < len(remaining):
                    chunk += "…"
                remaining = remaining[cut:].lstrip()
                segment_width = text_display_width(indent + chunk)
                segments.append(marker + indent + chunk + " " * (REVIEW_DIFF_COLUMN_CHARS - segment_width))
                owners.append(index)
                continuation = True
        result = tuple(segments), tuple(owners)
        print(f"visual_rows={len(segments)} source_indices={len(owners)}")
        return result

    def _review_action_hint(self) -> str:
        """Describe what Right will do at the current page coverage.
        Parameters: self - active review controller.
        Returns: the next review action with its key.
        """
        print(f"self={object.__repr__(self)}")
        action = "check file" if self._current_file_pages_complete() else "next unseen page"
        result = REVIEW_HUNK_ROW_MARKER + f"Review     ← previous file · → {action}"
        print(result)
        return result

    def _render_page_with_map(self) -> list[str]:
        """Pair the selected file and map, keeping multi-page navigation steady.

        Parameters: self - active controller with the selected file.
        Returns: paired diff and map rows.
        """
        print(f"self={object.__repr__(self)}")
        file = self._file()
        left = self._render_fixed_page(file)
        right = self._review_map_lines()
        rows, _owners = self._visual_diff_rows(file)
        # A short last page keeps the same height as the first one.
        height = min(len(left), max(1, len(rows), len(right) - 1))
        result = [f"{self._file_page_header()} │ {right[0]}"]
        for index, row in enumerate(left[:height]):
            cell = right[index + 1] if index + 1 < len(right) else ""
            # Rows from _render_fixed_page are already wrapped and padded.
            code = row if row else " " * REVIEW_DIFF_COLUMN_CHARS
            result.append(f"{code} │ {cell}" if cell else code.rstrip())
        print(f"page_rows={len(result)}")
        return result

    def _file_page_header(self) -> str:
        """Return the file/page/line status row shared by review variants.

        Parameters: self - active controller with the selected file.
        Returns: file navigation and change summary.
        """
        print(f"self={object.__repr__(self)}")
        file = self._file()
        _start, _end, page, page_count = self._page_metrics(file)
        line_count = len(file.lines)
        line = min(self.line_index + 1, line_count) if line_count else 0
        reviewed = " · reviewed ✓" if file.path in self.reviewed_files else ""
        status = " · DELETED" if file.status == "deleted" else ""
        assert self.workspace is not None
        name = f"{file.path}   +{file.additions} -{file.deletions}{status}{reviewed}"
        position = (
            f"file {self.file_index + 1}/{len(self.workspace.files)} · "
            f"page {page + 1}/{page_count} · line {line}/{line_count}"
        )
        gap = REVIEW_DIFF_COLUMN_CHARS - text_display_width(name + position)
        if gap < 2:
            name += "\n"
            gap = REVIEW_DIFF_COLUMN_CHARS - text_display_width(position)
        result = name + " " * gap + format_review_map_text(position)
        print(result)
        return result

    def _review_worktree_indicator(self) -> list[str]:
        """Name every checkout in the review scope and mark the active one."""
        assert self.workspace is not None
        worktrees = self.workspace.worktrees
        if not worktrees:
            label = self.workspace.root.name or self.workspace.branch
            return [f"Review worktree: {label}"]

        labels = [item.path.name or item.branch or str(item.path) for item in worktrees]
        if len(set(labels)) != len(labels):
            labels = [f"{item.path.parent.name}/{item.path.name}" for item in worktrees]
        labels = [self._short_review_path(label, width=32) for label in labels]
        selected = min(max(self.worktree_index, 0), len(worktrees) - 1)
        entries = [
            f"▶ {label}" if index == selected else label
            for index, label in enumerate(labels)
        ]
        prefix = f"Review worktrees {selected + 1}/{len(worktrees)}: "
        rows: list[str] = []
        current = prefix
        for entry in entries:
            separator = "" if current == prefix else " · "
            if (
                current != prefix
                and len(current) + len(separator) + len(entry)
                > REVIEW_WORKTREE_INDICATOR_WIDTH
            ):
                rows.append(current)
                current = f"  {entry}"
            else:
                current += separator + entry
        rows.append(current)
        return rows

    def _render(self) -> str:
        """Build the visible review text and its active keyboard controls.

        Parameters: self - the review controller and its current screen state.
        Returns: review overlay text with display markers.
        """
        print(f"self={object.__repr__(self)}")
        if (self.preparing_open and self.loading and self.review_sessions_ready is not None
                and not self.review_sessions_ready.is_set()):
            result = f"Waiting for live sessions…{REVIEW_FOOTER}Esc = cancel"
            print(f"review_chars={len(result)}")
            return result
        if self._decline_generation == self._generation:
            result = (f"Decline {self._file().path}?\n{self.workspace.branch} · {self.workspace.root}{REVIEW_FOOTER}"
                      "Enter creates a commit reverting this file to the review base · Esc cancels")
            print(f"review_chars={len(result)}")
            return result
        if self._edits:
            result = self._render_edits()
            print(f"review_chars={len(result)}")
            return result
        if self._push_review:
            result = self._render_unpushed_review()
            print(f"review_chars={len(result)}")
            return result
        # F4 vibe confirm is a single green card for the focused console only.
        if self._vibe_confirm_ui:
            body = (self.message or "").strip()
            if body:
                print(f"message_chars={len(body)}")
                return body
            result = "Completion result unavailable."
            print(f"review_chars={len(result)}")
            return result
        if not self.sessions:
            result = f"🔎 worktree review\n{self.message}{REVIEW_FOOTER}Esc-close"
            print(f"review_chars={len(result)}")
            return result
        prompt = close_prompt(
            self.workspace, self.message, self._scope, required=self._required_close,
            loading=self.loading, pending=self.pending_completion is not None,
        )
        if prompt:
            print(f"review_chars={len(prompt)}")
            return prompt
        session = self.sessions[self.session_index]
        lines = [
            f"🔎 review session {self.session_index + 1}/{len(self.sessions)} · "
            f"{session.project_name} · {session.kind} #{session.instance_number}",
        ]
        if session.task_description:
            lines.append(session.task_description)
        controls = []
        if not (self.workspace and self.workspace.viewing_published):
            if hint := self._side_push_hint():
                controls.append(hint.removesuffix(" · "))
            if self.message:
                messages = self.message.splitlines()
                if self.pending_completion:
                    while messages and messages[-1].startswith(("Enter =", "C =")):
                        controls.insert(0, messages.pop())
                lines.extend(messages)
        if self.loading or self.workspace is None:
            lines.extend(self._standalone_sidebar())
            if self._required_close and self.pending_completion is None:
                controls.append("Ctrl+Enter skip review · Esc-close")
            else:
                controls.append("Alt+↑/↓ sessions · Esc-close")
            result = review_frame(lines, controls)
            print(f"review_chars={len(result)}")
            return result
        if not self._multiple_cli_worktrees():
            lines.extend(self._review_worktree_indicator())
        lines.append(f"{self._worktree_branch()} · {self._worktree_path()}")
        lines.extend(external_summary(self.workspace.external_delta))
        if self.workspace.viewing_published:
            lines.append("Published task diff (read-only)")
            lines.extend(self._render_page_with_map())
            controls.append("↑/↓ or wheel scroll · PgUp/PgDn pages · Alt+←/→ files · H / Esc = back")
            result = review_frame(lines, controls)
            print(f"review_chars={len(result)}")
            return result
        if not self.workspace.files:
            result = empty_review_frame(
                lines, controls, self._standalone_sidebar(), self.workspace,
                pending=self.pending_completion is not None,
                completion=self._completion_review and bool(session.note_id or self._required_close),
                required=self._required_close, published_step=self._summary_step(),
            )
            print(f"review_chars={len(result)}")
            return result
        lines.append(REVIEW_HUNK_ROW_MARKER + progress_row(
            iter(self.workspace.files), self.reviewed_files, REVIEW_DIFF_COLUMN_CHARS,
        ))
        lines.extend(self._render_page_with_map())
        if self._review_notice:
            lines.append(self._review_notice)
        controls.extend(self._file_controls(session))
        result = review_frame(lines, controls)
        print(f"review_chars={len(result)}")
        return result

    def _file_controls(self, session: ReviewSession) -> list[str]:
        """Build the action rows for the selected file and completion state.
        Parameters: self - review controller; session - selected task session.
        Returns: ordered keyboard and pointer actions.
        """
        print(f"self={object.__repr__(self)} session={object.__repr__(session)}")
        lines = [EDITOR_BUTTON]
        if self._can_decline():
            lines.append(DECLINE_BUTTON)
        if self.confirm_accept:
            if self._completion_review:
                lines.append(
                    "✓ review complete · Enter continue to close confirmation · ← cancels"
                    if self._required_close else
                    "✓ review complete · Enter finish reviewed task; next confirm chooses whether to move the linked feature to Done · ← cancels"
                )
            else:
                lines.append(
                    "✓ review complete · Enter commit all changes and move the linked feature to Done · ← cancels"
                )
        else:
            lines.extend(
                [
                    self._navigation_hint(),
                    self._review_action_hint() + "    Alt+↑/↓ sessions · Ctrl+Alt+↑/↓ worktrees    Esc close",
                ]
            )
            if self._completion_review and (session.note_id or self._required_close):
                lines.append("Ctrl+Enter skip review and finish task")
        print(lines)
        return lines

    def _select_push_candidate(self, candidate: UnpushedPushCandidate | LocalRange) -> None:
        """Reset the log preview when opening or reloading a committed patch.
        Parameters: self - review controller; candidate - current range and subjects.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path}")
        self._push_candidate = candidate
        self._subject_page = 0
        self._subject_pages = []
        width = REVIEW_DIFF_COLUMN_CHARS - 32
        for item in (() if isinstance(candidate, LocalRange) else candidate.commits):
            text = f"{item.sha} {item.subject}"
            self._subject_pages.extend(text[i:i + width] for i in range(0, len(text), width))
        print(None)

    def _next_subject(self) -> None:
        """Cycle the compact commit preview independently of file review.
        Parameters: self - active committed review.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        if len(self._subject_pages) > 1:
            self._subject_page = (self._subject_page + 1) % len(self._subject_pages)
            self._present()
        print(None)

    def _render_unpushed_review(self) -> str:
        """Render the committed project diff and its push controls.

        Parameters: self - review controller with the selected committed range.
        Returns: visible review, progress, and keyboard instructions.
        """
        print(f"self={object.__repr__(self)}")
        candidate = self._push_candidate
        if candidate is None:
            result = f"🔎 push review\nNo project selected.{REVIEW_FOOTER}Esc-close"
            print(f"review_chars={len(result)}")
            return result
        branch = candidate.branch_name or "HEAD"
        title = "CLI review" if self._multiple_cli_worktrees() else "Single review"
        if self._batch_position:
            current, total = self._batch_position
            title = f"Queued review {current}/{total}"
        local = isinstance(candidate, LocalRange)
        destination = "review only" if local else f"→ {candidate.display_target}"
        lines = [
            f"{title} · {candidate.project_name}     {branch} {destination}",
            REVIEW_CONTEXT_ROW_MARKER + (candidate.repo_path if local else f"{candidate.identity} · {candidate.repo_path}"),
        ]
        controls = []
        if self._subject_pages:
            pages = len(self._subject_pages)
            if pages > 1:
                controls.append("Tab next")
            hint = f" {self._subject_page + 1}/{pages}" if pages > 1 else ""
            lines.append(f"Log{hint}   {self._subject_pages[self._subject_page]}")
        if self.message:
            lines.extend(self.message.splitlines())
        if self.loading or self.workspace is None:
            lines.extend(self._standalone_sidebar())
            controls.append("Esc-close")
        else:
            lines.extend(external_summary(self.workspace.external_delta) or [""])
            commits = self.workspace.local_commits
            lines.append(REVIEW_HUNK_ROW_MARKER + progress_row(
                iter(self.workspace.files), self.reviewed_files, REVIEW_DIFF_COLUMN_CHARS,
                candidate.count if commits is None else commits, self._following,
            ))
            ready = not self.workspace.files or self.confirm_accept
            if not self.workspace.files:
                lines.append("No code changes found in the reviewed commits.")
                lines.extend(self._standalone_sidebar())
            else:
                lines.extend(self._render_page_with_map())
                if local:
                    controls.append("A agent · Super+J return")
                else:
                    controls.append(EDITOR_BUTTON)
                if self._can_decline():
                    controls.append(DECLINE_BUTTON)
            if self._review_notice:
                lines.append(self._review_notice)
            if local:
                if not ready:
                    controls.extend([self._navigation_hint(), self._review_action_hint()])
                controls.append("Local commits · review only · Esc close")
            elif ready:
                if self._push_closes_task:
                    controls.append(REVIEW_HUNK_ROW_MARKER + "✓ reviewed · P / Enter = push or queue and close task · Esc = cancel")
                elif self._batch_position:
                    controls.append(REVIEW_HUNK_ROW_MARKER + "✓ reviewed · P / Enter = push and continue · Esc = end review")
                elif candidate.delivery_repo:
                    controls.append(REVIEW_HUNK_ROW_MARKER + "✓ reviewed · P / Enter = push or queue · Esc-close")
                else:
                    controls.append(REVIEW_HUNK_ROW_MARKER + "✓ all files reviewed · Enter push this branch · Esc close")
            else:
                controls.extend([
                    self._navigation_hint(),
                    self._review_action_hint() + "    Enter after all files are checked    "
                    + ("Esc end review" if self._batch_position else "Esc close"),
                ])
        result = review_frame(lines, controls)
        print(f"review_chars={len(result)}")
        return result

    def _present(
        self,
        *,
        visible: bool = True,
        reopen: bool = False,
        vibe_confirm: bool = False,
        after: Callable[[], object] | None = None,
    ) -> None:
        """Queue the latest overlay frame without flushing on the hotkey thread.

        Parameters: self - review controller; visible - show or hide the overlay;
            reopen - force first-frame setup; vibe_confirm - use confirmation chrome;
            after - callback invoked after the overlay is hidden.
        Returns: None.

        Normal (non-vibe) review centres on the resolved review monitor when
        the default or explicit vertical mode selects a detected
        vertical monitor; otherwise no anchor is armed and the overlay helper
        keeps its configured-primary-monitor placement.
        """
        print(f"self={object.__repr__(self)} visible={visible} reopen={reopen} vibe_confirm={vibe_confirm} after={after}")
        self._presentation_generation += 1
        generation = self._presentation_generation
        use_vibe = bool(vibe_confirm or self._vibe_confirm_ui)
        if use_vibe:
            center = self._vibe_confirm_center
        else:
            # Review anchors to the resolved review monitor only when the
            # vertical monitor is selected; otherwise no anchor is
            # armed and the helper keeps its primary-monitor placement.
            target = self._review_target
            center = target.anchor_center if target is not None else None
        action_color = WINDOW_NOTE_ACTION_SPECS[self._window_action].color

        def work() -> None:
            """Apply this frame and release the presentation lock before callbacks.

            Parameters: none.
            Returns: None.
            """
            print("parameters=none")
            with self._presentation_lock:
                with self._lock:
                    if generation != self._presentation_generation:
                        print(None)
                        return
                    text = self._render() if visible else ""
                    color, refresh = presentation_style(
                        text, self._presented_color, required=self._required_close, confirming=use_vibe, action_color=action_color,
                    )
                if not visible:
                    self._overlay_presented = False
                    self.overlay.hide()
                    self.overlay.set_color(None)
                else:
                    if reopen:
                        self._overlay_presented = False
                    if not self._overlay_presented:
                        if center is not None and hasattr(self.overlay, "set_center_at"):
                            self.overlay.set_center_at(center[0], center[1])
                        self.overlay.set_color(color)
                        self.overlay.show("", centered=True)
                        self._overlay_presented = True
                    elif refresh:
                        self.overlay.set_color(color)
                        if center is not None and hasattr(self.overlay, "set_center_at"):
                            self.overlay.set_center_at(center[0], center[1])
                    self._presented_color = color
                    self.overlay.update(text)
            if not visible and after is not None:
                after()
            print(None)

        if self.submit is not None:
            self._submit(work, name="phrase-automation-review-overlay")
            print(None)
            return
        barrier = bool(not visible or reopen or after is not None)
        self._queue_presentation(work, barrier=barrier)
        print(None)

    def _queue_presentation(
        self,
        work: Callable[[], None],
        *,
        barrier: bool,
    ) -> None:
        """Queue one frame, replacing only the latest non-barrier repaint.

        Args:
            work: Deferred render/transport closure for the requested state.
            barrier: Whether ordering must be preserved for show/hide/callback
                behavior. Plain navigation updates are latest-wins.
        """
        with self._presentation_condition:
            if (
                not barrier
                and self._presentation_queue
                and not self._presentation_queue[-1][1]
            ):
                self._presentation_queue[-1] = (work, False)
            else:
                self._presentation_queue.append((work, barrier))
            self._presentation_condition.notify()

    def _presentation_loop(self) -> None:
        """Drain coalesced overlay frames on the controller's sole UI worker."""
        while True:
            with self._presentation_condition:
                while not self._presentation_queue:
                    self._presentation_condition.wait()
                work, _barrier = self._presentation_queue.popleft()
            try:
                work()
            except Exception as error:  # overlay boundary must not kill input
                self._log("presentation_failed", error=str(error), level="warn")

    @staticmethod
    def _render_diff_line(line: DiffLine, *, selected: bool) -> str:
        marker = {
            "added": REVIEW_ADDED_ROW_MARKER,
            "removed": REVIEW_REMOVED_ROW_MARKER,
            "deleted": REVIEW_REMOVED_ROW_MARKER,
            "context": REVIEW_CONTEXT_ROW_MARKER,
            "hunk": REVIEW_HUNK_ROW_MARKER,
        }.get(line.kind, REVIEW_CONTEXT_ROW_MARKER)
        caret = "▶ " if selected else "  "
        if line.kind == "deleted":
            return f"{marker}{caret}{line.text}"
        if line.kind == "hunk":
            return f"{marker}{caret}         {line.text}"
        if line.kind == "removed":
            numbers = f"{line.old_line or '':>4}{'':>4}│"
        elif line.kind == "context":
            # Unchanged rows have no additions/removals, so show the single
            # new-file line number (same column as added rows) instead of the
            # old/new pair — even when the two differ after a shift.
            numbers = f"{'':>4}{(line.new_line or line.old_line or ''):>4} │"
        else:
            numbers = f"{line.old_line or '':>4}{line.new_line or '':>4} │"
        prefix = {"added": "+", "removed": "-", "context": " "}.get(line.kind, " ")
        return f"{marker}{caret}{numbers} {prefix}{line.text}"

    def _submit(self, work: Callable[[], None], *, name: str) -> None:
        if self.submit is not None:
            self.submit(work)
            return
        threading.Thread(target=work, name=name, daemon=True).start()

    def _log(self, event: str, *, level: str = "info", **fields) -> None:
        if self.logger is None:
            return
        getattr(self.logger, level)(f"code_review/controller.py:{event}", **fields)


def _vibe_and_skipped(
    sessions: list[ReviewSession],
    vibe_project_names: set[str],
) -> bool:
    """Return whether every session is vibe-mode (so the review is empty)."""
    if not sessions or not vibe_project_names:
        return False
    vibe, _normal = _classify_vibe(sessions, vibe_project_names)
    return bool(vibe) and not _normal


def _display_title_for_confirm(
    title: str,
    sessions: list[ReviewSession],
) -> str:
    """Return a short human label for the green vibe confirm body.

    Prefers the AI summary segment of an ACC title; falls back to the session
    task description or project name.

    Args:
        title: Compact focused kitty window title.
        sessions: Matched review sessions (may be empty).

    Returns:
        Display string for “Send … to done”.
    """
    from .sessions import _acc_title_summary

    compact = " ".join((title or "").split())
    summary = _acc_title_summary(compact.casefold())
    # _acc_title_summary returns casefolded text; re-derive from original case.
    if compact:
        parts = compact.rsplit(" - ", 2)
        if len(parts) == 3:
            ai, project, worktree = (part.strip() for part in parts)
            if (
                ai
                and project
                and worktree
                and " " not in project
                and (" " not in worktree or worktree == "no worktree")
            ):
                return ai[:120]
        if summary and summary == compact.casefold():
            return compact[:120]
        if summary:
            # Map casefolded summary length back onto original compact prefix.
            return compact[: len(summary)][:120] if len(summary) <= len(compact) else compact[:120]
    if sessions and sessions[0].task_description:
        return " ".join(sessions[0].task_description.split())[:120]
    if sessions and sessions[0].project_name:
        return sessions[0].project_name
    return compact[:120] or "feature"
