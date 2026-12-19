"""Documented reference for every environment variable phrase automation reads.

The data here backs ``pa env``. It is the single place that describes the
environment surface, so the CLI text, the docs, and the drift guard in
``tests/test_env_reference.py`` all agree.

Public surface:

  - :data:`ENVIRONMENT_SECTIONS` — ordered ``(section title, {name: description})``
    groups covering the whole environment surface.
  - :data:`ENVIRONMENT_VARIABLES` — flat ``{name: description}`` view of the same
    data, for lookups that do not care about grouping.
  - :func:`render_environment_reference` — text report, optionally narrowed to
    names matching a case-insensitive substring filter.
  - :func:`environment_reference_payload` — the same content as JSON-ready data
    for scripts and launcher subprocesses.

A variable belongs here when phrase automation reads it (``os.environ``) or sets
it for a child process (terminal launches, tmux session environment). Names
owned by phrase automation (``PHRASE_AUTOMATION_*``) are enforced by the drift
guard: adding a new one without documenting it fails the test suite.
"""

from __future__ import annotations

# Variables that select where phrase automation keeps state and configuration.
_PATHS_AND_STATE: dict[str, str] = {
    "PHRASE_AUTOMATION_PROJECT_DIR": (
        "repository checkout the running process treats as its project root "
        "(debug log directory, notes/command files; default: current directory)"
    ),
    "PHRASE_AUTOMATION_CONFIG_DIR": (
        "configuration directory holding key-logging.conf and friends "
        "(default: $XDG_CONFIG_HOME/phrase-automation, i.e. ~/.config/phrase-automation)"
    ),
    "PHRASE_AUTOMATION_STATE_DIR": (
        "state/cache root for the OpenRouter response cache "
        "(default: the repository's .cache directory)"
    ),
    "PHRASE_AUTOMATION_COMPONENTS_FILE": (
        "installer-managed feature-flag document listing enabled components "
        "(default: the packaged enabled_features path)"
    ),
    "PHRASE_AUTOMATION_NOTES_FILE": (
        "notes JSON document used by the compose editor and the notes CLI "
        "(default: notes.json in the project root)"
    ),
    "PHRASE_AUTOMATION_NOTES_HISTORY_FILE": (
        "plain-text log of already-used notes (default: used_notes.txt in the project root)"
    ),
    "PHRASE_AUTOMATION_NOTES_SESSION_FILE": (
        "per-session working copy of the notes document; set by the launcher so a "
        "session edits its own snapshot instead of the shared store"
    ),
    "PHRASE_AUTOMATION_NOTES_GIT_CONFIG": (
        "notes-git.conf path controlling notes commit/auto-pull/auto-push behavior "
        "(default: ~/.config/phrase-automation/notes-git.conf; see `pa ap`)"
    ),
    "PHRASE_AUTOMATION_SAVED_COMMANDS_FILE": (
        "saved-command store for the command palette "
        "(default: saved_commands.json in the project root)"
    ),
    "PHRASE_AUTOMATION_COMMAND_USAGE_FILE": (
        "usage counters that order the command list "
        "(default: command_usage.json in the project root)"
    ),
    "PHRASE_AUTOMATION_MODEL_CATALOG": (
        "model catalog JSON backing the model picker (default: the packaged catalog)"
    ),
    "PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR": (
        "directory scanned for dispatch skills offered when launching an agent "
        "(default: the packaged dispatch-skills directory)"
    ),
    "PHRASE_AUTOMATION_DEADLINE_CONFIG": (
        "deadline-notification config path; unset uses the built-in defaults"
    ),
    "PHRASE_AUTOMATION_AUTOSHUTDOWN_CONFIG": (
        "auto-shutdown config path "
        "(default: ~/.config/phrase-automation/auto-shutdown.json)"
    ),
}

# Variables that change interceptor, editor, and overlay behavior at runtime.
_BEHAVIOR: dict[str, str] = {
    "PHRASE_AUTOMATION_DEBUG": (
        "set to 1 to enable debug logging to .log/phrase_automation.log and the console"
    ),
    "PHRASE_AUTOMATION_KEYSTROKE_LOGGING": (
        "developer override for sensitive key-event logging (1/true/yes/on); "
        "unset falls back to the installer-managed key-logging.conf and fails closed"
    ),
    "PHRASE_AUTOMATION_PRIMARY_MONITOR": (
        "monitor number (1-6) treated as the main monitor when a project has no "
        "monitor of its own; unset auto-detects the desktop's primary monitor"
    ),
    "PHRASE_AUTOMATION_REVIEW_MONITOR": (
        "code-review overlay monitor: 'vertical' (default) uses the tallest portrait "
        "display when available and otherwise primary. Set 'primary' to force primary. "
        "Choose at install time or in ~/.config/phrase-automation/env. An explicit "
        "process variable overrides the saved value."
    ),
    "PHRASE_AUTOMATION_LIST_ROWS": (
        "number of visible rows in the notes/command list (minimum 1; default: auto-sized)"
    ),
    "PHRASE_AUTOMATION_COMPLETION_MAX_CHARS": (
        "character budget for a single completion hint line (minimum 40)"
    ),
    "PHRASE_AUTOMATION_CLIPBOARD": (
        "clipboard contents injected instead of reading the real clipboard "
        "(test and headless override)"
    ),
    "PHRASE_AUTOMATION_DISABLE_OVERLAY": (
        "set to disable the GTK overlay window (headless, tests, or bare X sessions)"
    ),
    "PHRASE_AUTOMATION_OVERLAY_DEBUG": (
        "set to 1 before runner startup to log overlay subprocess diagnostics "
        "to a private file bounded at 5 MiB"
    ),
    "PHRASE_AUTOMATION_OVERLAY_PYTHON": (
        "interpreter used to run the overlay subprocess "
        "(default: /usr/bin/python3, then python3 from PATH)"
    ),
}

# Variables exported into launched terminals/agents and read back when phrase
# automation inspects a running process's launch environment.
_LAUNCH_ENVIRONMENT: dict[str, str] = {
    "PHRASE_AUTOMATION_WORKSPACE": (
        "workspace number a launched terminal is placed on (1-10)"
    ),
    "PHRASE_AUTOMATION_MONITOR": (
        "monitor index a launched terminal is placed on"
    ),
    "PHRASE_AUTOMATION_TILE": (
        "tile mode applied to a launched terminal window"
    ),
    "PHRASE_AUTOMATION_WINDOW_TITLE": (
        "window title stamped on a launched terminal so it can be found again"
    ),
    "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": (
        "stable id of the in-progress note a launched agent belongs to; read back "
        "from the agent's launch environment to link notes to running sessions"
    ),
    "PHRASE_AUTOMATION_ACTIVE_WORKTREE": (
        "worktree path recorded in the tmux session environment and reused as the "
        "launch directory for terminal-launched prompts"
    ),
    "CODEX_AGENT_FEATURE_KEY": (
        "shared feature key read from an agent's launch environment to group its "
        "session with the tracked feature (set by the agent command center)"
    ),
}

# tmux runner/supervisor knobs consumed by the shipped shell wrappers.
_TMUX_SERVICE: dict[str, str] = {
    "PHRASE_AUTOMATION_TMUX_SESSION": (
        "tmux session hosting the interceptor (default phrase_automation)"
    ),
    "PHRASE_AUTOMATION_TMUX_APP_WINDOW": (
        "tmux window running the interceptor process (default app)"
    ),
    "PHRASE_AUTOMATION_TMUX_SHELL_WINDOW": (
        "tmux window kept as a free shell (default shell)"
    ),
    "PHRASE_AUTOMATION_TMUX_CHECK_SECONDS": (
        "supervisor poll interval in seconds (default 5)"
    ),
    "PHRASE_AUTOMATION_RESTART_SECONDS": (
        "delay before the runner restarts a crashed interceptor (default 15)"
    ),
    "PHRASE_AUTOMATION_INPUT_SETTLE_SECONDS": (
        "delay letting input devices settle before the interceptor starts (default 10)"
    ),
}

# Installer-only variables for unattended runs of install.sh.
_INSTALLER: dict[str, str] = {
    "PHRASE_AUTOMATION_NOTES_MODE": (
        "notes storage mode chosen non-interactively: git or local (default git)"
    ),
    "PHRASE_AUTOMATION_NOTES_REPO": (
        "remote notes repository used when the notes mode is git"
    ),
    "PHRASE_AUTOMATION_CONFIRM_KEY_LOGGING": (
        "set to 1 to accept the keystroke-logging component in an unattended install"
    ),
    "PHRASE_AUTOMATION_NOTIFICATION_RGB": (
        "notification color passed to the installer as --rgb"
    ),
    "PHRASE_AUTOMATION_NOTIFICATION_CORNER": (
        "notification corner passed to the installer as --corner"
    ),
}

# OpenRouter credentials and per-feature model selection.
_OPENROUTER: dict[str, str] = {
    "OPENROUTER_CODEX_MODEL": "F1 code search model override (defaults to the ACC OpenRouter profile)",
    "OPENROUTER_API_KEY": "OpenRouter API key used for every model-backed feature",
    "OPENROUTER_ENV_FILE": (
        "explicit env file searched for the API key before the default locations"
    ),
    "OPENROUTER_API_COMMAND_MODEL": (
        "model for the generic API command (default qwen/qwen3.7-flash)"
    ),
    "OPENROUTER_API_COMMAND_TIMEOUT": "request timeout in seconds (default 20.0)",
    "OPENROUTER_API_COMMAND_CACHE_TTL": (
        "response cache lifetime in seconds (default 21600, i.e. 6 hours)"
    ),
    "OPENROUTER_BRAIN_DUMP_MODEL": "model for brain-dump note expansion",
    "OPENROUTER_DATE_PHRASE_MODEL": (
        "model that parses typed date phrases in the notes date editor"
    ),
    "OPENROUTER_GOAL_REFINEMENT_MODEL": "model for goal refinement",
    "OPENROUTER_PROJECT_EXPORT_MODEL": "model for project export summaries",
    "OPENROUTER_PROJECT_PROMPT_MODEL": "model for generated project system prompts",
    "OPENROUTER_TASK_SPLIT_MODEL": (
        "model for splitting a compound task into independent child tasks"
    ),
}

# Trello credentials and tuning for the board/card integration.
_TRELLO: dict[str, str] = {
    "TRELLO_API_KEY": "public Trello Power-Up API key (see docs/trello-setup.md)",
    "TRELLO_API_TOKEN": (
        "private Trello token paired with the API key; grants read/write over "
        "the whole account, so keep it in .env and never commit it"
    ),
    "TRELLO_API_TIMEOUT": "per-request timeout in seconds (default 15.0)",
}

# Variables owned by other tools that phrase automation reads for integration.
_EXTERNAL: dict[str, str] = {
    "ACC_DEFAULT_WORKSPACE": "fallback workspace for unassigned projects (1–10, default 6)",
    "ACC_PROJECTS_BACKEND": "path to the shared ACC project registry Python module",
    "AGENT_COMMAND_CENTER_DIR": "ACC checkout used for project and worktree helpers",
    "AGENT_COMMAND_CENTER_STATE_DIR": "fallback ACC state directory for Codex account snapshots",
    "MT_STACK_PROJECTS_DIR": "projects root used by stack review and automatic publishing",
    "CODEX_AGENT_TRACKER_STATE_DIR": (
        "agent command center state root read when pairing notes with tracked sessions"
    ),
    "AGENT_COMMAND_CENTER_LOG_DIR": (
        "agent command center log directory watched for attention events "
        "(checked after ATTS_LOG_DIR)"
    ),
    "ATTS_LOG_DIR": "attention-log directory watched for agent attention events",
    "KITTY_LISTEN_ON": "kitty remote-control socket used to drive the terminal",
    "KITTY_WINDOW_ID": "kitty window id of the current terminal",
    "KITTY_PID": "kitty process id read from a launched terminal's environment",
    "KITTY_TERMINAL_DESCRIPTION_CLI": (
        "override for the kitty CLI binary used to describe terminal windows"
    ),
    "TERM": "terminal type used to detect terminal capabilities",
    "DISPLAY": "X display used for key remapping and window placement",
    "WAYLAND_DISPLAY": "Wayland display detected when choosing an overlay backend",
    "XAUTHORITY": "X authority file passed to overlay and window tooling",
    "GDK_BACKEND": "GTK backend forced for the overlay subprocess",
    "XDG_CONFIG_HOME": "base config directory (default ~/.config)",
    "XDG_STATE_HOME": "base state directory (default ~/.local/state)",
    "XDG_DATA_HOME": "base data directory (default ~/.local/share)",
    "XDG_CACHE_HOME": "base cache directory (default ~/.cache)",
    "XDG_RUNTIME_DIR": "runtime directory used for document lock files",
    "XDG_PICTURES_DIR": "pictures directory used when saving note card images",
}

# Pytest exports this marker while running each test; the interceptor uses it
# to prevent tests from creating real uinput devices.
_TESTING: dict[str, str] = {
    "PYTEST_CURRENT_TEST": (
        "pytest-owned marker that makes the keyboard interceptor stub real uinput"
    ),
}

ENVIRONMENT_SECTIONS: tuple[tuple[str, dict[str, str]], ...] = (
    ("PATHS AND STATE", _PATHS_AND_STATE),
    ("RUNTIME BEHAVIOR", _BEHAVIOR),
    ("LAUNCH ENVIRONMENT (set on launched terminals/agents)", _LAUNCH_ENVIRONMENT),
    ("TMUX SERVICE", _TMUX_SERVICE),
    ("INSTALLER (install.sh)", _INSTALLER),
    ("OPENROUTER", _OPENROUTER),
    ("TRELLO", _TRELLO),
    ("TESTING", _TESTING),
    ("EXTERNAL TOOLS AND DESKTOP", _EXTERNAL),
)

ENVIRONMENT_VARIABLES: dict[str, str] = {
    name: description
    for _title, section in ENVIRONMENT_SECTIONS
    for name, description in section.items()
}


def _matching_names(section: dict[str, str], name_filter: str | None) -> list[str]:
    """Return the section's variable names kept by a substring filter.

    Args:
        section: Mapping of variable name to description.
        name_filter: Case-insensitive substring; ``None`` keeps everything.
    """
    if not name_filter:
        return list(section)
    needle = name_filter.strip().lower()
    return [name for name in section if needle in name.lower()]


def render_environment_reference(name_filter: str | None = None) -> str:
    """Render the grouped environment reference as plain text.

    Args:
        name_filter: Optional case-insensitive substring; only variables whose
            name contains it are listed.

    Returns:
        The report text. When a filter matches nothing, the text explains that
        instead of printing an empty document.
    """
    lines: list[str] = ["PHRASE AUTOMATION ENVIRONMENT VARIABLES", ""]
    total = 0
    for title, section in ENVIRONMENT_SECTIONS:
        names = _matching_names(section, name_filter)
        if not names:
            continue
        total += len(names)
        lines.append(title)
        for name in names:
            lines.append(f"  {name}")
            lines.append(f"      {section[name]}")
        lines.append("")
    if total == 0:
        return (
            f"No environment variable matches {name_filter!r}. "
            f"Run `pa env` to list all {len(ENVIRONMENT_VARIABLES)}.\n"
        )
    return "\n".join(lines)


def environment_reference_payload(name_filter: str | None = None) -> dict[str, object]:
    """Return the environment reference as JSON-ready data.

    Args:
        name_filter: Optional case-insensitive substring applied to names.

    Returns:
        ``{"count": int, "sections": [{"title": str, "variables": [...]}, ...]}``
        where each variable is ``{"name": str, "description": str}``.
    """
    sections: list[dict[str, object]] = []
    count = 0
    for title, section in ENVIRONMENT_SECTIONS:
        names = _matching_names(section, name_filter)
        if not names:
            continue
        count += len(names)
        sections.append(
            {
                "title": title,
                "variables": [
                    {"name": name, "description": section[name]} for name in names
                ],
            }
        )
    return {"count": count, "sections": sections}
