"""Local-only commit counts and branch push helpers for Notes.

Each project tag may carry a repository path (``ProjectEntry.path``). When the
main notes browse list paints its bottom completion strip, that path is used
to report how many local commits are not yet on the branch's remote-tracking
ref — shown as a trailing ``(N)`` after the project gauge.

The display count uses local Git plumbing to compare commits reachable from
any local branch with commits reachable from local remote-tracking refs. It
does not fetch or wait on the network. A separate display count measures
unique commits outside local ``main``/``master`` refs. Push planning considers
outgoing branches in primary checkouts and skips branches held by secondary
linked worktrees.

Push of those unpushed commits is a separate, user-triggered path (notes-mode
hotkey). Visibility classification uses ``gh repo view`` (fail-closed: unknown
is never treated as private). The push shortcuts immediately queue each
primary checkout's current branch; the private shortcut excludes unknown and
public repositories. Explicit manual review flows remain separate. All
push / ``gh`` work must run off the hotkey/evdev thread.

Components:
    - compute_local_only_count: Best-effort local-only count across branches.
    - compute_off_main_count: Unique local commits outside main/master refs.
    - compute_unpushed_count: Best-effort ahead count for the current branch.
    - ProjectUnpushedCache: TTL cache with background refresh so the hotkey
      (evdev) thread never re-runs multi-repo Git on every keystroke.
    - ProjectVisibilityCache: TTL cache of private/public classification for
      the projects menu (never runs ``gh`` on the hotkey thread).
    - classify_repo_visibility: private / public / unknown via ``gh``.
    - list_unpushed_commits: Subject lines for the public-push preview.
    - build_local_branch_push_plan: Collect outgoing local branches.
    - build_unpushed_push_plan: Legacy checked-out-branch planning helper.
    - push_unpushed_repos: ``git push`` each candidate (worker-thread only).
    - format_public_push_preview / format_push_result_body: Result
      user-facing bodies with colored private/public visibility indicators.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Literal, Sequence

from ..debug_logger import DebugLogger
from ..overlay.notes_display import format_visibility_indicator

# Re-compute a path's unpushed count at most this often while the notes list
# stays open, so navigation/autorepeat never spins Git on every paint.
_UNPUSHED_TTL_SECONDS = 30.0
# Visibility classification needs network (``gh``); cache longer than unpushed
# counts and never cold-fill on the hotkey thread.
_VISIBILITY_TTL_SECONDS = 120.0
# Cap a single Git lookup so a stuck subprocess cannot freeze the worker.
_GIT_TIMEOUT_SECONDS = 1.0
# Visibility / push may need network; still capped so a hung gh cannot hang forever.
_GH_TIMEOUT_SECONDS = 8.0
_PUSH_TIMEOUT_SECONDS = 120.0
# Cap preview commit lines so a huge ahead set still fits a popup.
_PREVIEW_COMMIT_LIMIT = 40

VisibilityKind = Literal["private", "public", "unknown"]
PushGate = Literal["private_direct", "public_preview", "nothing"]


def _run_git(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    args: list[str],
    *,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> str:
    """Run a Git command in ``repo_dir`` and return stripped stdout, or ``""``.

    Any failure (non-zero exit, timeout, missing repo, exception) resolves to
    an empty string so unpushed status is strictly best-effort.

    Args:
        runner: Subprocess runner (injectable for tests).
        repo_dir: Working directory for the Git command.
        args: Arguments after ``git``.
        timeout: Seconds before the command is abandoned.

    Returns:
        Stripped stdout on success, otherwise ``""``.
    """
    try:
        result = runner(
            ["git", *args],
            cwd=repo_dir,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception:
        return ""
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def compute_unpushed_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Return local commits ahead of the current branch's upstream, if known.

    Compares ``HEAD`` to ``@{upstream}`` with ``rev-list --left-right --count``
    (local tracking refs only; no network). Pathless, non-git, detached HEAD,
    missing upstream, or unreadable repos yield ``None`` so the footer omits
    brackets rather than showing a fake zero.

    Args:
        repo_path: Absolute path of the project's tagged git checkout, or
            ``None`` / empty when the project has no path tag.
        runner: Subprocess runner (injectable for tests).
        timeout: Per-command timeout in seconds.

    Returns:
        Non-negative ahead count when the comparison succeeds, or ``None``
        when the count is unavailable.
    """
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    repo = Path(path_text).expanduser()
    try:
        resolved = str(repo.resolve(strict=False))
    except OSError:
        return None
    # Fast reject: no .git means not a checkout we can query.
    if not (repo / ".git").exists():
        return None
    branch = _run_git(
        runner, resolved, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=timeout
    )
    if not branch or branch == "HEAD":
        # Detached HEAD or unreadable repo: no branch/upstream comparison.
        return None
    counts = _run_git(
        runner,
        resolved,
        ["rev-list", "--left-right", "--count", "@{upstream}...HEAD"],
        timeout=timeout,
    )
    if not counts:
        # No upstream configured, or remote-tracking ref missing.
        return None
    parts = counts.split()
    if len(parts) != 2:
        return None
    try:
        _behind, ahead = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if ahead < 0:
        return None
    return ahead


def compute_local_only_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Return commits reachable from local branches but not remote refs.

    Compares all refs under ``refs/heads`` against commits reachable from refs
    under ``refs/remotes`` using local Git data only. Pathless, non-git,
    unreadable repos and invalid command output yield ``None``.

    Args:
        repo_path: Absolute path of the project's tagged git checkout, or
            ``None`` / empty when the project has no path tag.
        runner: Subprocess runner (injectable for tests).
        timeout: Per-command timeout in seconds.

    Returns:
        Non-negative count on success, or ``None`` when unavailable.
    """
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    repo = Path(path_text).expanduser()
    try:
        resolved = str(repo.resolve(strict=False))
    except OSError:
        return None
    if not (repo / ".git").exists():
        return None
    count_text = _run_git(
        runner,
        resolved,
        ["rev-list", "--count", "--branches", "--not", "--remotes"],
        timeout=timeout,
    )
    if not count_text:
        return None
    try:
        count = int(count_text)
    except ValueError:
        return None
    return count if count >= 0 else None


def compute_primary_local_only_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Count primary branch commits absent from all local remote refs.

    Parameters: repo_path - checkout path; runner - Git runner; timeout - command timeout.
    Returns: unique primary commits, or None when unavailable.
    """
    print(f"repo_path={repo_path}, runner={runner}, timeout={timeout}")
    result = None
    if repo_path is not None and str(repo_path).strip():
        repo = Path(str(repo_path).strip()).expanduser()
        try:
            resolved = str(repo.resolve(strict=False))
        except OSError:
            resolved = None
        if resolved is not None and (repo / ".git").exists():
            refs_text = _run_git(
                runner, resolved,
                ["for-each-ref", "--format=%(refname)", "refs/heads/main", "refs/heads/master"],
                timeout=timeout,
            )
            refs = [ref for ref in refs_text.splitlines()
                    if ref in {"refs/heads/main", "refs/heads/master"}]
            if refs:
                count_text = _run_git(
                    runner, resolved, ["rev-list", "--count", *refs, "--not", "--remotes"],
                    timeout=timeout,
                )
                try:
                    count = int(count_text)
                    if count >= 0:
                        result = count
                except ValueError:
                    pass
    print(result)
    return result


def compute_off_main_count(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> int | None:
    """Count unique local commits not reachable from local ``main``/``master``.

    All local branch refs are considered, but commits shared by multiple
    branches are counted once by ``rev-list``. Repositories without either
    conventional base branch return ``None`` because this comparison is
    unavailable.
    """
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    repo = Path(path_text).expanduser()
    try:
        resolved = str(repo.resolve(strict=False))
    except OSError:
        return None
    if not (repo / ".git").exists():
        return None
    base_refs_text = _run_git(
        runner,
        resolved,
        [
            "for-each-ref",
            "--format=%(refname)",
            "refs/heads/main",
            "refs/heads/master",
        ],
        timeout=timeout,
    )
    base_refs = [
        ref for ref in base_refs_text.splitlines()
        if ref in {"refs/heads/main", "refs/heads/master"}
    ]
    if not base_refs:
        return None
    count_text = _run_git(
        runner,
        resolved,
        ["rev-list", "--count", "--branches", "--not", *base_refs],
        timeout=timeout,
    )
    try:
        count = int(count_text)
    except ValueError:
        return None
    return count if count >= 0 else None


@dataclass(frozen=True)
class UnpushedRepoSummary:
    """Read-only snapshot of local-only branches in one configured repository."""

    name: str
    path: str
    identity: str
    visibility: VisibilityKind
    branch: str
    upstream: str
    ahead: int
    behind: int
    latest: str
    dirty: bool


def scan_unpushed_repos(
    projects: Sequence[tuple[str, str | None]],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
) -> tuple[UnpushedRepoSummary, ...]:
    """Scan configured paths for local-only commits and classify via GitHub.

    Does not fetch, write, or push. Invoke only on a background worker because
    both Git and the optional ``gh`` visibility probe may block briefly.
    Repositories without an upstream are included when local-only commits are
    reachable from local branches. Non-repositories are omitted.
    """
    log = logger or DebugLogger()
    summaries: list[UnpushedRepoSummary] = []
    seen: set[str] = set()
    for name, path in projects:
        resolved = _resolve_repo_dir(path)
        if resolved is None or resolved in seen:
            continue
        seen.add(resolved)
        ahead = compute_local_only_count(resolved, runner=runner)
        if ahead is None or ahead <= 0:
            continue
        branch = _run_git(runner, resolved, ["branch", "--show-current"])
        upstream = _run_git(
            runner, resolved, ["rev-parse", "--abbrev-ref", "@{upstream}"]
        )
        counts = (
            _run_git(
                runner, resolved,
                ["rev-list", "--left-right", "--count", "@{upstream}...HEAD"],
            )
            if upstream else ""
        )
        try:
            behind = int(counts.split()[0])
        except (ValueError, IndexError):
            behind = 0
        latest = _run_git(
            runner, resolved,
            ["log", "--branches", "--not", "--remotes", "-1", "--format=%h %ci %s"],
        )
        dirty = bool(_run_git(runner, resolved, ["status", "--porcelain"]))
        summaries.append(
            UnpushedRepoSummary(
                name=str(name),
                path=resolved,
                identity=repo_display_identity(resolved, runner=runner),
                visibility=classify_repo_visibility(
                    resolved, runner=runner, logger=log
                ),
                branch=branch or "HEAD",
                upstream=upstream or "(none)",
                ahead=ahead,
                behind=behind,
                latest=latest or "unavailable",
                dirty=dirty,
            )
        )
    log.log_entry(
        "project_unpushed.py:scan_unpushed_repos",
        scanned=len(seen), ahead=len(summaries),
    )
    return tuple(sorted(summaries, key=lambda item: item.name.casefold()))


def _resolve_repo_dir(repo_path: str | Path | None) -> str | None:
    """Return a resolved directory path for a tagged checkout, or ``None``."""
    if repo_path is None:
        return None
    path_text = str(repo_path).strip()
    if not path_text:
        return None
    repo = Path(path_text).expanduser()
    try:
        resolved = str(repo.resolve(strict=False))
    except OSError:
        return None
    if not Path(resolved).is_dir():
        return None
    return resolved


def _is_primary_worktree(
    repo_path: str | Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> bool:
    """Return whether ``repo_path`` is the repository's primary checkout.

    Linked Git worktrees share their common repository directory but have a
    separate per-checkout Git directory. Push-plan scans ignore those linked
    checkouts so they cannot offer a task worktree branch as a project push.
    When Git cannot report the directories, a normal ``.git`` directory is
    treated as primary; a linked worktree's ``.git`` file fails closed.
    """
    repo = Path(repo_path)
    git_dir = _run_git(
        runner, str(repo), ["rev-parse", "--absolute-git-dir"], timeout=timeout
    )
    common_dir = _run_git(
        runner, str(repo), ["rev-parse", "--git-common-dir"], timeout=timeout
    )
    if not git_dir or not common_dir:
        return (repo / ".git").is_dir()
    git_path = Path(git_dir)
    common_path = Path(common_dir)
    if not git_path.is_absolute():
        git_path = repo / git_path
    if not common_path.is_absolute():
        common_path = repo / common_path
    try:
        return git_path.resolve(strict=False) == common_path.resolve(strict=False)
    except OSError:
        return False


def _linked_worktree_branches(
    repo_path: str | Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> set[str] | None:
    """Return secondary worktree branches, or ``None`` if Git cannot report them."""
    repo = Path(repo_path).resolve(strict=False)
    output = _run_git(
        runner, str(repo), ["worktree", "list", "--porcelain"], timeout=timeout
    )
    if not output:
        return None
    linked: set[str] = set()
    worktree_path = ""
    branch_ref = ""

    def record() -> None:
        if not worktree_path or not branch_ref.startswith("refs/heads/"):
            return
        try:
            path = Path(worktree_path).resolve(strict=False)
        except OSError:
            return
        if path != repo:
            linked.add(branch_ref.removeprefix("refs/heads/"))

    for line in (*output.splitlines(), ""):
        if not line:
            record()
            worktree_path = ""
            branch_ref = ""
        elif line.startswith("worktree "):
            worktree_path = line.removeprefix("worktree ")
        elif line.startswith("branch "):
            branch_ref = line.removeprefix("branch ")
    return linked


def parse_github_slug(remote_url: str) -> str | None:
    """Extract ``owner/repo`` from a GitHub remote URL when possible.

    Args:
        remote_url: ``origin`` URL (SSH or HTTPS).

    Returns:
        ``owner/repo`` without a trailing ``.git``, or ``None`` when the URL
        is not a recognizable GitHub remote.
    """
    text = (remote_url or "").strip()
    if not text:
        return None
    patterns = (
        r"(?:https?://|git://|ssh://git@)github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$",
        r"git@github\.com:([^/\s]+)/([^/\s]+?)(?:\.git)?/?$",
    )
    for pattern in patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            owner, name = match.group(1), match.group(2)
            if name.endswith(".git"):
                name = name[: -len(".git")]
            if owner and name:
                return f"{owner}/{name}"
    return None


def repo_display_identity(
    repo_path: str | Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
) -> str:
    """Return a short identity for previews (GitHub slug or directory name).

    Args:
        repo_path: Local checkout path.
        runner: Subprocess runner (injectable for tests).
        timeout: Git timeout in seconds.

    Returns:
        ``owner/repo`` when origin is GitHub, otherwise the path basename.
    """
    resolved = _resolve_repo_dir(repo_path)
    if resolved is None:
        return str(repo_path)
    remote = _run_git(
        runner, resolved, ["remote", "get-url", "origin"], timeout=timeout
    )
    slug = parse_github_slug(remote) if remote else None
    if slug:
        return slug
    return Path(resolved).name


def classify_repo_visibility(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GH_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
) -> VisibilityKind:
    """Classify a checkout as private, public, or unknown (fail-closed).

    Uses ``gh repo view`` in the repository directory (same family of check as
    notes git private verification). Non-GitHub remotes, auth failures, timeouts,
    and unrecognized visibility values all return ``"unknown"`` so callers never
    take the silent private-push path for uncertain repos.

    Args:
        repo_path: Local git checkout path.
        runner: Subprocess runner (injectable for tests).
        timeout: Seconds before abandoning ``gh``.
        logger: Optional centralized logger for boundary failures.

    Returns:
        ``"private"``, ``"public"``, or ``"unknown"``.
    """
    log = logger or DebugLogger()
    resolved = _resolve_repo_dir(repo_path)
    if resolved is None:
        log.log_entry(
            "project_unpushed.py:classify_visibility",
            path=str(repo_path),
            visibility="unknown",
            reason="missing_path",
        )
        return "unknown"
    try:
        result = runner(
            [
                "gh",
                "repo",
                "view",
                "--json",
                "visibility",
                "--jq",
                ".visibility",
            ],
            cwd=resolved,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception as error:
        log.log_entry(
            "project_unpushed.py:classify_visibility",
            path=resolved,
            visibility="unknown",
            reason="exception",
            error=str(error),
        )
        return "unknown"
    if result.returncode != 0:
        log.log_entry(
            "project_unpushed.py:classify_visibility",
            path=resolved,
            visibility="unknown",
            reason="gh_failed",
            returncode=result.returncode,
        )
        return "unknown"
    raw = (result.stdout or "").strip().upper()
    if raw == "PRIVATE":
        visibility: VisibilityKind = "private"
    elif raw == "PUBLIC":
        visibility = "public"
    else:
        # INTERNAL or empty: fail closed.
        visibility = "unknown"
    log.log_entry(
        "project_unpushed.py:classify_visibility",
        path=resolved,
        visibility=visibility,
        raw=raw,
    )
    return visibility


@dataclass(frozen=True)
class UnpushedCommit:
    """One local commit not yet on the branch upstream.

    Attributes:
        sha: Short object name (e.g. first 7 hex chars from ``git log``).
        subject: First line of the commit message.
    """

    sha: str
    subject: str


@dataclass(frozen=True)
class LocalBranchPushTarget:
    """A local branch and its safe, non-forced remote push target."""

    branch_name: str
    remote_name: str
    remote_ref: str
    review_base: str | None
    ahead: int
    behind: int
    set_upstream: bool
    commits: tuple[UnpushedCommit, ...]


def _configured_push_remote(
    repo: str,
    branch: str,
    remotes: set[str],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> str | None:
    """Choose the configured push remote, or a sole unambiguous remote."""
    configured = (
        _run_git(runner, repo, ["config", "--get", f"branch.{branch}.pushRemote"], timeout=timeout),
        _run_git(runner, repo, ["config", "--get", "remote.pushDefault"], timeout=timeout),
        _run_git(runner, repo, ["config", "--get", f"branch.{branch}.remote"], timeout=timeout),
    )
    for remote in configured:
        if remote:
            # A stale or local-only higher-priority setting is ambiguous. Do
            # not silently fall through to another configured remote.
            return remote if remote != "." and remote in remotes else None
    if len(remotes) == 1:
        return next(iter(remotes))
    return None


def _remote_default_ref(
    repo: str,
    remote: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
) -> str | None:
    """Find a locally available default-branch ref without fetching."""
    symbolic = _run_git(
        runner, repo,
        ["symbolic-ref", "--quiet", "--short", f"refs/remotes/{remote}/HEAD"],
        timeout=timeout,
    )
    candidates = [symbolic] if symbolic else []
    candidates.extend((f"refs/remotes/{remote}/main", f"refs/remotes/{remote}/master"))
    for ref in candidates:
        if _run_git(runner, repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"], timeout=timeout):
            return ref
    return None


def _branch_commits(
    repo: str,
    branch_ref: str,
    base_ref: str | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    timeout: float,
    limit: int,
) -> tuple[UnpushedCommit, ...]:
    """List the selected branch's outgoing commits oldest-first."""
    args = ["log", f"--max-count={max(int(limit), 1)}", "--format=%h%x09%s"]
    if base_ref:
        args.append(f"{base_ref}..{branch_ref}")
    else:
        args.extend((branch_ref, "--not", "--remotes"))
    output = _run_git(runner, repo, args, timeout=timeout)
    commits: list[UnpushedCommit] = []
    for line in output.splitlines():
        if not line:
            continue
        sha, separator, subject = line.partition("\t")
        commits.append(UnpushedCommit(sha.strip(), subject.strip() if separator else ""))
    commits.reverse()
    return tuple(commits)


def list_local_branch_push_targets(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
    session_branch: str | None = None,
) -> tuple[LocalBranchPushTarget, ...]:
    """List outgoing local branches with resolvable push remotes.

    The scan reads local tracking refs only. It never fetches, changes branch
    configuration, or pushes. Branches without upstreams use Git's explicit
    push-remote settings, or the sole configured remote when there is one.
    Push targets always use a fully qualified remote branch ref; callers must
    use an ordinary non-forced push. Branches checked out in linked worktrees
    are excluded, while inactive branches in the primary checkout remain
    selectable. A session review may explicitly select its current linked branch.

    Parameters: repo_path - checkout; runner - Git runner; timeout - per-command limit;
        commit_limit - preview limit; session_branch - branch scoped to an ACC checkout, if any.
    Returns: outgoing branch targets.
    """
    print(f"repo_path={repo_path} runner={runner} timeout={timeout} "
          f"commit_limit={commit_limit} session_branch={session_branch}")
    repo = _resolve_repo_dir(repo_path)
    if repo is None or not _run_git(runner, repo, ["rev-parse", "--git-dir"], timeout=timeout):
        print(())
        return ()
    remotes = set(_run_git(runner, repo, ["remote"], timeout=timeout).splitlines())
    if not remotes:
        print(())
        return ()
    linked_branches = _linked_worktree_branches(
        repo, runner=runner, timeout=timeout
    )
    if linked_branches is None:
        print(())
        return ()
    branch_output = _run_git(
        runner,
        repo,
        [
            "for-each-ref",
            "--format=%(refname:short)%09%(upstream:short)%09%(upstream:remotename)%09%(upstream:remoteref)",
            "refs/heads",
        ],
        timeout=timeout,
    )
    targets: list[LocalBranchPushTarget] = []
    seen_targets: set[tuple[str, str]] = set()
    for line in branch_output.splitlines():
        fields = line.split("\t")
        branch = fields[0].strip() if fields else ""
        if not branch:
            continue
        if session_branch:
            if branch != session_branch:
                continue
        elif branch in linked_branches:
            continue
        upstream = fields[1].strip() if len(fields) > 1 else ""
        upstream_remote = fields[2].strip() if len(fields) > 2 else ""
        upstream_ref = fields[3].strip() if len(fields) > 3 else ""
        remote = _configured_push_remote(
            repo, branch, remotes, runner=runner, timeout=timeout
        )
        if remote is None:
            continue

        if (
            upstream
            and upstream_remote == remote
            and upstream_ref == f"refs/heads/{branch}"
        ):
            remote_ref = upstream_ref
            target_tracking_ref = upstream
        else:
            remote_ref = f"refs/heads/{branch}"
            target_tracking_ref = f"refs/remotes/{remote}/{branch}"
        target_exists = bool(_run_git(
            runner, repo, ["rev-parse", "--verify", f"{target_tracking_ref}^{{commit}}"], timeout=timeout
        ))
        if target_exists:
            base_ref = target_tracking_ref
        elif upstream:
            base_ref = upstream
        else:
            base_ref = _remote_default_ref(
                repo, remote, runner=runner, timeout=timeout
            )
            if base_ref is None:
                fallback_remotes = remotes - {remote}
                if len(fallback_remotes) == 1:
                    fallback_remote = next(iter(fallback_remotes))
                    base_ref = _remote_default_ref(
                        repo, fallback_remote, runner=runner, timeout=timeout
                    )

        branch_ref = f"refs/heads/{branch}"
        if target_exists:
            counts = _run_git(
                runner, repo,
                ["rev-list", "--left-right", "--count", f"{base_ref}...{branch_ref}"],
                timeout=timeout,
            ).split()
            if len(counts) != 2:
                continue
            try:
                behind, ahead = (int(counts[0]), int(counts[1]))
            except ValueError:
                continue
        elif base_ref:
            count_text = _run_git(
                runner, repo,
                ["rev-list", "--count", f"{base_ref}..{branch_ref}"],
                timeout=timeout,
            )
            try:
                ahead, behind = int(count_text), 0
            except ValueError:
                continue
        else:
            count_text = _run_git(
                runner, repo,
                ["rev-list", "--count", branch_ref, "--not", "--remotes"],
                timeout=timeout,
            )
            try:
                ahead, behind = int(count_text), 0
            except ValueError:
                continue
        if ahead <= 0 or (remote, remote_ref) in seen_targets:
            continue
        seen_targets.add((remote, remote_ref))
        targets.append(
            LocalBranchPushTarget(
                branch_name=branch,
                remote_name=remote,
                remote_ref=remote_ref,
                review_base=base_ref,
                ahead=ahead,
                behind=behind,
                set_upstream=not bool(upstream),
                commits=_branch_commits(
                    repo, branch_ref, base_ref, runner=runner,
                    timeout=timeout, limit=commit_limit,
                ),
            )
        )
    result = tuple(sorted(targets, key=lambda item: item.branch_name.casefold()))
    print(result)
    return result


def list_unpushed_commits(
    repo_path: str | Path | None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _GIT_TIMEOUT_SECONDS,
    limit: int = _PREVIEW_COMMIT_LIMIT,
) -> list[UnpushedCommit]:
    """List local commits ahead of ``@{upstream}`` for a public-push preview.

    Args:
        repo_path: Local git checkout path.
        runner: Subprocess runner (injectable for tests).
        timeout: Git timeout in seconds.
        limit: Maximum number of commits to return (newest first).

    Returns:
        Commit rows oldest-first for readable preview text, or an empty list
        when the range is unavailable.
    """
    resolved = _resolve_repo_dir(repo_path)
    if resolved is None:
        return []
    # Newest first from git log; reverse for chronological preview.
    output = _run_git(
        runner,
        resolved,
        [
            "log",
            f"--max-count={max(int(limit), 1)}",
            "--format=%h\t%s",
            "@{upstream}..HEAD",
        ],
        timeout=timeout,
    )
    if not output:
        return []
    commits: list[UnpushedCommit] = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        if "\t" in line:
            sha, subject = line.split("\t", 1)
        else:
            parts = line.split(None, 1)
            sha = parts[0]
            subject = parts[1] if len(parts) > 1 else ""
        commits.append(UnpushedCommit(sha=sha.strip(), subject=subject.strip()))
    commits.reverse()
    return commits


@dataclass(frozen=True)
class UnpushedPushCandidate:
    """One project branch that has local commits ready to push.

    Attributes:
        repo_path: Absolute checkout path.
        project_name: Notes project display name (footer identity).
        identity: Repo identity for the preview (slug or basename).
        count: Positive unpushed commit count.
        visibility: Classification result (private / public / unknown).
        commits: Commit subjects for the public preview (may be empty when
            listing failed; count still drives the footer).
        branch_name: Local branch to push, or ``None`` for the legacy HEAD flow.
        push_remote: Explicit remote name for a branch-targeted push.
        push_ref: Fully qualified remote ref to update.
        review_base: Local commit/ref used to show the branch's outgoing diff.
        set_upstream: Whether a successful first push should track its target.
        behind: Commits the local branch lacks from its target tracking ref.
        require_current_branch: Reject a queued hotkey push after a branch switch.
    """

    repo_path: str
    project_name: str
    identity: str
    count: int
    visibility: VisibilityKind
    commits: tuple[UnpushedCommit, ...]
    branch_name: str | None = None
    push_remote: str | None = None
    push_ref: str | None = None
    review_base: str | None = None
    set_upstream: bool = False
    behind: int = 0
    require_current_branch: bool = False
    review_head: str = ""
    review_remote_fingerprint: str = ""
    delivery_repo: str = ""
    delivery_head: str = ""
    queued_request_heads: tuple[str, ...] | None = None
    delivery_already_reviewed: bool = False

    @property
    def push_key(self) -> str:
        """Return a stable per-branch key, preserving legacy repo-only rows."""
        if not self.branch_name:
            return self.repo_path
        return json.dumps([self.repo_path, self.branch_name], separators=(",", ":"))

    @property
    def display_target(self) -> str:
        """Return the remote branch target in compact overlay form."""
        if not self.push_remote or not self.push_ref:
            return self.identity
        ref = self.push_ref.removeprefix("refs/heads/")
        return f"{self.push_remote}:{ref}"

    @property
    def job_label(self) -> str:
        """Return a unique job label for branch-aware candidates."""
        if self.branch_name:
            return f"{self.project_name} · {self.branch_name}"
        return self.identity


@dataclass(frozen=True)
class UnpushedPushPlan:
    """Decision for the unpushed-push hotkey over a set of project repos.

    Attributes:
        gate: ``nothing`` when no positive-ahead repos; ``private_direct`` when
            every candidate is verified private; ``public_preview`` when any
            candidate is public or unknown (fail-closed).
        candidates: Ordered push candidates (only positive ahead counts).
    """

    gate: PushGate
    candidates: tuple[UnpushedPushCandidate, ...]


def build_unpushed_push_plan(
    project_rows: Sequence[tuple[str, str | None, int | None]],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
    git_timeout: float = _GIT_TIMEOUT_SECONDS,
    gh_timeout: float = _GH_TIMEOUT_SECONDS,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
) -> UnpushedPushPlan:
    """Collect positive-ahead project repos and choose private vs preview gate.

    Args:
        project_rows: Iterable of ``(project_name, repo_path, unpushed_count)``
            from the completion footer set (non-hidden projects).
        runner: Subprocess runner for git and ``gh`` (injectable).
        logger: Optional centralized logger.
        git_timeout: Timeout for local git queries.
        gh_timeout: Timeout for visibility checks.
        commit_limit: Max commit lines listed per public preview.

    Returns:
        An :class:`UnpushedPushPlan` with gate and candidates. Unknown visibility
        never yields ``private_direct``.
    """
    log = logger or DebugLogger()
    candidates: list[UnpushedPushCandidate] = []
    seen_paths: set[str] = set()
    for project_name, repo_path, count in project_rows:
        if not isinstance(count, int) or count <= 0:
            continue
        resolved = _resolve_repo_dir(repo_path)
        if resolved is None:
            continue
        if resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        visibility = classify_repo_visibility(
            resolved, runner=runner, timeout=gh_timeout, logger=log
        )
        identity = repo_display_identity(
            resolved, runner=runner, timeout=git_timeout
        )
        commits = tuple(
            list_unpushed_commits(
                resolved,
                runner=runner,
                timeout=git_timeout,
                limit=commit_limit,
            )
        )
        candidates.append(
            UnpushedPushCandidate(
                repo_path=resolved,
                project_name=str(project_name or Path(resolved).name),
                identity=identity,
                count=count,
                visibility=visibility,
                commits=commits,
            )
        )
    if not candidates:
        log.log_entry("project_unpushed.py:build_plan", gate="nothing", count=0)
        return UnpushedPushPlan(gate="nothing", candidates=())
    if all(item.visibility == "private" for item in candidates):
        gate: PushGate = "private_direct"
    else:
        gate = "public_preview"
    log.log_entry(
        "project_unpushed.py:build_plan",
        gate=gate,
        count=len(candidates),
        visibilities=[item.visibility for item in candidates],
    )
    return UnpushedPushPlan(gate=gate, candidates=tuple(candidates))


def build_local_branch_push_plan(
    project_rows: Sequence[tuple[str, str | None]],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    logger: DebugLogger | None = None,
    git_timeout: float = _GIT_TIMEOUT_SECONDS,
    gh_timeout: float = _GH_TIMEOUT_SECONDS,
    commit_limit: int = _PREVIEW_COMMIT_LIMIT,
    current_branch_only: bool = False,
) -> UnpushedPushPlan:
    """Build candidates for outgoing local branches in primary checkouts.

    Branches with upstreams target that upstream unless the configured push
    remote overrides it. Branches without upstreams use an explicit configured
    push remote or the only remote in the repository, and target a same-named
    remote branch. Ambiguous or missing remotes are omitted. The scan reads
    local refs only and never fetches or pushes. With ``current_branch_only``,
    retain only the checked-out branch and require it to remain current when
    the queued push runs; detached HEAD produces no candidate.
    """
    log = logger or DebugLogger()
    candidates: list[UnpushedPushCandidate] = []
    seen_paths: set[str] = set()
    for project_name, repo_path in project_rows:
        resolved = _resolve_repo_dir(repo_path)
        if resolved is None or resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        if not _is_primary_worktree(
            resolved, runner=runner, timeout=git_timeout
        ):
            log.log_entry(
                "project_unpushed.py:skip_linked_worktree",
                project=str(project_name),
                path=resolved,
            )
            continue
        targets = list_local_branch_push_targets(
            resolved,
            runner=runner,
            timeout=git_timeout,
            commit_limit=commit_limit,
        )
        if current_branch_only:
            current_branch = _run_git(
                runner, resolved, ["branch", "--show-current"],
                timeout=git_timeout,
            )
            targets = tuple(
                target for target in targets
                if current_branch and target.branch_name == current_branch
            )
        if not targets:
            continue
        visibility = classify_repo_visibility(
            resolved, runner=runner, timeout=gh_timeout, logger=log
        )
        identity = repo_display_identity(
            resolved, runner=runner, timeout=git_timeout
        )
        for target in targets:
            candidates.append(
                UnpushedPushCandidate(
                    repo_path=resolved,
                    project_name=str(project_name or Path(resolved).name),
                    identity=identity,
                    count=target.ahead,
                    visibility=visibility,
                    commits=target.commits,
                    branch_name=target.branch_name,
                    push_remote=target.remote_name,
                    push_ref=target.remote_ref,
                    review_base=target.review_base,
                    set_upstream=target.set_upstream,
                    behind=target.behind,
                    require_current_branch=current_branch_only,
                )
            )
    if not candidates:
        log.log_entry(
            "project_unpushed.py:build_branch_push_plan",
            gate="nothing",
            branches=0,
        )
        return UnpushedPushPlan(gate="nothing", candidates=())
    gate: PushGate = (
        "private_direct"
        if all(item.visibility == "private" for item in candidates)
        else "public_preview"
    )
    log.log_entry(
        "project_unpushed.py:build_branch_push_plan",
        gate=gate,
        branches=len(candidates),
        projects=len(seen_paths),
        no_upstream=sum(item.set_upstream for item in candidates),
    )
    return UnpushedPushPlan(gate=gate, candidates=tuple(candidates))


def primary_review_checkout(path: str, *, runner=subprocess.run) -> str:
    """Resolve the primary checkout of a tracked session path.

    Parameters: path - current Git checkout; runner - Git subprocess runner.
    Returns: absolute primary worktree path or the empty string.
    """
    print(f"path={path} runner={runner}")
    output = _run_git(
        runner, path, ["worktree", "list", "--porcelain", "-z"], timeout=_GIT_TIMEOUT_SECONDS,
    )
    result = output.split("\0", 1)[0].removeprefix("worktree ") if output.startswith("worktree ") else ""
    print(result)
    return result


def _review_remote_fingerprint(path: str, remote: str, *, runner) -> str:
    """Pin one resolved push destination without exposing its URL.

    Parameters: path - checkout; remote - configured remote; runner - Git subprocess runner.
    Returns: hash of the single push URL or empty text if unavailable or ambiguous.
    """
    print(f"path={path} remote={remote} runner={runner}")
    urls = _run_git(
        runner, path, ["remote", "get-url", "--push", "--all", remote],
        timeout=_GIT_TIMEOUT_SECONDS,
    ).splitlines()
    result = hashlib.sha256(urls[0].encode()).hexdigest() if len(urls) == 1 else ""
    print(result)
    return result


def session_branch_start(git, branch: str) -> str:
    """Read the recorded commit from which the task branch was created.

    Parameters: git - local Git probe receiving arguments; branch - checked-out branch name.
    Returns: the creation commit or an empty string when the reflog cannot establish it.
    """
    print(f"git={git} branch={branch}")
    history = git("reflog", "show", "--format=%H%x09%gs", f"refs/heads/{branch}").splitlines()
    result = ""
    if history:
        start, _, action = history[-1].partition("\t")
        if action.startswith("branch: Created from "):
            result = start
    print(result)
    return result


def _session_owns_outgoing_range(git, branch: str, base: str, head: str) -> bool:
    """Check that the proposed branch review excludes unrelated commits.

    Parameters: git - local Git probe; branch - checked-out branch name;
        base - pinned review base commit; head - pinned task tip commit.
    Returns: whether all outgoing commits are on the task's first-parent history.
    """
    print(f"git={git} branch={branch} base={base} head={head}")
    start = session_branch_start(git, branch)
    result = False
    if start:
        task_commits = set(git(
            "rev-list", "--first-parent", "--ancestry-path", f"{start}..{head}",
        ).splitlines())
        outgoing = set(git("rev-list", f"{base}..{head}").splitlines())
        result = bool(outgoing) and outgoing <= task_commits
    print(result)
    return result


def build_session_review_candidates(paths, *, runner=subprocess.run, exact_checkout: bool = False) -> tuple[UnpushedPushCandidate, ...]:
    """Build committed review candidates for the selected terminal.

    Parameters: paths - checkout paths from ACC's session; runner - Git subprocess runner;
        exact_checkout - restrict branch reviews to the supplied checkout and its changes.
    Returns: ordered branch targets whose outgoing range and destination can be pinned.
    """
    print(f"paths={paths} runner={runner} exact_checkout={exact_checkout}")
    from .default_branch_review import build_default_review
    from .stack_review_policy import stack_review_required

    results = {}
    for raw_path in paths:
        path = _resolve_repo_dir(raw_path)
        if path is None:
            continue
        git = lambda *args: _run_git(runner, path, list(args), timeout=_GIT_TIMEOUT_SECONDS)
        head = git("rev-parse", "--verify", "HEAD^{commit}")
        primary = primary_review_checkout(path, runner=runner)
        if not primary or not head:
            continue
        if stack_review_required(primary):
            candidate = build_default_review(path, primary, runner=runner)
            if candidate is not None:
                results[path, candidate.branch_name] = candidate
            continue
        if not git("rev-list", "--max-count=1", head, "--not", "--remotes"):
            continue
        if path != primary and not exact_checkout:
            # Delivery may already have merged the task without removing its live checkout.
            try:
                merged = runner(
                    ["git", "merge-base", "--is-ancestor", head, "HEAD"],
                    cwd=primary, capture_output=True, check=False, timeout=_GIT_TIMEOUT_SECONDS,
                ).returncode == 0
            except (OSError, subprocess.SubprocessError):
                merged = False
            if merged:
                path = primary
        branch = git("branch", "--show-current")
        head = git("rev-parse", "--verify", "HEAD^{commit}")
        if not branch or not head or (path, branch) in results:
            continue
        targets = list_local_branch_push_targets(path, runner=runner, session_branch=branch)
        if not targets:
            continue
        target = targets[0]
        if target.review_base:
            base = git("rev-parse", "--verify", f"{target.review_base}^{{commit}}")
        else:
            base = ""
        fingerprint = _review_remote_fingerprint(path, target.remote_name, runner=runner)
        if not base or not fingerprint or head != git("rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}"):
            continue
        if exact_checkout and (path == primary or not _session_owns_outgoing_range(git, branch, base, head)):
            continue
        results[path, branch] = UnpushedPushCandidate(
            repo_path=path, project_name=Path(primary).name,
            identity=repo_display_identity(path, runner=runner),
            count=target.ahead, visibility="unknown", commits=target.commits,
            branch_name=branch, push_remote=target.remote_name, push_ref=target.remote_ref,
            review_base=base, behind=target.behind, require_current_branch=True,
            review_head=head, review_remote_fingerprint=fingerprint,
        )
    result = tuple(results.values())
    print(result)
    return result


def _session_push_rejection(candidate: UnpushedPushCandidate, *, runner) -> str:
    """Check that the branch and destination still match the approved review.

    Parameters: candidate - reviewed branch and destination; runner - Git subprocess runner.
    Returns: user-facing rejection, or an empty string when the approved push may proceed.
    """
    print(f"candidate={candidate} runner={runner}")
    result = ""
    if candidate.behind:
        result = "Update this branch from its push target before pushing."
    elif not all((candidate.review_head, candidate.branch_name, candidate.push_remote,
                  candidate.push_ref, candidate.review_remote_fingerprint)):
        result = "This branch has no pinned review and push target."
    else:
        branch, head = (_run_git(runner, candidate.repo_path, args, timeout=_GIT_TIMEOUT_SECONDS)
                        for args in (["branch", "--show-current"], ["rev-parse", "--verify", "HEAD^{commit}"]))
        if (branch, head) != (candidate.branch_name, candidate.review_head):
            result = "The branch changed. Open REVIEW again before pushing."
        elif _review_remote_fingerprint(candidate.repo_path, candidate.push_remote, runner=runner) != candidate.review_remote_fingerprint:
            result = "The push destination changed. Open REVIEW again before pushing."
    print(result)
    return result


def push_session_review_candidate(
    candidate: UnpushedPushCandidate,
    *,
    runner=subprocess.run,
) -> list[tuple[str, bool, str]]:
    """Publish exactly the commit approved in a session's purple reviewer.

    Parameters: candidate - reviewed checkout and pinned target; runner - Git subprocess runner.
    Returns: one push result containing target identity, success and detail.
    """
    print(f"candidate={candidate} runner={runner}")
    if candidate.delivery_repo:
        from .default_branch_review import push_default_review

        result = push_default_review(candidate, runner=runner)
        print(result)
        return result
    detail = _session_push_rejection(candidate, runner=runner)
    ok = False
    if not detail:
        try:
            completed = runner(
                ["git", "-c", "push.followTags=false", "push", "--no-force",
                 "--", candidate.push_remote, f"{candidate.review_head}:{candidate.push_ref}"],
                cwd=candidate.repo_path, capture_output=True, check=False,
                text=True, timeout=_PUSH_TIMEOUT_SECONDS,
            )
            ok = completed.returncode == 0
            detail = "ok" if ok else (completed.stderr or completed.stdout or "Git push failed").strip()[:300]
        except (OSError, subprocess.SubprocessError) as error:
            detail = f"Git push failed ({type(error).__name__})"
    result = [(candidate.push_key, ok, detail)]
    print(result if ok else [(candidate.push_key, False)])
    return result


def format_public_push_preview(candidates: Sequence[UnpushedPushCandidate]) -> str:
    """Format the centered public-push confirmation body.

    Each listed repo carries a colored private/public/unknown visibility
    indicator (via :func:`format_visibility_indicator`) so the user can see
    which remotes are public before confirming.

    Args:
        candidates: Repos that would be pushed (public and/or private mixed).

    Returns:
        Multi-line text listing each repo identity, colored visibility tag,
        and commit subjects, ending with enter-confirm / esc-cancel hints.
    """
    lines: list[str] = ["⚠ push unpushed commits to remote?"]
    for item in candidates:
        vis = format_visibility_indicator(item.visibility)
        lines.append(
            f"• {item.project_name} — {item.identity}{vis} ({item.count})"
        )
        if item.commits:
            for commit in item.commits:
                lines.append(f"    {commit.sha} {commit.subject}")
        else:
            lines.append(f"    ({item.count} commit(s); subjects unavailable)")
    lines.append("enter-confirm  esc-cancel")
    return "\n".join(lines)


def format_push_result_body(
    candidates: Sequence[UnpushedPushCandidate],
    results: Sequence[tuple[str, bool, str]],
) -> str:
    """Format the post-push popup listing what was pushed (and any failures).

    Args:
        candidates: Branch targets that were attempted (same order as planning).
        results: ``(candidate_key, ok, detail)`` rows from
            :func:`push_unpushed_repos`.

    Returns:
        Multi-line body for a dismissible green result popup. Includes project
        name, remote identity, colored private/public visibility indicator,
        commit subjects for successful pushes, and a short failure detail when
        a push did not complete.
    """
    by_path = {path: (ok, detail) for path, ok, detail in results}
    ok_count = sum(1 for _path, ok, _detail in results if ok)
    fail_count = len(results) - ok_count
    if fail_count == 0:
        header = f"✓ Pushed {ok_count} target(s)"
    elif ok_count == 0:
        header = f"✗ Push failed ({fail_count} target(s))"
    else:
        header = f"✓ Pushed {ok_count} ok, {fail_count} target(s) failed"
    lines: list[str] = [header]
    for item in candidates:
        ok, detail = by_path.get(item.push_key, (False, "not attempted"))
        vis = format_visibility_indicator(item.visibility)
        branch = f" · {item.branch_name}" if item.branch_name else ""
        target = f" → {item.display_target}" if item.branch_name else ""
        if ok:
            lines.append(
                f"• {item.project_name}{branch} — {item.identity}{target}{vis} "
                f"({item.count} commit(s))"
            )
            if item.commits:
                for commit in item.commits:
                    lines.append(f"    {commit.sha} {commit.subject}")
            else:
                lines.append(f"    ({item.count} commit(s))")
        else:
            short = (detail or "failed").replace("\n", " ").strip()
            if len(short) > 80:
                short = short[:77] + "…"
            lines.append(
                f"• {item.project_name}{branch} — {item.identity}{target}{vis} [failed]"
            )
            lines.append(f"    {short}")
    lines.append("any key-dismiss")
    return "\n".join(lines)


def push_unpushed_repos(
    candidates: Iterable[UnpushedPushCandidate],
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: float = _PUSH_TIMEOUT_SECONDS,
    logger: DebugLogger | None = None,
) -> list[tuple[str, bool, str]]:
    """Run ``git push`` for approved candidates from primary checkouts only.

    Parameters: candidates - approved candidates from primary checkouts;
        runner - injectable subprocess runner; timeout - per-repository timeout;
        logger - optional centralized logger.
    Returns: push result rows with key, success and detail.
    """
    print(f"candidates={candidates} runner={runner} timeout={timeout} logger={logger}")
    from .stack_review_policy import stack_review_required

    log = logger or DebugLogger()
    results: list[tuple[str, bool, str]] = []
    for item in candidates:
        path = item.repo_path
        if stack_review_required(path):
            results.append((item.push_key, False, "Use the session REVIEW to push this Mt_stack repository."))
            continue
        if item.behind > 0:
            detail = (
                f"{item.branch_name} is {item.behind} commit(s) behind its push target; "
                "update it before pushing."
            )
            log.log_entry(
                "project_unpushed.py:push_blocked_behind",
                path=path,
                branch=item.branch_name or "",
                behind=item.behind,
            )
            results.append((item.push_key, False, detail))
            continue
        primary = _is_primary_worktree(path, runner=runner, timeout=timeout)
        if not primary:
            detail = (
                "Pushing from linked worktrees is disabled. Use the primary "
                "project checkout."
            )
            log.log_entry(
                "project_unpushed.py:push_blocked_linked_worktree",
                path=path,
                branch=item.branch_name or "",
            )
            results.append((item.push_key, False, detail))
            continue
        if item.require_current_branch:
            current_branch = _run_git(
                runner, path, ["branch", "--show-current"], timeout=timeout
            )
            if not current_branch or current_branch != item.branch_name:
                detail = "The current branch changed after scanning. Use the push hotkey again."
                log.log_entry(
                    "project_unpushed.py:push_blocked_current_branch_changed",
                    path=path, branch=item.branch_name or "",
                    current_branch=current_branch,
                )
                results.append((item.push_key, False, detail))
                continue
        if item.branch_name:
            branch_ref = f"refs/heads/{item.branch_name}"
            branch_commit = _run_git(
                runner,
                path,
                ["rev-parse", "--verify", f"{branch_ref}^{{commit}}"],
                timeout=timeout,
            )
            if not branch_commit:
                detail = (
                    "The selected local branch no longer exists. Rescan before "
                    "pushing."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_stale_branch",
                    path=path,
                    branch=item.branch_name,
                    primary=primary,
                )
                results.append((item.push_key, False, detail))
                continue
            linked_branches = _linked_worktree_branches(
                path, runner=runner, timeout=timeout
            )
            if linked_branches is None:
                detail = (
                    "Cannot verify linked worktree ownership for this branch. "
                    "Rescan before pushing."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_unknown_worktree_state",
                    path=path,
                    branch=item.branch_name,
                )
                results.append((item.push_key, False, detail))
                continue
            if item.branch_name in linked_branches:
                detail = (
                    "This branch is checked out in a linked worktree, where "
                    "pushing is disabled."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_linked_worktree_branch",
                    path=path,
                    branch=item.branch_name,
                )
                results.append((item.push_key, False, detail))
                continue
            if not item.push_remote or not item.push_ref:
                detail = (
                    "The selected branch has no explicit remote target. "
                    "Rescan before pushing."
                )
                log.log_entry(
                    "project_unpushed.py:push_blocked_missing_target",
                    path=path,
                    branch=item.branch_name,
                )
                results.append((item.push_key, False, detail))
                continue
        log.log_entry(
            "project_unpushed.py:push_start",
            path=path,
            identity=item.identity,
            count=item.count,
            branch=item.branch_name or "",
            remote=item.push_remote or "",
            target=item.push_ref or "",
        )
        try:
            command = ["git", "push"]
            if item.branch_name and item.push_remote and item.push_ref:
                if item.set_upstream:
                    command.append("--set-upstream")
                command.extend((
                    item.push_remote,
                    f"refs/heads/{item.branch_name}:{item.push_ref}",
                ))
            result = runner(
                command,
                cwd=path,
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout,
            )
        except Exception as error:
            detail = str(error)
            log.log_entry(
                "project_unpushed.py:push_failed",
                path=path,
                branch=item.branch_name or "",
                error=detail,
            )
            results.append((item.push_key, False, detail))
            continue
        ok = result.returncode == 0
        detail = (
            (result.stderr or result.stdout or "").strip()[:300]
            if not ok
            else "ok"
        )
        log.log_entry(
            "project_unpushed.py:push_done",
            path=path,
            branch=item.branch_name or "",
            ok=ok,
            returncode=result.returncode,
        )
        results.append((item.push_key, ok, detail))
    print([(key, ok) for key, ok, _ in results])
    return results


class ProjectVisibilityCache:
    """TTL cache of GitHub private/public classification for project menus.

    Hotkey-thread callers use :meth:`get`, which **never** runs ``gh`` inline:
    a cold miss returns ``None`` and schedules a background classify; a stale
    entry returns the last known value and refreshes off-thread. Network work
    must never stall the evdev loop (same constraint as
    :class:`ProjectUnpushedCache`, but visibility is network-bound so there is
    no synchronous cold fill). Tests inject results with :meth:`put`.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _VISIBILITY_TTL_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create an empty visibility cache.

        Parameters: self - the cache; ttl_seconds - how long a classification
            stays fresh; runner - subprocess runner for gh; logger - debug
            logger, or None; on_update - callback after a classify stores a
            value, or None; thread_factory - worker starter, or None for a
            daemon thread.
        Returns: None.
        """
        print(
            f"self={object.__repr__(self)} ttl_seconds={ttl_seconds} "
            f"runner={runner} logger={logger} on_update={on_update} "
            f"thread_factory={thread_factory}"
        )
        self._ttl = max(float(ttl_seconds), 0.0)
        self._runner = runner
        self._logger = logger or DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._lock = threading.Lock()
        # path -> (visibility_or_None, computed_at_monotonic, refresh_in_flight)
        self._entries: dict[str, tuple[VisibilityKind | None, float, bool]] = {}
        print(None)

    def get(self, repo_path: str | Path | None) -> VisibilityKind | None:
        """Return cached visibility for ``repo_path`` without blocking on ``gh``.

        Args:
            repo_path: Project-tagged repository path, or ``None`` when the
                project has no path.

        Returns:
            ``"private"``, ``"public"``, or ``"unknown"`` when known; ``None``
            when the path is empty or classification has not completed yet.
        """
        key = self._normalize_key(repo_path)
        if key is None:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self._entries[key] = (None, 0.0, True)
                self._spawn_refresh(key)
                self._logger.log_entry(
                    "project_unpushed.py:visibility_cache_cold",
                    path=key,
                )
                return None
            visibility, computed_at, in_flight = entry
            age = now - computed_at
            stale = computed_at == 0.0 or age > self._ttl
            if not stale:
                return visibility
            if not in_flight:
                self._entries[key] = (visibility, computed_at, True)
                self._spawn_refresh(key)
                self._logger.log_entry(
                    "project_unpushed.py:visibility_cache_stale_refresh",
                    path=key,
                    age=round(age, 3),
                    last_visibility=visibility,
                )
            return visibility

    def peek(self, repo_path: str | Path | None) -> VisibilityKind | None:
        """Return the cached visibility without scheduling a refresh.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            Last known visibility or ``None``.
        """
        key = self._normalize_key(repo_path)
        if key is None:
            return None
        with self._lock:
            entry = self._entries.get(key)
            return None if entry is None else entry[0]

    def put(
        self,
        repo_path: str | Path,
        visibility: VisibilityKind | None,
    ) -> None:
        """Store a classification (tests, push-plan seeding, background worker).

        Args:
            repo_path: Repository path key.
            visibility: Classification result, or ``None`` when unavailable.
        """
        key = self._normalize_key(repo_path)
        if key is None:
            return
        with self._lock:
            self._entries[key] = (visibility, time.monotonic(), False)
        self._logger.log_entry(
            "project_unpushed.py:visibility_cache_put",
            path=key,
            visibility=visibility,
        )

    def prefetch(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Schedule classification for each non-empty path (hotkey-safe).

        Args:
            repo_paths: Project-tagged paths to warm; empties and duplicates
                are skipped. Each path uses :meth:`get` so already-fresh
                entries are left alone.
        """
        seen: set[str] = set()
        for repo_path in repo_paths:
            key = self._normalize_key(repo_path)
            if key is None or key in seen:
                continue
            seen.add(key)
            self.get(key)

    @staticmethod
    def _normalize_key(repo_path: str | Path | None) -> str | None:
        """Resolve ``repo_path`` to a stable cache key, or ``None`` if empty."""
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            return str(Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None

    def _spawn_refresh(self, key: str) -> None:
        """Start a worker that classifies ``key`` and stores the result.

        Parameters: self - the visibility cache; key - resolved repository path.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} key={key}")
        if self._thread_factory is not None:
            self._thread_factory(lambda: self._refresh_one(key))
            print(None)
            return
        worker = threading.Thread(
            target=self._refresh_one,
            args=(key,),
            name=f"project-visibility-{Path(key).name}",
            daemon=True,
        )
        worker.start()
        print(None)

    def _refresh_one(self, key: str) -> None:
        """Classify ``key`` via ``gh`` and update the cache entry."""
        visibility = classify_repo_visibility(
            key, runner=self._runner, logger=self._logger
        )
        with self._lock:
            self._entries[key] = (visibility, time.monotonic(), False)
        self._logger.log_entry(
            "project_unpushed.py:visibility_cache_refreshed",
            path=key,
            visibility=visibility,
        )
        callback = self._on_update
        if callback is not None:
            try:
                callback()
            except Exception as error:
                self._logger.log_entry(
                    "project_unpushed.py:visibility_cache_on_update_failed",
                    path=key,
                    error=str(error),
                )


class ProjectUnpushedCache:
    """TTL cache of project Git commit counts keyed by repository path.

    The browse-list footer uses :meth:`peek` plus :meth:`prime` so the first
    paint never runs Git on the hotkey thread (same contract as
    :class:`~src.notes.worktree_behind.WorktreeBehindCache`). :meth:`get` cold-
    fills synchronously when a caller asks for a cold value. Its default
    counter measures local-only commits; a caller can supply another Git count
    such as :func:`compute_off_main_count`. Stale entries return the last known
    value and refresh in the background.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _UNPUSHED_TTL_SECONDS,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        logger: DebugLogger | None = None,
        on_update: Callable[[], None] | None = None,
        thread_factory: Callable[[Callable[[], None]], None] | None = None,
        count_function: Callable[..., int | None] = compute_local_only_count,
        metric_name: str = "local_only",
    ) -> None:
        """Create an empty cache.

        Args:
            ttl_seconds: How long a successful lookup stays fresh.
            runner: Subprocess runner used for Git lookups (injectable).
            logger: Centralized debug logger; defaults to a private instance.
            on_update: Optional callback after a background refresh *changes* a
                stored count, so the overlay can repaint. Invoked off the
                caller's thread; must not block.
            thread_factory: Starts a background worker for a zero-argument
                callable. Defaults to a daemon :class:`threading.Thread`; tests
                pass ``lambda target: None`` to schedule without running Git.
            count_function: Git counter used to fill cache entries.
            metric_name: Label included in cache logs for this counter.
        """
        self._ttl = max(float(ttl_seconds), 0.0)
        self._runner = runner
        self._logger = logger or DebugLogger()
        self._on_update = on_update
        self._thread_factory = thread_factory
        self._count_function = count_function
        self._metric_name = str(metric_name)
        self._lock = threading.Lock()
        # path -> (count_or_None, computed_at_monotonic, refresh_in_flight)
        self._entries: dict[str, tuple[int | None, float, bool]] = {}

    def get(self, repo_path: str | Path | None) -> int | None:
        """Return the configured Git count for ``repo_path``, using the cache.

        A cold cache entry is filled with a short-timeout synchronous lookup so
        the first notes-list paint can show ``(N)`` without waiting for a later
        keystroke. Subsequent paints within the TTL return the stored value
        with no Git work. When an entry goes stale the last known value is
        returned immediately and a background worker refreshes it, so the
        hotkey thread is not blocked on multi-repo Git during navigation.

        Args:
            repo_path: Project-tagged repository path, or ``None`` when the
                project has no path.

        Returns:
            Configured commit count, or ``None`` when unavailable / pathless.
        """
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            key = str(Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                # Cold miss: compute once under a short timeout so the footer
                # can show brackets on the first open paint.
                pass
            else:
                count, computed_at, in_flight = entry
                age = now - computed_at
                stale = computed_at == 0.0 or age > self._ttl
                if not stale:
                    return count
                if not in_flight:
                    self._entries[key] = (count, computed_at, True)
                    self._spawn_refresh(key)
                    self._logger.log_entry(
                        "project_unpushed.py:cache_stale_refresh",
                        path=key,
                        age=round(age, 3),
                        last_count=count,
                    )
                return count
        # Cold path (no lock held during Git).
        count = self._count_function(key, runner=self._runner)
        with self._lock:
            self._entries[key] = (count, time.monotonic(), False)
        self._logger.log_entry(
            "project_unpushed.py:cache_cold_fill",
            path=key,
            count=count,
            metric=self._metric_name,
        )
        return count

    def peek(self, repo_path: str | Path | None) -> int | None:
        """Return the cached count without scheduling a refresh.

        Args:
            repo_path: Project-tagged repository path, or ``None``.

        Returns:
            Last known count or ``None``.
        """
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            key = str(Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None
        with self._lock:
            entry = self._entries.get(key)
            return None if entry is None else entry[0]

    def prime(self, repo_paths: Iterable[str | Path | None]) -> None:
        """Schedule background refreshes for missing or stale paths.

        Returns immediately; Git never runs on the caller thread. Duplicate
        paths and in-flight refreshes collapse to one worker.

        Args:
            repo_paths: Project-tagged paths about to be drawn. ``None`` and
                blank entries are ignored.
        """
        now = time.monotonic()
        stale: list[str] = []
        with self._lock:
            for repo_path in repo_paths:
                key = self._normalize_key(repo_path)
                if key is None:
                    continue
                entry = self._entries.get(key)
                if entry is None:
                    self._entries[key] = (None, 0.0, True)
                    stale.append(key)
                    continue
                count, computed_at, in_flight = entry
                if in_flight:
                    continue
                if computed_at != 0.0 and (now - computed_at) <= self._ttl:
                    continue
                self._entries[key] = (count, computed_at, True)
                stale.append(key)
        if stale:
            self._logger.log_entry(
                "project_unpushed.py:cache_prime",
                path_count=len(stale),
            )
        for key in stale:
            self._spawn_refresh(key)

    def put(self, repo_path: str | Path, count: int | None) -> None:
        """Store a computed count (used by tests and the background worker).

        Args:
            repo_path: Repository path key.
            count: Ahead count, or ``None`` when unavailable.
        """
        try:
            key = str(Path(str(repo_path)).expanduser().resolve(strict=False))
        except OSError:
            return
        with self._lock:
            self._entries[key] = (count, time.monotonic(), False)

    @staticmethod
    def _normalize_key(repo_path: str | Path | None) -> str | None:
        """Resolve ``repo_path`` to a stable cache key, or ``None`` if empty."""
        if repo_path is None:
            return None
        path_text = str(repo_path).strip()
        if not path_text:
            return None
        try:
            return str(Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return None

    def invalidate(
        self,
        repo_path: str | Path | None,
        *,
        recompute: bool = True,
    ) -> None:
        """Drop or refresh the cached count for ``repo_path`` after a push.

        Args:
            repo_path: Repository path to invalidate.
            recompute: When True (default), recompute immediately and store the
                new count so the footer updates without waiting for TTL. When
                False, only marks the entry stale for the next :meth:`get`.
        """
        if repo_path is None:
            return
        path_text = str(repo_path).strip()
        if not path_text:
            return
        try:
            key = str(Path(path_text).expanduser().resolve(strict=False))
        except OSError:
            return
        if recompute:
            count = self._count_function(key, runner=self._runner)
            with self._lock:
                self._entries[key] = (count, time.monotonic(), False)
            self._logger.log_entry(
                "project_unpushed.py:cache_invalidated_recompute",
                path=key,
                count=count,
                metric=self._metric_name,
            )
            return
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return
            count, _computed_at, _in_flight = entry
            self._entries[key] = (count, 0.0, False)
        self._logger.log_entry(
            "project_unpushed.py:cache_invalidated",
            path=key,
        )

    def _spawn_refresh(self, key: str) -> None:
        """Start a daemon worker that recomputes ``key`` and stores the result."""
        if self._thread_factory is not None:
            self._thread_factory(lambda: self._refresh_one(key))
            return
        worker = threading.Thread(
            target=self._refresh_one,
            args=(key,),
            name=f"project-unpushed-{Path(key).name}",
            daemon=True,
        )
        worker.start()

    def _refresh_one(self, key: str) -> None:
        """Compute the unpushed count for ``key`` and update the cache entry."""
        count = self._count_function(key, runner=self._runner)
        with self._lock:
            previous = self._entries.get(key)
            self._entries[key] = (count, time.monotonic(), False)
        changed = previous is None or previous[0] != count
        self._logger.log_entry(
            "project_unpushed.py:cache_refreshed",
            path=key,
            count=count,
            changed=changed,
            metric=self._metric_name,
        )
        if changed and self._on_update is not None:
            try:
                self._on_update()
            except Exception as error:  # pragma: no cover - defensive UI boundary
                self._logger.log_entry(
                    "project_unpushed.py:cache_on_update_failed",
                    path=key,
                    error=str(error),
                )


__all__ = [
    "LocalBranchPushTarget",
    "ProjectUnpushedCache",
    "ProjectVisibilityCache",
    "UnpushedCommit",
    "UnpushedPushCandidate",
    "UnpushedPushPlan",
    "VisibilityKind",
    "build_local_branch_push_plan",
    "build_unpushed_push_plan",
    "classify_repo_visibility",
    "compute_local_only_count",
    "compute_off_main_count",
    "compute_unpushed_count",
    "format_public_push_preview",
    "format_push_result_body",
    "list_local_branch_push_targets",
    "list_unpushed_commits",
    "parse_github_slug",
    "push_unpushed_repos",
    "repo_display_identity",
]
