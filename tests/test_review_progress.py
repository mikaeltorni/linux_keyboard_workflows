"""Public review navigation against an isolated, persistent state file."""

from dataclasses import replace
import json
import subprocess

from evdev import ecodes

from src.code_review.models import ReviewPosition, WorktreeInfo
from src.code_review.state import ReviewStateStore
from tests.test_code_review_controller import _controller, _paged_workspace, _workspace
from tests.test_acc_terminal_review import cli_review, _group_cells, _git
from src.code_review.repository import GitReviewRepository
from src.hotkey.notes_mode_push import NotesPushMixin


def _review(tmp_path):
    """Build two sessions for the same task with identical file paths.

    Parameters: tmp_path - isolated project and state directory.
    Returns: controller backed by a new store instance.
    """
    print(f"tmp_path={tmp_path}")
    review, _, _, repo, *_ = _controller(tmp_path)
    review.state_store = ReviewStateStore(tmp_path / "state" / "review.json")
    sessions = review.session_provider()
    other = tmp_path / "other"
    sessions[1] = replace(sessions[1], note_id="note-1", project_path=str(other))
    trees = (WorktreeInfo(tmp_path, "first"), WorktreeInfo(other, "second"))
    repo.completion_workspaces = {
        tree.path: replace(_paged_workspace(tree.path), worktrees=trees, branch=tree.branch)
        for tree in trees
    }
    repo.load_workspace = repo.completion_workspaces.__getitem__
    print(object.__repr__(review))
    return review


def test_task_switch_restart_and_close_preserve_both_worktrees(tmp_path):
    """Keep distinct reviewed files, seen pages and cursors through both switch routes.

    Parameters: tmp_path - isolated project and state directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review = _review(tmp_path)
    review.open_for_note("note-1")
    for key in (ecodes.KEY_PAGEDOWN, ecodes.KEY_PAGEDOWN, ecodes.KEY_RIGHT, ecodes.KEY_DOWN):
        review.handle_key(key)
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True, alt_down=True)
    assert review.workspace.root == tmp_path / "other"
    assert not review.reviewed_files and review.line_index == 0
    review.handle_key(ecodes.KEY_PAGEDOWN)
    review.handle_key(ecodes.KEY_UP, ctrl_down=True, alt_down=True)
    assert (review.file_index, review.line_index) == (1, 1)
    assert review.reviewed_files == {"src/long_a.py"}
    assert review.visited_pages == {"src/long_a.py": {0, 1, 2}, "src/long_b.py": {0}}
    review.close()

    review = _review(tmp_path)
    review.open_for_note("note-1")
    assert (review.file_index, review.line_index) == (1, 1)
    review.handle_key(ecodes.KEY_DOWN, alt_down=True)
    assert review.workspace.root == tmp_path / "other"
    assert (review.file_index, review.line_index) == (0, 24)
    assert review.visited_pages == {"src/long_a.py": {0, 1}}
    assert not review.reviewed_files
    review.close()
    review = _review(tmp_path)
    review.open_for_note("note-1")
    assert review.workspace.root == tmp_path / "other" and review.line_index == 24
    print(None)


def test_accept_removes_only_selected_checkout(tmp_path):
    """Accepting one session retains a sibling and discards the accepted cursor.

    Parameters: tmp_path - isolated project and state directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review = _review(tmp_path)
    review.open()
    review.handle_key(ecodes.KEY_DOWN)
    review.handle_key(ecodes.KEY_DOWN, alt_down=True)
    review.handle_key(ecodes.KEY_DOWN)
    review.close()
    review = _review(tmp_path)
    review.open()
    assert review.workspace.root == tmp_path / "other"
    for _ in range(6):
        review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert len(review.repository.commits) == 1
    review = _review(tmp_path)
    review.open()
    assert review.workspace.root == tmp_path and review.line_index == 1
    review.handle_key(ecodes.KEY_DOWN, alt_down=True)
    assert review.line_index == 0 and not review.reviewed_files
    print(None)


def _reopen_acc(tmp_path, submitted):
    """Rescan the real linked checkouts with a fresh controller.

    Parameters: tmp_path - isolated project root; submitted - intercepted push requests.
    Returns: reviewer and recorded overlay.
    """
    print(f"tmp_path={tmp_path} submitted={submitted}")
    review = _review(tmp_path)
    review.repository = GitReviewRepository()
    notes = NotesPushMixin()
    notes.active = False
    notes.review_controller = review
    notes._unpushed_push_runner = subprocess.run
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._acc_candidate_is_vibe = lambda _: False
    notes._push_acc_reviewed_candidate = submitted.append
    notes.open_acc_session_review("acc-selected")
    print(review, review.overlay)
    return review, review.overlay


def test_reopen_acc_review(cli_review, tmp_path):
    """Resume the selected F3 range and restore all sibling labels until their heads change.

    Parameters: cli_review - real linked Git checkouts; tmp_path - isolated state root.
    Returns: None.
    """
    print(f"cli_review={cli_review} tmp_path={tmp_path}")
    review, _, submitted = cli_review
    review.state_store = ReviewStateStore(tmp_path / "state" / "review.json")
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    review.handle_key(ecodes.KEY_DOWN)
    review.handle_key(ecodes.KEY_ESC)
    review, overlay = _reopen_acc(tmp_path, submitted)
    assert review.workspace.root == tmp_path / "beta" and review.line_index == 1
    assert all("✓" in cell for cell in _group_cells(overlay, "alpha"))
    assert not any("✓" in cell for cell in _group_cells(overlay, "beta"))
    assert "Total left · 1 commit" in overlay.last_text()
    review.handle_key(ecodes.KEY_ENTER)
    assert not submitted
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert review.reviewed_files == {"color.txt"}
    review.close()
    alpha = tmp_path / "alpha"
    (alpha / "color.txt").write_text("different\n")
    _git(alpha, "commit", "-am", "change")
    review, overlay = _reopen_acc(tmp_path, submitted)
    assert not any("✓" in cell for cell in _group_cells(overlay, "alpha"))
    assert not review.confirm_accept and not submitted
    print(None)


def test_reopen_scoped_completion(tmp_path):
    """Restore both F4 worktrees and invalidate changed bases only.

    Parameters: tmp_path - isolated task state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    for turn in range(3):
        review = _review(tmp_path)
        left, right = tmp_path / "left", tmp_path / "right"
        session = replace(review.session_provider()[0], tmux_name="acc-files",
                          review_worktrees=(str(left), str(right)))
        review.session_provider = lambda: [session]
        review.repository.completion_workspaces = {
            left: replace(_workspace(left), review_base="new" if turn == 2 else "old"),
            right: _workspace(right),
        }
        review.open_for_title("acc-files", tmux_name="acc-files")
        if turn == 0:
            review.handle_key(ecodes.KEY_RIGHT)
            review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
            review.handle_key(ecodes.KEY_DOWN)
        else:
            assert review.workspace.root == right and review.line_index == 1
            checks = ["✓" in cell for cell in _group_cells(review.overlay, "left")]
            assert checks == [False, turn == 1, False]
            review.handle_key(ecodes.KEY_UP, ctrl_down=True)
            assert review.file_index == (1 if turn == 1 else 0)
            review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
        review.close()
    print(None)


def test_legacy_position_survives_sibling_save(tmp_path):
    """Keep a single legacy record when first adding a second checkout.

    Parameters: tmp_path - isolated state directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "state" / "review.json"
    path.parent.mkdir()
    path.write_text(json.dumps(dict(session_token="one", worktree_path=str(tmp_path),
                                    file_path="src/long_a.py", line_index=5)))
    ReviewStateStore(path).save(ReviewPosition("two", str(tmp_path / "other"), "src/long_b.py", 2))
    review = _review(tmp_path)
    review.open()
    assert review.file_index == 1 and review.line_index == 2
    review.handle_key(ecodes.KEY_UP, alt_down=True)
    assert review.line_index == 5
    print(None)


def test_scoped_advance_keeps_completed_sibling_without_auto_accepting(tmp_path):
    """Keep checks after Enter advances, while requiring a fresh acceptance on resume.

    Parameters: tmp_path - isolated task checkout paths.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    left, right = tmp_path / "left", tmp_path / "right"
    for turn in range(2):
        review = _review(tmp_path)
        session = replace(review.session_provider()[0], tmux_name="acc-files",
                          review_worktrees=(str(left), str(right)))
        review.session_provider = lambda: [session]
        repo = review.repository
        repo.load_workspace = lambda path: replace(_workspace(path), files=())
        repo.completion_workspaces = {path: _workspace(path) for path in (left, right)}
        review.open_for_title("acc-files", tmux_name="acc-files")
        if turn == 0:
            review.handle_key(ecodes.KEY_RIGHT)
            review.handle_key(ecodes.KEY_RIGHT)
            review.handle_key(ecodes.KEY_ENTER)
        assert review.workspace.root == right
        assert all("✓" in cell for cell in _group_cells(review.overlay, "left"))
        assert not review.confirm_accept and not review.pending_completion
        review.close()
    print(None)


def test_switch_and_fast_reopen_keep_disk_io_off_input_thread(tmp_path):
    """Do not wait for state writes or lose the latest selection on a fast reopen.

    Parameters: tmp_path - isolated project root.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review = _review(tmp_path)
    review.open()
    queued = []
    review.submit = queued.append
    review.handle_key(ecodes.KEY_DOWN)
    review.handle_key(ecodes.KEY_DOWN, alt_down=True)
    assert not review.state_store.path.exists()
    while queued:
        queued.pop(0)()
    assert review.state_store.path.exists()
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    review.close()
    assert review.state_store.load().worktree_path == str(tmp_path)
    review.submit = lambda work: work()
    review.open()
    assert review.workspace.root == tmp_path / "other" and review.line_index == 10
    for work in queued:
        work()
    assert review.state_store.load().line_index == 10
    print(None)


def test_editor_handoff_isolated_from_other_diff_modes(tmp_path):
    """Keep the editor position through another review without sharing its marks.

    Parameters: tmp_path - isolated project root.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review = _review(tmp_path)
    review.open()
    review.handle_key(ecodes.KEY_PAGEDOWN)
    review.handle_key(ecodes.KEY_E, ctrl_down=True, shift_down=True)
    assert not review.active
    review = _review(tmp_path)
    review.open_for_note("note-1")
    assert review.line_index == 0
    review.handle_key(ecodes.KEY_DOWN)
    review.close()
    review = _review(tmp_path)
    review.open()
    assert review.line_index == 24 and review.visited_pages == {"src/long_a.py": {0, 1}}
    review.close()
    review = _review(tmp_path)
    review.open_for_note("note-1")
    assert review.line_index == 1
    print(None)


def test_sibling_keeps_partial_coverage(tmp_path):
    """Keep distinct page dots for the same path in two worktrees.
    Parameters: tmp_path - isolated session and review state.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review = _review(tmp_path)
    session = replace(review.session_provider()[0], tmux_name="acc-pages",
                      review_worktrees=(str(tmp_path), str(tmp_path / "other")))
    review.session_provider = lambda: [session]
    review.open_for_title("acc-pages", tmux_name="acc-pages")
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    left = _group_cells(review.overlay, tmp_path.name)
    right = _group_cells(review.overlay, "other")
    assert "01 src/long_a.py" in left[1] and "2/3 ●●○" in left[1] and "▶" not in left[1]
    assert "03 src/long_a.py" in right[1] and "1/3 ●○○" in right[1] and "▶" in right[1]
    assert "0/3 ○○○" in left[2] and "0/3 ○○○" in right[2]
    print(None)
