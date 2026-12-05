"""ACC-published daily token consumer tests; no real account files."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from src.notes.token_usage import DailyTokenCache, acc_daily_path, scan_daily_tokens, scan_token_usage
from src.overlay.commit_graph import commit_grid_cells


def _publish(home: Path, daily: dict[str, int], by_project: dict[str, dict[str, int]]) -> Path:
    path = acc_daily_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"daily": daily, "by_project": by_project}), encoding="utf-8")
    return path


def test_scan_reads_acc_published_workspace_and_project_totals(tmp_path):
    project = tmp_path / "widget"
    _publish(
        tmp_path,
        {"2026-09-24": 400},
        {str(project): {"2026-09-24": 330}, str(tmp_path / "other"): {"2026-09-24": 70}},
    )

    assert scan_daily_tokens(tmp_path) == {"2026-09-24": 400}
    assert scan_token_usage(tmp_path)[str(project)] == {"2026-09-24": 330}


def test_cache_never_scans_from_peek(tmp_path, monkeypatch):
    cache = DailyTokenCache(tmp_path)
    monkeypatch.setattr("src.notes.token_usage.read_acc_daily_token_usage", lambda path: {
        "daily": {"2026-09-24": 6_700_000},
        "by_project": {str(tmp_path / "project"): {"2026-09-24": 6_700_000}},
    })
    assert cache.peek() == {}
    cache._refresh()
    assert cache.peek() == {"2026-09-24": 6_700_000}
    assert cache.peek_project(tmp_path / "project") == {"2026-09-24": 6_700_000}
    assert cache.peek_project(tmp_path / "other") == {}


def test_project_assignment_uses_acc_worktree_mapped_paths(tmp_path):
    project = tmp_path / "widget"
    _publish(tmp_path, {"2026-09-24": 100}, {str(project): {"2026-09-24": 100}})
    cache = DailyTokenCache(tmp_path)
    cache._refresh()

    assert cache.peek() == {"2026-09-24": 100}
    assert cache.peek_project(project) == {"2026-09-24": 100}
    assert cache.peek_project(tmp_path / ".worktrees/widget/widget_feat-work") == {"2026-09-24": 100}


def test_retained_source_totals_remain_after_cli_files_disappear(tmp_path):
    _publish(tmp_path, {"2026-09-24": 100}, {str(tmp_path / "project"): {"2026-09-24": 100}})
    assert scan_daily_tokens(tmp_path) == {"2026-09-24": 100}
    # No CLI histories exist under tmp_path; the published ACC document is the
    # source of truth, including totals ACC retained after a file disappeared.
    assert not list(tmp_path.glob(".codex*"))
    cache = DailyTokenCache(tmp_path)
    cache._refresh()
    assert cache.peek() == {"2026-09-24": 100}
    assert cache.peek_project(tmp_path / "project") == {"2026-09-24": 100}


def test_graph_cells_use_acc_published_daily_totals(tmp_path):
    _publish(tmp_path, {"2026-09-24": 6_700_000}, {str(tmp_path / "widget"): {"2026-09-24": 6_700_000}})
    cache = DailyTokenCache(tmp_path)
    cache._refresh()
    rows = commit_grid_cells(
        {}, token_counts=cache.peek(), weeks=1, end_date=date(2026, 9, 24),
    )
    glyphs = [cell.glyph.strip() for row in rows for cell in row if cell.glyph.strip()]
    assert any("6.7M" in glyph for glyph in glyphs)
    assert cache.peek_project(tmp_path / "widget") == {"2026-09-24": 6_700_000}


def test_cache_refresh_is_bounded_and_never_blocks_peek(tmp_path, monkeypatch):
    calls = []
    clock = [100.0]
    monkeypatch.setattr("src.notes.token_usage.time.monotonic", lambda: clock[0])
    monkeypatch.setattr(
        "src.notes.token_usage.read_acc_daily_token_usage",
        lambda path: calls.append(path) or {
            "daily": {"2026-09-24": len(calls)},
            "by_project": {str(tmp_path): {"2026-09-24": len(calls)}},
        },
    )

    class _Thread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr("src.notes.token_usage.threading.Thread", _Thread)
    cache = DailyTokenCache(tmp_path, ttl_seconds=60)
    cache.prime()
    cache.prime()
    assert cache.peek() == {"2026-09-24": 1}
    assert len(calls) == 1
    clock[0] += 61
    cache.prime()
    assert cache.peek() == {"2026-09-24": 2}
    assert len(calls) == 2
