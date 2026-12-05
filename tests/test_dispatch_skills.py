"""Tests for the dispatchable skill catalog reader."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.notes.dispatch_skills import (
    CODEX_FAMILY_CLIS,
    DEFAULT_DISPATCH_SKILLS_DIR,
    SLASH_COMMAND_CLIS,
    DispatchSkill,
    dispatch_skills_dir,
    read_dispatch_skills,
    skill_invocation,
)


SKILL_BODY = """---
name: github-seo-outreach
description: >-
  v1.0.0 — Use when a GitHub project needs to be found: search-engine ranking,
  AI/LLM citability, and honest outreach.
---

# GitHub SEO & Outreach

Make a repository findable.
"""


def _write_skill(root: Path, name: str, body: str = SKILL_BODY) -> Path:
    """Create ``root/<name>/SKILL.md`` and return the written file."""
    path = root / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def test_default_dir_points_at_the_prompts_repo() -> None:
    assert DEFAULT_DISPATCH_SKILLS_DIR.endswith(
        "programming_prompts/dispatch-skills"
    )


def test_dispatch_skills_dir_prefers_the_environment_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", str(tmp_path))

    assert dispatch_skills_dir() == tmp_path


def test_dispatch_skills_dir_expands_the_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PHRASE_AUTOMATION_DISPATCH_SKILLS_DIR", raising=False)

    resolved = dispatch_skills_dir()

    assert resolved.is_absolute()
    assert "~" not in str(resolved)


def test_reads_name_description_and_title_from_front_matter(
    tmp_path: Path,
) -> None:
    path = _write_skill(tmp_path, "github-seo-outreach")

    skills = read_dispatch_skills(tmp_path)

    assert len(skills) == 1
    skill = skills[0]
    assert skill.name == "github-seo-outreach"
    assert skill.title == "GitHub SEO & Outreach"
    assert skill.path == path
    assert skill.description.startswith("v1.0.0 — Use when a GitHub project")
    # The folded block is joined onto one line, not kept as raw YAML.
    assert "\n" not in skill.description
    assert ">-" not in skill.description


def test_skills_are_sorted_by_name(tmp_path: Path) -> None:
    _write_skill(tmp_path, "zeta", SKILL_BODY.replace("github-seo-outreach", "zeta"))
    _write_skill(tmp_path, "alpha", SKILL_BODY.replace("github-seo-outreach", "alpha"))

    assert [skill.name for skill in read_dispatch_skills(tmp_path)] == [
        "alpha",
        "zeta",
    ]


def test_directory_name_wins_when_front_matter_has_no_name(
    tmp_path: Path,
) -> None:
    _write_skill(tmp_path, "no-name", "---\ndescription: bare\n---\n\nBody\n")

    skills = read_dispatch_skills(tmp_path)

    assert [skill.name for skill in skills] == ["no-name"]
    assert skills[0].title == "no-name"


def test_missing_directory_yields_no_skills(tmp_path: Path) -> None:
    assert read_dispatch_skills(tmp_path / "absent") == ()


def test_folders_without_skill_md_are_ignored(tmp_path: Path) -> None:
    (tmp_path / "not-a-skill").mkdir()
    (tmp_path / "README.md").write_text("catalog docs", encoding="utf-8")
    _write_skill(tmp_path, "real")

    assert [skill.name for skill in read_dispatch_skills(tmp_path)] == [
        "github-seo-outreach"
    ]


def test_unreadable_skill_is_skipped_without_raising(tmp_path: Path) -> None:
    _write_skill(tmp_path, "good")
    broken = _write_skill(tmp_path, "broken")
    broken.write_bytes(b"\xff\xfe\x00binary")

    names = [skill.name for skill in read_dispatch_skills(tmp_path)]

    assert "github-seo-outreach" in names


@pytest.mark.parametrize("cli", sorted(SLASH_COMMAND_CLIS))
def test_slash_harnesses_use_a_slash_command(cli: str) -> None:
    assert skill_invocation("github-seo-outreach", cli) == "/github-seo-outreach"


@pytest.mark.parametrize("cli", sorted(CODEX_FAMILY_CLIS))
def test_codex_family_uses_a_dollar_command(cli: str) -> None:
    assert skill_invocation("github-seo-outreach", cli) == "$github-seo-outreach"


def test_claude_code_and_codex_disagree_on_syntax() -> None:
    assert "cca" in SLASH_COMMAND_CLIS
    assert "ca" in CODEX_FAMILY_CLIS
    assert not SLASH_COMMAND_CLIS & CODEX_FAMILY_CLIS


def test_harness_without_skill_support_gets_a_plain_text_instruction() -> None:
    invocation = skill_invocation("github-seo-outreach", "qa")

    assert not invocation.startswith(("/", "$"))
    assert "github-seo-outreach" in invocation


def test_unknown_cli_falls_back_to_plain_text() -> None:
    invocation = skill_invocation("github-seo-outreach", "unknown-cli")

    assert "github-seo-outreach" in invocation
    assert not invocation.startswith(("/", "$"))


def test_skill_invocation_method_matches_the_module_helper(tmp_path: Path) -> None:
    skill = read_dispatch_skills(_populated(tmp_path))[0]

    for cli in ("cca", "ca", "qa"):
        assert skill.invocation(cli) == skill_invocation(skill.name, cli)


def test_dispatch_skill_is_hashable_for_multi_select(tmp_path: Path) -> None:
    skills = read_dispatch_skills(_populated(tmp_path))

    assert isinstance(skills[0], DispatchSkill)
    assert len({skills[0], skills[0]}) == 1


def _populated(root: Path) -> Path:
    """Write one known skill under ``root`` and return ``root``."""
    _write_skill(root, "github-seo-outreach")
    return root
