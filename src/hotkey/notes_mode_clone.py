"""GitHub clone-browser screens for the notes overlay.

This module owns the P → G clone browser: owner entry and favourites, the
background repo-list fetch, the clone plan/progress run, and the setup screen
that links a freshly cloned repo to a project.

The methods live on :class:`NotesCloneMixin`, which
:class:`~src.hotkey.notes_mode.NotesModeController` inherits. They are written
against the controller's own attributes (``self.store``, ``self.overlay``,
``self.mode``, the ``_clone_*`` state fields) rather than standing alone, so
the mixin is not usable on its own -- it is a seam for readability and testing,
not an independent component.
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


class NotesCloneMixin:
    """Clone-browser screens mixed into :class:`NotesModeController`."""

    # -- P → G: GitHub clone browser ----------------------------------------

    def _enter_clone_menu(self) -> RouteDecision:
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
        self._clone_owner = read_last_owner()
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

    def _clone_visible_rows(self) -> list[CloneMenuRow]:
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

    def _clamp_clone_cursor(self) -> None:
        """Keep :attr:`_clone_cursor` inside the current visible row range."""
        visible = self._clone_visible_rows()
        if not visible:
            self._clone_cursor = 0
            return
        self._clone_cursor = max(0, min(self._clone_cursor, len(visible) - 1))


    def _publish_clone_progress(
        self, generation: int, progress: CloneFetchProgress
    ) -> None:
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

    def _start_clone_list_fetch(
        self,
        owners: list[str] | None = None,
        *,
        force_refresh: bool = False,
    ) -> None:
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
            query = [self._clone_owner or CLONE_DEFAULT_OWNER]
        self._clone_owners_query = [normalize_owner(o) for o in query]
        self._clone_owner = self._clone_owners_query[0]
        self._clone_list_generation += 1
        generation = self._clone_list_generation
        self._clone_pending = True
        self._clone_message = ""
        self._clone_progress = CloneFetchProgress(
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

        def _on_progress(progress: CloneFetchProgress) -> None:
            self._publish_clone_progress(generation, progress)

        def _run_list(
            panel_progress: Callable[[int, str], None] | None = None,
        ) -> None:
            """Fetch remotes, merge local status, publish for drain.

            Args:
                panel_progress: Optional bottom-right job-panel callback
                    ``(percent, message)`` with a clear 0–100 percentage.
            """
            rows: list[CloneMenuRow] = []
            error_text = ""
            from_cache = False
            cache_age: float | None = None

            def _report(progress: CloneFetchProgress) -> None:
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
                    CloneFetchProgress(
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
                    remotes = list_owner_repos(
                        owners_snapshot[0],
                        on_progress=_report,
                        force_refresh=force_refresh,
                    )
                else:
                    remotes = list_owners_repos(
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
                    CloneFetchProgress(
                        phase="merge",
                        message=f"matching {len(remotes)} remotes to local/links…",
                        found=len(remotes),
                        total=len(remotes),
                        percent=92,
                        from_cache=from_cache,
                        cache_age_seconds=cache_age,
                    )
                )
                rows = build_clone_menu_rows(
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

        label = ", ".join(owners_snapshot)[:48] or CLONE_DEFAULT_OWNER
        if self.job_coordinator is not None:
            def work(panel_progress) -> None:
                _run_list(panel_progress)

            self.job_coordinator.enqueue(
                kind=KIND_CLONE_LIST,
                label=label,
                work=work,
            )
        else:
            threading.Thread(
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

    def _drain_clone_menu(self) -> None:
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

    def _notify_clone_result(self, message: str) -> None:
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

    def _handle_clone_menu(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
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
        if code == ecodes.KEY_UP and rows:
            last = len(rows) - 1
            self._clone_cursor = last if self._clone_cursor <= 0 else self._clone_cursor - 1
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        if code == ecodes.KEY_DOWN and rows:
            last = len(rows) - 1
            self._clone_cursor = 0 if self._clone_cursor >= last else self._clone_cursor + 1
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        if code == ecodes.KEY_SPACE and rows:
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
        if code == ecodes.KEY_D and not ctrl_down:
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
        if code == ecodes.KEY_O and not ctrl_down:
            return self._enter_clone_owner_edit()
        if ctrl_down and code == ecodes.KEY_V:
            return self._paste_clone_owner_from_clipboard()
        if code == ecodes.KEY_F and not ctrl_down:
            return self._enter_clone_favourites()
        if code == ecodes.KEY_R and not self._clone_pending and not ctrl_down:
            # Force network re-list so activity timestamps refresh from GitHub.
            self._start_clone_list_fetch(force_refresh=True)
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        if code == ecodes.KEY_L and rows and not ctrl_down:
            return self._link_clone_row_to_project(rows[self._clone_cursor])
        if (
            code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER)
            and not self._clone_job_pending
        ):
            return self._confirm_clone_selection()
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            return self._leave_clone_menu()
        return False, None, None

    def _confirm_clone_selection(self) -> RouteDecision:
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
        plan = plan_clones(selected, projects_root=self.projects_root)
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

    def _start_clone_progress_run(
        self,
        to_clone: list[ClonePlanItem],
        *,
        skipped_count: int,
    ) -> None:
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
        self.overlay.set_color(CLONE_PROGRESS_OVERLAY_COLOR)
        self.overlay.update(self._render_clone_progress())
        self.log_entry(
            "notes_mode.py__clone_progress_start",
            count=total,
            skipped=skipped_count,
            via_coordinator=self.job_coordinator is not None,
        )
        label = to_clone[0].name if total == 1 else f"{total} repos"

        def _run_clones(
            panel_progress: Callable[[int, str], None] | None = None,
        ) -> None:
            ok_count = 0
            fail_names: list[str] = []
            setup_ok: list[ClonePlanItem] = []
            if panel_progress is not None:
                panel_progress(0, f"0/{total} starting…")
            for index, item in enumerate(to_clone):
                with self._clone_lock:
                    self._clone_run_index = index
                    self._clone_run_repo_name = item.name
                    self._clone_run_stage = "Cloning…"
                    self._clone_run_detail = item.full_name
                    self._clone_run_stage_percent = 0
                    self._clone_run_overall_percent = overall_clone_percent(
                        repo_index=index,
                        repo_count=total,
                        stage_percent=0,
                    )
                self._request_clone_progress_paint()

                def _on_git(sample: GitCloneProgress) -> None:
                    with self._clone_lock:
                        self._clone_run_stage = sample.stage
                        self._clone_run_detail = sample.detail
                        self._clone_run_stage_percent = sample.percent
                        self._clone_run_overall_percent = overall_clone_percent(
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

                ok, message = clone_repo_primary_branch(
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
                    self._clone_run_overall_percent = overall_clone_percent(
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
                        overall_clone_percent(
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
                kind=KIND_CLONE_REPOS,
                label=label,
                work=work,
            )
        else:
            threading.Thread(
                target=lambda: _run_clones(None),
                name="notes-clone-job",
                daemon=True,
            ).start()

    def _request_clone_progress_paint(self) -> None:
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

    def _link_clone_row_to_project(self, row: CloneMenuRow) -> RouteDecision:
        """Tag the menu's remembered project with this row's local checkout.

        Uses the same :meth:`NotesStore.set_project_path` path as the R repo
        picker so linking stays one mechanism.

        Args:
            row: Highlighted clone-menu row.

        Returns:
            A swallow decision; no-op when there is no local path or project.
        """
        project_id = self._clone_link_project_id
        path = row.local_path
        if not project_id:
            self._clone_message = "no project selected — open G from a project row"
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        if not path:
            self._clone_message = "not local yet — Enter clones primary branch first"
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        updated = self.store.set_project_path(project_id, path)
        if updated is None:
            self._clone_message = "could not link project"
        else:
            self._clone_message = f"linked {row.repo.name} → {updated.name}"
            self.log_entry(
                "notes_mode.py__clone_link",
                project_id=project_id,
                path=path,
                repo=row.repo.full_name,
            )
            # Refresh link markers without re-hitting the network.
            self._clone_rows = build_clone_menu_rows(
                [r.repo for r in self._clone_rows],
                projects_root=self.projects_root,
                projects=self.store.read_projects(),
            )
        self.overlay.update(self._render_clone_menu())
        return False, None, None

    def _enter_clone_owner_edit(self) -> RouteDecision:
        """Open the owner line editor (type or paste a GitHub login)."""
        self._clone_owner_editor.reset(self._clone_owner)
        self.mode = "clone_owner"
        self.log_entry(
            "notes_mode.py__enter_clone_owner",
            owner=self._clone_owner,
        )
        self.overlay.update(self._render_clone_owner())
        return False, None, None

    def _handle_clone_owner(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Edit the GitHub owner login and reload the remote list on Enter."""
        code = event.code
        if ctrl_down and code == ecodes.KEY_V:
            text = ""
            if self.clipboard_manager is not None:
                try:
                    text = self.clipboard_manager.read_text() or ""
                except Exception:
                    text = ""
            if text.strip():
                self._clone_owner_editor.insert(text.strip().splitlines()[0])
                self.overlay.update(self._render_clone_owner())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            owner = normalize_owner(self._clone_owner_editor.buffer)
            self._clone_owner = owner
            self._clone_owners_query = [owner]
            write_last_owner(owner)
            self.mode = "clone_menu"
            self._clone_marked = set()
            self._clone_cursor = 0
            self._start_clone_list_fetch([owner])
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        if code == ecodes.KEY_ESC:
            self.mode = "clone_menu"
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        if self._clone_owner_editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_clone_owner())
            return False, None, None
        char = self._resolve_char(code, shift_down, caps_lock)
        if char:
            self._clone_owner_editor.insert(char)
            self.overlay.update(self._render_clone_owner())
            return False, None, None
        return False, None, None

    def _paste_clone_owner_from_clipboard(self) -> RouteDecision:
        """Set the owner from the clipboard and reload remotes (Ctrl+V)."""
        text = ""
        if self.clipboard_manager is not None:
            try:
                text = self.clipboard_manager.read_text() or ""
            except Exception as error:
                self.logger.warn(
                    "notes_mode.py:clone_owner_clipboard", error=str(error)
                )
        if not text.strip():
            self._clone_message = "clipboard empty — copy an owner name first"
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        owner = normalize_owner(text.strip().splitlines()[0])
        self._clone_owner = owner
        self._clone_owners_query = [owner]
        write_last_owner(owner)
        self._clone_marked = set()
        self._clone_cursor = 0
        self.log_entry("notes_mode.py__clone_owner_paste", owner=owner)
        self._start_clone_list_fetch([owner])
        self.overlay.update(self._render_clone_menu())
        return False, None, None

    def _enter_clone_favourites(self) -> RouteDecision:
        """Open the favourite-owners submenu with Space multi-select to load."""
        self._clone_favourites = read_favourite_owners()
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

    def _handle_clone_favourites(self, event: InputEvent) -> RouteDecision:
        """Maintain favourite owners and multi-select which to load."""
        code = event.code
        favs = self._clone_favourites
        if code == ecodes.KEY_UP and favs:
            last = len(favs) - 1
            self._clone_fav_cursor = (
                last if self._clone_fav_cursor <= 0 else self._clone_fav_cursor - 1
            )
            self.overlay.update(self._render_clone_favourites())
            return False, None, None
        if code == ecodes.KEY_DOWN and favs:
            last = len(favs) - 1
            self._clone_fav_cursor = (
                0 if self._clone_fav_cursor >= last else self._clone_fav_cursor + 1
            )
            self.overlay.update(self._render_clone_favourites())
            return False, None, None
        if code == ecodes.KEY_SPACE and favs:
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
        if code == ecodes.KEY_A:
            # Star the current clone-menu owner.
            self._clone_favourites = add_favourite_owner(self._clone_owner)
            self.log_entry(
                "notes_mode.py__clone_fav_add",
                owner=self._clone_owner,
            )
            self.overlay.update(self._render_clone_favourites())
            return False, None, None
        if code == ecodes.KEY_DELETE and favs:
            removed = favs[self._clone_fav_cursor]
            self._clone_favourites = remove_favourite_owner(removed)
            self._clone_fav_marked.discard(removed)
            self._clone_fav_cursor = min(
                self._clone_fav_cursor, max(len(self._clone_favourites) - 1, 0)
            )
            self.log_entry("notes_mode.py__clone_fav_remove", owner=removed)
            self.overlay.update(self._render_clone_favourites())
            return False, None, None
        if code in (ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            if self._clone_fav_marked:
                owners = [o for o in favs if o in self._clone_fav_marked]
            elif favs:
                owners = [favs[self._clone_fav_cursor]]
            else:
                owners = [self._clone_owner]
            self._clone_owners_query = owners
            self._clone_owner = owners[0]
            write_last_owner(self._clone_owner)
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
        if code in (ecodes.KEY_LEFT, ecodes.KEY_ESC, ecodes.KEY_BACKSPACE):
            self.mode = "clone_menu"
            self.overlay.update(self._render_clone_menu())
            return False, None, None
        return False, None, None

    def _leave_clone_menu(self) -> RouteDecision:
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

    def _clone_menu_list_budget(self, head_lines: int, footer_lines: int) -> int:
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
        return max(budget, _CLONE_MENU_MIN_ROWS)



    def _handle_clone_progress(self, event: InputEvent) -> RouteDecision:
        """Keys while the dedicated git clone progress window is open.

        The window is mostly watch-only; Esc aborts returning to the clone
        list (worker may still finish in the background).
        """
        code = event.code
        if code in (ecodes.KEY_ESC, ecodes.KEY_LEFT, ecodes.KEY_BACKSPACE):
            if self._clone_job_pending:
                self._clone_message = "clone still running in background…"
            return self._return_to_clone_menu_after_progress()
        return False, None, None


    def _return_to_clone_menu_after_progress(self) -> RouteDecision:
        """Leave progress/setup and refresh the clone list on disk status."""
        self._clone_setup_item = None
        self._clone_setup_queue = []
        self.mode = "clone_menu"
        self.overlay.set_color(NOTES_OVERLAY_COLOR)
        self._start_clone_list_fetch(force_refresh=False)
        self.overlay.update(self._render_clone_menu())
        return False, None, None

    def _enter_clone_setup(self, queue: list[ClonePlanItem]) -> None:
        """Start assigning project name + short identifier for cloned repos.

        Args:
            queue: Successful clone plan items, first becomes the active form.
        """
        if not queue:
            self._return_to_clone_menu_after_progress()
            return
        item = queue[0]
        rest = queue[1:]
        self._clone_setup_queue = rest
        self._clone_setup_item = item
        self._clone_setup_name_editor.reset(suggest_project_name(item.name))
        self._clone_setup_label_editor.reset(suggest_project_label(item.name))
        self._clone_setup_field = 1  # focus identifier first (ACC / PA / …)
        self._clone_setup_color = [random.randint(40, 220) for _ in range(3)]
        self.mode = "clone_setup"
        self.overlay.set_color(CLONE_PROGRESS_OVERLAY_COLOR)
        self.log_entry(
            "notes_mode.py__enter_clone_setup",
            repo=item.full_name,
            remaining=len(rest),
            label=self._clone_setup_label_editor.buffer,
        )
        self.overlay.update(self._render_clone_setup())

    def _handle_clone_setup(
        self,
        event: InputEvent,
        shift_down: set[int],
        ctrl_down: bool,
        caps_lock: bool,
    ) -> RouteDecision:
        """Edit project name + short identifier after a successful clone."""
        code = event.code
        editor = (
            self._clone_setup_name_editor
            if self._clone_setup_field == 0
            else self._clone_setup_label_editor
        )
        if code in (ecodes.KEY_UP, ecodes.KEY_DOWN):
            self._clone_setup_field = 0 if code == ecodes.KEY_UP else 1
            self.overlay.update(self._render_clone_setup())
            return False, None, None
        if code == ecodes.KEY_TAB:
            self._clone_setup_field = 1 - self._clone_setup_field
            self.overlay.update(self._render_clone_setup())
            return False, None, None
        if code == ecodes.KEY_R and not ctrl_down:
            self._clone_setup_color = [random.randint(40, 220) for _ in range(3)]
            self.overlay.update(self._render_clone_setup())
            return False, None, None
        if code in (ecodes.KEY_ENTER, ecodes.KEY_KPENTER):
            return self._save_clone_setup_project()
        if code in (ecodes.KEY_ESC,):
            # Skip this repo's project; continue queue or leave.
            self.log_entry(
                "notes_mode.py__clone_setup_skip",
                repo=(
                    self._clone_setup_item.full_name
                    if self._clone_setup_item
                    else None
                ),
            )
            if self._clone_setup_queue:
                self._enter_clone_setup(self._clone_setup_queue)
            else:
                return self._return_to_clone_menu_after_progress()
            return False, None, None
        if editor.apply_editing_key(code, ctrl_down):
            self.overlay.update(self._render_clone_setup())
            return False, None, None
        char = self._resolve_char(code, shift_down, caps_lock)
        if char:
            editor.insert(char)
            self.overlay.update(self._render_clone_setup())
            return False, None, None
        return False, None, None

    def _save_clone_setup_project(self) -> RouteDecision:
        """Create a notes project with label + path for the active setup item."""
        item = self._clone_setup_item
        if item is None:
            return self._return_to_clone_menu_after_progress()
        name = self._clone_setup_name_editor.buffer.strip() or suggest_project_name(
            item.name
        )
        label = self._clone_setup_label_editor.buffer.strip() or suggest_project_label(
            item.name
        )
        color = (
            int(self._clone_setup_color[0]),
            int(self._clone_setup_color[1]),
            int(self._clone_setup_color[2]),
        )
        project = self.store.add_project(name, color, label=label)
        if project is None:
            self._clone_message = "could not create project (name blank or list full)"
            self.log_entry(
                "notes_mode.py__clone_setup_failed",
                repo=item.full_name,
                name=name,
            )
        else:
            self.store.set_project_path(project.id, item.target_path)
            self._clone_message = (
                f"project {label} — {name} → {item.name}"
            )
            self.log_entry(
                "notes_mode.py__clone_setup_saved",
                project_id=project.id,
                label=label,
                path=item.target_path,
            )
            self._notify_clone_result(f"project {label} linked to {item.name}")
        if self._clone_setup_queue:
            self._enter_clone_setup(self._clone_setup_queue)
        else:
            return self._return_to_clone_menu_after_progress()
        return False, None, None
