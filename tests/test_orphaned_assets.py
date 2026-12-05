"""Regression tests that leftover goal-harness assets stay gone.

configs/monkeytype was an unused PWA dump. scripts/verify_goal_deliverable.sh
and scripts/verify_workspace_monitor_tile.sh were one-off goal gates that
hardcoded other sessions' scratch directories and a deleted hotkey helper.
"""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_orphaned_monkeytype_config_is_absent() -> None:
    """Unused Monkeytype PWA dump must not be committed."""
    assert not (ROOT / "configs" / "monkeytype").exists()


def test_leftover_goal_verify_scripts_are_absent() -> None:
    """Prior-goal scratch verify scripts must not remain in tree."""
    scripts = ROOT / "scripts"
    assert not (scripts / "verify_goal_deliverable.sh").exists()
    assert not (scripts / "verify_workspace_monitor_tile.sh").exists()
    installer = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "verify_goal_deliverable.sh" not in installer
    assert "verify_workspace_monitor_tile.sh" not in installer
    assert "configs/monkeytype" not in installer


def test_readme_does_not_claim_stale_numbered_chain() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Part of Desktop Setup Chain" not in readme
    assert "linux_installations_setup` — Base packages" not in readme
    assert "Setup-chain membership" in readme
