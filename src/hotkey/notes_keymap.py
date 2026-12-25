"""Single source of truth for the notes app's key bindings.

Every keycode, key→action table, and key-driven slot/autorepeat rule used by the
notes overlay (:mod:`src.hotkey.notes_mode`) lives here, so a binding can be
found, reviewed, and rebound in one place instead of hunting through the
controller.

Layout of this module — read the section banners top to bottom:

``Browse entry points``
    Which keys open the notes list after the ``§`` prefix.
``Console function keys``
    The bare F-keys (no modifier, no ``§``) that act directly on the focused
    console, plus the window-scoped note-action table and its §-scoped subset.
``Unmodified browse actions``
    Single, unshifted keys that act on the highlighted note.
``Modifier chords``
    Alt/Ctrl chords for model, provider, reasoning effort, and pushing.
``Priority and tile tables``
    Letter→value lookup tables.
``Numeric slot banks``
    Number-row and numpad digit keys mapped to list slots, plus the helpers
    that turn a pressed digit into an absolute list index.
``Autorepeat policy``
    Which keys and which browse sub-modes may act on held-key autorepeat.

Adding or changing a binding
----------------------------
1. Add the constant or table entry here, with a comment saying what the key
   does and why that key was chosen.
2. Check the *Nordic keyboard hotkeys* rule in ``AGENTS.md``: a new binding
   must be reachable without Shift or AltGr on a Nordic ISO layout. Never bind
   ``[`` ``]`` ``{`` ``}`` ``\\`` or other US-punctuation keys that are shifted
   or AltGr-only there.
3. Grep this module for the keycode first — an unshifted letter is very likely
   already taken by another browse action.
4. Import the name in ``notes_mode.py`` (the re-export block near the top) and
   use the constant; never inline a raw ``ecodes.KEY_*`` for a new binding.

``notes_mode`` re-exports every public name below, so existing imports such as
``from src.hotkey.notes_mode import TODO_DONE_KEYCODE`` keep working.
"""

from __future__ import annotations

from evdev import ecodes

# ---------------------------------------------------------------------------
# Browse entry points
# ---------------------------------------------------------------------------

# Keys that open notes mode straight after the § prefix, mapped to
# ``(from_newest, paginated)``. Compose (§ + Left) is handled separately in the
# controller because it takes no list arguments.
_VIEW_TRIGGERS = {
    ecodes.KEY_DOWN: (True, False),   # from newest (top), full menu
    ecodes.KEY_UP: (False, False),    # from oldest (bottom), full menu
    ecodes.KEY_HOME: (True, True),    # from newest (top), paginated 10 at a time
}

# ---------------------------------------------------------------------------
# Console (focused-terminal) function keys
# ---------------------------------------------------------------------------
# Keys that act directly on the focused console (kitty terminal) used to
# require the § prefix (§+0, §+8, §+9, §+Ä, §+H, §+¨, §+Page Up, §+Backspace,
# §+Delete). They are now bare function keys with no modifier, one distinct
# F-key per action so none of them overlap. Bare F1 is distinct from the §+F1 terminal
# help entry and F2/F3 stay untouched (ACC owns passive F2/F3 rename grabs on
# agent windows), so the console row continues at F4. The event router dispatches
# these through CONSOLE_FUNCTION_KEY_ACTIONS below, only when no § capture is
# active and no modifier is held.

# Bare F1 is available outside Notes. Keep modifier chords with Kitty.
CODE_QUESTION_KEYCODE = ecodes.KEY_F1
# Right Alt is AltGr on Nordic layouts. Only claim this pair for a live card.
QUESTION_MODIFIER = ecodes.KEY_RIGHTALT
QUESTION_RESULTS = {ecodes.KEY_ENTER: "open", ecodes.KEY_ESC: "cancel"}
QUESTION_KEYS = {
    ecodes.KEY_ENTER: "send", ecodes.KEY_KPENTER: "send",
    ecodes.KEY_ESC: "cancel", ecodes.KEY_BACKSPACE: "erase",
}

# F4 opens the title-scoped review (or vibe-complete) for the focused kitty
# console — the old §+0 / keypad-0 chord. When focus is not a kitty window the
# key falls through and is forwarded to the app unchanged.
FOCUSED_REVIEW_KEYCODE = ecodes.KEY_F4

# F5 copies the focused ACC agent's transfer-handoff prompt after an Enter
# confirmation — the old §+8. Stays separate from the F6 transfer picker; the
# source terminal remains open and unchanged.
FOCUSED_PROMPT_COPY_KEYCODE = ecodes.KEY_F5
# F5 takes the pending review action while its corner hint is visible.
QUEUED_REVIEW_OPEN_KEYCODE = ecodes.KEY_F5

# F6 opens ACC's transfer picker for the currently focused managed agent
# terminal — the old §+9. The focus probe and terminal launch run on a
# background worker, so ordinary digit typing is untouched.
FOCUSED_TRANSFER_KEYCODE = ecodes.KEY_F6

# F7 opens the STOPPED Codex batch destination picker without relying on the
# currently focused window — the old §+Ä.
STOPPED_BATCH_TRANSFER_KEYCODE = ecodes.KEY_F7

# F8 opens the user-prompt history of the focused ACC console — the old §+H.
FOCUSED_PROMPT_HISTORY_KEYCODE = ecodes.KEY_F8

# F9 opens the Codex account picker for the focused console with live rate
# limits — the old §+¨ / §+å chord. Bare ¨/å still type normally; only F9
# opens the picker.
FOCUSED_CODEX_INSTANCE_KEYCODE = ecodes.KEY_F9

# F10 binds the focused terminal's directory to a phrase — the old §+Page Up.
BIND_DIRECTORY_KEYCODE = ecodes.KEY_F10

# Window-scoped actions on the in-progress note linked to the *focused kitty
# console*, mapped to the action names in
# ``code_review.controller.WINDOW_NOTE_ACTION_SPECS``. They are plain strings
# here so this leaf keymap module stays import-free of the review controller.
# F11 archives and F12 deletes as bare function keys; Home stays §-scoped (see
# SECTION_WINDOW_NOTE_ACTION_KEYCODES) because §+Home's primary action is
# opening the paginated browse list above. Each key only acts when the focused
# window resolves to an in-progress note; otherwise it falls through to its
# normal handling.
WINDOW_NOTE_ACTION_KEYCODES: dict[int, str] = {
    ecodes.KEY_F11: "archive",
    ecodes.KEY_F12: "delete",
    ecodes.KEY_HOME: "todo",
}
# The subset of WINDOW_NOTE_ACTION_KEYCODES that still fires directly after
# the § prefix; the F11/F12 entries are dispatched as bare function keys.
SECTION_WINDOW_NOTE_ACTION_KEYCODES = frozenset({ecodes.KEY_HOME})

def console_function_key_action(keycode: int) -> str | None:
    """Return the console action bound to a bare function key, if any.

    Resolved from the current constants on every call so rebinding a constant
    (tests, configuration) moves its dispatch too. The "archive"/"delete"
    values are the WINDOW_NOTE_ACTION_KEYCODES action names resolved by the
    review controller.

    Parameters: keycode - evdev keycode of the pressed key.
    Returns: the action name for a console function key, else ``None``.

    No print here: the event router calls this on the evdev input thread,
    where a blocking stdout write would freeze desktop input.
    """
    action = {
        CODE_QUESTION_KEYCODE: "code_question",
        FOCUSED_REVIEW_KEYCODE: "review_title",
        FOCUSED_PROMPT_COPY_KEYCODE: "prompt_copy",
        FOCUSED_TRANSFER_KEYCODE: "transfer",
        STOPPED_BATCH_TRANSFER_KEYCODE: "stopped_batch_transfer",
        FOCUSED_PROMPT_HISTORY_KEYCODE: "prompt_history",
        FOCUSED_CODEX_INSTANCE_KEYCODE: "codex_instance",
        BIND_DIRECTORY_KEYCODE: "bind_directory",
        ecodes.KEY_F11: "archive",
        ecodes.KEY_F12: "delete",
    }.get(keycode)
    return action

# Inside the F8 prompt-history popup, Ctrl+arrows jump message blocks (finish
# header + reply together). Plain arrows scroll individual rows.
# Both arrows are unshifted on Nordic keyboards; repeats keep navigating.
PROMPT_HISTORY_ARROW_DIRECTIONS = {ecodes.KEY_UP: -1, ecodes.KEY_DOWN: 1}

# F3 toggles adjacent code merging only while the F8 history popup is open. It
# is unshifted on Nordic keyboards; normal notes mode keeps its recurring tab.
PROMPT_HISTORY_MERGE_KEYCODE = ecodes.KEY_F3

# The key immediately right of å on Nordic ISO (¨ / KEY_RIGHTBRACE), used
# inside the notes overlay: it sets/clears the selected note's Codex account
# override and the project submenu's default. Unshifted on Nordic ISO; never
# bind US ``]`` here — that key is AltGr-only on this layout. Bare ¨ is
# deliberately not a global binding: it is forwarded normally and never opens
# an overlay; the focused-console picker entry point is F9 above.
PROJECT_CODEX_INSTANCE_KEYCODE = ecodes.KEY_RIGHTBRACE
CODEX_INSTANCE_KEYCODE = ecodes.KEY_RIGHTBRACE
# While the Codex picker is open for a selected note, number-row 1-9 applies
# that live registry id immediately and 0 clears the note override. Keeping the
# whole table here preserves this module as the single source of hotkey truth.
CODEX_INSTANCE_OVERRIDE_DIGITS: dict[int, int | None] = {
    ecodes.KEY_1: 1,
    ecodes.KEY_2: 2,
    ecodes.KEY_3: 3,
    ecodes.KEY_4: 4,
    ecodes.KEY_5: 5,
    ecodes.KEY_6: 6,
    ecodes.KEY_7: 7,
    ecodes.KEY_8: 8,
    ecodes.KEY_9: 9,
    ecodes.KEY_0: None,
}

# Ctrl+Shift+number assigns a project CX default (or an untagged note override).
# Ctrl+digits tags projects, Alt+digits tags notes, Ctrl+Super+digits applies presets,
# and Ctrl+Alt+digits places monitors. Ctrl+Shift is free and Nordic-safe.
CODEX_INSTANCE_QUICK_DIGITS = CODEX_INSTANCE_OVERRIDE_DIGITS

# ---------------------------------------------------------------------------
# Unmodified browse actions
# ---------------------------------------------------------------------------

# Shift+C arms a confirmation before copying the selected note as a
# Cursor-ready /goal prompt. Plain C remains the calendar opener.
PROMPT_COPY_KEYCODE = ecodes.KEY_C

# Unmodified key that marks the selected todo task done (no Ctrl/Alt/Shift).
TODO_DONE_KEYCODE = ecodes.KEY_F
# Dedicated key that opens the categorized hotkey help sheet over any notes
# menu/submenu that is not a free-text typing field. F1 is the universal help
# key, is unused elsewhere in notes mode, and is reachable without modifiers on
# every layout. Closing restores the origin menu.
HELP_KEYCODE = ecodes.KEY_F1
# Ctrl + this key opens the incremental search box on the F1 help sheet, so the
# catalog can be filtered by key or wording instead of read page by page. It
# mirrors the browse list's Ctrl+F search box, which uses the same key.
HELP_SEARCH_KEYCODE = ecodes.KEY_F
# F2 edits an In Progress AI summary inline; other notes retain text editing.
NOTE_EDIT_KEYCODE = ecodes.KEY_F2
# Dedicated key that opens the recurring tab: every weekly repeating event plus
# the instances they produce in the shown week. F3 sits next to F2 and is unused
# elsewhere in notes mode, so the weekday rules stay reachable without modifiers.
RECURRING_TAB_KEYCODE = ecodes.KEY_F3
# F4 opens the shared centered date/time editor for the selected note or the
# current compose draft. E/T/Y still open the same popup for their specific
# metadata, while F4 is the reusable "edit this date" opener. F4 is free on
# the browse list (F3 stays the recurring tab) and is unshifted on Nordic ISO.
DATE_EDITOR_POPUP_KEYCODE = ecodes.KEY_F4
# ``p`` inside that popup opens the natural-language date prompt ("next
# tuesday 15-17"). Unshifted p is free in every popup kind: the event editor
# spends 1-7 on weekdays and m/y on monthly/yearly, and the duration kinds use
# digits only.
DATE_PHRASE_PROMPT_KEYCODE = ecodes.KEY_P
# Compatibility aliases for callers that imported the old inline-help name.
# Inline editors no longer need a modifier-heavy help panel, but keeping the
# aliases avoids breaking older integrations while they migrate.
EVENT_EDIT_HELP_KEYCODE = DATE_EDITOR_POPUP_KEYCODE
INLINE_EDIT_HELP_KEYCODE = DATE_EDITOR_POPUP_KEYCODE
# Dedicated Goal-refinement key. F8 is deliberately disjoint from R, whose
# unmodified form schedules a note for its coding agent's rate-limit reset.
GOAL_REFINEMENT_KEYCODE = ecodes.KEY_F8
# Dedicated key that shows the selected note's pre-refinement text in a centered
# popup and offers to restore it. F9 sits next to F8 because it undoes exactly
# what F8 rewrote, and it works on notes in any phase, including used history.
ORIGINAL_RESTORE_KEYCODE = ecodes.KEY_F9
# Dedicated key that opens the last-edited view: every note in the store
# (todo, in progress, scheduled, blocked, archive and done) listed in edit
# recency order, newest first. F10 continues the F8/F9 run of note-history
# keys and stays clear of the letter hotkeys, which are all in use.
LAST_EDITED_KEYCODE = ecodes.KEY_F10

# --- The Bench -------------------------------------------------------------
# "The Bench" is the sidelined-but-still-in-play holding area for active tasks:
# a benched note keeps its collection, its session and all of its metadata, it
# is simply not shown (and never auto-launched) until it is called back in. It
# is deliberately NOT the archive — archived notes are out of the game, benched
# ones are waiting their turn.
#
# F6 benches / un-benches the selected active note; F7 reveals or re-hides the
# whole bench. They sit together after F4 (event-edit help) and stay clear of
# the F8/F9/F10 note-history run above.
BENCH_TOGGLE_KEYCODE = ecodes.KEY_F6
BENCH_REVEAL_KEYCODE = ecodes.KEY_F7

# --- Chronotype ------------------------------------------------------------
# A note's chronotype is the part of the day it suits (morning / midday /
# night), an energy-level preference rather than a schedule: it never
# times, notifies or moves a note. F5 cycles the selected note through the three
# bands and back to unset ("anytime"); it fills the gap before the F6/F7 bench
# pair and stays clear of the letter hotkeys, which are all in use.
CHRONOTYPE_KEYCODE = ecodes.KEY_F5
# F11 turns the bands into an ordering: the active list is re-sorted so the
# notes matching the current part of the day lead. It is the energy-level twin
# of the F10 last-edited sort and shares its mechanism, so it sits with the
# other sort key rather than next to F5.
CHRONOTYPE_SORT_KEYCODE = ecodes.KEY_F11
# F12 asks the API model to split the highlighted todo task. This unshifted
# function key is free beside F11 and works on Nordic ISO keyboards.
TASK_SPLIT_KEYCODE = ecodes.KEY_F12
# Ctrl+F12 opens a sequential review of every todo task. F12 itself keeps its
# single-task split action, so the two related actions share an unshifted base
# key available on Nordic ISO layouts.
BACKLOG_REVIEW_KEYCODE = ecodes.KEY_F12
# Plain R while the F12 review is open shows its revision-instructions popup.
# R is scoped to that modal screen, so browse-mode reset scheduling is unchanged.
TASK_SPLIT_REPROMPT_KEYCODE = ecodes.KEY_R

# Pinned top event-timeline window cycle: Q past, W next — adjacent unshifted
# letters on the top letter row (Nordic-safe, no Shift/AltGr). Plain W used to
# duplicate X's multiline expand; that expand stays on X only. Shift+W (worktree
# assign) and Ctrl+W (workspace filter) keep their modifiers and are not
# intercepted by the cycle handler. Each press steps the active side by 24h
# (or switches side and restarts at 24h).
TIMELINE_CYCLE_PAST_KEYCODE = ecodes.KEY_Q
TIMELINE_CYCLE_NEXT_KEYCODE = ecodes.KEY_W

# ---------------------------------------------------------------------------
# Modifier chords
# ---------------------------------------------------------------------------

# Shift+Enter on the browse list opens worktree-transfer continue mode: pick an
# existing project worktree with ↑/↓, type a free-text prompt, Tab toggles
# compact (in-progress only; not a letter so c/C still type into the prompt),
# Alt+K/L / Alt+I/O / Alt+,/. edit model/provider/effort like the browse list,
# and launch via ACC ``transfer``. Todo rows only assign the worktree. Editors
# keep Shift+Enter as newline (handled in edit modes, not here).
TRANSFER_CONTINUE_KEYCODE = ecodes.KEY_ENTER  # with Shift held in browse view
# Compact transcript toggle while the transfer overlay is open (in-progress).
TRANSFER_COMPACT_TOGGLE_KEYCODE = ecodes.KEY_TAB

# Esc dismisses a selected ACC completion alert before closing notes. Esc is
# unshifted on Nordic keyboards and is already the standard cancel key.
ACC_COMPLETION_DISMISS_KEYCODE = ecodes.KEY_ESC

# Ctrl+Shift+B binds the selected note to an ACC session. B is an unshifted
# Nordic letter; the modifiers preserve plain B for the Blocked action.
ACC_SESSION_BIND_KEYCODE = ecodes.KEY_B

# Ctrl+Shift+P immediately pushes visible primary projects' current branches.
# Plain P stays the project submenu; the Shift+Ctrl chord keeps that key free.
# Ctrl+Alt+P immediately pushes only verified-private repositories. Both run
# Git on workers, without a picker or confirmation, and exclude worktrees.
UNPUSHED_PUSH_KEYCODE = ecodes.KEY_P
# Ctrl+Shift+U opens the read-only unpushed repository overview. U is an
# unshifted Nordic letter; this chord does not replace Ctrl+U's agent presets.
UNPUSHED_OVERVIEW_KEYCODE = ecodes.KEY_U
# A for agent while browsing a file diff.
REVIEW_AGENT_KEYCODE = ecodes.KEY_A
# Skip the active walkthrough with Left Alt only, preserving Nordic AltGr.
# Adding Ctrl skips the whole batch, only in the taskbar's queued review.
REVIEW_SKIP_MODIFIERS = frozenset({ecodes.KEY_LEFTALT})
REVIEW_SKIP_KEYS = frozenset({ecodes.KEY_ENTER, ecodes.KEY_KPENTER})
# D for decline opens a file-specific confirmation.
REVIEW_DECLINE_KEYCODE = ecodes.KEY_D
# Ctrl+Super+J returns from the editor or agent.
REVIEW_RETURN_KEYCODE = ecodes.KEY_J
# Ctrl arrows follow the vertical order of the terminal's review worktrees.
REVIEW_WORKTREE_DIRECTIONS = {ecodes.KEY_UP: -1, ecodes.KEY_DOWN: 1}
# Ctrl+Right moves to the next checkout without checking the current file.
REVIEW_SKIP_WORKTREE_KEYCODE = ecodes.KEY_RIGHT

# Plain P in the review side menu pushes this session’s checkout.
REVIEW_PUSH_KEYCODE = ecodes.KEY_P
# Tab cycles commit subjects without moving the diff selection.
REVIEW_SUBJECT_KEYCODE = ecodes.KEY_TAB
# R opens the previous unreviewed delivery from the stack review.
# C explicitly closes when Enter defaults to the reviewed push.
REVIEW_CLOSE_KEYCODE = ecodes.KEY_C
# H opens the published history of the exact task from a clean F4 review.
# It is unshifted on Nordic layouts and free within review.
REVIEW_PUBLISHED_KEYCODE = ecodes.KEY_H

# Unmodified O on the browse list merges the repository's primary branch
# (the same "master"/main the In Progress ↓N behind-badge uses) into the
# highlighted in-progress note's worktree. Shift+O does that for every
# in-progress note that owns a checkout. O is the last free unshifted letter
# on the browse list (Alt+O stays the provider-cycle chord) and is reachable
# without Shift or AltGr on Nordic ISO. Git runs off the evdev thread; a
# conflicted merge opens the live-LLM-instance picker instead of succeeding.
WORKTREE_MERGE_KEYCODE = ecodes.KEY_O

# Unmodified G inside the projects menu (mode ``project``) opens the GitHub
# clone browser: list remotes for an owner (default ``mikaeltorni``), show
# local/linked status, multi-select with Space, and clone primary branches into
# ``~/projects``. G is free on the projects submenu (C is the commit log, R is
# the local repo picker) and is unshifted on Nordic layouts. Not bound in
# browse mode — only ``_handle_project`` consumes this constant.
CLONE_MENU_KEYCODE = ecodes.KEY_G

# Unmodified M inside the projects menu starts a project-definition merge:
# highlight the source, press M, pick a different destination with ↑/↓, confirm
# with Enter on the popup (Esc cancels). M is free on the projects submenu
# (browse-mode M is medium priority and does not apply here) and is unshifted
# on Nordic layouts. Parallel to Delete (project delete), not a replacement.
# Only ``_handle_project`` / merge-confirm handlers consume this constant.
MERGE_PROJECT_KEYCODE = ecodes.KEY_M

# Unmodified N inside the projects menu opens the linked repository rename
# editor; the Notes tag is unchanged. N is free there (browse N is the notification
# bell) and is directly reachable without Shift or AltGr on Nordic layouts.
# Only ``_handle_project`` consumes it; Git work runs on a background worker.
RENAME_PROJECT_KEYCODE = ecodes.KEY_N

# Unmodified T inside the projects menu opens the Trello board browser: pick a
# GNOME workspace to bind, then drill through organizations → boards. T is free
# on the projects submenu (browse-mode T is "top"/Ctrl+T and does not apply
# here) and is unshifted on Nordic layouts. Only ``_handle_project`` consumes
# this constant.
PROJECT_TRELLO_KEYCODE = ecodes.KEY_T

# Unmodified L inside the projects menu opens the GitHub star/fork activity
# log. L is free in this submenu (Ctrl+Alt+L remains workspace tiling) and is
# directly reachable on Nordic layouts. It is scoped to project mode, so the
# browse list's plain L priority binding remains unchanged.
PROJECT_ACTIVITY_LOG_KEYCODE = ecodes.KEY_L

# Unmodified V inside the projects menu toggles vibe mode for the selected
# project. Shift+V is the explicit override that also enables vibe mode on a
# verified PUBLIC repository: it writes the destination-pinned
# ``phraseautomation.autoPushPublic`` consent into the repo config before the
# flag is set. V is free in this submenu and unshifted on Nordic layouts.
# Only ``_handle_project`` consumes this constant.
PROJECT_VIBE_KEYCODE = ecodes.KEY_V

# Alt+Left opens the brain-dump capture editor: a multi-line scratch buffer
# where each line becomes its own note, tagged to a project by Qwen Flash on
# save. It deliberately mirrors Ctrl+Left (``enter_todo_quick_compose``), the
# other left-arrow opener, so the two capture paths sit on the same key with
# different modifiers: Ctrl+Left captures one line straight to In Progress,
# Alt+Left captures many lines for triage.
#
# Alt+Left is NOT globally free: it is the brain-dump opener. The date popup
# owns plain arrows, while text-entry guards still keep Alt+Left available for
# its unrelated editor chords. Do not promote this to an unguarded global
# binding.
BRAIN_DUMP_KEYCODE = ecodes.KEY_LEFT

# The *global* brain-dump chord: Alt+Shift+Left, reachable from the desktop with
# no § prefix and no overlay open (see
# ``EventRouter._maybe_open_global_brain_dump``).
#
# It adds Shift rather than reusing bare Alt+Left because Alt+Left is the
# universal "Back" chord in browsers, file managers, and document viewers.
# Swallowing it system-wide would break Back everywhere, so the unshifted form
# stays scoped to the notes overlay (``BRAIN_DUMP_KEYCODE`` above) where no
# other app can want it, and Alt+Shift+Left — unbound in GNOME and in every
# mainstream browser — becomes the one chord that works from anywhere. Alt+Shift
# +Left also still opens the dump *inside* the overlay, since the in-overlay
# gate ignores Shift, so the user only has to learn this one chord.
BRAIN_DUMP_GLOBAL_KEYCODE = ecodes.KEY_LEFT

# Alt+comma / Alt+period nudge the selected note's reasoning effort up/down the
# canonical ladder. The ladder is the same canonical levels accepted for a
# note's per-note agent configuration (see notes_store._AGENT_EFFORT_LEVELS);
# the keys step through it one rung at a time, clamping at the top rung (ultra)
# and clearing back to none at the bottom (low). These are kept out of
# ``PRIORITY_KEYS`` because the comma/dot keycodes are only meaningful under
# Alt, whereas the priority keys are unmodified.
REASONING_EFFORT_DOWN_KEYCODE = ecodes.KEY_COMMA   # Alt+, lowers effort
REASONING_EFFORT_UP_KEYCODE = ecodes.KEY_DOT       # Alt+. raises effort

# Alt+K / Alt+L fast-cycle the selected note's agent model across every model
# the browse metadata knows, regardless of provider; Alt+I / Alt+O jump whole
# providers. The concrete cycle list (``_MODEL_CYCLE``) is assembled in
# ``notes_mode`` just after ``_AGENT_MODELS``, because it is derived from that
# mapping. Reasoning effort is preserved across the change: if the new model's
# effort ladder does not include the stored effort, the closest enabled rung is
# selected (see ``NotesModeController._closest_effort_for_model``).
MODEL_CYCLE_BACK_KEYCODE = ecodes.KEY_K   # Alt+K steps to the previous model
MODEL_CYCLE_FWD_KEYCODE = ecodes.KEY_L    # Alt+L steps to the next model
MODEL_PROVIDER_BACK_KEYCODE = ecodes.KEY_I  # Alt+I skips to the previous provider
MODEL_PROVIDER_FWD_KEYCODE = ecodes.KEY_O   # Alt+O skips to the next provider
# Alt+Backspace clears the selected note's (or compose draft's) agent model and
# provider in one press, jumping straight to the cleared slot of ``_MODEL_CYCLE``
# instead of stepping a long catalog with Alt+K. Backspace is the universal
# remove/delete gesture and is unshifted on Nordic ISO layouts, and Alt groups it
# with the other Alt+ model keys (I/O/K/L/,/.). The Alt requirement is explicit
# at both call sites: plain Backspace closes the browse overlay and deletes a
# character while composing, so neither may be swallowed here.
MODEL_CLEAR_KEYCODE = ecodes.KEY_BACKSPACE  # Alt+Backspace clears model+provider

# Ctrl+X toggles the durable "cannot be done with one agent" mark on the
# selected note (browse) or the draft being written (compose). When set, any
# normal send-to-agent path first opens the danger-red confirmation popup.
# X is unshifted on Nordic ISO, free of other bare-Ctrl letter chords here,
# and sits away from the digit row — deliberately NOT Ctrl+O, which is too
# easy to confuse with Ctrl+0 (project slot 10; on this install that is the
# IRL project, so a mistype strips the IRL tag and the note vanishes under an
# IRL-oriented filter). Mnemonic: X / stop / "no single agent".
CANNOT_ONE_AGENT_KEYCODE = ecodes.KEY_X

# Ctrl+J toggles the pin on the note being written in compose mode. Plain J
# still types in the editor and pins the selected note only in browse mode;
# Ctrl+J is unshifted and distinct from the browse binding on Nordic ISO.
COMPOSE_PIN_KEYCODE = ecodes.KEY_J

# Left Ctrl+W filters the browse list to projects assigned to the current
# desktop workspace. W is already the workspace-filter key, and the modifier
# chord remains reachable on Nordic layouts without relying on punctuation.
WORKSPACE_FILTER_KEYCODE = ecodes.KEY_W
# Left Ctrl+Shift+W keeps the previous workspace-filter view, which also shows
# notes with no project at all. It deliberately shares W with the primary
# filter and differs only by the documented Shift modifier.
WORKSPACE_FILTER_INCLUDE_UNPROJECTED_KEYCODE = ecodes.KEY_W

# Ctrl+Alt+←/→ step the project tag one entry backwards/forwards instead of
# needing the exact Ctrl+digit slot. Scope follows the workspace filter: with
# either Ctrl+W view on the cycle only visits projects assigned to that
# workspace, otherwise it visits every project. Both directions wrap.
#
# Why Ctrl+Alt and not the bare Alt+←/→: bare Alt+← is
# ``BRAIN_DUMP_KEYCODE`` inside the overlay, and Ctrl+Alt remains free in the
# centered date popup. It also matches the
# existing Ctrl+Alt+Enter overlay chord. GNOME's Ctrl+Alt+←/→ workspace switch
# is not a conflict because the overlay holds an exclusive evdev grab and
# swallows the chord before the compositor ever sees it.
# Vertical arrows follow the direction of the project move in the P menu.
PROJECT_REORDER_DIRECTIONS = {ecodes.KEY_UP: -1, ecodes.KEY_DOWN: 1}

PROJECT_CYCLE_PREV_KEYCODE = ecodes.KEY_LEFT
PROJECT_CYCLE_NEXT_KEYCODE = ecodes.KEY_RIGHT

# ---------------------------------------------------------------------------
# Priority and tile tables
# ---------------------------------------------------------------------------

# Priority hotkeys active while browsing the active list. Kept in one mapping so
# the bindings can be rebound in a single place at any time.
PRIORITY_KEYS = {
    ecodes.KEY_H: "high",
    ecodes.KEY_M: "medium",
    ecodes.KEY_L: "low",
}

# Window tiling edge picked for a project's workspace placement.
_TILE_MODE_KEYS = {
    ecodes.KEY_R: "right",
    ecodes.KEY_L: "left",
    ecodes.KEY_T: "top",
    ecodes.KEY_B: "bottom",
}

# ---------------------------------------------------------------------------
# Numeric slot banks
# ---------------------------------------------------------------------------

# Numpad keys mapped to daily-box slots, so pressing the numpad digit next to a
# task marks it done. These are the evdev keypad keycodes, which the interceptor
# receives regardless of NumLock, so marking works whether NumLock is on or off.
_DAILY_NUMPAD_SLOTS = {
    ecodes.KEY_KP1: 0,
    ecodes.KEY_KP2: 1,
    ecodes.KEY_KP3: 2,
    ecodes.KEY_KP4: 3,
    ecodes.KEY_KP5: 4,
    ecodes.KEY_KP6: 5,
    ecodes.KEY_KP7: 6,
    ecodes.KEY_KP8: 7,
    ecodes.KEY_KP9: 8,
    ecodes.KEY_KP0: 9,
}

# Number-row keys mapped to project list slots for quick assignment: p then 1
# assigns the first project, …, p then 0 assigns the tenth.
# With Right Ctrl in the project menu, the same unshifted Nordic keys set
# the highlighted project's workspace (1–9 and 0 for W10).
_PROJECT_DIGIT_SLOTS = {
    ecodes.KEY_1: 0,
    ecodes.KEY_2: 1,
    ecodes.KEY_3: 2,
    ecodes.KEY_4: 3,
    ecodes.KEY_5: 4,
    ecodes.KEY_6: 5,
    ecodes.KEY_7: 6,
    ecodes.KEY_8: 7,
    ecodes.KEY_9: 8,
    ecodes.KEY_0: 9,
}
# Tags reuse the same number-row quick-assign slots as projects, but the
# trigger is Alt (both view and compose) rather than plain digit keys.
_ALT_DIGIT_SLOTS = _PROJECT_DIGIT_SLOTS


def ctrl_super(ctrl, meta, shift, alt):
    """Match the exact modifier pair reserved for overlay shortcuts.
    Parameters: ctrl, meta, shift, alt - held modifier states.
    Returns: whether Ctrl and Super alone are held.

    Stay silent on the grabbed input thread.
    """
    return ctrl and meta and not shift and not alt


def preset_chord(code, ctrl, meta, shift, alt):
    """Identify a Notes preset shortcut before project or tag assignment.
    Parameters: code - physical key, ctrl, meta, shift, alt - held modifier states.
    Returns: whether this chord selects a preset.

    Stay silent on the grabbed input thread.
    """
    return code in _PROJECT_DIGIT_SLOTS and ctrl_super(ctrl, meta, shift, alt)


# Number-row keys mapped to monitor numbers for workspace placement.
_MONITOR_DIGIT_SLOTS = {
    ecodes.KEY_1: 1,
    ecodes.KEY_2: 2,
    ecodes.KEY_3: 3,
    ecodes.KEY_4: 4,
    ecodes.KEY_5: 5,
    ecodes.KEY_6: 6,
}

# Number of project/tag rows that fit one page of quick-assign slots (the ten
# number-row keys 1-9 then 0). Lists longer than this paginate: the project and
# tag selector submenus show one page at a time and the current page decides
# which ten entries the digit slots address. Projects cycle pages with
# Ctrl+←/→, tags with Alt+←/→.
# Browse/compose/text-edit also map Left Ctrl+digit → slots 1–10 and
# Right Ctrl+digit → slots 11–20 without opening the submenu (see
# :func:`project_quick_assign_slot`).
_SLOT_PAGE_SIZE = 10


def project_quick_assign_slot(
    digit_slot: int,
    *,
    left_ctrl_down: bool = False,
    right_ctrl_down: bool = False,
) -> int:
    """Map a number-row slot (0–9) to an absolute zero-based project index.

    Left Ctrl (or no Right Ctrl) uses bank 1–10 (indices 0–9). Right Ctrl alone
    uses bank 11–20 (indices 10–19). When both Ctrl keys are held, the Left
    bank wins so the mapping stays deterministic. Plain digit browse assignment
    (no Ctrl) also uses the Left bank.

    Args:
        digit_slot: Zero-based number-row slot (key ``1`` → 0, …, key ``0`` → 9).
        left_ctrl_down: Whether Left Ctrl is held for this key event.
        right_ctrl_down: Whether Right Ctrl is held for this key event.

    Returns:
        Absolute zero-based project list index (0–9 or 10–19).
    """
    if right_ctrl_down and not left_ctrl_down:
        return digit_slot + _SLOT_PAGE_SIZE
    return digit_slot


def _slot_page_count(total: int) -> int:
    """Return how many slot pages ``total`` entries need (never fewer than one).

    A second page only appears past ``_SLOT_PAGE_SIZE`` entries, so lists of ten
    or fewer stay single-page and never advertise a pager.

    Args:
        total: Number of entries in the project/tag list being paged.

    Returns:
        Page count, at least ``1``.
    """
    if total <= _SLOT_PAGE_SIZE:
        return 1
    return (total + _SLOT_PAGE_SIZE - 1) // _SLOT_PAGE_SIZE


def _slot_page_for_index(index: int) -> int:
    """Return the zero-based slot page that holds list position ``index``.

    Args:
        index: Zero-based list position; negatives clamp to the first page.

    Returns:
        Zero-based page number.
    """
    if index <= 0:
        return 0
    return index // _SLOT_PAGE_SIZE


def _clamp_slot_page(page: int, total: int) -> int:
    """Clamp ``page`` into the valid range for a list of ``total`` entries.

    Args:
        page: Requested zero-based page number.
        total: Number of entries in the list being paged.

    Returns:
        A page number within ``0 .. _slot_page_count(total) - 1``.
    """
    return max(0, min(page, _slot_page_count(total) - 1))


# ---------------------------------------------------------------------------
# Autorepeat policy
# ---------------------------------------------------------------------------

# Keys whose autorepeat is honoured in single-line editors (matches LineEditor).
_LINE_EDITOR_AUTOREPEAT_KEYS = frozenset(
    {
        ecodes.KEY_LEFT,
        ecodes.KEY_RIGHT,
        ecodes.KEY_HOME,
        ecodes.KEY_END,
        ecodes.KEY_BACKSPACE,
        ecodes.KEY_DELETE,
    }
)
# Readline-style Ctrl chords that may also autorepeat inside a line editor.
_LINE_EDITOR_CTRL_AUTOREPEAT_KEYS = frozenset(
    {
        ecodes.KEY_A,
        ecodes.KEY_E,
        ecodes.KEY_B,
        ecodes.KEY_F,
        ecodes.KEY_W,
        ecodes.KEY_U,
        ecodes.KEY_K,
        ecodes.KEY_D,
        ecodes.KEY_H,
    }
)

# Browse sub-views whose ↑/↓ handlers move a highlighted row (not text editors),
# so a mouse wheel step can stand in for an arrow key.
_WHEEL_NAVIGATION_MODES = frozenset(
    {
        "view",
        "deadline",
        "notify_before",
        "event",
        "calendar",
        "project",
        "filter",
        "project_repo",
        "clone_menu",
        "clone_favourites",
        "tag",
        "group",
        "group_members",
        "agent",
        "model_catalog",
        "merge_instance",
        "codex_instance",
        "unpushed_push",
    }
)

# Plain ↑/↓ browse navigation can discard queued repeats after key release.
BROWSE_ARROW_KEYCODES = frozenset({ecodes.KEY_UP, ecodes.KEY_DOWN})

# Modes where only plain ↑/↓ list navigation may autorepeat.
_AUTOREPEAT_VERTICAL_LIST_MODES = frozenset(
    {
        "view",
        "agent",
        "project",
        "tag",
        "group",
        "group_members",
        "filter",
        "project_filter",
        "tag_filter",
        "group_filter",
        "project_repo",
        "clone_menu",
        "clone_favourites",
        "worktree",
        "model_catalog",
        "merge_instance",
        "codex_instance",
        "unpushed_push",
    }
)
# Date/time popup modes own plain arrows for field selection and adjustment.
# Keep their autorepeat policy together so holding an arrow remains smooth in
# deadline/event/notify-before/schedule popups.
_AUTOREPEAT_TIME_EDITOR_MODES = frozenset(
    {"deadline", "notify_before", "event", "schedule"}
)


def _line_editor_autorepeat_allowed(code: int, ctrl_down: bool) -> bool:
    """Return whether an autorepeat may reach LineEditor navigation/deletion keys.

    Args:
        code: evdev keycode of the repeating key.
        ctrl_down: Whether a Ctrl modifier is held for this repeat.

    Returns:
        ``True`` when the repeat should be handled instead of dropped.
    """
    if code in _LINE_EDITOR_AUTOREPEAT_KEYS:
        return True
    return ctrl_down and code in _LINE_EDITOR_CTRL_AUTOREPEAT_KEYS
