"""Public overlay checks for single and batch reviews."""

import pytest
from evdev import ecodes

from src.notes.project_unpushed import UnpushedPushCandidate
from src.overlay.notes_display import notes_overlay_markup
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review import deliveries


@pytest.mark.parametrize("position", [None, (1, 34)])
def test_review_context(tmp_path, position):
    """Keep the review scope and destination together above the selected file.

    Parameters: tmp_path - isolated checkout; position - optional batch progress.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} position={position}")
    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.load_unpushed_workspace = lambda *args, **kwargs: repo.workspace
    candidate = UnpushedPushCandidate(
        str(tmp_path), "Demo", "owner/demo", 3, "private", (),
        branch_name="feature/review", push_remote="origin", push_ref="refs/heads/main",
    )
    controller.open_for_unpushed_project(
        candidate, batch_position=position, on_push=lambda item: None,
        on_reviewed=lambda item: None, on_close=lambda: None,
    )
    plain, _ = notes_overlay_markup(overlay.last_text())
    title = "Queued review 1/34" if position else "Single review"
    assert f"{title} · Demo" in plain.splitlines()[0]
    assert "feature/review → origin:main" in plain.splitlines()[0]
    assert "owner/demo" in plain and str(tmp_path) in plain
    assert "src/a.py" in plain
    print(None)


def test_single_progress(tmp_path):
    """Count unreviewed changes and keep a range pending until its last file.

    Parameters: tmp_path - isolated review checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.load_unpushed_workspace = lambda *args, **kwargs: repo.workspace
    controller.open_for_unpushed_project(
        UnpushedPushCandidate(str(tmp_path), "Demo", "demo", 3, "private", ()),
        on_push=lambda item: None, on_reviewed=lambda item: None, on_close=lambda: None,
    )
    for files, commits in [(2, 3), (1, 3), (0, 0)]:
        plain, _ = notes_overlay_markup(overlay.last_text())
        row = next(line for line in plain.splitlines() if "Current patch" in line)
        assert f"Current patch · 3 commits · +2 -2" in row
        assert f"{files}/2 files left · +{files} -{files}" in row
        assert row.index("Total left") > 130
        assert f"Total left · {commits} commits · +{files} -{files}" in row
        if files:
            controller.handle_key(ecodes.KEY_RIGHT)
    print(None)


def test_batch_totals(deliveries, monkeypatch):
    """Combine the current diff and pinned later ranges across a long queue.

    Parameters: deliveries - isolated merge history; monkeypatch - isolate jobs and submissions.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch}")
    from dataclasses import replace
    import subprocess
    from types import SimpleNamespace
    from unittest.mock import Mock

    from src.code_review.repository import GitReviewRepository
    from src.hotkey import notes_mode_push
    from src.notes.project_unpushed import build_session_review_candidates

    primary, _, earlier, later, *_ = deliveries
    first, = build_session_review_candidates((earlier,))
    second, = build_session_review_candidates((later,))
    candidates = (first,) + (second,) * 30 + (replace(second, review_base=second.review_head,
                                                      review_head=second.review_base, count=1),)
    monkeypatch.setattr(notes_mode_push, "queued_review_candidates", lambda *args, **kwargs: candidates)
    panel = Mock()
    panel.review_order.return_value = [(str(primary), object())]
    notes = notes_mode_push.NotesPushMixin()
    reviewer, overlay, *_ = _controller(primary)
    reviewer.repository = GitReviewRepository()
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes.active = False
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._unpushed_push_runner = subprocess.run
    notes._notify_unpushed_push = Mock()
    publish = Mock()
    monkeypatch.setattr(notes_mode_push, "advance_saved_submission", publish)
    notes.open_queued_push_review()
    assert "Queued review 1/32" in overlay.last_text()
    assert "Total left · 63 commits · +31 -1" in notes_overlay_markup(overlay.last_text())[0]
    reviewer.handle_key(ecodes.KEY_RIGHT)
    assert "Total left · 61 commits · +30 -1" in notes_overlay_markup(overlay.last_text())[0]
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert "Queued review 2/32" in overlay.last_text()
    assert "Total left · 61 commits · +30 -1" in notes_overlay_markup(overlay.last_text())[0]
    reviewer.handle_key(ecodes.KEY_ESC)
    publish.assert_called_once_with(first, runner=subprocess.run)
    print(None)


def test_worktree_progress(tmp_path):
    """Show file progress without implying a commit count for local edits.

    Parameters: tmp_path - isolated worktree.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    assert "Worktree · +2 -2" in notes_overlay_markup(overlay.last_text())[0]
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "1/2 files left · +1 -1" in notes_overlay_markup(overlay.last_text())[0]
    print(None)


def test_long_subjects(tmp_path):
    """Page through every subject without moving the diff or approving files.

    Parameters: tmp_path - isolated checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.notes.project_unpushed import UnpushedCommit
    from src.overlay.review_button import REVIEW_FOOTER

    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.load_unpushed_workspace = lambda *args, **kwargs: repo.workspace
    commits = tuple(UnpushedCommit(f"abc{n:04}", "detail " * 12) for n in range(35))
    candidate = UnpushedPushCandidate(str(tmp_path), "Demo", "demo", 35, "private", commits)
    controller.open_for_unpushed_project(
        candidate, on_push=lambda item: None, on_reviewed=lambda item: None, on_close=lambda: None,
    )
    for item in (*commits, commits[0]):
        text = overlay.last_text()
        row = next(line for line in text.splitlines() if item.sha in line)
        assert len(row) <= 140 and "Tab" not in row
        assert "Tab next" in text.partition(REVIEW_FOOTER)[2]
        assert "file 1/2" in text and "2/2 files left" in text
        controller.handle_key(ecodes.KEY_TAB)
    print(None)


@pytest.mark.parametrize("position", [None, (3, 32)])
def test_grouped_overlay(tmp_path, position):
    """Align the overview with the live map and separate actions from movement.
    Parameters: tmp_path - isolated repository; position - optional batch position.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} position={position}")
    from src.overlay.notes_display import format_notes_overlay_text

    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.load_unpushed_workspace = lambda *args, **kwargs: repo.workspace
    controller.open_for_unpushed_project(
        UnpushedPushCandidate(str(tmp_path), "Demo", "owner/demo", 2, "private", ()),
        batch_position=position, on_push=lambda item: None, on_reviewed=lambda item: None,
        on_close=lambda: None,
    )
    controller.handle_key(ecodes.KEY_RIGHT)
    plain, markup = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 220))
    rows = plain.splitlines()
    summary = next(row for row in rows if "Total left" in row)
    legend = next(row for row in rows if "REVIEW MAP" in row)
    assert summary.index("Total left") == legend.index("REVIEW MAP")
    assert "1/2 reviewed" in legend
    cells = [cell for row in rows if "src/" in (cell := row.rpartition(" │ ")[2]) and " │ " in row]
    assert len(cells) == 2 and "✓" in cells[0] and "▶" in cells[1]
    assert all("+1 -1" in cell for cell in cells)
    assert "Navigate" in rows[-2] and "→" in rows[-1] and "Esc" in rows[-1]
    assert "Total left" in markup and "Open repository" in plain
    print(None)


@pytest.mark.parametrize("position", [None, (2, 36)])
def test_compact_diff_and_actions(tmp_path, position):
    """Keep short reviews compact with file and map headings above the code.
    Parameters: tmp_path - isolated checkout; position - single or queued review.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} position={position}")
    from src.overlay.notes_display import format_notes_overlay_text
    from src.overlay.review_button import EDITOR_BUTTON

    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.load_unpushed_workspace = lambda *args, **kwargs: repo.workspace
    controller.open_for_unpushed_project(
        UnpushedPushCandidate(str(tmp_path), "Demo", "owner/demo", 3, "private", ()),
        batch_position=position, on_push=lambda item: None, on_reviewed=lambda item: None,
        on_close=lambda: None,
    )
    plain, markup = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 240))
    rows = plain.splitlines()
    assert len(rows) <= 15
    header = next(i for i, row in enumerate(rows) if "file 1/2" in row)
    assert rows[header].startswith("src/a.py") and "REVIEW MAP" in rows[header]
    assert "@@" in rows[header + 1] and f"▶ {tmp_path.name}" in rows[header + 1]
    assert "src/a.py" in rows[header + 2]
    assert rows.index(EDITOR_BUTTON) > header + 4
    summary = next(row for row in markup.splitlines() if "Current patch" in row)
    assert "#6bd968" in summary and "#ff6b6b" in summary
    assert "→" in rows[-1] and "src/a.py" not in rows[-1]
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "Enter" in overlay.last_text().splitlines()[-1]
    assert "locked" not in overlay.last_text()
    print(None)


def test_review_column_alignment(tmp_path):
    """Keep wide and tab-indented code aligned with a longer file list.
    Parameters: tmp_path - isolated checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from dataclasses import replace
    from src.overlay.notes_display import format_notes_overlay_text, text_display_width

    controller, overlay, _, repo, *_ = _controller(tmp_path)
    file = repo.workspace.files[0]
    line = replace(file.lines[-1], text="\treturn '变化'")
    repo.workspace = replace(repo.workspace, files=tuple(
        replace(file, path=f"src/part-{i}.py", lines=(line,)) for i in range(10)
    ))
    controller.open()
    plain, _ = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 240))
    rows = plain.splitlines()
    code = next(row for row in rows if "变化" in row)
    assert "\t" not in code
    assert "part-9.py" in plain
    assert text_display_width(code.rsplit(" │ ", 1)[0]) == 140
    assert len(rows) < 24
    print(None)


def test_selection_stays_in_code(tmp_path):
    """Ensure the selected code line cannot highlight an unrelated map entry.
    Parameters: tmp_path - isolated checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from xml.etree import ElementTree

    controller, overlay, *_ = _controller(tmp_path)
    controller.open()
    controller.handle_key(ecodes.KEY_RIGHT)
    plain, markup = notes_overlay_markup(overlay.last_text())
    assert "▶  02 src/b.py" in plain
    root = ElementTree.fromstring(f"<markup>{markup}</markup>")
    highlighted = ["".join(span.itertext()) for span in root.iter("span") if "background" in span.attrib]
    assert len(highlighted) == 1 and "@@" in highlighted[0]
    assert "src/a.py" not in highlighted[0]
    print(None)


def test_review_hint_matches_page_state(tmp_path):
    """Offer the next unseen page until the file can be checked.
    Parameters: tmp_path - isolated checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from tests.test_code_review_controller import _paged_workspace

    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.workspace = _paged_workspace(tmp_path, line_count=200)
    controller.open()
    assert "→ next unseen page" in overlay.last_text()
    for _ in range(10):
        if "→ next unseen page" not in overlay.last_text():
            break
        controller.handle_key(ecodes.KEY_RIGHT)
        assert not controller.reviewed_files
    assert "→ check file" in overlay.last_text()
    assert "Visit every page" not in overlay.last_text()
    print(None)


@pytest.mark.parametrize("mode", ["local", "single", "queued"])
def test_single_worktree_map_header_above_files(tmp_path, mode):
    """Show the active worktree above the files in single-worktree review maps.

    Parameters: tmp_path - isolated checkout; mode - local, single push, or queued review.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} mode={mode}")
    from src.overlay.notes_display import format_notes_overlay_text

    controller, overlay, _, repo, *_ = _controller(tmp_path)
    repo.load_unpushed_workspace = lambda *args, **kwargs: repo.workspace
    if mode == "local":
        controller.open()
    else:
        position = (1, 10) if mode == "queued" else None
        controller.open_for_unpushed_project(
            UnpushedPushCandidate(str(tmp_path), "Demo", "owner/demo", 3, "private", ()),
            batch_position=position, on_push=lambda item: None, on_reviewed=lambda item: None,
            on_close=lambda: None,
        )
    plain, _ = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 240))
    cells = [row.rpartition(" │ ")[2] for row in plain.splitlines() if " │ " in row]
    start = next(i for i, cell in enumerate(cells) if "REVIEW MAP" in cell)
    assert cells[start + 1].startswith(f"▶ {tmp_path.name}")
    assert "src/a.py" in cells[start + 2] and cells[start + 2].startswith("    ")
    assert "src/b.py" in cells[start + 3] and cells[start + 3].startswith("    ")
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    done_plain, _ = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 240))
    done_cells = [row.rpartition(" │ ")[2] for row in done_plain.splitlines() if " │ " in row]
    done_start = next(i for i, cell in enumerate(done_cells) if "REVIEW MAP" in cell)
    assert done_cells[done_start + 1].startswith(f"▶ ✓ {tmp_path.name}")
    print(None)
