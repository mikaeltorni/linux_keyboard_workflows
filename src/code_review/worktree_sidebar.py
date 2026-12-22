"""One bounded file checklist grouped by the terminal's worktrees."""

from pathlib import Path

from .completion_scope import CompletionScope, DISMISSED_MERGE
from .models import ReviewWorkspace
from ..overlay.review_button import CODE_REVIEW_OVERLAY_COLOR, REVIEW_FOOTER, review_frame
from ..overlay.notes_display import format_review_map_text, text_display_width


def _fit(label: str, width: int) -> str:
    """Keep the useful end of long paths within their display column.
    Parameters: label - path label; width - available monospace cells.
    Returns: a single-line label.
    """
    print(f"label={label!r} width={width}")
    result = " ".join(label.splitlines()).expandtabs(4)
    if text_display_width(result) > width:
        result = result[-(width - 1):]
        while text_display_width(result) >= width:
            result = result[1:]
        result = "…" + result
    print(result)
    return result


def worktree_rows(paths: tuple[Path, ...], selected: int, width: int, height: int,
                  inventories, active_rows: list[str], checked: dict[Path, set[str]],
                  published: set[Path]) -> list[str]:
    """Keep the active checklist visible with neighboring groups in session order.
    Parameters: paths - checkout roots; selected - active index; width - column cells;
        height - total row budget; inventories - paths by checkout; active_rows - current file coverage;
        checked - explicitly reviewed file paths by checkout; published - clean published checkouts.
    Returns: grouped, marked review map cells.
    """
    print(f"paths={paths} selected={selected} width={width} height={height} "
          f"inventories={inventories} active_rows={active_rows} checked={checked} published={published}")
    labels = [path.name for path in paths]
    depth = 1
    while len(set(labels)) < len(paths) and depth < max(len(path.parts) for path in paths):
        depth += 1
        labels = ["/".join(path.parts[-depth:]) for path in paths]
    rule = format_review_map_text("─" * width)
    groups = {}
    remaining = height - 1
    for index in sorted(range(len(paths)), key=lambda i: abs(i - selected)):
        if remaining < 3 and groups:
            break
        if groups and not (min(groups) - 1 <= index <= max(groups) + 1):
            continue
        path = paths[index]
        pointer = "▶ " if index == selected else "  "
        files = inventories.get(path)
        reviewed = checked.get(path, set())
        complete = bool(files) and reviewed.issuperset(files)
        prefix = pointer + ("Published · " if path in published else "✓ " if complete else "")
        title = format_review_map_text(prefix + _fit(labels[index], width - len(prefix)), reviewed=complete)
        if index == selected and active_rows:
            rows = active_rows
        else:
            if not files:
                status = "Loading…" if path not in inventories else (
                    "Unavailable" if files is None else "No pending changes"
                )
                rows = [format_review_map_text("    " + status)]
            else:
                limit = max(1, remaining - 2)
                rows = []
                for name in files[:limit]:
                    mark = "    ✓ " if name in reviewed else "    "
                    rows.append(format_review_map_text(
                        mark + _fit(name, width - len(mark)), reviewed=name in reviewed,
                    ))
                if len(files) > limit:
                    rows[-1] = format_review_map_text(f"    … {len(files) - limit + 1} more files")
        groups[index] = [title, *rows, rule]
        remaining -= len(groups[index])
    heading = f"WORKTREES {selected + 1}/{len(paths)}   Ctrl+↑/↓   REVIEW MAP"
    if len(groups) < len(paths):
        heading += f"   ↑{min(groups)} ↓{len(paths) - max(groups) - 1}"
    result = [format_review_map_text(heading)]
    for index in sorted(groups):
        result.extend(groups[index])
    print(result)
    return result


def empty_review_frame(
    lines: list[str], controls: list[str], sidebar: list[str], workspace: ReviewWorkspace,
    *, pending: bool, completion: bool, required: bool, published_step: bool,
) -> str:
    """Explain a clean checkout and keep available actions in the fixed footer.

    Parameters: lines - private review header; controls - current actions; sidebar - task map;
        workspace - selected checkout; pending - showing confirmation; completion - can finish task;
        required - stack review required; published_step - can advance from this publication.
    Returns: formatted overlay frame.
    """
    print(f"lines={len(lines)} controls={len(controls)} sidebar={len(sidebar)} workspace={workspace.root} "
          f"pending={pending} completion={completion} required={required} published_step={published_step}")
    if not pending:
        lines.append("Working tree is clean.")
        controls.append("Alt+↑/↓ sessions · Ctrl+Alt+↑/↓ worktrees · Esc-close")
    if workspace.reviewed_head:
        lines.append("Already reviewed. No changes since review.")
    if workspace.published_ref:
        lines.append(f"Already published on {workspace.published_ref}.")
        if workspace.published_files:
            controls.append("H = view published diff")
    if not pending and completion:
        if published_step:
            controls.append("→ / Enter continue · Ctrl+Enter skip review")
        elif required:
            controls.append("No remaining task diff · Enter continue · Ctrl+Enter skip review")
        else:
            controls.append("No remaining task diff · Ctrl+Enter finish task without review; "
                            "Enter confirms moving it to Done")
    result = review_frame(lines + sidebar, controls)
    print(f"review_chars={len(result)}")
    return result


def close_prompt(
    workspace: ReviewWorkspace | None, message: str, scope: CompletionScope | None,
    *, required: bool, loading: bool, pending: bool, review_visible: bool = False,
) -> str:
    """Use a plain prompt while checking or confirming a close outside a file review.

    Parameters: workspace - current selection; message - private confirmation and controls;
        scope - checkout statuses; required - scoped close; loading - checking Git; pending - waiting for confirmation;
        review_visible - whether the full review is already on screen.
    Returns: compact text or an empty string when the full review should stay visible.
    """
    print(f"workspace={workspace.root if workspace else None} message={len(message)} chars "
          f"scope={object.__repr__(scope)} required={required} loading={loading} pending={pending} "
          f"review_visible={review_visible}")
    result = ""
    if required and loading and workspace is None:
        if review_visible and scope and scope.files:
            # Switching checkouts keeps the open review and its checklist in place.
            print("prompt_chars=0")
            return ""
        result = "Checking session changes…\nCtrl+Enter skip review · Esc cancel"
    elif pending and workspace and workspace.reviewed_head and scope and len(scope.deliveries) > 1:
        # Keep the right-hand checklist visible when reopening a reviewed session.
        print("prompt_chars=0")
        return ""
    elif required and pending and not (workspace and (workspace.files or workspace.external_delta)):
        lines = [message]
        if workspace and workspace.published_ref:
            lines.append(f"Already published on {workspace.published_ref}.")
            if workspace.published_files:
                lines.append("H = view published diff")
        elif workspace and workspace.reviewed_head:
            lines.append("Already reviewed. No changes since review.")
        if scope and scope.dismissed:
            lines.append(f"{DISMISSED_MERGE} ({len(scope.dismissed)})")
        result = "\n".join(lines)
    print(f"prompt_chars={len(result)}")
    return result


def presentation_style(
    text: str, previous: str | None, *, required: bool, confirming: bool, action_color: str,
) -> tuple[str, bool]:
    """Reserve the monitor-sized review layout for frames with review controls.

    Parameters: text - private rendered frame; previous - last color; required - scoped close;
        confirming - explicit action card;
        action_color - the selected action's compact overlay color.
    Returns: the GTK layout color and whether to refresh it on a visible overlay.
    """
    print(f"text={len(text)} chars previous={previous} required={required} "
          f"confirming={confirming} action_color={action_color}")
    compact = confirming or (required and REVIEW_FOOTER not in text)
    color = action_color if compact else CODE_REVIEW_OVERLAY_COLOR
    result = color, confirming or previous != color
    print(result)
    return result
