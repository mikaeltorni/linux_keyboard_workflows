"""Tests for test_project_unpushed: format scenarios (moved from tests/test_project_unpushed.py)."""
from __future__ import annotations

from tests.test_project_unpushed_support import *  # noqa: F401,F403
from tests.test_project_unpushed_support import _candidate, _git_runner, _init_local_branch_repo, _init_repo_with_upstream, _visibility_only_runner  # noqa: F401



def test_format_push_result_body_lists_pushed_commits():
    """Success body names the project, identity, subjects, and dismiss hint."""
    candidate = UnpushedPushCandidate(
        project_name="Rocket",
        identity="acme/rocket",
        repo_path="/repos/rocket",
        count=2,
        visibility="private",
        commits=(
            UnpushedCommit(sha="aaa1111", subject="feat lander"),
            UnpushedCommit(sha="bbb2222", subject="fix thrusters"),
        ),
    )
    body = format_push_result_body(
        [candidate],
        [("/repos/rocket", True, "ok")],
    )
    assert "Pushed" in body
    assert "Rocket" in body
    assert "acme/rocket" in body
    assert "feat lander" in body
    assert "fix thrusters" in body
    assert "any key-dismiss" in body




def test_format_push_result_body_reports_failures():
    candidate = UnpushedPushCandidate(
        project_name="Broken",
        identity="acme/broken",
        repo_path="/repos/broken",
        count=1,
        visibility="private",
        commits=(UnpushedCommit(sha="ccc3333", subject="wip"),),
    )
    body = format_push_result_body(
        [candidate],
        [("/repos/broken", False, "rejected non-fast-forward")],
    )
    assert "failed" in body.lower()
    assert "Broken" in body
    assert "non-fast-forward" in body
    assert "any key-dismiss" in body




def test_format_public_push_preview_embeds_colored_visibility():
    """Preview lists private/public/unknown labels with distinct FG markers."""
    candidates = (
        _candidate(name="Priv", identity="acme/priv", path="/p", visibility="private"),
        _candidate(
            name="Pub",
            identity="acme/pub",
            path="/u",
            visibility="public",
            count=2,
            subjects=("a", "b"),
        ),
        _candidate(
            name="Mystery",
            identity="acme/x",
            path="/x",
            visibility="unknown",
        ),
    )
    preview = format_public_push_preview(candidates)
    assert "[private]" in preview
    assert "[public]" in preview
    assert "[unknown]" in preview
    assert PRIVATE_VIS_FG_MARKER in preview
    assert PUBLIC_VIS_FG_MARKER in preview
    assert UNKNOWN_VIS_FG_MARKER in preview
    # Shared helper is the single source of the colored fragment.
    assert format_visibility_indicator("private") in preview
    assert format_visibility_indicator("public") in preview
    assert format_visibility_indicator("unknown") in preview
    assert "Priv" in preview and "Pub" in preview and "Mystery" in preview
    assert "enter-confirm" in preview

    plain, markup = notes_overlay_markup(preview)
    assert "[private]" in plain and "[public]" in plain and "[unknown]" in plain
    assert PRIVATE_VIS_FG_MARKER not in plain
    assert (
        f'<span foreground="{PRIVATE_VIS_TEXT_COLOR}">[private]</span>' in markup
    )
    assert (
        f'<span foreground="{PUBLIC_VIS_TEXT_COLOR}">[public]</span>' in markup
    )
    assert PRIVATE_VIS_TEXT_COLOR != PUBLIC_VIS_TEXT_COLOR




def test_format_push_result_body_embeds_colored_visibility():
    """Success and failure result rows carry the same visibility indicators."""
    private = _candidate(
        name="Priv",
        identity="acme/priv",
        path="/repos/priv",
        visibility="private",
        subjects=("land",),
    )
    public = _candidate(
        name="Pub",
        identity="acme/pub",
        path="/repos/pub",
        visibility="public",
        subjects=("oops",),
    )
    body = format_push_result_body(
        [private, public],
        [("/repos/priv", True, "ok"), ("/repos/pub", False, "rejected")],
    )
    assert "[private]" in body
    assert "[public]" in body
    assert format_visibility_indicator("private") in body
    assert format_visibility_indicator("public") in body
    assert "Priv" in body and "Pub" in body
    assert "failed" in body.lower()
    assert "any key-dismiss" in body

    plain, markup = notes_overlay_markup(body)
    assert "[private]" in plain and "[public]" in plain
    assert (
        f'<span foreground="{PRIVATE_VIS_TEXT_COLOR}">[private]</span>' in markup
    )
    assert (
        f'<span foreground="{PUBLIC_VIS_TEXT_COLOR}">[public]</span>' in markup
    )
