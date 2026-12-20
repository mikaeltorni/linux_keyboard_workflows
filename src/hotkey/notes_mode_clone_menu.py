"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_clone.py (SRP split): menu.

The facade notes_mode_clone.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import random
import threading
from collections.abc import Callable
from evdev import InputEvent, ecodes
from ..notes.job_queue import KIND_CLONE_LIST, KIND_CLONE_REPOS
from ..notes.repo_clone_menu import (
    DEFAULT_OWNER as CLONE_DEFAULT_OWNER,
    CloneFetchProgress,
    CloneMenuRow,
    ClonePlanItem,
    GitCloneProgress,
    add_favourite_owner,
    build_clone_menu_rows,
    clone_repo_primary_branch,
    list_owner_repos,
    list_owners_repos,
    normalize_owner,
    overall_clone_percent,
    plan_clones,
    read_favourite_owners,
    read_last_owner,
    remove_favourite_owner,
    suggest_project_label,
    suggest_project_name,
    write_last_owner,
)
from .notes_mode_constants import (
    _CLONE_MENU_MIN_ROWS,
    CLONE_PROGRESS_OVERLAY_COLOR,
    NOTES_OVERLAY_COLOR,
    RouteDecision,
)

import importlib as _importlib


def _facade():
    """Return the facade module hotkey.notes_mode_clone (lazy import avoids a cycle).

    Parameters: none.
    Returns: the hotkey.notes_mode_clone module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'notes_mode_clone')


def _impl_NotesCloneMixin__enter_clone_menu(self):
    """Open the GitHub clone browser from the projects menu (P → G).

    Remembers the highlighted project so a local checkout can be linked
    with L the same way R tags a path. Fetches remotes for the last-used
    owner (default ``mikaeltorni``) on a worker thread.

    Returns:
        A route decision swallowing the trigger key.
    """
    link_id: str | None = None
    if self._projects:
        link_id = self._projects[self._project_cursor].id
    self._clone_link_project_id = link_id
    self._clone_owner = _facade().read_last_owner()
    self._clone_owners_query = [self._clone_owner]
    self._clone_rows = []
    self._clone_cursor = 0
    self._clone_marked = set()
    self._clone_show_on_disk = False
    self._clone_message = ""
    self._clone_pending = False
    self._clone_job_pending = False
    self._clone_progress = None
    self._clone_from_cache = False
    self._clone_cache_age_seconds = None
    self.mode = "clone_menu"
    self.log_entry(
        "notes_mode.py__enter_clone_menu",
        owner=self._clone_owner,
        link_project_id=link_id,
    )
    # Instant paint from disk cache when available so G never looks stuck.
    self._paint_clone_rows_from_cache_if_any()
    self._start_clone_list_fetch()
    self.overlay.update(self._render_clone_menu())
    return False, None, None


def _impl_NotesCloneMixin__clone_visible_rows(self):
    """Return the rows currently navigable in the clone browser.

    By default already-on-disk checkouts are hidden so the list is only
    what can still be cloned. When :attr:`_clone_show_on_disk` is True
    (toggle with D), every remote row is shown.

    Returns:
        Filtered view of :attr:`_clone_rows` (same order as the full list).
    """
    if self._clone_show_on_disk:
        return list(self._clone_rows)
    return [row for row in self._clone_rows if not row.is_local]


def _impl_NotesCloneMixin__clamp_clone_cursor(self):
    """Keep :attr:`_clone_cursor` inside the current visible row range."""
    visible = self._clone_visible_rows()
    if not visible:
        self._clone_cursor = 0
        return
    self._clone_cursor = max(0, min(self._clone_cursor, len(visible) - 1))


def _impl_NotesCloneMixin__drain_clone_menu(self):
    """Apply finished list-fetch or clone-job results on the hotkey thread."""
    with self._clone_lock:
        list_result = self._clone_list_result
        self._clone_list_result = None
        job_result = self._clone_job_result
        self._clone_job_result = None
        progress = self._clone_progress
    if list_result is not None:
        generation, token, rows, error_text, from_cache, cache_age = list_result
        expected = "|".join(self._clone_owners_query)
        # Accept only the current generation. A stale payload means a newer
        # fetch is (or was) in flight — do not apply rows, but do not leave
        # pending stuck either when this generation is still current and
        # merely the owners token drifted (defensive).
        if generation != self._clone_list_generation:
            self.log_entry(
                "notes_mode.py__clone_list_stale_drain",
                generation=generation,
                current=self._clone_list_generation,
            )
        elif token != expected:
            # Generation matches but owners token does not: clear pending so
            # R/reload is not permanently disabled, then re-fetch.
            self._clone_pending = False
            self._clone_progress = None
            self.log_entry(
                "notes_mode.py__clone_list_token_mismatch",
                token=token,
                expected=expected,
            )
        else:
            self._clone_pending = False
            self._clone_progress = None
            self._clone_rows = rows
            self._clone_from_cache = bool(from_cache)
            self._clone_cache_age_seconds = cache_age
            self._clamp_clone_cursor()
            self._clone_message = error_text
            # Drop marks for repos that disappeared from the list.
            live = {row.repo.full_name for row in rows}
            self._clone_marked = {m for m in self._clone_marked if m in live}
            self.log_entry(
                "notes_mode.py__clone_list_ready",
                count=len(rows),
                message=error_text or None,
                generation=generation,
                from_cache=from_cache,
            )
            if self.mode == "clone_menu":
                self.overlay.update(self._render_clone_menu())
    elif progress is not None and self._clone_pending and self.mode == "clone_menu":
        # Progress already painted from the worker; nothing else to do.
        pass
    if job_result is not None:
        cloned, skipped, summary = job_result
        self._clone_job_pending = False
        self._clone_message = summary
        self.log_entry(
            "notes_mode.py__clone_job_done",
            cloned=cloned,
            skipped=skipped,
            summary=summary,
        )
        self._notify_clone_result(summary)
        # After a dedicated progress run, offer project identifiers for
        # each successful clone (ACC-style short label + name).
        if self.mode == "clone_progress":
            queue = list(self._clone_setup_queue)
            self._clone_setup_queue = []
            if queue:
                self._enter_clone_setup(queue)
            else:
                self._return_to_clone_menu_after_progress()
        elif self.mode == "clone_menu":
            # Refresh list so new checkouts show as local.
            self._start_clone_list_fetch(force_refresh=False)
            self.overlay.update(self._render_clone_menu())


def _impl_NotesCloneMixin__handle_clone_menu(self, event: InputEvent, shift_down: set[int], ctrl_down: bool, caps_lock: bool):
    """Route keys inside the GitHub clone browser.

    ↑/↓ move, Space toggles multi-select (same ☑ pattern as notes), Enter
    clones marked rows (or the current row) on a worker (primary branch
    only), L links the current local checkout to the project that was
    highlighted when the menu opened, D toggles showing already-on-disk
    checkouts (hidden by default), O edits the owner, Ctrl+V pastes an
    owner from the clipboard, F opens favourite owners, R reloads, and
    ←/Esc return to the projects menu.
    """
    code = event.code
    rows = self._clone_visible_rows()
    if code == _facade().ecodes.KEY_UP and rows:
        last = len(rows) - 1
        self._clone_cursor = last if self._clone_cursor <= 0 else self._clone_cursor - 1
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and rows:
        last = len(rows) - 1
        self._clone_cursor = 0 if self._clone_cursor >= last else self._clone_cursor + 1
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_SPACE and rows:
        full = rows[self._clone_cursor].repo.full_name
        if full in self._clone_marked:
            self._clone_marked.discard(full)
        else:
            self._clone_marked.add(full)
        # Step down after toggle, matching note multi-select behaviour.
        last = len(rows) - 1
        if self._clone_cursor < last:
            self._clone_cursor += 1
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_D and not ctrl_down:
        # Toggle already-cloned rows (phrase_automation, ACC, …) on/off.
        self._clone_show_on_disk = not self._clone_show_on_disk
        self._clamp_clone_cursor()
        self.log_entry(
            "notes_mode.py__clone_toggle_on_disk",
            show_on_disk=self._clone_show_on_disk,
            visible=len(self._clone_visible_rows()),
            total=len(self._clone_rows),
        )
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_O and not ctrl_down:
        return self._enter_clone_owner_edit()
    if ctrl_down and code == _facade().ecodes.KEY_V:
        return self._paste_clone_owner_from_clipboard()
    if code == _facade().ecodes.KEY_F and not ctrl_down:
        return self._enter_clone_favourites()
    if code == _facade().ecodes.KEY_R and not self._clone_pending and not ctrl_down:
        # Force network re-list so activity timestamps refresh from GitHub.
        self._start_clone_list_fetch(force_refresh=True)
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if code == _facade().ecodes.KEY_L and rows and not ctrl_down:
        return self._link_clone_row_to_project(rows[self._clone_cursor])
    if (
        code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER)
        and not self._clone_job_pending
    ):
        return self._confirm_clone_selection()
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        return self._leave_clone_menu()
    return False, None, None


def _impl_NotesCloneMixin__confirm_clone_selection(self):
    """Clone Space-marked rows (or the current row) primary-branch only."""
    if self._clone_job_pending:
        return False, None, None
    rows = self._clone_visible_rows()
    if not rows:
        return False, None, None
    if self._clone_marked:
        # Only act on marks that are still visible (and thus selectable).
        visible_names = {r.repo.full_name for r in rows}
        selected = [
            r
            for r in self._clone_rows
            if r.repo.full_name in self._clone_marked
            and r.repo.full_name in visible_names
        ]
    else:
        selected = [rows[self._clone_cursor]]
    plan = _facade().plan_clones(selected, projects_root=self.projects_root)
    to_clone = [item for item in plan if item.action == "clone"]
    skipped = [item for item in plan if item.action == "skip"]
    if not to_clone:
        msg = (
            f"nothing to clone — {len(skipped)} already present"
            if skipped
            else "nothing to clone"
        )
        self._clone_message = msg
        self._notify_clone_result(msg)
        self.overlay.update(self._render_clone_menu())
        self.log_entry(
            "notes_mode.py__clone_all_skipped",
            skipped=len(skipped),
        )
        return False, None, None
    self._start_clone_progress_run(to_clone, skipped_count=len(skipped))
    return False, None, None


def _impl_NotesCloneMixin__enter_clone_favourites(self):
    """Open the favourite-owners submenu with Space multi-select to load."""
    self._clone_favourites = _facade().read_favourite_owners()
    # Ensure the current owner is easy to star if the list is empty.
    if self._clone_owner and self._clone_owner not in self._clone_favourites:
        # Show current owner as a virtual row only when favourites empty?
        pass
    self._clone_fav_cursor = 0
    self._clone_fav_marked = set()
    self.mode = "clone_favourites"
    self.log_entry(
        "notes_mode.py__enter_clone_favourites",
        count=len(self._clone_favourites),
    )
    self.overlay.update(self._render_clone_favourites())
    return False, None, None


def _impl_NotesCloneMixin__handle_clone_favourites(self, event: InputEvent):
    """Maintain favourite owners and multi-select which to load."""
    code = event.code
    favs = self._clone_favourites
    if code == _facade().ecodes.KEY_UP and favs:
        last = len(favs) - 1
        self._clone_fav_cursor = (
            last if self._clone_fav_cursor <= 0 else self._clone_fav_cursor - 1
        )
        self.overlay.update(self._render_clone_favourites())
        return False, None, None
    if code == _facade().ecodes.KEY_DOWN and favs:
        last = len(favs) - 1
        self._clone_fav_cursor = (
            0 if self._clone_fav_cursor >= last else self._clone_fav_cursor + 1
        )
        self.overlay.update(self._render_clone_favourites())
        return False, None, None
    if code == _facade().ecodes.KEY_SPACE and favs:
        name = favs[self._clone_fav_cursor]
        if name in self._clone_fav_marked:
            self._clone_fav_marked.discard(name)
        else:
            self._clone_fav_marked.add(name)
        last = len(favs) - 1
        if self._clone_fav_cursor < last:
            self._clone_fav_cursor += 1
        self.overlay.update(self._render_clone_favourites())
        return False, None, None
    if code == _facade().ecodes.KEY_A:
        # Star the current clone-menu owner.
        self._clone_favourites = _facade().add_favourite_owner(self._clone_owner)
        self.log_entry(
            "notes_mode.py__clone_fav_add",
            owner=self._clone_owner,
        )
        self.overlay.update(self._render_clone_favourites())
        return False, None, None
    if code == _facade().ecodes.KEY_DELETE and favs:
        removed = favs[self._clone_fav_cursor]
        self._clone_favourites = _facade().remove_favourite_owner(removed)
        self._clone_fav_marked.discard(removed)
        self._clone_fav_cursor = min(
            self._clone_fav_cursor, max(len(self._clone_favourites) - 1, 0)
        )
        self.log_entry("notes_mode.py__clone_fav_remove", owner=removed)
        self.overlay.update(self._render_clone_favourites())
        return False, None, None
    if code in (_facade().ecodes.KEY_RIGHT, _facade().ecodes.KEY_ENTER, _facade().ecodes.KEY_KPENTER):
        if self._clone_fav_marked:
            owners = [o for o in favs if o in self._clone_fav_marked]
        elif favs:
            owners = [favs[self._clone_fav_cursor]]
        else:
            owners = [self._clone_owner]
        self._clone_owners_query = owners
        self._clone_owner = owners[0]
        _facade().write_last_owner(self._clone_owner)
        self.mode = "clone_menu"
        self._clone_marked = set()
        self._clone_cursor = 0
        self.log_entry(
            "notes_mode.py__clone_fav_load",
            owners=owners,
        )
        self._start_clone_list_fetch(owners)
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    if code in (_facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_ESC, _facade().ecodes.KEY_BACKSPACE):
        self.mode = "clone_menu"
        self.overlay.update(self._render_clone_menu())
        return False, None, None
    return False, None, None


def _impl_NotesCloneMixin__leave_clone_menu(self):
    """Return from the clone browser to the projects menu."""
    self._clone_rows = []
    self._clone_marked = set()
    self._clone_pending = False
    self._clone_message = ""
    self._clone_progress = None
    self._clone_from_cache = False
    self._clone_cache_age_seconds = None
    self._projects = self.store.read_projects()
    self.mode = "project"
    self.log_entry("notes_mode.py__leave_clone_menu")
    self.overlay.update(self._render_project_menu())
    return False, None, None


def _impl_NotesCloneMixin__clone_menu_list_budget(self, head_lines: int, footer_lines: int):
    """Return how many repo rows the clone browser may draw on this monitor.

    Fills the overlay like the Alt+W breakdown: monitor row budget minus
    header/status chrome above the list and pager/message/hint below it.

    Args:
        head_lines: Lines already emitted above the repo list.
        footer_lines: Lines that will be appended after the list
            (pager, status message, hint).

    Returns:
        Row budget for the repo list, never below
        :data:`_CLONE_MENU_MIN_ROWS`.
    """
    chrome = head_lines + footer_lines
    budget = self._max_visible_rows - chrome
    return max(budget, _facade()._CLONE_MENU_MIN_ROWS)


def _impl_NotesCloneMixin__return_to_clone_menu_after_progress(self):
    """Leave progress/setup and refresh the clone list on disk status."""
    self._clone_setup_item = None
    self._clone_setup_queue = []
    self.mode = "clone_menu"
    self.overlay.set_color(_facade().NOTES_OVERLAY_COLOR)
    self._start_clone_list_fetch(force_refresh=False)
    self.overlay.update(self._render_clone_menu())
    return False, None, None


