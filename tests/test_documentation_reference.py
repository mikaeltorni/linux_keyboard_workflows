"""Public documentation contracts verified against the final README audit."""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SHIFT_CONTRACT = (
    "Shift press/release is forwarded without changing the buffer. Shift-first and "
    "Super-first desktop chords leave the overlay and its existing text unchanged."
)
AUTHORIZATION_BOUNDARY = """An implementation request authorizes this routine reload and the app's
configured startup pull, session seeding, and normal notes flush. Agents should
complete delivery without asking for separate notes-edit approval for these
lifecycle operations. Direct edits, migrations, normalization, and repairs of
note contents still require an explicit user request; see [AGENTS.md](../AGENTS.md)."""
XRANDR_SAFEGUARD = """The test suite pins notes geometry
and workspace discovery and rejects real `xrandr` subprocesses, so parallel
agent test runs cannot repeatedly probe the operator's monitors."""
MEASURED_EVIDENCE_LINK = "[measured evidence](desktop-lag-2026-09-19.md)"


@pytest.mark.parametrize(
    ("relative", "fragment", "expected_count"),
    [
        (
            "README.md",
            "Run `pa env` to print the maintained environment-variable reference, or read "
            "[all environment variables](docs/configuration.md#environment-variables).",
            1,
        ),
        (
            "docs/configuration.md",
            "`pa env` prints all 85 documented variables (45 `KBW_*` variables plus "
            "OpenRouter, Trello, testing, and external-tool settings)",
            1,
        ),
        (
            "docs/cli.md",
            "Use `pa env` to list the maintained environment-variable reference, grouped by "
            "purpose: paths and state, runtime behavior, launch environment, tmux service, "
            "installer, OpenRouter, Trello, testing, and external tools and desktop.",
            1,
        ),
        (
            "docs/cli.md",
            "| `find-duplicates` (`fd`) | List near-duplicate notes; accepts `--threshold RATE` "
            "from 0.0 through 1.0 (default `0.82`), `--notes-file PATH`, and `--json`. |",
            1,
        ),
        (
            "docs/cli.md",
            "| `audit-agent-tasks` (`ata`) | Report AI task summaries shown on more than one note; "
            "accepts `--fix`, `--notes-file PATH`, and `--json`. |",
            1,
        ),
        (
            "docs/cli.md",
            "| `dupecheck_interval` | Show or set the duplicate-check refresh interval in seconds "
            "(`0.5–600`); omit seconds to print the current value. |",
            1,
        ),
        (
            "docs/cli.md",
            "| `mark-in-progress-transferred` | Apply transfer provenance; requires `--id NOTE_ID "
            "--notes-file PATH`, with optional `--harness HARNESS`, `--model MODEL`, `--effort EFFORT`, "
            "`--codex-instance N`, and `--worktree PATH`. |",
            1,
        ),
        (
            "docs/cli.md",
            "| `add-project` | Register a repository as a notes project; requires `--path PATH`, "
            "with optional `--name NAME`, `--label LABEL`, `--no-jump`, and `--no-reload`. |",
            1,
        ),
        (
            "docs/agent-tasks.md",
            "Both commands also accept `--notes-file PATH` to select a standalone notes document "
            "instead of the resolved live store.",
            1,
        ),
        ("docs/hotkeys.md", SHIFT_CONTRACT, 2),
    ],
)
def test_audited_public_documentation_contract(relative, fragment, expected_count):
    """Require each audited public command and configuration statement.

    Parameters: relative - document path; fragment - required public text;
        expected_count - required occurrence count.
    Returns: None.
    """
    print(f"relative={relative}, fragment={fragment}, expected_count={expected_count}")
    text = REPO_ROOT.joinpath(relative).read_text(encoding="utf-8")
    assert text.count(fragment) == expected_count
    print(None)


def test_configuration_preserves_note_approval_boundary():
    """Routine lifecycle authorization must not authorize direct note edits.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    text = REPO_ROOT.joinpath("docs/configuration.md").read_text(encoding="utf-8")
    assert AUTHORIZATION_BOUNDARY in text
    print(None)


def test_projects_preserves_xrandr_test_safeguard():
    """Parallel tests must remain prohibited from probing real displays.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    text = REPO_ROOT.joinpath("docs/projects.md").read_text(encoding="utf-8")
    assert XRANDR_SAFEGUARD in text
    print(None)


def test_projects_links_measured_display_evidence():
    """The display safeguard must retain its measured-evidence source.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    text = REPO_ROOT.joinpath("docs/projects.md").read_text(encoding="utf-8")
    assert MEASURED_EVIDENCE_LINK in text
    assert REPO_ROOT.joinpath("docs/desktop-lag-2026-09-19.md").is_file()
    print(None)
