"""Concurrent loading of the review overlay's sibling checkouts."""

from dataclasses import replace
import threading

from src.code_review.checkout_loader import MAX_CHECKOUT_LOADERS, load_concurrently
from tests.test_code_review_controller_support import _controller, _workspace


def test_review_loads_sibling_checkouts_together(tmp_path):
    """Load siblings in parallel, keep a failed one listed and index every path.

    Parameters: tmp_path - isolated checkouts.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    review, _, _, repo, *_ = _controller(tmp_path)
    paths = [tmp_path / f"repo-{index}" for index in range(5)]
    session = replace(review.session_provider()[0], tmux_name="acc-many",
                      review_worktrees=tuple(map(str, paths)))
    review.session_provider = lambda: [session]
    # Only four simultaneous sibling loads can pass this barrier.
    together = threading.Barrier(4)

    def load(path, **options):
        """Hold each sibling until all siblings are loading, then fail the last one.

        Parameters: path - requested checkout; options - ignored review range.
        Returns: the checkout's workspace.
        """
        print(f"path={path} options={options}")
        if path != paths[0]:
            together.wait(timeout=5)
        if path == paths[-1]:
            raise RuntimeError("unreadable checkout")
        result = _workspace(path)
        print(result)
        return result

    repo.load_completion_workspace = load
    review.open_for_title("acc-many", tmux_name="acc-many")
    assert set(review._scope.files) == set(paths)
    assert all(review._scope.files[path] == ("src/a.py", "src/b.py") for path in paths[:-1])
    assert not review._scope.files[paths[-1]]
    print(None)


def test_unwanted_results_stop_queued_loads(tmp_path):
    """Drop queued checkouts once the review no longer wants them.

    Parameters: tmp_path - base for checkout names.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    paths = [tmp_path / str(index) for index in range(MAX_CHECKOUT_LOADERS * 4)]
    release, started, wanted = threading.Event(), [], [True]

    def load(path):
        """Finish the first checkout immediately and hold the others.

        Parameters: path - requested checkout.
        Returns: the path itself.
        """
        print(f"path={path}")
        started.append(path)
        if path != paths[0]:
            release.wait(timeout=5)
        print(path)
        return path

    results = load_concurrently(paths, load, lambda: wanted[0])
    assert next(results) == (paths[0], paths[0])
    wanted[0] = False
    release.set()
    assert len(list(results)) == 0
    assert len(started) < len(paths)
    assert list(load_concurrently(paths, load, lambda: False)) == []
    print(None)
