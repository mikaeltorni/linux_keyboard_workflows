"""Build line-numbered, read-only source evidence from a Git checkout."""

from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess

from .local_range import local_range
from .location import require_file

PRIVATE = re.compile(
    r"(^|/)(\.git|\.env[^/]*|\.ssh|\.aws|\.gnupg|\.npmrc|\.netrc|\.pypirc|\.venv|"
    r"\.log|node_modules|__pycache__|id_(rsa|ed25519|ecdsa).*|"
    r"(?:.*[._-])?(?:secrets?|credentials?|tokens?|sessions?|transcripts?|rollout|auth)(?:[._-].*)?\.(?:json|txt|env|ini|toml|ya?ml|csv|db|sqlite)"
    r"|(?:used_)?notes\.(?:json|txt)|.*\.(?:pem|p12|pfx|key|keystore|log|jsonl))(/|$)", re.I,
)
SECRET = re.compile(
    r"-----BEGIN [\w ]*PRIVATE KEY|\b(?:sk-(?:or-v1-)?|gh[pousr]_|github_pat_)[\w-]{15,}"
    r"|(?:password|passwd|secret|token|api[_-]?key|authorization)[\"']?\s*[:=]\s*[\"']?[^\s]{6,}", re.I,
)
FIRST_LIMIT = 70000


@dataclass
class Project:
    """One checkout with Git-visible text candidates and its focused context."""

    root: Path
    files: tuple[str, ...] = field(repr=False)
    delta: str = field(repr=False)
    nearby: dict[str, str] = field(repr=False)


def git(root, *args):
    """Read Git output without exposing source in diagnostics.
    Parameters: root - repository, args - fixed Git operation and arguments.
    Returns: decoded output.
    """
    print(f"{root=} {args=}")
    result = subprocess.check_output(
        ["git", "--literal-pathspecs", *args], cwd=root, timeout=15, stderr=subprocess.DEVNULL,
    ).decode("utf-8", "replace")
    print(f"<private length={len(result)}>")
    return result


def eligible(name):
    """Exclude private artifacts and nonportable paths before loading content.
    Parameters: name - Git-relative name.
    Returns: whether the name may be inspected.
    """
    print(f"{name=}")
    result = bool(name and name.isprintable() and not PRIVATE.search(name))
    print(result)
    return result


def source_lines(root, name):
    """Read only plain checkout files, masking likely credentials in place.
    Parameters: root - Git checkout, name - eligible path.
    Returns: current source lines, empty for binary, linked or unreadable files.
    """
    print(f"{root=} {name=}")
    lines = []
    try:
        path = require_file(root, name)
        with path.open("rb") as stream:
            if b"\0" not in stream.read(8192):
                stream.seek(0)
                text = stream.read().decode("utf-8")
                if "\0" not in text and "PRIVATE KEY-----" not in text:
                    lines = ["[redacted]" if SECRET.search(line) else line for line in text.splitlines()]
    except (OSError, ValueError, RuntimeError):
        pass
    print(f"<private lines={len(lines)}>")
    return lines


def numbered(lines, start=1):
    """Format source with physical one-based line numbers.
    Parameters: lines - source slice, start - original first line.
    Returns: numbered source text.
    """
    print(f"lines=<private count={len(lines)}> {start=}")
    result = "\n".join(f"{n}:{line}" for n, line in enumerate(lines, start))
    print(f"<private length={len(result)}>")
    return result


def working_delta(root, workspace):
    """Collect staged, unstaged, untracked and reviewed changes.
    Parameters: root - Git checkout, workspace - optional displayed review.
    Returns: changed paths mapped to filtered patches.
    """
    print(f"{root=} {workspace=}")
    base = workspace.review_base if workspace else ""
    if not base:
        task = local_range(str(root), subprocess.run)
        base = task.review_base if task else "HEAD"
    exists = subprocess.run(["git", "rev-parse", "--verify", "--quiet", base + "^{commit}"],
                            cwd=root, capture_output=True, timeout=5).returncode == 0
    patches = {}
    if workspace:
        for file in workspace.files:
            if eligible(file.path) and not file.binary:
                patch = "\n".join(line.text for line in file.lines)
                if "PRIVATE KEY-----" not in patch:
                    patches[file.path] = patch
    if exists:
        diff = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color")
        for name in git(root, *diff, "--name-only", "-z", base, "--").split("\0"):
            if eligible(name) and not (root / name).is_symlink():
                patch = git(root, *diff, base, "--", name)
                if "PRIVATE KEY-----" not in patch:
                    patches[name] = patch
                else:
                    patches.pop(name, None)
    untracked = ["--others", "--exclude-standard"]
    if not exists:
        untracked.append("--cached")
    for name in git(root, "ls-files", "-z", *untracked).split("\0"):
        if eligible(name) and not (root / name).is_symlink():
            patches[name] = "New file (all lines added)"
    print(f"<private changes={len(patches)}>")
    return patches


def project_context(root, workspace=None, file_index=0):
    """Prioritize reviewed and changed paths, then their sibling files.
    Parameters: root - checkout, workspace - optional review snapshot, file_index - selected review file.
    Returns: inventory, delta and nearby source within the initial request budget.
    """
    print(f"{root=} {workspace=} {file_index=}")
    inventory = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    files = tuple(dict.fromkeys(name for name in inventory.split("\0")
                               if eligible(name) and not (root / name).is_symlink()))
    changes = working_delta(root, workspace)
    selected = (workspace.files[file_index].path
                if workspace and 0 <= file_index < len(workspace.files) else "")
    names = sorted(changes, key=lambda name: name != selected)
    parents = {Path(name).parent for name in names}
    siblings = [name for name in files if name not in changes and Path(name).parent in parents]
    patches, nearby = [], {}
    remaining = FIRST_LIMIT
    for name in names + siblings:
        if remaining <= 0:
            break
        patch = changes.get(name, "")
        if patch:
            clean = "\n".join("[redacted]" if SECRET.search(line) else line for line in patch.splitlines())
            patches.append(f"{name}\n{clean[:12000]}")
        lines = source_lines(root, name)
        if not lines:
            continue
        match = re.search(r"^@@ .*?\+(\d+)", patch, re.M)
        start = max(0, int(match[1]) - 60) if match and len(lines) > 400 else 0
        text = numbered(lines[start:start + 500], start + 1)[:min(remaining, 24000)]
        nearby[name] = text
        remaining -= len(text)
    result = Project(root, files, "\n".join(patches)[:30000], nearby)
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
    for index, name in enumerate(project.files, 1):
        if (index - 1) % max(1, len(project.files) // 24) == 0:
            report(index - 1, f"Reading file {index} of {len(project.files)}")
        lines = source_lines(project.root, name)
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
    names = (name for name in operand if name in project.files) if mode == "read" else project.files
    result = {}
    remaining = FIRST_LIMIT
    for name in names:
        lines = source_lines(project.root, name)
        if not lines:
            continue
        if mode == "find":
            matches = [i for i, line in enumerate(lines) if operand in line.casefold()]
            if not matches:
                continue
            rows = sorted({i for hit in matches[:8] for i in range(max(0, hit - 6), min(len(lines), hit + 7))})
            text = "\n".join(f"{i + 1}:{lines[i]}" for i in rows)
        else:
            text = numbered(lines)
        result[name] = text[:remaining]
        remaining -= len(result[name])
        if not remaining:
            break
    print(f"<private files={len(result)}>")
    return result
