"""Shared helpers for tests/test_default_branch_review_*.py (split from tests/test_default_branch_review.py)."""



from pathlib import Path



import pytest



from src.code_review.repository import GitReviewRepository


from src.notes.project_unpushed import build_session_review_candidates, push_session_review_candidate


from tests.test_acc_terminal_review import _git




@pytest.fixture
def deliveries(tmp_path, monkeypatch):
    """Create one stack repository with two independent worktree deliveries.

    Parameters: tmp_path - isolated workspace; monkeypatch - environment isolation.
    Returns: the primary, remote and two linked worktrees and the merge tips.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"managed"}]')
    primary, remote, earlier, later = (
        tmp_path / name for name in ("managed", "remote", "earlier", "later")
    )
    primary.mkdir()
    remote.mkdir()
    _git(primary, "init", "-b", "master")
    _git(remote, "init", "--bare", "-b", "master")
    _git(primary, "config", "user.name", "Test")
    _git(primary, "config", "user.email", "test@example.com")
    _git(primary, "commit", "--allow-empty", "-m", "base")
    _git(primary, "remote", "add", "origin", str(remote))
    _git(primary, "push", "-u", "origin", "master")
    _git(primary, "remote", "set-head", "origin", "master")
    base = _git(primary, "rev-parse", "HEAD")
    for linked in (earlier, later):
        _git(primary, "worktree", "add", "-b", linked.name, str(linked))
        (linked / f"{linked.name}.txt").write_text(f"{linked.name} change\n")
        _git(linked, "add", ".")
        _git(linked, "commit", "-m", f"{linked.name} change")
    _git(primary, "merge", "--no-ff", "earlier")
    earlier_merge = _git(primary, "rev-parse", "HEAD")
    _git(primary, "merge", "--no-ff", "later")
    later_merge = _git(primary, "rev-parse", "HEAD")
    result = primary, remote, earlier, later, base, earlier_merge, later_merge
    print(result)
    return result
