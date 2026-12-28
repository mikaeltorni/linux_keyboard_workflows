"""Public F4 close-review regressions for repositories managed by Mt_stack."""

from dataclasses import replace
from unittest.mock import Mock, call

import pytest
from evdev import ecodes

from src import native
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


def test_notes_done_requires_review_for_stack_vibe_project(tmp_path, monkeypatch):
    """Treat the Notes Done action as an ordinary stack session close.

    Parameters: tmp_path - isolated Notes and projects; monkeypatch - environment isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from tests.test_notes_mode import _controller as notes_controller, _event

    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"Demo"}]')
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    native.call("stack_projects")
    reviewer = Mock()
    notes, _overlay, store = notes_controller(tmp_path, in_progress=["working"], review_controller=reviewer)
    project = store.add_project("Demo", (40, 80, 120))
    (tmp_path / "Demo").mkdir()
    store.set_project_path(project.id, str(tmp_path / "Demo"))
    store.set_project_vibe(project.id, True)
    notes.in_progress_store.set_project_at(0, project.id)
    notes.enter_view(from_top=True, paginated=False)
    notes.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    reviewer.open_for_note.assert_called_once()
    assert notes.in_progress_store.read_newest_first() == ["working"]
    assert notes.done_store.read_newest_first() == []
    print(None)


@pytest.mark.parametrize("operation", ["archive", "delete", "todo"])
def test_console_note_actions_gate_stack_session_close(tmp_path, monkeypatch, operation):
    """Require review or Ctrl+Enter before other console actions close a session.

    Parameters: tmp_path - isolated project root; monkeypatch - environment isolation;
        operation - note action that also closes the session.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} operation={operation}")
    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"Demo"}]')
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    selected, *others = controller.session_provider()
    selected = replace(selected, source_project_path=str(tmp_path / "Demo"), tmux_name="acc-selected")
    controller.session_provider = lambda: [selected, *others]
    mutation = Mock(return_value=True)
    setattr(controller, f"{operation}_note", mutation)
    controller.open_for_title_action("first", operation, tmux_name="acc-selected")
    assert "Ctrl+Enter skip review" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    mutation.assert_not_called()
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    mutation.assert_not_called()
    assert "Review skipped" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    mutation.assert_called_once_with("note-1")
    assert not repository.commits
    assert completed == []
    print(None)


def test_public_stack_checkout_covers_renamed_members(tmp_path, monkeypatch):
    """Include project roots from the canonical public hub checkout.

    Parameters: tmp_path - isolated projects; monkeypatch - environment isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")

    public_hub = tmp_path / "mt_stack_public"
    public_hub.mkdir()
    (public_hub / "repositories.json").write_text(
        '[{"name":"linux_agent_command_center","branch":"master"}]'
    )
    old_hub = tmp_path / "mt_stack"
    old_hub.mkdir()
    (old_hub / "workstation.json").write_text('[{"name":"agent_command_center"}]')
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    assert native.call("stack_required", text=str(tmp_path / "linux_agent_command_center"))
    assert str(tmp_path / "linux_agent_command_center") in native.call("stack_projects")
    assert native.call("stack_required", text=str(public_hub))
    assert native.call("stack_required", text=str(old_hub))
    print(None)


def test_f4_follows_current_stack_worktree_after_cross_project_launch(tmp_path, monkeypatch):
    """Apply the stack close gate after a session switches from another project.

    Parameters: tmp_path - isolated workspace; monkeypatch - environment isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"Demo"}]')
    project = tmp_path / "Demo"
    project.mkdir()
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    controller, overlay, _state, repository, _cursor, completed = _controller(project)
    controller._vibe_project_provider = lambda: {"demo"}
    selected, *others = controller.session_provider()
    selected = replace(selected, source_project_path=str(tmp_path / "unrelated"), tmux_name="acc-selected")
    controller.session_provider = lambda: [selected, *others]
    controller.open_for_title("Demo", tmux_name="acc-selected")
    assert "Ctrl+Enter skip review" in overlay.last_text()
    assert repository.completion_loads == [project]
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == []
    print(None)


def test_stack_unavailable_review_still_requires_explicit_skip(tmp_path, monkeypatch):
    """Require the bypass chord if the selected checkout cannot load a diff.

    Parameters: tmp_path - isolated projects; monkeypatch - environment isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.code_review.repository import CompletionReviewUnavailableError

    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"Demo"}]')
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    controller, overlay, _state, _repository, _cursor, completed = _controller(tmp_path)
    controller._vibe_project_provider = lambda: {"demo"}
    selected, *others = controller.session_provider()
    selected = replace(selected, source_project_path=str(tmp_path / "Demo"), tmux_name="acc-selected")
    controller.session_provider = lambda: [selected, *others]
    controller.repository = Mock()
    controller.repository.load_completion_workspace.side_effect = CompletionReviewUnavailableError("No history")
    controller.open_for_title("Demo", tmux_name="acc-selected")
    assert "Ctrl+Enter skip review" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == []
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == ["note-1"]
    print(None)


def test_stack_scope_resolves_renamed_checkout_by_manifest_origin(tmp_path, monkeypatch):
    """Recognize the same repository under its installed directory name.

    Parameters: tmp_path - isolated hub and checkouts; monkeypatch - environment isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from tests.test_acc_terminal_review import _git

    hub = tmp_path / "mt_stack_public"
    hub.mkdir()
    (hub / "repositories.json").write_text(
        '[{"name":"new-name","branch":"main","source":"https://github.com/acme/new-name"}]'
    )
    installed = tmp_path / "old-name"
    other = tmp_path / "unrelated"
    for path, origin in ((installed, "git@github.com:acme/new-name.git"),
                         (other, "git@github.com:someone-else/new-name.git")):
        path.mkdir()
        _git(path, "init", "-b", "main")
        _git(path, "remote", "add", "origin", origin)
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    assert native.call("stack_required", text=str(installed))
    assert str(installed) in native.call("stack_projects")
    assert not native.call("stack_required", text=str(other))
    print(None)


def test_f4_reviews_only_recorded_worktrees_across_repositories(tmp_path):
    """Require each edited checkout before allowing completion.

    Parameters: tmp_path - isolated review paths.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from tests.test_code_review_controller import _workspace

    controller, _overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    session = controller.session_provider()[0]
    paths = (tmp_path / "first", tmp_path / "second")
    repository.completion_workspaces = {path: _workspace(path) for path in paths}
    controller.session_provider = lambda: [
        replace(session, tmux_name="acc-selected",
                review_worktrees=tuple(map(str, paths)))
    ]
    controller.open_for_title("Demo", tmux_name="acc-selected")
    # The synchronous worker also inventories the sibling for the sidebar.
    assert repository.completion_loads == list(paths)
    assert controller.workspace.root == paths[0]
    for path in paths:
        assert controller.workspace.root == path
        controller.handle_key(ecodes.KEY_RIGHT)
        controller.handle_key(ecodes.KEY_RIGHT)
        controller.handle_key(ecodes.KEY_ENTER)
        assert completed == []
    controller.handle_key(ecodes.KEY_ENTER)
    assert completed == ["note-1"]
    print(None)


@pytest.mark.parametrize("tmux_name", ["", "acc-selected"])
@pytest.mark.parametrize("linked_note", [True, False])
def test_no_edit_close_waits_for_confirmation(tmp_path, tmux_name, linked_note):
    """Cancel a no-edit close, then confirm only the selected session on retry.

    Parameters: tmp_path - isolated review paths; tmux_name - hovered target or empty focused title;
        linked_note - whether the session owns an in-progress note.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} tmux_name={tmux_name} linked_note={linked_note}")
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.close_session = Mock(return_value=True)
    session = controller.session_provider()[0]
    session = replace(
        session,
        note_id="note-1" if linked_note else "",
        task_description="Console slow startup",
        tmux_name="acc-selected",
        review_worktrees=(),
    )
    controller.session_provider = lambda: [session]
    title = "Console slow startup - no worktree"
    controller.open_for_title(title, tmux_name=tmux_name)
    assert completed == []
    controller.close_session.assert_not_called()
    assert "No edited worktrees" in overlay.last_text()
    assert ("move to Done" if linked_note else "close session") in overlay.last_text()
    assert "Esc" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ESC)
    assert not controller.active
    assert completed == []
    controller.close_session.assert_not_called()

    controller.open_for_title(title, tmux_name=tmux_name)
    controller.handle_key(ecodes.KEY_ENTER)
    assert repository.completion_loads == []
    assert not repository.commits
    if linked_note:
        assert completed == ["note-1"]
        assert controller.close_session.mock_calls == []
    else:
        assert completed == []
        assert controller.close_session.mock_calls == [call("acc-selected")]
    print(None)


def test_clean_checkout_uses_compact_close_without_prior_approval(tmp_path, monkeypatch):
    """Keep a clean checkout compact while still rechecking for edits on Enter.

    Parameters: tmp_path - isolated project root; monkeypatch - stack manifest isolation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    from src.overlay.review_button import REVIEW_FOOTER

    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"Demo"}]')
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    controller, overlay, _, repository, _, completed = _controller(tmp_path)
    session = replace(controller.session_provider()[0], review_worktrees=(str(tmp_path),),
                      tmux_name="acc-selected", source_project_path=str(tmp_path / "Demo"))
    controller.session_provider = lambda: [session]
    changed = repository.workspace
    repository.workspace = replace(changed, files=())
    controller.open_for_title("Demo", tmux_name="acc-selected")
    assert "No remaining task diff" in overlay.last_text()
    assert REVIEW_FOOTER not in overlay.last_text()
    repository.workspace = changed
    controller.handle_key(ecodes.KEY_ENTER)
    assert REVIEW_FOOTER in overlay.last_text()
    assert controller.workspace.files == changed.files and not completed
    print(None)
