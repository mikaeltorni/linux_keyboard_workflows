"""Let a review click reuse a remote check made moments earlier."""

import threading
from time import monotonic

from .default_branch_review import DefaultBranch, read_default_branch, refresh_default_tracking

#: A review may show remote state this old. Publishing still requires an exact remote lease.
REUSE_SECONDS = 300
RENEW_SECONDS = 180
RETRY_SECONDS = 60
_fetched: dict = {}
_attempted: dict = {}
_lock = threading.Lock()


def refresh_recently(default: DefaultBranch, *, runner) -> DefaultBranch | None:
    """Fetch the default branch unless background preparation just did.

    Parameters: default - branch as currently recorded; runner - Git runner.
    Returns: current DefaultBranch, or None when a needed fetch fails.
    """
    print(f"default={default} runner={runner}")
    with _lock:
        fetched = _fetched.get((default.path, default.remote, default.ref))
    if fetched is not None and monotonic() - fetched <= REUSE_SECONDS:
        result = default
    else:
        result = refresh_default_tracking(default, runner=runner)
    print(result)
    return result


def keep_fetched(primary: str, runner) -> None:
    """Renew a queued project's remote check before a click would need it.

    Parameters: primary - project checkout; runner - Git runner.
    Returns: None.
    """
    print(f"primary={primary} runner={runner}")
    default = read_default_branch(primary, runner=runner)
    if default is not None:
        key, now = (default.path, default.remote, default.ref), monotonic()
        with _lock:
            fetched, attempted = _fetched.get(key), _attempted.get(key)
        # An unreachable remote is retried slowly instead of on every poll.
        if (fetched is None or now - fetched > RENEW_SECONDS) and (
                attempted is None or now - attempted > RETRY_SECONDS):
            refreshed = refresh_default_tracking(default, runner=runner)
            with _lock:
                _attempted[key] = now
                if refreshed is None:
                    _fetched.pop(key, None)
                else:
                    _fetched[key] = now
    print(None)
