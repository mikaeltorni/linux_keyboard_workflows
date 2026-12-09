"""Tests for the §+¨ Codex login picker helpers and overlay."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from evdev import InputEvent, ecodes

from src.hotkey.notes_mode_codex_instance import (
    apply_codex_instance_retarget,
    focused_codex_tmux_name,
    format_codex_instance_row,
    load_codex_instance_rows,
    remaining_window_percents,
    tmux_name_for_kitty_pid,
    tmux_name_from_kitty_title,
)


def test_tmux_name_from_kitty_title_reads_acc_prefix() -> None:
    """Wrapped Kitty titles expose the acc-* pane name for retarget."""
    assert (
        tmux_name_from_kitty_title(
            "[acc-codex0:Kitty window bug - linux_lmstudio_local_agents]"
        )
        == "acc-codex0"
    )
    assert tmux_name_from_kitty_title("ai description - project - worktree") == ""
    assert tmux_name_from_kitty_title(None) == ""


def test_tmux_name_for_kitty_pid_matches_attached_codex_client() -> None:
    """A focused Kitty PID resolves through one bounded tmux client query."""
    calls: list[list[str]] = []

    def fake_run(command, **_kwargs):
        calls.append(list(command))
        return SimpleNamespace(
            returncode=0,
            stdout=(
                "41375\tacc-codex-first\n"
                "45921\tacc-openrouter-other\n"
                "45953\tacc-codex-focused\n"
            ),
            stderr="",
        )

    environments = {
        41375: {"KITTY_PID": "44698", "WINDOWID": "92274702"},
        45921: {"KITTY_PID": "44698"},
        45953: {"KITTY_PID": "44698", "WINDOWID": "90177550"},
    }

    assert (
        tmux_name_for_kitty_pid(
            44698,
            90177550,
            run=fake_run,
            which=lambda _name: "/usr/bin/tmux",
            environ_provider=lambda pid: environments.get(pid, {}),
        )
        == "acc-codex-focused"
    )
    assert calls == [
        [
            "/usr/bin/tmux",
            "list-clients",
            "-F",
            "#{client_pid}\t#{session_name}",
        ]
    ]


def test_focused_codex_tmux_uses_pid_with_human_window_title() -> None:
    """Human ACC titles still resolve to the exact attached tmux session."""
    window = SimpleNamespace(
        pid=44698,
        window_id=90177550,
        title="Codex instance selection - phrase_automation - worktree",
    )
    result = SimpleNamespace(
        returncode=0,
        stdout="45953\tacc-codex-df90f3f4767e\n",
        stderr="",
    )

    assert (
        focused_codex_tmux_name(
            window_provider=lambda: window,
            run=lambda *_args, **_kwargs: result,
            which=lambda _name: "/usr/bin/tmux",
            environ_provider=lambda _pid: {"KITTY_PID": "44698"},
        )
        == "acc-codex-df90f3f4767e"
    )


def test_focused_codex_tmux_keeps_legacy_title_fallback() -> None:
    """Older ACC titles remain usable when tmux client lookup is unavailable."""
    window = SimpleNamespace(
        pid=44698,
        window_id=90177550,
        title="[acc-codex0:legacy title]",
    )

    assert (
        focused_codex_tmux_name(
            window_provider=lambda: window,
            run=lambda *_args, **_kwargs: SimpleNamespace(
                returncode=1, stdout="", stderr="no server"
            ),
            which=lambda _name: "/usr/bin/tmux",
            environ_provider=lambda _pid: {},
        )
        == "acc-codex0"
    )


def test_remaining_window_percents_matches_status_bar_digits() -> None:
    """Picker digits are remaining capacity, same as the CX 54·36 bar."""
    assert (
        remaining_window_percents(
            [
                {"label": "5h", "used_percent": 46.0},
                {"label": "week", "used_percent": 64.0},
            ]
        )
        == "54·36"
    )
    assert remaining_window_percents([]) == "—"


def test_load_codex_instance_rows_reads_snapshot(tmp_path: Path, monkeypatch) -> None:
    """Show remaining percentages for each registered login.

    Parameters: tmp_path - isolated data directory; monkeypatch - environment fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    (tmp_path / "codex-instances.json").write_text(json.dumps({"instances": [{"id": 1}, {"id": 2}, {"id": 3}]}))
    status = tmp_path / "status.json"
    status.write_text(
        json.dumps(
            {
                "clis": {
                    "codex": {
                        "selected": 2,
                        "instances": [
                            {
                                "id": 1,
                                "label": "team",
                                "plan": "team",
                                "windows": [
                                    {"used_percent": 46.0},
                                    {"used_percent": 64.0},
                                ],
                            },
                            {
                                "id": 2,
                                "label": "main",
                                "plan": "plus",
                                "selected": True,
                                "windows": [
                                    {"used_percent": 10.0},
                                    {"used_percent": 17.0},
                                ],
                            },
                            {
                                "id": 3,
                                "label": "spare",
                                "plan": "plus",
                                "windows": [{"used_percent": 25.0}],
                            },
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = load_codex_instance_rows(status)
    assert [row["id"] for row in rows] == [1, 2, 3]
    assert rows[0]["remaining"] == "54·36"
    assert rows[1]["remaining"] == "90·83"
    assert rows[0]["selected"] is False
    assert rows[1]["selected"] is True
    assert "▶" not in format_codex_instance_row(rows[1], marked=False)
    assert format_codex_instance_row(rows[0], marked=True).startswith("▶ CX1")
    print(None)


def test_note_override_picker_applies_digit_and_returns_to_note() -> None:
    """Digit selection stores a per-note override without retargeting ACC."""
    from src.hotkey.notes_mode_codex_instance import NotesCodexInstanceMixin

    class _Store:
        def __init__(self) -> None:
            self.calls: list[tuple[str, int | None]] = []

        def update_agent_codex_instance_by_id(
            self, note_id: str, instance_id: int | None
        ) -> SimpleNamespace:
            self.calls.append((note_id, instance_id))
            return SimpleNamespace(id=note_id)

    class _Overlay:
        def update(self, _text: str) -> None:
            return None

    class _Picker(NotesCodexInstanceMixin):
        def __init__(self) -> None:
            self.overlay = _Overlay()
            self.mode = "codex_instance"
            self.active = True
            self.cursor = 0
            self.revealed = 1
            self.store = _Store()
            self._codex_instance_picker = {
                "purpose": "note_override",
                "note_id": "note-2",
                "store": self.store,
                "rows": [{"id": 1}, {"id": 2}, {"id": 3}],
                "cursor": 0,
            }
            self.retargets = 0

        def log_entry(self, *_args, **_kwargs) -> None:
            return None

        def _reload_active_selection(self, _note_id: str) -> None:
            return None

        def _render_view(self) -> str:
            return "notes"

        def _render_codex_instance_picker(self) -> str:
            return "picker"

    picker = _Picker()

    picker._handle_codex_instance(
        InputEvent(0, 0, ecodes.EV_KEY, ecodes.KEY_2, 1)
    )

    assert picker.store.calls == [("note-2", 2)]
    assert picker.mode == "view"
    assert picker.active is True
    assert picker._codex_instance_picker is None


def test_note_override_picker_zero_clears_override() -> None:
    """Zero is the dedicated clear hotkey for a note's CX override."""
    from src.hotkey.notes_mode_codex_instance import NotesCodexInstanceMixin

    class _Store:
        def __init__(self) -> None:
            self.calls: list[tuple[str, int | None]] = []

        def update_agent_codex_instance_by_id(self, note_id, instance_id):
            self.calls.append((note_id, instance_id))
            return SimpleNamespace(id=note_id)

    class _Picker(NotesCodexInstanceMixin):
        def __init__(self) -> None:
            self.overlay = SimpleNamespace(update=lambda _text: None)
            self.mode = "codex_instance"
            self.active = True
            self.store = _Store()
            self._codex_instance_picker = {
                "purpose": "note_override",
                "note_id": "note-2",
                "store": self.store,
                "rows": [{"id": 2}],
                "cursor": 0,
            }

        def log_entry(self, *_args, **_kwargs) -> None:
            return None

        def _reload_active_selection(self, _note_id: str) -> None:
            return None

        def _render_view(self) -> str:
            return "notes"

    picker = _Picker()
    picker._handle_codex_instance(
        InputEvent(0, 0, ecodes.EV_KEY, ecodes.KEY_0, 1)
    )

    assert picker.store.calls == [("note-2", None)]
    assert picker.mode == "view"


def test_apply_codex_instance_retarget_forwards_tmux() -> None:
    """Enter on a row runs acc ca instance retarget N --tmux acc-*."""
    captured: list[list[str]] = []

    def fake_run(command, **_kwargs):
        captured.append(list(command))
        return SimpleNamespace(returncode=0, stdout="selected Codex instance 2", stderr="")

    code, message = apply_codex_instance_retarget(
        2, "acc-codex0", run=fake_run
    )
    assert code == 0
    assert "selected Codex instance 2" in message
    assert captured == [
        ["acc", "ca", "instance", "retarget", "2", "--tmux", "acc-codex0"]
    ]


def test_picker_enter_retargets_and_closes() -> None:
    """Enter applies the highlighted login and tears the overlay down."""
    from src.hotkey.notes_mode_codex_instance import NotesCodexInstanceMixin

    class _Overlay:
        def __init__(self) -> None:
            self.hidden = False

        def set_color(self, _color: str) -> None:
            return None

        def show(self, *_args, **_kwargs) -> None:
            return None

        def update(self, _text: str) -> None:
            return None

        def hide(self) -> None:
            self.hidden = True

    class _Picker(NotesCodexInstanceMixin):
        def __init__(self) -> None:
            self.overlay = _Overlay()
            self.active = False
            self.mode = "view"
            self._reset_schedule = None
            self._codex_instance_picker = None
            self._codex_retarget_run = lambda command, **_k: SimpleNamespace(
                returncode=0, stdout="ok", stderr=""
            )
            self.commands: list[list[str]] = []

            real = self._codex_retarget_run

            def capture(command, **kwargs):
                self.commands.append(list(command))
                return real(command, **kwargs)

            self._codex_retarget_run = capture

        def log_entry(self, *_args, **_kwargs) -> None:
            return None

        def reset(self) -> None:
            self.active = False
            self.mode = "view"
            self.overlay.hide()

        def _render_codex_instance_picker(self) -> str:
            return "picker"

    picker = _Picker()
    picker._codex_instance_picker = {
        "rows": [{"id": 2, "label": "main", "remaining": "90·83", "selected": True}],
        "cursor": 0,
        "tmux_name": "acc-codex0",
    }
    picker.mode = "codex_instance"
    picker.active = True
    picker._handle_codex_instance(
        InputEvent(0, 0, ecodes.EV_KEY, ecodes.KEY_ENTER, 1)
    )
    assert picker.commands == [
        ["acc", "ca", "instance", "retarget", "2", "--tmux", "acc-codex0"]
    ]
    assert picker.active is False


def test_account_picker_hides_weekly_floor_until_reset(tmp_path, monkeypatch):
    """Cycle only selectable Codex accounts and restore a tile at its reset.

    Parameters: tmp_path - isolated ACC state; monkeypatch - state and time fixtures.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, monkeypatch={monkeypatch}")
    import time

    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    (tmp_path / "codex-instances.json").write_text(json.dumps({
        "instances": [{"id": instance} for instance in (1, 2, 3)],
    }))
    availability = tmp_path / "agent_status_snapshot.json"
    for deadline, expected in ((time.time() + 60, [1, 3]), (time.time() - 1, [1, 2, 3])):
        availability.write_text(json.dumps({"codex_weekly_restricted": {"2": deadline}}))
        rows = load_codex_instance_rows(tmp_path / "status.json")
        assert [row["id"] for row in rows] == expected, deadline
    print(None)
