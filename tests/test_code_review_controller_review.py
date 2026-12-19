"""Tests for test_code_review_controller: review scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_review_renders_colored_numbered_diff_and_hotkey_legend(tmp_path):
    controller, overlay, *_ = _controller(tmp_path)

    controller.open()

    text = overlay.last_text()
    assert ("color", CODE_REVIEW_OVERLAY_COLOR) in overlay.calls
    assert "src/a.py" in text
    assert "2    │ -two" in text
    assert "     2 │ +TWO" in text
    assert "Alt+↑/↓ sessions" in text
    assert "Ctrl+Alt+↑/↓ worktrees" in text




def test_review_context_rows_show_a_single_line_number(tmp_path):
    """Lines without additions/removals print one number, not the old/new pair.

    Parameters: tmp_path - isolated review workspace.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()

    text = overlay.last_text()
    context_row = next(
        row for row in text.splitlines()
        if row.startswith(REVIEW_CONTEXT_ROW_MARKER) and "│  one" in row
    )
    added_row = next(
        row for row in text.splitlines() if row.startswith(REVIEW_ADDED_ROW_MARKER)
    )
    # One number (new-file column) with a blank old column, not the pair.
    assert "       1 │  one" in context_row
    assert "   1   1 │" not in text
    # The separator still lines up with added rows.
    assert context_row.index("│") == added_row.index("│")
    print(None)




def test_review_context_row_with_shifted_numbers_shows_one_number(tmp_path):
    """A context row after a removal (old != new) still prints one number.

    Parameters: tmp_path - isolated review workspace.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    lines = (
        DiffLine("context", "before", 4, 4),
        DiffLine("removed", "gone", 5, None),
        DiffLine("context", "shifted", 6, 5),
    )
    files = (DiffFile("src/a.py", "src/a.py", "modified", lines, deletions=1),)
    workspace = ReviewWorkspace(
        root=tmp_path,
        branch="feature/shift",
        files=files,
        worktrees=(WorktreeInfo(tmp_path, "feature/shift"),),
        snapshot="shift-snapshot",
    )
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    repository.workspace = workspace
    controller.open()

    text = overlay.last_text()
    shifted_row = next(
        row for row in text.splitlines()
        if row.startswith(REVIEW_CONTEXT_ROW_MARKER) and "shifted" in row
    )
    # Single new-file number (5), never the old/new pair (6  5).
    assert "       5 │  shifted" in shifted_row
    assert "6" not in shifted_row.split("│")[0]
    print(None)




def test_review_back_and_close_keys_follow_f1(tmp_path):
    """Navigate to the previous file and close review through its input API.

    Parameters: tmp_path - isolated review workspace.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, *_ = _controller(tmp_path)
    controller.open()
    controller.handle_key(ecodes.KEY_RIGHT)
    assert controller.file_index == 1
    controller.handle_key(ecodes.KEY_LEFT)
    assert controller.file_index == 0
    controller.handle_key(ecodes.KEY_BACKSPACE)
    assert controller.active is False
    print(None)




@pytest.mark.parametrize(
    "code",
    [ecodes.KEY_ENTER, ecodes.KEY_KPENTER, ecodes.KEY_E],
    ids=["enter", "keypad-enter", "plain-e"],
)
def test_review_enter_and_plain_e_do_not_open_cursor(tmp_path, code):
    controller, _overlay, state, _repo, cursor_calls, _completed = _controller(tmp_path)
    controller.open()
    controller.handle_key(ecodes.KEY_DOWN)
    controller.handle_key(ecodes.KEY_DOWN)
    controller.handle_key(code)

    assert state.saved == []
    assert cursor_calls == []
    assert controller.active is True




def test_review_uses_fixed_full_height_pages_with_clear_navigation(tmp_path):
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    repository.workspace = _paged_workspace(tmp_path)
    controller.open()

    first_page = overlay.last_text()
    first_height = len(first_page.splitlines())
    assert "page 1/3" in first_page
    assert "line 1/55" in first_page
    assert "PgUp/PgDn pages" in first_page
    assert "Alt+←/→ files" in first_page

    controller.handle_key(ecodes.KEY_PAGEDOWN)

    second_page = overlay.last_text()
    assert controller.line_index == 24
    assert "page 2/3" in second_page
    assert "line 25/55" in second_page
    assert len(second_page.splitlines()) == first_height

    controller.handle_key(ecodes.KEY_PAGEDOWN)

    last_page = overlay.last_text()
    assert controller.line_index == 48
    assert "page 3/3" in last_page
    assert "line 49/55" in last_page
    assert len(last_page.splitlines()) == first_height




def test_review_wraps_long_lines_into_tab_indented_continuation_rows(tmp_path):
    """Over-long diff rows wrap with `…` markers instead of being truncated.

    Parameters: tmp_path - isolated review workspace.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    long_line = "x" * 300
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    repository.workspace = _wrapped_workspace(tmp_path, long_line=long_line, prefix_lines=3)
    controller.open()

    text = overlay.last_text()
    segments = [row for row in text.splitlines() if row.startswith(REVIEW_ADDED_ROW_MARKER)]
    assert len(segments) == 3
    # Every segment but the last keeps its marker and ends with the ellipsis
    # that marks the continuation; the last segment ends with real content.
    assert segments[0].endswith("…")
    assert segments[1].endswith("…")
    assert "…" not in segments[2]
    # Continuation rows repeat the marker and start with the three-tab indent
    # (12 spaces after expandtabs(4)).
    for row in segments[1:]:
        assert row[:1] == REVIEW_ADDED_ROW_MARKER
        assert row[1:13] == " " * 12
    # Rows stay within the diff column and no content is lost.
    for row in segments:
        assert text_display_width(row[1:]) <= 140
    assert sum(row.count("x") for row in segments) == 300
    print(None)




def test_review_pagination_counts_wrapped_rows(tmp_path):
    """Pages slice wrapped visual rows so a wrapped tail earns its own page.

    Parameters: tmp_path - isolated review workspace.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    repository.workspace = _wrapped_workspace(tmp_path)  # 24 short rows + 3 wrapped
    controller.open()

    file = controller._file()
    assert controller._page_count(file) == 2
    assert "page 1/2" in overlay.last_text()

    controller.handle_key(ecodes.KEY_PAGEDOWN)
    assert controller.line_index == 24
    text = overlay.last_text()
    assert "page 2/2" in text
    assert "line 25/25" in text
    segments = [row for row in text.splitlines() if row.startswith(REVIEW_ADDED_ROW_MARKER)]
    assert sum(row.count("x") for row in segments) == 300

    controller.handle_key(ecodes.KEY_RIGHT)
    assert "src/long.py" in controller.reviewed_files
    print(None)




def test_review_map_tracks_seen_pages_and_current_file_in_right_column(tmp_path):
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    repository.workspace = _paged_workspace(tmp_path)
    controller.open()

    initial = overlay.last_text()
    assert controller.visited_pages == {"src/long_a.py": {0}}
    assert "REVIEW MAP" in initial
    assert "●○○" in initial
    assert "▶" in initial and "src/long_a.py" in initial
    plain, markup = notes_overlay_markup(initial)
    assert "REVIEW MAP" in plain
    assert "\ue00d" not in plain
    assert "foreground" in markup

    controller.handle_key(ecodes.KEY_PAGEDOWN)
    controller.handle_key(ecodes.KEY_RIGHT, alt_down=True)

    updated = overlay.last_text()
    assert controller.visited_pages == {
        "src/long_a.py": {0, 1},
        "src/long_b.py": {0},
    }
    assert "●●○" in updated
    assert "src/long_b.py" in updated




@pytest.mark.parametrize("kind", ["added", "removed", "context", "hunk", "blank"])
def test_review_map_colors_are_independent_of_diff_rows(tmp_path, kind):
    """File status has its own foreground even beside red/green or empty rows."""
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    lines = (
        (DiffLine("context", "", 1, 1),)
        if kind == "blank"
        else tuple(
            DiffLine(kind, f"change <{index}>", index, index)
            for index in range(1, 5)
        )
    )
    repository.workspace = replace(
        repository.workspace,
        files=tuple(replace(file, lines=lines) for file in repository.workspace.files),
    )
    controller.open()

    def map_colors():
        formatted = format_notes_overlay_text(overlay.last_text(), 240)
        plain, markup = notes_overlay_markup(formatted)
        root = ElementTree.fromstring(f"<markup>{markup}</markup>")
        colors = {
            path: next(
                span.attrib.get("foreground")
                for span in root.iter("span")
                if path in (span.text or "")
            )
            for path in ("src/a.py", "src/b.py")
        }
        assert not any("\ue000" <= char <= "\uf8ff" for char in plain + markup)
        return colors

    assert map_colors() == {"src/a.py": "#b8bdc9", "src/b.py": "#b8bdc9"}

    controller.handle_key(ecodes.KEY_RIGHT)

    assert map_colors() == {"src/a.py": "#e0b8ff", "src/b.py": "#b8bdc9"}
    controller.handle_key(ecodes.KEY_LEFT, alt_down=True)
    controller.handle_key(ecodes.KEY_DOWN)
    assert map_colors() == {"src/a.py": "#e0b8ff", "src/b.py": "#b8bdc9"}
    assert "✓" in overlay.last_text()




def test_review_map_status_colors_are_readable_on_review_background():
    """Both file-status colors meet normal-text contrast on the purple overlay."""
    from src.overlay.notes_display import (
        REVIEW_PENDING_TEXT_COLOR,
        REVIEW_REVIEWED_TEXT_COLOR,
        REVIEW_ROW_TEXT_COLORS,
    )

    def luminance(channels):
        linear = tuple(
            channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
            for channel in channels
        )
        return sum(channel * weight for channel, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    background = tuple(
        float(channel) / 255 for channel in CODE_REVIEW_OVERLAY_COLOR[5:-1].split(",")[:3]
    )
    background_luminance = luminance(background)
    for color in (REVIEW_PENDING_TEXT_COLOR, REVIEW_REVIEWED_TEXT_COLOR):
        foreground = tuple(int(color[index:index + 2], 16) / 255 for index in (1, 3, 5))
        assert (luminance(foreground) + 0.05) / (background_luminance + 0.05) >= 4.5
    assert REVIEW_REVIEWED_TEXT_COLOR not in REVIEW_ROW_TEXT_COLORS.values()




def test_review_requires_every_page_before_checking_file(tmp_path):
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    repository.workspace = _paged_workspace(tmp_path)
    controller.open()

    controller.handle_key(ecodes.KEY_RIGHT)

    assert controller.file_index == 0
    assert controller.line_index == 24
    assert controller.reviewed_files == set()
    assert "Visit every page" in overlay.last_text()

    controller.handle_key(ecodes.KEY_PAGEDOWN)
    controller.handle_key(ecodes.KEY_RIGHT)

    assert controller.file_index == 1
    assert controller.reviewed_files == {"src/long_a.py"}
    assert controller.visited_pages["src/long_a.py"] == {0, 1, 2}
    assert controller.visited_pages["src/long_b.py"] == {0}




def test_review_map_keeps_current_file_visible_with_overflow_counts(tmp_path):
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    workspace = _paged_workspace(tmp_path, line_count=4)
    template = workspace.files[0]
    repository.workspace = ReviewWorkspace(
        root=workspace.root,
        branch=workspace.branch,
        files=tuple(
            DiffFile(
                f"src/file_{index:02}.py",
                f"src/file_{index:02}.py",
                template.status,
                template.lines,
            )
            for index in range(30)
        ),
        worktrees=workspace.worktrees,
        snapshot=workspace.snapshot,
    )
    controller.open()

    for _ in range(15):
        controller.handle_key(ecodes.KEY_RIGHT, alt_down=True)

    text = overlay.last_text()
    assert "REVIEW MAP" in text
    assert "▶" in text and "file_15.py" in text
    assert "↑" in text and "files" in text
    assert "↓" in text and "files" in text




def test_review_worktree_indicator_wraps_without_hiding_names(tmp_path):
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    worktrees = tuple(
        WorktreeInfo(
            tmp_path / f"review-worktree-{index:02}-abcdefghij",
            f"feature/review-{index:02}",
        )
        for index in range(1, 7)
    )
    repository.workspace = replace(repository.workspace, worktrees=worktrees)

    controller.open()

    text = overlay.last_text()
    indicator_rows = [
        row
        for row in text.splitlines()
        if row.startswith("Review worktrees") or row.startswith("  ")
    ]
    assert len(indicator_rows) > 1
    assert "Review worktrees 1/6" in indicator_rows[0]
    assert all(item.path.name in text for item in worktrees)

    controller._screen_height_px = 1080
    assert controller._visible_diff_rows() < 1080 // 22 - 11




def test_review_changes_before_committing_only_editor_paths(tmp_path, monkeypatch):
    """Gate a real Git commit behind the message, diff and explicit approval.
    Parameters: tmp_path - checkout; monkeypatch - dialog responses.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    review, overlay, _, _, _, completed = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    review.open()
    review.open_editor()
    (tmp_path / "file").write_text("revised\n")
    (tmp_path / "new file").write_text("added\n")
    prompts = []
    replies = iter([None, "fix: revised"])
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject",
                        lambda root, paths: prompts.append(paths) or next(replies))
    assert review.return_to_review()
    assert not review.active and git("log", "-1", "--format=%s") == "base"
    assert review.return_to_review()
    assert prompts == [("file", "new file")] * 2
    assert "fix: revised" in overlay.last_text() and "+revised" in overlay.last_text()
    assert [file.path for file in review.workspace.files] == ["file", "new file"]
    for key in (ecodes.KEY_ENTER, ecodes.KEY_P, ecodes.KEY_RIGHT, ecodes.KEY_ENTER):
        review.handle_key(key)
    assert git("log", "-1", "--format=%s") == "base"
    review.handle_key(ecodes.KEY_RIGHT)
    assert review.confirm_accept and not completed
    review.handle_key(ecodes.KEY_ENTER)
    assert git("log", "-1", "--format=%s") == "fix: revised"
    assert git("show", "HEAD:file") == "revised"
    assert git("show", "HEAD:new file") == "added"
    assert git("show", "HEAD:existing") == "base"
    assert git("diff", "--cached", "--name-only") == "existing"
    assert not completed
    print(None)




@pytest.mark.parametrize("cancel", [False, True])
def test_review_during_monitor_startup(tmp_path, cancel):
    """Resolve the requested terminal after the first monitor poll or honor Escape.

    Parameters: tmp_path - isolated task checkout; cancel - dismiss while discovery is pending.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} cancel={cancel}")
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=1) as pool:
        controller, overlay, _, repository, *_ = _controller(tmp_path)
        ready = threading.Event()
        controller.review_sessions_ready = ready
        target = replace(controller.session_provider()[0], tmux_name="acc-selected",
                         review_worktrees=(str(tmp_path),))
        controller.session_provider = lambda: [target] if ready.is_set() else []
        controller._submit = lambda work, **kwargs: pool.submit(work)
        controller.open_for_title("acc-selected", tmux_name="acc-selected")
        try:
            deadline = time.monotonic() + 2
            while not any(call[0] == "update" for call in overlay.calls) and time.monotonic() < deadline:
                time.sleep(0.01)
            assert "Waiting for live sessions" in overlay.last_text()
            if cancel:
                controller.handle_key(ecodes.KEY_ESC)
        finally:
            ready.set()
        deadline = time.monotonic() + 2
        while controller.active and controller.loading and time.monotonic() < deadline:
            time.sleep(0.01)
    assert controller.active is not cancel
    if cancel:
        assert not repository.completion_loads
    else:
        assert controller.sessions == [target]
        assert controller.workspace.files == repository.workspace.files
    print(None)




@pytest.mark.parametrize("height,capacity", [(3840, 150), (2160, 77), (1080, 30), (768, 16)])
def test_review_pages_use_inset_height(tmp_path, height, capacity):
    """Move the first overflowing line onto a new page without skipping it.
    Parameters: tmp_path - checkout; height - monitor pixels; capacity - available diff rows.
    Returns: None.
    """
    print(f"{tmp_path=} {height=} {capacity=}")
    controller, overlay, _, repository, *_ = _controller(tmp_path)
    controller._screen_height_px = height
    repository.workspace = _paged_workspace(tmp_path, line_count=capacity + 1)
    controller.open()
    assert "page 1/2" in overlay.last_text()
    controller.handle_key(ecodes.KEY_PAGEDOWN)
    assert controller.line_index == capacity
    assert "page 2/2" in overlay.last_text()
    controller.handle_key(ecodes.KEY_PAGEUP)
    assert controller.line_index == 0
    print(None)
