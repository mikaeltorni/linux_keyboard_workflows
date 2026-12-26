"""Tests for the ``pa env`` environment reference and its drift guard.

The guard scans the source tree for environment variables the code actually
uses, so a new variable added without a description fails here instead of
silently leaving ``pa env`` incomplete.
"""

import argparse
import ast
import json
import os
import re
from pathlib import Path

import pytest

from src.cli import handle_env
from tests.native_tools import run_pa

REPO_ROOT = Path(__file__).resolve().parent.parent
ENVIRONMENT_SECTIONS = {
    section["title"]: {entry["name"]: entry["description"] for entry in section["variables"]}
    for section in json.loads((REPO_ROOT / "rust/src/settings/environment.json").read_text(encoding="utf-8"))
}
ENVIRONMENT_VARIABLES = {name: text for section in ENVIRONMENT_SECTIONS.values() for name, text in section.items()}

# Prefixes phrase automation owns. Every occurrence of these names anywhere in
# the shipped source must be documented; names owned by other tools are only
# required to be documented where the code reads them directly.
OWNED_PREFIXES = ("KBW_",)

# Quoted PA-owned variable name, tolerating a trailing '=' used by prefix
# matching (``"KBW_ACTIVE_WORKTREE="``).
_OWNED_LITERAL = re.compile(
    r'"((?:%s)[A-Z0-9_]+)=?"' % "|".join(prefix for prefix in OWNED_PREFIXES)
)
_OWNED_NAME = re.compile(r"(?:%s)[A-Z0-9_]+=?" % "|".join(OWNED_PREFIXES))

# ``${VAR}``/``$VAR``/``VAR=`` in shell wrappers and the installer.
_OWNED_SHELL = re.compile(
    r'(?:\$\{?|^|[\s;("])((?:%s)[A-Z0-9_]+)' % "|".join(prefix for prefix in OWNED_PREFIXES),
    re.MULTILINE,
)


def _python_sources() -> list[Path]:
    """Return shipped Python modules, including script entry points.

    Parameters: none.
    Returns: sorted Python source paths outside tests and build output.
    """
    print("parameters=none")
    paths = [
        path
        for directory in ("src", "scripts")
        for path in REPO_ROOT.joinpath(directory).rglob("*.py")
        if REPO_ROOT.joinpath(directory).is_dir()
    ]
    result = sorted(paths)
    print(f"result={result}")
    return result


def _shell_sources() -> list[Path]:
    """Return the shipped shell scripts, including the installer entry point."""
    scripts = [
        path
        for directory in ("src", "installer", "scripts")
        for path in REPO_ROOT.joinpath(directory).rglob("*.sh")
        if REPO_ROOT.joinpath(directory).is_dir()
    ]
    install_script = REPO_ROOT / "install.sh"
    if install_script.is_file():
        scripts.append(install_script)
    return sorted(scripts)


def _module_string_constants(trees: list[ast.Module]) -> dict[str, str]:
    """Map module-level ``NAME = "VALUE"`` constants to their string values.

    Environment names are frequently referenced through such constants (for
    example ``KBW_NOTES_FILE_ENV``), so resolving them keeps the
    scan from missing indirect reads.
    """
    constants: dict[str, str] = {}
    for tree in trees:
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            if not isinstance(node.value, ast.Constant) or not isinstance(node.value.value, str):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name):
                    constants[target.id] = node.value.value
    return constants


def _resolved_name(node: ast.AST, constants: dict[str, str]) -> str | None:
    """Return the environment name a lookup argument refers to, if knowable."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.Attribute):
        return constants.get(node.attr)
    return None


def _direct_environment_reads() -> set[str]:
    """Return every variable read straight from the process environment."""
    trees: list[ast.Module] = []
    for path in _python_sources():
        try:
            trees.append(ast.parse(path.read_text(encoding="utf-8")))
        except (OSError, SyntaxError):  # pragma: no cover - unreadable source
            continue
    constants = _module_string_constants(trees)
    names: set[str] = set()
    for tree in trees:
        for node in ast.walk(tree):
            found: str | None = None
            if isinstance(node, ast.Call):
                function = node.func
                if (
                    isinstance(function, ast.Attribute)
                    and function.attr in {"get", "getenv"}
                    and node.args
                    and "environ" in ast.unparse(function.value)
                ):
                    found = _resolved_name(node.args[0], constants)
                elif isinstance(function, ast.Name) and function.id == "getenv" and node.args:
                    found = _resolved_name(node.args[0], constants)
            elif isinstance(node, ast.Subscript) and "environ" in ast.unparse(node.value):
                found = _resolved_name(node.slice, constants)
            if found and found.isupper():
                names.add(found)
    return names


def _owned_names() -> set[str]:
    """Return actual owned variables named by Python, Rust, and shell owners.

    Parameters: none.
    Returns: owned environment names, including real names ending in `_ENV`.
    """
    print("parameters=none")
    names: set[str] = set()
    for path in _python_sources():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):  # pragma: no cover - unreadable source
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                names.update(name.rstrip("=") for name in _OWNED_NAME.findall(node.value))
    for path in _shell_sources():
        names.update(_OWNED_SHELL.findall(path.read_text(encoding="utf-8")))
    for path in REPO_ROOT.joinpath("rust").rglob("*.rs"):
        names.update(_OWNED_LITERAL.findall(path.read_text(encoding="utf-8")))
    print(f"result={sorted(names)}")
    return names


def test_every_directly_read_variable_is_documented():
    """A variable read from os.environ must appear in the reference."""
    undocumented = sorted(_direct_environment_reads() - set(ENVIRONMENT_VARIABLES))
    assert not undocumented, (
        "environment variables read by the code but missing from "
        f"src/env_reference.py: {undocumented}"
    )


def test_every_owned_variable_is_documented():
    """KBW_* names must all be described."""
    undocumented = sorted(_owned_names() - set(ENVIRONMENT_VARIABLES))
    assert not undocumented, (
        "phrase-automation-owned environment variables missing from "
        f"src/env_reference.py: {undocumented}"
    )


def test_documented_owned_variables_still_exist_in_the_source():
    """Deleting a variable must also delete its entry, so the list stays honest."""
    documented_owned = {
        name for name in ENVIRONMENT_VARIABLES if name.startswith(OWNED_PREFIXES)
    }
    stale = sorted(documented_owned - _owned_names())
    assert not stale, (
        "documented variables no longer referenced anywhere in the source: " f"{stale}"
    )


def test_descriptions_are_non_empty_and_unique_names():
    """Every entry carries a real description and appears in exactly one section."""
    seen: set[str] = set()
    for _title, section in ENVIRONMENT_SECTIONS.items():
        for name, description in section.items():
            assert description.strip(), f"{name} has an empty description"
            assert name not in seen, f"{name} is listed in more than one section"
            seen.add(name)
    assert seen == set(ENVIRONMENT_VARIABLES)


def test_reference_contains_the_audited_environment_inventory():
    """The maintained reference includes every current owned variable.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    owned = {name for name in ENVIRONMENT_VARIABLES if name.startswith(OWNED_PREFIXES)}
    expected = {"KBW_KITTY_CWD", "KBW_STARTUP_RESTORE", "KBW_OPENROUTER_SOURCE_ENV"}
    assert expected <= set(ENVIRONMENT_VARIABLES)
    assert (len(ENVIRONMENT_VARIABLES), len(owned)) == (85, 45)
    print(None)


def test_native_reference_lists_every_section(tmp_path):
    """The text report shows section titles with their variables and descriptions.

    Parameters: tmp_path - isolated cache.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = run_pa(tmp_path, tmp_path / "cache", "env")
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.startswith("PHRASE AUTOMATION ENVIRONMENT VARIABLES\n\n")
    for title, section in ENVIRONMENT_SECTIONS.items():
        assert f"\n{title}\n" in result.stdout
        for name, description in section.items():
            assert f"  {name}\n      {description}\n" in result.stdout
    print(None)


@pytest.mark.parametrize("arguments", [("tmux", "--json"), ("--json", "TMUX"), ("--json", "--", "tmux"), ("--js", "tmux")])
def test_native_reference_filters_names_as_json(tmp_path, arguments):
    """A filter keeps matching names in any spelling and option order.

    Parameters: tmp_path - isolated cache; arguments - words after `env`.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, arguments={arguments}")
    if "--js" in arguments:  # Only the Python parser accepts shortened options.
        result = run_pa(tmp_path, tmp_path / "cache", "env", *arguments,
                        ACC_DIR=str(os.environ.get("ACC_DIR", "")))
        text = result.stdout.splitlines()[-1]
    else:
        result = run_pa(tmp_path, tmp_path / "cache", "env", *arguments)
        text = result.stdout
    assert result.returncode == 0, result.stderr
    payload = json.loads(text)
    names = [entry["name"] for section in payload["sections"] for entry in section["variables"]]
    assert names == [name for name in ENVIRONMENT_VARIABLES if "TMUX" in name]
    assert payload["count"] == len(names)
    print(None)


def test_native_reference_explains_an_empty_match(tmp_path):
    """An unmatched filter reports the miss and the size of the full list.

    Parameters: tmp_path - isolated cache.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = run_pa(tmp_path, tmp_path / "cache", "env", "nope")
    expected = f"No environment variable matches 'nope'. Run `pa env` to list all {len(ENVIRONMENT_VARIABLES)}.\n\n"
    assert (result.returncode, result.stdout) == (0, expected)
    print(None)


@pytest.mark.parametrize(("name", "as_json", "expected"), [
    (None, False, ["pa", "env"]), ("-x", True, ["pa", "env", "--json", "--", "-x"]),
])
def test_python_hands_the_request_to_the_native_command(monkeypatch, name, as_json, expected):
    """Requests only the Python parser understands reach the native command.

    Parameters: monkeypatch - argument override; name - filter; as_json - output form;
        expected - forwarded words.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch} name={name} as_json={as_json} expected={expected}")
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, arguments: calls.append(arguments))
    handle_env(argparse.Namespace(filter=name, as_json=as_json))
    assert calls == [expected]
    print(None)


@pytest.mark.parametrize("name", ["KBW_DEBUG", "OPENROUTER_API_KEY"])
def test_known_variables_are_present(name):
    """Guard the two most commonly asked-about variables explicitly."""
    assert name in ENVIRONMENT_VARIABLES
