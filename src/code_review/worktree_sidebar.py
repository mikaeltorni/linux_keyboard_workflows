"""One bounded file checklist grouped by the terminal's worktrees."""

from collections.abc import Callable
from functools import partial
from pathlib import Path

from .completion_scope import CompletionScope, DISMISSED_MERGE
from .models import ReviewWorkspace
from .worktree_scroll import SCROLL_BAR_CELLS, list_offset, scroll_bar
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


def _file_rows(files: tuple[str, ...] | None, loaded: bool, reviewed: set[str]) -> list[tuple[str, str, bool]]:
    """List one inactive checkout's files, or its status when there are none.
    Parameters: files - pending paths, or None when unavailable; loaded - whether Git has answered;
        reviewed - explicitly reviewed paths.
    Returns: row prefix, label and reviewed state for each line.
    """
    print(f"files={files} loaded={loaded} reviewed={reviewed}")
    if files:
        result = [("    ✓ " if name in reviewed else "    ", name, name in reviewed) for name in files]
    else:
        status = "Loading…" if not loaded else "Unavailable" if files is None else "No pending changes"
        result = [("    ", status, False)]
    print(result)
    return result


def session_worktree_features(review) -> dict[str, str]:
    """Find the feature names published for the terminal under review.

    Parameters: review - active review controller.
    Returns: feature name by checkout path, empty when the terminal published none.
    """
    print(f"review={object.__repr__(review)}")
    if review._push_review:
        # A push review replaces the session with one entry per patch, so match the live terminal.
        name = review._session_plan.tmux_name if review._session_plan else ""
        sessions = [session for session in review.session_provider() if name and session.tmux_name == name]
    else:
        sessions = review.sessions[review.session_index:review.session_index + 1]
    result = dict(sessions[0].worktree_features) if sessions else {}
    print(result)
    return result


def format_worktree_row(
    label: str,
    width: int,
    *,
    selected: bool,
    complete: bool,
    published: bool = False,
) -> str:
    """Format one worktree heading row for the review map sidebar.

    Parameters: label - worktree display name; width - available monospace cells;
        selected - whether this checkout is active; complete - whether all files are reviewed;
        published - whether this checkout is already published.
    Returns: formatted review map row text.
    """
    print(f"label={label!r} width={width} selected={selected} complete={complete} published={published}")
    prefix = "▶ " if selected else "  "
    prefix += "Published · " if published else "✓ " if complete else ""
    result = format_review_map_text(prefix + _fit(label, width - len(prefix)), reviewed=complete)
    print(result)
    return result


def worktree_rows(paths: tuple[Path, ...], selected: int, width: int, height: int,
                  inventories, active_rows: list[str | Callable[[], str]], checked: dict[Path, set[str]],
                  published: set[Path], *, focus: int = 0,
                  requested: int | None = None,
                  features: dict[Path, str] | None = None, siblings=None) -> tuple[list[str], int]:
    """Show one window of the full checklist, in session order.
    Parameters: paths - checkout roots; selected - active index; width - column cells;
        height - total row budget; inventories - paths by checkout; active_rows - current file cells,
        or functions that build them when visible;
        checked - explicitly reviewed file paths by checkout; published - clean published checkouts;
        focus - selected file's index in active_rows; requested - scrolled offset, or None to follow
        the selection; features - feature name by checkout, shown under its label;
        siblings - deferred file cells for other loaded checkouts.
    Returns: the heading with the visible review map cells, and the first visible row's offset.
    """
    print(f"paths={paths} selected={selected} width={width} height={height} "
          f"inventories={inventories} active_rows={active_rows} checked={checked} published={published} "
          f"focus={focus} requested={requested} features={features} siblings={object.__repr__(siblings)}")
    labels = [path.name for path in paths]
    depth = 1
    while len(set(labels)) < len(paths) and depth < max(len(path.parts) for path in paths):
        depth += 1
        labels = ["/".join(path.parts[-depth:]) for path in paths]
    # Ready cells stay strings; the rest are formatted only when visible.
    entries: list[str | Callable[[], str] | tuple[str, str, bool]] = []
    text_width = width - SCROLL_BAR_CELLS
    group = range(0)
    for index, path in enumerate(paths):
        start = len(entries)
        files = inventories.get(path)
        reviewed = checked.get(path, set())
        complete = bool(files) and reviewed.issuperset(files)
        entries.append(partial(
            format_worktree_row,
            labels[index],
            text_width,
            selected=index == selected,
            complete=complete,
            published=path in published,
        ))
        if (features or {}).get(path):
            entries.append(("    Feature: ", features[path], False))
        if index == selected and active_rows:
            entries.extend(active_rows)
        else:
            rows = siblings(path, reviewed, text_width) if siblings else []
            entries.extend(rows or _file_rows(files, path in inventories, reviewed))
        entries.append(("", "─" * text_width, False))
        if index == selected:
            group = range(start, len(entries))
    visible = max(1, height - 1)
    heading_rows = 2 if (features or {}).get(paths[selected]) else 1
    focus_row = group.start + (heading_rows + focus if active_rows else 0)
    offset = list_offset(requested, len(entries), visible, group, focus_row)
    heading = f"WORKTREES {selected + 1}/{len(paths)}  Ctrl+↑/↓  Ctrl+→ skip  "
    bar = scroll_bar(offset, len(entries), visible) if len(entries) > visible else []
    if bar:
        heading += "Ctrl+wheel  "
    result = [format_review_map_text(heading + "REVIEW MAP")]
    for row, entry in enumerate(entries[offset:offset + visible]):
        if isinstance(entry, tuple):
            prefix, label, reviewed_row = entry
            entry = format_review_map_text(prefix + _fit(label, text_width - len(prefix)), reviewed=reviewed_row)
        elif callable(entry):
            entry = entry()
        if bar:
            # The first and last characters are the cell's color markers.
            gap = " " * (width - 1 - text_display_width(entry[1:-1]))
            entry += gap + format_review_map_text(bar[row])
        result.append(entry)
    print((result, offset))
    return result, offset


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
