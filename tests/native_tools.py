"""Build and run the native command-line tools for public-command tests."""

import atexit
import functools
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


@functools.lru_cache(maxsize=None)
def tool(name):
    """Return a freshly built native tool.

    Parameters: name - program name in dist/.
    Returns: the executable path.
    """
    print(f"name={name}")
    build = subprocess.run(
        ["bash", str(PROJECT / "scripts" / "build_rust_tools.sh")],
        text=True, capture_output=True, timeout=900,
    )
    assert build.returncode == 0, build.stderr
    result = Path(build.stdout.splitlines()[-1]) / name
    print(result)
    return result


@functools.lru_cache(maxsize=None)
def example(name):
    """Return a freshly built test driver, which is never installed.

    Parameters: name - program in rust/examples/.
    Returns: the executable path.
    """
    print(f"name={name}")
    target = PROJECT / "rust" / "target"
    build = subprocess.run(
        ["cargo", "build", "--release", "--locked", "--manifest-path",
         str(PROJECT / "rust" / "Cargo.toml"), "--target-dir", str(target), "--example", name],
        text=True, capture_output=True, timeout=900,
    )
    assert build.returncode == 0, build.stderr
    result = target / "release" / "examples" / name
    print(result)
    return result


@functools.lru_cache(maxsize=None)
def python_command():
    """Write the pa-python command the installer normally provides.

    Parameters: none.
    Returns: its folder, ready to prepend to PATH and removed when the run ends.
    """
    print("parameters=none")
    directory = Path(tempfile.mkdtemp(prefix="pa-python-"))
    atexit.register(shutil.rmtree, directory, ignore_errors=True)
    command = directory / "pa-python"
    command.write_text(
        f"#!/bin/sh\nPYTHONPATH='{PROJECT}' exec '{sys.executable}' -c "
        "'from src.app import main; main()' \"$@\"\n",
        encoding="utf-8",
    )
    command.chmod(0o755)
    print(directory)
    return directory


def run_pa(source, cache, *args, path=None, **settings):
    """Run the installed-style pa command from a source directory.

    Parameters: source - working directory; cache - isolated cache; args - CLI tokens;
        path - optional PATH override; settings - extra environment variables.
    Returns: completed CLI process with its text output.
    """
    print(f"source={source}, cache={cache}, args={args}, path={path}, settings={settings}")
    python_path = python_command()
    env = {
        **os.environ,
        "XDG_CACHE_HOME": str(cache),
        "XDG_STATE_HOME": str(cache.parent / "state"),
        "KBW_PROJECT_DIR": str(PROJECT),
        "KBW_CONFIG_DIR": str(cache.parent / "config"),
        "KBW_DEBUG": "",
        "PATH": f"{python_path}:{path or os.environ['PATH']}",
        **settings,
    }
    result = subprocess.run(
        [str(tool("pa")), *args], cwd=source, env=env, text=True, capture_output=True, timeout=30
    )
    print(result)
    return result
