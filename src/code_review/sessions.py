"""Build review targets from Agent Command Center's cached tracker snapshot."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..notes.agent_title import split_acc_title
from .models import ReviewSession


def build_review_sessions(
    agents: list[dict[str, Any]],
    *,
    registry: list[dict[str, Any]],
    tmux_sessions: list[str],
    resolve_project_path: Callable[[dict[str, Any]], str | Path] | None = None,
    in_progress_note_ids: set[str] | None = None,
    tmux_titles: dict[str, str] | None = None,
    note_session_ids: dict[str, str] | None = None,
) -> list[ReviewSession]:
    """Build review targets from each exact live launch and its task metadata.

    Parameters: agents - cached tracker rows; registry - wrapped launch records;
        tmux_sessions - live session names; resolve_project_path - optional task
        worktree resolver; in_progress_note_ids - retained reviewable note links;
        tmux_titles - cached window titles keyed by the exact session name;
        note_session_ids - ambiguity-safe note-to-registry recovery from the monitor.
    Returns: live review sessions sorted by project, instance and token.

    Direct terminal launches remain reviewable after their turn finishes while
    their exact registered tmux session is live. Idle note-linked launches still
    require an In Progress note so completed notes do not reappear in review.
    Prefer the wrapper when a process scan reports the same PID, registered
    terminal, feature key and note.
    """
    print(f"agents={object.__repr__(agents)}, registry={object.__repr__(registry)}, tmux_sessions={tmux_sessions}, resolve_project_path={resolve_project_path}, in_progress_note_ids={in_progress_note_ids}, tmux_titles={tmux_titles}, note_session_ids={note_session_ids}")
    live_tmux = set(tmux_sessions)
    linked_in_progress = in_progress_note_ids or set()
    recovered = _registered_review_notes(registry, live_tmux, linked_in_progress, note_session_ids or {})
    represented: set[str] = set()
    sessions: list[ReviewSession] = []
    wrapped_observations: set[tuple[str, str, str, int, str]] = set()
    for agent in sorted(agents, key=lambda row: row.get("discovered") is True):
        note_id = str(agent.get("phrase_automation_note_id") or "").strip()
        project_path = str(agent.get("project_path") or agent.get("cwd") or "").strip()
        token = str(agent.get("token") or "").strip()
        if not project_path or not token:
            continue
        registry_session = _live_registry_session_for_agent(agent, registry, live_tmux)
        if registry_session is None:
            continue
        # Claude's restarted tracker may omit the note link; the matched live
        # launch retains it. Never borrow a link from a different session.
        launch_env = registry_session.get("launch_env")
        if not note_id and isinstance(launch_env, dict):
            note_id = str(launch_env.get("PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID") or "").strip()
        session_id = str(registry_session.get("id") or "").strip()
        if not note_id and session_id in recovered:
            note_id = recovered[session_id]
        if not agent.get("active_turn") and note_id and note_id not in linked_in_progress:
            continue
        pid = agent.get("pid")
        feature_key = str(agent.get("feature_key") or "").strip()
        if session_id and feature_key and isinstance(pid, int) and pid > 0:
            observation = (session_id, registry_session["tmux_name"], feature_key, pid, note_id)
            if agent.get("discovered") is True:
                if observation in wrapped_observations:
                    continue
            else:
                wrapped_observations.add(observation)
        sessions.append(_review_session_from_launch(
            agent, registry_session, note_id, resolve_project_path, tmux_titles,
        ))
        represented.add(session_id)
    for registry_session in registry:
        session_id = str(registry_session.get("id") or "").strip()
        if session_id not in recovered or session_id in represented:
            continue
        project_path = str(registry_session.get("project_path") or "").strip()
        if not project_path:
            continue
        # The pane can outlive its tracker row. Reuse only the monitor's
        # verified current-note identity, never a folder/title guess here.
        agent = {
            "token": f"registry-{session_id}",
            "kind": registry_session.get("kind") or "agent",
            "project_path": project_path,
            "project_name": registry_session.get("project_name"),
            "instance_number": registry_session.get("instance_number"),
        }
        sessions.append(_review_session_from_launch(
            agent, registry_session, recovered[session_id], resolve_project_path, tmux_titles,
        ))
    sessions.sort(key=lambda item: (item.project_name.casefold(), item.instance_number, item.token))
    print(sessions)
    return sessions


def _registered_review_notes(
    registry: list[dict[str, Any]],
    live_tmux: set[str],
    in_progress: set[str],
    note_session_ids: dict[str, str],
) -> dict[str, str]:
    """Validate unique current-note ownership of exact live registered launches.

    Parameters: registry - wrapped launches; live_tmux - currently running panes;
        in_progress - current note ids; note_session_ids - monitor's recovered ownership.
    Returns: registry ids mapped to one current note, excluding ambiguous claims.
    """
    print(f"registry={object.__repr__(registry)} live_tmux={live_tmux} in_progress={in_progress} note_session_ids={note_session_ids}")
    claims: dict[str, list[str]] = {}
    for note_id, session_id in note_session_ids.items():
        if note_id in in_progress and session_id:
            claims.setdefault(session_id, []).append(note_id)
    launches: dict[str, list[dict[str, Any]]] = {}
    for entry in registry:
        session_id = str(entry.get("id") or "").strip()
        launches.setdefault(session_id, []).append(entry)
    result = {
        session_id: notes[0]
        for session_id, notes in claims.items()
        if len(notes) == 1 and len(launches.get(session_id, [])) == 1
        and str(launches[session_id][0].get("tmux_name") or "").strip() in live_tmux
    }
    print(result)
    return result


def _review_session_from_launch(
    agent: dict[str, Any],
    registry_session: dict[str, Any],
    note_id: str,
    resolve_project_path: Callable[[dict[str, Any]], str | Path] | None,
    tmux_titles: dict[str, str] | None,
) -> ReviewSession:
    """Construct one review target using the same exact-launch metadata for all sources.

    Parameters: agent - tracker or recovered launch metadata; registry_session - matched launch;
        note_id - selected task identity; resolve_project_path - task worktree resolver;
        tmux_titles - cached titles keyed by the exact session name.
    Returns: one review target retaining its original launch project for vibe routing.
    """
    print(f"agent={object.__repr__(agent)} registry_session={object.__repr__(registry_session)} note_id={note_id} resolve_project_path={resolve_project_path} tmux_titles={tmux_titles}")
    project_path = str(agent.get("project_path") or agent.get("cwd") or "").strip()
    review_agent = _review_agent_metadata(agent, registry_session, tmux_titles)
    review_path = str(resolve_project_path(review_agent)) if resolve_project_path is not None else project_path
    try:
        instance = int(agent.get("instance_number") or 1)
    except (TypeError, ValueError):
        instance = 1
    result = ReviewSession(
        token=str(agent.get("token") or "").strip(),
        tmux_name=str(registry_session.get("tmux_name") or "").strip(),
        note_id=note_id,
        project_path=review_path,
        source_project_path=project_path,
        project_name=str(agent.get("project_name") or "").strip() or project_path.rsplit("/", 1)[-1],
        kind=str(agent.get("kind") or "agent").strip(),
        instance_number=max(instance, 1),
        task_description=str(registry_session.get("summary") or "").strip()
        or str(agent.get("task_description") or agent.get("label") or "").strip(),
    )
    print(result)
    return result


def _review_agent_metadata(
    agent: dict[str, Any],
    registry_session: dict[str, Any],
    tmux_titles: dict[str, str] | None,
) -> dict[str, Any]:
    """Parse owned launch fields for worktree resolution without changing caches.

    Parameters: agent - tracker metadata; registry_session - exact matched launch;
        tmux_titles - live window titles keyed by session name.
    Returns: a copied tracker row enriched with the native runtime id and home.
    """
    print(f"agent={object.__repr__(agent)}, registry_session={object.__repr__(registry_session)}, tmux_titles={tmux_titles}")
    launch_env = registry_session.get("launch_env")
    launch_env = launch_env if isinstance(launch_env, dict) else {}
    review_agent = dict(agent)
    review_agent["review_window_title"] = (tmux_titles or {}).get(
        str(registry_session.get("tmux_name") or ""), ""
    )
    review_agent["runtime_session_id"] = (
        registry_session.get("runtime_session_id") or agent.get("runtime_session_id")
    )
    review_agent["codex_home"] = launch_env.get("CODEX_HOME") or agent.get("codex_home")
    print(object.__repr__(review_agent))
    return review_agent


def match_sessions_for_title(
    sessions: list[ReviewSession],
    title: str,
) -> list[ReviewSession]:
    """Return the sessions whose project matches a kitty OS window title.

    Agent Command Center publishes kitty titles built from the AI task
    description, project name, and branch (e.g. "Project Note Generator" or
    ``Show ai title for 15 seconds - phrase_automation - worktree``), so a
    session matches when its project name, worktree path tail, or task
    description appears in the focused title (or vice versa for short titles).
    An exact task summary takes precedence over folder/name hints. Return only
    one unambiguous task, never expand to sibling sessions sharing its folder.

    Args:
        sessions: Live reviewable sessions in display order.
        title: The focused kitty window title.

    Returns:
        One uniquely identified session, or an empty list for no match or an
        ambiguous match. Duplicate tracker rows for the same note/path collapse.
    """
    text = " ".join(title.split()).casefold()
    if not text or not sessions:
        return []
    # AI compressed titles use current ``summary - worktree`` or legacy
    # ``summary - project - worktree`` forms; prefer the summary segment so a
    # short taskbar label still matches the session.
    title_summary = _acc_title_summary(text)

    def _keys(session: ReviewSession) -> list[str]:
        tail = session.project_path.rstrip("/").rsplit("/", 1)[-1]
        keys = [
            key.casefold()
            for key in (session.task_description, session.project_name, tail)
            if key and len(key) >= 3
        ]
        # CLI launch lines are long; also score the final path component alone.
        if session.task_description and "/" in session.task_description:
            keys.append(session.task_description.rstrip("/").rsplit("/", 1)[-1].casefold())
        return keys

    exact = [session for session in sessions
             if " ".join(session.task_description.split()).casefold() in {text, title_summary}
             and session.task_description.strip()]
    if exact:
        return _unique_review_target(exact)
    matched: list[ReviewSession] = []
    best = 0
    for session in sessions:
        # Longest matching key wins so "Project Note Generator" (task) beats a
        # generic short project-name hit from another session.
        scores = [
            len(key)
            for key in _keys(session)
            if key in text or text in key or (title_summary and (key in title_summary or title_summary in key))
        ]
        score = max(scores, default=0)
        if score > best:
            matched = [session]
            best = score
        elif score and score == best:
            matched.append(session)
    return _unique_review_target(matched)


def _unique_review_target(sessions: list[ReviewSession]) -> list[ReviewSession]:
    """Collapse duplicate tracker rows, but reject distinct notes or checkouts."""
    identities = {(s.note_id or s.token, s.project_path) for s in sessions}
    return sessions[:1] if len(identities) == 1 else []


def match_note_ids_for_agent_title(
    notes: list[tuple[str, str | None]],
    title: str,
) -> list[str]:
    """Return in-progress note ids whose AI window title matches ``title``.

    Tracker sessions often lack ``phrase_automation_note_id`` even when the
    kitty OS title is the ACC AI summary persisted on the note as
    ``agent_task`` (e.g. ``Show ai title for 15 seconds - phrase_automation -
    worktree``). Matching that string is what lets § + 0 complete the correct
    feature for a focused console.

    Args:
        notes: ``(note_id, agent_task_or_empty)`` pairs from the in-progress
            store. Empty agent tasks are skipped.
        title: Focused kitty window title (full ACC form or summary alone).

    Returns:
        Matching note ids, best/exact matches first. Empty when nothing fits.
    """
    text = " ".join((title or "").split()).casefold()
    if not text or not notes:
        return []
    summary = _acc_title_summary(text)
    exact: list[str] = []
    strong: list[str] = []
    weak: list[str] = []
    for note_id, agent_task in notes:
        raw = " ".join((agent_task or "").split())
        if not raw or len(raw) < 3:
            continue
        key = raw.casefold()
        key_summary = _acc_title_summary(key)
        if key == text:
            exact.append(note_id)
            continue
        if key_summary and summary and key_summary == summary:
            exact.append(note_id)
            continue
        if key in text or text in key:
            strong.append(note_id)
            continue
        if key_summary and (
            key_summary in text
            or text in key_summary
            or (summary and (key_summary in summary or summary in key_summary))
        ):
            weak.append(note_id)
    # Prefer the tightest match class so a short title does not grab every note.
    return exact or strong or weak


def _acc_title_summary(title: str) -> str:
    """Return the summary from current or legacy ACC AI window titles.

    Args:
        title: Already casefolded/normalized window title text.

    Returns:
        The leading summary for current ``summary - worktree`` or legacy
        ``summary - project - worktree`` titles, otherwise the full title.
    """
    text = " ".join((title or "").split())
    if not text:
        return ""
    segments = split_acc_title(text)
    return segments[0] if segments is not None else text


def _live_registry_session_for_agent(
    agent: dict[str, Any],
    registry: list[dict[str, Any]],
    live_tmux: set[str],
) -> dict[str, Any] | None:
    """Return the live registry row matching the agent's exact launch.

    Feature keys disambiguate parallel same-project sessions when present. Old
    registry rows without one fall back to the exact kind + project/worktree
    path pair, which is the compatibility shape used before feature keys.
    """
    kind = str(agent.get("kind") or "").strip()
    project_path = str(agent.get("project_path") or agent.get("cwd") or "").strip()
    feature_key = str(agent.get("feature_key") or "").strip()
    exact: list[dict[str, Any]] = []
    legacy: list[dict[str, Any]] = []
    for entry in registry:
        tmux_name = str(entry.get("tmux_name") or "").strip()
        if tmux_name not in live_tmux:
            continue
        if str(entry.get("kind") or "").strip() != kind:
            continue
        if str(entry.get("project_path") or "").strip() != project_path:
            continue
        launch_env = entry.get("launch_env") or {}
        registry_feature = (
            str(launch_env.get("CODEX_AGENT_FEATURE_KEY") or "").strip()
            if isinstance(launch_env, dict)
            else ""
        )
        if feature_key and registry_feature:
            if feature_key == registry_feature:
                exact.append(entry)
        else:
            legacy.append(entry)
    # Inspect every candidate before falling back: an older unkeyed row must
    # never steal the live launch's summary or note id merely by sorting first.
    candidates = exact or legacy
    return candidates[0] if len(candidates) == 1 else None
