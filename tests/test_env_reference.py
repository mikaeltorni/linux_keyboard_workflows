"""Tests for the ``pa env`` environment reference and its drift guard.

The guard scans the source tree for environment variables the code actually
uses, so a new variable added without a description fails here instead of
silently leaving ``pa env`` incomplete.
"""

import argparse
import ast
import json
import re
from pathlib import Path

import pytest

from src.cli import ENV_COMMAND, CLIArgumentsParser, handle_env
from src.env_reference import (
    ENVIRONMENT_SECTIONS,
    ENVIRONMENT_VARIABLES,
    environment_reference_payload,
    render_environment_reference,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

# Prefixes phrase automation owns. Every occurrence of these names anywhere in
# the shipped source must be documented; names owned by other tools are only
# required to be documented where the code reads them directly.
OWNED_PREFIXES = ("PHRASE_AUTOMATION_",)

# Quoted PA-owned variable name, tolerating a trailing '=' used by prefix
# matching (``"PHRASE_AUTOMATION_ACTIVE_WORKTREE="``).
_OWNED_LITERAL = re.compile(
    r'"((?:%s)[A-Z0-9_]+)=?"' % "|".join(prefix for prefix in OWNED_PREFIXES)
)

# ``${VAR}``/``$VAR``/``VAR=`` in shell wrappers and the installer.
_OWNED_SHELL = re.compile(
    r'(?:\$\{?|^|[\s;("])((?:%s)[A-Z0-9_]+)' % "|".join(prefix for prefix in OWNED_PREFIXES),
    re.MULTILINE,
)


def _python_sources() -> list[Path]:
    """Return the shipped Python modules (tests and build output excluded)."""
    return sorted(REPO_ROOT.joinpath("src").rglob("*.py"))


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
    example ``PHRASE_AUTOMATION_NOTES_FILE_ENV``), so resolving them keeps the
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
    """Return every phrase-automation-owned variable named in the source tree."""
    names: set[str] = set()
    for path in _python_sources():
        names.update(_OWNED_LITERAL.findall(path.read_text(encoding="utf-8")))
    for path in _shell_sources():
        names.update(_OWNED_SHELL.findall(path.read_text(encoding="utf-8")))
    return {name for name in names if not name.endswith("_ENV")}


def test_every_directly_read_variable_is_documented():
    """A variable read from os.environ must appear in the reference."""
    undocumented = sorted(_direct_environment_reads() - set(ENVIRONMENT_VARIABLES))
    assert not undocumented, (
        "environment variables read by the code but missing from "
        f"src/env_reference.py: {undocumented}"
    )


def test_every_owned_variable_is_documented():
    """PHRASE_AUTOMATION_* names must all be described."""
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
    for _title, section in ENVIRONMENT_SECTIONS:
        for name, description in section.items():
            assert description.strip(), f"{name} has an empty description"
            assert name not in seen, f"{name} is listed in more than one section"
            seen.add(name)
    assert seen == set(ENVIRONMENT_VARIABLES)


def test_render_groups_variables_under_section_titles():
    """The text report shows section titles with their variables and descriptions."""
    text = render_environment_reference()
    assert "PHRASE AUTOMATION ENVIRONMENT VARIABLES" in text
    for title, section in ENVIRONMENT_SECTIONS:
        assert title in text
        for name in section:
            assert f"  {name}\n" in text


def test_filter_narrows_the_report_case_insensitively():
    """A substring filter keeps only matching names."""
    text = render_environment_reference("tmux")
    assert "PHRASE_AUTOMATION_TMUX_SESSION" in text
    assert "PHRASE_AUTOMATION_DEBUG" not in text


def test_filter_without_matches_explains_itself():
    """An unmatched filter reports the miss instead of printing an empty list."""
    text = render_environment_reference("no-such-variable")
    assert "No environment variable matches" in text
    assert str(len(ENVIRONMENT_VARIABLES)) in text


def test_payload_counts_only_matching_variables():
    """The JSON payload mirrors the filtered text report."""
    payload = environment_reference_payload("openrouter")
    names = [
        variable["name"]
        for section in payload["sections"]
        for variable in section["variables"]
    ]
    assert payload["count"] == len(names)
    assert names
    assert all(name.startswith("OPENROUTER_") for name in names)


def test_parser_accepts_env_with_filter_and_json():
    """``pa env`` parses its optional filter and --json flag."""
    parser = CLIArgumentsParser(bindings=[])
    args = parser._parser.parse_args([ENV_COMMAND, "tmux", "--json"])
    assert args.command == ENV_COMMAND
    assert args.filter == "tmux"
    assert args.as_json is True


def test_handle_env_prints_text_report(capsys):
    """The text handler writes the grouped report to stdout."""
    handle_env(argparse.Namespace(filter=None, as_json=False))
    out = capsys.readouterr().out
    assert "PHRASE_AUTOMATION_DEBUG" in out


def test_handle_env_json_stays_machine_readable(capsys):
    """The --json handler prints one parsable JSON document and nothing else."""
    handle_env(argparse.Namespace(filter="tmux", as_json=True))
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] >= 1


@pytest.mark.parametrize("name", ["PHRASE_AUTOMATION_DEBUG", "OPENROUTER_API_KEY"])
def test_known_variables_are_present(name):
    """Guard the two most commonly asked-about variables explicitly."""
    assert name in ENVIRONMENT_VARIABLES
