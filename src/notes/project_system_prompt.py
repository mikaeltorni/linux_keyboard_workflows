"""Maintain commit-aware ChatGPT Project instructions in the NOTES Git repo.

Each generated Markdown artifact records the exact local ``master`` commit it
describes. Repeated runs at that commit do no note scanning, Git diffing, or
model work; later runs send the complete recorded-master-to-current-master Git
context to the shared Qwen Flash transport and request a minimal edit.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from ..base_component import BaseComponent
from ..kitty_openrouter_client import KittyOpenRouterClient
from ..openrouter_client import DEFAULT_MODEL, STATUS_OK, OpenRouterClient, api_key
from .notes_store import NoteEntry, NotesStore, ProjectEntry

CHATGPT_PROJECT_INSTRUCTION_LIMIT = 8_000
PROJECT_PROMPT_TARGET_CHARACTERS = 7_800
PROJECT_PROMPT_MAX_TOKENS = 65_536
PROJECT_PROMPT_TEMPERATURE = 0.0
# Live generation occupies the 55-74 progress band. Percent approaches but never
# reaches 55+SPAN via tokens/(tokens+SCALE), so the bar always advances while
# streaming yet never collides with the 75 "applying update" stage.
GENERATION_PROGRESS_SPAN = 19
GENERATION_PROGRESS_SCALE = 1_500
PROJECT_PROMPTS_DIR = "project-prompts"
_MASTER_REF = "refs/heads/master"
_MARKER_TEMPLATE = "<!-- phrase-automation-project-prompt master={commit} -->\n"
_MARKER_RE = re.compile(
    r"\A<!-- phrase-automation-project-prompt master=([0-9a-f]{40}) -->\n"
)

_SHARED_RULES = f"""
Return only the final Markdown document, without code fences, hidden reasoning,
or commentary. It will be used as ChatGPT Project instructions.

Give an accurate high-level view of the project and tell an agent how to use
that context when researching or searching for information. Separate known
facts from open questions. Never invent architecture, decisions, requirements,
or completed work. Keep the output below {PROJECT_PROMPT_TARGET_CHARACTERS}
UTF-16 characters so the saved artifact, including its tracking marker, fits
the {CHATGPT_PROJECT_INSTRUCTION_LIMIT}-character instruction field.
""".strip()

INITIAL_SYSTEM_PROMPT = f"""
Create the initial Markdown instruction document for a software project from
its current project-tagged notes and repository identity.

{_SHARED_RULES}
""".strip()

UPDATE_SYSTEM_PROMPT = f"""
Minimally edit an existing Markdown instruction document using all supplied
changes between its recorded local master commit and current local master.
Analyze what materially changed, preserve stable wording, headings, ordering,
and useful instructions, and change only what the new notes and Git history
require. Do not rewrite unchanged sections for style.

{_SHARED_RULES}
""".strip()

_FENCE_RE = re.compile(
    r"^\s*```(?:markdown|md)?\s*\n(?P<body>.*)\n```\s*$",
    re.IGNORECASE | re.DOTALL,
)
_THINK_RE = re.compile(
    r"<think>.*?</think>|<think>.*$",
    re.IGNORECASE | re.DOTALL,
)
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _default_text_client(logger=None):
    """Pick the best available text generator for prompt generation.

    The HTTP client streams, so it can report live token counts through
    ``generate_text_streaming`` and keeps the progress bar moving during the
    minutes-long generations this module issues. The Kitty CLI client blocks
    for the whole request with no token visibility, so it is only used when no
    API key is configured.

    Args:
        logger: Centralized logger handed to whichever client is built.

    Returns:
        A client exposing at least the blocking ``generate_text`` contract.
    """
    try:
        if api_key():
            return OpenRouterClient(logger=logger)
    except Exception:  # pragma: no cover - never block generation on lookup
        pass
    return KittyOpenRouterClient(logger=logger)


@dataclass(frozen=True)
class ProjectPromptProgress:
    """One user-visible generation stage."""

    percent: int
    message: str


@dataclass(frozen=True)
class ProjectPromptResult:
    """Outcome of one project-system-prompt generation."""

    status: str
    path: Path | None
    characters: int = 0
    detail: str = ""
    master_commit: str = ""


class ProjectSystemPromptService(BaseComponent):
    """Create, track, or minimally update one project instruction artifact."""

    def __init__(
        self,
        *,
        repo_dir: str | os.PathLike[str] | None,
        client=None,
        sync=None,
        logger=None,
    ):
        """Initialize the generator.

        Args:
            repo_dir: Root of the configured private NOTES Git checkout.
            client: Text generator implementing ``generate_text``.
            sync: Notes Git synchronizer exposing ``record_artifact_change``.
            logger: Centralized project logger.
        """
        super().__init__(logger)
        self.repo_dir = Path(repo_dir).expanduser() if repo_dir else None
        self.client = client or _default_text_client(self.logger)
        self.sync = sync
        self.log_entry(
            "project_system_prompt.py_ProjectSystemPromptService.__init__",
            repo_dir=str(self.repo_dir) if self.repo_dir else None,
            available=self.available,
        )

    @classmethod
    def from_store(cls, store: NotesStore, *, client=None, logger=None):
        """Build a service from a store's shared Git synchronizer.

        Args:
            store: Live notes store whose ``sync`` owns the NOTES checkout.
            client: Optional text-generation override.
            logger: Centralized project logger.
        """
        sync = store.sync
        repo_dir = (
            sync.config.repo_dir
            if sync is not None and getattr(sync, "config", None) is not None
            else None
        )
        return cls(repo_dir=repo_dir, client=client, sync=sync, logger=logger)

    @property
    def available(self) -> bool:
        """Return whether Markdown can be saved and committed in NOTES Git."""
        return self.repo_dir is not None and self.sync is not None

    def context_from_result(self, result: ProjectPromptResult) -> str:
        """Read the plain project context represented by a successful result.

        Args:
            result: Result returned by :meth:`generate`.

        Returns:
            Marker-free project instruction body, or an empty string when no
            readable successful artifact exists.
        """
        if result.status not in ("created", "updated", "tracked", "unchanged"):
            return ""
        if result.path is None:
            return ""
        try:
            document = result.path.read_text(encoding="utf-8")
        except OSError as error:
            self.logger.warn(
                "project_system_prompt.py:context_read_failed",
                path=str(result.path),
                error=str(error),
            )
            return ""
        return self._body(document).strip()

    def stored_context(self, project: ProjectEntry) -> str:
        """Read an already-generated project context without calling the model.

        The brain dump flow needs a cheap description of *every* project so the
        model can pick the right tag for each dumped line. Regenerating each
        project's Markdown would cost one LLM call per project, so this reads
        whatever artifact is already committed and simply returns an empty
        string when a project has never had a prompt generated.

        Args:
            project: Project whose stored Markdown artifact should be read.

        Returns:
            Marker-free project instruction body, or an empty string when no
            readable artifact exists yet.
        """
        if self.repo_dir is None:
            return ""
        path = self._resolve_prompt_path(project)
        try:
            document = path.read_text(encoding="utf-8")
        except OSError:
            return ""
        return self._body(document).strip()

    def generate(
        self,
        project: ProjectEntry,
        stores: Mapping[str, NotesStore | None],
        *,
        progress_callback: Callable[[ProjectPromptProgress], None] | None = None,
    ) -> ProjectPromptResult:
        """Generate or update an artifact from local-master changes.

        Args:
            project: Selected Notes project with a tagged repository path.
            stores: Status labels mapped to read-only notes stores.
            progress_callback: Optional overlay stage receiver.

        Returns:
            ProjectPromptResult: Structured outcome; notes data is never written.
        """
        self.log_entry(
            "project_system_prompt.py_generate",
            project_id=project.id,
            project_name=project.name,
            available=self.available,
        )
        if not self.available or self.repo_dir is None:
            return ProjectPromptResult(
                "git_notes_required", None, detail="Git-backed NOTES repository required"
            )
        if not project.path:
            return ProjectPromptResult(
                "project_repo_required", None, detail="Tag a project Git repository first"
            )
        project_repo = Path(project.path).expanduser()
        if not project_repo.is_dir():
            return ProjectPromptResult(
                "project_repo_required",
                None,
                detail=f"Project repository not found: {project_repo}",
            )

        self._progress(progress_callback, 10, "Resolving local master…")
        try:
            current_master = self._git(
                project_repo, "rev-parse", "--verify", f"{_MASTER_REF}^{{commit}}"
            ).strip()
        except RuntimeError as error:
            return ProjectPromptResult("master_required", None, detail=str(error))

        self._progress(progress_callback, 20, "Reading existing prompt…")
        path = self._resolve_prompt_path(project)
        try:
            existing = path.read_text(encoding="utf-8") if path.exists() else ""
        except OSError as error:
            return ProjectPromptResult(
                "read_failed", path, detail=str(error), master_commit=current_master
            )
        previous_master = self._recorded_master(existing)

        if previous_master == current_master:
            characters = self._instruction_character_count(existing)
            self.logger.info(
                "project_system_prompt.py:master_unchanged",
                project_id=project.id,
                master=current_master,
            )
            self._progress(progress_callback, 100, "Project prompt already current.")
            return ProjectPromptResult(
                "unchanged",
                path,
                characters,
                "master has not changed",
                current_master,
            )

        if existing and previous_master is None:
            self._progress(progress_callback, 70, "Recording current master baseline…")
            document = self._document(current_master, existing)
            return self._save(
                project,
                path,
                document,
                status="tracked",
                commit_message=f"Track project system prompt master: {project.name}",
                master_commit=current_master,
                progress_callback=progress_callback,
            )

        git_context = ""
        if previous_master is not None:
            try:
                self._git(project_repo, "cat-file", "-e", f"{previous_master}^{{commit}}")
            except RuntimeError:
                return ProjectPromptResult(
                    "baseline_commit_missing",
                    path,
                    detail=f"Recorded master commit is unavailable: {previous_master}",
                    master_commit=current_master,
                )
            self._progress(progress_callback, 35, "Reading complete master changes…")
            try:
                git_context = self._git_context(
                    project_repo, previous_master, current_master
                )
            except RuntimeError as error:
                return ProjectPromptResult(
                    "git_context_failed",
                    path,
                    detail=str(error),
                    master_commit=current_master,
                )

        self._progress(progress_callback, 45, "Collecting project notes…")
        notes_context = self._project_notes_context(project.id, stores)
        if previous_master is None:
            system_prompt = INITIAL_SYSTEM_PROMPT
            user_prompt = self._initial_user_prompt(
                project, notes_context, current_master
            )
            event = "project_system_prompt_initial"
        else:
            system_prompt = UPDATE_SYSTEM_PROMPT
            user_prompt = self._update_user_prompt(
                project,
                notes_context,
                existing,
                previous_master,
                current_master,
                git_context,
            )
            event = "project_system_prompt_update"

        self._progress(progress_callback, 55, "Analyzing changes with Qwen Flash…")

        def _on_tokens(tokens: int, characters: int, elapsed: float) -> None:
            """Map live token counts onto the 55-74 band and report progress."""
            percent = 55 + int(GENERATION_PROGRESS_SPAN * tokens / (tokens + GENERATION_PROGRESS_SCALE))
            rate = tokens / elapsed if elapsed > 0 else 0.0
            self._progress(
                progress_callback,
                percent,
                f"Generating with Qwen Flash… {tokens} tokens, {rate:.0f} tok/s",
            )

        request_kwargs = {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "max_tokens": PROJECT_PROMPT_MAX_TOKENS,
            "temperature": PROJECT_PROMPT_TEMPERATURE,
            "event": event,
            "model": (
                (os.environ.get("OPENROUTER_PROJECT_PROMPT_MODEL") or "").strip()
                or DEFAULT_MODEL
            ),
        }
        streamer = getattr(self.client, "generate_text_streaming", None)
        if callable(streamer):
            generated = streamer(token_callback=_on_tokens, **request_kwargs)
        else:
            # Injected/legacy clients that only implement the blocking contract.
            generated = self.client.generate_text(**request_kwargs)
        if generated.status != STATUS_OK:
            self.logger.warn(
                "project_system_prompt.py:generation_failed",
                project_id=project.id,
                status=generated.status,
                detail=generated.detail[:300],
            )
            return ProjectPromptResult(
                generated.status,
                path,
                detail=generated.detail,
                master_commit=current_master,
            )

        self._progress(progress_callback, 75, "Applying minimal Markdown update…")
        document = self._document(current_master, generated.text)
        if not self._body(document):
            return ProjectPromptResult(
                "empty", path, detail="model returned no Markdown", master_commit=current_master
            )
        action = "Update" if existing else "Create"
        status = "updated" if existing else "created"
        return self._save(
            project,
            path,
            document,
            status=status,
            commit_message=f"{action} project system prompt: {project.name}",
            master_commit=current_master,
            progress_callback=progress_callback,
        )

    def _save(
        self,
        project: ProjectEntry,
        path: Path,
        document: str,
        *,
        status: str,
        commit_message: str,
        master_commit: str,
        progress_callback: Callable[[ProjectPromptProgress], None] | None,
    ) -> ProjectPromptResult:
        """Atomically save and commit one generated artifact.

        Args:
            project: Project used for non-sensitive diagnostics.
            path: Absolute Markdown destination.
            document: Complete marker-prefixed document.
            status: Successful result status.
            commit_message: NOTES repository commit subject.
            master_commit: Local master commit represented by the document.
            progress_callback: Optional overlay stage receiver.
        """
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_text(document, encoding="utf-8")
            temporary.replace(path)
        except OSError as error:
            return ProjectPromptResult(
                "write_failed", path, detail=str(error), master_commit=master_commit
            )
        self._progress(progress_callback, 90, "Committing NOTES repository…")
        assert self.repo_dir is not None
        relative_path = str(path.relative_to(self.repo_dir))
        if not self.sync.record_artifact_change(commit_message, relative_path):
            return ProjectPromptResult(
                "commit_failed",
                path,
                self._instruction_character_count(document),
                "Markdown saved but Git commit failed",
                master_commit,
            )
        characters = self._instruction_character_count(document)
        self.logger.info(
            "project_system_prompt.py:complete",
            project_id=project.id,
            status=status,
            path=relative_path,
            master=master_commit,
            characters=characters,
        )
        self._progress(progress_callback, 100, f"Saved {relative_path}")
        return ProjectPromptResult(status, path, characters, "", master_commit)

    def _git(self, repo: Path, *args: str) -> str:
        """Run one read-only Git command and return complete stdout.

        Args:
            repo: Tagged project repository.
            *args: Git arguments, excluding ``git -C <repo>``.
        """
        self.logger.info(
            "project_system_prompt.py:git_read",
            repo=str(repo),
            operation=args[0] if args else "unknown",
        )
        try:
            result = subprocess.run(
                ["git", "-C", str(repo), *args],
                check=False,
                text=True,
                capture_output=True,
            )
        except OSError as error:
            raise RuntimeError(f"Git unavailable: {error}") from error
        if result.returncode != 0:
            detail = result.stderr.strip() or "Git command failed"
            raise RuntimeError(detail[:500])
        self.logger.info(
            "project_system_prompt.py:git_read_complete",
            operation=args[0] if args else "unknown",
            output_characters=len(result.stdout),
        )
        return result.stdout

    def _git_context(self, repo: Path, previous: str, current: str) -> str:
        """Return complete commit log and diff between two exact commits."""
        log = self._git(
            repo,
            "log",
            "--reverse",
            "--date=iso-strict",
            "--format=commit %H%nAuthor: %an <%ae>%nDate: %ad%nSubject: %s%n",
            f"{previous}..{current}",
        )
        diff = self._git(
            repo,
            "diff",
            "--no-ext-diff",
            "--no-color",
            "--find-renames",
            "--find-copies",
            previous,
            current,
        )
        return f"<commit_log>\n{log}</commit_log>\n\n<git_diff>\n{diff}</git_diff>"

    @staticmethod
    def _progress(callback, percent: int, message: str) -> None:
        """Send one bounded stage update when a callback is configured."""
        if callback is not None:
            callback(ProjectPromptProgress(max(0, min(percent, 100)), message))

    def _resolve_prompt_path(self, project: ProjectEntry) -> Path:
        """Return the stable artifact path, preserving renamed existing files."""
        assert self.repo_dir is not None
        directory = self.repo_dir / PROJECT_PROMPTS_DIR
        stable_id = self._slug(project.id) or "project"
        if directory.is_dir():
            matches = sorted(directory.glob(f"*--{stable_id}.md"))
            if matches:
                return matches[0]
        return directory / f"{self._slug(project.name) or 'project'}--{stable_id}.md"

    @staticmethod
    def _slug(value: str) -> str:
        """Return a lowercase filesystem-safe slug."""
        return _SLUG_RE.sub("-", (value or "").lower()).strip("-")

    def _project_notes_context(
        self, project_id: str, stores: Mapping[str, NotesStore | None]
    ) -> str:
        """Render every note tagged with ``project_id``, grouped by status."""
        sections: list[str] = []
        for label, store in stores.items():
            if store is None:
                continue
            entries = [
                entry
                for entry in store.read_entries_sorted()
                if entry.project == project_id
            ]
            if entries:
                sections.append(
                    "\n".join([f"## {label}", *(self._note_line(e) for e in entries)])
                )
        return "\n\n".join(sections) or "(No project-tagged notes currently exist.)"

    @staticmethod
    def _note_line(entry: NoteEntry) -> str:
        """Return one compact Markdown bullet with relevant note metadata."""
        metadata: list[str] = []
        if entry.priority:
            metadata.append(f"priority={entry.priority}")
        if entry.deadline:
            metadata.append(f"deadline={entry.deadline}")
        if entry.event_date:
            metadata.append(f"event={entry.event_date}")
        if entry.agent_task:
            metadata.append(f"analysis={entry.agent_task}")
        prefix = f" ({'; '.join(metadata)})" if metadata else ""
        text = entry.text.strip().replace("\r\n", "\n").replace("\r", "\n")
        return f"-{prefix} {text.replace(chr(10), chr(10) + '  ')}"

    @staticmethod
    def _initial_user_prompt(
        project: ProjectEntry, notes_context: str, current_master: str
    ) -> str:
        """Build the distinct initial-generation model input."""
        return (
            f"Project name: {project.name}\nProject id: {project.id}\n"
            f"Tagged repository: {project.path}\nLocal master: {current_master}\n\n"
            f"<current_project_notes>\n{notes_context}\n</current_project_notes>\n\n"
            "Create the initial Markdown project instructions now."
        )

    @staticmethod
    def _update_user_prompt(
        project: ProjectEntry,
        notes_context: str,
        existing: str,
        previous_master: str,
        current_master: str,
        git_context: str,
    ) -> str:
        """Build the minimal-update input with complete two-commit context."""
        return (
            f"Project name: {project.name}\nProject id: {project.id}\n"
            f"Tagged repository: {project.path}\nPrevious local master: {previous_master}\n"
            f"Current local master: {current_master}\n\n"
            f"<existing_prompt>\n{ProjectSystemPromptService._body(existing)}"
            "</existing_prompt>\n\n"
            f"<current_project_notes>\n{notes_context}\n</current_project_notes>\n\n"
            f"{git_context}\n\nReturn the minimally updated final Markdown now."
        )

    @staticmethod
    def _recorded_master(document: str) -> str | None:
        """Return the tracked master hash from the document's first line."""
        match = _MARKER_RE.match(document)
        return match.group(1) if match else None

    @staticmethod
    def _body(document: str) -> str:
        """Return document content without the private tracking marker."""
        return _MARKER_RE.sub("", document, count=1)

    @classmethod
    def _document(cls, master_commit: str, model_text: str) -> str:
        """Clean model Markdown and prepend tracking within the UTF-16 cap."""
        cleaned = _THINK_RE.sub("", model_text or "").strip()
        match = _FENCE_RE.fullmatch(cleaned)
        if match:
            cleaned = match.group("body").strip()
        marker = _MARKER_TEMPLATE.format(commit=master_commit)
        available = CHATGPT_PROJECT_INSTRUCTION_LIMIT - cls._instruction_character_count(marker) - 1
        if cls._instruction_character_count(cleaned) > available:
            units = 0
            kept: list[str] = []
            for character in cleaned:
                character_units = 2 if ord(character) > 0xFFFF else 1
                if units + character_units > available:
                    break
                kept.append(character)
                units += character_units
            candidate = "".join(kept).rstrip()
            boundary = max(candidate.rfind("\n\n"), candidate.rfind("\n"), candidate.rfind(" "))
            if boundary >= int(available * 0.75):
                candidate = candidate[:boundary].rstrip()
            cleaned = candidate
        return marker + (cleaned + "\n" if cleaned else "")

    @staticmethod
    def _instruction_character_count(text: str) -> int:
        """Count browser text-field characters as JavaScript UTF-16 units."""
        return sum(2 if ord(character) > 0xFFFF else 1 for character in text)


__all__ = [
    "CHATGPT_PROJECT_INSTRUCTION_LIMIT",
    "INITIAL_SYSTEM_PROMPT",
    "PROJECT_PROMPT_MAX_TOKENS",
    "PROJECT_PROMPT_TEMPERATURE",
    "ProjectPromptProgress",
    "ProjectPromptResult",
    "ProjectSystemPromptService",
    "UPDATE_SYSTEM_PROMPT",
]
