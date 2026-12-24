"""Load several review checkouts at once without sharing controller state."""

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .models import ReviewWorkspace

# Each load mostly waits on Git subprocesses; the bound keeps disk and CPU use fair.
MAX_CHECKOUT_LOADERS = 8


def load_concurrently(
    paths: Sequence[Path], load: Callable[[Path], ReviewWorkspace], wanted: Callable[[], bool],
) -> Iterator[tuple[Path, ReviewWorkspace | None]]:
    """Yield each checkout on the calling thread as soon as its load finishes.

    Parameters: paths - checkouts to load; load - thread-safe loader that takes no caller lock;
        wanted - whether the results are still needed.
    Returns: an iterator of paths with their workspace, or None when that load failed.
    """
    print(f"paths={paths} load={load} wanted={wanted}")
    if paths and wanted():
        pool = ThreadPoolExecutor(
            max_workers=min(MAX_CHECKOUT_LOADERS, len(paths)), thread_name_prefix="review-checkout",
        )
        try:
            loads = {pool.submit(load, path): path for path in paths}
            for finished in as_completed(loads):
                if not wanted():
                    break
                workspace = None if finished.exception() else finished.result()
                yield loads[finished], workspace
        finally:
            # A closed review drops queued loads; only those already running finish.
            pool.shutdown(cancel_futures=True)
    print(None)
