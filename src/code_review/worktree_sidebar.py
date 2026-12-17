"""One bounded file checklist grouped by the terminal's worktrees."""

from pathlib import Path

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
                  inventories, active_rows: list[str], checked: dict[Path, set[str]]) -> list[str]:
    """Keep the active checklist visible with neighboring groups in session order.
    Parameters: paths - checkout roots; selected - active index; width - column cells;
        height - total row budget; inventories - paths by checkout; active_rows - current file coverage;
        checked - explicitly reviewed file paths by checkout.
    Returns: grouped, marked review map cells.
    """
    print(f"paths={paths} selected={selected} width={width} height={height} "
          f"inventories={inventories} active_rows={active_rows} checked={checked}")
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
        prefix = pointer + ("✓ " if complete else "")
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
