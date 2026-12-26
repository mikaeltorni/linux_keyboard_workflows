"""Tests for test_project_workspaces: startup scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



def test_startup_claim_fires_once_per_boot(tmp_path):
    marker = tmp_path / "state" / "workspace-startup.json"

    assert claim_startup_open_for_boot(
        boot_id=lambda: "boot-aaa", marker_path=marker
    )
    assert not claim_startup_open_for_boot(
        boot_id=lambda: "boot-aaa", marker_path=marker
    )
    assert claim_startup_open_for_boot(
        boot_id=lambda: "boot-bbb", marker_path=marker
    )
    assert not claim_startup_open_for_boot(
        boot_id=lambda: "boot-bbb", marker_path=marker
    )




def test_startup_claim_refuses_without_boot_id_or_writable_marker(tmp_path):
    marker = tmp_path / "state" / "workspace-startup.json"

    assert not claim_startup_open_for_boot(boot_id=lambda: "", marker_path=marker)
    assert not marker.exists()

    blocked = tmp_path / "occupied"
    blocked.write_text("file, not a directory", encoding="utf-8")
    assert not claim_startup_open_for_boot(
        boot_id=lambda: "boot-ccc", marker_path=blocked / "marker.json"
    )
