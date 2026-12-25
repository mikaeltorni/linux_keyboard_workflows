"""Public behavior of the settings helper used by the installer."""

import json
import os
import pty
import stat
import subprocess
from pathlib import Path

import pytest

from tests.native_tools import tool

DEFAULTS = {"rgb": [220, 70, 50], "corner": "top-right", "poll_seconds": 15}


def run_setup(*args):
    """Run the helper without a terminal.

    Parameters: args - command and options.
    Returns: completed process with its text output.
    """
    print(f"args={args}")
    result = subprocess.run(
        [str(tool("kbw-setup")), *map(str, args)],
        text=True,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    print(result)
    return result


@pytest.mark.parametrize(
    ("saved", "options", "expected"),
    [
        (None, ["--non-interactive"], DEFAULTS),
        ("{damaged", ["--non-interactive"], DEFAULTS),
        (
            '{"rgb": [1, 2, 3], "corner": "top-left", "poll_seconds": 9, "duration_seconds": 4}',
            ["--non-interactive"],
            {"rgb": [1, 2, 3], "corner": "top-left", "poll_seconds": 9},
        ),
        (
            None,
            ["--rgb", "12, 34,56", "--corner=bottom-right"],
            {"rgb": [12, 34, 56], "corner": "bottom-right", "poll_seconds": 15},
        ),
    ],
)
def test_deadline_settings_are_saved(tmp_path, saved, options, expected):
    """Keep saved settings, apply overrides and drop unknown entries.

    Parameters: tmp_path - test directory; saved - existing file text; options - command options;
        expected - saved settings.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, saved={saved}, options={options}, expected={expected}")
    config = tmp_path / "settings" / "deadline.json"
    if saved is not None:
        config.parent.mkdir()
        config.write_text(saved, encoding="utf-8")
    result = run_setup("deadline-notifications", "--config", config, *options)
    assert result.returncode == 0, result.stderr
    assert json.loads(config.read_text(encoding="utf-8")) == expected
    assert os.listdir(config.parent) == [config.name]
    red, green, blue = expected["rgb"]
    status = run_setup("deadline-notifications", "--config", config, "--status")
    assert status.stdout == f"RGB {red},{green},{blue}; {expected['corner']}\n"
    print("None")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ([], "unknown command"),
        (["bogus"], "unknown command"),
        (["copy-openrouter-key", "one"], "unknown command"),
        (["deadline-notifications"], "--config is required"),
        (["deadline-notifications", "--config"], "--config needs a value"),
        (["deadline-notifications", "--config", "c", "--rgb", "256,0,0"], "from 0 to 255"),
        (["deadline-notifications", "--config", "c", "--rgb", "1,2"], "from 0 to 255"),
        (["deadline-notifications", "--config", "c", "--corner", "middle"], "must be one of"),
        (["deadline-notifications", "--config", "c", "--other"], "unknown argument"),
    ],
)
def test_invalid_setup_arguments_are_explained(args, message):
    """Reject bad command lines with status 2.

    Parameters: args - command line; message - expected explanation.
    Returns: None.
    """
    print(f"args={args}, message={message}")
    result = run_setup(*args)
    assert (result.returncode, message in result.stderr) == (2, True), args
    print("None")


@pytest.mark.parametrize(
    ("keys", "code", "expected"),
    [
        (b"\r", 0, DEFAULTS),
        (
            b"\x1b[A\x1b[Ag\x1b[BB\x1b[A\x1b[C\n",
            0,
            {"rgb": [222, 69, 51], "corner": "bottom-right", "poll_seconds": 15},
        ),
        (b"\x1b[A" * 40 + b"\r", 0, {**DEFAULTS, "rgb": [255, 70, 50]}),
        (b"\x1b[A\x03", 130, None),
    ],
)
def test_deadline_settings_are_edited_with_keys(tmp_path, keys, code, expected):
    """Edit in a terminal, save on Enter, and save nothing on Ctrl+C.

    Parameters: tmp_path - test directory; keys - typed bytes; code - expected status;
        expected - saved settings, or None.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, keys={keys}, code={code}, expected={expected}")
    config = tmp_path / "deadline.json"
    main, terminal = pty.openpty()
    process = subprocess.Popen(
        [str(tool("kbw-setup")), "deadline-notifications", "--config", str(config)],
        stdin=terminal,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        shown = b""
        while b"selected=" not in shown:
            part = os.read(process.stdout.fileno(), 4096)
            assert part, "the editor closed before showing its preview"
            shown += part
        os.write(main, keys)
        process.communicate(timeout=20)
    finally:
        process.kill()
        process.wait()
        os.close(main)
        os.close(terminal)
    assert process.returncode == code
    saved = json.loads(config.read_text(encoding="utf-8")) if config.exists() else None
    assert saved == expected
    print("None")


def test_openrouter_key_copy_keeps_other_entries_private(tmp_path):
    """Replace only the key and restrict the target to its owner.

    Parameters: tmp_path - test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    source, target = tmp_path / "source.env", tmp_path / "target.env"
    source.write_text(
        "# OPENROUTER_API_KEY=commented\nOTHER=1\n export OPENROUTER_API_KEY=new=1 \n",
        encoding="utf-8",
    )
    target.write_text("KEEP=1\nOPENROUTER_API_KEY=old\n# note\n", encoding="utf-8")
    target.chmod(0o644)
    result = run_setup("copy-openrouter-key", source, target)
    assert result.returncode == 0, result.stderr
    assert target.read_text(encoding="utf-8") == (
        "KEEP=1\n# note\nexport OPENROUTER_API_KEY=new=1\n"
    )
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert "new=1" not in result.stdout + result.stderr
    print("None")


@pytest.mark.parametrize("text", [None, "OTHER=1\n"])
def test_missing_openrouter_key_is_a_failure(tmp_path, text):
    """Report a source without a key and leave the target alone.

    Parameters: tmp_path - test directory; text - source content, or None for no file.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, text={text}")
    source, target = tmp_path / "source.env", tmp_path / "target.env"
    if text is not None:
        source.write_text(text, encoding="utf-8")
    result = run_setup("copy-openrouter-key", source, target)
    assert (result.returncode, target.exists()) == (1, False), result.stderr
    print("None")


@pytest.mark.parametrize(("build", "code"), [("exit 1", 1), (None, 0)])
def test_installer_builds_a_missing_setup_helper(tmp_path, build, code):
    """Build the helper on first use and return a failed build's status.

    Parameters: tmp_path - stand-in checkout; build - builder body, or None for a working one;
        code - expected status.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, build={build}, code={code}")
    (tmp_path / "scripts").mkdir()
    body = build or f'mkdir "{tmp_path}/dist" && cp "{tool("kbw-setup")}" "{tmp_path}/dist/"'
    (tmp_path / "scripts" / "build_rust_tools.sh").write_text(body, encoding="utf-8")
    config = tmp_path / "deadline.json"
    script = """source ./install.sh
PROJECT_DIR="$1"
PA_DEADLINE_CONFIG="$1/deadline.json"
run_as_target() { "$@"; }
deadline_notification_status; echo
run_setup_tool deadline-notifications --config "$PA_DEADLINE_CONFIG" --non-interactive
"""
    result = subprocess.run(
        ["bash", "-c", script, "_", str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert (result.returncode, config.exists()) == (code, code == 0), result.stderr
    assert result.stdout.splitlines()[0] == "defaults"
    print("None")
