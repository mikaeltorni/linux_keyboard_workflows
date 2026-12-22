"""Look up a review's delivery targets without repeating unchanged Git answers."""

import subprocess
from functools import partial

from ..notes.git_scan_cache import scan_runner


def target_resolver(build):
    """Bind one load's target lookup to the answers background preparation already read.

    Approval and publishing recheck their target with an uncached runner.
    Parameters: build - session candidate builder accepting a Git runner.
    Returns: a lookup taking checkout paths; create a new one for every load.
    """
    print(f"build={build}")
    result = partial(build, runner=scan_runner(subprocess.run))
    print(result)
    return result
