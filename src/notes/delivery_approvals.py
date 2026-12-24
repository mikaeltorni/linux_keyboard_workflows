"""Tell a delivery whose baseline moved through approvals from one that really changed."""

from dataclasses import replace
import subprocess

from .default_branch_review import (
    approved_default_reviews, delivery_review_commits, reviewed_default_branch,
)
from .project_unpushed import UnpushedPushCandidate


def moved_only_by_approval(
    pinned: UnpushedPushCandidate, current: UnpushedPushCandidate, *, runner=subprocess.run,
) -> bool:
    """Check that approving related deliveries is all that moved a pinned baseline.

    Parameters: pinned - delivery shown to the reviewer; current - same checkout resolved again;
        runner - Git subprocess runner.
    Returns: whether tip and destination match and every commit in only one range is approved.
    """
    print(f"pinned={pinned.review_base}..{pinned.review_head} "
          f"current={current.review_base}..{current.review_head} runner={runner}")
    result = False
    same_target = pinned == replace(
        current, review_base=pinned.review_base, count=pinned.count, commits=pinned.commits,
        delivery_already_reviewed=pinned.delivery_already_reviewed,
    )
    default = reviewed_default_branch(pinned, runner=runner) if same_target and pinned.delivery_head else None
    if default:
        before = set(delivery_review_commits(default, pinned, runner=runner))
        after = set(delivery_review_commits(default, current, runner=runner))
        result = bool(before and after) and (before ^ after) <= approved_default_reviews(default, runner=runner)
    print(result)
    return result
