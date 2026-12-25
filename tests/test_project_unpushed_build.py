"""Tests for test_project_unpushed: build scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests import github_stub
from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _github_checkout, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_build_plan_private_only_is_direct(tmp_path):
    private = tmp_path / "priv"
    _github_checkout(private, "git@github.com:acme/priv.git")
    github_stub.set_visibility("*=PRIVATE")

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if "log" in command:
            return CompletedProcess(
                command, 0, stdout="abc1234\tfix private\n", stderr=""
            )
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("PrivProj", str(private), 1)],
        runner=runner,
    )
    assert plan.gate == "private_direct"
    assert len(plan.candidates) == 1
    assert plan.candidates[0].visibility == "private"
    assert plan.candidates[0].identity == "acme/priv"




def test_build_plan_public_requires_preview_with_commits(tmp_path):
    public = tmp_path / "pub"
    _github_checkout(public, "https://github.com/acme/pub.git")
    github_stub.set_visibility("*=PUBLIC")

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if "log" in command:
            return CompletedProcess(
                command,
                0,
                stdout="deadbee\tfeat public\na11cafe\tchore docs\n",
                stderr="",
            )
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("PubProj", str(public), 2)],
        runner=runner,
    )
    assert plan.gate == "public_preview"
    assert plan.candidates[0].visibility == "public"
    assert plan.candidates[0].identity == "acme/pub"
    # list_unpushed_commits reverses log (newest-first) to oldest-first.
    subjects = [c.subject for c in plan.candidates[0].commits]
    assert subjects == ["chore docs", "feat public"] or subjects == [
        "feat public",
        "chore docs",
    ]
    preview = format_public_push_preview(plan.candidates)
    assert "acme/pub" in preview
    assert "PubProj" in preview
    assert "enter-confirm" in preview
    assert "esc-cancel" in preview




def test_build_plan_unknown_visibility_not_silent_private(tmp_path):
    mystery = tmp_path / "mystery"
    _github_checkout(mystery, "git@gitlab.com:acme/x.git")
    github_stub.set_visibility("")

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if "log" in command:
            return CompletedProcess(command, 0, stdout="a\tb\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("X", str(mystery), 1)],
        runner=runner,
    )
    assert plan.gate == "public_preview"
    assert plan.candidates[0].visibility == "unknown"




def test_build_plan_mixed_public_and_private_uses_preview(tmp_path):
    priv = tmp_path / "p"
    pub = tmp_path / "u"
    for repo in (priv, pub):
        _github_checkout(repo, f"git@github.com:acme/{repo.name}.git")
    github_stub.set_visibility("p=PRIVATE *=PUBLIC")

    def runner(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        if "log" in command:
            return CompletedProcess(command, 0, stdout="a\tb\n", stderr="")
        return CompletedProcess(command, 1, stdout="", stderr="")

    plan = build_unpushed_push_plan(
        [("P", str(priv), 1), ("U", str(pub), 2)],
        runner=runner,
    )
    assert plan.gate == "public_preview"
    assert {c.visibility for c in plan.candidates} == {"private", "public"}




def test_build_plan_skips_zero_and_missing_counts(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    plan = build_unpushed_push_plan(
        [
            ("A", str(repo), 0),
            ("B", str(repo), None),
            ("C", None, 3),
            ("D", "", 2),
        ],
        runner=lambda *a, **k: CompletedProcess(a[0] if a else [], 1, "", ""),
    )
    assert plan.gate == "nothing"
    assert plan.candidates == ()
