"""Release imports in scoped completion and committed review."""

from dataclasses import replace
import subprocess

import pytest

from src.code_review.local_range import local_range
from src.code_review.progress import patch_inventory
from src.code_review.repository import GitReviewRepository
from tests.test_acc_terminal_review import _git
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review import deliveries


@pytest.mark.parametrize("kind", ["only", "mixed", "unknown", "side", "older"])
def test_session_release(deliveries, tmp_path, kind):
    """Keep local work visible in both review modes after a fetched release merge.
    Parameters: deliveries - Git repositories; tmp_path - isolated checkout parent; kind - merge layout.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path} kind={kind}")
    primary = deliveries[0]
    task = tmp_path / "task"
    git = lambda *args: _git(primary, *args)
    fork = "master"
    if kind in ("side", "older"):
        git("switch", "-c", "prior")
        (primary / "prior").write_text("prior branch work\n")
        git("add", "prior")
        git("commit", "-m", "prior")
        git("switch", "master")
        fork = "prior"
    git("worktree", "add", "-b", "task", str(task), fork)
    git("switch", "-c", "vendor")
    (primary / "vendor").write_text("one\ntwo\n")
    git("add", "vendor")
    git("commit", "-m", "release")
    if kind != "unknown":
        git("update-ref", "refs/remotes/upstream/releases/v1", "HEAD")
    git("switch", "master")
    if kind == "side":
        git("merge", "--no-ff", "vendor", "-m", "import")
    _git(task, "merge", "--no-ff", "vendor", "-m", "import")
    if kind == "mixed":
        (task / "local").write_text("ours\n")
        _git(task, "add", "local")
        _git(task, "commit", "-m", "custom")
    if kind not in ("side", "older"):
        git("merge", "--no-ff", "task", "-m", "delivery")
    expected = {"mixed": ["local"], "unknown": ["vendor"]}.get(kind, [])
    review, overlay, _, _, _, completed = _controller(tmp_path)
    review.repository = GitReviewRepository()
    candidate = local_range(str(task), subprocess.run)
    review.open_for_unpushed_project(candidate, on_push=pytest.fail, on_reviewed=pytest.fail, on_close=lambda: None)
    assert [file.path for file in review.workspace.files] == expected
    assert patch_inventory(candidate, subprocess.run)[1] == tuple(expected)
    review.close()
    if kind == "mixed":
        (task / "dirty").write_text("unsaved\n")
        expected = ["dirty", "local"]
    session = replace(review.session_provider()[0], tmux_name="acc-release", review_worktrees=(str(task),))
    review.session_provider = lambda: [session]
    review.open_for_title("acc-release", tmux_name="acc-release")
    assert [file.path for file in review.workspace.files] == expected
    assert not completed
    print(None)
