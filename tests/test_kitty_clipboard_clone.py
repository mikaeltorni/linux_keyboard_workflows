"""Exercise the section binding and the terminal-side clipboard clone command."""

import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from evdev import InputEvent, ecodes

from src.feature_flags import FeatureFlags, KITTY_OVERLAYS
from src.hotkey.action_executor import HotkeyActionExecutor
from src.hotkey.config_loader import HotkeyConfigLoader
from src.hotkey.event_router import EventRouter
from tests.native_tools import tool

ROOT = Path(__file__).resolve().parents[1]


def test_section_gcl_routes_to_a_detached_kitty_command(tmp_path):
    """Match the default sequence and dispatch it without reading or typing clipboard data on the input path.

    Parameters: tmp_path - temporary projects directory for binding discovery.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    config = HotkeyConfigLoader(
        projects_root=tmp_path, feature_flags=FeatureFlags({KITTY_OVERLAYS})
    ).load()
    disabled = HotkeyConfigLoader(
        projects_root=tmp_path, feature_flags=FeatureFlags(set())
    ).load()
    assert all(binding.sequence != "gcl" for binding in disabled.bindings)
    translator = MagicMock()
    codes = {ecodes.KEY_G: "g", ecodes.KEY_C: "c", ecodes.KEY_L: "l"}
    translator.keycode_to_char.side_effect = codes.get
    router = EventRouter(
        section_keycodes=[ecodes.KEY_GRAVE],
        section_chars=[],
        bindings=config.bindings,
        translator=translator,
    )
    for code in (ecodes.KEY_GRAVE, *codes):
        forward, binding, flush = router.route(InputEvent(0, 0, ecodes.EV_KEY, code, 1))
        assert forward is False
        assert flush is None
        if code != ecodes.KEY_L:
            assert binding is None

    assert binding is not None and binding.sequence == "gcl"
    clipboard = MagicMock()
    emitter = MagicMock()
    executor = HotkeyActionExecutor(
        emitter=emitter, clipboard_manager=clipboard, name_transformer=MagicMock()
    )
    with patch("src.hotkey.action_executor.subprocess.Popen") as launch, \
            patch("src.hotkey.action_executor.open", create=True):
        executor.execute(binding, MagicMock())

    clipboard.read_text.assert_not_called()
    emitter.type_text.assert_not_called()
    argv = launch.call_args.args[0]
    assert argv[:2] == ["bash", "-lc"]
    assert "kitty --detach" in argv[2]
    assert "dist/kitty-clipboard-clone" in argv[2]
    assert launch.call_args.kwargs["start_new_session"] is True
    print(None)


@pytest.mark.parametrize(
    ("clipboard_text", "expected_code"),
    [
        ("local-url", 0),
        ("https://example.org/team/source.git", 0),
        ("git@example.org:team/source.git", 0),
        ("blank", 2),
        ("git clone https://example.org/a.git", 2),
        ("ext::echo unwanted", 2),
        ("ext::echo", 2),
        ("[::1]::x", 2),
        ("--upload-pack=echo", 2),
    ],
)
def test_terminal_command_clones_only_a_clipboard_url(tmp_path, clipboard_text, expected_code):
    """Run the terminal entrypoint with a simulated desktop clipboard and real Git.

    Parameters: tmp_path - isolated home and source repo; clipboard_text - simulated selection; expected_code - required exit code.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, clipboard_text={clipboard_text}, expected_code={expected_code}")
    source = tmp_path / "source.git"
    subprocess.run(["git", "init", "--bare", str(source)], check=True, capture_output=True)
    home = tmp_path / "home"
    home.mkdir()
    projects = home / "projects"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for command, script in (
        ("xclip", '#!/bin/sh\n[ "$*" = "-selection clipboard -o" ] || exit 91\nprintf "%s" "$GCL_TEST_CLIPBOARD"\n'),
        ("wl-paste", "#!/bin/sh\nexit 1\n"),
    ):
        executable = bin_dir / command
        executable.write_text(script)
        executable.chmod(0o755)
    url = {"local-url": source.as_uri(), "blank": ""}.get(clipboard_text, clipboard_text)
    env = os.environ | {
        "HOME": str(home),
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "KBW_CLIPBOARD": source.as_uri(),
        "GCL_TEST_CLIPBOARD": f"  {url}\n",
        "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"),
    }
    if expected_code == 0 and url != source.as_uri():
        subprocess.run(
            ["git", "config", "--global", f"url.{source.as_uri()}.insteadOf", url],
            env=env, check=True,
        )
    argv = [str(tool("kitty-clipboard-clone"))]
    result = subprocess.run(
        argv, cwd=ROOT, env=env, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == expected_code, (result.stdout, result.stderr)
    if expected_code == 0:
        clone = projects / "source"
        assert (clone / ".git").is_dir()
        origin = subprocess.check_output(
            ["git", "-C", str(clone), "config", "--get", "remote.origin.url"], text=True,
        )
        assert origin.strip() == url
        retry = subprocess.run(
            argv, cwd=ROOT, env=env, capture_output=True, text=True, timeout=10,
        )
        assert retry.returncode == 128
        assert "already exists and is not an empty directory" in retry.stderr
        assert (clone / ".git").is_dir()
    else:
        assert "Copy a Git repository URL" in result.stderr
        assert not projects.exists()
    print(None)
