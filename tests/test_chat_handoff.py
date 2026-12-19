"""Tests for the Ctrl+Alt+Enter chat-handoff helpers."""

import subprocess
from datetime import datetime
from pathlib import Path

from src.notes.chat_handoff import (
    GOAL_READ_INSTRUCTION,
    HANDOFF_BRANCH_PREFIX,
    HANDOFF_PROMPT_HEADER,
    HANDOFF_TRANSCRIPT_FILENAME_PREFIX,
    HANDOFF_TRANSCRIPT_SUBDIR,
    HANDOFF_WORKTREE_DIR,
    RETRY_CONTEXT_HEADER,
    build_handoff_prompt,
    build_retry_prompt,
    capture_chat_transcript,
    create_handoff_worktree,
    NIGHT_MODE_PROMPT_SUFFIX,
    write_handoff_transcript_markdown,
)


def _completed(stdout="", returncode=0):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


# --- capture_chat_transcript -------------------------------------------------

def test_capture_uses_full_scrollback_and_trims_edges():
    seen = []

    def runner(argv):
        seen.append(list(argv))
        if argv[1] == "list-panes":
            return _completed(stdout="%1\tacc-1:0.0\n%2\tacc-1:1.0\n")
        if argv[-1] == "%1":
            return _completed(stdout="\n\nuser: hi\nagent: hello\n\n")
        return _completed(stdout="tool: final output\n")

    transcript = capture_chat_transcript("acc-1", runner=runner)
    assert transcript is not None
    assert "## tmux pane acc-1:0.0 (%1)" in transcript
    assert "user: hi\nagent: hello" in transcript
    assert "## tmux pane acc-1:1.0 (%2)" in transcript
    assert transcript.endswith("tool: final output")
    captures = [argv for argv in seen if argv[1] == "capture-pane"]
    # -S - / -E - capture oldest-to-newest scrollback, not only the screen.
    assert [argv[-1] for argv in captures] == ["%1", "%2"]
    assert all(argv[2:8] == ["-p", "-J", "-S", "-", "-E", "-"] for argv in captures)


def test_capture_returns_none_when_tmux_missing_or_session_gone():
    assert capture_chat_transcript("acc-1", runner=lambda argv: None) is None
    assert capture_chat_transcript("acc-1", runner=lambda argv: _completed(returncode=1)) is None


def test_capture_falls_back_when_tmux_cannot_list_panes():
    """A list-panes failure still reads the selected target's full scrollback."""
    def runner(argv):
        if argv[1] == "list-panes":
            return _completed(returncode=1)
        return _completed(stdout="oldest\nnewest\n")

    assert capture_chat_transcript("acc-1", runner=runner) == "oldest\nnewest"


def test_capture_returns_none_for_blank_pane():
    assert capture_chat_transcript("acc-1", runner=lambda argv: _completed(stdout="  \n \n")) is None


# --- create_handoff_worktree -------------------------------------------------

def test_worktree_path_and_branch_are_timestamped(tmp_path):
    seen = []

    repo = tmp_path / "project"
    repo.mkdir()

    def runner(argv):
        seen.append(list(argv))
        if argv[-1] == "--git-common-dir":
            return _completed(stdout=f"{repo}/.git\n")
        return _completed()

    when = datetime(2026, 1, 2, 3, 4, 5)
    target = create_handoff_worktree(str(repo), now=when, runner=runner)
    assert target == (
        f"{tmp_path}/{HANDOFF_WORKTREE_DIR}/project/"
        "project_transfer_feature-20260102-030405-000000"
    )
    assert seen == [
        [
            "git", "-C", str(repo), "rev-parse", "--path-format=absolute",
            "--git-common-dir",
        ],
        [
            "git", "-C", str(repo), "worktree", "add",
            "-b", f"{HANDOFF_BRANCH_PREFIX}/project_feature-20260102-030405-000000",
            target,
        ],
    ]


def test_worktree_returns_none_when_git_missing_or_fails(tmp_path):
    assert create_handoff_worktree(str(tmp_path), runner=lambda argv: None) is None
    assert (
        create_handoff_worktree(str(tmp_path), runner=lambda argv: _completed(returncode=128))
        is None
    )


def test_worktree_against_a_real_git_repo(tmp_path):
    """End-to-end: a real ``git worktree add`` off a real repository."""
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    git("init")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (repo / "file.txt").write_text("hello\n")
    git("add", "file.txt")
    git("commit", "-m", "init")

    target = create_handoff_worktree(str(repo), now=datetime(2026, 1, 2, 3, 4, 5))

    assert target is not None
    worktree = Path(target)
    # The worktree is a real checkout of HEAD in the sibling shared store.
    assert worktree.is_dir()
    assert (worktree / "file.txt").read_text() == "hello\n"
    assert worktree.parent == tmp_path / ".worktrees" / "repo"
    assert worktree.name.startswith("repo_transfer_feature-")
    branch = subprocess.run(
        ["git", "-C", target, "branch", "--show-current"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    assert branch == f"{HANDOFF_BRANCH_PREFIX}/repo_feature-20260102-030405-000000"
    listed = subprocess.run(
        ["git", "-C", str(repo), "worktree", "list"],
        check=True, capture_output=True, text=True,
    ).stdout
    assert target in listed


# --- write_handoff_transcript_markdown ---------------------------------------

def test_transcript_writer_creates_tmp_markdown_with_body(tmp_path):
    when = datetime(2026, 1, 2, 3, 4, 5)
    path = write_handoff_transcript_markdown(
        str(tmp_path),
        "user: hi\nagent: done",
        now=when,
    )
    assert path is not None
    file_path = Path(path)
    assert file_path.parent == tmp_path / HANDOFF_TRANSCRIPT_SUBDIR
    assert file_path.name == f"{HANDOFF_TRANSCRIPT_FILENAME_PREFIX}-20260102-030405.md"
    assert "user: hi\nagent: done" in file_path.read_text(encoding="utf-8")


def test_transcript_writer_returns_none_on_write_failure(tmp_path):
    def failing_writer(path, content):
        raise OSError("disk full")

    assert (
        write_handoff_transcript_markdown(
            str(tmp_path),
            "user: hi",
            writer=failing_writer,
        )
        is None
    )


# --- build_handoff_prompt ----------------------------------------------------

def test_prompt_references_transcript_file_and_goal_instruction():
    transcript_path = "/proj/tmp/handoff-transcript-20260102-030405.md"
    prompt = build_handoff_prompt("ship it", transcript_path)
    assert prompt.startswith(HANDOFF_PROMPT_HEADER)
    assert GOAL_READ_INSTRUCTION in prompt
    assert f"Chat transcript file: {transcript_path}" in prompt
    assert prompt.endswith("Original task note: ship it")
    assert "--- BEGIN CHAT TRANSCRIPT ---" not in prompt
    assert "user: hi" not in prompt
    assert "decide whether any work remains" in prompt
    assert "ask the user one concise clarification question" in prompt
    assert "Read the transcript through its final line" in prompt
    assert "Treat the source as interrupted only" in prompt
    assert "normal final response" in prompt
    assert "make a shell tool call" in prompt
    assert "agent-command-center sessions close-transfer-source" in prompt


def test_prompt_appends_typed_transfer_instructions():
    """Free text entered beside the agent picker reaches the receiver."""
    prompt = build_handoff_prompt(
        "ship it",
        "/proj/tmp/handoff-transcript.md",
        extra_context="check the billing fallback first",
    )
    assert "Additional transfer instructions from the user:" in prompt
    assert prompt.endswith("check the billing fallback first")


def test_night_mode_appends_autonomous_suffix():
    """Verify night mode appends the overnight no-questions suffix at the end.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    transcript_path = "/proj/tmp/handoff-transcript.md"
    plain = build_handoff_prompt("ship it", transcript_path)
    assert NIGHT_MODE_PROMPT_SUFFIX not in plain
    night = build_handoff_prompt("ship it", transcript_path, night_mode=True)
    assert NIGHT_MODE_PROMPT_SUFFIX in night
    assert night.endswith(NIGHT_MODE_PROMPT_SUFFIX)
    assert night.count(NIGHT_MODE_PROMPT_SUFFIX) == 1
    lowered = NIGHT_MODE_PROMPT_SUFFIX.lower()
    assert "not ask any questions" in lowered
    assert "overnight" in lowered
    assert "morning" in lowered
    assert "architecture" not in lowered
    print(None)


def test_night_mode_is_false_by_default():
    # Default must not change behaviour for existing callers.
    prompt = build_handoff_prompt("ship it", "/proj/tmp/handoff-transcript.md")
    assert "Original task note: ship it" in prompt
    assert NIGHT_MODE_PROMPT_SUFFIX not in prompt


# --- build_retry_prompt ------------------------------------------------------

def test_retry_prompt_blank_context_returns_note_unchanged():
    """Blank or whitespace-only popup input means "retry exactly as before"."""
    assert build_retry_prompt("fix login", "") == "fix login"
    assert build_retry_prompt("fix login", "   \t ") == "fix login"


def test_retry_prompt_appends_header_and_context():
    prompt = build_retry_prompt("fix login", " use tmux ")
    assert prompt == f"fix login\n\n{RETRY_CONTEXT_HEADER}\nuse tmux"
    # The header must read as corrective guidance for a fresh agent.
    assert "retried" in RETRY_CONTEXT_HEADER
