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
from .progress import Totals, already_reviewed, external_summary, progress_row
from .session_review import SessionReview
from .models import LocalRange
from .. import native
from .completion_scope import CompletionScope, SummaryAction, advance_summary, completion_label, settled
from .dismissed_merge import apply_close_dismissal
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
from .resume import ReviewStateStore
from .resume import initial_target, matching_position, saved_positions

from .controller_WindowNoteActionSpec import WindowNoteActionSpec
from .controller_accept import _impl_CodeReviewController__accept, _impl_CodeReviewController__advance_completed_worktree, _impl_CodeReviewController__advance_or_accept, _impl_CodeReviewController__advance_settled_workspace, _impl_CodeReviewController__apply_confirmed_note, _impl_CodeReviewController__apply_load_error, _impl_CodeReviewController__apply_review_refresh, _impl_CodeReviewController__apply_vibe_complete_result, _impl_CodeReviewController__apply_workspace
from .controller_apply import _impl_CodeReviewController__apply_accept_error, _impl_CodeReviewController__apply_accept_pending, _impl_CodeReviewController__apply_accept_success, _impl_CodeReviewController__approve_edits, _impl_CodeReviewController__approved_close_delivery, _impl_CodeReviewController__auto_close_vibe_result, _impl_CodeReviewController__block_unpushed_push, _impl_CodeReviewController__can_decline, _impl_CodeReviewController__can_suspend_for_editor, _impl_CodeReviewController__cancel_vibe_result_timer, _impl_CodeReviewController__check_push_approval, _impl_CodeReviewController__cli_sidebar, _impl_CodeReviewController__worktree_selection, _impl_CodeReviewController__close_confirmation_text, _impl_CodeReviewController__commit_decline, _impl_CodeReviewController__commit_edits, _impl_CodeReviewController__complete_scoped_session, _impl_CodeReviewController_close, _impl_CodeReviewController_close_session
from .controller_classify import _classify_vibe, _display_title_for_confirm, _session_requires_stack_review, _session_vibe_keys, _vibe_and_skipped, visible_diff_rows_for_height
from .controller_complete import _impl_CodeReviewController__complete_pending_note, _impl_CodeReviewController__continue_scoped_worktree_review, _impl_CodeReviewController__current_file_pages_complete, _impl_CodeReviewController__editor_error, _impl_CodeReviewController__file, _impl_CodeReviewController__file_controls, _impl_CodeReviewController__file_page_header, _impl_CodeReviewController__final_review_push_candidate, _impl_CodeReviewController__focus_agent, _impl_CodeReviewController__handle_vibe_complete_confirm_key, _impl_CodeReviewController_focus_queued_review, _impl_CodeReviewController_handle_key
from .controller_constants import DIFF_ROW_PIXELS, FAST_SCROLL_LINES, MAX_VISIBLE_DIFF_ROWS, REVIEW_CHROME_ROWS, REVIEW_MAP_COLUMN_CHARS, REVIEW_NAVIGATION, REVIEW_PADDING_PX, REVIEW_ROW_MARKERS, REVIEW_WORKTREE_INDICATOR_WIDTH, RouteDecision, VIBE_ARCHIVE_OVERLAY_COLOR, VIBE_COMPLETE_OVERLAY_COLOR, VIBE_COMPLETE_RESULT_HIDE_SECONDS, VIBE_DELETE_OVERLAY_COLOR, VIBE_TODO_OVERLAY_COLOR, WINDOW_ACTION_ARCHIVE, WINDOW_ACTION_COMPLETE, WINDOW_ACTION_DELETE, WINDOW_ACTION_TODO, WINDOW_NOTE_ACTION_SPECS
from .controller_handle import _impl_CodeReviewController__handle_empty_review, _impl_CodeReviewController__handle_pending_completion_key, _impl_CodeReviewController__inspect_return, _impl_CodeReviewController__jump_hunk, _impl_CodeReviewController__jump_page, _impl_CodeReviewController__jump_to_agent, _impl_CodeReviewController__load_push_candidate, _impl_CodeReviewController__load_selected_review, _impl_CodeReviewController__log, _impl_CodeReviewController__mark_current_page_visited, _impl_CodeReviewController__multiple_cli_worktrees, _impl_CodeReviewController__navigation_hint, _impl_CodeReviewController__next_subject, _impl_CodeReviewController__note_ids_for_title, _impl_CodeReviewController__notify_unpushed_reviewed, _impl_CodeReviewController_handle_queued_review_hint, _impl_CodeReviewController_input_passthrough, _impl_CodeReviewController_open, _impl_CodeReviewController_open_for_note, _impl_CodeReviewController_open_for_unpushed_project
from .controller_open import _impl_CodeReviewController__open_page, _impl_CodeReviewController__open_close_side_review, _impl_CodeReviewController__open_cursor, _impl_CodeReviewController__open_queued_review, _impl_CodeReviewController__open_scoped, _impl_CodeReviewController__page_count, _impl_CodeReviewController__page_metrics, _impl_CodeReviewController__position, _impl_CodeReviewController__prepare_global_review, _impl_CodeReviewController__prepare_note_review, _impl_CodeReviewController__prepare_open_requests, _impl_CodeReviewController__prepare_title_review, _impl_CodeReviewController_open_editor, _impl_CodeReviewController_open_for_title, _impl_CodeReviewController_open_for_title_action, _impl_CodeReviewController_open_located_line
from .controller_prepare import _impl_CodeReviewController__prepare_window_action, _impl_CodeReviewController__present, _impl_CodeReviewController__presentation_loop, _impl_CodeReviewController__probe_review_target, _impl_CodeReviewController__push_from_close_confirmation, _impl_CodeReviewController__push_review_ready, _impl_CodeReviewController__queue_initial_load, _impl_CodeReviewController__queue_load, _impl_CodeReviewController__queue_note_completion, _impl_CodeReviewController__queue_open, _impl_CodeReviewController__queue_side_push, _impl_CodeReviewController__queue_unpushed_load
from .controller_queue import _impl_CodeReviewController__read_close_box_anchor, _impl_CodeReviewController__queue_presentation, _impl_CodeReviewController__read_focused_window_center, _impl_CodeReviewController__read_vibe_project_names, _impl_CodeReviewController__record_delivery_review, _impl_CodeReviewController__redirect_saved_changes, _impl_CodeReviewController__remember_scoped_review, _impl_CodeReviewController__render, _impl_CodeReviewController__render_edits, _impl_CodeReviewController__render_fixed_page, _impl_CodeReviewController__render_page_with_map, _impl_CodeReviewController__render_unpushed_review, _impl_CodeReviewController__request_unpushed_push, _impl_CodeReviewController_refresh_queued_review_hint, _impl_CodeReviewController_request_decline
from .controller_restart import _impl_CodeReviewController__restart_full_review, _impl_CodeReviewController__restore_file_position, _impl_CodeReviewController__review_action_hint, _impl_CodeReviewController__review_map_lines, _impl_CodeReviewController__review_worktree_indicator, _impl_CodeReviewController__run_window_action, _impl_CodeReviewController__save_batch_request, _impl_CodeReviewController__save_position_worker, _impl_CodeReviewController__scan_scope_files, _impl_CodeReviewController__schedule_vibe_result_auto_close, _impl_CodeReviewController__select_push_candidate, _impl_CodeReviewController__selected_line, _impl_CodeReviewController__sessions_for_title_notes, _impl_CodeReviewController__sessions_for_tmux, _impl_CodeReviewController__short_review_path, _impl_CodeReviewController__show_global_review, _impl_CodeReviewController_return_to_review, _impl_CodeReviewController_set_session_provider
from .controller_show import _impl_CodeReviewController__show_edits, _impl_CodeReviewController__show_next_unvisited_page, _impl_CodeReviewController__side_push_hint, _impl_CodeReviewController__skip_review, _impl_CodeReviewController__stage_current_review, _impl_CodeReviewController__standalone_sidebar, _impl_CodeReviewController__start_side_push, _impl_CodeReviewController__submit, _impl_CodeReviewController__summary_step, _impl_CodeReviewController__suspend_for_editor, _impl_CodeReviewController__switch_file, _impl_CodeReviewController__switch_session, _impl_CodeReviewController__switch_worktree, _impl_CodeReviewController__task_review_worktrees, _impl_CodeReviewController__verify_push, _impl_CodeReviewController__vibe_confirm_matched_sessions
from .controller_visible import _impl_CodeReviewController__visible_diff_rows, _impl_CodeReviewController__visual_diff_rows, _impl_CodeReviewController__warm_visual_cache, _impl_CodeReviewController__window_action_allows_push, _impl_CodeReviewController__window_action_callable, _impl_CodeReviewController__worktree_branch, _impl_CodeReviewController__worktree_path



from .completion_scope import file_number as _file_number
from .session_completion import (
    session_delivery as _session_delivery, handle_delivery_choice as _handle_delivery_choice,
    submit_session as _submit_session, SessionDelivery,
    remaining_worktrees as _remaining_worktrees,
)
from .controller_skip import skip_walkthrough as _skip_walkthrough
from .controller_skip_queue import QueueSkip, queue_skip_enabled as _queue_skip_enabled, skip_queue as _skip_queue
from .controller_skip_session import SessionSkip, session_skip_enabled as _session_skip_enabled
from .scan_window import begin_scan as _begin_scan, cancel_scan as _cancel_scan, claim_scan as _claim_scan, scan_is_current as _scan_is_current


class CodeReviewController:
    """Drive session/worktree/file review and asynchronous acceptance."""
    skip_walkthrough = _skip_walkthrough
    skip_queue = _skip_queue
    queue_skip_enabled = _queue_skip_enabled
    session_skip_enabled = _session_skip_enabled
    _queue_skip: QueueSkip | None = None
    _session_skip: SessionSkip | None = None
    begin_scan = _begin_scan
    scan_is_current = _scan_is_current
    claim_scan = _claim_scan
    cancel_scan = _cancel_scan
    _scan_message = ""
    _scan_handoff = False
    _session_delivery = _session_delivery
    _handle_delivery_choice = _handle_delivery_choice
    _submit_session = _submit_session
    _remaining_worktrees = _remaining_worktrees
    _advance_completed_worktree = _impl_CodeReviewController__advance_completed_worktree
    _file_number = _file_number

    queued_review_hint = None

    review_sessions_ready: threading.Event | None = None

    _push_closes_task = False

    _accepted_worktrees: set[str] | None = None

    _required_close = False
    _close_source = ""

    # Optional pointer probe; a taskbar close starts wherever its tile is.
    pointer_position_provider: Callable[[], tuple[int, int] | None] | None = None

    _presented_color: str | None = None
    _presented_center: tuple[int, int] | None = None

    apply_reviewed_note: Callable[[str, str, str], object] | None = None

    _close_push_candidate: UnpushedPushCandidate | None = None

    _close_push_reviewed = False

    _session_plan: SessionReview | None = None

    _scope: CompletionScope | None = None

    _scope_progress: dict[Path, ReviewPosition] | None = None

    _push_after_check = False

    _baseline: editor_changes.Snapshot | None = None

    _edits: editor_changes.Edits | None = None

    _combined = False

    _suspended_generation: int | None = None

    _decline_generation: int | None = None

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
        # Zero-based pages that were actually displayed for each file. Kept
        # separate from ``reviewed_files`` because a file earns its check only
        # after all of its pages have been seen and the user presses Right.
        # Owns the selected file and line, seen pages, reviewed files and laid out rows.
        self.reader = native.review_module().Reader()
        # Draws the review map and keeps where its worktree list was scrolled.
        self.checklist = native.review_module().Checklist()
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
        # Absolute screen centre used for the compact close box (focused kitty).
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

    @property
    def file_index(self):
        """Read the selected file number.

        Parameters: self - review controller.
        Returns: the selected file number.
        """
        result = self.reader.file_index
        print(f"file_index={result}")
        return result

    @property
    def line_index(self):
        """Read the selected diff line number.

        Parameters: self - review controller.
        Returns: the selected diff line number.
        """
        result = self.reader.line_index
        print(f"line_index={result}")
        return result

    @property
    def reviewed_files(self):
        """Read the names of the reviewed files.

        Parameters: self - review controller.
        Returns: the names of the reviewed files.
        """
        result = self.reader.reviewed_files
        print(f"reviewed_files={result}")
        return result

    @property
    def visited_pages(self):
        """Read the displayed pages of each file.

        Parameters: self - review controller.
        Returns: the displayed pages of each file.
        """
        result = self.reader.visited_pages
        print(f"visited_pages={result}")
        return result

    def _probe_review_target(self):
        return _impl_CodeReviewController__probe_review_target(self)
    def _visible_diff_rows(self):
        return _impl_CodeReviewController__visible_diff_rows(self)
    def set_session_provider(self, provider: Callable[[], list[ReviewSession]]):
        return _impl_CodeReviewController_set_session_provider(self, provider)
    def _queue_open(self, prepare: Callable[[], Callable[[int], RouteDecision]], *, on_close: Callable[[], object] | None=None, source: str=""):
        """Schedule preparation of the latest review.
        Parameters: self - review controller; prepare - review worker; on_close - optional exit callback.
            source - initiating control, including confirmed taskbar clicks.
        Returns: the key routing decision.
        """
        print(f"source={source} self={object.__repr__(self)} prepare={object.__repr__(prepare)} on_close={object.__repr__(on_close) if on_close else None}")
        result = _impl_CodeReviewController__queue_open(self, prepare, on_close=on_close, source=source)
        print(result)
        return result
    def _prepare_open_requests(self):
        return _impl_CodeReviewController__prepare_open_requests(self)
    def _read_vibe_project_names(self):
        return _impl_CodeReviewController__read_vibe_project_names(self)
    def open(self, *, force: bool=False):
        return _impl_CodeReviewController_open(self, force=force)
    def _prepare_global_review(self, force: bool):
        return _impl_CodeReviewController__prepare_global_review(self, force)
    def _show_global_review(self, generation: int, *, all_sessions: list[ReviewSession], vibe_names: set[str], force: bool):
        return _impl_CodeReviewController__show_global_review(self, generation, all_sessions=all_sessions, vibe_names=vibe_names, force=force)
    def open_for_note(self, note_id: str, *, on_close: Callable[[], object] | None=None):
        return _impl_CodeReviewController_open_for_note(self, note_id, on_close=on_close)
    def _prepare_note_review(self, note_id: str, on_close: Callable[[], object] | None):
        return _impl_CodeReviewController__prepare_note_review(self, note_id, on_close)
    def open_for_unpushed_project(self, candidate: UnpushedPushCandidate | LocalRange, *, on_push: Callable[[UnpushedPushCandidate], object], on_reviewed: Callable[[UnpushedPushCandidate], object], on_close: Callable[[], object], closes_task: bool=False, batch_position: tuple[int, int] | None=None, following: Totals=Totals(), session_plan: SessionReview | None=None, save_submission: Callable[[UnpushedPushCandidate], object] | None=None, queue_skip: QueueSkip | None=None, session_skip: SessionSkip | None=None):
        """Open the committed review facade for one candidate or CLI session plan.

        Parameters: self - review controller; candidate - selected range; on_push - approval callback;
            on_reviewed - completion callback; on_close - exit callback; closes_task - close CLI on push;
            batch_position - queue progress; following - later workload; session_plan - CLI ranges;
            save_submission - durable saver; queue_skip - batch skip access; session_skip - CLI skip access.
        Returns: key routing decision after scheduling the review.
        """
        print(f"self={object.__repr__(self)} candidate={candidate.repo_path} on_push={on_push} on_reviewed={on_reviewed} on_close={on_close} closes_task={closes_task} batch_position={batch_position} following={following} session_plan={object.__repr__(session_plan) if session_plan else None} save_submission={save_submission} queue_skip={queue_skip} session_skip={session_skip}")
        result = _impl_CodeReviewController_open_for_unpushed_project(self, candidate, on_push=on_push, on_reviewed=on_reviewed, on_close=on_close, closes_task=closes_task, batch_position=batch_position, following=following, session_plan=session_plan, save_submission=save_submission, queue_skip=queue_skip, session_skip=session_skip)
        print(result)
        return result
    def _load_push_candidate(self, candidate: UnpushedPushCandidate | LocalRange, following: Totals, *, reopen: bool):
        return _impl_CodeReviewController__load_push_candidate(self, candidate, following, reopen=reopen)
    def open_for_title(self, title: str, *, tmux_name: str='', source: str="f4"):
        """Open the review for a title or exact terminal.
        Parameters: self - review controller; title - private window title; tmux_name - optional exact terminal.
            source - initiating control, including confirmed taskbar clicks.
        Returns: the key routing decision.
        """
        print(f"source={source} self={object.__repr__(self)} title=<private> tmux_name=<private>")
        result = _impl_CodeReviewController_open_for_title(self, title, tmux_name=tmux_name, source=source)
        print(result)
        return result
    def _prepare_title_review(self, title: str, *, tmux_name: str=''):
        return _impl_CodeReviewController__prepare_title_review(self, title, tmux_name=tmux_name)
    def _sessions_for_tmux(self, sessions: list[ReviewSession], tmux_name: str):
        return _impl_CodeReviewController__sessions_for_tmux(self, sessions, tmux_name)
    def _sessions_for_title_notes(self, all_sessions: list[ReviewSession], title_note_ids: list[str]):
        return _impl_CodeReviewController__sessions_for_title_notes(self, all_sessions, title_note_ids)
    def open_for_title_action(self, title: str, action: str, *, tmux_name: str=''):
        return _impl_CodeReviewController_open_for_title_action(self, title, action, tmux_name=tmux_name)
    def _prepare_window_action(self, sessions: list[ReviewSession], title: str, note_ids: list[str], action: str, tmux_name: str):
        return _impl_CodeReviewController__prepare_window_action(self, sessions, title, note_ids, action, tmux_name)
    def _note_ids_for_title(self, title: str):
        return _impl_CodeReviewController__note_ids_for_title(self, title)
    def _read_close_box_anchor(self, tmux_name: str):
        return _impl_CodeReviewController__read_close_box_anchor(self, tmux_name)
    def _read_focused_window_center(self):
        return _impl_CodeReviewController__read_focused_window_center(self)
    def _vibe_confirm_matched_sessions(self, generation: int | None, *, sessions: list[ReviewSession], title: str, note_ids: list[str] | None=None, action: str=WINDOW_ACTION_COMPLETE, center: tuple[int, int] | None=None, vibe_names: set[str] | None=None):
        return _impl_CodeReviewController__vibe_confirm_matched_sessions(self, generation, sessions=sessions, title=title, note_ids=note_ids, action=action, center=center, vibe_names=vibe_names)
    def _window_action_callable(self, action: str):
        return _impl_CodeReviewController__window_action_callable(self, action)
    def _handle_vibe_complete_confirm_key(self, code: int):
        return _impl_CodeReviewController__handle_vibe_complete_confirm_key(self, code)
    def _run_window_action(self, note_ids: list[str], display: str, action: str, *, tmux_name: str=''):
        return _impl_CodeReviewController__run_window_action(self, note_ids, display, action, tmux_name=tmux_name)
    def _apply_confirmed_note(self, action: str, note_id: str, tmux_name: str):
        return _impl_CodeReviewController__apply_confirmed_note(self, action, note_id, tmux_name)
    def _apply_vibe_complete_result(self, display: str, completed: list[str], errors: list[str], *, action: str=WINDOW_ACTION_COMPLETE):
        return _impl_CodeReviewController__apply_vibe_complete_result(self, display, completed, errors, action=action)
    def _open_scoped(self, generation: int, *, sessions: list[ReviewSession], origin: str, empty_message: str, on_close: Callable[[], object] | None=None, vibe_names: set[str] | None=None, required_close: bool=False, window_action: str=WINDOW_ACTION_COMPLETE, box_center: tuple[int, int] | None=None):
        return _impl_CodeReviewController__open_scoped(self, generation, sessions=sessions, origin=origin, empty_message=empty_message, on_close=on_close, vibe_names=vibe_names, required_close=required_close, window_action=window_action, box_center=box_center)
    def close(self):
        return _impl_CodeReviewController_close(self)
    def _schedule_vibe_result_auto_close(self):
        return _impl_CodeReviewController__schedule_vibe_result_auto_close(self)
    def _auto_close_vibe_result(self, timer: threading.Timer):
        return _impl_CodeReviewController__auto_close_vibe_result(self, timer)
    def _cancel_vibe_result_timer(self):
        return _impl_CodeReviewController__cancel_vibe_result_timer(self)
    def scroll_worktrees(self, direction: str) -> bool:
        """Scroll the worktree list without changing the selected checkout or file.

        Parameters: self - review controller; direction - wheel direction, "up" or "down".
        Returns: whether a worktree list was there to scroll.
        """
        print(f"self={object.__repr__(self)} direction={direction}")
        with self._lock:
            result = bool(self.active and not self._vibe_confirm_ui and self._multiple_cli_worktrees())
            if result:
                self.checklist.scroll(direction == "down", self._worktree_selection())
                self._present()
        print(result)
        return result

    def handle_key(self, code: int, *, ctrl_down: bool=False, alt_down: bool=False, shift_down: bool=False):
        return _impl_CodeReviewController_handle_key(self, code, ctrl_down=ctrl_down, alt_down=alt_down, shift_down=shift_down)
    def _summary_step(self):
        return _impl_CodeReviewController__summary_step(self)
    def _handle_empty_review(self, code: int, *, plain: bool):
        return _impl_CodeReviewController__handle_empty_review(self, code, plain=plain)
    @property
    def input_passthrough(self):
        return _impl_CodeReviewController_input_passthrough(self)
    def _load_selected_review(self, root: Path, completion: bool, required_close: bool):
        return _impl_CodeReviewController__load_selected_review(self, root, completion, required_close)
    def _scan_scope_files(self, scope: CompletionScope, paths: tuple[str, ...], positions: tuple[ReviewPosition, ...], required: bool):
        return _impl_CodeReviewController__scan_scope_files(self, scope, paths, positions, required)
    def _queue_initial_load(self, *, resume: bool=True, summary_action: SummaryAction='auto'):
        return _impl_CodeReviewController__queue_initial_load(self, resume=resume, summary_action=summary_action)
    def _queue_load(self, path: str | Path):
        return _impl_CodeReviewController__queue_load(self, path)
    def _queue_unpushed_load(self, candidate: UnpushedPushCandidate | LocalRange):
        return _impl_CodeReviewController__queue_unpushed_load(self, candidate)
    def _apply_workspace(self, generation: int, requested: Path, workspace: ReviewWorkspace, *, restore: ReviewPosition | None=None, session_index: int | None=None, continue_published: bool=False, selected: bool=False):
        return _impl_CodeReviewController__apply_workspace(self, generation, requested, workspace, restore=restore, session_index=session_index, continue_published=continue_published, selected=selected)
    def _restore_file_position(self, workspace: ReviewWorkspace, restore: ReviewPosition):
        return _impl_CodeReviewController__restore_file_position(self, workspace, restore)
    def _advance_settled_workspace(self, workspace: ReviewWorkspace, push_candidate: UnpushedPushCandidate | None, continue_published: bool, selected: bool=False):
        return _impl_CodeReviewController__advance_settled_workspace(self, workspace, push_candidate, continue_published, selected)
    def _task_review_worktrees(self, workspace: ReviewWorkspace):
        return _impl_CodeReviewController__task_review_worktrees(self, workspace)
    def _apply_load_error(self, generation: int, error: Exception):
        return _impl_CodeReviewController__apply_load_error(self, generation, error)
    def _switch_session(self, offset: int):
        return _impl_CodeReviewController__switch_session(self, offset)
    def _multiple_cli_worktrees(self):
        return _impl_CodeReviewController__multiple_cli_worktrees(self)
    def _navigation_hint(self):
        return _impl_CodeReviewController__navigation_hint(self)
    def _stage_current_review(self):
        return _impl_CodeReviewController__stage_current_review(self)
    def _remember_scoped_review(self, position: ReviewPosition | None):
        return _impl_CodeReviewController__remember_scoped_review(self, position)
    def _switch_worktree(self, offset: int):
        return _impl_CodeReviewController__switch_worktree(self, offset)
    def _advance_or_accept(self):
        return _impl_CodeReviewController__advance_or_accept(self)
    def _skip_review(self):
        return _impl_CodeReviewController__skip_review(self)
    def _accept(self, action=None, *, advance_only=False):
        """Start verification of the selected review.
        Parameters: self - active review controller; action - optional final delivery choice;
            advance_only - pause before any local commit when advancing automatically.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} action={action} advance_only={advance_only}")
        result = _impl_CodeReviewController__accept(self, action, advance_only=advance_only)
        print(result)
        return result
    def _approved_close_delivery(self, root: Path, reviewed_files: tuple[DiffFile, ...]):
        return _impl_CodeReviewController__approved_close_delivery(self, root, reviewed_files)
    def _side_push_hint(self):
        return _impl_CodeReviewController__side_push_hint(self)
    def _window_action_allows_push(self):
        return _impl_CodeReviewController__window_action_allows_push(self)
    def _start_side_push(self):
        return _impl_CodeReviewController__start_side_push(self)
    def _queue_side_push(self, candidate: UnpushedPushCandidate):
        return _impl_CodeReviewController__queue_side_push(self, candidate)
    def _open_close_side_review(self, candidate: UnpushedPushCandidate, *, close_after: bool=False):
        return _impl_CodeReviewController__open_close_side_review(self, candidate, close_after=close_after)
    def _record_delivery_review(self, candidate: UnpushedPushCandidate):
        return _impl_CodeReviewController__record_delivery_review(self, candidate)
    def refresh_queued_review_hint(self, primary: str, *, waiting: str='', published: bool=False, announce: bool=True, runner=subprocess.run):
        return _impl_CodeReviewController_refresh_queued_review_hint(self, primary, waiting=waiting, published=published, announce=announce, runner=runner)
    def handle_queued_review_hint(self, code: int, *, allow_open: bool=True):
        return _impl_CodeReviewController_handle_queued_review_hint(self, code, allow_open=allow_open)
    def _open_queued_review(self, hinted: UnpushedPushCandidate, generation: int):
        return _impl_CodeReviewController__open_queued_review(self, hinted, generation)
    def focus_queued_review(self, candidate: UnpushedPushCandidate):
        return _impl_CodeReviewController_focus_queued_review(self, candidate)
    def _focus_agent(self, root: Path, preferred: str, *, frame: str=''):
        return _impl_CodeReviewController__focus_agent(self, root, preferred, frame=frame)
    def _jump_to_agent(self):
        return _impl_CodeReviewController__jump_to_agent(self)
    def _request_unpushed_push(self):
        return _impl_CodeReviewController__request_unpushed_push(self)
    def _save_batch_request(self, generation, candidate, save, advance):
        return _impl_CodeReviewController__save_batch_request(self, generation, candidate, save, advance)
    def _push_review_ready(self):
        return _impl_CodeReviewController__push_review_ready(self)
    def _block_unpushed_push(self):
        return _impl_CodeReviewController__block_unpushed_push(self)
    def _notify_unpushed_reviewed(self):
        return _impl_CodeReviewController__notify_unpushed_reviewed(self)
    def _apply_review_refresh(self, root: Path, workspace: ReviewWorkspace, message: str):
        return _impl_CodeReviewController__apply_review_refresh(self, root, workspace, message)
    def _continue_scoped_worktree_review(self, session: ReviewSession):
        return _impl_CodeReviewController__continue_scoped_worktree_review(self, session)
    def _apply_accept_pending(self, session: ReviewSession, commit: str, subject: str, *, result_label: str='Committed', generation: int | None=None, push_candidate: UnpushedPushCandidate | None=None, push_reviewed: bool=False):
        return _impl_CodeReviewController__apply_accept_pending(self, session, commit, subject, result_label=result_label, generation=generation, push_candidate=push_candidate, push_reviewed=push_reviewed)
    def close_session(self, tmux_name: str):
        return _impl_CodeReviewController_close_session(self, tmux_name)
    def _final_review_push_candidate(self):
        return _impl_CodeReviewController__final_review_push_candidate(self)
    def _push_from_close_confirmation(self, candidate: UnpushedPushCandidate, *, close_after: bool=False):
        return _impl_CodeReviewController__push_from_close_confirmation(self, candidate, close_after=close_after)
    def _close_confirmation_text(self, session: ReviewSession):
        return _impl_CodeReviewController__close_confirmation_text(self, session)
    def _handle_pending_completion_key(self, code: int):
        return _impl_CodeReviewController__handle_pending_completion_key(self, code)
    def _complete_scoped_session(self, session: ReviewSession, *, commit: str='', subject: str='', result_label: str='', silent: bool=False):
        return _impl_CodeReviewController__complete_scoped_session(self, session, commit=commit, subject=subject, result_label=result_label, silent=silent)
    def _queue_note_completion(self, note_ids: list[str], display: str, *, tmux_name: str='', push_candidate: UnpushedPushCandidate | SessionDelivery | None=None):
        """Forward a confirmed task completion to the job coordinator.
        Parameters: self - reviewer; note_ids - selected notes; display - private job label;
            tmux_name - initiating terminal; push_candidate - approved delivery or session group, if any.
        Returns: the input routing decision.
        """
        print(f"self={object.__repr__(self)} note_ids={note_ids} display=<redacted> tmux_name={tmux_name} "
              f"push_candidate={object.__repr__(push_candidate) if push_candidate else None}")
        result = _impl_CodeReviewController__queue_note_completion(
            self, note_ids, display, tmux_name=tmux_name, push_candidate=push_candidate,
        )
        print(result)
        return result
    def _complete_pending_note(self, note_id: str, commit: str, subject: str, *, result_label: str, tmux_name: str=''):
        return _impl_CodeReviewController__complete_pending_note(self, note_id, commit, subject, result_label=result_label, tmux_name=tmux_name)
    def _apply_accept_success(self, commit: str, subject: str, *, linked_note: bool, note_completed: bool, note_error: str, result_label: str='Committed'):
        return _impl_CodeReviewController__apply_accept_success(self, commit, subject, linked_note=linked_note, note_completed=note_completed, note_error=note_error, result_label=result_label)
    def _apply_accept_error(self, error: Exception):
        return _impl_CodeReviewController__apply_accept_error(self, error)
    def _check_push_approval(self, *, push: bool):
        return _impl_CodeReviewController__check_push_approval(self, push=push)
    def _verify_push(self, generation: int, baseline: editor_changes.Snapshot):
        return _impl_CodeReviewController__verify_push(self, generation, baseline)
    def _redirect_saved_changes(self, generation: int, baseline: editor_changes.Snapshot):
        return _impl_CodeReviewController__redirect_saved_changes(self, generation, baseline)
    def _inspect_return(self, generation: int, before: editor_changes.Snapshot, current: editor_changes.Snapshot | None=None):
        return _impl_CodeReviewController__inspect_return(self, generation, before, current)
    def _editor_error(self, generation: int, error: Exception):
        return _impl_CodeReviewController__editor_error(self, generation, error)
    def _show_edits(self, *, combined: bool):
        return _impl_CodeReviewController__show_edits(self, combined=combined)
    def _approve_edits(self):
        return _impl_CodeReviewController__approve_edits(self)
    def _commit_edits(self, generation: int, edits: editor_changes.Edits):
        return _impl_CodeReviewController__commit_edits(self, generation, edits)
    def _restart_full_review(self, generation: int, before: editor_changes.Snapshot):
        return _impl_CodeReviewController__restart_full_review(self, generation, before)
    def _render_edits(self):
        return _impl_CodeReviewController__render_edits(self)
    def return_to_review(self):
        return _impl_CodeReviewController_return_to_review(self)
    def _can_decline(self):
        return _impl_CodeReviewController__can_decline(self)
    def request_decline(self):
        return _impl_CodeReviewController_request_decline(self)
    def _commit_decline(self, generation: int, workspace: ReviewWorkspace, before: editor_changes.Snapshot, file: DiffFile):
        return _impl_CodeReviewController__commit_decline(self, generation, workspace, before, file)
    def open_editor(self):
        return _impl_CodeReviewController_open_editor(self)
    def _can_suspend_for_editor(self):
        return _impl_CodeReviewController__can_suspend_for_editor(self)
    def _open_cursor(self):
        return _impl_CodeReviewController__open_cursor(self)
    def open_located_line(self, target: Path, target_line: int):
        return _impl_CodeReviewController_open_located_line(self, target, target_line)
    def _suspend_for_editor(self, target: Path, target_line: int):
        return _impl_CodeReviewController__suspend_for_editor(self, target, target_line)
    def _jump_hunk(self, offset: int):
        return _impl_CodeReviewController__jump_hunk(self, offset)
    def _jump_page(self, offset: int):
        return _impl_CodeReviewController__jump_page(self, offset)
    def _switch_file(self, offset: int):
        return _impl_CodeReviewController__switch_file(self, offset)
    def _page_count(self, file: DiffFile):
        return _impl_CodeReviewController__page_count(self, file)
    def _mark_current_page_visited(self):
        return _impl_CodeReviewController__mark_current_page_visited(self)
    def _current_file_pages_complete(self):
        return _impl_CodeReviewController__current_file_pages_complete(self)
    def _show_next_unvisited_page(self):
        return _impl_CodeReviewController__show_next_unvisited_page(self)
    def _position(self):
        return _impl_CodeReviewController__position(self)
    def _save_position_worker(self, position: ReviewPosition):
        return _impl_CodeReviewController__save_position_worker(self, position)
    def _worktree_path(self):
        return _impl_CodeReviewController__worktree_path(self)
    def _worktree_branch(self):
        return _impl_CodeReviewController__worktree_branch(self)
    def _file(self):
        return _impl_CodeReviewController__file(self)
    def _selected_line(self):
        return _impl_CodeReviewController__selected_line(self)
    def _page_metrics(self, file: DiffFile | None=None):
        return _impl_CodeReviewController__page_metrics(self, file)
    def _open_page(self, page: int):
        """Select a page of the current file.

        Parameters: self - review controller; page - zero-based page to display.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} page={page}")
        _impl_CodeReviewController__open_page(self, page)
        print(None)

    def _render_fixed_page(self, file: DiffFile):
        return _impl_CodeReviewController__render_fixed_page(self, file)
    def _warm_visual_cache(self):
        return _impl_CodeReviewController__warm_visual_cache(self)
    def _visual_diff_rows(self, file: DiffFile):
        return _impl_CodeReviewController__visual_diff_rows(self, file)
    @staticmethod
    def _short_review_path(path: str, *, width: int=28):
        return _impl_CodeReviewController__short_review_path(path, width=width)
    def _worktree_selection(self):
        return _impl_CodeReviewController__worktree_selection(self)
    def _cli_sidebar(self, opened: dict | None = None):
        return _impl_CodeReviewController__cli_sidebar(self, opened)
    def _standalone_sidebar(self):
        return _impl_CodeReviewController__standalone_sidebar(self)
    def _review_map_lines(self):
        return _impl_CodeReviewController__review_map_lines(self)
    def _review_action_hint(self):
        return _impl_CodeReviewController__review_action_hint(self)
    def _render_page_with_map(self):
        return _impl_CodeReviewController__render_page_with_map(self)
    def _file_page_header(self):
        return _impl_CodeReviewController__file_page_header(self)
    def _review_worktree_indicator(self):
        return _impl_CodeReviewController__review_worktree_indicator(self)
    def _render(self):
        return _impl_CodeReviewController__render(self)
    def _file_controls(self, session: ReviewSession):
        return _impl_CodeReviewController__file_controls(self, session)
    def _select_push_candidate(self, candidate: UnpushedPushCandidate | LocalRange):
        return _impl_CodeReviewController__select_push_candidate(self, candidate)
    def _next_subject(self):
        return _impl_CodeReviewController__next_subject(self)
    def _render_unpushed_review(self):
        return _impl_CodeReviewController__render_unpushed_review(self)
    def _present(self, *, visible: bool=True, reopen: bool=False, vibe_confirm: bool=False, after: Callable[[], object] | None=None):
        return _impl_CodeReviewController__present(self, visible=visible, reopen=reopen, vibe_confirm=vibe_confirm, after=after)
    def _queue_presentation(self, work: Callable[[], None], *, barrier: bool):
        return _impl_CodeReviewController__queue_presentation(self, work, barrier=barrier)
    def _presentation_loop(self):
        return _impl_CodeReviewController__presentation_loop(self)
    def _submit(self, work: Callable[[], None], *, name: str):
        return _impl_CodeReviewController__submit(self, work, name=name)
    def _log(self, event: str, *, level: str='info', **fields):
        return _impl_CodeReviewController__log(self, event, level=level, **fields)
