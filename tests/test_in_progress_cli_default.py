"""Tests for test_in_progress_cli: default scenarios (moved from tests/test_in_progress_cli.py)."""
from __future__ import annotations

from tests.test_in_progress_cli_support import *  # noqa: F401,F403
from tests.test_in_progress_cli_support import _ReloadLogger, _seed_project  # noqa: F401



def test_default_prompt_project_identifier_prefers_gtk_dialog(monkeypatch):
    """Default prompt uses the always-on-top GTK dialog first."""
    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: "kwad",
    )
    monkeypatch.setattr(
        in_progress_cli,
        "_zenity_project_identifier_dialog",
        lambda path, suggested: (_ for _ in ()).throw(AssertionError("zenity")),
    )
    assert (
        in_progress_cli._default_prompt_project_identifier(
            "/home/mk/projects/webar-demo", "webar-demo"
        )
        == "kwad"
    )




def test_default_prompt_project_identifier_falls_back_to_zenity(monkeypatch):
    """When GTK cannot start, Zenity entry is used and stays until Enter/cancel."""
    calls: list[list[str]] = []

    class _Result:
        returncode = 0
        stdout = "WebAR\n"

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return _Result()

    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: (_ for _ in ()).throw(RuntimeError("no gtk")),
    )
    monkeypatch.setattr(in_progress_cli.subprocess, "run", fake_run)

    got = in_progress_cli._default_prompt_project_identifier(
        "/home/mk/projects/webar-demo", "webar-demo"
    )

    assert got == "WebAR"
    assert calls and calls[0][0] == "zenity"
    assert "--entry" in calls[0]
    assert any(part.startswith("--entry-text=webar-demo") for part in calls[0])




def test_default_prompt_project_identifier_cancel_returns_none(monkeypatch):
    """Cancel fails closed without a project name."""
    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: None,
    )
    assert (
        in_progress_cli._default_prompt_project_identifier("/tmp/x", "x") is None
    )




def test_default_prompt_enables_keyboard_passthrough(monkeypatch):
    """Dialog open sets pass-through so the interceptor does not steal keys."""
    states: list[str] = []

    monkeypatch.setattr(
        in_progress_cli,
        "enable_keyboard_passthrough",
        lambda: states.append("on"),
    )
    monkeypatch.setattr(
        in_progress_cli,
        "disable_keyboard_passthrough",
        lambda: states.append("off"),
    )
    monkeypatch.setattr(
        in_progress_cli,
        "_gtk_project_identifier_dialog",
        lambda path, suggested: "kwad",
    )

    assert (
        in_progress_cli._default_prompt_project_identifier("/tmp/p", "p") == "kwad"
    )
    assert states == ["on", "off"]




def test_default_project_display_name_pascal_cases_tokens():
    """Folder basenames become PascalCase display names for new projects."""
    assert in_progress_cli.default_project_display_name("prompt_challenge_generator") == (
        "PromptChallengeGenerator"
    )
    assert in_progress_cli.default_project_display_name("ARC-AGI-3-Agents") == "ArcAgi3Agents"
    assert in_progress_cli.default_project_display_name("pxpipe") == "Pxpipe"
    assert in_progress_cli.default_project_display_name(
        "FluxImageGenerationAgentSystem"
    ) == "FluxImageGenerationAgentSystem"
