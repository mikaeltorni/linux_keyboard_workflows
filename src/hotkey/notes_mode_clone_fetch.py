"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/hotkey/notes_mode_clone.py (SRP split): fetch.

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


def _impl_NotesCloneMixin__publish_clone_progress(self, generation: int, progress: CloneFetchProgress):
    """Store live progress and repaint when still on the clone menu.

    Called from the list worker (off the hotkey thread), matching the
    visibility-cache ``on_update`` pattern for mid-fetch overlay updates.

    Args:
        generation: Fetch generation that produced this snapshot.
        progress: Progress payload from the pure list helpers.
    """
    with self._clone_lock:
        if generation != self._clone_list_generation:
            return
        self._clone_progress = progress
    if not self.active or self.mode != "clone_menu":
        return
    try:
        self.overlay.update(self._render_clone_menu())
    except Exception as error:  # pragma: no cover - defensive UI boundary
        self.logger.warn(
            "notes_mode.py:clone_progress_paint",
            error=str(error),
        )


def _impl_NotesCloneMixin__start_clone_list_fetch(self, owners: list[str] | None=None, *, force_refresh: bool=False):
    """Fetch remote repos + merge local/link status off the hotkey thread.

    Each call bumps :attr:`_clone_list_generation` so a slow older worker
    cannot overwrite a newer fetch's result (or leave ``_clone_pending``
    stuck after a discarded stale drain). Fresh cache hits skip network
    (still recompute ages); stale cache or ``force_refresh`` re-lists with
    a live progress bar.

    Args:
        owners: Owner logins to query; defaults to the active owner list.
        force_refresh: When True (R key), ignore cache and re-fetch.
    """
    query = list(owners) if owners is not None else list(self._clone_owners_query)
    if not query:
        query = [self._clone_owner or _facade().CLONE_DEFAULT_OWNER]
    self._clone_owners_query = [_facade().normalize_owner(o) for o in query]
    self._clone_owner = self._clone_owners_query[0]
    self._clone_list_generation += 1
    generation = self._clone_list_generation
    self._clone_pending = True
    self._clone_message = ""
    self._clone_progress = _facade().CloneFetchProgress(
        phase="start",
        message="starting…" if force_refresh else "loading…",
        owner=self._clone_owner,
        percent=2,
    )
    if force_refresh:
        self._clone_from_cache = False
        self._clone_cache_age_seconds = None
    token = "|".join(self._clone_owners_query)
    projects_root = self.projects_root
    projects = self.store.read_projects()
    owners_snapshot = list(self._clone_owners_query)

    def _on_progress(progress: _facade().CloneFetchProgress) -> None:
        self._publish_clone_progress(generation, progress)

    def _run_list(
        panel_progress: _facade().Callable[[int, str], None] | None = None,
    ) -> None:
        """Fetch remotes, merge local status, publish for drain.

        Args:
            panel_progress: Optional bottom-right job-panel callback
                ``(percent, message)`` with a clear 0–100 percentage.
        """
        rows: list[_facade().CloneMenuRow] = []
        error_text = ""
        from_cache = False
        cache_age: float | None = None

        def _report(progress: _facade().CloneFetchProgress) -> None:
            _on_progress(progress)
            if panel_progress is not None:
                # Panel line already has kind/label; keep message short and
                # lead with the numeric percent via JobCoordinator.
                found_bit = (
                    f"{progress.found}/{progress.total}"
                    if progress.total > 0
                    else (str(progress.found) if progress.found else "…")
                )
                panel_progress(
                    int(progress.percent),
                    f"{found_bit} {progress.message}",
                )

        try:
            _report(
                _facade().CloneFetchProgress(
                    phase="start",
                    message=(
                        "refreshing from GitHub…"
                        if force_refresh
                        else "checking cache…"
                    ),
                    owner=owners_snapshot[0] if owners_snapshot else "",
                    percent=5,
                )
            )
            if len(owners_snapshot) == 1:
                remotes = _facade().list_owner_repos(
                    owners_snapshot[0],
                    on_progress=_report,
                    force_refresh=force_refresh,
                )
            else:
                remotes = _facade().list_owners_repos(
                    owners_snapshot,
                    on_progress=_report,
                    force_refresh=force_refresh,
                )
            with self._clone_lock:
                prog = self._clone_progress
            if prog is not None and prog.from_cache:
                from_cache = True
                cache_age = prog.cache_age_seconds
            _report(
                _facade().CloneFetchProgress(
                    phase="merge",
                    message=f"matching {len(remotes)} remotes to local/links…",
                    found=len(remotes),
                    total=len(remotes),
                    percent=92,
                    from_cache=from_cache,
                    cache_age_seconds=cache_age,
                )
            )
            rows = _facade().build_clone_menu_rows(
                remotes,
                projects_root=projects_root,
                projects=projects,
            )
            if not remotes:
                error_text = (
                    f"no remotes for {', '.join(owners_snapshot)} "
                    "(check gh auth / owner name)"
                )
            done_msg = (
                f"cached {len(rows)} repos"
                if from_cache
                else f"listed {len(rows)} repos"
            )
            if panel_progress is not None:
                panel_progress(100, done_msg)
        except Exception as error:  # pragma: no cover - defensive
            error_text = str(error)
            rows = []
            if panel_progress is not None:
                panel_progress(100, f"failed: {error_text[:80]}")
                raise
        with self._clone_lock:
            if generation != self._clone_list_generation:
                self.log_entry(
                    "notes_mode.py__clone_list_stale_drop",
                    generation=generation,
                    current=self._clone_list_generation,
                )
                return
            self._clone_list_result = (
                generation,
                token,
                rows,
                error_text,
                from_cache,
                cache_age,
            )

    label = ", ".join(owners_snapshot)[:48] or _facade().CLONE_DEFAULT_OWNER
    if self.job_coordinator is not None:
        def work(panel_progress) -> None:
            _run_list(panel_progress)

        self.job_coordinator.enqueue(
            kind=_facade().KIND_CLONE_LIST,
            label=label,
            work=work,
        )
    else:
        _facade().threading.Thread(
            target=lambda: _run_list(None),
            name="notes-clone-list",
            daemon=True,
        ).start()
    self.log_entry(
        "notes_mode.py__clone_list_fetch",
        owners=owners_snapshot,
        generation=generation,
        force_refresh=force_refresh,
        via_coordinator=self.job_coordinator is not None,
    )


def _impl_NotesCloneMixin__notify_clone_result(self, message: str):
    """Best-effort corner toast for clone outcomes.

    Args:
        message: Short status line (no secrets).
    """
    notifier = self.workflow_notifier
    if notifier is None or not hasattr(notifier, "present_corner_toast"):
        return
    try:
        notifier.present_corner_toast(f"⬇ {message}", corner="top-center")
    except Exception as error:  # pragma: no cover - defensive UI boundary
        self.logger.warn(
            "notes_mode.py:clone_notify", error=str(error)
        )


def _impl_NotesCloneMixin__start_clone_progress_run(self, to_clone: list[ClonePlanItem], *, skipped_count: int):
    """Open the dedicated clone progress window and stream git stages.

    Args:
        to_clone: Planned clones (action ``clone`` only).
        skipped_count: How many selected rows were already present.
    """
    total = len(to_clone)
    self._clone_run_items = list(to_clone)
    self._clone_run_index = 0
    self._clone_run_total = total
    self._clone_run_ok = 0
    self._clone_run_failed = []
    self._clone_setup_queue = []
    self._clone_run_stage = "Starting…"
    self._clone_run_detail = ""
    self._clone_run_stage_percent = 0
    self._clone_run_overall_percent = 0
    self._clone_run_repo_name = to_clone[0].name if to_clone else ""
    self._clone_job_pending = True
    self._clone_message = f"cloning {total} repo(s)…"
    self.mode = "clone_progress"
    self.overlay.set_color(_facade().CLONE_PROGRESS_OVERLAY_COLOR)
    self.overlay.update(self._render_clone_progress())
    self.log_entry(
        "notes_mode.py__clone_progress_start",
        count=total,
        skipped=skipped_count,
        via_coordinator=self.job_coordinator is not None,
    )
    label = to_clone[0].name if total == 1 else f"{total} repos"

    def _run_clones(
        panel_progress: _facade().Callable[[int, str], None] | None = None,
    ) -> None:
        ok_count = 0
        fail_names: list[str] = []
        setup_ok: list[_facade().ClonePlanItem] = []
        if panel_progress is not None:
            panel_progress(0, f"0/{total} starting…")
        for index, item in enumerate(to_clone):
            with self._clone_lock:
                self._clone_run_index = index
                self._clone_run_repo_name = item.name
                self._clone_run_stage = "Cloning…"
                self._clone_run_detail = item.full_name
                self._clone_run_stage_percent = 0
                self._clone_run_overall_percent = _facade().overall_clone_percent(
                    repo_index=index,
                    repo_count=total,
                    stage_percent=0,
                )
            self._request_clone_progress_paint()

            def _on_git(sample: _facade().GitCloneProgress) -> None:
                with self._clone_lock:
                    self._clone_run_stage = sample.stage
                    self._clone_run_detail = sample.detail
                    self._clone_run_stage_percent = sample.percent
                    self._clone_run_overall_percent = _facade().overall_clone_percent(
                        repo_index=index,
                        repo_count=total,
                        stage_percent=sample.percent,
                    )
                    overall = self._clone_run_overall_percent
                    stage = sample.stage
                    detail = sample.detail
                self._request_clone_progress_paint()
                if panel_progress is not None:
                    panel_progress(
                        overall,
                        f"{index + 1}/{total} {stage}"
                        + (f" {detail}" if detail else ""),
                    )

            ok, message = _facade().clone_repo_primary_branch(
                item, on_progress=_on_git
            )
            if ok:
                ok_count += 1
                if item.action == "clone":
                    setup_ok.append(item)
            else:
                fail_names.append(item.name)
            with self._clone_lock:
                self._clone_run_ok = ok_count
                self._clone_run_failed = list(fail_names)
                self._clone_run_stage_percent = 100
                self._clone_run_overall_percent = _facade().overall_clone_percent(
                    repo_index=index,
                    repo_count=total,
                    stage_percent=100,
                )
                if ok:
                    self._clone_run_stage = "Done"
                    self._clone_run_detail = message
                else:
                    self._clone_run_stage = "Failed"
                    self._clone_run_detail = message[:80]
            self._request_clone_progress_paint()
            if panel_progress is not None:
                panel_progress(
                    _facade().overall_clone_percent(
                        repo_index=index,
                        repo_count=total,
                        stage_percent=100,
                    ),
                    f"{index + 1}/{total} "
                    + ("ok" if ok else "failed")
                    + f" {item.name}",
                )
        parts = [f"cloned {ok_count}/{total}"]
        if skipped_count:
            parts.append(f"skipped {skipped_count} present")
        if fail_names:
            parts.append(f"failed: {', '.join(fail_names[:3])}")
        summary = "; ".join(parts)
        if panel_progress is not None:
            panel_progress(100, summary)
        with self._clone_lock:
            self._clone_job_result = (ok_count, skipped_count, summary)
            self._clone_setup_queue = list(setup_ok)

    if self.job_coordinator is not None:
        def work(panel_progress) -> None:
            _run_clones(panel_progress)

        self.job_coordinator.enqueue(
            kind=_facade().KIND_CLONE_REPOS,
            label=label,
            work=work,
        )
    else:
        _facade().threading.Thread(
            target=lambda: _run_clones(None),
            name="notes-clone-job",
            daemon=True,
        ).start()


def _impl_NotesCloneMixin__request_clone_progress_paint(self):
    """Repaint the clone progress window from a worker thread (best-effort)."""
    if not self.active or self.mode != "clone_progress":
        return
    try:
        self.overlay.update(self._render_clone_progress())
    except Exception as error:  # pragma: no cover - defensive UI boundary
        self.logger.warn(
            "notes_mode.py:clone_progress_paint",
            error=str(error),
        )


def _impl_NotesCloneMixin__handle_clone_progress(self, event: InputEvent):
    """Keys while the dedicated git clone progress window is open.

    The window is mostly watch-only; Esc aborts returning to the clone
    list (worker may still finish in the background).
    """
    code = event.code
    if code in (_facade().ecodes.KEY_ESC, _facade().ecodes.KEY_LEFT, _facade().ecodes.KEY_BACKSPACE):
        if self._clone_job_pending:
            self._clone_message = "clone still running in background…"
        return self._return_to_clone_menu_after_progress()
    return False, None, None


