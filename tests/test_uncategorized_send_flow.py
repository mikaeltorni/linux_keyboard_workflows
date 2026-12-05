"""Alt+Enter "send anyway" and Alt+R "change folder" on the untagged prompt."""

from unittest.mock import ANY

import pytest
from evdev import ecodes

from src.hotkey import notes_mode
from src.notes import uncategorized_send as us
from tests.test_notes_mode import _event, _repo_controller


@pytest.fixture
def config_home(tmp_path, monkeypatch):
    """Point the remembered-folder settings file at a throwaway config dir."""
    config = tmp_path / "config"
    monkeypatch.setenv("PHRASE_AUTOMATION_CONFIG_DIR", str(config))
    return config


def _armed_controller(tmp_path, monkeypatch, *, home=None, **note_kwargs):
    """Return a controller sitting on the untagged-send confirmation prompt.

    Args:
        tmp_path: pytest temporary directory for the notes store and repos.
        monkeypatch: pytest patcher used to point ``$HOME`` at a sandbox.
        home: Optional home directory the prompt resolves ``~/projects`` from.
        note_kwargs: Extra metadata for the single note (e.g. ``agent_harness``
            / ``agent_model``) so tests can arm a preconfigured note.
    """
    controller, overlay, store, launcher, root = _repo_controller(
        tmp_path, notes=() if note_kwargs else ["ship it"]
    )
    if note_kwargs:
        store.add("ship it", **note_kwargs)
    store.add_project("api", (1, 2, 3))
    monkeypatch.setenv("HOME", str(home if home is not None else tmp_path / "home"))
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller._pending_agent_untagged is not None
    return controller, overlay, store, launcher, root


def test_prompt_shows_default_projects_folder(tmp_path, monkeypatch, config_home):
    """~/projects with a repo in it is offered as the send target."""
    home = tmp_path / "home"
    (home / "projects" / "app" / ".git").mkdir(parents=True)
    controller, overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch, home=home
    )
    line = controller._agent_untagged_confirmation_line()
    assert str(home / "projects") in line
    assert "alt+enter-send here" in line
    assert "alt+r-change folder" in line


def test_prompt_asks_to_choose_when_no_folder_is_known(
    tmp_path, monkeypatch, config_home
):
    """No ~/projects repos and nothing remembered: the prompt says so."""
    controller, _overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch
    )
    assert "choose a folder" in controller._agent_untagged_confirmation_line()


def test_alt_enter_sends_to_folder_skipping_the_project_picker(
    tmp_path, monkeypatch, config_home
):
    """Alt+Enter launches in the resolved folder instead of picking a project."""
    home = tmp_path / "home"
    (home / "projects" / "app" / ".git").mkdir(parents=True)
    controller, _overlay, _store, launcher, _root = _armed_controller(
        tmp_path, monkeypatch, home=home
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)
    assert controller._pending_agent_untagged is None
    assert controller.mode == "agent"
    assert controller._agent_stage == "cli"  # project picker skipped
    assert controller._agent_path == str(home / "projects")
    # Confirming the first row of each remaining stage (CLI, model, effort)
    # launches the agent in that folder without ever asking for a project.
    for _ in range(4):
        if launcher.called:
            break
        controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    launcher.assert_called_once_with(ANY, str(home / "projects"), ANY)


def test_alt_enter_launches_a_configured_note_without_asking_for_a_model(
    tmp_path, monkeypatch, config_home
):
    """A note carrying harness/model/effort launches straight from Alt+Enter."""
    home = tmp_path / "home"
    (home / "projects" / "app" / ".git").mkdir(parents=True)
    controller, _overlay, _store, launcher, _root = _armed_controller(
        tmp_path,
        monkeypatch,
        home=home,
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)
    launcher.assert_called_once_with(ANY, str(home / "projects"), ANY)
    # No menu stage is left standing: the browse view comes back immediately.
    assert controller.mode == "view"
    assert controller._pending_agent_untagged is None


def test_plain_enter_still_opens_the_project_picker(
    tmp_path, monkeypatch, config_home
):
    """Without Alt the confirmation keeps its original project-picker route."""
    home = tmp_path / "home"
    (home / "projects" / "app" / ".git").mkdir(parents=True)
    controller, _overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch, home=home
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert controller.mode == "agent"
    assert controller._agent_stage == "project"


def test_alt_enter_without_folder_opens_the_picker_window(
    tmp_path, monkeypatch, config_home
):
    """Nothing known yet: Alt+Enter asks for a folder and remembers it."""
    controller, _overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch
    )
    chosen = tmp_path / "picked"
    chosen.mkdir()
    monkeypatch.setattr(
        notes_mode.uncategorized_send, "choose_folder_dialog",
        lambda **kwargs: str(chosen),
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)
    assert controller._agent_stage == "cli"
    assert controller._agent_path == str(chosen)
    assert us.read_uncategorized_folder() == str(chosen)


def test_alt_enter_cancelled_picker_keeps_the_prompt(
    tmp_path, monkeypatch, config_home
):
    """Closing the folder window leaves the confirmation standing, not a send."""
    controller, overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch
    )
    monkeypatch.setattr(
        notes_mode.uncategorized_send, "choose_folder_dialog", lambda **kwargs: None
    )
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)
    assert controller._pending_agent_untagged is not None
    assert controller.mode == "view"


def test_alt_r_changes_and_remembers_the_folder(tmp_path, monkeypatch, config_home):
    """Alt+R re-picks the target folder; the prompt and the settings follow."""
    home = tmp_path / "home"
    (home / "projects" / "app" / ".git").mkdir(parents=True)
    controller, _overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch, home=home
    )
    chosen = tmp_path / "elsewhere"
    chosen.mkdir()
    monkeypatch.setattr(
        notes_mode.uncategorized_send, "choose_folder_dialog",
        lambda **kwargs: str(chosen),
    )
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), alt_down=True)
    assert controller._pending_agent_untagged is not None  # prompt stays up
    assert str(chosen) in controller._agent_untagged_confirmation_line()
    assert us.read_uncategorized_folder() == str(chosen)
    # The next Alt+Enter uses the newly remembered folder.
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set(), alt_down=True)
    assert controller._agent_path == str(chosen)


def test_remembered_folder_survives_a_new_controller(
    tmp_path, monkeypatch, config_home
):
    """The folder is program-remembered: a fresh session offers it again."""
    us.write_uncategorized_folder(str(tmp_path))
    controller, _overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch
    )
    assert str(tmp_path) in controller._agent_untagged_confirmation_line()


def test_alt_r_cancelled_keeps_the_previous_folder(
    tmp_path, monkeypatch, config_home
):
    """Cancelling the Alt+R window does not clear the remembered folder."""
    us.write_uncategorized_folder(str(tmp_path))
    controller, _overlay, _store, _launcher, _root = _armed_controller(
        tmp_path, monkeypatch
    )
    monkeypatch.setattr(
        notes_mode.uncategorized_send, "choose_folder_dialog", lambda **kwargs: None
    )
    controller.handle(_event(ecodes.KEY_R), shift_down=set(), alt_down=True)
    assert us.read_uncategorized_folder() == str(tmp_path)
    assert str(tmp_path) in controller._agent_untagged_confirmation_line()


def test_esc_still_cancels_the_untagged_send(tmp_path, monkeypatch, config_home):
    """Esc keeps its cancel meaning with the new Alt routes in place."""
    controller, _overlay, _store, launcher, _root = _armed_controller(
        tmp_path, monkeypatch
    )
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    assert controller._pending_agent_untagged is None
    assert controller.mode == "view"
    launcher.assert_not_called()
