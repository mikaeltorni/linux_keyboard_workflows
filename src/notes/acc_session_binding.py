"""Identify ACC sessions visible in the published taskbar snapshot."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AccSessionCandidate:
    """One visible session with the identities used by ACC and its registry."""

    session_id: str
    tmux_name: str
    name: str
    key: str
    note_id: str = ""
    kind: str = ""
    model: str = ""
    priority: str = ""
    effort: str = ""
    phase: str = ""
    project: str = ""
    note_text: str = ""
    harness: str = ""


def parse_session_candidates(snapshot, registry):
    """Convert ACC snapshot and registry rows into distinct selectable sessions.

    Parameters: snapshot - ACC's published status document; registry - ACC registry rows.
    Returns: visible sessions in snapshot order, with stable registry identity when unique.
    """
    print(f"snapshot={object.__repr__(snapshot)} registry={object.__repr__(registry)}")
    entries = snapshot.get("entries", []) if isinstance(snapshot, dict) else []
    by_tmux = {}
    for row in registry if isinstance(registry, list) else []:
        if not isinstance(row, dict):
            continue
        tmux = str(row.get("tmux_name") or "").strip()
        if tmux:
            by_tmux.setdefault(tmux, []).append(row)
    result = []
    seen = set()
    for row in entries if isinstance(entries, list) else []:
        if not isinstance(row, dict):
            continue
        tmux = str(row.get("tmux_name") or "").strip()
        key = str(row.get("key") or "").strip()
        identity = tmux or key
        if not identity or identity in seen:
            continue
        matches = by_tmux.get(tmux, []) if tmux else []
        # Multiple saved launches claiming the same tmux identity are ambiguous.
        if len(matches) > 1:
            continue
        saved = matches[0] if matches else {}
        session_id = str(saved.get("id") or "").strip()
        name = str(saved.get("summary") or row.get("task_description") or "").strip()
        name = " ".join(name.split()) or tmux or key
        launch_env = saved.get("launch_env") if isinstance(saved.get("launch_env"), dict) else {}
        result.append(AccSessionCandidate(session_id, tmux, name, key,
            note_id=str(row.get("note_id") or launch_env.get("PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID") or "").strip(),
            kind=str(row.get("kind") or saved.get("kind") or "").strip(),
            model=str(row.get("model") or saved.get("observed_model") or "").strip(),
            phase=str(row.get("phase") or "").strip(),
            project=str(saved.get("project_name") or "").strip()))
        seen.add(identity)
    print(result)
    return result


def require_session_identity(session_id, tmux_name, name, key):
    """Accept a selected session with an ACC identity and display name.

    Parameters: session_id - optional ACC registry id; tmux_name - exact ACC tmux name; name - display name; key - snapshot identity.
    Returns: normalized session id, tmux name, display name and snapshot key.
    """
    print(f"session_id={session_id} tmux_name={tmux_name} name={name} key={key}")
    result = (str(session_id or "").strip(), str(tmux_name or "").strip(), " ".join(str(name or "").split()), str(key or "").strip())
    if not (result[1] or result[3]) or not result[2]:
        raise ValueError("session identity and name are required")
    print(result)
    return result


def parse_taskbar_candidates(payload):
    """Convert the actual ACC taskbar payload into selectable session identities.

    Parameters: payload - ACC's published taskbar document.
    Returns: distinct sessions in the published taskbar order.
    """
    print(f"payload={object.__repr__(payload)}")
    result = []
    seen = set()
    providers = payload.get("providers", []) if isinstance(payload, dict) else []
    for provider in providers if isinstance(providers, list) else []:
        if not isinstance(provider, dict):
            continue
        agents = provider.get("agents", [])
        for row in agents if isinstance(agents, list) else []:
            if not isinstance(row, dict):
                continue
            session_id = str(row.get("session_id") or "").strip()
            tmux = str(row.get("tmux_name") or "").strip()
            key = str(row.get("key") or "").strip()
            identity = session_id or tmux or key
            if not identity or identity in seen or not (tmux or key):
                continue
            name = " ".join(str(row.get("title") or tmux or key).split())
            result.append(AccSessionCandidate(session_id, tmux, name, key,
                note_id=str(row.get("note_id") or "").strip(),
                kind=str(row.get("kind") or provider.get("kind") or "").strip(),
                model=str(row.get("model") or "").strip(),
                phase=str(row.get("phase") or "").strip(),
                project=str(row.get("project") or "").strip()))
            seen.add(identity)
    print(result)
    return result
