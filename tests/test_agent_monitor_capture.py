"""Capturing many agent terminals with one tmux process."""

from src import native

# Stands in for tmux: stops at the first unknown session, as tmux does.
FAKE_TMUX = """#!/bin/bash
echo run >> "$KBW_TEST_CALLS"
while [ $# -gt 0 ]; do
  case $1 in
    capture-pane)
      [ "$5" = acc-gone ] && exit 1
      printf '\\033[1mhello %s\\033[0m\\n' "$5"; shift 7 ;;
    display-message) echo "$3"; shift 3 ;;
    *) shift ;;
  esac
done
"""


def test_one_tmux_process_reads_every_session(tmp_path, monkeypatch):
    """Readable sessions survive one that has just ended.

    Parameters: tmp_path - test directory; monkeypatch - environment changes.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    tmux, calls = tmp_path / "tmux", tmp_path / "calls"
    tmux.write_text(FAKE_TMUX, encoding="utf-8")
    tmux.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("KBW_TEST_CALLS", str(calls))
    assert native.call("capture_panes", sessions=["acc-a", "acc-b", "acc-c"], line_count=40) == {
        "acc-a": "hello acc-a\n", "acc-b": "hello acc-b\n", "acc-c": "hello acc-c\n",
    }
    assert calls.read_text() == "run\n"
    assert native.call("capture_panes", sessions=["acc-a", "acc-gone", "acc-c"], line_count=40) == {
        "acc-a": "hello acc-a\n", "acc-gone": None, "acc-c": "hello acc-c\n",
    }
    monkeypatch.setenv("PATH", str(tmp_path / "missing"))
    assert native.call("capture_panes", sessions=["acc-a"], line_count=40) == {"acc-a": None}
    print(None)
