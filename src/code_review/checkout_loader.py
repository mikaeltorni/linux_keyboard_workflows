"""Load several review checkouts at once without sharing controller state."""

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial
from dataclasses import replace
from pathlib import Path
import subprocess

from ..notes.git_scan_cache import scan_runner
from .models import ReviewWorkspace
from .progress import walkthrough_range
from .review_map import file_deltas, visual_rows

# Each load mostly waits on Git subprocesses; the bound keeps disk and CPU use fair.
MAX_CHECKOUT_LOADERS = 8


def load_concurrently(
    paths: Sequence[Path], load: Callable[[Path], ReviewWorkspace], wanted: Callable[[], bool],
) -> Iterator[tuple[Path, ReviewWorkspace | None]]:
    """Yield each checkout on the calling thread as soon as its load finishes.

    Parameters: paths - checkouts to load; load - thread-safe loader that takes no caller lock;
        wanted - whether the results are still needed.
    Returns: an iterator of paths with their workspace, or None when that load failed.
    """
    print(f"paths={paths} load={load} wanted={wanted}")
    if paths and wanted():
        pool = ThreadPoolExecutor(
            max_workers=min(MAX_CHECKOUT_LOADERS, len(paths)), thread_name_prefix="review-checkout",
        )
        try:
            loads = {pool.submit(load, path): path for path in paths}
            for finished in as_completed(loads):
                if not wanted():
                    break
                workspace = None if finished.exception() else finished.result()
                yield loads[finished], workspace
        finally:
            # A closed review drops queued loads; only those already running finish.
            pool.shutdown(cancel_futures=True)
    print(None)


def load_patch(repository, candidate):
    """Read the exact committed range used by the viewer and the checklist.
    Parameters: repository - Git reader; candidate - pinned patch or local range.
    Returns: requested root and its committed diff.
    """
    print(f"repository={object.__repr__(repository)} candidate={candidate.repo_path}")

    requested = Path(candidate.repo_path).resolve()
    base, head, count = walkthrough_range(candidate)
    workspace = repository.load_unpushed_workspace(
        requested, branch=candidate.branch_name, base_ref=base, **({"head_ref": head} if head else {}),
    )
    if getattr(candidate, "walkthrough", None):
        workspace = replace(workspace, local_commits=count)
    print(f"requested={requested} workspace={workspace.root} files={len(workspace.files)}")
    return requested, workspace


def scan_patch_rows(review, generation):
    """Fill in unloaded committed checklists after painting the selected diff.
    Parameters: review - controller owning the current plan; generation - original load request.
    Returns: None.
    """
    print(f"review={object.__repr__(review)} generation={generation}")

    wanted = lambda: review.active and review._generation == generation
    with review._lock:
        plan = review._session_plan
        if not wanted() or not plan or len(plan.patches) < 2:
            print(None)
            return
        pending = {key: patch for key, patch in zip(plan.sidebar_paths(), plan.patches)
                   if patch is not plan.patches[plan.index] and patch.changes is None}
    load = lambda key: load_patch(review.repository, pending[key].candidate)[1]
    for key, workspace in load_concurrently(tuple(pending), load, wanted):
        details = file_deltas(workspace, visual_rows)
        with review._lock:
            if wanted() and plan is review._session_plan:
                patch = pending[key]
                patch.changes = details
                if workspace:
                    patch.paths = tuple(file.path for file in workspace.files)
                review._present()
    print(None)


def target_resolver(build):
    """Bind one load's target lookup to the answers background preparation already read.

    Approval and publishing recheck their target with an uncached runner.
    Parameters: build - session candidate builder accepting a Git runner.
    Returns: a lookup taking checkout paths; create a new one for every load.
    """
    print(f"build={build}")
    result = partial(build, runner=scan_runner(subprocess.run))
    print(result)
    return result
