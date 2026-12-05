"""Extract authoritative model ids from live ACC agent status rows.

ACC names each wrapped pane ``acc-<kind>-<session-id>``.  The parser keeps the
provider-specific Claude label mapping, while the other TUI families expose a
machine-readable model token in front of their bottom-row separator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ObservedAgentModel:
    """One model reported by an agent's bottom status row.

    ``launch_model`` is the exact upstream id accepted by the ACC restore
    command. ``note_model`` is the shorter canonical id already used by the
    Phrase Automation notes menu.
    """

    kind: str
    launch_model: str
    note_model: str


MONITORED_AGENT_KINDS = frozenset(
    {"codex", "claude", "cline", "qwen", "api", "grok", "openrouter", "nvidia", "opencode"}
)
_MODEL_TOKEN = r"[A-Za-z0-9][A-Za-z0-9._:/@+-]*"
_GENERIC_STATUS_RE = re.compile(
    rf"^\s*(?P<model>{_MODEL_TOKEN})(?:\s+\([^\n)]*\))?\s+"
    r"(?:(?:low|medium|high|xhigh|max|ultra)\s+)?·",
    re.IGNORECASE,
)
_CLAUDE_STATUS_RE = re.compile(
    r"^\s*(?:Claude\s+)?(?P<label>Opus\s+5|Opus\s+4\.8|Fable\s+5|"
    r"Mythos\s+5(?:\s+Preview)?|Sonnet\s+5|Sonnet\s+4\.6|Haiku\s+4\.5)"
    r"(?:\s+\([^\n)]*\))?\s+·",
    re.IGNORECASE,
)
_LABELED_MODEL_RE = re.compile(
    rf"^\s*(?:model|using)\s*[:=]\s*(?P<model>{_MODEL_TOKEN})\b",
    re.IGNORECASE,
)
_OPENCODE_STATUS_RE = re.compile(
    r"^\s*[^·]+·\s*(?P<label>.+?)\s+OpenCode\s+Go\s+·",
    re.IGNORECASE,
)
_CLAUDE_MODELS = {
    "opus 5": ("opus[1m]", "opus"),
    # Mid-flight panes still showing the previous flagship label.
    "opus 4.8": ("opus[1m]", "opus"),
    "fable 5": ("fable[1m]", "fable"),
    "mythos 5": ("claude-mythos-5", "mythos-5"),
    "mythos 5 preview": ("claude-mythos-preview", "mythos-preview"),
    "sonnet 5": ("sonnet-5[1m]", "sonnet-5"),
    "sonnet 4.6": ("sonnet-4-6[1m]", "sonnet-4.6"),
    "haiku 4.5": ("claude-haiku-4-5-20251001", "haiku-4.5"),
}


def session_kind_from_tmux_name(session_name: str) -> str:
    """Return the ACC runtime kind encoded in ``acc-<kind>-<id>``.

    Args:
        session_name: A tmux session name.

    Returns:
        The runtime kind, or ``""`` for non-ACC/malformed names.
    """
    parts = (session_name or "").strip().split("-", 2)
    if len(parts) != 3 or parts[0] != "acc" or not parts[1] or not parts[2]:
        return ""
    return parts[1]


def _opencode_model_id(label: str) -> str:
    """Convert OpenCode's friendly provider label to its launch model id."""
    name = re.sub(r"\s+OpenCode\s+Go\s*$", "", " ".join(label.split()), flags=re.IGNORECASE)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name.lower()).strip("-")
    return f"opencode-go/{slug}" if slug else ""


def observe_agent_model(kind: str, pane_text: str) -> ObservedAgentModel | None:
    """Return the newest recognizable model status in *pane_text*.

    Args:
        kind: ACC runtime kind. Supported kinds are listed in
            :data:`MONITORED_AGENT_KINDS`.
        pane_text: Captured tmux pane text, normally including the bottom row.

    Returns:
        The observed model, or ``None`` when the pane is not ready or belongs
        to an intentionally unmonitored runtime.
    """
    normalized_kind = (kind or "").strip().lower()
    if normalized_kind not in MONITORED_AGENT_KINDS:
        return None
    for line in reversed((pane_text or "").splitlines()):
        if normalized_kind == "claude":
            match = _CLAUDE_STATUS_RE.match(line)
            if match:
                launch_model, note_model = _CLAUDE_MODELS.get(
                    " ".join(match.group("label").lower().split()),
                    ("", ""),
                )
                if launch_model:
                    return ObservedAgentModel(normalized_kind, launch_model, note_model)
            continue
        if normalized_kind == "opencode":
            match = _OPENCODE_STATUS_RE.match(line)
            if match:
                model = _opencode_model_id(match.group("label"))
                if model:
                    return ObservedAgentModel(normalized_kind, model, model)
        match = _GENERIC_STATUS_RE.match(line) or _LABELED_MODEL_RE.match(line)
        if match:
            model = match.group("model")
            return ObservedAgentModel(normalized_kind, model, model)
    return None
