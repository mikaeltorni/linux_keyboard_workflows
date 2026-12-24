"""Periodically push private and explicitly authorized public vibe projects."""

from contextvars import ContextVar
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from types import SimpleNamespace

from ..service_console import show_message
from .acc_projects import project_rows
from .job_queue import KIND_REPO_PUSH
from .notes_store import _project_from_value
from .project_unpushed import build_local_branch_push_plan, parse_github_slug, push_unpushed_repos
from .default_review_queue import advance_review_push_queue
from .stack_review_policy import stack_review_projects, stack_review_required

POLL_SECONDS = 60.0
PUBLIC_PUSH_CONFIG = "phraseautomation.autoPushPublic"

# Short-lived cache of the network visibility probe per repository path so
# frequent project reads do not re-run ``gh`` every time. The local consent
# config is always read fresh; only slug + visibility are cached here.
REPO_TARGET_TTL_SECONDS = 60.0
_REPO_TARGET_CACHE: dict[str, tuple[float, str | None, str]] = {}
defer_public_vibe_checks = ContextVar("defer_public_vibe_checks", default=False)
_VIBE_CHECK_TTL_SECONDS = 5.0
_VIBE_CHECK_LOCK = threading.Lock()
_VIBE_CHECKS: dict[str, tuple[float, bool]] = {}
_VIBE_CHECKS_PENDING: set[str] = set()


def read_projects_safe(store):
    """Read the effective project catalog without migrating the notes document.

    Parameters: store - notes store containing the document path.
    Returns: effective project entries, or an empty list if unreadable.
    """
    print(f"store={object.__repr__(store)}")
    try:
        document = json.loads(Path(store.path).read_text(encoding="utf-8"))
        rows = document.get("projects", [])
        if not isinstance(rows, list):
            rows = []
        result = [_project_from_value(row) for row in project_rows(rows, source=str(store.path))]
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        result = []
    print(result)
    return result


def read_push_target(candidate, *, include_public_opt_in=False):
    """Read and normalize a single GitHub destination and its local opt-in.

    Parameters: candidate - branch and remote; include_public_opt_in - read repository-local public authorization.
    Returns: normalized destination slug, visibility, and approved public slug.
    """
    print(f"candidate={candidate}, include_public_opt_in={include_public_opt_in}")
    result = (None, "UNKNOWN", None)
    try:
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
        remote = subprocess.run(["git", "remote", "get-url", "--push", "--all", candidate.push_remote], cwd=candidate.repo_path, capture_output=True, text=True, check=False, timeout=10, env=env)
        urls = remote.stdout.splitlines() if remote.returncode == 0 else []
        slug = parse_github_slug(urls[0]) if len(urls) == 1 else None
        if slug:
            visibility = subprocess.run(["gh", "repo", "view", f"https://github.com/{slug}", "--json", "visibility", "--jq", ".visibility"], cwd=candidate.repo_path, capture_output=True, text=True, check=False, timeout=15, env=env)
            kind = visibility.stdout.strip().upper() if visibility.returncode == 0 else "UNKNOWN"
            approved = None
            if include_public_opt_in and kind == "PUBLIC":
                setting = subprocess.run(["git", "config", "--local", "--get", PUBLIC_PUSH_CONFIG], cwd=candidate.repo_path, capture_output=True, text=True, check=False, timeout=10, env=env)
                approved = setting.stdout.strip().casefold() if setting.returncode == 0 else None
            result = (slug.casefold(), kind, approved)
    except (OSError, subprocess.SubprocessError, TypeError):
        pass
    print(result)
    return result


def push_target_allowed(slug, visibility, approved_public_slug):
    """Accept a private destination or the explicitly approved public slug.

    Parameters: slug - normalized destination; visibility - verified GitHub visibility; approved_public_slug - repository-local consent or None.
    Returns: whether the destination is authorized for automatic publication.
    """
    print(f"slug={slug}, visibility={visibility}, approved_public_slug={approved_public_slug}")
    result = bool(slug) and (visibility == "PRIVATE" or (visibility == "PUBLIC" and approved_public_slug == slug))
    print(result)
    return result


def private_push_target(candidate):
    """Check the private-only policy without consulting public authorization.

    Parameters: candidate - planned branch and remote to check.
    Returns: whether its single destination is a verified private GitHub repository.
    """
    print(f"candidate={candidate}")
    arguments = read_push_target(candidate)
    result = push_target_allowed(*arguments)
    print(result)
    return result


def automatic_push_target(candidate):
    """Check live visibility and the exact repository-local public opt-in.

    Parameters: candidate - planned branch and remote to check.
    Returns: whether its destination currently permits automatic publication.
    """
    print(f"candidate={candidate}")
    arguments = read_push_target(candidate, include_public_opt_in=True)
    result = push_target_allowed(*arguments)
    print(result)
    return result


def read_repo_target(repo_path, *, ttl_seconds=REPO_TARGET_TTL_SECONDS):
    """Read a repository path's GitHub slug and live visibility, cached briefly.

    Parameters: repo_path - local Git checkout; ttl_seconds - cache lifetime for the network visibility probe.
    Returns: (normalized slug or None, uppercase visibility or "UNKNOWN") tuple.
    """
    print(f"repo_path={repo_path}, ttl_seconds={ttl_seconds}")
    key = str(Path(repo_path).expanduser().resolve(strict=False)) if repo_path else ""
    now = time.monotonic()
    cached = _REPO_TARGET_CACHE.get(key)
    if cached is not None and now - cached[0] < ttl_seconds:
        result = (cached[1], cached[2])
        print(result)
        return result
    slug, visibility, _approved = read_push_target(SimpleNamespace(repo_path=repo_path, push_remote="origin"))
    _REPO_TARGET_CACHE[key] = (now, slug, visibility)
    result = (slug, visibility)
    print(result)
    return result


def read_public_consent_slug(repo_path):
    """Read the repository-local public auto-push consent slug fresh on every call.

    Parameters: repo_path - local Git checkout.
    Returns: the casefolded consent slug, or None when the config is unset.
    """
    print(f"repo_path={repo_path}")
    result = None
    try:
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
        setting = subprocess.run(["git", "config", "--local", "--get", PUBLIC_PUSH_CONFIG], cwd=repo_path, capture_output=True, text=True, check=False, timeout=10, env=env)
        if setting.returncode == 0:
            result = setting.stdout.strip().casefold() or None
    except (OSError, subprocess.SubprocessError, TypeError):
        result = None
    print(result)
    return result


def public_vibe_blocked(repo_path):
    """Check whether a verified PUBLIC repository lacks the exact local consent slug.

    Parameters: repo_path - local Git checkout linked to a project tag.
    Returns: True when vibe mode must stay off unless explicitly overridden.
    """
    print(f"repo_path={repo_path}")
    slug, visibility = read_repo_target(repo_path)
    result = bool(slug) and visibility == "PUBLIC" and read_public_consent_slug(repo_path) != slug
    with _VIBE_CHECK_LOCK:
        _VIBE_CHECKS[os.fspath(repo_path)] = (time.monotonic(), result)
    print(result)
    return result


def cached_public_vibe_blocked(repo_path: str) -> bool:
    """Read the latest permission and refresh it without waiting for GitHub.

    Parameters: repo_path - checkout path stored with the project tag.
    Returns: whether vibe mode should be suppressed for a foreground Notes read.
    """
    print(f"repo_path={repo_path}")
    path = os.fspath(repo_path)
    with _VIBE_CHECK_LOCK:
        checked_at, blocked = _VIBE_CHECKS.get(path, (0.0, True))
        refresh = (
            time.monotonic() - checked_at >= _VIBE_CHECK_TTL_SECONDS
            and path not in _VIBE_CHECKS_PENDING
        )
        if refresh:
            _VIBE_CHECKS_PENDING.add(path)
    if refresh:
        threading.Thread(
            target=_refresh_vibe_permission, args=(path,),
            name="phrase-automation-vibe-permission", daemon=True,
        ).start()
    print(blocked)
    return blocked


def _refresh_vibe_permission(repo_path: str) -> None:
    """Refresh one foreground permission entry and allow later retries.

    Parameters: repo_path - checkout whose latest permission is requested.
    Returns: None.
    """
    print(f"repo_path={repo_path}")
    try:
        public_vibe_blocked(repo_path)
    finally:
        with _VIBE_CHECK_LOCK:
            _VIBE_CHECKS_PENDING.discard(repo_path)
    print(None)


def grant_public_vibe_consent(repo_path):
    """Write the destination-pinned public consent for an explicit vibe override.

    Parameters: repo_path - local Git checkout linked to a project tag.
    Returns: the consent slug written, or None when the repo is not a verified PUBLIC GitHub repo.
    """
    print(f"repo_path={repo_path}")
    slug, visibility = read_repo_target(repo_path)
    result = None
    if slug and visibility == "PUBLIC":
        try:
            env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
            setting = subprocess.run(["git", "config", "--local", PUBLIC_PUSH_CONFIG, slug], cwd=repo_path, capture_output=True, text=True, check=False, timeout=10, env=env)
            if setting.returncode == 0:
                result = slug
                with _VIBE_CHECK_LOCK:
                    _VIBE_CHECKS[os.fspath(repo_path)] = (time.monotonic(), False)
        except (OSError, subprocess.SubprocessError, TypeError):
            result = None
    print(result)
    return result


class VibeAutoPush:
    """Scan on a daemon thread and display pushes through the job coordinator."""

    def __init__(self, store, coordinator):
        """Create the periodic service.

        Parameters: self - service instance; store - notes store; coordinator - background job coordinator.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} store={object.__repr__(store)} coordinator={object.__repr__(coordinator)}")
        self.store = store
        self.coordinator = coordinator
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.pending = set()
        self.thread = None
        print(None)

    def eligible_rows(self):
        """Find vibe-mode paths that permit an automatic push.

        Parameters: self - service instance.
        Returns: name and path pairs eligible for a scan.
        """
        print(f"self={object.__repr__(self)}")
        grouped = {}
        for project in read_projects_safe(self.store):
            if project.path:
                path = str(Path(project.path).expanduser().resolve(strict=False))
                grouped.setdefault(path, []).append(project)
        result = [
            (items[0].name, path)
            for path, items in grouped.items()
            if all(item.vibe for item in items) and not stack_review_required(path)
        ]
        print(result)
        return result

    def poll(self):
        """Scan eligible projects and enqueue each authorized target once.

        Parameters: self - service instance.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        rows = self.eligible_rows()
        plan = build_local_branch_push_plan(rows, current_branch_only=True)
        for candidate in plan.candidates:
            if not automatic_push_target(candidate):
                continue
            with self.lock:
                if candidate.push_key in self.pending:
                    continue
                self.pending.add(candidate.push_key)
            try:
                self.coordinator.enqueue(kind=KIND_REPO_PUSH, label=candidate.job_label, work=self.make_work(candidate))
            except Exception:
                with self.lock:
                    self.pending.discard(candidate.push_key)
                raise
        print(None)

    def make_work(self, candidate):
        """Build a queued push that rechecks authorization immediately before Git.

        Parameters: self - service instance; candidate - planned push target.
        Returns: worker callback for the job coordinator.
        """
        print(f"self={object.__repr__(self)} candidate={candidate}")
        def work(progress):
            """Push an eligible branch or skip it if its authorization changed.

            Parameters: progress - job panel progress callback.
            Returns: None.
            """
            print(f"progress={progress}")
            try:
                progress(10, "Checking project push permission…")
                paths = {path for _, path in self.eligible_rows()}
                if candidate.repo_path not in paths or not automatic_push_target(candidate):
                    progress(100, "Skipped: project or push permission changed")
                else:
                    progress(30, "Pushing…")
                    results = push_unpushed_repos((candidate,))
                    if not results or not all(ok for _, ok, _ in results):
                        raise RuntimeError(f"Push failed: {candidate.job_label}: {results}")
                    progress(100, "Pushed")
            finally:
                with self.lock:
                    self.pending.discard(candidate.push_key)
            print(None)
        print(work)
        return work

    def start(self):
        """Start the periodic background scan.

        Parameters: self - service instance.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        stack_review_projects()
        self.thread = threading.Thread(target=self.run, name="vibe-auto-push", daemon=True)
        self.thread.start()
        print(None)

    def review_roots(self):
        """Collect primary project roots, skipping hidden and automatic projects outside the stack.
        Parameters: self - service using the effective Notes catalog.
        Returns: unique primary checkout paths.
        """
        print(f"self={object.__repr__(self)}")
        from ..agent_monitor.tracker_state import default_state_dir

        stack = set(stack_review_projects())
        root = Path(os.environ.get("MT_STACK_PROJECTS_DIR") or Path.home() / "projects").resolve()
        paths = set()
        excluded = set()
        for project in read_projects_safe(self.store):
            if project.path:
                path = Path(project.path).expanduser().resolve()
                if project.hidden or project.vibe:
                    excluded.add(path)
                else:
                    paths.add(path)
        try:
            activity = json.loads((default_state_dir() / "daily_activity.json").read_text())
            roots = activity.get("commit_roots") if isinstance(activity, dict) else None
            if isinstance(roots, list):
                for raw in roots:
                    if isinstance(raw, str) and Path(raw).is_absolute() and Path(raw).resolve().parent == root:
                        paths.add(Path(raw).resolve())
        except (OSError, ValueError):
            pass
        result = sorted(str(path) for path in stack | (paths - excluded) if (path / ".git").is_dir())
        print(result)
        return result

    def scan_reviews(self, refresh):
        """Update review rows without granting permission to push discovered changes.
        Parameters: self - service; refresh - fetch outstanding destinations on this pass.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} refresh={refresh}")
        panel = self.coordinator.panel
        roots = self.review_roots()
        if panel is not None:
            panel.discard_missing_reviews(roots)
            panel.sync_review_batch(roots, discover=True, refresh_remote=refresh)
        for primary in roots:
            if self.stop_event.is_set():
                break
            # Advance only saved Git requests, including obsolete ones the panel no longer displays.
            previous = panel.review_push_jobs.get(primary) if panel is not None else None
            published = advance_review_push_queue(primary)
            if panel is not None and (published or (previous and previous.review_requests)):
                panel.sync_review_push(primary, discover=True)
        print(None)

    def run(self):
        """Poll authorized pushes and discover missing review rows on the worker.
        Parameters: self - service instance.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        next_refresh = 0.0
        while not self.stop_event.is_set():
            try:
                refresh = time.monotonic() >= next_refresh
                self.scan_reviews(refresh)
                if refresh:
                    next_refresh = time.monotonic() + 300
            except Exception as error:
                show_message(f"review reconciliation failed: {type(error).__name__}")
            try:
                self.poll()
            except Exception as error:
                show_message(f"vibe auto push poll failed: {type(error).__name__}")
            self.stop_event.wait(POLL_SECONDS)
        print(None)

    def stop(self):
        """Stop scheduling new periodic scans.

        Parameters: self - service instance.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self.stop_event.set()
        print(None)
