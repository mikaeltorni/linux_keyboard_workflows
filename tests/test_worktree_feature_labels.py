"""Feature names beside each worktree in the review overlay."""

from dataclasses import replace

from evdev import ecodes
import pytest

from src.agent_monitor.published_status import published_worktree_features
from src.code_review.session_review import SessionPatch, SessionReview
from src.code_review.worktree_sidebar import worktree_rows
from src.overlay.notes_display import format_notes_overlay_text
from tests.test_code_review_controller_support import _controller, _workspace
from tests.test_queued_session_review import completed_cli, deliveries, private_state
from tests.test_worktree_list_scroll import _list_cells


def _open_labelled(tmp_path, features):
    """Open a completion review whose session names features for its worktrees.

    Parameters: tmp_path - isolated checkouts; features - feature name or empty string per checkout.
    Returns: the review controller and recording overlay.
    """
    print(f"tmp_path={tmp_path} features={features}")
    review, overlay, _, repo, *_ = _controller(tmp_path)
    paths = [tmp_path / f"repo-{index}" for index in range(len(features))]
    session = replace(
        review.session_provider()[0], tmux_name="acc-labels", review_worktrees=tuple(map(str, paths)),
        worktree_features=tuple((str(path), name) for path, name in zip(paths, features) if name))
    review.session_provider = lambda: [session]
    repo.completion_workspaces = {path: _workspace(path) for path in paths}
    review.open_for_title("acc-labels", tmux_name="acc-labels")
    print((review, overlay))
    return review, overlay


def test_each_worktree_names_its_feature(tmp_path):
    """Print the feature directly under its own worktree and nothing under an unlabelled one.

    Parameters: tmp_path - isolated checkouts.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review, overlay = _open_labelled(tmp_path, ["app/export", "", "web/menu"])
    cells = [cell.strip("\ue038\ue039 ") for cell in _list_cells(overlay)]
    for name, feature in (("repo-0", "app/export"), ("repo-2", "web/menu")):
        row = next(index for index, cell in enumerate(cells) if cell.endswith(name))
        assert cells[row + 1] == f"Feature: {feature}"
    assert sum("Feature:" in cell for cell in cells) == 2
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert sum("Feature:" in cell for cell in _list_cells(overlay)) == 2
    print(None)


def test_single_worktree_names_its_feature(tmp_path):
    """Show the feature in the review map when the session has one worktree.

    Parameters: tmp_path - isolated checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    _, overlay = _open_labelled(tmp_path, ["app/export"])
    assert "Feature: app/export" in overlay.last_text()
    print(None)


def test_selected_file_stays_visible_below_a_feature(tmp_path):
    """Count the feature row when following the selected file in a short list.

    Parameters: tmp_path - isolated checkout paths.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    paths = (tmp_path / "one", tmp_path / "two")
    files = [f"file-{index}" for index in range(12)]
    for focus in range(len(files)):
        rows, _ = worktree_rows(paths, 0, 40, 5, {}, files, {}, set(), focus=focus,
                                features={paths[0]: "app/export"})
        assert any(files[focus] in row.split() or row.startswith(files[focus]) for row in rows), focus
    print(None)


def test_push_review_names_the_feature_of_each_worktree(completed_cli):
    """Carry labels from the live session into its queued F3 review.

    Parameters: completed_cli - merged deliveries for one CLI.
    Returns: None.
    """
    print(f"completed_cli={object.__repr__(completed_cli)}")
    notes, _, linked = completed_cli
    review = notes.review_controller
    selected = replace(review.sessions[0] if review.sessions else _controller(linked.parent)[0].session_provider()[0],
                       tmux_name="acc-one", worktree_features=((str(linked), "other/guide"),))
    review.session_provider = lambda: [selected]
    notes.open_queued_push_review()
    plain = format_notes_overlay_text(review.overlay.last_text(), 220)
    assert "Feature: other/guide" in plain
    print(None)


@pytest.mark.parametrize("value, expected", [
    ({"/work/app": "app/export"}, (("/work/app", "app/export"),)),
    ({"/work/app": 3, "relative": "x", "/work/web": " "}, ()),
    (["/work/app"], ()),
    (None, ()),
])
def test_published_features_accept_only_named_paths(value, expected):
    """Read valid labels and ignore malformed ones from ACC's status row.

    Parameters: value - published field; expected - accepted pairs.
    Returns: None.
    """
    print(f"value={value} expected={expected}")
    assert published_worktree_features({"review_worktree_features": value}) == expected
    print(None)
