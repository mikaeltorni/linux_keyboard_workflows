"""Load ACC's independent metadata backend for Phrase's project interface."""
from functools import lru_cache
import importlib.util
import os
from pathlib import Path
import sys

from ..repository_paths import ACC_OWNER, checkout_candidates


@lru_cache(maxsize=1)
def backend():
    """Find the installed shared backend or a sibling source checkout.

    Parameters: none.
    Returns: the ACC backend module, or None when ACC is unavailable.
    """
    print("parameters=none", file=sys.stderr)
    configured = os.environ.get("ACC_PROJECTS_BACKEND")
    candidates = [Path(configured)] if configured else [Path.home() / ".local/bin/acc_project_registry.py"]
    if not configured:
        override = os.environ.get("ACC_DIR")
        if override:
            candidates.append(Path(override).expanduser() / "scripts/acc_project_registry.py")
        candidates.extend(
            checkout / "scripts/acc_project_registry.py"
            for parent in Path(__file__).resolve().parents
            for checkout in checkout_candidates(parent / ACC_OWNER)
        )
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("phrase_acc_project_registry", path)
            module = importlib.util.module_from_spec(spec)
            sys.path.insert(0, str(path.parent))
            try:
                spec.loader.exec_module(module)
            finally:
                sys.path.remove(str(path.parent))
            print(module, file=sys.stderr)
            return module
    print(None, file=sys.stderr)
    return None


def effective_workspace(workspace: int | None) -> int:
    """Resolve explicit placement before the ACC fallback.

    Parameters: workspace - explicit project assignment, or None.
    Returns: the assigned or inherited workspace number.
    """
    print(f"workspace={workspace}", file=sys.stderr)
    if workspace is not None:
        result = workspace
    else:
        shared = backend()
        try:
            result = shared.default_workspace() if shared is not None else int(os.environ.get("ACC_DEFAULT_WORKSPACE", "6"))
        except (OSError, ValueError):
            result = 6
        if type(result) is not int or not 1 <= result <= 10:
            result = 6
    print(result, file=sys.stderr)
    return result


def project_rows(legacy: list[dict], *, source: str | None = None) -> list[dict]:
    """Resolve shared workspace edits over the legacy project catalog.

    Parameters: legacy - project records read from the notes document; source - owning notes path.
    Returns: the effective project records.
    """
    print(f"legacy={object.__repr__(legacy)} source={source}", file=sys.stderr)
    shared = backend()
    result = shared.project_rows(legacy, source=source) if shared is not None else legacy
    print(f"projects={len(result)}", file=sys.stderr)
    return result


def save_workspace(project_path: str, workspace: int | None) -> None:
    """Delegate an existing menu's workspace edit to ACC metadata.

    Parameters: project_path - linked repository path; workspace - explicit assignment or None.
    Returns: None.
    """
    print(f"project_path={project_path} workspace={workspace}", file=sys.stderr)
    shared = backend()
    if shared is not None:
        shared.save_workspace(project_path, workspace)
    print(None, file=sys.stderr)


class ProjectDocument(dict):
    """Carry an interface snapshot alongside ordinary notes JSON fields."""

    def __repr__(self) -> str:
        """Represent metadata without exposing private note contents to traces.

        Parameters: self - notes document with project snapshot metadata.
        Returns: a diagnostic representation omitting the private catalog and notes.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        result = "ProjectDocument(projects=<private>, notes=<private>)"
        print(result, file=sys.stderr)
        return result


def attach_projects(document: ProjectDocument, source: str) -> ProjectDocument:
    """Resolve a shared catalog while retaining the interface's original view.

    Parameters: document - ordinary notes fields with safe trace representation; source - owning notes file.
    Returns: a document carrying the effective project catalog and merge baseline.
    """
    print(f"document={document} source={source}", file=sys.stderr)
    from copy import deepcopy

    document.legacy_projects = deepcopy(document.get("projects", []))
    document["projects"] = project_rows(document.legacy_projects, source=source)
    document.project_baseline = deepcopy(document["projects"])
    print(document, file=sys.stderr)
    return document


def persist_projects(document: dict, source: str) -> None:
    """Persist only edited project metadata through ACC's shared backend.

    Parameters: document - interface document with optional project snapshot; source - owning notes file.
    Returns: None.
    """
    print(f"document={ProjectDocument(document)} source={source}", file=sys.stderr)
    shared = backend()
    if isinstance(document, ProjectDocument) and shared is not None:
        document["projects"] = shared.merge_projects(
            document.project_baseline, document["projects"],
            legacy=document.legacy_projects, source=source,
        )
    print(None, file=sys.stderr)
