"""Tests for ResetScheduleProvider reading the agentic-cli-status snapshot."""

import json
from datetime import datetime, timezone

from src.notes.reset_schedule import (
    ResetScheduleProvider,
    default_status_path,
)


def _write_status(path, clis):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"clis": clis}), encoding="utf-8")


def _provider(tmp_path):
    return ResetScheduleProvider(status_path=tmp_path / "agentic-cli-status" / "status.json")


def test_default_status_path_honors_xdg_state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = default_status_path()
    assert path == tmp_path / "state" / "agentic-cli-status" / "status.json"


def test_default_status_path_falls_back_to_local_state(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    path = default_status_path(home=tmp_path)
    assert path == tmp_path / ".local" / "state" / "agentic-cli-status" / "status.json"


def test_installed_true_only_when_state_dir_exists(tmp_path):
    provider = _provider(tmp_path)
    assert provider.installed() is False
    (tmp_path / "agentic-cli-status").mkdir(parents=True)
    assert provider.installed() is True


def test_next_reset_picks_soonest_future_window_for_codex(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    soon = int((now.timestamp())) + 3600
    later = int((now.timestamp())) + 7200
    _write_status(
        provider._status_path,
        {
            "codex": {
                "windows": [
                    {"label": "week", "resets_at": later},
                    {"label": "5h", "resets_at": soon},
                ]
            }
        },
    )
    result = provider.next_reset_for("ca", now=now)
    assert result == datetime.fromtimestamp(soon, tz=timezone.utc)


def test_next_reset_maps_each_known_harness_to_its_cli(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    ts = int(now.timestamp()) + 60
    _write_status(
        provider._status_path,
        {
            "codex": {"windows": [{"resets_at": ts}]},
            "claude_code": {"windows": [{"resets_at": ts + 10}]},
            "grok": {"windows": [{"resets_at": ts + 20}]},
            "openrouter": {"windows": [{"resets_at": ts + 30}]},
        },
    )
    assert provider.next_reset_for("ca", now=now).timestamp() == ts
    assert provider.next_reset_for("cca", now=now).timestamp() == ts + 10
    assert provider.next_reset_for("ga", now=now).timestamp() == ts + 20
    assert provider.next_reset_for("oa", now=now).timestamp() == ts + 30


def test_next_reset_none_for_untracked_harness(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    _write_status(provider._status_path, {"codex": {"windows": [{"resets_at": int(now.timestamp()) + 60}]}})
    assert provider.next_reset_for("qa", now=now) is None
    assert provider.next_reset_for(None, now=now) is None


def test_next_reset_ignores_past_windows(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    _write_status(
        provider._status_path,
        {"codex": {"windows": [{"resets_at": int(now.timestamp()) - 60}]}},
    )
    assert provider.next_reset_for("ca", now=now) is None


def test_next_reset_none_when_snapshot_missing_or_malformed(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    assert provider.next_reset_for("ca", now=now) is None
    provider._status_path.parent.mkdir(parents=True)
    provider._status_path.write_text("{not json", encoding="utf-8")
    assert provider.next_reset_for("ca", now=now) is None


def _codex_status(top_windows, instances):
    return {
        "codex": {
            "selected": 1,
            "windows": top_windows,
            "instances": instances,
        }
    }


def test_next_reset_uses_the_selected_codex_instance_not_cx1(tmp_path):
    """R must wait on the note's CX, not the top-level CX1 windows."""
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    cx1_reset = int(now.timestamp()) + 3600
    cx3_reset = int(now.timestamp()) + 4 * 3600
    _write_status(
        provider._status_path,
        _codex_status(
            [{"label": "5h", "used_percent": 100, "resets_at": cx1_reset}],
            [
                {
                    "id": 1,
                    "selected": True,
                    "windows": [
                        {"label": "5h", "used_percent": 100, "resets_at": cx1_reset}
                    ],
                },
                {
                    "id": 3,
                    "selected": False,
                    "windows": [
                        {"label": "5h", "used_percent": 0, "resets_at": int(now.timestamp()) + 1800},
                        {"label": "week", "used_percent": 100, "resets_at": cx3_reset},
                    ],
                },
            ],
        ),
    )
    result = provider.next_reset_for("ca", now=now, codex_instance=3)
    assert result == datetime.fromtimestamp(cx3_reset, tz=timezone.utc)


def test_exhausted_5h_window_is_used_when_the_weekly_window_has_room(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    five_hour = int(now.timestamp()) + 2 * 3600
    weekly = int(now.timestamp()) + 5 * 24 * 3600
    _write_status(
        provider._status_path,
        _codex_status(
            [{"label": "5h", "used_percent": 0, "resets_at": int(now.timestamp()) + 60}],
            [
                {
                    "id": 2,
                    "windows": [
                        {"label": "5h", "used_percent": 100, "resets_at": five_hour},
                        {"label": "week", "used_percent": 16, "resets_at": weekly},
                    ],
                }
            ],
        ),
    )
    result = provider.next_reset_for("ca", now=now, codex_instance=2)
    assert result == datetime.fromtimestamp(five_hour, tz=timezone.utc)


def test_unselected_codex_prefers_usable_5h_room_over_a_fuller_week(tmp_path):
    """5h headroom outranks weekly headroom when both windows can fund it."""
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    cx1_reset = int(now.timestamp()) + 3 * 3600
    cx2_reset = int(now.timestamp()) + 5 * 3600
    _write_status(
        provider._status_path,
        _codex_status(
            [{"label": "5h", "used_percent": 80, "resets_at": int(now.timestamp()) + 60}],
            [
                {
                    "id": 1,
                    "windows": [
                        {"label": "5h", "used_percent": 0, "resets_at": cx1_reset},
                        {"label": "week", "used_percent": 40, "resets_at": cx1_reset + 86400},
                    ],
                },
                {
                    "id": 2,
                    "windows": [
                        {"label": "5h", "used_percent": 30, "resets_at": cx2_reset},
                        {"label": "week", "used_percent": 0, "resets_at": cx2_reset + 86400},
                    ],
                },
            ],
        ),
    )
    result = provider.next_reset_for("ca", now=now)
    assert result == datetime.fromtimestamp(cx1_reset, tz=timezone.utc)


def test_weekly_budget_caps_a_full_5h_window_at_twenty_percent(tmp_path):
    """100% of the 5h window is only 20% of weekly, so a thin week cannot win."""
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    cx1_reset = int(now.timestamp()) + 3600
    cx2_reset = int(now.timestamp()) + 6 * 3600
    _write_status(
        provider._status_path,
        _codex_status(
            [{"label": "5h", "used_percent": 0, "resets_at": cx1_reset}],
            [
                {
                    "id": 1,
                    "windows": [
                        {"label": "5h", "used_percent": 0, "resets_at": cx1_reset},
                        {"label": "week", "used_percent": 90, "resets_at": cx1_reset + 86400},
                    ],
                },
                {
                    "id": 2,
                    "windows": [
                        {"label": "5h", "used_percent": 40, "resets_at": cx2_reset},
                        {"label": "week", "used_percent": 10, "resets_at": cx2_reset + 86400},
                    ],
                },
            ],
        ),
    )
    result = provider.next_reset_for("ca", now=now)
    assert result == datetime.fromtimestamp(cx2_reset, tz=timezone.utc)


def test_equal_availability_keeps_the_higher_codex_instance(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    cx1_reset = int(now.timestamp()) + 3600
    cx2_reset = int(now.timestamp()) + 7200
    _write_status(
        provider._status_path,
        _codex_status(
            [{"label": "5h", "used_percent": 40, "resets_at": cx1_reset}],
            [
                {
                    "id": 1,
                    "windows": [
                        {"label": "5h", "used_percent": 40, "resets_at": cx1_reset},
                        {"label": "week", "used_percent": 20, "resets_at": cx1_reset + 86400},
                    ],
                },
                {
                    "id": 2,
                    "windows": [
                        {"label": "5h", "used_percent": 40, "resets_at": cx2_reset},
                        {"label": "week", "used_percent": 20, "resets_at": cx2_reset + 86400},
                    ],
                },
            ],
        ),
    )
    result = provider.next_reset_for("ca", now=now)
    assert result == datetime.fromtimestamp(cx2_reset, tz=timezone.utc)


def test_fully_reset_codex_fleet_uses_cx1(tmp_path):
    """A fleet sitting at zero usage schedules on CX1, not the higher id."""
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    cx1_reset = int(now.timestamp()) + 5 * 3600
    cx2_reset = int(now.timestamp()) + 3600
    _write_status(
        provider._status_path,
        _codex_status(
            [{"label": "5h", "used_percent": 0, "resets_at": cx2_reset}],
            [
                {
                    "id": 1,
                    "windows": [
                        {"label": "5h", "used_percent": 0, "resets_at": cx1_reset},
                        {"label": "week", "used_percent": 0, "resets_at": cx1_reset + 86400},
                    ],
                },
                {
                    "id": 2,
                    "windows": [
                        {"label": "5h", "used_percent": 0, "resets_at": cx2_reset},
                        {"label": "week", "used_percent": 0, "resets_at": cx2_reset + 86400},
                    ],
                },
            ],
        ),
    )
    result = provider.next_reset_for("ca", now=now)
    assert result == datetime.fromtimestamp(cx1_reset, tz=timezone.utc)


def test_fully_reset_fleet_without_cx1_uses_the_lowest_id(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    cx2_reset = int(now.timestamp()) + 5 * 3600
    cx3_reset = int(now.timestamp()) + 3600
    _write_status(
        provider._status_path,
        _codex_status(
            [],
            [
                {
                    "id": 2,
                    "windows": [
                        {"label": "5h", "used_percent": 0, "resets_at": cx2_reset},
                        {"label": "week", "used_percent": 0, "resets_at": cx2_reset + 86400},
                    ],
                },
                {
                    "id": 3,
                    "windows": [
                        {"label": "5h", "used_percent": 0, "resets_at": cx3_reset},
                        {"label": "week", "used_percent": 0, "resets_at": cx3_reset + 86400},
                    ],
                },
            ],
        ),
    )
    result = provider.next_reset_for("ca", now=now)
    assert result == datetime.fromtimestamp(cx2_reset, tz=timezone.utc)


def test_next_reset_survives_windows_without_reset_epoch(tmp_path):
    provider = _provider(tmp_path)
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    good = int(now.timestamp()) + 120
    _write_status(
        provider._status_path,
        {
            "codex": {
                "windows": [
                    {"label": "week"},
                    {"label": "5h", "resets_at": None},
                    {"label": "day", "resets_at": good},
                ]
            }
        },
    )
    assert provider.next_reset_for("ca", now=now).timestamp() == good


def test_account_limits_ignore_invalid_rows_and_prefer_weekly_limits():
    """Compare native account decisions with the published limit rules.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.notes import reset_schedule as schedule

    now = datetime.fromtimestamp(100, timezone.utc)
    five = {"label": "5HR", "used_percent": 100, "resets_at": 200}
    week = {"label": " 7d ", "used_percent": 100, "resets_at": 300}
    day = {"label": "daily", "used_percent": 100, "resets_at": 400}
    invalid = {"label": "week", "used_percent": True, "resets_at": False}
    for rows, availability, epoch, reason in [
        ([None, invalid], None, None, "none"),
        ([day, week, five], (0, 0), 300, "both_exhausted"),
        ([day], (0, 0), 400, "24h_exhausted"),
        ([week], (0, 0), 300, "week_exhausted"),
        ([five], (0, 100), 200, "5h_exhausted"),
        ([dict(week, used_percent=90)], (50, 10), 300, "soonest"),
    ]:
        expected = datetime.fromtimestamp(epoch, timezone.utc) if epoch else None
        assert schedule.choose_codex_reset(rows, now) == (expected, reason), rows
        assert schedule.codex_account_availability(rows) == availability, rows
    accounts = [{"id": True}, {"id": 0}, {"id": 3, "windows": [five]}, {"id": 4}]
    assert schedule.default_reset_codex_instance(accounts) == 3
    assert schedule.choose_best_codex_instance(accounts) == 3
    assert not schedule.codex_fleet_fully_reset(accounts)
    print(None)
