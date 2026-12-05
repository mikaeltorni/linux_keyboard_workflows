"""Tests for the §e saved-command search overlay."""

from __future__ import annotations

import threading
from unittest.mock import MagicMock

from evdev import ecodes

from src.saved_command_store import SavedCommandStore
from src.hotkey.saved_command_search_mode import SavedCommandSearchModeController


def _event(code, value=1):
    event = MagicMock()
    event.type = ecodes.EV_KEY
    event.code = code
    event.value = value
    return event


def _controller(tmp_path):
    store = SavedCommandStore(tmp_path / "saved_commands.json")
    store.save("npx run dev", scope="project", project_path="/projects/web", now=10)
    store.save("npx test", scope="project", project_path="/projects/web", now=20)
    store.save("npm run dev", scope="project", project_path="/projects/web", now=30)
    store.save("sudo bash install.sh", scope="project", project_path="/projects/web", now=40)
    store.save("sudo apt update", scope="global", now=50)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = {
        ecodes.KEY_D: "d",
        ecodes.KEY_N: "n",
        ecodes.KEY_P: "p",
        ecodes.KEY_S: "s",
        ecodes.KEY_U: "u",
        ecodes.KEY_X: "x",
    }.get
    translator.keycode_to_shifted_char.return_value = None
    overlay = MagicMock()
    controller = SavedCommandSearchModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        project_path_resolver=lambda: "/projects/web",
    )
    return controller, store, overlay


def _finish_resolution(controller):
    assert controller._resolution_thread is not None
    controller._resolution_thread.join(timeout=1)


def test_prefetched_project_list_is_visible_immediately_on_enter(tmp_path):
    """§e should render the current project's full list without another keypress."""
    controller, _, overlay = _controller(tmp_path)
    controller.prepare()
    _finish_resolution(controller)

    controller.enter()

    rendered = overlay.update.call_args[0][0]
    assert "npx run dev" in rendered
    assert "sudo bash install.sh" in rendered
    assert "resolving focused project" not in rendered


def test_active_overlay_refreshes_when_project_resolution_finishes(tmp_path):
    """A slower cwd lookup must publish the list without waiting for another key."""
    release_resolution = threading.Event()
    controller, _, overlay = _controller(tmp_path)

    def resolve_after_release():
        release_resolution.wait(timeout=1)
        return "/projects/web"

    controller.project_path_resolver = resolve_after_release
    controller.prepare()
    controller.enter()
    assert "resolving focused project" in overlay.update.call_args[0][0]

    release_resolution.set()
    _finish_resolution(controller)

    rendered = overlay.update.call_args[0][0]
    assert "npx run dev" in rendered
    assert "resolving focused project" not in rendered


def test_query_filters_commands_by_substring_and_shows_last_use_age(tmp_path):
    """§enpx should display npx commands for the focused project only."""
    controller, store, overlay = _controller(tmp_path)
    store.record_use("npx test", scope="project", project_path="/projects/web")
    controller.enter()
    _finish_resolution(controller)
    for keycode in (ecodes.KEY_N, ecodes.KEY_P, ecodes.KEY_X):
        controller.handle(_event(keycode), shift_down=set(), ctrl_down=False, caps_lock=False)

    rendered = overlay.update.call_args[0][0]
    assert "npx run dev" in rendered
    assert "npx test" in rendered
    assert "npm run dev" not in rendered
    assert "ago" in rendered


def test_sud_query_lists_project_and_global_sudo_commands(tmp_path):
    """§esud should find all visible commands containing the sudo fragment."""
    controller, _, overlay = _controller(tmp_path)
    controller.prepare()
    _finish_resolution(controller)
    controller.enter()
    for keycode in (ecodes.KEY_S, ecodes.KEY_U, ecodes.KEY_D):
        controller.handle(_event(keycode), shift_down=set(), ctrl_down=False, caps_lock=False)

    rendered = overlay.update.call_args[0][0]
    assert "sudo bash install.sh" in rendered
    assert "sudo apt update" in rendered
    assert "npx run dev" not in rendered


def test_enter_returns_selected_command_and_records_its_use(tmp_path):
    """Selecting a saved command types it through the normal action executor."""
    controller, store, _ = _controller(tmp_path)
    controller.enter()
    _finish_resolution(controller)
    for keycode in (ecodes.KEY_N, ecodes.KEY_P, ecodes.KEY_X):
        controller.handle(_event(keycode), shift_down=set(), ctrl_down=False, caps_lock=False)

    forward, binding, flush = controller.handle(
        _event(ecodes.KEY_ENTER), shift_down=set(), ctrl_down=False, caps_lock=False
    )

    assert (forward, flush) == (False, None)
    assert binding is not None
    assert binding.action == "type_command"
    assert binding.command == "npx test"
    assert controller._usage_thread is not None
    controller._usage_thread.join(timeout=1)
    selected = store.search("npx", project_path="/projects/web")[0]
    assert selected.command == "npx test"
    assert selected.last_used_at is not None


def test_down_then_right_selects_the_highlighted_command(tmp_path):
    """Search navigation should match the normal suggestion list's Right action."""
    controller, _, _ = _controller(tmp_path)
    controller.prepare()
    _finish_resolution(controller)
    controller.enter()

    controller.handle(
        _event(ecodes.KEY_DOWN), shift_down=set(), ctrl_down=False, caps_lock=False
    )
    _, binding, _ = controller.handle(
        _event(ecodes.KEY_RIGHT), shift_down=set(), ctrl_down=False, caps_lock=False
    )

    assert binding is not None
    assert binding.command == "sudo bash install.sh"


def test_wheel_moves_the_highlight_like_up_and_down(tmp_path):
    """Wheel navigation should move through the same recency-ordered results."""
    controller, _, overlay = _controller(tmp_path)
    controller.prepare()
    _finish_resolution(controller)
    controller.enter()

    decision = controller.handle_wheel("down")

    assert decision == (False, None, None)
    rendered = overlay.update.call_args[0][0]
    assert "▶ sudo bash install.sh" in rendered
