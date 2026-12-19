"""Default-state initializers for :class:`~src.hotkey.notes_mode.NotesModeController`.

``NotesModeController.__init__`` used to inline every default value for the
overlay's subsystems. The blocks that depend only on the controller (no injected
collaborators) live here instead, one function per subsystem group, so the
constructor reads as a list of wiring steps.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import threading

from collections.abc import (
    Callable,
)
from datetime import (
    datetime,
    timedelta,
)
from ..notes.dispatch_skills import (
    DispatchSkill,
)
from ..notes.date_phrase import (
    DatePhraseResult,
)
from ..notes.goal_refinement import (
    GoalRefinementProgress,
    GoalRefinementResult,
)
from ..notes.task_split import TaskSplitResult
from ..agent_monitor.auto_shutdown import (
    AutoShutdownController,
)
from ..agent_monitor.status import (
    AgentRunStatus,
)
from ..notes.browse_filter import (
    FILTER_CATEGORIES,
)
from .model_catalog import (
    ModelOption,
)
from ..notes.notes_store import (
    AgentPreset,
    GroupEntry,
    NoteEntry,
    NotesStore,
    ProjectCompletion,
    ProjectEntry,
    TagEntry,
)
from ..notes.project_commits import (
    RecentCommitLog,
)
from ..notes.repo_clone_menu import (
    DEFAULT_OWNER as CLONE_DEFAULT_OWNER,
    CloneFetchProgress,
    CloneMenuRow,
    ClonePlanItem,
)
from ..notes.agent_continue import (
    continue_note_agent,
    note_has_registry_link,
)
from .line_editor import (
    LineEditor,
)
from .multiline_editor import (
    MultiLineEditor,
)
from .notes_session_suspend import (
    SessionSnapshot,
)
from .notes_mode_constants import (
    TIMELINE_DEFAULT_DIRECTION,
    TIMELINE_DEFAULT_HOURS,
    WorktreeBreakdownRow,
    _EXTERNAL_EDIT_PENDING,
    _PROJECT_DEFAULT_COLOR,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .notes_mode import NotesModeController


def daemon_thread_runner(name: str) -> Callable[[Callable[[], None]], None]:
    """Build the default "run this off the evdev loop" runner for a subsystem.

    Every blocking collaborator in the overlay (chat handoff, session cleanup,
    project export, dupecheck, …) is injected as a ``Callable[[Callable[[],
    None]], None]`` so tests can run it synchronously, and defaults to the exact
    same daemon-thread launch. This helper owns that one default instead of
    repeating it per subsystem (see AGENTS.md "Input / evdev safety").

    Args:
        name: Thread name used for the spawned daemon thread, so the runner is
            identifiable in stack dumps and logs.

    Returns:
        A callable that starts ``target`` on a new daemon thread and returns
        immediately.
    """

    def _run(target: Callable[[], None]) -> None:
        threading.Thread(target=target, name=name, daemon=True).start()

    return _run


def init_background_job_state(controller: "NotesModeController") -> None:
    """Reset goal-refinement, commit-log, worktree-diff and model-catalog job state.

    Args:
        controller: The notes-mode controller whose state is being reset.
    """
    controller._goal_refinement_lock = threading.Lock()
    controller._goal_refinement_pending: tuple[
        GoalRefinementProgress, GoalRefinementResult | None
    ] | None = None
    controller._goal_refinement_progress = GoalRefinementProgress(0, "Queued…")
    controller._goal_refinement_result: GoalRefinementResult | None = None
    controller._goal_refinement_running = False
    controller._goal_refinement_applying = False
    controller._goal_refinement_request_id = 0
    controller._goal_refinement_targets: tuple[NoteEntry, ...] = ()
    controller._goal_refinement_stores: dict[str, NotesStore] = {}
    controller._goal_questions: tuple[str, ...] = ()
    controller._goal_answer_editor = LineEditor()
    # The Enter press accepting refined text may be duplicated by several
    # grabbed input interfaces. Keep every duplicate swallowed until the
    # physical release so it cannot fall through to the agent-model menu.
    controller._goal_accept_enter_held = False
    controller._task_split_lock = threading.Lock()
    controller._task_split_pending: tuple[int, TaskSplitResult] | None = None
    controller._task_split_request_id = 0
    controller._task_split_target: NoteEntry | None = None
    controller._task_split_result: TaskSplitResult | None = None
    controller._task_split_running = False
    controller._task_split_applying = False
    controller._task_split_prompt_editor = LineEditor()
    controller._backlog_review_entries: tuple[NoteEntry, ...] = ()
    controller._backlog_review_ids: tuple[str, ...] = ()
    controller._backlog_review_index = 0
    controller._backlog_review_active = False
    controller._backlog_review_unavailable_ids: set[str] = set()
    controller._model_catalog_discovered: dict[str, tuple[ModelOption, ...]] = {}
    controller._model_catalog_refresh_lock = threading.Lock()
    controller._model_catalog_refresh_result: tuple[
        str, tuple[ModelOption, ...], str | None
    ] | None = None
    controller._model_catalog_refresh_pending = False
    # Project commit-log submenu (P → C). The log is read by a worker
    # thread so evdev never blocks on Git; the result is handed back
    # through the lock and applied by the drain on the hotkey thread.
    controller._commit_log_project_id: str | None = None
    controller._commit_log_project_name = ""
    controller._commit_log_repo_path = ""
    controller._commit_log: RecentCommitLog | None = None
    controller._commit_log_cursor = 0
    controller._commit_log_pending = False
    controller._commit_log_message = ""
    controller._commit_log_lock = threading.Lock()
    controller._commit_log_result: tuple[
        str, RecentCommitLog | None, str | None
    ] | None = None
    # Alt+W worktree-diff breakdown: flat per-checkout rows covering every
    # visible project (clean and unscanned included), rebuilt from the
    # cached diff summaries every time the submenu is opened.
    controller._worktree_diff_rows: list[WorktreeBreakdownRow] = []
    controller._worktree_diff_partial: tuple[str, ...] = ()
    controller._worktree_diff_cursor = 0
    # Digit filter of the Alt+W submenu: the project ids the breakdown is
    # narrowed to. An empty set means "no filter" and shows every project,
    # so the submenu opens complete and only narrows when the user asks.
    controller._worktree_diff_filter: set[str] = set()
    # The projects the digit keys address, in store order, plus the slot
    # page they are drawn from (Ctrl+←/→ cycles it, like the projects menu).
    controller._worktree_diff_projects: list[ProjectEntry] = []
    controller._worktree_diff_page = 0
    # Set while the shared agent selector was opened from the Alt+W
    # breakdown ("a"): the worktree checkout the new instance must run in.
    # None means the selector is doing a normal note send.
    controller._agent_worktree_launch: str | None = None
    # Per-paint snapshot of the In Progress behind-master badges: note id ->
    # commits the note's worktree is missing from its repository's primary
    # branch, plus the largest such count among the rows currently listed.
    # Rebuilt by ``_refresh_worktree_behind_scale`` at the top of every active
    # render, so the color ramp always normalizes over what is on screen.
    controller._behind_by_note_id: dict[str, int] = {}
    controller._behind_scale_max = 0
    # Memoized worktree-name -> directory resolutions for those badges, so a
    # paint costs no repeated ``isdir`` walks over the shared worktree store.
    controller._behind_worktree_path_cache: dict[tuple, str | None] = {}
    controller.active = False
    controller.mode = "view"  # "view", "compose", "deadline", "notify_before", or "event"
    # Which list the view mode is showing: the active stash ("active"), the
    # used-notes history ("history", Home) or the done-tasks list ("done",
    # D). Home/D toggle between them and the active list.
    controller.list_kind = "active"
    controller.notes: list[str] = []
    # F10 sort mode. When True every list the overlay shows is re-ordered
    # most recently edited first (see ``notes_store.sort_by_last_edited``),
    # ignoring pin and priority. It is a *sort*, not a view: no list_kind
    # changes, rows stay in their own section, and section membership,
    # counts, and headers are untouched.
    controller._last_edited_sort = False
    # F11 sort mode. The energy-level twin of the F10 sort: every list the
    # overlay shows is re-ordered so the notes whose chronotype matches the
    # current part of the day lead, then the neighbouring bands, with unset
    # ("anytime") notes last (see ``notes_store.sort_by_chronotype``). Like
    # F10 it is a *sort*, not a view — section membership, counts and
    # headers are untouched — and the two are mutually exclusive.
    controller._chronotype_sort = controller._read_persisted_chronotype_sort()
    # The Bench (F6/F7). Benched notes stay in their own collection with all
    # of their metadata intact but are hidden from every active section
    # until F7 reveals them; a small footer line reports how many are
    # waiting. Both counters are recomputed on every list reload:
    # ``_benched_total`` counts every benched note in the active sections
    # regardless of the reveal state (the footer always reports it), while
    # ``_benched_hidden`` counts only the ones actually dropped from the
    # rendered lists and is therefore zero while the bench is revealed.
    # The reveal state is persisted, so F7 survives a restart of the app.
    controller.bench_revealed = controller._read_persisted_bench_reveal()
    controller._benched_hidden = 0
    controller._benched_total = 0
    # Todo rows (``current_notes``); in-progress and blocked rows live separately.
    controller.entries: list[NoteEntry] = []
    controller.in_progress_entries: list[NoteEntry] = []
    controller.scheduled_entries: list[NoteEntry] = []
    controller.blocked_entries: list[NoteEntry] = []
    # Cached active-list navigation order (parent-before-child indices).
    # ``_navigation_indices`` is O(n^2); Up/Down call it on every keypress,
    # so it is computed once per list load and invalidated by
    # ``_reload_active_lists`` (and any direct list mutation). ``None``
    # means the cache is stale and must be rebuilt on the next access.
    controller._navigation_indices_cache: list[int] | None = None
    # Project completion reads the whole shared notes document. Keep the
    # snapshot out of the repeated browse-render path and invalidate it when
    # the active collections are reloaded or the project set changes.
    controller._project_completion_cache: dict[str, ProjectCompletion] | None = None
    controller._project_completion_file_token: tuple[int, int] | None = None


def init_interaction_state(controller: "NotesModeController") -> None:
    """Reset compose/dispatch/tag/project/event interaction state.

    Args:
        controller: The notes-mode controller whose state is being reset.
    """
    _init_interaction_0(controller)
    _init_interaction_1(controller)
    _init_interaction_2(controller)
    _init_interaction_3(controller)
    _init_interaction_4(controller)
    _init_interaction_5(controller)
    _init_interaction_6(controller)
    _init_interaction_7(controller)


def _init_interaction_0(controller):
    """Chunk 0 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    controller._external_edit_in_progress = False
    controller._external_edit_wakeup: Callable[[], None] | None = None
    controller._github_activity_refresh_request: Callable[[], None] | None = None
    controller._github_activity_refreshing = False
    controller._github_activity_poll_pending = threading.Event()
    controller._github_activity_entries = ()
    controller._agent_status_provider: Callable[[str], AgentRunStatus | None] | None = None
    controller._focused_note_id_provider: Callable[[], str | None] | None = None
    controller._focused_note_refresh_pending = False
    controller._agent_title_provider: Callable[[str], str | None] | None = None
    controller._agent_model_provider: Callable[[str], str | None] | None = None
    # The monitor owns blocking registry/tmux probes. The hotkey loop gets
    # only a cached attachable session id to use for Enter; ACC restores a
    # missing pane from its persisted registry bookmark after reboot.
    controller._agent_session_provider: Callable[[str], str | None] | None = None
    # Cached note→live ``acc-*`` tmux name. A non-empty result means the
    # agent is running and may already own an on-screen Kitty window, so
    # Enter focuses that window instead of launching a duplicate attach.
    controller._live_tmux_provider: Callable[[str], str | None] | None = None
    # Cached live coding sessions (note id → the checkout the agent runs in).
    # Supplies the In Progress behind-master badge with a worktree for notes
    # the user never pinned one to by hand.
    controller._review_session_provider: Callable[[], object] | None = None
    controller._agent_monitor_refresh_pending = False
    controller._agent_monitor_prefix_snapshot: dict[str, str] = {}
    controller._external_edit_result: object = _EXTERNAL_EDIT_PENDING
    controller._external_edit_context: dict[str, object] | None = None
    controller._external_edit_suspended_browse = False
    # Ctrl+Esc parks the whole on-screen session here (any mode, editor, or
    # submenu) so the next §+↑/↓/Home or §+wheel reopens that exact screen;
    # ``_suspending`` marks the teardown that must preserve draft images.
    controller._suspended_session: SessionSnapshot | None = None
    controller._suspending = False
    controller._compose_images: list[str] = []
    controller._image_context: dict[str, object] | None = None
    controller._image_cursor = 0
    controller._pending_image_delete: dict[str, object] | None = None
    controller._image_action_lock = threading.Lock()
    controller._image_action_result: tuple[str, list[str]] | None = None
    # Pagination state of the active list saved when stepping into the
    # history view, so returning restores the §Home/§Down framing.
    controller._return_paginated = False
    # True while browsing was entered from compose, so the in-progress note
    # is held and returning to compose restores it instead of starting fresh.
    controller._draft_pending = False
    controller._editing_store: NotesStore | None = None
    controller._editing_index: int | None = None
    # Stable id of the note being edited inline, so its text is saved and
    # re-selected by id even if a metadata change re-sorts the list mid-edit.
    controller._editing_note_id: str | None = None
    # The note body is edited inline as multi-line text (real line breaks
    # via Shift+Enter), so a note never needs a separate editor window.
    controller._editor = MultiLineEditor()
    # Ctrl+R retry popup (in-progress rows): extra-context line editor and
    # the id of the note being retried while the popup is open.
    controller._retry_editor = LineEditor()
    controller._retry_note_id: str | None = None
    controller._deadline_fields = ("hour", "minute", "day", "month", "year")
    controller._deadline_field = 0
    controller._deadline_value: datetime | None = None



def _init_interaction_1(controller):
    """Chunk 1 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    controller._notify_before_fields = ("hour", "minute", "second")
    controller._notify_before_field = 0
    controller._notify_before_value: timedelta | None = None
    controller._event_fields = ("hour", "minute", "day", "month", "year")
    controller._event_field = 0
    controller._event_value: datetime | None = None
    # Event editor: the optional end time and whether the popup is currently
    # adjusting the end (True) or the start (False). ``e`` toggles.
    controller._event_end_value: datetime | None = None
    controller._event_editing_end = False
    # Shared centered date/time popup. ``kind`` is event/deadline/notify_before
    # or schedule; ``origin`` records whether the popup is editing browse-store
    # metadata or an unsaved compose draft. The popup owns plain arrow keys, so
    # date editing never needs Alt modifier chords in either context.
    controller._date_editor_popup: dict[str, object] | None = None
    # ``p`` inside that popup opens a natural-language prompt ("next tuesday
    # 15-17"). The offline grammar answers on this thread; only a phrase it
    # cannot read reaches the model worker, whose result lands in
    # ``_date_phrase_pending`` and is drained back here.
    controller._date_phrase_editor = LineEditor()
    controller._date_phrase_lock = threading.Lock()
    controller._date_phrase_pending: DatePhraseResult | None = None
    controller._date_phrase_running = False
    controller._date_phrase_status = ""
    # Recurrence-window prompt ("from day X" / "until day X"). Both bounds
    # are optional, so the popup only *offers* them: it opens once, right
    # after a repeat rule is created in the event editor (and on demand with
    # W), and Esc answers "no bounds". ``_recurrence_window`` holds the live
    # draft while the popup is up; ``_recurrence_window_pending`` remembers
    # that the current editor visit created a rule that has not been asked
    # about yet.
    controller._recurrence_window: dict[str, object] | None = None
    controller._recurrence_window_pending = False
    controller._recurrence_window_fields = ("day", "month", "year")
    # Which compose metadata block F4 reopens: event, notify-before, deadline,
    # or schedule.
    controller._compose_time_focus: str | None = None
    controller._schedule_fields = ("hour", "minute", "second")
    controller._schedule_field = 0
    controller._schedule_value: timedelta | None = None
    # F1 hotkey-help state: which help page is shown and which list mode to
    # return to when the help closes.
    controller._help_page = 0
    controller._help_return_mode: str | None = None
    # Ctrl+F search inside the F1 sheet: the live query and whether the search
    # box owns the keyboard (typing filters instead of paging).
    controller._help_search_query = ""
    controller._help_search_active = False
    # F4 inline-edit key panel: non-intrusive multi-line list under the note
    # while in event / deadline / notify_before / schedule. Hidden again by
    # a second F4 or by leaving the editor.
    controller._inline_edit_help_visible = False
    # Calendar view state: the month/year currently shown.
    _now = datetime.now().astimezone()
    controller._calendar_year = _now.year
    controller._calendar_month = _now.month
    # Recurring tab state: how many weeks the shown week is from this week
    # (0 = current week, negative = past, positive = future).
    controller._recurring_week_offset = 0
    controller._compose_priority: str | None = None



def _init_interaction_2(controller):
    """Chunk 2 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    # Whether the new note being written will be pinned to the top of its
    # active collection when it is saved with Ctrl+J.
    controller._compose_pinned = False
    controller._compose_notify = True
    controller._compose_project: str | None = None
    controller._compose_agent_harness: str | None = None
    controller._compose_agent_model: str | None = None
    controller._compose_agent_effort: str | None = None
    # Whether the note being composed is flagged as a recurring daily task
    # (toggled with Ctrl+D). Shown as a [DAILY] badge in the compose line.
    controller._compose_daily = False
    # Whether the note being composed is flagged for autonomous night mode
    # (toggled with Ctrl+K). Shown as a moon glyph in the compose line. The
    # model is told to finish the work without asking about architecture.
    controller._compose_night_mode = False
    # Whether the note being composed is marked "cannot be done with one agent"
    # (toggled with Ctrl+X). Shown as robot+stop glyphs; send-to-agent paths
    # then require a danger-red confirmation before launching.
    controller._compose_cannot_one_agent = False
    # Whether the compose editor was opened by Ctrl+Left as a quick-add
    # straight to the In Progress list: the overlay gets the amber
    # ``TODO_QUICK_OVERLAY_COLOR`` and a banner line reminding the user the
    # note lands in ``in_progress_notes`` instead of the todo list.
    controller._todo_quick = False
    # Daily-box state: the ordered daily tasks currently shown (index = numpad
    # slot) and whether the box window is on screen, so it is only shown/hidden
    # on transitions rather than re-shown on every render.
    controller._daily_entries: list[NoteEntry] = []
    controller._daily_box_shown = False
    # Cached rolling event-timeline block pinned at the very top of the
    # browse overlay. Computed when the list opens and whenever the user
    # cycles the past/next window (Q / W); prepended on every render so
    # navigation never re-reads the store. Default window is next 24h;
    # empty when nothing falls in that default and the user has not cycled
    # yet. See :meth:`_refresh_event_timeline`.
    controller._event_timeline_text = ""
    # How many items that payload carries, which fixes the block's rendered
    # height (see :func:`timeline_line_count`) for row-budget reservation.
    controller._event_timeline_items = 0
    # Active rolling window: direction ("next"|"past") and length in hours
    # (24, 48, … up to TIMELINE_WINDOW_MAX_HOURS). Reset to next/24 on close.
    controller._timeline_direction = TIMELINE_DEFAULT_DIRECTION
    controller._timeline_hours = TIMELINE_DEFAULT_HOURS
    # True after the user presses [ or ] this session — forces a titled
    # empty frame so cycling remains visible when a window has no items.
    controller._timeline_user_cycled = False
    # Operator-armed idle-agent auto-shutdown. ``None`` until wired via
    # :meth:`set_auto_shutdown_controller`; while wired, Alt+S in the active
    # list arms/disarms it and a big countdown banner is pinned at the very
    # top of the notes menu (see :meth:`_shutdown_banner_lines`).
    controller._auto_shutdown: AutoShutdownController | None = None
    # Project submenu state: the loaded tags, the selector row, and where
    # the submenu returns on Left/Esc ("view" or "compose").
    controller._projects: list[ProjectEntry] = []
    controller._project_cursor = 0
    controller._project_return = "view"
    # Project config submenu state: the tag being edited (None = new), the
    # name editor, the RGB channels, and the highlighted field.
    controller._project_config_id: str | None = None
    controller._project_name_editor = LineEditor()



def _init_interaction_3(controller):
    """Chunk 3 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    controller._project_label_editor = LineEditor()
    controller._project_color: list[int] = list(_PROJECT_DEFAULT_COLOR)
    controller._project_field = 0
    # Dedicated repository/project rename editor. The stable project id is
    # retained separately from the free-text replacement name so cancelling
    # never mutates the shared project catalog.
    controller._project_rename_id: str | None = None
    controller._project_rename_editor = LineEditor()
    # Active-list project filter: a set of project ids the browse list is
    # restricted to (OR-matched); empty means "all notes". Projects are
    # toggled into the set with the spacebar in the filter picker. The
    # filter picker cursor is 0 for the "all notes" row and 1..N for the
    # projects below it.
    controller._project_filter: set[str] = set()
    controller._filter_cursor = 0
    # Tag submenu state: mirrors the project submenu (same list order,
    # same color-randomizing config component) but tags carry no git
    # repository binding and are 1-X letter user-defined labels.
    controller._tags: list[TagEntry] = []
    controller._tag_cursor = 0
    # Zero-based slot page shown in the tag submenu when more than ten tags
    # exist; Alt+←/→ cycles it (see _SLOT_PAGE_SIZE).
    controller._tag_page = 0
    controller._tag_return = "view"
    # Stable id of the note that opened the tag submenu (browse list only).
    controller._tag_target_note_id: str | None = None
    controller._tag_config_id: str | None = None
    controller._tag_name_editor = LineEditor()
    controller._tag_color: list[int] = list(_PROJECT_DEFAULT_COLOR)
    controller._tag_field = 0
    # Active-list tag filter: a set of tag ids the browse list is
    # restricted to (AND-matched: a note must carry every selected tag).
    # Empty means "all notes".
    controller._tag_filter: set[str] = set()
    # Agent-metadata browse filters (OR-matched within each kind).
    controller._harness_filter: set[str] = set()
    controller._model_filter: set[str] = set()
    controller._effort_filter: set[str] = set()
    # Unified filter menu: in-menu draft selections and navigation state.
    controller._filter_draft: dict[str, set[str]] = {
        category: set() for category in FILTER_CATEGORIES
    }
    controller._filter_category = 0
    # Workspace filters: Left Ctrl+W is project-only; Left Ctrl+Shift+W also
    # includes notes with no project tag. The active view is recomputed on
    # every activation/reopen so it tracks the current workspace and project
    # assignments. Pressing the active chord again resets the restriction;
    # pressing the other chord switches between the two views.
    controller._workspace_filter_active = False
    controller._workspace_filter: set[str] = set()
    controller._workspace_filter_workspace: int | None = None
    controller._workspace_filter_include_unprojected = False
    # How many leading In Progress rows belong to the desktop the overlay was
    # opened on. Those rows are pinned to the top of the block and closed by the
    # dashed workspace rule; 0 means nothing is pinned and no rule is drawn.
    controller._workspace_top_count = 0



def _init_interaction_4(controller):
    """Chunk 4 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    # Desktop the overlay was opened on, resolved once per open by
    # _refresh_workspace_filter. The workspace cannot change while the overlay
    # holds its grab, so every later list rebuild reuses this instead of
    # spawning another xdotool query per mutation. None means "unknown".
    controller._session_workspace: int | None = None
    # Per-workspace memory of the chosen view, so each desktop keeps its own
    # setting: workspace number -> include_unprojected. A missing key means the
    # filter is off on that workspace. The four attributes above are the
    # *resolved* view for the workspace the overlay is currently open on and
    # are derived from this map on every open by _refresh_workspace_filter;
    # this map is loaded once at startup from the additive notes-store key and
    # every later toggle writes it back, so the choice survives a restart too.
    controller._workspace_filter_modes: dict[int, bool] = (
        controller._load_persisted_workspace_filter_modes()
    )
    # Trello board-binding submenu (T in the projects menu). The wizard walks
    # workspace -> organization -> board and then persists a TrelloBinding.
    # ``_trello_step`` is "" while the submenu is closed.
    controller._trello_step = ""
    controller._trello_project_id: str | None = None
    controller._trello_workspace: int | None = None
    controller._trello_orgs: list[dict[str, str]] = []
    controller._trello_org_cursor = 0
    controller._trello_boards: list[dict[str, str]] = []
    controller._trello_board_cursor = 0
    # Human-readable status line (errors, "loading…", confirmations) plus the
    # generation counter that lets a stale background fetch drop its result.
    controller._trello_message = ""
    controller._trello_busy = False
    controller._trello_generation = 0
    # Group management state: groups are browse-list filter collections (not
    # per-note metadata). Ctrl+G opens the management submenu.
    controller._groups: list[GroupEntry] = []
    controller._group_cursor = 0
    controller._group_members_id: str | None = None
    controller._group_member_cursor = 0
    controller._group_config_id: str | None = None
    controller._group_name_editor = LineEditor()
    controller._group_filter: set[str] = set()
    # Dispatchable-skill picker state (l on a note): the catalog read from
    # the dispatchable-skills folder, the highlighted row, the note being
    # edited, and the picked skill names in pick order. Persisted onto the
    # note when the picker closes.
    controller._dispatch_skill_catalog: list[DispatchSkill] = []
    controller._dispatch_skill_cursor = 0
    controller._dispatch_skill_note_id: str | None = None
    controller._dispatch_skill_picked: list[str] = []
    # Note-less dispatch run (Shift+Z in the browse list): pick skills,
    # then pick the projects to run them against, type optional extra
    # context, and hand the confirmed selection to the shared agent
    # CLI/model/effort menu. ``_dispatch_prompt_stage`` is None while the
    # flow is idle, so it doubles as the "a dispatch run is in flight" flag
    # the agent menu and _launch_agent read.
    controller._dispatch_prompt_stage: str | None = None
    controller._dispatch_prompt_catalog: list[DispatchSkill] = []
    controller._dispatch_prompt_skills: list[str] = []
    controller._dispatch_prompt_rows: list[ProjectEntry] = []
    controller._dispatch_prompt_projects: list[str] = []



def _init_interaction_5(controller):
    """Chunk 5 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    # True when the run was scoped to one project up front (Shift+Z from
    # the project submenu), which removes the project-picking stage.
    controller._dispatch_prompt_scoped = False
    controller._dispatch_prompt_cursor = 0
    # Free-text extra context typed into the same overlay; the shared
    # LineEditor supplies the caret and the readline editing keys.
    controller._dispatch_prompt_editor = LineEditor()
    # Tags attached to the note being composed/edited; in-memory until
    # the note is saved (like _compose_project).
    controller._compose_tags: list[str] = []
    # Spacebar multi-select: note ids checked on the active list so a single
    # paste/right/done action operates on every marked note at once. Marks
    # are shown with a ☑ glyph and cleared when the overlay closes.
    controller._marked_ids: set[str] = set()
    # Shift+↑/↓ range selection: the anchor row where the range started
    # and the ids the current range contributed to ``_marked_ids`` (so
    # shrinking the range only unmarks its own notes, never independent
    # spacebar marks). The anchor drops on any plain cursor move, on
    # Space, and when an action consumes the selection.
    controller._shift_select_anchor: int | None = None
    controller._shift_range_ids: set[str] = set()
    # Collection-moving browse keys (Right / f / b / Shift+Left / …) are
    # single-fire per physical hold:
    # - unmatched press depth (multi-interface keyboards) keeps the latch
    #   armed across an early value-0 from one device;
    # - value-2 autorepeat re-arms the latch after a partial release;
    # - an extending cooldown blocks synthetic press/release "repeat".
    # Up/Down navigation is intentionally excluded so holds still repeat.
    controller._browse_move_fired: set[int] = set()
    controller._browse_move_press_depth: dict[int, int] = {}
    controller._browse_move_first_press_at: dict[int, float] = {}
    controller._browse_move_cool_until: dict[int, float] = {}
    controller._browse_move_suppression_logged: set[int] = set()
    # Hold-to-sweep state: while a priority (H/M/L), bell (N) or project
    # number key is held on the active list, ↑/↓ apply the same resulting
    # state to each newly selected note until the key is released. The
    # keycode identifies the held key; the action is ("priority", value),
    # ("bell", value) or ("project", value) with the state to replicate.
    controller._sweep_code: int | None = None
    controller._sweep_action: tuple[str, object] | None = None
    # True while a sweep-owned git batch is open; _clear_sweep must only
    # close a batch it opened, or it would pop the session-wide batch and
    # trigger a blocking commit+push on the hotkey thread during reset().
    controller._sweep_batch_open = False
    # Pending permanent-delete confirmation while browsing: a dict with
    # ``kind`` ("active" or "history"), ``index``, and ``preview`` text.
    # Enter confirms, Esc cancels; keys are intercepted until resolved.
    controller._pending_delete: dict[str, object] | None = None
    # Pending project-definition delete confirmation (projects menu only):
    # a dict with ``id`` and exact ``name`` the user must retype. The typed
    # buffer lives in :attr:`_project_delete_name_editor`. Enter deletes only
    # on exact name match; mismatch/empty keeps the prompt open (silent fail);
    # Esc cancels without removing the project.
    controller._pending_project_delete: dict[str, str] | None = None
    controller._project_delete_name_editor = LineEditor()
    # Pending project-definition merge (projects menu only). Stages:
    # ``pick_dest`` — source armed; ↑/↓ choose another project, Enter opens
    # the confirm popup; ``confirm`` — Enter merges, Esc aborts. Keys:
    # source_id, source_name, and on confirm also dest_id, dest_name.
    controller._pending_project_merge: dict[str, str] | None = None



def _init_interaction_6(controller):
    """Chunk 6 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    # Pending paste-from-clipboard confirmation while browsing: a dict
    # with the full clipboard ``text`` and its ``preview``. Armed by
    # Ctrl+V once the off-thread clipboard read returns; Enter adds the
    # note, Esc cancels; keys are intercepted until resolved.
    controller._pending_paste: dict[str, str] | None = None
    # Pending selected-note prompt copy confirmation. Shift+C arms it; Enter
    # copies, Esc cancels, and neither path mutates or closes the note list.
    controller._pending_prompt_copy: dict[str, str] | None = None
    # Pending send-untagged-note-to-agent confirmation while browsing: a
    # dict with the note's stable ``id`` and its ``preview`` text. Armed
    # when Enter tries to send a note that has no project tag; Enter
    # proceeds into the agent project picker, Esc cancels the send.
    controller._pending_agent_untagged: dict[str, str] | None = None
    # Pending "cannot be done with one agent" send confirmation: a dict with
    # ``preview``, ``resume`` ("promote_and_agent" | "send_marked" |
    # "send_saved"), and optional ``note_id`` / ``note_ids``. Enter continues
    # the original send path with a one-shot bypass; Esc cancels without launch.
    controller._pending_cannot_one_agent: dict[str, object] | None = None
    # One-shot flag set when the user confirms the cannot-one-agent popup so
    # the resumed send path does not re-arm the same confirmation.
    controller._cannot_one_agent_bypass = False
    # Pending restore-original confirmation while browsing: a dict with the
    # note's stable ``id``, the owning ``store``, and the saved
    # ``original_text``. Armed by F9 on a note that still carries its
    # pre-refinement text; Enter restores that text, Esc leaves the note
    # as-is. Keys are intercepted until resolved.
    controller._pending_original_restore: dict[str, object] | None = None
    # Auto-hide timer for the transient red "no saved original" warning and
    # the popup generation it was shown for. The generation lets the timer
    # tell "my warning is still on screen" from "a newer popup took the
    # surface", so a late tick never closes an unrelated confirmation.
    controller._missing_original_timer: threading.Timer | None = None
    controller._confirm_popup_generation = 0
    # Auto-hide timer for the transient Ctrl+Alt+C "copied → todo queue" popup.
    # Uses the same generation guard as the warning above, so a late tick never
    # closes a newer popup that took the surface.
    controller._todo_handoff_timer: threading.Timer | None = None
    # Ctrl+Shift+P branch picker: holds the :class:`UnpushedPushPlan` candidates
    # while targets are selected or reviewed.
    # The older pending dict remains the scan/compatibility handoff; the menu
    # has its own cursor and remembers every project whose committed diff was
    # walked to the end, so single/all pushes cannot bypass review.
    controller._pending_unpushed_push: dict[str, object] | None = None
    controller._unpushed_push_candidates: tuple = ()
    controller._unpushed_push_cursor = 0
    controller._unpushed_push_reviewed_path: str | None = None
    controller._unpushed_push_reviewed_paths: set[str] = set()
    # O / Shift+O conflict-fix picker: conflicted merge results plus the live
    # LLM instances the user may send the shipped prompt to. Cleared on
    # confirm, cancel, and reset(). Named without a ``_pending_`` prefix so
    # session suspend/restore keeps the picker instead of restoring
    # ``merge_instance`` mode with empty state.
    controller._merge_conflict_results: list = []
    controller._merge_instance_picker: dict[str, object] | None = None
    # Shared Codex login picker: live rate-limit rows plus either the focused
    # acc-* tmux name (global retarget) or selected note/store metadata (the
    # per-note launch override). Named without ``_pending_`` so suspend/restore
    # keeps it.
    controller._codex_instance_picker: dict[str, object] | None = None



def _init_interaction_7(controller):
    """Chunk 7 of init_interaction_state (extracted per SRP).

    Parameters: controller.
    Returns: None.
    """
    # Injectable ``acc ca instance retarget`` runner for tests.
    controller._codex_retarget_run = None
    # Transient green result popup after a push run: body lists repos and
    # commit subjects that were pushed (and any failures). Any key dismisses
    # it (same swallow-and-clear pattern as ``_pending_reset_warning``).
    controller._pending_push_result: str | None = None
    # Optional reset-schedule provider (agentic-cli-status snapshot reader).
    # ``None`` until wired via :meth:`set_reset_schedule_provider`; while it
    # is ``None`` the ``R`` reset-scheduling affordance is hidden entirely
    # (the taskbar rate-limit service is not installed).
    controller._reset_schedule = None
    # Transient red centered warning shown when ``R`` cannot arm a note
    # (no model selected, or no reset instant available for its CLI). Holds
    # the message string; the next key press dismisses it.
    controller._pending_reset_warning: str | None = None
    # Continue-resume seams (Shift+R on Done notes). Injectable so tests can
    # exercise arming/firing without a live tmux server or session registry.
    controller._continue_agent = continue_note_agent
    controller._note_registry_link = note_has_registry_link



def init_clone_transfer_state(controller: "NotesModeController") -> None:
    """Reset repo-clone and note-transfer wizard state.

    Args:
        controller: The notes-mode controller whose state is being reset.
    """
    controller._repo_choices: list[str] = []
    controller._repo_cursor = 0
    controller._repo_project_id: str | None = None
    # Where the repo picker returns on Esc/confirm: "project" submenu or
    # the agent-flow project stage.
    controller._repo_return = "project"
    # When set, tagging a repo in the picker auto-confirms that project in
    # the send-to-agent flow (Enter on a pathless row opened the picker).
    controller._agent_repo_confirm_after_tag: str | None = None
    # GitHub clone browser (projects menu → G): remote list for one or more
    # owners, multi-select marks, background fetch/clone so ``gh``/git never
    # run on the evdev thread. See :mod:`src.notes.repo_clone_menu`.
    controller._clone_owner: str = CLONE_DEFAULT_OWNER
    controller._clone_owners_query: list[str] = []
    controller._clone_rows: list[CloneMenuRow] = []
    controller._clone_cursor: int = 0
    controller._clone_marked: set[str] = set()
    # Default: hide checkouts already under the projects folder so the
    # browser is a *clone* list (phrase_automation / ACC do not clutter it).
    # D toggles showing on-disk rows again for linking with L.
    controller._clone_show_on_disk: bool = False
    controller._clone_pending: bool = False
    controller._clone_message: str = ""
    controller._clone_link_project_id: str | None = None
    controller._clone_lock = threading.Lock()
    # Monotonic generation for list fetches: each new fetch bumps this so a
    # slow older worker cannot overwrite a newer result or leave pending
    # stuck after a token mismatch on drain.
    controller._clone_list_generation: int = 0
    # (generation, owners_token, rows, error_text, from_cache, cache_age)
    # from the list worker.
    controller._clone_list_result: (
        tuple[int, str, list[CloneMenuRow], str, bool, float | None] | None
    ) = None
    # Live fetch progress (worker → drain / on_progress paint).
    controller._clone_progress: CloneFetchProgress | None = None
    # True when the painted rows came from the disk cache (ages still
    # recompute from cached activity timestamps vs wall clock).
    controller._clone_from_cache: bool = False
    controller._clone_cache_age_seconds: float | None = None
    controller._clone_job_pending: bool = False
    controller._clone_job_result: tuple[int, int, str] | None = None
    # Dedicated clone progress window (git Receiving objects / Resolving
    # deltas) + post-clone project identifier assignment (ACC-style label).
    controller._clone_run_items: list[ClonePlanItem] = []
    controller._clone_run_index: int = 0
    controller._clone_run_total: int = 0
    controller._clone_run_ok: int = 0
    controller._clone_run_failed: list[str] = []
    controller._clone_run_stage: str = ""
    controller._clone_run_detail: str = ""
    controller._clone_run_stage_percent: int = 0
    controller._clone_run_overall_percent: int = 0
    controller._clone_run_repo_name: str = ""
    controller._clone_setup_queue: list[ClonePlanItem] = []
    controller._clone_setup_item: ClonePlanItem | None = None
    controller._clone_setup_name_editor = LineEditor()
    controller._clone_setup_label_editor = LineEditor()
    controller._clone_setup_field: int = 0  # 0=name, 1=label
    controller._clone_setup_color: list[int] = [40, 100, 180]
    controller._clone_owner_editor = LineEditor()
    controller._clone_favourites: list[str] = []
    controller._clone_fav_cursor: int = 0
    controller._clone_fav_marked: set[str] = set()
    # Worktree picker (Shift+W) state: the scanned (path, branch, last
    # commit epoch) rows, the selector row, and an explanatory line shown
    # instead of the list when the note cannot take a worktree yet (no
    # project tagged / project has no repo).
    controller._worktree_choices: list[tuple[str, str, int]] = []
    # Shift+Enter transfer mode: worktree ↑/↓, free-text prompt, compact
    # toggle, and ACC launch (in-progress only gets transcript options).
    controller._transfer_editor = LineEditor()
    controller._transfer_note_id: str | None = None
    controller._transfer_section: str | None = None
    controller._transfer_compact = False
    controller._transfer_message: str | None = None
    controller._transfer_token_estimate: int = 0
    controller._transfer_transcript_preview: str | None = None
    controller._worktree_cursor = 0
    controller._worktree_message: str | None = None


def init_agent_catalog_state(controller: "NotesModeController") -> None:
    """Reset agent catalog, preset and handoff selection state.

    Args:
        controller: The notes-mode controller whose state is being reset.
    """
    controller._agent_stage = "cli"
    controller._agent_cursor = 0
    controller._agent_cli: str | None = None
    controller._agent_model_flag: str | None = None
    controller._agent_effort_flag: str | None = None
    controller._agent_note: str | None = None
    controller._agent_note_id: str | None = None
    # Ctrl+Alt+Enter handoff state. The shared picker chooses the receiving
    # harness/model/effort; its final stage queues transcript capture and
    # launch on the existing handoff worker.
    controller._handoff_session_id: str | None = None
    controller._handoff_note_id: str | None = None
    controller._handoff_repo_path: str | None = None
    controller._handoff_editor = LineEditor()
    # Multi-select send: stable ids launched together when the selector
    # was opened for a Shift/space multi-selection; empty for single sends.
    controller._agent_multi_ids: list[str] = []
    controller._agent_path: str | None = None
    # Folder explicitly chosen by Alt+Enter on the untagged-send prompt.
    # It outranks the projects-root fallback for this one launch only.
    controller._agent_untagged_folder: str | None = None
    # Projects offered by the flow's leading picker when the note itself
    # is untagged; empty when the note's own project chose the repo.
    controller._agent_projects: list[ProjectEntry] = []
    # Per-note configuration mode: when set, the agent selector stages
    # resolve a note's stored harness/model/effort instead of launching.
    # ``_agent_config_store`` is the backing store of the note being edited
    # (active or in-progress) and ``_agent_config_index`` its sorted index.
    controller._agent_config_store: NotesStore | None = None
    controller._agent_config_index: int | None = None
    controller._agent_config_id: str | None = None
    controller._agent_config_note: str | None = None
    controller._agent_config_path: str | None = None
    controller._agent_config_extra_env: dict[str, str] = {}
    controller._agent_presets: list[AgentPreset] = []
    controller._agent_preset_cursor = 0
    controller._agent_preset_mode = False
    controller._agent_preset_edit_id: str | None = None
    # Ctrl+Shift+M model catalog editor state. The submenu owns enablement only;
    # selecting a note's model remains in the shared agent selector and the
    # Alt+K/L cycle, so no duplicate provider state is introduced.
    controller._model_catalog_stage = "harness"
    controller._model_catalog_harness_cursor = 0
    controller._model_catalog_model_cursor = 0
    controller._model_catalog_harness: str | None = None
    # Temporary Ctrl+F search box: an in-progress query string and the
    # caret offset within it. Empty query means no active search. The box
    # narrows whatever the current browse filter already shows (it never
    # replaces the S browse filter; clearing it falls back to that filter).
    controller._search_query: str = ""
    controller._search_caret: int = 0
