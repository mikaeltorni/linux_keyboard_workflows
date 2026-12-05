"""Agent dispatch prompt building and terminal launch for notes mode.

Owns the prompt templates used when a note is dispatched to an agent
(WIP worktree prompt, worktree agent prompt, generic dispatch prompt), the
dispatch-skill prefixing rules, the environment scrubbing needed so a nested
tmux/agent launch does not inherit the parent session, and the default
launcher that opens the agent in a new terminal window.

Extracted from ``notes_mode`` — every public name here is re-exported there.
"""

from __future__ import annotations

import logging
import os
import subprocess
from collections.abc import Sequence

from ..notes.dispatch_skills import skill_invocation
from ..notes.primary_monitor import default_placement_monitor
from ..notes.acc_projects import effective_workspace
from ..notes.workspace_runtime import (
    AGENT_OWNERSHIP_ENV_KEYS,
    PHRASE_AUTOMATION_MONITOR_ENV,
    PHRASE_AUTOMATION_TILE_ENV,
    PHRASE_AUTOMATION_WORKSPACE_ENV,
    launch_terminal_window,
)
from .notes_repo_discovery import _git_lines

logger = logging.getLogger(__name__)


# Session restore has a stronger window identity than a launcher PID: once the
# new attach appears in tmux, notes mode can resolve its actual Kitty platform
# window.  This internal flag tells the generic launcher not to start the
# asynchronous PID-based placement path in that case.  It is consumed here and
# never forwarded to the child process.
SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV = (
    "_NOTES_SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT"
)
# Phrase Automation owns only per-note Codex account overrides. Scrub any
# process-level selector at the terminal boundary, then allow an explicit note
# launch env to add it back.
ACC_CODEX_INSTANCE_ENV = "ACC_CODEX_INSTANCE"


AGENT_STARTUP_INSTRUCTIONS = (
    "Session startup: Read the launch repository's AGENTS.md and CLAUDE.md first. "
    "If this task requires edits and the selected worktree policy applies, "
    "immediately create or verify the task checkout before detailed planning. "
    "Continue an explicitly assigned existing worktree; do not create another. "
    "Verify its registered physical path and branch, then investigate and plan "
    "inside that checkout. Keep the absolute ACC_WORKFLOW_FILE supplied by the "
    "launcher in the launch project and update that plan from the start. "
    "For a read-only task or an explicit live-checkout instruction, follow "
    "the applicable exception without creating a worktree."
)


def _agent_startup_prompt(note: str) -> str:
    """Append explicit startup ordering without changing task or skill prefixes.

    Parameters: note - task prompt and optional dispatch skill invocations.
    Returns: one prompt with the shared startup instructions appended.
    """
    print(f"note={note}")
    result = f"{note}\n\n{AGENT_STARTUP_INSTRUCTIONS}"
    print(result)
    return result


WIP_WORKTREE_PROMPT_TEMPLATE = (
    "\n\nA work-in-progress attempt at this task already exists in the git "
    "worktree at {path}{branch}. Be sure to check that work-in-progress "
    "branch first and continue from it instead of starting over. Verify its "
    "registered physical path and branch before detailed planning; do not create another worktree."
)


def _wip_worktree_prompt(path: str) -> str:
    """Render the WIP-worktree prompt suffix for an assigned worktree path."""
    lines = _git_lines(["-C", path, "branch", "--show-current"])
    current = lines[0].strip() if lines else ""
    branch = f" (branch {current})" if current else ""
    return WIP_WORKTREE_PROMPT_TEMPLATE.format(path=path, branch=branch)


WORKTREE_AGENT_PROMPT_TEMPLATE = (
    "Follow the selected programming policies already supplied in this session. "
    "You are continuing work inside the existing git worktree at "
    "{path}{branch}. Do every edit in that worktree — do not create another "
    "worktree and do not edit the project's main checkout. Read the "
    "uncommitted changes there ('git status', 'git diff') first, then "
    "verify its registered physical path and branch before detailed planning, "
    "then continue that work in progress instead of starting over."
)


def _worktree_agent_prompt(path: str) -> str:
    """Render the launch prompt for a new agent instance in ``path``.

    Args:
        path: Absolute worktree checkout the instance must work inside.

    Returns:
        The prompt text: skill instruction plus the worktree context, with the
        checked-out branch named when git can resolve it.
    """
    lines = _git_lines(["-C", path, "branch", "--show-current"])
    current = lines[0].strip() if lines else ""
    branch = f" (branch {current})" if current else ""
    return WORKTREE_AGENT_PROMPT_TEMPLATE.format(path=path, branch=branch)


def _prepend_dispatch_skills(
    body: str, skill_names: Sequence[str], cli: str
) -> str:
    """Lead a prompt with the per-harness invocations of dispatch skills.

    Every launch path that carries dispatch skills routes through here so the
    rendering stays identical: Claude-family CLIs get ``/skill-name`` slash
    commands, the codex family gets its ``$skill-name`` form, and harnesses
    without a command surface get a plain "use the skill" instruction (see
    :func:`skill_invocation`).

    Args:
        body: The task text the agent should work on. May be empty, in which
            case the invocations alone are returned.
        skill_names: Skill folder names in the order the user picked them.
        cli: Harness/CLI name the prompt is being rendered for.

    Returns:
        The prompt text with one invocation per line ahead of ``body``, or
        ``body`` unchanged when no skills were picked.
    """
    if not skill_names:
        return body
    invocations = "\n".join(skill_invocation(name, cli) for name in skill_names)
    if not body:
        return invocations
    return f"{invocations}\n\n{body}"


DISPATCH_PROMPT_TEMPLATE = (
    "Run the skill(s) invoked above against this project ({project}) in the "
    "repository checked out at {path}. There is no separate task note: the "
    "skill instructions are the task."
)


def _dispatch_prompt_body(project: str, path: str, context: str) -> str:
    """Render the task body of a note-less dispatch run.

    Args:
        project: Human-readable project label the run targets.
        path: Repository checkout the agent is launched in.
        context: Free-text extra context the user typed, or ``""``.

    Returns:
        The project/repository framing, with the user's extra context appended
        as its own paragraph when present.
    """
    body = DISPATCH_PROMPT_TEMPLATE.format(project=project, path=path)
    extra = context.strip()
    if extra:
        body = f"{body}\n\n{extra}"
    return body


_TMUX_NESTED_ENV_KEYS = ("TMUX", "TMUX_PANE")
# ACC uses either marker to distinguish a command typed in an agent's surviving
# shell from a direct Notes-menu launch. A persistent Phrase Automation process
# can inherit both when its tmux session is recreated from such a shell; passing
# them onward makes ACC discard the stable note link and mint a duplicate note.


def _agent_launch_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Remove parent session identity before merging explicit task launch choices.

    Parameters: extra_env - optional explicit note, placement and account metadata.
    Returns: a fresh environment without inherited tmux, account or agent lifecycle identity.
    """
    print(f"extra_env={object.__repr__(extra_env)}")
    env = os.environ.copy()
    env.pop(ACC_CODEX_INSTANCE_ENV, None)
    for key in AGENT_OWNERSHIP_ENV_KEYS:
        env.pop(key, None)
    if extra_env:
        env.update(extra_env)
    for key in _TMUX_NESTED_ENV_KEYS:
        env.pop(key, None)
    print(object.__repr__(env))
    return env


def _default_agent_launcher(
    argv: list[str],
    cwd: str,
    logger=None,
    extra_env: dict[str, str] | None = None,
    on_launch_failed=None,
    thread_runner=None,
) -> bool:
    """Open an agent terminal using explicit or inherited workspace placement.

    Parameters: argv - agent arguments; cwd - repository directory; logger - diagnostics; extra_env - child environment; on_launch_failed - launch failure callback; thread_runner - optional startup watchdog runner.
    Returns: whether a terminal process was spawned.
    """
    print(f"argv={argv} cwd={cwd} logger={logger} extra_env={ {key: '<redacted>' if any(marker in key.upper() for marker in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')) else value for key, value in (extra_env or {}).items()} } on_launch_failed={on_launch_failed} thread_runner={thread_runner}")
    env = _agent_launch_env(extra_env)
    defer_terminal_placement = (
        env.pop(SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV, None) == "1"
    )
    workspace = None
    monitor = None
    tile = (env.get(PHRASE_AUTOMATION_TILE_ENV) or "").strip() or None
    raw_workspace = env.get(PHRASE_AUTOMATION_WORKSPACE_ENV)
    if raw_workspace:
        try:
            workspace = int(raw_workspace)
        except ValueError:
            workspace = None
    raw_monitor = env.get(PHRASE_AUTOMATION_MONITOR_ENV)
    if raw_monitor:
        try:
            monitor = int(raw_monitor)
        except ValueError:
            monitor = None
    workspace = effective_workspace(workspace)
    if not defer_terminal_placement:
        # A project without its own monitor still opens on the desktop's main
        # monitor. Left unset, the window manager drops the new terminal onto
        # whichever monitor holds the focused window, so starting agents while
        # something else was focused on a side screen threw every terminal
        # there. Deferred launches are placed later by the session-attach
        # worker and are deliberately left alone here.
        monitor = default_placement_monitor(monitor, logger=logger)
    # The OS window title is intentionally left unset here so Agent Command
    # Center can publish the AI-generated task description, project, and branch
    # to the window list. Workspace placement keys on the launched process id,
    # not a static ``--title`` that would freeze the dynamic description.
    result = launch_terminal_window(
        argv,
        cwd,
        workspace=None if defer_terminal_placement else workspace,
        monitor=None if defer_terminal_placement else monitor,
        tile=None if defer_terminal_placement else tile,
        extra_env=env,
        logger=logger,
        popen=subprocess.Popen,
        on_launch_failed=on_launch_failed,
        thread_runner=thread_runner,
    )
    print(result)
    return result
