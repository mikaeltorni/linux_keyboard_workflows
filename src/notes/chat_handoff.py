"""Hand a running agent's chat off to a freshly launched agent.

Backs the Ctrl+Alt+Enter notes-menu hotkey on an in-progress row: the linked
Agent Command Center tmux session's full pane transcript (the chat) is
captured, written to a markdown file under the launch cwd's ``tmp/`` directory,
a dedicated git worktree is created off the note's project repo, and the agent
selected in the receiving-model picker is launched inside that worktree with a
compact prompt that references the transcript file. Goal-enabled ACC launches
are left enabled so the receiving agent can read the goal instructions.
Everything here runs subprocesses synchronously, so callers MUST invoke these
helpers from a background thread — never from the grabbed evdev hotkey loop
(see AGENTS.md "Input / evdev safety").
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from ..debug_logger import get_logger

LOGGER = get_logger(__name__, "chat_handoff.log")

# Shared sibling worktree group. A project named ``widget`` therefore puts
# transfer receivers below ``../.worktrees/widget/`` instead of dirtying or
# nesting paths inside the source checkout.
HANDOFF_WORKTREE_DIR = ".worktrees"
# Stable, recognizable names for transfer receiver directories and branches.
HANDOFF_WORKTREE_LABEL = "transfer_feature"
HANDOFF_BRANCH_PREFIX = "transfer"
# Subdirectory under the launch cwd where captured transcripts are stored.
HANDOFF_TRANSCRIPT_SUBDIR = "tmp"
HANDOFF_TRANSCRIPT_FILENAME_PREFIX = "handoff-transcript"

# Header prepended to the handoff prompt so the receiving agent knows what it
# is looking at and what to do with it.
HANDOFF_PROMPT_HEADER = (
    "You are taking over a task from another agent. The full chat transcript "
    "of that agent's session is saved as a markdown file (see below). Read "
    "that file first, then continue the work from where the transcript leaves off."
)

# Instruction telling the receiving agent to consult the active goal before
# continuing the handed-off work.
GOAL_READ_INSTRUCTION = (
    "Before continuing, always read the instructions inside the goal."
)

HANDOFF_DECISION_INSTRUCTION = (
    "After reading the available transcript and inspecting the current "
    "worktree, decide whether any work remains. If the task is already "
    "complete, do not repeat it or make unnecessary edits. If you are "
    "materially unsure whether the task is complete or what action is still "
    "needed, ask the user one concise clarification question before changing "
    "anything; otherwise continue the remaining work."
)

HANDOFF_END_STATE_INSTRUCTION = (
    "Read the transcript through its final line before acting, while still "
    "using the whole history for context. Treat the source as interrupted only "
    "when its ending shows an unfinished action, pending tool call, error, or "
    "explicit incomplete status. A normal final response, completion summary, "
    "or clean handoff means the source ended normally."
)

ACC_TRANSFER_SOURCE_TMUX_ENV = "ACC_TRANSFER_SOURCE_TMUX"
HANDOFF_CLOSE_SOURCE_INSTRUCTION = (
    "After you have completed the takeover and any remaining work, make a "
    "shell tool call to `agent-command-center sessions close-transfer-source`. "
    "That target-free command is authorized by this receiver's transfer "
    "metadata and closes the old tmux session; do not substitute a raw tmux "
    "kill command."
)

# Separates optional text typed in the receiving-agent picker from the stable
# handoff contract and the original note text.
HANDOFF_EXTRA_CONTEXT_HEADER = "Additional transfer instructions from the user:"

# Appended to the end of a prompt when night mode is enabled.
NIGHT_MODE_PROMPT_SUFFIX = (
    "\n\n"
    "DO NOT ASK ANY QUESTIONS. We are running this overnight and it should be done by the morning."
)


def append_night_mode_suffix(prompt: str) -> str:
    """Append the overnight no-questions night-mode instruction to the end of a prompt.

    Parameters: prompt - prompt text to augment.
    Returns: prompt ending once with NIGHT_MODE_PROMPT_SUFFIX, or unchanged when blank.
    """
    print(f"prompt_len={len(prompt or '')}")
    if not prompt or not prompt.strip():
        print(f"result_len={len(prompt or '')}")
        return prompt
    marker = NIGHT_MODE_PROMPT_SUFFIX.strip()
    if prompt.rstrip().endswith(marker):
        print(f"result_len={len(prompt)}")
        return prompt
    result = prompt + NIGHT_MODE_PROMPT_SUFFIX
    print(f"result_len={len(result)}")
    return result


def strip_night_mode_suffix(prompt: str) -> str:
    """Remove a trailing night-mode suffix so startup instructions can precede it.

    Parameters: prompt - prompt text that may already end with the night-mode suffix.
    Returns: prompt without a trailing NIGHT_MODE_PROMPT_SUFFIX.
    """
    print(f"prompt_len={len(prompt or '')}")
    result = prompt
    if result.endswith(NIGHT_MODE_PROMPT_SUFFIX):
        result = result[: -len(NIGHT_MODE_PROMPT_SUFFIX)]
    print(f"result_len={len(result)}")
    return result

# Appended to an agent prompt when the note has a work-in-progress worktree
# assigned from the notes UI (see notes_mode "assign to worktree"). It points
# the fresh agent — often a new context window or a newer model retrying the
# task — at the branch that already holds the partial attempt so the work is
# reviewed and continued instead of restarted from scratch. Filled with
# ``str.format(branch=..., path=...)``.
WORKTREE_PROMPT_SUFFIX_TEMPLATE = (
    "\n\n"
    "A previous attempt at this task is already in progress on the git "
    "branch {branch!r} checked out in the worktree at {path}. Before doing "
    "anything else, inspect that work in progress, evaluate what is usable, "
    "and continue from it (or deliberately supersede it) rather than "
    "starting over from scratch."
)


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess | None:
    """Run ``argv`` capturing text output; ``None`` when the binary is missing."""
    if not shutil.which(argv[0]):
        return None
    try:
        return subprocess.run(list(argv), check=False, capture_output=True, text=True)
    except OSError:
        return None


def capture_chat_transcript(
    session_id: str,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess | None] | None = None,
) -> str | None:
    """Return the full chat transcript of a live ACC tmux session.

    Uses ``tmux capture-pane -p -S -`` so the entire scrollback (the whole
    conversation, not just the visible screen) is captured.

    Args:
        session_id: tmux session name of the running agent (e.g. ``acc-…``).
        runner: Injectable subprocess runner for tests.

    Returns:
        The trimmed transcript text, or ``None`` when tmux is unavailable,
        the session is gone, or the pane is empty.
    """
    run = runner or _run
    listed = run(
        [
            "tmux",
            "list-panes",
            "-s",
            "-t",
            session_id,
            "-F",
            "#{pane_id}\t#{session_name}:#{window_index}.#{pane_index}",
        ]
    )
    panes: list[tuple[str, str]] = []
    if listed is not None and listed.returncode == 0:
        for line in (listed.stdout or "").splitlines():
            pane_id, separator, label = line.partition("\t")
            if pane_id.strip():
                panes.append(
                    (
                        pane_id.strip(),
                        label.strip() if separator else pane_id.strip(),
                    )
                )
    if not panes:
        panes = [(session_id, session_id)]

    captured: list[tuple[str, str, str]] = []
    for pane_id, label in panes:
        result = run(
            [
                "tmux",
                "capture-pane",
                "-p",
                "-J",
                "-S",
                "-",
                "-E",
                "-",
                "-t",
                pane_id,
            ]
        )
        if result is None or result.returncode != 0:
            continue
        body = (result.stdout or "").strip("\n")
        if body.strip():
            captured.append((pane_id, label, body))
    if not captured:
        return None
    if len(captured) == 1:
        return captured[0][2]
    return "\n\n".join(
        f"## tmux pane {label} ({pane_id})\n\n{body}"
        for pane_id, label, body in captured
    )


def create_handoff_worktree(
    repo_path: str,
    now: datetime | None = None,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess | None] | None = None,
) -> str | None:
    """Create a fresh git worktree of ``repo_path`` for a handed-off agent.

    The worktree uses the sibling
    ``.worktrees/<project>/<project>_transfer_feature-<timestamp>`` layout and
    a ``transfer/<project>_feature-<timestamp>`` branch off the source
    checkout's current HEAD. Resolving Git's common directory keeps the
    project name and store stable even when ``repo_path`` is already a linked
    worktree.

    Args:
        repo_path: Root of the project git repository.
        now: Optional instant for deterministic naming in tests.
        runner: Injectable subprocess runner for tests.

    Returns:
        Absolute path of the new worktree, or ``None`` when git is missing or
        worktree creation fails (callers then fall back to ``repo_path``).
    """
    run = runner or _run
    # Microseconds prevent two rapid handoffs from colliding on one branch.
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S-%f")
    source = Path(repo_path).expanduser().resolve()
    live_repo = source
    common = run(
        [
            "git",
            "-C",
            str(source),
            "rev-parse",
            "--path-format=absolute",
            "--git-common-dir",
        ]
    )
    if common is not None and common.returncode == 0 and (common.stdout or "").strip():
        common_dir = Path(common.stdout.strip()).expanduser()
        if not common_dir.is_absolute():
            common_dir = source / common_dir
        common_dir = common_dir.resolve()
        if common_dir.name == ".git":
            live_repo = common_dir.parent
    project = live_repo.name
    branch = f"{HANDOFF_BRANCH_PREFIX}/{project}_feature-{stamp}"
    target_path = (
        live_repo.parent
        / HANDOFF_WORKTREE_DIR
        / project
        / f"{project}_{HANDOFF_WORKTREE_LABEL}-{stamp}"
    )
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        LOGGER.warning(
            "Unable to prepare transfer worktree group for %s: %s", source, error
        )
        return None
    target = str(target_path)
    result = run(
        ["git", "-C", str(source), "worktree", "add", "-b", branch, target]
    )
    if result is None or result.returncode != 0:
        LOGGER.warning("Transfer worktree creation failed for %s", source)
        return None
    LOGGER.info("Created transfer worktree %s on %s", target, branch)
    return target


def write_handoff_transcript_markdown(
    launch_cwd: str,
    transcript: str,
    *,
    now: datetime | None = None,
    writer: Callable[[Path, str], None] | None = None,
) -> str | None:
    """Persist a captured chat transcript under ``launch_cwd/tmp/``.

    Args:
        launch_cwd: Directory where the receiving agent launches (worktree or
            project repo root).
        transcript: Full captured chat text from the source ACC session.
        now: Optional instant for deterministic naming in tests.
        writer: Injectable ``(path, content) -> None`` callback for tests.

    Returns:
        Absolute path of the written markdown file, or ``None`` when the write
        fails (callers abandon the handoff, same as a missing transcript).
    """
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    tmp_dir = Path(launch_cwd) / HANDOFF_TRANSCRIPT_SUBDIR
    path = tmp_dir / f"{HANDOFF_TRANSCRIPT_FILENAME_PREFIX}-{stamp}.md"
    content = f"# Chat handoff transcript\n\n{transcript}\n"
    try:
        if writer is not None:
            writer(path, content)
        else:
            tmp_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    except OSError:
        return None
    return str(path.resolve())


def build_handoff_prompt(
    note_text: str,
    transcript_path: str,
    *,
    extra_context: str = "",
    night_mode: bool = False,
) -> str:
    """Compose the compact prompt handed to the receiving agent.

    Parameters: note_text - task text; transcript_path - path to saved chat transcript; extra_context - optional transfer guidance; night_mode - append the overnight no-questions suffix at the end.
    Returns: composed handoff prompt text without inlining the transcript body.
    """
    print(
        f"note_text_len={len(note_text)} transcript_path={transcript_path} "
        f"extra_context_len={len(extra_context)} night_mode={night_mode}"
    )
    prompt = (
        f"{HANDOFF_PROMPT_HEADER}\n\n"
        f"{GOAL_READ_INSTRUCTION}\n\n"
        f"{HANDOFF_DECISION_INSTRUCTION}\n\n"
        f"{HANDOFF_END_STATE_INSTRUCTION}\n\n"
        f"{HANDOFF_CLOSE_SOURCE_INSTRUCTION}\n\n"
        f"Chat transcript file: {transcript_path}\n\n"
        f"Original task note: {note_text}"
    )
    if extra_context.strip():
        prompt += f"\n\n{HANDOFF_EXTRA_CONTEXT_HEADER}\n{extra_context.strip()}"
    if night_mode:
        prompt = append_night_mode_suffix(prompt)
    print(f"prompt_len={len(prompt)}")
    return prompt


# Header inserted between the original note text and the extra context the
# user typed into the notes-browse retry popup (Ctrl+R on an in-progress
# note). It tells the fresh agent the task was attempted before so it treats
# the appended lines as corrective guidance rather than part of the task.
RETRY_CONTEXT_HEADER = (
    "This task was attempted before and is being retried. "
    "Additional context from the user for this retry:"
)


def build_retry_prompt(note_text: str, extra_context: str) -> str:
    """Compose the prompt for re-sending an in-progress note to a fresh agent.

    Args:
        note_text: The in-progress note's original task text.
        extra_context: Free text the user typed into the retry popup; blank or
            whitespace-only input means "retry unchanged".

    Returns:
        The original note text, optionally followed by
        :data:`RETRY_CONTEXT_HEADER` and the user's extra context. Night-mode
        and worktree suffixes are appended later by the launch path, exactly
        as for a first launch.
    """
    extra = extra_context.strip()
    if not extra:
        return note_text
    return f"{note_text}\n\n{RETRY_CONTEXT_HEADER}\n{extra}"
