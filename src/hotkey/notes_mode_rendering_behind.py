"""Connect native notes rendering to the controller and its Python callbacks."""
from __future__ import annotations

import sys
import threading

from ..lazy_facade import facade_loader
from ..native import review_module
from ..notes.notes_store import NoteEntry, ProjectEntry
from .notes_mode_rendering_constants import _BROWSE_GIT_REPAINT_DELAY_SECONDS

_facade = facade_loader(__package__, "notes_mode_rendering")


def _impl_NotesRenderingMixin__paint_clone_rows_from_cache_if_any(self):
    """Fill ``_clone_rows`` from the disk cache for an instant first paint.

    Relative ages recompute from cached activity timestamps vs now, so the
    list is never frozen in time even without a network round-trip.
    Parameters: self - notes controller.
    Returns: whether stored rows were painted.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    owners = self._clone_owners_query or [self._clone_owner or _facade().CLONE_DEFAULT_OWNER]
    projects = self.store.read_projects()
    stored = _facade().read_stored_repos(owners)
    if stored is None or not stored[0]:
        if not threading.current_thread().daemon:
            print(False, file=sys.stderr)
        return False
    remotes, oldest_fetch = stored
    rows = _facade().build_clone_menu_rows(
        remotes,
        projects_root=self.projects_root,
        projects=projects,
    )
    self._clone_rows = rows
    self._clone_from_cache = True
    self._clone_cache_age_seconds = max(_facade().time.time() - oldest_fetch, 0.0)
    self._clamp_clone_cursor()
    self.log_entry(
        "notes_mode.py__clone_cache_paint",
        count=len(rows),
        cache_age=self._clone_cache_age_seconds,
    )
    if not threading.current_thread().daemon:
        print(True, file=sys.stderr)
    return True


def _impl_NotesRenderingMixin__project_commit_graph_payload(self, entry: ProjectEntry, *, indent: int, trace: bool=False):
    """Render one project's activity from ACC's shared snapshot.

    Parameters: self - Notes rendering controller; entry - selected project; indent - left padding in cells.
        trace - enable synchronous diagnostics.
    Returns: encoded project activity graph payload, or an empty string.
    """
    if trace:
        if not threading.current_thread().daemon:
            print(f"self=<private> entry=<private> indent={indent} trace={trace}", file=sys.stderr)
    result = review_module().activity_graph(self, _facade(), entry, indent)
    if trace:
        if not threading.current_thread().daemon:
            print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__join_project_menu(self, lines: list[str], graph_slots: list[tuple[int, str]]):
    """Build and remember the project menu including its visible graph.

    Parameters: self - notes controller; lines - rendered menu rows; graph_slots - graph insertion positions and payloads.
    Returns: the project menu text.
    """
    if not threading.current_thread().daemon:
        print("self=<private> lines=<private> graph_slots=<private>", file=sys.stderr)
    result = review_module().join_menu(self, lines, graph_slots)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__compose_project_catalog_lines(self):
    """Return the compose-view project catalog: one row per project + hotkey.

    The compose overlay has vertical room the notes list does not, so the
    projects the draft can be tagged with are shown outright instead of
    hiding behind Ctrl+P. Rows mirror the project submenu
    (:meth:`_render_project_menu`) — color square, hidden marker, name — and
    lead with the bare slot number (1-20). The modifier that picks a bank is
    named once in the hint line (``LCtrl+1-0`` for slots 1-10, ``RCtrl+11-20``
    for the second bank) rather than repeated on every row, and the project
    currently on the draft is marked with a check.
    Parameters: self - notes controller.
    Returns: project catalog lines.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().compose_catalog(self, _facade(), True)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__compose_model_catalog_lines(self):
    """Return the compose-view agent-preset catalog: one row per model + hotkey.

    The sibling of :meth:`_compose_project_catalog_lines` for the Ctrl+Super+digit
    agent presets, rendered with the same slot column so the two blocks read
    as one catalog. Row text matches the preset picker
    (:meth:`_render_agent_presets`) — harness · model · effort with fixed
    defaults resolved — and the preset already applied to the draft is
    checked, matching the toggle-off comparison in
    :meth:`_apply_compose_agent_preset_by_slot`.
    Parameters: self - Notes controller.
    Returns: header and one row per preset, or an empty list.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    result = review_module().compose_catalog(self, _facade(), False)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__behind_checkout_for_entry(self, entry: NoteEntry, project_paths: dict[str, str]):
    """Return the checkout whose lag this row reports, or ``None``.

    A note is tied to a checkout in four ways, tried strongest first:

    1. ``agent_worktree`` — the user pinned this note to a worktree
       (Shift+W) or launched its agent into one. An explicit assignment
       always wins.
    2. A live coding session launched from this note, which publishes the
       *exact* directory its agent is running in.
    3. The note's own ``agent_task`` title. ACC publishes
       ``"<task> - <project> - <worktree>"`` when it launches, and the store
       keeps that string, so this is a persisted note→worktree link that
       survives the agent exiting — the usual case for a parked task whose
       branch is quietly rotting. Agents launched at a project root publish
       ``no worktree`` and fall through.
    4. The note's tagged project. With none of the above, the honest
       subject is the checkout the project points at; when that is the main
       working tree its lag is zero and no badge is drawn, so this only
       ever lights up a project whose tagged path is itself a worktree.

    All four are string/dict reads off already-loaded data plus at most one
    ``isdir`` — no Git and no tmux on the hotkey thread.
    Parameters: self - notes controller; entry - selected entry; project_paths - project checkout paths.
    Returns: checkout path or None.
    """
    if not threading.current_thread().daemon:
        print("self=<private> entry=<private> project_paths=<private>", file=sys.stderr)
    result = review_module().behind_checkout(self, entry, project_paths)
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__on_browse_git_cache_update(self):
    """Schedule one coalesced repaint after Git decorations land.

    Invoked off the hotkey thread by the per-project Git caches (unpushed,
    worktrees, merged, commit age, diff stat) and the In Progress
    behind-master cache only when a refresh actually changed a value.
    The callback itself never renders: several caches can complete at once,
    and concurrent full-list renders would starve the grabbed evdev loop.
    One timer collects the burst and repaints the latest state once.

    Parameters: self - the notes controller.
    Returns: None.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    if review_module().repaint_target(self) is None:
        if not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return
    timer: _facade().threading.Timer | None = None
    with self._browse_git_repaint_lock:
        self._browse_git_repaint_pending += 1
        self._browse_git_repaint_last_update_at = _facade().time.monotonic()
        if (
            self._browse_git_repaint_timer is None
            and not self._browse_git_repaint_rendering
        ):
            timer = self._new_browse_git_repaint_timer()
            self._browse_git_repaint_timer = timer
    if timer is not None:
        timer.start()
        self.log_verbose(
            "notes_mode.py:browse_git_cache_repaint_scheduled",
            delay=round(_facade()._BROWSE_GIT_REPAINT_DELAY_SECONDS, 4),
        )
    if not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__new_browse_git_repaint_timer(self, delay: float=_BROWSE_GIT_REPAINT_DELAY_SECONDS):
    """Return a daemon timer that flushes after ``delay`` quiet seconds.
    Parameters: self - notes controller; delay - quiet seconds.
    Returns: a daemon timer.
    """
    if not threading.current_thread().daemon:
        print(f"self=<private> delay={delay}", file=sys.stderr)
    timer = _facade().threading.Timer(
        max(delay, 0.0),
        self._flush_browse_git_cache_repaint,
    )
    timer.daemon = True
    if not threading.current_thread().daemon:
        print(timer, file=sys.stderr)
    return timer


def _impl_NotesRenderingMixin__flush_browse_git_cache_repaint(self):
    """Render one frame for all cache changes collected by the timer.

    Parameters: self - the notes controller.
    Returns: None.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    timer: _facade().threading.Timer | None = None
    with self._browse_git_repaint_lock:
        self._browse_git_repaint_timer = None
        quiet_for = _facade().time.monotonic() - self._browse_git_repaint_last_update_at
        remaining = _facade()._BROWSE_GIT_REPAINT_DELAY_SECONDS - quiet_for
        if remaining > 0:
            timer = self._new_browse_git_repaint_timer(remaining)
            self._browse_git_repaint_timer = timer
        else:
            self._browse_git_repaint_rendering = True
            pending = self._browse_git_repaint_pending
            self._browse_git_repaint_pending = 0
            generation = self._browse_git_repaint_generation
    if timer is not None:
        timer.start()
        if not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return
    try:
        target = review_module().repaint_target(self)
        rendered = None
        if target == "project":
            rendered = self._render_project_menu()
        elif target == "browse":
            rendered = self._render_view()
        # A reset or screen switch during rendering invalidates the frame.
        if (
            rendered is not None
            and generation == self._browse_git_repaint_generation
            and target == review_module().repaint_target(self)
        ):
            self.overlay.update(rendered)
            self.log_entry(
                "notes_mode.py:browse_git_cache_refresh",
                mode=self.mode,
                coalesced_updates=pending,
            )
    except Exception as error:  # pragma: no cover - defensive UI boundary
        self.logger.warn(
            "notes_mode.py:browse_git_cache_refresh_failed",
            error=str(error),
        )
    finally:
        timer: _facade().threading.Timer | None = None
        with self._browse_git_repaint_lock:
            self._browse_git_repaint_rendering = False
            if (
                self._browse_git_repaint_pending
                and self._browse_git_repaint_timer is None
                and review_module().repaint_target(self) is not None
            ):
                timer = self._new_browse_git_repaint_timer()
                self._browse_git_repaint_timer = timer
        if timer is not None:
            timer.start()
    if not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__cancel_browse_git_repaint(self):
    """Cancel queued cache repaint work when the browse session closes.
    Parameters: self - notes controller.
    Returns: None.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    with self._browse_git_repaint_lock:
        timer = self._browse_git_repaint_timer
        self._browse_git_repaint_timer = None
        self._browse_git_repaint_pending = 0
        self._browse_git_repaint_generation += 1
        self._browse_git_repaint_last_update_at = 0.0
    if timer is not None:
        timer.cancel()
    if not threading.current_thread().daemon:
        print(None, file=sys.stderr)


def _impl_NotesRenderingMixin__notes_auto_push_disabled(self):
    """Read cached effective sync state and start an asynchronous settings watcher.

    Parameters: self - notes controller.
    Returns: True when Git-backed notes have automatic pushing disabled.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    sync = getattr(self.store, "sync", None)
    config = getattr(sync, "config", None)
    if getattr(config, "mode", None) != "git":
        if not threading.current_thread().daemon:
            print(False, file=sys.stderr)
        return False
    start = False
    with self._browse_git_repaint_lock:
        disabled = getattr(self, "_notes_auto_push_disabled_cached", not config.auto_push)
        if self.active and not getattr(self, "_notes_auto_push_refresh_running", False):
            self._notes_auto_push_refresh_running = True
            start = True
    if start:
        worker = _facade().threading.Thread(
            target=self._watch_notes_auto_push,
            args=(sync,), name="notes-auto-push-status", daemon=True,
        )
        worker.start()
    if not threading.current_thread().daemon:
        print(disabled, file=sys.stderr)
    return disabled


def _impl_NotesRenderingMixin__commit_graph_payload_line(self, *, trace=False):
    """Render the ACC-owned workspace activity payload.

    Parameters: self - Notes rendering controller.
        trace - enable synchronous diagnostics.
    Returns: encoded activity graph payload, or an empty string.
    """
    if trace:
        if not threading.current_thread().daemon:
            print(f"self=<private> trace={trace}", file=sys.stderr)
    result = review_module().activity_graph(self, _facade(), None, 0)
    if trace:
        if not threading.current_thread().daemon:
            print("result=<private rendering>", file=sys.stderr)
    return result


def _impl_NotesRenderingMixin__notes_git_repository_path(self):
    """Return the separately configured notes repository in Git mode.

    Local-file notes have no Git history to add. Reading the already-loaded
    store/sync configuration avoids inspecting or mutating the notes file.
    Parameters: self - notes controller.
    Returns: checkout path or None.
    """
    if not threading.current_thread().daemon:
        print("self=<private>", file=sys.stderr)
    sync = getattr(getattr(self, "store", None), "sync", None)
    config = getattr(sync, "config", None)
    if getattr(config, "mode", None) != "git":
        if not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    repo_dir = getattr(config, "repo_dir", None)
    if repo_dir is None or not str(repo_dir).strip():
        if not threading.current_thread().daemon:
            print(None, file=sys.stderr)
        return None
    if not threading.current_thread().daemon:
        print("result=<private rendering>", file=sys.stderr)
    return _facade().Path(repo_dir)


