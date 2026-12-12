"""Worktree-transfer continue flow: prompts, tokens, launch rules, ACC argv.

Backs Shift+Enter transfer mode in the notes browse list and the standalone
Agent Command Center ``transfer`` command that the notes UI invokes.

Pure helpers here are side-effect free so unit tests drive the shipped
functions without live notes data, tmux, or OpenRouter. Subprocess I/O
(transcript capture, compaction, ACC launch) lives behind injectable callables
and must run off the grabbed evdev hotkey thread (see AGENTS.md
"Input / evdev safety").

Components:
    build_transfer_prompt — worktree path + free-text or read-history wording
    transfer_launch_allowed — fail-closed when compact needed but unavailable
    estimate_transfer_tokens / context_fill_fraction / context_fill_bar
    COMPACT_* prompts for OpenRouter transcript compaction
    build_acc_transfer_argv — notes → ACC CLI parameter list
    prefer_transferred_phase — TRANSFERRED wins over DONE/DRAFT/STOPPED
    completion_collection_for_note — archive vs done list after mark-done
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..debug_logger import DebugLogger
from .chat_handoff import (
    GOAL_READ_INSTRUCTION,
    HANDOFF_TRANSCRIPT_FILENAME_PREFIX,
    HANDOFF_TRANSCRIPT_SUBDIR,
    capture_chat_transcript,
    write_handoff_transcript_markdown,
)
from .copy_notifier import estimate_export_tokens

logger = DebugLogger(enabled=True, log_path=None)

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

TRANSFER_WORKTREE_INSTRUCTION_TEMPLATE = (
    "You MUST continue this task inside the existing git worktree at {path}. "
    "Do not create a new worktree and do not switch to the main checkout; "
    "inspect the branch already checked out there and keep working in that "
    "directory."
)

TRANSFER_READ_HISTORY_INSTRUCTION = (
    "No extra free-text instructions were provided. Read the captured chat "
    "history (see the transcript file path below when present) and continue "
    "the work from where it left off."
)

TRANSFER_USER_INSTRUCTION_HEADER = (
    "Additional instructions from the user for this continue:"
)

TRANSFER_TRANSCRIPT_LINE_TEMPLATE = "Chat transcript file: {path}"

TRANSFER_COMPACT_TRANSCRIPT_LINE_TEMPLATE = (
    "Compacted chat-history instructions file: {path}"
)

# OpenRouter compaction prompts (same DEFAULT_MODEL path as project_export).
COMPACT_SYSTEM_PROMPT = """
You compress a coding-agent chat transcript into short, actionable instructions
for a *new* model context window that will continue the same task in an
existing git worktree.

Rules:
- Preserve the task goal, decisions already made, files touched, remaining
  work, blockers, and any explicit user constraints.
- Drop greetings, tool noise, repeated file dumps, and dead ends that were
  superseded.
- Do not invent progress that the transcript does not support.
- Return only Markdown instructions the receiving agent can follow; no code
  fences around the whole document, no hidden reasoning, no preamble.
""".strip()

COMPACT_USER_PROMPT_TEMPLATE = (
    "Compress the following agent chat transcript into instructions for a "
    "new context window that will continue the work:\n\n{transcript}"
)

COMPACT_MAX_TOKENS = 8_192
COMPACT_TEMPERATURE = 0.0

# Rough default context windows when a model catalog entry is unknown.
DEFAULT_MODEL_CONTEXT_WINDOW = 200_000
KNOWN_MODEL_CONTEXT_WINDOWS: Mapping[str, int] = {
    "gpt-5.5": 400_000,
    "gpt-5.4": 400_000,
    "gpt-5.4-mini": 400_000,
    "gpt-6-astra": 400_000,
    "gpt-6.2-sol": 500_000,
    "gpt-6.2-astra": 272_000,
    "gpt-6.3-astra": 272_000,
    "gpt-6.1-sol": 272_000,
    # Existing notes may retain the previous model id until explicitly edited.
    "gpt-6-sol": 272_000,
    "gpt-6-luna": 272_000,
    "opus": 1_000_000,
    "opus-5": 1_000_000,
    "sonnet": 1_000_000,
    "sonnet-5": 1_000_000,
    "fable-5": 1_000_000,
    "grok-4.7": 500_000,
    "grok-4.6": 256_000,
    "grok-4.5": 256_000,
    "grok-4": 256_000,
    "qwen/qwen3.7-flash": 262_144,
}

# Context-fill bar width matches project completion % bars in notes_display.
CONTEXT_FILL_BAR_WIDTH = 11

# ACC dispatcher command name (top-level subcommand).
ACC_TRANSFER_COMMAND = "transfer"
ACC_BINARY_CANDIDATES = ("agent-command-center", "codex-agent-tracker")


# ---------------------------------------------------------------------------
# Pure prompt / launch rules
# ---------------------------------------------------------------------------


def build_transfer_prompt(
    *,
    worktree_path: str,
    user_prompt: str = "",
    transcript_path: str | None = None,
    compact: bool = False,
    note_text: str = "",
) -> str:
    """Compose the prompt handed to the receiving agent in a chosen worktree.

    Args:
        worktree_path: Absolute path of the existing worktree to continue in.
        user_prompt: Free-text the user typed in transfer mode (may be empty).
        transcript_path: Optional markdown file under the launch cwd holding
            the source session transcript (full or compacted).
        compact: When True and ``transcript_path`` is set, label the file as
            compacted instructions rather than a raw chat dump.
        note_text: Original note/task text, included when non-empty.

    Returns:
        A single prompt string: worktree instruction, user free-text or
        read-history fallback, optional transcript path line, and optional
        original task note.
    """
    path = str(worktree_path).strip()
    parts: list[str] = [
        TRANSFER_WORKTREE_INSTRUCTION_TEMPLATE.format(path=path),
        GOAL_READ_INSTRUCTION,
    ]
    free = (user_prompt or "").strip()
    if free:
        parts.append(f"{TRANSFER_USER_INSTRUCTION_HEADER}\n{free}")
    else:
        parts.append(TRANSFER_READ_HISTORY_INSTRUCTION)
    if transcript_path:
        template = (
            TRANSFER_COMPACT_TRANSCRIPT_LINE_TEMPLATE
            if compact
            else TRANSFER_TRANSCRIPT_LINE_TEMPLATE
        )
        parts.append(template.format(path=transcript_path))
    note = (note_text or "").strip()
    if note:
        parts.append(f"Original task note: {note}")
    return "\n\n".join(parts)


def transfer_launch_allowed(
    *,
    user_prompt: str,
    compact: bool,
    transcript_available: bool,
    compact_text: str | None = None,
) -> tuple[bool, str]:
    """Return whether a transfer launch may proceed and a refusal reason.

    Launch rules:
    - Non-empty free-text always allows launch (transcript optional).
    - Empty free-text with a usable full transcript (compact off) allows launch
      with read-history instructions.
    - Empty free-text with compact on requires a non-empty compact body;
      otherwise fail closed.
    - Empty free-text with no transcript at all fails.

    Args:
        user_prompt: Free-text from the transfer overlay.
        compact: Whether compact mode is selected.
        transcript_available: Whether a source transcript was captured.
        compact_text: Compaction result body when compact mode ran; ``None``
            when compaction was not attempted or failed.

    Returns:
        ``(True, "")`` when launch is allowed, else ``(False, reason)``.
    """
    free = (user_prompt or "").strip()
    if free:
        return True, ""
    if compact:
        if compact_text and compact_text.strip():
            return True, ""
        return False, "compact_unavailable_without_prompt"
    if transcript_available:
        return True, ""
    return False, "empty_prompt_without_transcript"


def estimate_transfer_tokens(text: str | None) -> int:
    """Return a ~4 chars/token estimate for transfer body size.

    Args:
        text: Prompt and/or transcript body to size.

    Returns:
        Estimated token count (0 when empty).
    """
    return estimate_export_tokens(len(text or ""))


def model_context_window(model_id: str | None) -> int:
    """Return a known context-window size for ``model_id``, or the default.

    Args:
        model_id: Upstream model id or short catalog flag (case-insensitive
            substring match against :data:`KNOWN_MODEL_CONTEXT_WINDOWS`).

    Returns:
        Context window in tokens.
    """
    key = (model_id or "").strip().lower()
    if not key:
        return DEFAULT_MODEL_CONTEXT_WINDOW
    if key in KNOWN_MODEL_CONTEXT_WINDOWS:
        return KNOWN_MODEL_CONTEXT_WINDOWS[key]
    for name, size in KNOWN_MODEL_CONTEXT_WINDOWS.items():
        if name in key or key in name:
            return size
    if "1m" in key or "[1m]" in key:
        return 1_000_000
    return DEFAULT_MODEL_CONTEXT_WINDOW


def context_fill_fraction(tokens: int, window: int) -> float:
    """Return fill ratio in ``[0.0, 1.0]`` for token count vs model window.

    Args:
        tokens: Estimated prompt/transcript tokens.
        window: Model context window in tokens.

    Returns:
        Clamped fraction; 0.0 when window is non-positive.
    """
    if window <= 0:
        return 0.0
    return max(0.0, min(1.0, float(tokens) / float(window)))


def context_fill_percent(tokens: int, window: int) -> int:
    """Return fill as an integer percent ``0..100`` for progress bars.

    Args:
        tokens: Estimated tokens.
        window: Model context window.

    Returns:
        Rounded percentage clamped to 0..100.
    """
    return int(round(context_fill_fraction(tokens, window) * 100))


def context_fill_bar(
    tokens: int,
    window: int,
    *,
    width: int = CONTEXT_FILL_BAR_WIDTH,
) -> str:
    """Render a project-completion-style fill bar for context usage.

    Args:
        tokens: Estimated tokens for the transfer body.
        window: Model context window.
        width: Bar width in characters.

    Returns:
        A compact run like ``█░░░░░░░░░░ 33% 1.2k/200k``.
    """
    percent = context_fill_percent(tokens, window)
    filled = int(round((percent / 100.0) * width)) if width > 0 else 0
    filled = max(0, min(width, filled))
    bar = "█" * filled + "░" * (width - filled)
    return f"{bar} {percent}% {_format_token_count(tokens)}/{_format_token_count(window)}"


def _format_token_count(n: int) -> str:
    """Format a token count for the context-fill label."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".rstrip("0").rstrip(".")
    if n >= 1000:
        return f"{n / 1000:.1f}k".rstrip("0").rstrip(".")
    return str(max(0, int(n)))


def prefer_transferred_phase(current_phase: str, *, transferred: bool) -> str:
    """Return the display phase, preferring TRANSFERRED over idle labels.

    When a source chat was successfully transferred, its badge shows
    ``TRANSFERRED`` instead of ``DONE``, ``DRAFT``, or ``STOPPED``. Live
    ``RUNNING`` / ``ATTN`` / ``INTERRUPTED`` still win so an unexpected
    live pane remains visible.

    Args:
        current_phase: Phase string from the monitor (e.g. ``DONE``).
        transferred: Whether the note was marked transferred.

    Returns:
        Phase label to render.
    """
    phase = (current_phase or "").strip().upper() or "DONE"
    if not transferred:
        return phase
    if phase in {"RUNNING", "ATTN", "INTERRUPTED"}:
        return phase
    return "TRANSFERRED"


def completion_collection_for_note(*, transferred: bool) -> str:
    """Return the notes collection that should receive a completed note.

    Transferred notes go to the archive (``used_notes``), not the done list
    (``done_notes``).

    Args:
        transferred: Whether the note was transferred via this flow.

    Returns:
        ``"used_notes"`` or ``"done_notes"``.
    """
    return "used_notes" if transferred else "done_notes"


# ---------------------------------------------------------------------------
# ACC CLI argv builder (notes → ACC)
# ---------------------------------------------------------------------------


def build_acc_transfer_argv(
    *,
    worktree: str,
    prompt: str = "",
    session_id: str | None = None,
    compact: bool = False,
    harness: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    note_id: str | None = None,
    notes_file: str | None = None,
    note_text: str = "",
    dry_run: bool = False,
    source_session: str | None = None,
    copy_only: bool = False,
    binary: str = "agent-command-center",
) -> list[str]:
    """Build the ACC standalone transfer command argv.

    Args:
        worktree: Existing worktree path to launch in.
        prompt: Optional free-text continue instructions.
        session_id: Optional source ACC tmux session to capture.
        compact: Request transcript compaction when a session is linked.
        harness: Launcher kind/executable (ca, cca, ga, …).
        model: Model flag or upstream id.
        effort: Reasoning effort flag when the harness supports it.
        note_id: Phrase-automation in-progress note id for linkage.
        notes_file: Notes document path for linkage env.
        note_text: Original task text embedded in the composed prompt.
        dry_run: When True, ACC prints the composed prompt and exits 0
            without launching (test/debug path).
        source_session: Registry id or tmux name; ACC resolves its worktree.
        copy_only: Export the handoff to clipboard without launching a receiver.
        binary: ACC dispatcher name or path.

    Returns:
        Argv list starting with ``binary``.
    """
    argv: list[str] = [binary, ACC_TRANSFER_COMMAND, "--worktree", str(worktree)]
    if prompt:
        argv.extend(["--prompt", prompt])
    if session_id:
        argv.extend(["--session-id", session_id])
    if source_session:
        argv.extend(["--source-session", source_session])
    if compact:
        argv.append("--compact")
    if harness:
        argv.extend(["--harness", harness])
    if model:
        argv.extend(["--model", model])
    if effort:
        argv.extend(["--effort", effort])
    if note_id:
        argv.extend(["--note-id", note_id])
    if notes_file:
        argv.extend(["--notes-file", notes_file])
    if note_text:
        argv.extend(["--note-text", note_text])
    if dry_run:
        argv.append("--dry-run")
    if copy_only:
        argv.append("--copy")
    return argv


def resolve_acc_binary(
    *,
    which: Callable[[str], str | None] | None = None,
) -> str | None:
    """Return the first available ACC dispatcher on PATH, or ``None``.

    Args:
        which: Injectable ``shutil.which`` for tests.

    Returns:
        Executable name/path or ``None`` when ACC is not installed.
    """
    finder = which or shutil.which
    for name in ACC_BINARY_CANDIDATES:
        found = finder(name)
        if found:
            return found
    return None


@dataclass(frozen=True)
class TransferInvokeResult:
    """Outcome of invoking the ACC transfer command from the notes app.

    Attributes:
        ok: Whether the command exited successfully.
        returncode: Process exit code (or -1 when the binary is missing).
        stdout: Captured standard output.
        stderr: Captured standard error.
        argv: Exact argv that was (or would have been) run.
        detail: Short machine-readable failure reason when not ok.
    """

    ok: bool
    returncode: int
    stdout: str
    stderr: str
    argv: list[str]
    detail: str = ""


def invoke_acc_transfer(
    argv: Sequence[str],
    *,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess] | None = None,
    cwd: str | None = None,
) -> TransferInvokeResult:
    """Run the ACC transfer command off the hotkey thread.

    Args:
        argv: Full argv from :func:`build_acc_transfer_argv`.
        runner: Injectable subprocess runner for tests.
        cwd: Optional working directory for the subprocess.

    Returns:
        :class:`TransferInvokeResult` with captured output.
    """
    command = list(argv)
    if not command:
        logger.warn("worktree_transfer.py:invoke_empty_argv")
        return TransferInvokeResult(
            ok=False,
            returncode=-1,
            stdout="",
            stderr="",
            argv=command,
            detail="empty_argv",
        )
    logger.info(
        "worktree_transfer.py:invoke_acc_transfer",
        argv0=command[0],
        argc=len(command),
        cwd=cwd or "",
    )

    def _default_runner(args: Sequence[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            list(args),
            check=False,
            capture_output=True,
            text=True,
            cwd=cwd,
        )

    run = runner or _default_runner
    try:
        completed = run(command)
    except FileNotFoundError:
        logger.warn("worktree_transfer.py:acc_binary_missing", binary=command[0])
        return TransferInvokeResult(
            ok=False,
            returncode=-1,
            stdout="",
            stderr="",
            argv=command,
            detail="acc_binary_missing",
        )
    except OSError as exc:
        logger.warn(
            "worktree_transfer.py:invoke_os_error",
            error=str(exc),
        )
        return TransferInvokeResult(
            ok=False,
            returncode=-1,
            stdout="",
            stderr=str(exc),
            argv=command,
            detail="os_error",
        )
    ok = completed.returncode == 0
    logger.info(
        "worktree_transfer.py:invoke_finished",
        returncode=completed.returncode,
        ok=ok,
    )
    return TransferInvokeResult(
        ok=ok,
        returncode=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
        argv=command,
        detail="" if ok else "acc_nonzero_exit",
    )


# ---------------------------------------------------------------------------
# Transcript packaging helpers used by notes when ACC is unavailable
# ---------------------------------------------------------------------------


def package_transcript_markdown(
    launch_cwd: str,
    transcript: str,
    *,
    compact_body: str | None = None,
    writer: Callable[[Path, str], None] | None = None,
) -> str | None:
    """Write full or compacted transcript markdown under ``launch_cwd/tmp/``.

    Args:
        launch_cwd: Directory where the receiving agent launches.
        transcript: Full captured chat text (used when compact_body is None).
        compact_body: When set, write this compacted body instead of the raw
            transcript.
        writer: Injectable writer for tests.

    Returns:
        Absolute path of the written file, or ``None`` on failure.
    """
    body = compact_body if compact_body is not None else transcript
    if compact_body is not None:
        # Reuse the handoff writer layout with a compact-specific filename via
        # the same tmp/ directory contract.
        stamp_path = Path(launch_cwd) / HANDOFF_TRANSCRIPT_SUBDIR
        path = stamp_path / f"{HANDOFF_TRANSCRIPT_FILENAME_PREFIX}-compact.md"
        content = f"# Compacted chat transfer instructions\n\n{body}\n"
        try:
            if writer is not None:
                writer(path, content)
            else:
                stamp_path.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
        except OSError:
            logger.warn(
                "worktree_transfer.py:compact_transcript_write_failed",
                path=str(path),
            )
            return None
        return str(path.resolve())
    return write_handoff_transcript_markdown(
        launch_cwd, transcript, writer=writer
    )


def compact_transcript_text(
    transcript: str,
    *,
    generate: Callable[..., Any] | None = None,
) -> str | None:
    """Compress a chat transcript via the shared OpenRouter model path.

    Args:
        transcript: Full source pane transcript.
        generate: Injectable text generator. When omitted, uses
            :class:`~src.openrouter_client.OpenRouterClient` with
            ``DEFAULT_MODEL``. Signature:
            ``(system_prompt, user_prompt) -> object`` with ``.status`` and
            ``.text`` attributes matching OpenRouter results.

    Returns:
        Compacted Markdown body, or ``None`` when generation fails or is empty.
    """
    text = (transcript or "").strip()
    if not text:
        return None
    user_prompt = COMPACT_USER_PROMPT_TEMPLATE.format(transcript=text)

    if generate is None:
        from ..openrouter_client import DEFAULT_MODEL, STATUS_OK, OpenRouterClient

        client = OpenRouterClient()

        def generate(system_prompt: str, user_prompt: str) -> Any:
            return client.generate_text(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=COMPACT_MAX_TOKENS,
                temperature=COMPACT_TEMPERATURE,
                event="worktree_transfer_compact",
                model=DEFAULT_MODEL,
            )

        result = generate(COMPACT_SYSTEM_PROMPT, user_prompt)
        if getattr(result, "status", None) != STATUS_OK:
            logger.warn(
                "worktree_transfer.py:compact_failed",
                status=getattr(result, "status", None),
            )
            return None
        body = (getattr(result, "text", None) or "").strip()
        return body or None

    result = generate(COMPACT_SYSTEM_PROMPT, user_prompt)
    body = (getattr(result, "text", None) or str(result) or "").strip()
    status = getattr(result, "status", "ok")
    if status not in (None, "ok", "OK") and not body:
        logger.warn("worktree_transfer.py:compact_failed", status=status)
        return None
    return body or None


def capture_session_transcript(
    session_id: str,
    *,
    capturer: Callable[[str], str | None] | None = None,
) -> str | None:
    """Capture full scrollback for an ACC tmux session.

    Args:
        session_id: tmux session name.
        capturer: Injectable capturer (defaults to
            :func:`capture_chat_transcript`).

    Returns:
        Transcript text or ``None``.
    """
    fn = capturer or capture_chat_transcript
    return fn(session_id)


__all__ = [
    "ACC_TRANSFER_COMMAND",
    "COMPACT_MAX_TOKENS",
    "COMPACT_SYSTEM_PROMPT",
    "COMPACT_TEMPERATURE",
    "COMPACT_USER_PROMPT_TEMPLATE",
    "CONTEXT_FILL_BAR_WIDTH",
    "DEFAULT_MODEL_CONTEXT_WINDOW",
    "KNOWN_MODEL_CONTEXT_WINDOWS",
    "TRANSFER_READ_HISTORY_INSTRUCTION",
    "TRANSFER_USER_INSTRUCTION_HEADER",
    "TRANSFER_WORKTREE_INSTRUCTION_TEMPLATE",
    "TransferInvokeResult",
    "build_acc_transfer_argv",
    "build_transfer_prompt",
    "capture_session_transcript",
    "compact_transcript_text",
    "completion_collection_for_note",
    "context_fill_bar",
    "context_fill_fraction",
    "context_fill_percent",
    "estimate_transfer_tokens",
    "invoke_acc_transfer",
    "model_context_window",
    "package_transcript_markdown",
    "prefer_transferred_phase",
    "resolve_acc_binary",
    "transfer_launch_allowed",
]
