"""Public F4 close-review regressions for repositories managed by Mt_stack."""

from dataclasses import replace
from unittest.mock import Mock, call

import pytest
from evdev import ecodes

from tests.test_code_review_controller import _controller


@pytest.mark.parametrize("linked_note", [True, False])
@pytest.mark.parametrize("skip", [False, True])
def test_f4_requires_stack_review_even_with_vibe(tmp_path, monkeypatch, linked_note, skip):
    """Review or explicitly bypass before closing exactly the selected session.

    Parameters: tmp_path - isolated workspace; monkeypatch - environment isolation;
        linked_note - whether the selected agent belongs to Notes; skip - use Ctrl+Enter.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} linked_note={linked_note} skip={skip}")
    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"Demo"}]')
    (tmp_path / "Demo").mkdir()
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller._vibe_project_provider = lambda: {"demo"}
    controller.close_session = Mock(return_value=True)
    selected, *others = controller.session_provider()
    selected = replace(
        selected, note_id="note-1" if linked_note else "",
        source_project_path=str(tmp_path / "Demo"), tmux_name="acc-selected",
    )
    controller.session_provider = lambda: [selected, *others]
    controller.open_for_title("duplicate - Demo", tmux_name="acc-selected")
    assert "Ctrl+Enter skip review" in overlay.last_text()
    assert repository.completion_loads == [tmp_path]
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == []
    assert controller.close_session.mock_calls == []

    if skip:
        controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
        assert not repository.commits
        assert "Review skipped" in overlay.last_text()
    else:
        controller.handle_key(ecodes.KEY_RIGHT)
        controller.handle_key(ecodes.KEY_RIGHT)
        controller.handle_key(ecodes.KEY_ENTER)
        assert "Enter =" in overlay.last_text()
    assert completed == []
    assert controller.close_session.mock_calls == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == (["note-1"] if linked_note else [])
    assert controller.close_session.mock_calls == ([] if linked_note else [call("acc-selected")])
    print(None)


def test_vibe_worker_excludes_stack_repositories(tmp_path, monkeypatch):
    """Exclude manifest-backed projects from periodic push authorization.

    Parameters: tmp_path - isolated projects root; monkeypatch - environment isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from types import SimpleNamespace

    from src.notes import vibe_auto_push

    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "repositories.json").write_text('[{"name":"managed"}]')
    managed = SimpleNamespace(name="Managed", path=tmp_path / "managed", vibe=True)
    other = SimpleNamespace(name="Other", path=tmp_path / "other", vibe=True)
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    monkeypatch.setattr(vibe_auto_push, "read_projects_safe", lambda _: [managed, other])
    plan = Mock(return_value=SimpleNamespace(candidates=()))
    monkeypatch.setattr(vibe_auto_push, "build_local_branch_push_plan", plan)

    vibe_auto_push.VibeAutoPush(Mock(), Mock()).poll()

    assert plan.call_args.args[0] == [("Other", str(other.path))]
    print(None)
