"""Public behavior of the native ``pa ls`` and ``pa sc`` commands."""

import json
import os
import subprocess

import pytest

from tests.native_tools import PROJECT, example, tool


def run_pa(name, folder, home):
    """Run one shortcut command.

    Parameters: name - ls or sc; folder - working directory; home - isolated home folder.
    Returns: the completed process.
    """
    print(f"name={name} folder={folder} home={home}")
    result = subprocess.run(
        [str(tool("pa")), name], cwd=folder, text=True, capture_output=True, timeout=30,
        env={"HOME": str(home), "PATH": os.environ["PATH"]},
    )
    print(result)
    return result


def ask(root, bindings, *arguments, **environment):
    """Ask the test driver about a synthetic configuration.

    Parameters: root - projects folder; bindings - configured shortcuts;
    arguments - driver command; environment - extra variables.
    Returns: the decoded answer.
    """
    print(f"root={root} bindings={bindings} arguments={arguments} environment={environment}")
    config = root / "config.json"
    config.write_text(json.dumps({"bindings": bindings}), encoding="utf-8")
    source = {"project": str(root), "config": str(config), "projects_root": str(root / "none"),
              "root_sequence": "", "features": []}
    done = subprocess.run(
        [str(example("shortcuts")), *map(str, arguments)], input=json.dumps(source), text=True,
        capture_output=True, timeout=30, env={**os.environ, **environment},
    )
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.splitlines()[-1])
    print(result)
    return result


def folder(sequence, path, **values):
    """Build a configured folder shortcut.

    Parameters: sequence - keys; path - folder; values - other settings.
    Returns: the configuration entry.
    """
    print(f"sequence={sequence} path={path} values={values}")
    result = {"sequence": sequence, "action": "change_directory", "path": str(path), **values}
    print(result)
    return result


def test_ls_prints_only_the_shortcuts(tmp_path):
    """The list holds configured and discovered shortcuts and no diagnostics.

    Parameters: tmp_path - isolated home. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = run_pa("ls", tmp_path, tmp_path)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[:2] == ["Available Phrase Automation Commands", "=" * 38]
    assert "cac - linux_agent_command_center - Open Linux Agent Command Center project" in lines
    assert any(f" - {PROJECT.name} - Open " in line for line in lines)
    assert all(not line or line.startswith("=") or " - " in line for line in lines[2:])
    print(None)


def test_ls_leaves_out_features_that_were_not_installed(tmp_path):
    """Shortcuts of an optional feature disappear when it is off.

    Parameters: tmp_path - isolated home. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    chosen = tmp_path / ".config" / "phrase-automation" / "enabled_features"
    assert "\nd - " in run_pa("ls", tmp_path, tmp_path).stdout
    chosen.parent.mkdir(parents=True)
    chosen.write_text("sound_effects\n", encoding="utf-8")
    assert "\nd - " not in run_pa("ls", tmp_path, tmp_path).stdout
    print(None)


def test_sc_prints_the_shortcut_of_the_containing_project(tmp_path):
    """A folder inside a configured project prints that project's keys alone.

    Parameters: tmp_path - isolated home. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    nested = tmp_path / "projects" / "linux_agent_command_center" / "src"
    nested.mkdir(parents=True)
    result = run_pa("sc", nested, tmp_path)
    assert (result.returncode, result.stdout) == (0, "cac\n"), result.stderr
    print(None)


def test_sc_reports_a_folder_without_a_shortcut(tmp_path):
    """An unknown folder fails with an explanation and empty output.

    Parameters: tmp_path - isolated home. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = run_pa("sc", "/usr", tmp_path)
    assert (result.returncode, result.stdout) == (1, "")
    assert "no configured shortcut for /usr" in result.stderr
    print(None)


@pytest.mark.parametrize("name", ["ls", "sc"])
def test_extra_arguments_are_rejected(name, tmp_path):
    """Unknown options reach the argument parser instead of being ignored.

    Parameters: name - command; tmp_path - isolated home. Returns: None.
    """
    print(f"name={name} tmp_path={tmp_path}")
    from src.cli import CLIArgumentsParser
    with pytest.MonkeyPatch.context() as patch, pytest.raises(SystemExit) as stopped:
        patch.setattr("sys.argv", ["pa", name, "--bogus"])
        CLIArgumentsParser().parse()
    assert stopped.value.code == 2
    print(None)


def test_deepest_folder_wins_and_variables_expand(tmp_path):
    """The closest configured folder is chosen, written with a variable or not.

    Parameters: tmp_path - synthetic projects. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    nested = tmp_path / "web" / "src"
    nested.mkdir(parents=True)
    bindings = [folder("p", tmp_path), folder("kwad", "${PLACE}/web"), folder("late", "$PLACE/web"),
                folder("no", "$UNSET_PLACE/web")]
    assert ask(tmp_path, bindings, "nearest", nested, PLACE=str(tmp_path)) == "kwad"
    assert ask(tmp_path, bindings[:1], "nearest", nested) == "p"
    assert ask(tmp_path, bindings[1:], "nearest", "/", PLACE=str(tmp_path)) is None
    print(None)


def test_list_groups_then_sorts_the_rest(tmp_path):
    """Groups keep configuration order; other shortcuts follow in key order.

    Parameters: tmp_path - synthetic projects. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    bindings = [folder("z", "/z", description="Zed"), folder("b", "/b", group="G", project_name="bee"),
                folder("A", "/a", description="Ay"), folder("a2", "/c", group="G", description="Two")]
    assert ask(tmp_path, bindings, "list").splitlines()[2:] == [
        "", "=== G ===", "b - bee - b", "a2 - Two", "", "=== UNCATEGORIZED ===", "a - Ay", "z - Zed"]
    assert ask(tmp_path, [], "list").splitlines()[2:] == ["(no commands configured)"]
    print(None)
