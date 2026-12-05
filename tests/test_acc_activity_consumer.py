"""Public Notes rendering checks for ACC-owned daily activity."""
from types import SimpleNamespace

from src.hotkey.notes_mode_rendering import NotesRenderingMixin
from src.overlay.notes_display import _activity_counts_from_commit_graph_payload


def test_footer_displays_shared_acc_activity_without_rescanning():
    """Render the shared workspace counts without touching local Git caches.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    class Cache:
        """Provide an already published ACC activity snapshot."""
        def workspace(self):
            """Return the shared fixture counts.

            Parameters: self - cache instance.
            Returns: commits, stars and token day mappings.
            """
            print(f"self={self}")
            result = {"commits": {"2026-09-24": 3}, "stars": {"2026-09-24": 1}, "tokens": {"2026-09-24": 300}}
            print(result)
            return result
    footer = object.__new__(type("Footer", (NotesRenderingMixin,), {}))
    footer._acc_activity_cache = Cache()
    footer._projects = []
    footer._project_commit_days_cache = SimpleNamespace(peek=lambda _: (_ for _ in ()).throw(AssertionError("local Git cache used")))
    result = _activity_counts_from_commit_graph_payload(footer._commit_graph_payload_line())
    assert result == ({"2026-09-24": 3}, {"2026-09-24": 1}, {"2026-09-24": 300})
    print(None)


def test_shared_cache_refreshes_without_git_or_input_thread_io(tmp_path, monkeypatch):
    """Schedule snapshot reads off-thread and expose isolated project copies.

    Parameters: tmp_path - isolated tracker state; monkeypatch - environment override.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import json
    from src.notes.acc_activity import AccActivityCache
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    project = str(tmp_path / "project")
    alias = str(tmp_path / "alias")
    data = {"daily": {"commits": {"2026-09-24": 3}, "stars": {}, "tokens": {}}, "projects": {project: {"commits": {"2026-09-24": 2}, "stars": {}, "tokens": {}}}, "aliases": {alias: project}}
    (tmp_path / "daily_activity.json").write_text(json.dumps(data))
    scheduled, repaints = [], []
    cache = AccActivityCache(tmp_path, on_update=lambda: repaints.append(True), thread_factory=lambda target: scheduled.append(target))
    cache.prime([project])
    assert len(scheduled) == 1 and cache.workspace()["commits"] == {}
    scheduled.pop()()
    assert cache.workspace()["commits"] == {"2026-09-24": 3}
    assert cache.peek(project) == {"2026-09-24": 2}
    assert cache.peek(alias) == {"2026-09-24": 2}
    copy = cache.project(project)
    copy["commits"].clear()
    assert cache.peek(project) == {"2026-09-24": 2} and repaints == [True]
    print(None)


def test_project_graph_displays_shared_acc_project_activity():
    """Render project-specific data supplied by ACC without local collectors.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.overlay.notes_display import _commit_graph_row_activity_fields
    class Cache:
        """Provide one project's already collected snapshot."""
        def project(self, path):
            """Return the requested project's daily counts.

            Parameters: self - cache; path - project path.
            Returns: commits, stars and token maps.
            """
            print(f"self={self} path={path}")
            result = {"commits": {"2026-09-24": 2}, "stars": {"2026-09-24": 1}, "tokens": {"2026-09-24": 200}}
            print(result)
            return result
    footer = object.__new__(type("Footer", (NotesRenderingMixin,), {}))
    footer._project_commit_days_cache = Cache()
    entry = SimpleNamespace(path="/work/example", hidden=False)
    payload = footer._project_commit_graph_payload(entry, indent=3)
    assert _commit_graph_row_activity_fields(payload) == (3, {"2026-09-24": 2}, {"2026-09-24": 1}, {"2026-09-24": 200})
    print(None)


def test_notes_menu_paints_acc_runtime_with_commits_and_tokens(tmp_path, monkeypatch):
    """Render published runtime colors and labels through the Notes menu.

    Parameters: tmp_path - isolated ACC activity file; monkeypatch - environment override.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import json
    from datetime import date, timedelta
    from src.notes.acc_activity import AccActivityCache
    from src.overlay.notes_display import (
        format_completion_footer, format_notes_overlay_text, notes_overlay_markup,
    )

    today = date.today()
    yesterday = (today - timedelta(days=1)).isoformat()
    two_days_ago = (today - timedelta(days=2)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    data = {"daily": {
        "commits": {today.isoformat(): 30}, "stars": {today.isoformat(): 2},
        "tokens": {today.isoformat(): 12500},
        "runtime": {
            today.isoformat(): {"label": "1h23m", "color": "#e7c980", "seconds": 5039},
            yesterday: {"label": "59:59", "color": "#eec681", "seconds": 3599},
            two_days_ago: {"label": "~74h01m", "color": "#b1b6bc", "seconds": 266460, "estimated": True},
            tomorrow: {"label": "9h00m", "color": "#78ff67", "seconds": 32400},
            (today - timedelta(days=3)).isoformat(): {"label": "2h60m", "color": "#78ff67"},
        },
    }}
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    (tmp_path / "daily_activity.json").write_text(json.dumps(data))
    cache = AccActivityCache(tmp_path, thread_factory=lambda worker: worker())
    cache.prime()
    footer = object.__new__(type("Footer", (NotesRenderingMixin,), {}))
    footer._acc_activity_cache = cache
    payload = footer._commit_graph_payload_line()
    bars = format_completion_footer([(1, "alpha", "0a141e", 33, 1, 3, 0)], max_line_chars=260)
    for overlay, width in (("\n".join((payload, *bars)), 260), (payload, 120)):
        plain, markup = notes_overlay_markup(format_notes_overlay_text(overlay, width))
        assert "1h23m" in plain and 'foreground="#e7c980"' in markup
        assert "59:59" in plain and 'foreground="#eec681"' in markup
        assert "~74h01m" in plain and 'foreground="#b1b6bc"' in markup
        assert "★2" in plain and "12K" in plain
        assert "9h00m" not in plain and "2h60m" not in plain
        assert all(len(line) <= width for line in plain.splitlines())
    print(None)


def test_notes_menu_shows_afk_order_and_equal_width_meters(tmp_path, monkeypatch):
    """Show AFK activity order and equal-width meters in both workspace footer layouts.

    Parameters: tmp_path - isolated ACC snapshot directory; monkeypatch - isolated date and state path.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import json
    from datetime import date
    from unittest.mock import MagicMock

    import pytest
    from src.notes.acc_activity import AccActivityCache
    from src.overlay import notes_display as display
    from src.overlay.token_meter import extract_token_meter_regions

    monkeypatch.setattr(display, "date", MagicMock(wraps=date))
    display.date.today.return_value = date(2026, 11, 25)
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    (tmp_path / "daily_activity.json").write_text(json.dumps({"daily": {
        "minus_stars": {"2026-11-22": 1},
        "stars": {"2026-11-22": 2},
        "commits": {"2026-11-22": 37},
        "tokens": {"2026-11-22": 1000, "2026-11-21": 2000},
        "runtime": {
            "2026-11-22": {"seconds": 86400, "label": "24h00m", "color": "#78ff67"},
            "2026-11-25": {"seconds": 7200, "label": "~2h00m", "color": "#b1b6bc", "estimated": True},
            "2026-11-21": {"seconds": 46800, "label": "13h00m", "color": "#78ff67"},
            "2026-11-16": {"seconds": -1},
            "2026-11-17": {"seconds": float("nan")},
            "2026-11-28": {"seconds": 86400},
        },
    }}))
    cache = AccActivityCache(tmp_path, thread_factory=lambda worker: worker())
    cache.prime()
    footer = object.__new__(type("Footer", (NotesRenderingMixin,), {}))
    footer._acc_activity_cache = cache
    payload = footer._commit_graph_payload_line()
    bars = display.format_completion_footer([(1, "alpha", "0a141e", 33, 1, 3, 0)], max_line_chars=260)
    for overlay, width in ((payload, 120), ("\n".join((payload, *bars)), 260)):
        plain, markup = display.notes_overlay_markup(display.format_notes_overlay_text(overlay, width))
        header = next(row for row in plain.splitlines() if "~26h00m" in row)
        fields = header.split()
        start = fields.index("~26h00m") - 2
        assert fields[start:start + 9] == ["48", "1.0K", "~26h00m", "47", "2.0K", "13h00m", "46", "0K", "0s"]
        assert all(len(line) <= width for line in plain.splitlines())
        clean, regions = extract_token_meter_regions(markup)
        time_meters = [region for region in regions if region.color == "6e599e"]
        token_meters = [region for region in regions if region.color == "164e63"]
        assert len(time_meters) == len(token_meters) == 11
        assert sum(region.fraction for region in time_meters) == pytest.approx(10.5, abs=.0001)
        assert sum(region.fraction for region in token_meters) == pytest.approx(10.5, abs=.0001)
        encoded = plain.encode()
        assert all(region.end - region.start == 5 for region in regions)
        assert [encoded[region.start:region.end].decode() for region in time_meters].count("24h00") == 1
        assert [encoded[region.start:region.end].decode() for region in token_meters].count(" 2.0K") == 1
        sunday = next(row for row in plain.splitlines() if row.lstrip().startswith("Sun"))
        assert sunday.split()[1:6] == ["★1", "★2", "37", "1.0K", "24h00m"]
        assert '#6e599e' not in clean and '#164e63' not in clean
    print(None)
