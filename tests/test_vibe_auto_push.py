"""Public periodic private project push checks."""

from types import SimpleNamespace
from unittest.mock import Mock
import subprocess

import pytest

from src.notes.vibe_auto_push import VibeAutoPush


def test_poll_queues_only_private_vibe_and_rechecks_before_push(monkeypatch):
    """Queue eligible projects and verify privacy again when the job runs.

    Parameters: monkeypatch - pytest patch helper.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.notes import vibe_auto_push as module
    projects = [SimpleNamespace(name="vibe", path="/vibe", vibe=True),
                SimpleNamespace(name="ordinary", path="/ordinary", vibe=False)]
    store = object()
    monkeypatch.setattr(module, "read_projects_safe", lambda _: projects)
    candidate = SimpleNamespace(project_name="vibe", repo_path="/vibe", push_remote="origin", push_key="vibe", job_label="vibe", visibility="private")
    public = SimpleNamespace(project_name="vibe", repo_path="/vibe", push_remote="public", push_key="public", job_label="public", visibility="public")
    plan = Mock(return_value=SimpleNamespace(candidates=(candidate, public)))
    check = Mock(side_effect=lambda item: item.push_remote == "origin")
    push = Mock(return_value=[("vibe", True, "ok")])
    monkeypatch.setattr(module, "build_local_branch_push_plan", plan)
    monkeypatch.setattr(module, "automatic_push_target", check)
    monkeypatch.setattr(module, "push_unpushed_repos", push)
    coordinator = SimpleNamespace(enqueue=Mock())
    service = VibeAutoPush(store, coordinator)
    service.poll()
    service.poll()
    assert plan.call_args.args[0] == [("vibe", "/vibe")]
    assert coordinator.enqueue.call_count == 1
    job = coordinator.enqueue.call_args.kwargs
    assert job["kind"] == "repo_push"
    check.side_effect = None
    check.return_value = False
    job["work"](lambda *_: None)
    push.assert_not_called()
    check.side_effect = lambda item: item.push_remote == "origin"
    service.poll()
    coordinator.enqueue.call_args.kwargs["work"](lambda *_: None)
    push.assert_called_once()
    print(None)


def test_conflicting_project_tags_do_not_authorize_push(monkeypatch):
    """Require every project sharing a path to be in vibe mode.

    Parameters: monkeypatch - pytest patch helper.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.notes import vibe_auto_push as module
    store = object()
    monkeypatch.setattr(module, "read_projects_safe", lambda _: [SimpleNamespace(name="one", path="/same", vibe=True), SimpleNamespace(name="two", path="/same", vibe=False)])
    plan = Mock(return_value=SimpleNamespace(candidates=()))
    monkeypatch.setattr(module, "build_local_branch_push_plan", plan)
    service = VibeAutoPush(store, SimpleNamespace(enqueue=Mock()))
    service.poll()
    assert plan.call_args.args[0] == []
    print(None)


def test_target_checks_push_urls_and_private_github(monkeypatch):
    """Reject public, unknown, and multiple push destinations.

    Parameters: monkeypatch - pytest patch helper.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.notes import vibe_auto_push as module
    candidate = SimpleNamespace(repo_path="/repo", push_remote="upstream")
    runner = Mock(side_effect=[SimpleNamespace(returncode=0, stdout="git@github.com:acme/private.git\n"), SimpleNamespace(returncode=0, stdout="PRIVATE\n")])
    monkeypatch.setattr(module.subprocess, "run", runner)
    assert module.private_push_target(candidate) is True
    assert runner.call_args_list[1].args[0][3] == "https://github.com/acme/private"
    runner.side_effect = [SimpleNamespace(returncode=0, stdout="https://github.com/acme/private\n"), SimpleNamespace(returncode=0, stdout="PUBLIC\n")]
    assert module.private_push_target(candidate) is False
    runner.side_effect = [SimpleNamespace(returncode=0, stdout="https://github.com/acme/private\nhttps://example.com/other\n")]
    assert module.private_push_target(candidate) is False
    runner.side_effect = [SimpleNamespace(returncode=1, stdout="")]
    assert module.private_push_target(candidate) is False
    print(None)


def test_project_read_does_not_migrate_notes(tmp_path):
    """Read project metadata without rewriting legacy or unknown notes fields.

    Parameters: tmp_path - temporary notes directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.vibe_auto_push import read_projects_safe
    path = tmp_path / "notes.json"
    raw = '{"version": 1, "projects": [], "future": {"keep": true}}'
    path.write_text(raw)
    assert read_projects_safe(SimpleNamespace(path=path)) == []
    assert path.read_text() == raw
    print(None)


@pytest.mark.parametrize("approved,visibility,expected", [
    (None, "PUBLIC", False),
    ("acme/public", "PUBLIC", True),
    ("ACME/Public", "PUBLIC", True),
    ("acme/other", "PUBLIC", False),
    ("true", "PUBLIC", False),
    ("acme/public", "UNKNOWN", False),
    (None, "PRIVATE", True),
])
def test_automatic_target_requires_exact_local_public_opt_in(tmp_path, monkeypatch, approved, visibility, expected):
    """Authorize a public destination only through its repository-local slug.

    Parameters: tmp_path - temporary repository; monkeypatch - process replacement; approved - saved destination or None; visibility - GitHub response; expected - independent authorization result.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, approved={approved}, visibility={visibility}, expected={expected}")
    from src.notes import vibe_auto_push as module
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/acme/public.git"], cwd=repo, check=True)
    if approved is not None:
        subprocess.run(["git", "config", "--local", "phraseautomation.autoPushPublic", approved], cwd=repo, check=True)
    real_run = subprocess.run

    def run(argv, **kwargs):
        """Replace the GitHub visibility query while retaining local Git reads.

        Parameters: argv - requested command; kwargs - subprocess options.
        Returns: controlled visibility or the actual local Git result.
        """
        print(f"argv={argv}, kwargs={ {key: '<process environment>' if key == 'env' else value for key, value in kwargs.items()} }")
        result = SimpleNamespace(returncode=0, stdout=visibility + "\n") if argv[0] == "gh" else real_run(argv, **kwargs)
        print(result)
        return result

    monkeypatch.setattr(module.subprocess, "run", run)
    candidate = SimpleNamespace(repo_path=str(repo), push_remote="origin")
    assert module.automatic_push_target(candidate) is expected
    assert module.private_push_target(candidate) is (visibility == "PRIVATE")
    print(None)


@pytest.mark.parametrize("revocation", ["opt_in", "destination", "vibe"])
def test_public_vibe_poll_rechecks_authorization_before_queued_push(tmp_path, monkeypatch, revocation):
    """Queue opted-in public work and recheck consent when that job executes.

    Parameters: tmp_path - temporary Git root; monkeypatch - dependency replacement; revocation - permission changed before execution.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}, revocation={revocation}")
    from src.notes import vibe_auto_push as module
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "master"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/acme/public.git"], cwd=repo, check=True)
    subprocess.run(["git", "config", "--local", "phraseautomation.autoPushPublic", "acme/public"], cwd=repo, check=True)
    real_run = subprocess.run

    def run(argv, **kwargs):
        """Keep Git local and provide an independently public GitHub response.

        Parameters: argv - command; kwargs - process options.
        Returns: public visibility or the local Git process result.
        """
        print(f"argv={argv}, kwargs={ {key: '<process environment>' if key == 'env' else value for key, value in kwargs.items()} }")
        result = SimpleNamespace(returncode=0, stdout="PUBLIC\n") if argv[0] == "gh" else real_run(argv, **kwargs)
        print(result)
        return result

    monkeypatch.setattr(module.subprocess, "run", run)
    project = SimpleNamespace(name="public", path=str(repo), vibe=True)
    monkeypatch.setattr(module, "read_projects_safe", lambda _: [project])
    candidate = SimpleNamespace(repo_path=str(repo), push_remote="origin", push_key="public", job_label="public", visibility="public")
    monkeypatch.setattr(module, "build_local_branch_push_plan", Mock(return_value=SimpleNamespace(candidates=(candidate,))))
    push = Mock(return_value=[("public", True, "ok")])
    monkeypatch.setattr(module, "push_unpushed_repos", push)
    coordinator = SimpleNamespace(enqueue=Mock())
    service = VibeAutoPush(object(), coordinator)
    service.poll()
    service.poll()
    assert coordinator.enqueue.call_count == 1
    if revocation == "opt_in":
        real_run(["git", "config", "--local", "--unset", "phraseautomation.autoPushPublic"], cwd=repo, check=True)
    elif revocation == "destination":
        real_run(["git", "remote", "set-url", "origin", "https://github.com/acme/other.git"], cwd=repo, check=True)
    else:
        project.vibe = False
    coordinator.enqueue.call_args.kwargs["work"](lambda *_: None)
    push.assert_not_called()
    assert service.pending == set()
    real_run(["git", "config", "--local", "phraseautomation.autoPushPublic", "acme/public"], cwd=repo, check=True)
    real_run(["git", "remote", "set-url", "origin", "https://github.com/acme/public.git"], cwd=repo, check=True)
    project.vibe = True
    service.poll()
    coordinator.enqueue.call_args.kwargs["work"](lambda *_: None)
    push.assert_called_once_with((candidate,))
    print(None)
