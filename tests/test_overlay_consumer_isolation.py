"""Structural tests: overlay consumers use isolated helper subprocesses."""

import ast
import inspect
import textwrap
from unittest.mock import MagicMock, patch

import pytest

from src.feature_flags import (
    DEADLINE_NOTIFICATIONS,
    KITTY_OVERLAYS,
    NOTES_OVERLAY,
    SEQUENCE_OVERLAY,
    FeatureFlags,
)
from src.hotkey.event_router import EventRouter
from src.interceptor_builder import HotkeyInterceptorBuilder


def _source_calls_set_position(module_path: str, qualname: str) -> bool:
    """Return True when the named callable's source mentions set_position."""
    module = __import__(module_path, fromlist=[qualname.split(".")[-1]])
    obj = module
    for part in qualname.split("."):
        obj = getattr(obj, part)
    tree = ast.parse(textwrap.dedent(inspect.getsource(obj)))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "set_position":
                return True
    return False


def test_interceptor_builder_spawns_separate_overlay_per_consumer():
    """Each overlay consumer, including GitHub activity, gets its own controller."""
    controllers: list[MagicMock] = []

    def factory(**_kwargs):
        ctrl = MagicMock(name=f"overlay_{len(controllers)}")
        controllers.append(ctrl)
        return ctrl

    flags = FeatureFlags(
        {SEQUENCE_OVERLAY, KITTY_OVERLAYS, NOTES_OVERLAY, DEADLINE_NOTIFICATIONS}
    )
    builder = HotkeyInterceptorBuilder(feature_flags=flags)

    with patch(
        "src.interceptor_builder.build_overlay_controller",
        side_effect=factory,
    ):
        main = builder._build_overlay()
        daily = builder._build_daily_overlay(notes_store=MagicMock())
        deadline_notifier = builder._build_deadline_notifier(notes_store=MagicMock())
        workflow_notifier = builder._build_workflow_notifier(notes_store=MagicMock())
        github_notifier = builder._build_github_activity_notifier(
            notes_store=MagicMock(), sound_player=MagicMock()
        )

    assert len(controllers) == 5
    assert main is controllers[0]
    assert daily is controllers[1]
    assert deadline_notifier.overlay is controllers[2]
    assert workflow_notifier.overlay is controllers[3]
    assert github_notifier.overlay is controllers[4]
    assert github_notifier.overlay is not workflow_notifier.overlay


@pytest.mark.parametrize(
    "path,qualname",
    [
        ("src.hotkey.event_router", "EventRouter._start_capture"),
        ("src.hotkey.command_mode", "CommandModeController.enter"),
    ],
)
def test_section_capture_paths_never_call_set_position(path, qualname):
    assert _source_calls_set_position(path, qualname) is False


def test_start_capture_requests_centered_show():
    overlay = MagicMock()
    router = EventRouter(
        section_keycodes=[1],
        section_chars=[],
        bindings=[],
        translator=MagicMock(),
        overlay=overlay,
    )
    router._start_capture(keycode=1)
    overlay.show.assert_called_once_with("", centered=True)