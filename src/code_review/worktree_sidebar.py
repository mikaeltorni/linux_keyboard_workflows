"""Fit the terminal's checkout list above the review map."""

from pathlib import Path

from ..overlay.notes_display import format_review_map_text, text_display_width


def worktree_rows(paths: tuple[Path, ...], selected: int, width: int, height: int) -> list[str]:
    """Center a bounded list of separated checkout names on the current range.
    Parameters: paths - terminal checkouts; selected - active index; width - cells per row;
        height - available rows above the file map.
    Returns: marked right-column cells.
    """
    print(f"paths={paths} selected={selected} width={width} height={height}")
    labels = [path.name for path in paths]
    depth = 1
    while len(set(labels)) < len(paths) and depth < max(len(path.parts) for path in paths):
        depth += 1
        labels = ["/".join(path.parts[-depth:]) for path in paths]
    slots = max(1, (height - 1) // 2)
    start = max(0, min(selected - slots // 2, len(paths) - slots))
    end = min(start + slots, len(paths))
    heading = f"WORKTREES {selected + 1}/{len(paths)}   Ctrl+↑/↓"
    if start or end < len(paths):
        heading += f"   ↑{start} ↓{len(paths) - end}"
    rows = [format_review_map_text(heading)]
    for index in range(start, end):
        name = " ".join(labels[index].split())
        if text_display_width(name) > width - 2:
            name = name[-(width - 3):]
            while text_display_width(name) > width - 3:
                name = name[1:]
            name = "…" + name
        pointer = "▶ " if index == selected else "  "
        rows.append(format_review_map_text(pointer + name, reviewed=index == selected))
        rows.append(format_review_map_text("─" * width))
    print(rows)
    return rows
