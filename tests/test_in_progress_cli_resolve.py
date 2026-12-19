"""Tests for test_in_progress_cli: resolve scenarios (moved from tests/test_in_progress_cli.py)."""
from __future__ import annotations

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401



def test_resolve_project_dir_prefers_the_tmux_active_worktree(tmp_path, monkeypatch):
    """Machine commands and their logs share the worktree selected by the app."""
    stale_root = tmp_path / "stale"
    active_root = tmp_path / "active"
    monkeypatch.setenv("PHRASE_AUTOMATION_PROJECT_DIR", str(stale_root))
    monkeypatch.setattr(
        in_progress_cli,
        "_tmux_active_project_dir",
        lambda: active_root,
    )

    assert in_progress_cli.resolve_project_dir() == active_root.resolve()




def test_resolve_project_dir_canonicalizes_a_worktree_package_checkout(
    tmp_path, monkeypatch
):
    """A ``pa`` installed from a linked worktree still writes the live notes.

    The editable console script is pinned to whatever checkout it was installed
    from. When that is a linked git worktree, the package-location fallback used
    to resolve the worktree root, so terminal ``ca``/``cca`` launches registered
    their in-progress note in the worktree's ``.notes-session`` document — the
    running app never saw it.
    """
    canonical = tmp_path / "phrase_automation"
    worktree = tmp_path / ".worktrees" / "phrase_automation-wt-old"
    canonical.mkdir(parents=True)
    worktree.mkdir(parents=True)
    monkeypatch.delenv("PHRASE_AUTOMATION_PROJECT_DIR", raising=False)
    monkeypatch.setattr(in_progress_cli, "_tmux_active_project_dir", lambda: None)
    monkeypatch.setattr(in_progress_cli, "_package_checkout_root", lambda: worktree)
    monkeypatch.setattr(
        in_progress_cli,
        "_git_common_root",
        lambda path: canonical if path == worktree else None,
    )

    assert in_progress_cli.resolve_project_dir() == canonical.resolve()




def test_resolve_project_dir_keeps_the_package_checkout_outside_git(
    tmp_path, monkeypatch
):
    """Without git metadata the package checkout stays the resolved root."""
    checkout = tmp_path / "phrase_automation"
    checkout.mkdir(parents=True)
    monkeypatch.delenv("PHRASE_AUTOMATION_PROJECT_DIR", raising=False)
    monkeypatch.setattr(in_progress_cli, "_tmux_active_project_dir", lambda: None)
    monkeypatch.setattr(in_progress_cli, "_package_checkout_root", lambda: checkout)
    monkeypatch.setattr(in_progress_cli, "_git_common_root", lambda path: None)

    assert in_progress_cli.resolve_project_dir() == checkout.resolve()




def test_resolve_project_dir_still_honors_an_explicit_env_root(tmp_path, monkeypatch):
    """An explicit ``PHRASE_AUTOMATION_PROJECT_DIR`` is never canonicalized."""
    chosen = tmp_path / ".worktrees" / "phrase_automation-wt-active"
    chosen.mkdir(parents=True)
    monkeypatch.setenv("PHRASE_AUTOMATION_PROJECT_DIR", str(chosen))
    monkeypatch.setattr(in_progress_cli, "_tmux_active_project_dir", lambda: None)
    monkeypatch.setattr(
        in_progress_cli,
        "_git_common_root",
        lambda path: tmp_path / "phrase_automation",
    )

    assert in_progress_cli.resolve_project_dir() == chosen.resolve()
