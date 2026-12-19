"""Interactive notes/prompt stash overlay opened with § + an arrow key.

After the § prefix the user can open this mode instead of typing a binding
sequence:

    § + Left   compose a new note (saved to the gitignored notes file)
    § + Down   browse the list, cursor on the newest note (top)
    § + Up     browse the list, cursor on the oldest note (bottom)
    § + Home   browse the most recent 10 notes, paginated (↓ reveals 10 more)
    § + ¨      Codex login picker (key right of å): live remaining percents,
               arrows move, Enter retargets the focused acc-* pane; §+å is
               accepted as an alias. Bare ¨ outside Notes is forwarded.
    § + 9      transfer the focused ACC agent through the shared agent picker
    § + H      show the focused ACC agent's conversation history
    § + F1     show terminal/session §-prefixed hotkeys
    § + 8      copy the focused ACC agent prompt after Enter confirmation

While the list is open:

    Up / Down      move the selection (Down past the page reveals more in §Home)
    Space          toggle a multi-select mark (☑) on the selected note and step
                   down; a following Right pastes or marks done every checked
                   note at once (their texts joined by blank lines)
    Left           switch to composing a brand-new note (or back to a held draft)
    Right          paste the selected note into the focused window and delete it
    Ctrl + Right   paste the selected note but keep it in the list
    ¨              open the selected note's Codex account override picker;
                   1-9 sets an available CXn, 0 clears, arrows/Enter also set
    Delete         delete the selected note but keep the list open (it moves to
                   the used-notes view, just like a note removed by pasting it)
    F2             edit the selected note's text in place, right inside the
                   open list: the row becomes a live multi-line editor (📝)
                   while every other note stays visible. Shift+Enter inserts a
                   line break while editing; on the browse list Shift+Enter
                   opens worktree-transfer continue mode instead. ↑/↓/←/→ move
                   the caret, and Enter/Esc save the text and stop editing.
                   Ctrl+Left/Ctrl+Right move the caret by word (the global
                   Ctrl+Left quick-add-to-In-Progress opener is suppressed
                   mid-edit so the inline text is never dropped).
                   Metadata is editable inline with a
                   typing-safe, modifier-guarded keymap (so number/letter keys
                   still type): Ctrl+H/M/L priority, LCtrl+1-0 / RCtrl+11-20
                   project slot, Super+1-0 agent-preset/model slot, Alt+1-0 tag
                   slot,
                   Alt+K/L model, Alt+I/O provider, Alt+,/. effort,
                   Alt+Backspace clears the model
    E              open the selected note's event-date popup
    Ctrl+E         remove the selected event
    Ctrl+Shift+E   edit the selected note in VS Code (external editor, optional
                   fallback — inline F2 editing no longer requires it)
    Ctrl+C         copy the selected note's full text to the clipboard and
                   show a clear confirmation toast (the note stays in the list)
    Shift+C        copy the selected note as a /goal prompt for Cursor after
                   Enter confirmation (Esc cancels; the note stays in the list)
    Ctrl+Alt+C     copy the note *and* queue it in the todo list carrying the
                   robot+stop cannot-one-agent mark, for a task that will be
                   pasted into another harness (Cursor & co) and must never be
                   launched as an instance here; a timed popup confirms it
    Ctrl+V         add a new note from the current clipboard text after a
                   centered warning confirmation (enter-confirm, esc-cancel)
    X              expand/collapse hidden note content: extra lines below the
                   first line for multiline notes, or width overflow on the
                   selected row when the first line was cut at the monitor edge
                   (plain W no longer duplicates this — it cycles the timeline)
    Shift+W        assign a work-in-progress worktree to the selected note
    Ctrl+W         toggle the desktop-workspace browse filter (project-tagged
                   tasks only)
    Ctrl+Shift+W   toggle the workspace filter while also showing tasks with no
                   project tag
    T              open the deadline or notify-before popup; Ctrl+T removes the
                   configured value. The popup uses plain arrows to select and
                   adjust fields, Delete clears, and Enter/Esc closes it.
    Y              open the relative-schedule popup; Ctrl+Y removes the schedule.
                   The popup uses plain arrows for its hour/minute/second fields.
    F4             reopen the shared date/time popup for the current note or
                   compose date, without requiring an Alt modifier.
    E              open the selected note's event-date popup. A note with an
                   event date is an *event*; T edits how long before it the
                   notification should fire. Ctrl+V opens the same popup while
                   composing a note.
    C              open a month calendar of every dated note (events). Days with
                   a note are marked • and the notes
                   for the shown month are listed below the grid. ←/→ move a
                   month, ↑/↓ move a year, c/Esc close. An empty calendar still
                   opens.
    Q / W          cycle the pinned top event timeline's rolling window: W
                   steps successive *next* horizons (Next 24 → 48 → 72h …),
                   Q steps successive *past* horizons (Past 24 → 48 → …). The
                   keys sit next to each other on the letter row (Q then W).
                   Each step is 24 hours, clamped at a modest max. Switching
                   side restarts at 24h. Fresh open defaults to Next 24 hours;
                   an empty cycled window still shows a titled frame so the user
                   can keep stepping. Plain letters (no Shift/AltGr) for Nordic
                   keyboards. Shift+W still assigns a worktree; Ctrl+W and
                   Ctrl+Shift+W are the two workspace-filter views; multiline
                   expand is X only.
    B              toggle the selected note into/out of the Blocked tab: from
                   the todo or in-progress list it moves the note to Blocked
                   (tasks that cannot be started yet); from the Blocked tab it
                   moves the note back to the todo list. Blocked notes keep the
                   same hotkeys as the other active tabs (→ paste/mark done,
                   Shift+Left demote/unblock to todo, Enter send to agent).
    Shift + Left   demote the selected in-progress note back to the todo list,
                   or return a blocked note to the todo list (plain Left always
                   opens compose instead).
    N              open the deadline popup for an undated note; otherwise
                   toggle the selected timed note's notification bell
    H / M / L      set the selected note's priority to high (yellow-orange),
                   medium (greenish-yellow), or low (green); pressing the note's
                   current priority key again clears it. Priorities can be
                   changed at any time. Deadline notes always stay sorted on top
                   by their time; undated notes sort high → medium → low →
                   unprioritized. Overdue notes remain red.
    J              toggle pin on the selected todo, in-progress, or blocked
                   note: pinned notes sort above every unpinned note in the same
                   category (priority/deadline/project still order within the
                   pinned and unpinned bands). Done and archive views ignore pin.
                   A pinned row shows a 📌 pushpin next to the project square.
    Alt + , / .    nudge the selected note's reasoning effort down/up one rung
                   (low → medium → high → xhigh → max → ultra), clamping at the
                   ends; blank starts at low when raising. Only notes that are
                   not yet in progress respond — scheduled, todo, and blocked
                   — because an in-progress task already runs a live agent whose
                   effort is fixed at launch. The new effort shows as a heat-ramp
                   badge (⚡EFFORT) in the row and as a corner toast.
    Alt + K / L    cycle the selected note's configured model/provider backward
                   or forward across the complete model catalog. The selected
                   provider follows each model, and the stored effort is kept
                   or snapped to the closest enabled rung when the destination
                   model does not support it.
    Alt + I / O    skip backward/forward to the adjacent provider, selecting its
                   nearest enabled model while preserving or snapping effort.
    Alt + Backspace clear the selected note's configured model and provider in
                   one press (the cleared slot Alt+K wraps around to). The
                   stored reasoning effort is preserved.
    P              open the project submenu to tag the selected note with a
                   project (arrow-select or press a slot digit; a adds a new
                   project, F2 edits one, r tags it with a git repository from
                   the projects folder, n renames exact project-name references
                   across that repository and commits them on its primary branch,
                   h hides/unhides the highlighted project
                   from the bottom completion footer (dimmed in the submenu),
                   p creates or minimally updates its Markdown system prompt in
                   the private NOTES repository and copies the saved body to the
                   clipboard; Ctrl+P does the same update without clipboard;
                   both show a live progress screen. Alt+↑/↓ reorders them). A
                   tagged note shows a colored square at its left edge.
    Enter          send the selected note to a coding agent: menus pick the
                   CLI, model, and reasoning effort; fixed single-option values
                   are recorded and selected instantly, then a terminal opens
                   in the note's project repo
                   running the launcher with the note as the prompt. A note
                   without a project first shows a project picker (arrows or
                   1-0) choosing the repo for this launch only. Ctrl+Enter
                   still pastes the selected note but keeps it in the list.
    Ctrl+Alt+Enter on an In Progress note, pick a receiving model, capture the
                   linked tmux chat's complete retained scrollback, and hand
                   it over directly without /goal.
    Shift + ↑ / ↓  grow/shrink a multi-select range from the highlighted note.
                   The first press anchors the range; while Shift stays held
                   each ↑/↓ selects more (or less when stepping back toward
                   the anchor). Selected notes show the same ☑ as spacebar
                   marks and the two mix freely. With a selection active,
                   Enter sends every selected note to an agent at once (notes
                   with a stored config insta-send; otherwise one
                   CLI/model/effort pick fans out to all of them, each in its
                   own project repo), P tags them all with one project, and
                   →/f mark them all done. Time-based editors (schedule,
                   deadline, event) stay single-note. Esc clears the
                   selection before closing the list.
    F6 / F7        bench the highlighted task / reveal the bench (active list
                   only). Benched tasks keep their session, project and
                   schedule but drop out of every active block until F7 shows
                   them again; while hidden a small footer line counts them.
                   Ctrl+Shift+R never launches a benched task, revealed or not.
    F8             improve the highlighted note or current multi-selection into
                   concise Goal-based directions. Qwen asks every necessary
                   clarification at once, refreshes each tagged project's saved
                   summary, and shows generation progress before acceptance.
                   Coding-agent model selection remains in the later Enter flow.
    Ctrl+F12       review every Todo task one at a time. F8 improves the current
                   task with project context; F12 proposes a split; Enter/Right
                   skips to the next original Todo.
    S              open the unified filter menu to narrow the browse list by
                   projects, groups, tags, agent harness, model, and reasoning
                   effort. Tab / Shift+Tab switch the active dimension; ↑/↓ move
                   within it; Space toggles the highlighted row (☑); →/Enter/Esc
                   applies every dimension; Delete clears all filters; ← returns
                   without applying. Every active dimension must match
                   (AND across kinds); OR within project, group, harness, model,
                   and effort; AND within tag selections.
    Shift+G        open the tag submenu to label the selected note (arrow-select
                   or press a slot digit; a adds a new tag, e edits one,
                   Alt+↑/↓ reorders them). A tagged note shows colored tokens.
    Ctrl+G         open the group management submenu to create, rename, or delete
                   groups and toggle any number of projects into each group.
    Ctrl+U         open the reusable agent-preset menu (A add, E edit, Delete
                   remove, Alt+↑/↓ reorder); U still edits only the selected
                   note's config.
    Super+1-0      instantly apply the agent preset in slot 1-10 to the
                   selected note (same catalog order as Ctrl+U); it is the only
                   number-row alias for the model slot and also works inside the
                   inline note editor (where Shift+1-0 must type "!"…, so
                   Shift+1-0 never selects a model). Pressing the slot again on a
                   note already carrying that preset clears its agent config.
                   Empty slots are a silent no-op and the browse list stays open.
    Ctrl+Shift+P   immediately push each visible primary project's current
                   branch without a picker, diff review, or confirmation.
                   Linked worktrees and inactive branches are excluded.
                   Ctrl+Alt+P pushes only verified-private repositories.
                   Git/gh work stays off the hotkey/evdev thread.
    O              merge the repository's primary branch (the same master/main
                   the In Progress ↓N behind-badge uses) into the highlighted
                   in-progress note's worktree, off the evdev thread. A clean
                   merge leaves the checkout no longer behind. Conflicts open a
                   picker of live LLM instances; the chosen instance is prompted
                   to fix the merge conflict. Notes without a worktree, or not
                   in progress, are a no-op. Shift+O merges every in-progress
                   worktree.
    Home           switch to the done-notes view when configured, otherwise the
                   archive; Page Down always toggles the archive
    Page Down      toggle the archive (notes already pasted/deleted);
                   works even when Home opens the done view instead
    Esc / Backspace close the overlay without doing anything

A note leaves the active list two ways — pasted with Right, or removed with
Delete — and both record it into a separate, capped archive so it
is not lost. Shift+Delete permanently removes an active note after confirmation.
Pressing Page Down (or Home when no done store exists) toggles to that archive:

    Up / Down      move the selection
    Right          paste an archived note again (and bump it to the top of the archive)
    Delete         permanently drop an archived note after confirmation
    R              recover the selected archived note back into the active list
    F2             edit the selected archived note in the normal note-writing editor
    X              expand/collapse the selected archived note below its row
    C              open the month calendar of dated notes (as above)
    Home / Left    return to the active notes list
    Esc / Backspace return to the active notes list

While composing a note:

    Enter / Esc    save the note (or the in-progress edit), closing the
                   overlay afterwards; an empty buffer just closes it
    Alt+Enter      save the note and send it to an agent right away: a fully
                   configured draft insta-launches, otherwise the agent menu
                   opens on it — no save/reopen/press-again detour
    Shift+Enter    insert a line break so a note can be written/edited across
                   multiple lines inline, without opening a separate window
                   (Shift+Alt+Enter is a line break too)
    Down / Up      move the caret between lines of a multi-line note; from the
                   top line (Up) or bottom line (Down) instead peek at the
                   existing notes list without losing the draft — Left (or Esc)
                   from that list returns to the held draft so browsing never
                   cancels the note being written
    Ctrl+H/M/L     set high/medium/low priority inline
    Ctrl+P         open the project submenu to tag the note being written
    Ctrl+Shift+G   open the tag submenu to label the note being written
    LCtrl+1-0      tag the note being written with the project in slot 1-10
                   directly (the same list order the submenu shows), without
                   leaving the text editor; pressing the tagged slot again
                   clears it
    RCtrl+1-0      same quick-assign for projects 11-20 (key 1 → 11th, …,
                   key 0 → 20th); out-of-range slots are a silent no-op
    Alt+1-0        tag the note being written with the tag in slot 1-10
                   directly (the same list order the tag submenu shows), without
                   leaving the text editor; pressing the tagged slot again
                   clears it (matches the browse-list Alt+digit quick-tag)
    Super+1-0      apply the agent preset in slot 1-10 to the note being written
                   (same catalog order as Ctrl+U); pressing the slot again on a
                   draft already carrying that preset clears its agent config
                   (matches the browse-list and inline-editor Super+digit slot)
    Ctrl+T         add/remove a time: deadline (hour/min/day/month/year) when
                   no event date is set, or notify-before offset
                   (hour/minute/second) when an event date is configured;
                   adding either value opens the shared popup
    Ctrl+N         toggle the notification bell when a deadline or notify-before
                   offset is configured
    Ctrl+U         apply a reusable agent preset to the note being written
    Alt+Backspace  clear the draft's agent model+provider in one press (mirrors
                   the browse-list shortcut; effort is preserved)

Selecting a note returns a synthetic ``paste_command`` binding to the router.
The executor keeps that legacy action name but types the note through the same
keystroke-emitter path used by § commands, avoiding clipboard paste chords that
vary across terminal, Electron, and desktop targets. The notes menu (§Up/§Down)
is never capped, whereas §Home starts at 10 and grows on demand.

Components:
    - NoteSelection: removed/kept note text plus the binding used to type it.
    - NotesModeController: Owns the overlay-driven notes interaction.
"""

from __future__ import annotations

import calendar
import os
import random
import re
import shutil
import subprocess
import time
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from evdev import ecodes

from ..base_component import BaseComponent
from ..hotkey_binding import HotkeyBinding
from ..keyboard.translator import KeyTranslator
from ..notes.external_editor import edit_note_in_vscode
from ..notes.copy_notifier import (
    NotesCopyNotifier,
)
from ..notes.job_panel import JobCoordinator
from ..notes.chat_handoff import (
    NIGHT_MODE_PROMPT_SUFFIX,
    build_handoff_prompt,
    build_retry_prompt,
    capture_chat_transcript,
    create_handoff_worktree,
    write_handoff_transcript_markdown,
)
from ..notes.dispatch_skills import (
    DispatchSkill,
    read_dispatch_skills,
    skill_invocation,
)
from ..notes.worktree_transfer import (
    build_acc_transfer_argv,
    compact_transcript_text,
    context_fill_bar,
    estimate_transfer_tokens,
    invoke_acc_transfer,
    model_context_window,
    package_transcript_markdown,
    resolve_acc_binary,
    transfer_launch_allowed,
)
from ..notes.card_images import CardImageManager
from ..notes.primary_monitor import refresh_primary_monitor
from ..notes.project_system_prompt import (
    ProjectPromptProgress,
    ProjectPromptResult,
    ProjectSystemPromptService,
)
from ..notes.project_export import (
    ProjectExportCompressProgress,
    ProjectExportCompressResult,
    ProjectExportCompressService,
)
from ..notes.project_rename import (
    ProjectRenameResult,
    ProjectRenameService,
)
from ..notes.date_phrase import (
    DatePhraseService,
)
from ..notes.goal_refinement import (
    GoalRefinementProgress,
    GoalRefinementResult,
    GoalRefinementService,
)
from ..notes.task_split import TaskSplitService
from ..notes.brain_dump import (
    BrainDumpProgress,
    BrainDumpResult,
    BrainDumpService,
)
from ..notes.backup import create_notes_backup
from ..notes import uncategorized_send  # noqa: F401  (re-exported for tests)
from ..notes.calendar_view import (
    month_occurrences as _month_occurrences,
    render_calendar as _render_calendar_screen,
    render_recurring as _render_recurring_screen,
    week_bounds as _week_bounds,
)
from ..output.clipboard_manager import ClipboardManager
from ..agent_monitor.auto_shutdown import AutoShutdownController
# Re-exported so existing ``from src.hotkey.notes_mode import
# sanitize_agent_title`` call sites keep working after the sanitizer moved into
# the shared src/notes/agent_title.py module (the workflow notifier needs it
# too and cannot import this module without a cycle).
from ..notes.agent_title import (
    ACC_MAIN_CHECKOUT_WORKTREE_LABEL,
    sanitize_agent_title,
)
from ..notes.browse_filter import (
    FILTER_CATEGORIES,
)
from .model_catalog import (
    ModelCatalogPreferences,
    ModelOption,
    model_launch_args,
)

from ..notes.dupecheck_settings import (
    INITIAL_DUPECHECK_DELAY_SECONDS,
    read_dupecheck_interval,
)
from ..notes.notes_store import (
    AgentPreset,
    chain_note_after,
    EventOccurrence,
    GroupEntry,
    NoteDuplicate,
    NoteEntry,
    NotesStore,
    ProjectCompletion,
    _AGENT_EFFORT_LEVELS as _REASONING_EFFORT_LEVELS,
    RECURRENCE_WEEKDAY_CODES,
    TagEntry,
)
from ..notes.project_unpushed import (
    ProjectUnpushedCache,
    ProjectVisibilityCache,
    UnpushedPushCandidate,
    build_unpushed_push_plan,
    compute_off_main_count,
    format_public_push_preview,
    format_push_result_body,
    push_unpushed_repos,
)
from ..notes.project_commits import ProjectCommitAgeCache
from ..notes.acc_activity import AccActivityCache as ProjectCommitDaysCache
from ..notes.token_usage import DailyTokenCache
from ..notes.project_github_stats import ProjectGithubStatsCache
from ..notes.repo_clone_menu import (
    DEFAULT_OWNER as CLONE_DEFAULT_OWNER,
    CloneFetchProgress,
    CloneMenuRow,
    ClonePlanItem,
    GitCloneProgress,
    RemoteRepoInfo,
    add_favourite_owner,
    build_clone_menu_rows,
    clone_repo_primary_branch,
    format_clone_fetch_progress_line,
    format_clone_row_label,
    format_git_progress_bar,
    list_owner_repos,
    list_owners_repos,
    normalize_owner,
    overall_clone_percent,
    plan_clones,
    read_favourite_owners,
    read_last_owner,
    read_owner_repo_cache,
    remove_favourite_owner,
    suggest_project_label,
    suggest_project_name,
    write_last_owner,
)
from ..notes.agent_worktree_sessions import AgentWorktreeSessionCache
from ..notes.project_diffstat import ProjectDiffStatCache
from ..notes.worktree_behind import WorktreeBehindCache
from ..notes.agent_continue import continue_note_agent, note_has_registry_link
from ..notes.kitty_outline import resolve_kitty_targets_for_tmux
from ..notes.workspace_runtime import (
    deactivate_session_by_id,
    launch_terminal_window,
)
from ..overlay.notes_display import (
    format_completion_footer,
    format_progress_bar,
    project_row_prefix,
    TAG_NAME_TERMINATOR,
    TAG_ROW_MARKER,
    timeline_payload,
    TimelineItem,
)
from ..overlay.overlay_protocol import OverlayController
from .line_editor import LineEditor
from .multiline_editor import MultiLineEditor
from .notes_session_suspend import (
    SessionSnapshot,
    capture_session,
    restore_session,
)

# Every notes-app key binding lives in one file, :mod:`.notes_keymap`. Import
# (and re-export) them here so this controller — and existing
# ``from src.hotkey.notes_mode import <BINDING>`` importers — keep working.
# When adding a feature with a new key, add the binding there, not here; see
# that module's docstring for the checklist and the Nordic-layout constraint.
from .notes_keymap import (  # noqa: F401  (re-exported for existing importers)
    _ALT_DIGIT_SLOTS,
    _AUTOREPEAT_TIME_EDITOR_MODES,
    _AUTOREPEAT_VERTICAL_LIST_MODES,
    ACC_SESSION_BIND_KEYCODE,
    ACC_COMPLETION_DISMISS_KEYCODE,
    BENCH_REVEAL_KEYCODE,
    CANNOT_ONE_AGENT_KEYCODE,
    COMPOSE_PIN_KEYCODE,
    CHRONOTYPE_SORT_KEYCODE,
    CODEX_INSTANCE_KEYCODE,
    CODEX_INSTANCE_QUICK_DIGITS,
    PROJECT_CODEX_INSTANCE_KEYCODE,
    PROJECT_REORDER_DIRECTIONS,
    PROJECT_ACTIVITY_LOG_KEYCODE,
    CODEX_INSTANCE_OVERRIDE_DIGITS,
    FOCUSED_CODEX_INSTANCE_KEYCODE,
    CODE_QUESTION_KEYCODE,
    QUESTION_KEYS,
    QUESTION_MODIFIER,
    QUESTION_RESULTS,
    FOCUSED_REVIEW_KEYCODE,
    REVIEW_AGENT_KEYCODE,
    REVIEW_DECLINE_KEYCODE,
    REVIEW_SUBJECT_KEYCODE,
    BIND_DIRECTORY_KEYCODE,
    DATE_EDITOR_POPUP_KEYCODE,
    FOCUSED_TRANSFER_KEYCODE,
    STOPPED_BATCH_TRANSFER_KEYCODE,
    FOCUSED_PROMPT_COPY_KEYCODE,
    FOCUSED_PROMPT_HISTORY_KEYCODE,
    PROMPT_HISTORY_MERGE_KEYCODE,
    _clamp_slot_page,
    _DAILY_NUMPAD_SLOTS,
    LAST_EDITED_KEYCODE,
    _line_editor_autorepeat_allowed,
    MODEL_CYCLE_BACK_KEYCODE,
    MODEL_CYCLE_FWD_KEYCODE,
    MODEL_PROVIDER_BACK_KEYCODE,
    MODEL_PROVIDER_FWD_KEYCODE,
    ORIGINAL_RESTORE_KEYCODE,
    PRIORITY_KEYS,
    PROMPT_COPY_KEYCODE,
    _PROJECT_DIGIT_SLOTS,
    project_quick_assign_slot,
    REASONING_EFFORT_DOWN_KEYCODE,
    REASONING_EFFORT_UP_KEYCODE,
    _slot_page_count,
    _slot_page_for_index,
    _SLOT_PAGE_SIZE,
    TIMELINE_CYCLE_NEXT_KEYCODE,
    TIMELINE_CYCLE_PAST_KEYCODE,
    TASK_SPLIT_KEYCODE,
    BACKLOG_REVIEW_KEYCODE,
    TASK_SPLIT_REPROMPT_KEYCODE,
    TODO_DONE_KEYCODE,
    UNPUSHED_PUSH_KEYCODE,
    UNPUSHED_OVERVIEW_KEYCODE,
    WORKTREE_MERGE_KEYCODE,
    WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE,
    WORKSPACE_FILTER_KEYCODE,
    _VIEW_TRIGGERS,
    _WHEEL_NAVIGATION_MODES,
)

if TYPE_CHECKING:
    from .wheel_direction import WheelDirection

# Module-level constants and small helpers now live in notes_mode_constants;
# they are re-exported here so ``notes_mode.<NAME>`` keeps resolving for
# existing call sites and for tests that monkeypatch ``notes_mode.<NAME>``.
from .notes_mode_constants import (  # noqa: F401  (re-exported on purpose)
    _AGENT_CLIS,
    BRAIN_DUMP_OVERLAY_COLOR,
    CLONE_PROGRESS_OVERLAY_COLOR,
    _color_hex,
    _COMMIT_LOG_ROWS,
    _commit_log_window_start,
    CONFIRM_OVERLAY_COLOR,
    _EXTERNAL_EDIT_PENDING,
    EXTERNAL_EDIT_PERSIST_FAILED,
    _FILTER_CATEGORY_LABELS,
    GOAL_REFINEMENT_OVERLAY_COLOR,
    _join_hint_segments,
    MAX_VISIBLE_ROWS,
    _MENU_PROGRESS_BAR_WIDTH,
    _menu_window_start,
    MISSING_ORIGINAL_FLASH_SECONDS,
    NAV_JUMP_SIZE,
    NO_ORIGINAL_TEXT_MESSAGE,
    _normalize,
    NOTES_OVERLAY_COLOR,
    NOTIFY_BEFORE_MINUTE_STEP,
    PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID_ENV,
    PHRASE_AUTOMATION_NOTES_FILE_ENV,
    PAGE_SIZE,  # noqa: F401 (re-exported for call sites/tests)
    _PROJECT_CONFIG_FIELDS,
    _PROJECT_DEFAULT_COLOR,
    PROJECT_EXPORT_OVERLAY_COLOR,
    PROJECT_PROMPT_OVERLAY_COLOR,
    PUSH_RESULT_OVERLAY_COLOR,
    RECURRENCE_WINDOW_OVERLAY_COLOR,
    RESTORE_ORIGINAL_OVERLAY_COLOR,
    RouteDecision,
    SEARCH_QUERY_MARKER,
    TIMELINE_DEFAULT_DIRECTION,
    TIMELINE_DEFAULT_HOURS,
    TIMELINE_WINDOW_MAX_HOURS,
    TIMELINE_WINDOW_STEP_HOURS,
    TODO_QUICK_OVERLAY_COLOR,
    VIBE_MODE_TAG,
    _VISIBLE_ROWS_CACHE,
    visible_rows_for_primary_monitor,
    _WORKTREE_DIFF_MIN_ROWS,
    _WORKTREE_DIFF_SESSION_LINES,
    _worktree_session_line,
    WorktreeBreakdownRow,
)

# Behavior notes for names imported above, kept with the controller that relies
# on them:
#   * List rows ship their full text; the overlay formatter truncates each row
#     at the monitor width with an ellipsis, and pressing X continues the
#     selected note's hidden remainder on wrapped lines below its row. Paste
#     always types the stored text verbatim.
#   * ``PRIORITY_KEYS``/``project_quick_assign_slot`` map number-row keys to
#     project list slots for quick assignment: p then 1 assigns the first
#     project, …, p then 0 assigns the tenth.
#   * Locale-independent weekday/month labels live with the calendar renderer in
#     src/notes/calendar_view.py and are imported above under their historical
#     private names, which the row/deadline formatters here still use.

from .notes_repo_discovery import (  # noqa: F401  (re-exported for call sites/tests)
    _git_common_dir_for_checkout,
    _git_lines,
    _one_line_preview,
    _REPO_SCAN_MAX_DEPTH,
    _SHARED_WORKTREES_DIRNAME,
    _WORKTREE_GIT_TIMEOUT,
    discover_git_repos,
    is_under_shared_worktrees_store,
    list_repo_worktrees,
    main_checkout_for_path,
    resolve_default_project_checkout,
)
from .notes_agent_launch import (  # noqa: F401  (re-exported for call sites/tests)
    ACC_CODEX_INSTANCE_ENV,
    _agent_launch_env,
    _default_agent_launcher,
    _dispatch_prompt_body,
    _prepend_dispatch_skills,
    _TMUX_NESTED_ENV_KEYS,
    _wip_worktree_prompt,
    _worktree_agent_prompt,
    DISPATCH_PROMPT_TEMPLATE,
    WIP_WORKTREE_PROMPT_TEMPLATE,
    WORKTREE_AGENT_PROMPT_TEMPLATE,
)
from .notes_mode_agent_config import (  # noqa: F401  (re-exported for call sites/tests)
    NotesAgentConfigMixin,
    _AGENT_EFFORT_CLIS,
    _AGENT_EFFORTS,
    _AGENT_EFFORTS_BY_CLI,
    _AGENT_EFFORTS_GPT6_ASTRA,
    _AGENT_FIXED_DEFAULTS,
    _AGENT_MODEL_EFFORTS,
    _AGENT_MODELS,
    _MODEL_CYCLE,
    _compat_model_rows,
)
from .notes_mode_acc_binding import NotesAccBindingMixin
from .notes_mode_agent_launch import NotesAgentLaunchMixin
from .notes_mode_agent_monitor import NotesAgentMonitorMixin
from .notes_mode_browse import NotesBrowseMixin
from .notes_mode_clipboard import NotesClipboardMixin
from .notes_mode_clone import NotesCloneMixin
from .notes_mode_datephrase import NotesDatePhraseMixin
from .notes_mode_duplicates import NotesDuplicatesMixin
from .notes_mode_editing import NotesEditingMixin
from .notes_mode_goals import NotesGoalsMixin
from .notes_mode_hints import NotesHintsMixin
from .notes_mode_input import NotesInputMixin
from .notes_mode_lifecycle import NotesLifecycleMixin
from .notes_mode_projects import NotesProjectsMixin
from .notes_mode_push import NotesPushMixin
from .notes_mode_codex_instance import NotesCodexInstanceMixin
from .notes_mode_merge import NotesMergeMixin
from .notes_mode_screens import NotesScreensMixin
from .notes_mode_rendering import NotesRenderingMixin
from .notes_mode_original_restore import NotesOriginalRestoreMixin
from .notes_mode_overlay_state import NotesOverlayStateMixin
from .notes_mode_scheduling import NotesSchedulingMixin
from .notes_mode_sections import NotesSectionsMixin
from .notes_mode_selection import NotesSelectionMixin
from .notes_mode_attributes import NotesAttributesMixin
from .notes_mode_autorepeat import NotesAutorepeatMixin
from .notes_mode_chain import NotesChainMixin
from .notes_mode_sessions import NotesSessionsMixin
from .notes_mode_shutdown import NotesShutdownMixin
from .notes_mode_state import (
    daemon_thread_runner,
    init_agent_catalog_state,
    init_background_job_state,
    init_clone_transfer_state,
    init_interaction_state,
)
from .notes_mode_tags import NotesTagsMixin
from .notes_mode_transfer import NotesTransferMixin
from .notes_mode_views import NotesViewsMixin
from .notes_mode_timefields import NotesTimeFieldsMixin
from .notes_mode_trello import NotesTrelloMixin
from .notes_mode_worktree import NotesWorktreeMixin


from .notes_mode_summary import NotesSummaryEditingMixin


class NotesModeController(
    NotesAccBindingMixin,
    NotesSummaryEditingMixin,
    NotesAgentConfigMixin,
    NotesAgentLaunchMixin,
    NotesAgentMonitorMixin,
    NotesBrowseMixin,
    NotesClipboardMixin,
    NotesCloneMixin,
    NotesDatePhraseMixin,
    NotesDuplicatesMixin,
    NotesEditingMixin,
    NotesGoalsMixin,
    NotesHintsMixin,
    NotesInputMixin,
    NotesLifecycleMixin,
    NotesProjectsMixin,
    NotesPushMixin,
    NotesMergeMixin,
    NotesCodexInstanceMixin,
    NotesRenderingMixin,
    NotesSchedulingMixin,
    NotesScreensMixin,
    NotesSectionsMixin,
    NotesSelectionMixin,
    NotesAttributesMixin,
    NotesAutorepeatMixin,
    NotesChainMixin,
    NotesOriginalRestoreMixin,
    NotesOverlayStateMixin,
    NotesSessionsMixin,
    NotesShutdownMixin,
    NotesTagsMixin,
    NotesTransferMixin,
    NotesViewsMixin,
    NotesTimeFieldsMixin,
    NotesTrelloMixin,
    NotesWorktreeMixin,
    BaseComponent,
):
    """Drive the § notes overlay: browse, compose, and paste/delete notes."""

    def __init__(
        self,
        store: NotesStore,
        translator: KeyTranslator,
        overlay: OverlayController,
        in_progress_store: NotesStore | None = None,
        blocked_store: NotesStore | None = None,
        scheduled_store: NotesStore | None = None,
        history_store: NotesStore | None = None,
        done_store: NotesStore | None = None,
        focus_probe=None,
        projects_root: str | None = None,
        agent_launcher: Callable[..., None] | None = None,
        daily_overlay: OverlayController | None = None,
        confirm_overlay: OverlayController | None = None,
        workflow_notifier=None,
        external_editor: Callable[..., str | None] | None = None,
        clipboard_manager: ClipboardManager | None = None,
        copy_notifier: NotesCopyNotifier | None = None,
        chat_capturer: Callable[[str], str | None] | None = None,
        handoff_worktree_factory: Callable[[str], str | None] | None = None,
        handoff_transcript_writer: Callable[[str, str], str | None] | None = None,
        handoff_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        image_manager: CardImageManager | None = None,
        session_cleanup: Callable[[str], bool] | None = None,
        session_cleanup_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        bench_window_close_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        session_open_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        model_catalog_path: str | Path | None = None,
        model_catalog_save_runner: Callable[[Callable[[], None]], None] | None = None,
        project_prompt_service: ProjectSystemPromptService | None = None,
        project_prompt_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        project_export_compress_service: ProjectExportCompressService | None = None,
        project_export_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        project_rename_service: ProjectRenameService | None = None,
        project_rename_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        job_coordinator: JobCoordinator | None = None,
        review_controller=None,
        goal_refinement_service: GoalRefinementService | None = None,
        goal_refinement_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        brain_dump_service: BrainDumpService | None = None,
        brain_dump_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        date_phrase_service: DatePhraseService | None = None,
        date_phrase_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        live_dupe_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        notes_backup: Callable[[Path], Path] | None = None,
        unpushed_push_runner: Callable[..., object] | None = None,
        unpushed_push_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        worktree_merge_runner: Callable[..., object] | None = None,
        worktree_merge_thread_runner: Callable[[Callable[[], None]], None] | None = None,
        merge_prompt_run: Callable[..., object] | None = None,
        merge_prompt_sleep: Callable[[float], None] | None = None,
        merge_prompt_which: Callable[[str], str | None] | None = None,
        logger=None,
    ):
        """Initialize the controller with its persistence and UI dependencies.

        Args:
            store: Backing notes store read/written as the user browses.
            translator: Layout-aware keycode-to-character translator for compose.
            overlay: Controller rendering the notes list and compose buffer.
            in_progress_store: Store of tasks actively being worked on, shown in
                the In Progress block above the todo list. When omitted that
                block stays empty and Enter cannot promote tasks.
            blocked_store: Store of tasks that cannot be started yet, shown in
                the Blocked tab below the todo list. When omitted that tab stays
                empty and its hotkeys demote the note back into the todo list.
            scheduled_store: Store of notes whose relative schedule timer is
                counting down, shown in the Scheduled tab between the In
                Progress and Todo blocks. When omitted, scheduled notes simply
                stay in the todo list with their timer attached.
            history_store: Capped store of notes already used (pasted) or deleted,
                surfaced by the Home used-notes view. When omitted, Home has no
                history to show and removals are simply dropped.
            done_store: Store of tasks marked done (``f`` on todo, Right on
                in progress, or Enter paste), surfaced by the D done view. When
                omitted, pasting falls back to recording into ``history_store``.
            workflow_notifier: Optional workflow-status corner notifier for
                yellow in-progress and green done toasts.
            focus_probe: Optional probe answering whether an editable text
                field currently has focus (see :class:`FocusProbe`). When it
                definitively reports no editable target, pasting is blocked
                with an on-overlay warning instead of leaking keystrokes.
            projects_root: Folder scanned for git repositories by the project
                repo picker (defaults to ``~/projects``).
            agent_launcher: Callable opening a terminal running an agent
                command (argv list) in a working directory. Defaults to
                :func:`_default_agent_launcher`; injectable for tests.
            external_editor: Callable invoked for Ctrl+Shift+E external edits;
                defaults to :func:`edit_note_in_vscode` and is injectable for
                tests.
            clipboard_manager: Optional clipboard helper used by ``Ctrl+C`` to
                copy the selected note's full text; when omitted the copy hotkey
                is a no-op (it still swallows the key so nothing is typed).
            copy_notifier: Optional corner-notifier confirming the clipboard copy
                with a clear toast; when omitted no confirmation is shown.
            image_manager: Private attachment helper; its blocking desktop and
                filesystem operations run only in this controller's workers.
            session_cleanup: Callable that deactivates one ACC session by id
                after its linked note is marked done (kills the linked tmux
                session and closes its Kitty OS window on the project
                workspace). Runs via ``session_cleanup_thread_runner``.
            session_cleanup_thread_runner: Worker launcher for session cleanup;
                the default keeps tmux/xdotool calls off the grabbed input thread.
            bench_window_close_thread_runner: Worker launcher for closing a
                benched task's Kitty window while preserving its tmux session;
                the default keeps window-manager I/O off the grabbed input thread.
            model_catalog_path: Optional JSON path for Ctrl+Shift+M model visibility
                preferences. It defaults to the user's XDG config directory.
            model_catalog_save_runner: Worker launcher for model preference
                writes; the default keeps filesystem I/O off the evdev thread.
            project_prompt_service: Generator that writes selected-project
                Markdown instructions into the private NOTES repository.
            project_prompt_thread_runner: Worker launcher for project prompt
                generation; injectable so tests can prove the evdev thread does
                not perform model, filesystem, or Git work.
            project_export_compress_service: Qwen Flash compressor for plain
                projects-submenu **I** features-list export; injectable so
                tests can assert prompt shaping without network I/O.
            project_export_thread_runner: Worker launcher for project notes
                export (LLM compression and clipboard); injectable so tests
                prove the evdev thread never blocks on model or clipboard work.
                Prefer :attr:`job_coordinator` for multi-job queueing.
            project_rename_service: Deterministic Git-backed repository rename
                service; injectable for temporary-repository tests.
            project_rename_thread_runner: Worker launcher keeping repository
                scanning, file writes, and Git commits off the evdev thread.
            job_coordinator: Shared serial queue + bottom-right panel for
                export compress and project system-prompt jobs so multiple
                starts stack instead of being dropped while one runs.
            review_controller: Shared worktree reviewer used for committed
                public-push project diffs.
            goal_refinement_service: Qwen clarification/refinement service.
            goal_refinement_thread_runner: Worker launcher keeping project,
                network, Qwen, backup, and notes writes off evdev.
            brain_dump_service: Qwen Flash project-assignment service used by
                the Alt+Left brain dump capture.
            date_phrase_service: Natural-language date parser backing the ``p``
                prompt in the date editor popup.
            date_phrase_thread_runner: Worker launcher used only when a typed
                date phrase needs the model fallback.
            brain_dump_thread_runner: Worker launcher keeping the brain dump
                network call off evdev.
            live_dupe_thread_runner: Worker launcher for the live duplicate
                preview scan; injectable so tests can run it inline.
            notes_backup: Timestamped backup callable invoked before applying
                accepted refinements; injectable for temporary-path tests.
            unpushed_push_runner: Subprocess runner for git/gh used by the
                Ctrl+Shift+P unpushed-push path (injectable for tests).
            unpushed_push_thread_runner: Worker launcher for plan/push work so
                the grabbed hotkey thread never blocks on network git or gh.
            worktree_merge_runner: Subprocess runner for the O / Shift+O
                merge-primary-into-worktree path (injectable for tests).
            worktree_merge_thread_runner: Worker launcher so the grabbed
                hotkey thread never blocks on ``git merge`` or tmux prompt
                send.
            merge_prompt_run: Subprocess runner used by the shipped
                conflict-fix tmux prompt path (injectable for tests).
            merge_prompt_sleep: Sleep used for the harness Enter settle
                delay when sending a conflict-fix prompt.
            merge_prompt_which: Executable lookup for ``tmux`` when sending
                the conflict-fix prompt.
            logger: Debug logger instance used for entry logs.
        """
        self.store = store
        self.in_progress_store = in_progress_store
        self.blocked_store = blocked_store
        self.scheduled_store = scheduled_store
        self.history_store = history_store
        self.done_store = done_store
        self.focus_probe = focus_probe
        self.translator = translator
        self.overlay = overlay
        # Independent second overlay window (its own GTK helper process, like the
        # deadline notifier) that shows the daily-task box to the right of the
        # notes overlay while notes mode is open. ``None`` disables the box.
        self.daily_overlay = daily_overlay
        # Independent overlay window (its own GTK helper process) that renders
        # destructive and clipboard-import confirmations as centred popups,
        # separate from the notes list so they are never footer lines at the
        # bottom of that window. ``None`` keeps the inline bottom-footer prompt.
        self.confirm_overlay = confirm_overlay
        self.workflow_notifier = workflow_notifier
        self.clipboard_manager = clipboard_manager
        self.copy_notifier = copy_notifier
        # Ctrl+Alt+Enter chat-handoff collaborators: the transcript capturer
        # reads the linked ACC tmux session's full scrollback, the transcript
        # writer persists it under the launch cwd's tmp/, the worktree factory
        # creates the isolated git worktree the new agent launches in, and the
        # thread runner moves that synchronous subprocess work off the grabbed
        # evdev loop. All four are injectable for tests.
        self._chat_capturer = chat_capturer or capture_chat_transcript
        self._handoff_worktree_factory = (
            handoff_worktree_factory or create_handoff_worktree
        )
        self._handoff_transcript_writer = (
            handoff_transcript_writer or write_handoff_transcript_markdown
        )
        self._handoff_thread_runner = handoff_thread_runner or daemon_thread_runner(
            "notes-chat-handoff"
        )
        self._session_cleanup = session_cleanup or (
            lambda session_id: deactivate_session_by_id(session_id, logger=logger)
        )
        self._session_cleanup_thread_runner = (
            session_cleanup_thread_runner
            or daemon_thread_runner("notes-session-cleanup")
        )
        self._bench_window_close_thread_runner = (
            bench_window_close_thread_runner
            or daemon_thread_runner("notes-bench-window-close")
        )
        # Opening/focusing an ACC session probes tmux, Kitty remote control, and
        # xdotool — all blocking I/O that must never run on the grabbed § hotkey
        # thread (see AGENTS.md "Input / evdev safety"). Enter dispatches the
        # decision here so the loop returns immediately.
        self._session_open_thread_runner = (
            session_open_thread_runner
            or daemon_thread_runner("notes-session-open")
        )
        self.image_manager = image_manager or CardImageManager(
            notes_path=store.path, logger=logger
        )
        self.model_catalog_preferences = ModelCatalogPreferences(model_catalog_path)
        self._model_catalog_save_runner = (
            model_catalog_save_runner
            or daemon_thread_runner("notes-model-catalog-save")
        )
        self.project_prompt_service = (
            project_prompt_service
            or ProjectSystemPromptService.from_store(store, logger=logger)
        )
        self._project_prompt_thread_runner = (
            project_prompt_thread_runner
            or daemon_thread_runner("notes-project-system-prompt")
        )
        self.project_export_compress_service = (
            project_export_compress_service
            or ProjectExportCompressService(logger=logger)
        )
        self._project_export_thread_runner = (
            project_export_thread_runner
            or daemon_thread_runner("phrase-automation-project-export")
        )
        self.project_rename_service = (
            project_rename_service or ProjectRenameService(logger=logger)
        )
        self._project_rename_thread_runner = (
            project_rename_thread_runner
            or daemon_thread_runner("notes-project-rename")
        )
        self._project_rename_lock = threading.Lock()
        self._project_rename_pending: ProjectRenameResult | None = None
        self._project_rename_running = False
        self._project_rename_status = ""
        self.job_coordinator = job_coordinator
        self.review_controller = review_controller
        self._project_export_lock = threading.Lock()
        self._project_export_pending: tuple[
            ProjectExportCompressProgress,
            ProjectExportCompressResult | None,
            bool | None,
        ] | None = None
        self._project_export_progress = ProjectExportCompressProgress(0, "Queued…")
        self._project_export_result: ProjectExportCompressResult | None = None
        self._project_export_clipboard_success: bool | None = None
        self._project_export_project_id: str | None = None
        self._project_export_project_name = ""
        self._project_export_running = False
        self._project_prompt_lock = threading.Lock()
        self._project_prompt_pending: tuple[
            ProjectPromptProgress, ProjectPromptResult | None
        ] | None = None
        self._project_prompt_progress = ProjectPromptProgress(0, "Queued…")
        self._project_prompt_result: ProjectPromptResult | None = None
        self._project_prompt_project_id: str | None = None
        self._project_prompt_project_name = ""
        self._project_prompt_running = False
        self.goal_refinement_service = (
            goal_refinement_service
            or GoalRefinementService(
                logger=logger,
                project_prompt_service=self.project_prompt_service,
            )
        )
        self.task_split_service = TaskSplitService(logger=logger)
        self._task_split_thread_runner = daemon_thread_runner("notes-task-split")
        self._goal_refinement_thread_runner = (
            goal_refinement_thread_runner
            or daemon_thread_runner("notes-goal-refinement")
        )
        self.brain_dump_service = brain_dump_service or BrainDumpService(
            logger=logger,
            project_prompt_service=self.project_prompt_service,
        )
        self._brain_dump_thread_runner = (
            brain_dump_thread_runner
            or daemon_thread_runner("notes-brain-dump")
        )
        self.date_phrase_service = date_phrase_service or DatePhraseService(
            logger=logger
        )
        self._date_phrase_thread_runner = (
            date_phrase_thread_runner
            or daemon_thread_runner("notes-date-phrase")
        )
        # Live duplicate preview under the compose editor. The scan is
        # throttled to ``_dupecheck_interval`` seconds (``pa
        # dupecheck_interval <seconds>``) so continuous typing cannot spin the
        # similarity scan on every keystroke; the last result stays pinned
        # under the editor between refreshes.
        self._live_dupe_matches: list[NoteDuplicate] = []
        self._live_dupe_text: str | None = None
        self._live_dupe_at: float = 0.0
        self._dupecheck_interval = read_dupecheck_interval(logger=logger)
        # Grace period before the first scan of a draft. The clock starts when
        # the user begins writing the sentence (``_live_dupe_typing_started_at``
        # below), not when compose opens, so the ranked list appears once there
        # is enough text to rank instead of after the first letter.
        self._dupecheck_initial_delay = INITIAL_DUPECHECK_DELAY_SECONDS
        self._live_dupe_typing_started_at: float | None = None
        # The scan itself runs off the evdev thread (a store read plus the
        # similarity pass must never stall typing), so the preview carries an
        # explicit state the status line renders: what it is doing right now
        # and how long until the next refresh.
        self._live_dupe_lock = threading.Lock()
        self._live_dupe_pending: tuple[str, list[NoteDuplicate] | None, str | None] | None = None
        self._live_dupe_scan_text: str | None = None
        self._live_dupe_error: str | None = None
        self._live_dupe_ticker: threading.Thread | None = None
        self._live_dupe_ticker_stop = threading.Event()
        # Identity of the thread currently inside ``_live_dupe_thread_runner``.
        # A synchronous test runner finishes the scan before the launcher
        # returns; repainting from there would recurse into the render that is
        # still being built, so the result is only pinned and the repaint is
        # left to the caller.
        self._live_dupe_launch_thread: int | None = None
        self._live_dupe_thread_runner = live_dupe_thread_runner or daemon_thread_runner(
            "notes-live-dupecheck"
        )
        # Alt+Left multi-line capture: armed by ``enter_brain_dump_compose`` and
        # cleared by the same compose reset that clears ``_todo_quick``.
        self._brain_dump = False
        self._brain_dump_running = False
        self._brain_dump_progress = BrainDumpProgress(0, "Queued…")
        self._brain_dump_result: BrainDumpResult | None = None
        # Worker updates cross back to the evdev thread through the same
        # lock + wakeup handshake the goal refinement pass uses, so nothing
        # touches the store or overlay off-thread.
        self._brain_dump_lock = threading.Lock()
        self._brain_dump_pending: tuple[
            BrainDumpProgress, BrainDumpResult | None
        ] | None = None
        self._brain_dump_note_ids: tuple[str, ...] = ()
        self._notes_backup = notes_backup or create_notes_backup
        # Ctrl+Shift+P unpushed-push path: plan (visibility + commit list) and
        # git push both run via the injectable thread runner so the evdev loop
        # never blocks on network I/O (see AGENTS.md "Input / evdev safety").
        self._unpushed_push_runner = unpushed_push_runner or subprocess.run
        self._unpushed_push_thread_runner = (
            unpushed_push_thread_runner
            or daemon_thread_runner("notes-unpushed-push")
        )
        # Protect only recap state transitions; repository probes run unlocked.
        self._unpushed_overview_lock = threading.Lock()
        self._unpushed_overview_rows = ()
        self._unpushed_overview_page = 0
        self._unpushed_overview_generation = 0
        self._unpushed_overview_loading = False
        self._unpushed_overview_ready = False
        # O / Shift+O merge-primary-into-worktree: git merge and the
        # conflict-fix tmux prompt both run via the injectable thread runner
        # so the evdev loop never blocks (see AGENTS.md "Input / evdev safety").
        self._worktree_merge_runner = worktree_merge_runner or subprocess.run
        self._worktree_merge_thread_runner = (
            worktree_merge_thread_runner
            or daemon_thread_runner("notes-worktree-merge")
        )
        self._merge_prompt_run = merge_prompt_run or subprocess.run
        self._merge_prompt_sleep = merge_prompt_sleep or time.sleep
        self._merge_prompt_which = merge_prompt_which or shutil.which
        init_background_job_state(self)
        # Git-decoration caches finish on several worker threads at once. Their
        # callbacks only enqueue one coalesced repaint; they never build the
        # full browse screen themselves and therefore cannot starve the evdev
        # thread while the user navigates (see NotesRenderingMixin).
        self._browse_git_repaint_lock = threading.Lock()
        self._browse_git_repaint_timer: threading.Timer | None = None
        self._browse_git_repaint_pending = 0
        self._browse_git_repaint_rendering = False
        self._browse_git_repaint_generation = 0
        self._browse_git_repaint_last_update_at = 0.0
        # Per-project unpushed commit counts for the bottom completion footer.
        # Browse open uses peek/prime so the first paint never cold-fills Git
        # (see :class:`ProjectUnpushedCache`).
        self._project_unpushed_cache = ProjectUnpushedCache(
            logger=logger,
            on_update=self._on_browse_git_cache_update,
        )
        self._project_off_main_cache = ProjectUnpushedCache(
            logger=logger,
            on_update=self._on_browse_git_cache_update,
            count_function=compute_off_main_count,
            metric_name="off_main",
        )
        # Per-project private/public classification for the projects menu and
        # push-message indicators. Never cold-fills with ``gh`` on the hotkey
        # thread (see :class:`ProjectVisibilityCache`).
        self._project_visibility_cache = ProjectVisibilityCache(
            logger=logger,
            on_update=self._on_visibility_cache_update,
        )
        # GitHub repository counts share the visibility cache's background
        # repaint path; neither Git nor the API runs on the evdev thread.
        self._project_github_stats_cache = ProjectGithubStatsCache(
            logger=logger,
            on_update=self._on_visibility_cache_update,
        )
        # Per-project "seconds since the last commit", shown on projects-menu
        # rows and completion-footer segments. Same TTL + background-refresh
        # contract as the caches above (see :class:`ProjectCommitAgeCache`).
        self._project_commit_age_cache = ProjectCommitAgeCache(
            logger=logger,
            on_update=self._on_browse_git_cache_update,
        )
        # Per-project commits-per-day histogram feeding the completion footer's
        # activity graph. Same TTL + background-refresh contract as the caches
        # above (see :class:`ProjectCommitDaysCache`), with a longer TTL because
        # its ``git log`` walk is the heaviest of the set and a day's cell shade
        # barely moves minute to minute.
        self._project_commit_days_cache = ProjectCommitDaysCache(
            logger=logger,
            on_update=self._on_browse_git_cache_update,
        )
        self._daily_token_cache = DailyTokenCache(
            Path.home(), on_update=self._on_browse_git_cache_update
        )
        # Per-project uncommitted diff size (``+added/-removed``), shown on
        # projects-menu rows and completion-footer segments. Same TTL +
        # background-refresh contract as the caches above (see
        # :class:`ProjectDiffStatCache`).
        self._project_diff_stat_cache = ProjectDiffStatCache(
            logger=logger,
            on_update=self._on_browse_git_cache_update,
        )
        # Which agent session is running in which worktree, parsed from the
        # live ACC tmux window titles. Same TTL + background-refresh contract,
        # so the Alt+W breakdown can name the agent writing a dirty checkout
        # without running ``tmux`` on the evdev thread.
        self._worktree_session_cache = AgentWorktreeSessionCache(logger=logger)
        # Per-note "commits behind the primary branch" for the In Progress
        # badges. Strictly background-filled (prime/peek, never a synchronous
        # cold fill) because one browse list can hold a dozen worktrees; the
        # on_update callback repaints the overlay as the counts land (see
        # :class:`WorktreeBehindCache`).
        # ACC accepts the stdlib sink behind our compatibility logger facade.
        self._worktree_behind_cache = WorktreeBehindCache(
            logger=logger._logger if logger is not None else None,
            on_update=self._on_browse_git_cache_update,
        )
        # The note picked up for chaining (a in the active browse list). While
        # set, the note "hovers" with the cursor as a small preview row and
        # nothing is written until Enter drops it behind the highlighted
        # parent; Esc puts it back untouched.
        self._chain_pick: NoteEntry | None = None
        self.cursor = 0
        self.revealed = 0
        self.paginated = False
        # Whether the selected note is expanded in full below its row (toggled
        # with X, cleared whenever the selection or the view changes).
        self.expanded = False
        # Whether extra lines of a multiline note are shown below the selected
        # row (toggled with W, cleared on ↑/↓ navigation).
        self.multiline_expanded = False
        self._external_editor = external_editor or edit_note_in_vscode
        init_interaction_state(self)
        # Repo picker (project → git repository tagging) state: the folder
        # scanned for repos, the scanned relative paths, the selector row, and
        # the project being tagged.
        self.projects_root = os.path.abspath(
            os.path.expanduser(projects_root or "~/projects")
        )
        init_clone_transfer_state(self)
        # Enter send-note-to-agent flow state: the launcher opening the
        # terminal, the current menu stage ("cli" → "model" → "effort"), the
        # selector row, the picks so far, and the note/repo being sent.
        self.agent_launcher = agent_launcher or (
            lambda argv, cwd, extra_env=None: _default_agent_launcher(
                argv,
                cwd,
                logger,
                extra_env=extra_env,
                on_launch_failed=self._notify_agent_launch_failed,
            )
        )
        init_agent_catalog_state(self)
        # Sized so the browse list can reach the bottom of the main monitor
        # before the viewport starts scrolling.
        self._max_visible_rows = visible_rows_for_primary_monitor(logger)
        super().__init__(logger)
        self.log_entry(
            "notes_mode.py_NotesModeController.__init__",
            max_visible_rows=self._max_visible_rows,
        )

    # -- Opening -----------------------------------------------------------

    def open_for_trigger(self, keycode: int) -> RouteDecision | None:
        """Open notes mode for a §-prefixed trigger key, if one matches.

        Args:
            keycode: The evdev key code pressed immediately after the § prefix.

        Returns:
            A route decision swallowing the key when notes mode opened, or
            ``None`` when the key is not a notes trigger (so the router can fall
            back to its normal sequence handling).
        """
        if keycode == ecodes.KEY_LEFT:
            return self.enter_compose()
        view = _VIEW_TRIGGERS.get(keycode)
        if view is not None:
            # Opening the notes UI is also when the monitor layout is
            # re-checked: one tiny ``xrandr --current --query`` fingerprint
            # that only pays for a full probe when a screen was actually added,
            # removed, moved, or re-primaried since the last open. Everything
            # downstream (the red default ``M#`` on project rows and the launch
            # placement) then reads the refreshed cache for free.
            refresh_primary_monitor(logger=self.logger)
            previous_rows = self._max_visible_rows
            self._max_visible_rows = visible_rows_for_primary_monitor(self.logger)
            if self._max_visible_rows != previous_rows:
                self.logger.info(
                    "notes_mode.py_visible_rows_refreshed",
                    previous_rows=previous_rows,
                    max_visible_rows=self._max_visible_rows,
                )
            from_top, paginated = view
            return self.enter_view(from_top=from_top, paginated=paginated)
        return None

    def open_for_wheel(self, direction: WheelDirection) -> RouteDecision | None:
        """Open notes mode for a §+wheel trigger, matching §+arrow placement.

        Wheel-down opens the browse list with the newest note selected at the
        top; wheel-up opens with the oldest note at the bottom. Paginated §+Home
        has no wheel equivalent.

        Args:
            direction: Parsed scroll direction from a ``REL_WHEEL`` event.

        Returns:
            A route decision swallowing the wheel step when notes mode opened,
            or ``None`` when the direction is not a browse opener.
        """
        if direction == "down":
            return self.enter_view(from_top=True, paginated=False)
        if direction == "up":
            return self.enter_view(from_top=False, paginated=False)
        return None

    def suspend_session(self) -> RouteDecision:
        """Park the current screen (Ctrl+Esc) and close the overlay.

        Unlike Esc, this does not throw the screen away: the mode, cursor,
        submenu selection, and any half-typed note are captured first, so the
        next ``§ + ↑/↓/Home`` or ``§ + wheel`` reopens on exactly this screen.
        It works from every menu, editor, and picker — the snapshot is taken
        from the controller's own state rather than a per-mode list.

        Draft images are kept on disk (the normal close discards them) because
        the compose draft they belong to is coming back.

        Returns:
            The standard route decision (event swallowed, nothing typed).
        """
        self.log_entry("notes_mode.py_suspend_session", mode=self.mode)
        if not self.active:
            return False, None, None
        if self._external_edit_in_progress:
            # A VS Code round-trip owns the session; parking it would strand the
            # editor hand-off with no screen to return to.
            self.logger.info("notes_mode.py:suspend_session_skipped_external_edit")
            return False, None, None
        snapshot = capture_session(self)
        self._suspending = True
        try:
            self.reset()
        finally:
            self._suspending = False
        self._suspended_session = snapshot
        self.logger.info(
            "notes_mode.py:session_suspended",
            mode=snapshot.mode,
            attributes=len(snapshot.attributes),
            editors=len(snapshot.editors),
        )
        print("§ session parked (Ctrl+Esc). Reopen with § + ↑/↓/Home or § + wheel.")
        return False, None, None

    def _resume_suspended_session(self) -> RouteDecision:
        """Reopen the screen parked by :meth:`suspend_session`.

        The parked lists are restored as they were rather than re-read from
        disk, so the user lands on the identical screen they left; normal
        navigation refreshes them from that point on.

        Returns:
            The standard route decision (event swallowed, nothing typed).
        """
        snapshot = self._suspended_session
        self._suspended_session = None
        if snapshot is None:  # pragma: no cover - defensive guard
            return self.enter_view(from_top=True, paginated=False)
        self.log_entry("notes_mode.py_resume_suspended_session", mode=snapshot.mode)
        if not self.active:
            self.store.begin_sync_batch()
        self.active = True
        restore_session(self, snapshot)
        # The park may be resumed on a different desktop than it was taken on,
        # so the workspace filter is re-resolved against the workspace we are
        # actually reopening on instead of restoring the parked view verbatim.
        # Browse lists are rebuilt only when that actually changes the wall, to
        # keep the promise that a parked screen comes back exactly as it was.
        previous_filter = self._workspace_filter
        previous_active = self._workspace_filter_active
        self._refresh_workspace_filter()
        if (
            self._workspace_filter_active != previous_active
            or self._workspace_filter != previous_filter
        ):
            self._reload_active_lists()
            total = len(self.notes)
            self.revealed = min(PAGE_SIZE, total) if self.paginated else total
            self.cursor = min(self.cursor, max(total - 1, 0))
        # Hold latches never span a close/reopen, and the monitor geometry may
        # have changed while the session was parked.
        self._clear_browse_move_hold_state()
        self._max_visible_rows = visible_rows_for_primary_monitor(self.logger)
        self._resume_browse_overlay()
        self.overlay.set_color(self._resumed_overlay_color())
        self.overlay.show("", centered=True)
        self._restore_overlay_for_mode()
        self._refresh_daily_box()
        print(f"§ parked session restored ({self.mode}). Esc closes it normally.")
        return False, None, None


    def _aux_store(self) -> NotesStore | None:
        """Return the store behind the currently shown drill-in view."""
        return self.done_store if self.list_kind == "done" else self.history_store

    # -- Event handling ----------------------------------------------------

    @property
    def wheel_navigation_active(self) -> bool:
        """Return whether wheel steps should move list selection.

        Compose and inline config editors keep wheel events for the focused app;
        browse menus and picker sub-views that already navigate with ↑/↓ consume
        wheel steps the same way. While VS Code owns a Ctrl+Shift+E edit the browse
        UI is suspended so wheel steps reach the focused editor instead.
        """
        if self._external_edit_in_progress:
            return False
        return self.active and self.mode in _WHEEL_NAVIGATION_MODES

    def _entry_by_id(self, note_id: str | None) -> NoteEntry | None:
        """Find a note in the currently loaded active blocks by stable id."""
        wanted = (note_id or "").strip()
        if not wanted:
            return None
        for entry in (
            *self.in_progress_entries,
            *self.scheduled_entries,
            *self.entries,
            *self.blocked_entries,
        ):
            if entry.id == wanted:
                return entry
        return None

    # -- Teardown ----------------------------------------------------------

    def reset(self, *, force: bool = False) -> None:
        """Close notes mode and restore the overlay's default appearance.

        Parameters: self - notes controller; force - also reset an inactive controller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}, force={force}")
        self.log_entry("notes_mode.py_reset", active=self.active, force=force)
        if not self.active and not force:
            print(None)
            return
        view = getattr(self, "_async_help_view", None)
        if view is not None:
            view.close()
        self.active = False
        self._cancel_browse_git_repaint()
        self.mode = "view"
        self.list_kind = "active"
        self.notes = []
        self.entries = []
        self.in_progress_entries = []
        self.scheduled_entries = []
        self.blocked_entries = []
        # Lists were zeroed without going through _reload_active_lists, so
        # drop the cached navigation order to avoid a stale index set.
        self._navigation_indices_cache = None
        self._project_completion_cache = None
        self._project_completion_file_token = None
        self._chain_pick = None
        self.cursor = 0
        self.revealed = 0
        self.expanded = False
        self.multiline_expanded = False
        self._external_edit_in_progress = False
        self._external_edit_suspended_browse = False
        self._return_paginated = False
        self._draft_pending = False
        self._editing_store = None
        self._editing_index = None
        self._editing_note_id = None
        self._editor.reset("")
        self._compose_priority = None
        self._compose_pinned = False
        self._deadline_value = None
        self._deadline_field = 0
        self._notify_before_value = None
        self._notify_before_field = 0
        self._event_value = None
        self._event_field = 0
        self._date_editor_popup = None
        self._compose_time_focus = None
        self._schedule_value = None
        self._schedule_field = 0
        self._compose_notify = True
        # A Ctrl+Esc park is not a discard: the compose draft (and therefore its
        # attached images) is coming back on the next open.
        if self._compose_images and not self._suspending:
            self.image_manager.discard_draft_images(self._compose_images)
        self._compose_images = []
        self._compose_project = None
        self._compose_agent_harness = None
        self._compose_agent_model = None
        self._compose_agent_effort = None
        self._projects = []
        self._project_cursor = 0
        self._project_return = "view"
        self._project_config_id = None
        self._project_name_editor.reset("")
        self._project_label_editor.reset("")
        self._project_color = list(_PROJECT_DEFAULT_COLOR)
        self._project_field = 0
        self._project_rename_id = None
        self._project_rename_editor.reset("")
        self._project_rename_status = ""
        self._filter_cursor = 0
        self._filter_draft = {category: set() for category in FILTER_CATEGORIES}
        # Tag submenu state mirrors the project submenu so reset clears both.
        self._tags = []
        self._tag_cursor = 0
        self._tag_return = "view"
        self._tag_target_note_id = None
        self._tag_config_id = None
        self._tag_name_editor.reset("")
        self._tag_color = list(_PROJECT_DEFAULT_COLOR)
        self._tag_field = 0
        self._filter_category = 0
        self._groups = []
        self._group_cursor = 0
        self._group_members_id = None
        self._group_member_cursor = 0
        self._group_config_id = None
        self._group_name_editor.reset("")
        self._compose_tags = []
        self._marked_ids = set()
        self._shift_select_anchor = None
        self._shift_range_ids = set()
        self._agent_multi_ids = []
        self._clear_handoff_state()
        self._clear_browse_move_hold_state()
        self._compose_daily = False
        self._compose_night_mode = False
        self._compose_cannot_one_agent = False
        # Closing the menu also drops the quick-add banner/color mode so the
        # next plain §+Left compose opens blue again.
        self._todo_quick = False
        self._daily_entries = []
        self._pending_delete = None
        self._pending_project_delete = None
        self._project_delete_name_editor.reset("")
        self._pending_project_merge = None
        self._pending_paste = None
        self._pending_prompt_copy = None
        self._pending_agent_untagged = None
        self._pending_cannot_one_agent = None
        self._cannot_one_agent_bypass = False
        self._pending_unpushed_push = None
        self._unpushed_push_candidates = ()
        self._unpushed_push_cursor = 0
        self._unpushed_private_only_push_menu = False
        with self._unpushed_overview_lock:
            self._unpushed_overview_rows = ()
            self._unpushed_overview_page = 0
            self._unpushed_overview_generation += 1
            self._unpushed_overview_loading = False
            self._unpushed_overview_ready = False
        self._unpushed_push_reviewed_path = None
        self._unpushed_push_reviewed_paths.clear()
        self._merge_conflict_results = []
        self._merge_instance_picker = None
        self._codex_instance_picker = None
        self._pending_push_result = None
        self._pending_reset_warning = None
        self._hide_confirm_popup()
        # Per-note agent-config editor state is cleared on close so a later
        # browse session never inherits a stale note id or stored config.
        self._agent_config_store = None
        self._agent_config_index = None
        self._agent_config_id = None
        self._agent_config_note = None
        self._agent_config_path = None
        self._agent_config_extra_env = {}
        self._agent_presets = []
        self._agent_preset_cursor = 0
        self._agent_preset_mode = False
        self._agent_preset_edit_id = None
        self._goal_refinement_targets = ()
        self._task_split_target = None
        self._task_split_result = None
        self._task_split_request_id += 1
        self._goal_refinement_request_id += 1
        self._goal_refinement_running = False
        self._goal_refinement_applying = False
        self._task_split_applying = False
        self._task_split_prompt_editor.reset("")
        self._backlog_review_active = False
        self._backlog_review_entries = ()
        self._backlog_review_ids = ()
        self._backlog_review_index = 0
        self._backlog_review_unavailable_ids.clear()
        self._goal_refinement_stores = {}
        self._goal_questions = ()
        self._goal_answer_editor.reset("")
        self._goal_accept_enter_held = False
        # Closing the whole session also drops any temporary Ctrl+F query so
        # the next browse session starts from the bare S browse filter.
        self._search_query = ""
        self._search_caret = 0
        self._clear_sweep()
        # The daily box is a sibling of the notes overlay: it closes with it.
        self._hide_daily_box()
        # Drop the cached top timeline so a stale block never leads the next open,
        # and restore the default next-24h window for the following session.
        self._event_timeline_text = ""
        self._event_timeline_items = 0
        self._timeline_direction = TIMELINE_DEFAULT_DIRECTION
        self._timeline_hours = TIMELINE_DEFAULT_HOURS
        self._timeline_user_cycled = False
        # Hide the overlay first so the interface disappears instantly, then
        # close the session-wide git batch opened when the UI was first shown:
        # every mutation made while the interface was open lands in one
        # commit+push here, after the user is already back to work.
        self._suppress_browse_overlay()
        self.overlay.set_color(None)
        self.overlay.hide()
        # Flush the session batch off the hotkey thread: overlay.hide() only
        # queues the redraw, so a synchronous commit+push here would block the
        # event loop and keep the interface on screen until git finished. The
        # store is RLock-guarded per path, so a background flush is safe even
        # if notes mode reopens while the push is still running.
        threading.Thread(
            target=self.store.end_sync_batch,
            name="notes-session-flush",
            daemon=True,
        ).start()
        print(None)
