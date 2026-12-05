"""Catalog of dispatchable skills that a note can be sent with.

The ``programming_prompts`` repository separates always-on guidance (``skills/``)
from *dispatchable* skills (``dispatch-skills/``) that an agent only runs when it
is explicitly invoked — for example ``github-seo-outreach``. The installer
(``linux_codex_claude_code_setup``) copies each of those skills into every
harness skill directory, so the same skill resolves as ``/<name>`` in Claude
Code, Cline, Grok, and opencode and as ``$<name>`` in the Codex-family
launchers.

This module is the read-only view of that folder for the notes UI:

* :func:`dispatch_skills_dir` — where the catalog lives (env override first).
* :func:`read_dispatch_skills` — parse ``<dir>/<name>/SKILL.md`` into
  :class:`DispatchSkill` rows for the selector.
* :func:`skill_invocation` — the invocation text for one harness, so the
  dispatch prompt uses the syntax that harness actually understands.

Nothing here raises into the hotkey thread: a missing folder, an unreadable
file, or malformed front matter degrades to "no skills" or to sensible
directory-derived defaults.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from src.debug_logger import get_logger, log_call

logger = get_logger(__name__, "dispatch_skills.log")

# Catalog location when the environment says nothing. Mirrors the layout the
# installer reads (``$PROGRAMMING_PROMPTS_DIR/dispatch-skills``).
DEFAULT_DISPATCH_SKILLS_DIR = "~/projects/programming_prompts/dispatch-skills"

# Override for tests, alternate checkouts, and non-default project roots.
DISPATCH_SKILLS_DIR_ENV = "PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR"

# File carrying one skill's front matter inside its folder.
SKILL_FILE_NAME = "SKILL.md"

# Harnesses that expose installed skills as slash commands.
SLASH_COMMAND_CLIS = frozenset({"cca", "cla", "ga", "oca"})

# Codex-family launchers, which invoke the same skills with ``$name``.
CODEX_FAMILY_CLIS = frozenset({"ca", "na"})

# Plain-API launchers (OpenRouter, local Qwen) have no skill directory, so the
# skill has to be named in prose instead of through a command prefix.
_PLAIN_TEXT_INVOCATION = "Use the {name} skill"

# Front matter delimiter at the top of a SKILL.md document.
_FRONT_MATTER_FENCE = "---"

# ``key: value`` at the start of a front-matter line.
_FRONT_MATTER_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$")

# YAML block-scalar markers (``>``, ``>-``, ``|``, ``|-``) that introduce a
# folded or literal multi-line value.
_BLOCK_SCALAR = re.compile(r"^[>|][+-]?$")

# First Markdown H1 in the body, used as the human-readable title.
_TITLE_HEADING = re.compile(r"^#\s+(.*\S)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class DispatchSkill:
    """One dispatchable skill offered by the notes selector.

    Args:
        name: Skill identifier, matching the folder and the installed command
            (``github-seo-outreach``).
        title: Human-readable heading for the menu row.
        description: One-line summary taken from the front matter.
        path: Absolute path of the ``SKILL.md`` that defined this row.
    """

    name: str
    title: str
    description: str
    path: Path

    def invocation(self, cli: str) -> str:
        """Return the text that invokes this skill on ``cli``.

        Args:
            cli: ACC launcher token such as ``cca``, ``ca``, or ``qa``.

        Returns:
            ``/name`` for slash-command harnesses, ``$name`` for the
            Codex family, or a plain-text instruction otherwise.
        """
        return skill_invocation(self.name, cli)


@log_call(logger)
def dispatch_skills_dir(directory: str | Path | None = None) -> Path:
    """Return the folder holding the dispatchable skill catalog.

    Args:
        directory: Explicit override; when ``None`` the
            ``PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR`` environment variable is
            consulted before :data:`DEFAULT_DISPATCH_SKILLS_DIR`.

    Returns:
        An absolute, user-expanded path. The folder may not exist.
    """
    raw = directory or os.environ.get(DISPATCH_SKILLS_DIR_ENV) or DEFAULT_DISPATCH_SKILLS_DIR
    return Path(raw).expanduser()


@log_call(logger)
def skill_invocation(name: str, cli: str) -> str:
    """Return how ``cli`` invokes the skill called ``name``.

    Args:
        name: Skill identifier as installed into the harness skill directory.
        cli: ACC launcher token (``ca``, ``cca``, ``ga``, ``cla``, ``oa``,
            ``na``, ``qa``, ``oca``).

    Returns:
        ``/name``, ``$name``, or a prose instruction for harnesses that have
        no skill mechanism at all.
    """
    if cli in SLASH_COMMAND_CLIS:
        return f"/{name}"
    if cli in CODEX_FAMILY_CLIS:
        return f"${name}"
    logger.debug("No skill command syntax for cli=%s; using prose", cli)
    return _PLAIN_TEXT_INVOCATION.format(name=name)


@log_call(logger)
def read_dispatch_skills(
    directory: str | Path | None = None,
) -> tuple[DispatchSkill, ...]:
    """Read every dispatchable skill under ``directory``.

    Args:
        directory: Catalog folder; defaults to :func:`dispatch_skills_dir`.

    Returns:
        Skills sorted by name. An absent, empty, or unreadable catalog yields
        an empty tuple rather than raising.
    """
    root = dispatch_skills_dir(directory)
    if not root.is_dir():
        logger.info("Dispatch skill catalog missing: %s", root)
        return ()

    skills: list[DispatchSkill] = []
    for child in sorted(root.iterdir()):
        skill_file = child / SKILL_FILE_NAME
        if not child.is_dir() or not skill_file.is_file():
            continue
        skill = _read_skill(skill_file, child.name)
        if skill is not None:
            skills.append(skill)

    logger.info("Loaded %d dispatch skill(s) from %s", len(skills), root)
    return tuple(sorted(skills, key=lambda entry: entry.name))


def _read_skill(skill_file: Path, folder_name: str) -> DispatchSkill | None:
    """Parse one ``SKILL.md`` into a row, or ``None`` when it cannot be read.

    Args:
        skill_file: Path of the ``SKILL.md`` document.
        folder_name: Owning directory name, used when front matter omits
            ``name``.

    Returns:
        A :class:`DispatchSkill`, or ``None`` if the file is unreadable.
    """
    try:
        text = skill_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        logger.warning("Skipping unreadable skill %s: %s", skill_file, error)
        return None

    front_matter = _parse_front_matter(text)
    name = front_matter.get("name") or folder_name
    title = _first_heading(text) or name
    return DispatchSkill(
        name=name,
        title=title,
        description=front_matter.get("description", ""),
        path=skill_file,
    )


def _parse_front_matter(text: str) -> dict[str, str]:
    """Return the leading YAML front-matter mapping as flat strings.

    Only the shapes SKILL.md files actually use are supported: ``key: value``
    and folded/literal block scalars, whose continuation lines are joined into
    one whitespace-normalized line.

    Args:
        text: Full document text.

    Returns:
        Mapping of front-matter keys to single-line values; empty when the
        document has no front matter.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != _FRONT_MATTER_FENCE:
        return {}

    values: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[1:]:
        if line.strip() == _FRONT_MATTER_FENCE:
            break
        match = _FRONT_MATTER_KEY.match(line)
        if match and not line[:1].isspace():
            current = match.group(1)
            inline = match.group(2).strip()
            values[current] = [] if _BLOCK_SCALAR.match(inline) else [inline]
        elif current is not None and line.strip():
            values[current].append(line.strip())

    return {key: " ".join(part for part in parts if part) for key, parts in values.items()}


def _first_heading(text: str) -> str | None:
    """Return the first Markdown H1 in ``text``, or ``None`` when absent.

    Args:
        text: Full document text.

    Returns:
        The heading without its leading ``#``.
    """
    match = _TITLE_HEADING.search(text)
    return match.group(1) if match else None
