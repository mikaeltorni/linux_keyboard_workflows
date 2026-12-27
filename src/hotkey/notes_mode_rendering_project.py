"""Connect native notes rendering to the controller and its Python callbacks."""
from __future__ import annotations

import sys
import threading

from ..lazy_facade import facade_loader
from ..native import review_module
from ..notes.notes_store import NoteEntry

_facade = facade_loader(__package__, "notes_mode_rendering")


def _impl_NotesRenderingMixin__render_images(self):
    """Render image controls and pass absolute attachment paths to GTK thumbnails.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    names = self._image_names()
    paths: list[str] = []
    for name in names:
        try:
            paths.append(str(self.image_manager.path_for(name)))
        except ValueError:
            continue
    body = review_module().image_body(self, _facade(), names)
    result = _facade().image_manager_payload(paths, body)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_text_for_mode(self, mode: str):
    """Return the main-overlay body for ``mode``.
    Parameters: self - notes controller; mode - overlay mode.
    Returns: formatted overlay text.
    """
    # F1 restores the picker on the input thread, where output must stay silent.
    if mode != "codex_instance":
        if not threading.current_thread().daemon:
            print(f"self=<private> mode={mode}", file=sys.stderr)
    result = review_module().render_text_for_mode(self, mode)
    if mode != "codex_instance":
        if not threading.current_thread().daemon:
            print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_help(self):
    """Return the current hotkey-help page sized to the primary monitor.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return _facade().render_help_page(
        self._help_page,
        self._help_row_budget(),
        self._help_search_query,
        self._help_search_active,
    )


def _impl_NotesRenderingMixin__render_calendar(self):
    """Return the month grid for the shown month with its dated notes.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return _facade()._render_calendar_screen(
        self.store, self._calendar_year, self._calendar_month
    )


def _impl_NotesRenderingMixin__render_recurring(self):
    """Return the recurring tab: repeat rules plus the shown week's agenda.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return _facade()._render_recurring_screen(self.store, self._recurring_week_offset)


def _impl_NotesRenderingMixin__render_retry_prompt(self):
    """Return the Ctrl+R retry popup: note, agent badge, context editor.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_retry_prompt(self)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_filter(self):
    """Return the unified browse-list filter menu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_filter(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_group_config(self):
    """Return the group name editor submenu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_group_config(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_group_menu(self):
    """Return the group management submenu.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_group_menu(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_dispatch_skills(self):
    """Return the dispatchable-skill picker overlay text.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().render_dispatch_skills(self, _facade())
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__render_codex_instance_picker(self):
    """Return the Codex login picker with live remaining percents.
    Parameters: self - notes controller.
    Returns: formatted overlay text.
    """
    from .notes_mode_codex_instance import format_codex_instance_row

    pending = getattr(self, "_codex_instance_picker", None) or {}
    result = review_module().account_picker(_facade(), pending, format_codex_instance_row)
    return result


def _impl_NotesRenderingMixin__project_commit_graph_budget(self, menu_lines: int):
    """Return how many activity graphs the submenu has room to draw.

    The notes overlay is top-anchored and does not scroll, so every row
    added below the project list pushes the key grid -- and eventually the
    list's own tail -- off the bottom of the monitor where it is simply
    lost. The graphs are therefore treated as an optional decoration that
    may only spend rows the fully-rendered menu has left over.
    Parameters: self - notes controller; menu_lines - number of menu rows.
    Returns: available graph slots.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> menu_lines={menu_lines}", file=sys.stderr)
    budget = review_module().graph_budget(self._max_visible_rows, menu_lines, _facade().COMMIT_GRID_LINES)
    self.log_verbose(
        "notes_mode.py:project_menu_commit_graph_budget",
        rows=self._max_visible_rows,
        menu_lines=menu_lines,
        budget=budget,
    )
    if not threading.current_thread().daemon:
        print(budget, file=sys.stderr)
    return budget


def _impl_NotesRenderingMixin__refresh_worktree_behind_scale(self):
    """Rebuild the In Progress behind-master counts and their color scale.

    Runs once per active-list paint, before any row is built, so every badge
    in one frame is normalized against the same maximum.

    Two deliberate choices:

    - The scale is taken over ``in_progress_entries``, i.e. exactly the rows
      the list is currently showing after filtering and benching. Benched
      rows therefore carry a number *and* count toward the red end while the
      bench is revealed (F7), and drop out of both the moment it is hidden
      again — the reddest badge is always the worst thing actually on
      screen, never a number scaled against a hidden row.
    - Counts are read with ``peek`` and only *scheduled* with ``prime``, so
      no Git ever runs on the hotkey thread; a cold list paints without
      badges and the cache's ``on_update`` repaints it as counts arrive.

    Parameters: self - Notes controller holding the loaded browse metadata.
    Returns: None.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    review_module().refresh_behind(self)
    if not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__published_title_checkout(self, entry: NoteEntry, project_path: str | None):
    """Return the worktree named by the note's stored ACC title.

    The title carries a directory *name*, not a path. Worktrees live in the
    shared ``.worktrees`` store, which sits beside the project's own
    checkout (and, failing a tagged project, beside the configured projects
    root), so both roots are tried and the first one that exists on disk
    wins. Resolutions are memoized for the process: a name resolves to the
    same directory every paint, and the miss for a truncated or pruned
    worktree is worth remembering too.
    Parameters: self - notes controller; entry - selected entry; project_path - optional project checkout.
    Returns: checkout path or None.
    """
    if not threading.current_thread().daemon:
        print("self=<private> entry=<private> project_path=<private>", file=sys.stderr)
    name = _facade().worktree_name_from_title(getattr(entry, "agent_task", None))
    if not name:
        if not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    roots = []
    if project_path:
        roots.append(_facade().os.path.dirname(_facade().os.path.abspath(_facade().os.path.expanduser(project_path))))
    roots.append(self.projects_root)
    cache = self._behind_worktree_path_cache
    key = (name, tuple(roots))
    if key in cache:
        if not threading.current_thread().daemon:
            print("result=<private rendering>", file=sys.stderr)
        return cache[key]
    resolved: str | None = None
    for root in roots:
        candidate = _facade().os.path.join(root, _facade()._SHARED_WORKTREES_DIRNAME, name)
        if _facade().os.path.isdir(candidate):
            resolved = candidate
            break
    cache[key] = resolved
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return resolved


