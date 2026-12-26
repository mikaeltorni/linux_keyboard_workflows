"""Build line-numbered, read-only source evidence from a Git checkout."""

from dataclasses import dataclass, field
from pathlib import Path

from .. import native
from .repository import _wire


@dataclass
class Project:
    """One checkout with Git-visible text candidates and its focused context."""

    root: Path
    files: tuple[str, ...] = field(repr=False)
    delta: str = field(repr=False)
    nearby: dict[str, str] = field(repr=False)


def project_context(root, workspace=None, file_index=0):
    """Prioritize reviewed and changed paths, then their sibling files.
    Parameters: root - checkout, workspace - optional review snapshot, file_index - selected review file.
    Returns: inventory, delta and nearby source within the initial request budget.
    """
    print(f"{root=} {workspace=} {file_index=}")
    files = workspace.files if workspace else ()
    found = native.call(
        "review_source", root=_wire(root), base=workspace.review_base if workspace else "",
        reviewed=[(file.path, "\n".join(line.text for line in file.lines))
                  for file in files if file.path.isprintable() and not file.binary],
        selected=files[file_index].path.encode(errors="replace").decode() if 0 <= file_index < len(files) else "",
    )
    files, nearby = tuple(found["files"]), dict(found["nearby"])
    result = Project(root, files, found["delta"], nearby)
    print(f"{result=} files={len(files)} nearby={len(nearby)}")
    return result


# Keep large projects within the provider window, including UTF-8 data.
BATCH_SIZE = 600_000


def repository_batches(project, report):
    """Stream numbered files in order, splitting large files without dropping their tail.
    Parameters: project - eligible Git inventory, report - file progress callback.
    Returns: iterator yielding source maps and the current file count.
    """
    print(f"{project=} {report=}")
    page = {}
    used = 0
    step = max(1, len(project.files) // 24)
    for index, name in enumerate(project.files, 1):
        if (index - 1) % step == 0:
            report(index - 1, f"Reading file {index} of {len(project.files)}")
            group = native.call("review_source_lines", root=_wire(project.root),
                                files=project.files[index - 1:index - 1 + step])
        lines = group[(index - 1) % step]
        for number, line in enumerate(lines, 1):
            prefix = f"{number}:"
            pieces = range(0, max(1, len(line)), BATCH_SIZE)
            for offset in pieces:
                row = prefix + line[offset:offset + BATCH_SIZE]
                size = len(row.encode()) + 1
                if used and used + size > BATCH_SIZE:
                    yield {path: "\n".join(rows) for path, rows in page.items()}, index - 1
                    used, page = 0, {}
                page.setdefault(name, []).append(row)
                used += size
    if page:
        yield {path: "\n".join(rows) for path, rows in page.items()}, len(project.files)
    print(None)


def parse_lookup(reply):
    """Decode only file reads and literal text queries.
    Parameters: reply - model response object.
    Returns: hashable action and arguments or None for no lookup.
    """
    print("reply=<private>")
    names, query = reply.get("read"), reply.get("find")
    result = None
    if isinstance(names, list) and names and all(isinstance(item, str) for item in names):
        result = ("read", tuple(dict.fromkeys(names[:6])))
    elif isinstance(query, str) and query.strip():
        result = ("find", query.strip().casefold())
    print(f"action={result[0] if result else None} arguments=<private>")
    return result


def lookup_source(project, action):
    """Resolve model requests only against eligible files, without executing model text.
    Parameters: project - Git scope, action - parsed read list or literal search.
    Returns: numbered source for the next turn.
    """
    print(f"{project=} action=<private>")
    mode, operand = action
    allowed = set(project.files)
    files = [name for name in operand if name in allowed] if mode == "read" else project.files
    result = dict(native.call("review_source_find", root=_wire(project.root), files=files,
                              find=operand.encode(errors="replace").decode() if mode == "find" else None))
    print(f"<private files={len(result)}>")
    return result
