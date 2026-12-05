"""Attention-event classification borrowed from TTS notify hook taxonomy."""

from __future__ import annotations

from typing import Any

# Claude emits a recurring idle Notification ~60s after a turn ends; it is not a
# genuine clarification request (see linux_codex_claude_code_tts_announcements).
IDLE_NOTIFICATION_MARKER = "waiting for your input"

CLINE_ATTENTION_TOOL = "ask_question"

CLINE_CLARIFY_HOOK_EVENTS = frozenset({"PreToolUse", "tool_call"})

GROK_ATTENTION_EVENTS = frozenset({"approval_required"})


def normalize_text(value: str | None) -> str:
    """Collapse whitespace in hook message text."""
    return " ".join((value or "").split())


def is_idle_claude_notification(event: str, message: str) -> bool:
    """Return whether a Claude Notification is the benign idle timeout."""
    if event != "Notification":
        return False
    return IDLE_NOTIFICATION_MARKER in normalize_text(message).casefold()


def is_claude_attention_event(event: str, message: str = "") -> bool:
    """Return whether a Claude hook event requires user input."""
    if event == "PermissionRequest":
        return True
    if event == "Notification" and not is_idle_claude_notification(event, message):
        return True
    return False


def is_codex_attention_payload(payload: dict[str, Any]) -> bool:
    """Return whether a Codex notify payload is a permission / attention event."""
    event_type = normalize_text(str(payload.get("type", "")))
    if event_type == "PermissionRequest":
        return True
    hook_event = normalize_text(str(payload.get("hook_event_name", "")))
    if hook_event == "PermissionRequest":
        return True
    return False


def synthesize_cline_clarify_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Complete a Cline notify.log payload after a paired ``clarify`` fired.

    TTS logs only ``Cline event=tool_call`` (no tool name). The installed
    PreToolUse hook invokes clarify solely for ``ask_question``, so a following
    ``tracker ok … clarify`` line is treated as that tool.
    """
    event = normalize_text(str(payload.get("hookName", "")))
    if event not in CLINE_CLARIFY_HOOK_EVENTS:
        return payload
    tool_call = payload.get("tool_call") or {}
    if isinstance(tool_call, dict) and normalize_text(str(tool_call.get("name", ""))) == CLINE_ATTENTION_TOOL:
        return payload
    return {**payload, "tool_call": {"name": CLINE_ATTENTION_TOOL}}


def is_cline_attention_payload(payload: dict[str, Any]) -> bool:
    """Return whether a Cline hook payload is the ask_question attention path."""
    event = normalize_text(str(payload.get("hookName", "")))
    if event not in {"PreToolUse", "tool_call"}:
        return False
    tool_call = payload.get("tool_call") or {}
    if not isinstance(tool_call, dict):
        return False
    return normalize_text(str(tool_call.get("name", ""))) == CLINE_ATTENTION_TOOL


def is_grok_attention_event(event: str) -> bool:
    """Return whether a Grok ``GROK_EVENT`` value means approval is required."""
    return normalize_text(event).casefold() in GROK_ATTENTION_EVENTS


def classify_attention_payload(payload: dict[str, Any]) -> bool:
    """Return whether an arbitrary hook JSON payload counts as attention.

    Supports Codex argv JSON, Claude ``hook_event_name`` payloads, Cline
    ``hookName`` payloads, and Grok-style env dicts passed as plain mappings.
    """
    if not payload:
        return False
    if "hookName" in payload:
        return is_cline_attention_payload(payload)
    if "hook_event_name" in payload:
        event = str(payload.get("hook_event_name", ""))
        message = str(payload.get("message", ""))
        if is_codex_attention_payload(payload):
            return True
        return is_claude_attention_event(event, message)
    if is_codex_attention_payload(payload):
        return True
    grok_event = normalize_text(str(payload.get("GROK_EVENT", "")))
    if grok_event and is_grok_attention_event(grok_event):
        return True
    return False