"""Format configured phrase automation shortcuts for display."""

from .hotkey_binding import HotkeyBinding

# Fallback group label for bindings without an assigned group. Always printed
# last, after every named group.
UNCATEGORIZED_GROUP = "UNCATEGORIZED"


def _format_binding(binding: HotkeyBinding) -> str:
    """Render a single binding line."""
    if binding.project_name:
        return f"{binding.sequence} - {binding.project_name} - {binding.description}"
    return f"{binding.sequence} - {binding.description}"


def format_command_list(bindings: list[HotkeyBinding]) -> str:
    """Return bindings grouped for display.

    Grouping and ordering are entirely data-driven: a binding's ``group`` field
    assigns it to a named group, and named groups are printed in the order they
    first appear in the binding list (i.e. the configuration order). Within a
    named group bindings keep their configuration order, so the desired sequence
    is expressed in the config rather than hardcoded here. Bindings without a
    group fall into UNCATEGORIZED, which is always printed last and sorted by
    sequence (these are typically auto-generated project bindings).
    """
    lines = ["Available Phrase Automation Commands", "=" * 38]

    if not bindings:
        lines.append("(no commands configured)")
        return "\n".join(lines)

    # Preserve first-appearance order of named groups; collect ungrouped
    # bindings separately so they can be emitted last.
    grouped: dict[str, list[HotkeyBinding]] = {}
    uncategorized: list[HotkeyBinding] = []
    for binding in bindings:
        if binding.group:
            grouped.setdefault(binding.group, []).append(binding)
        else:
            uncategorized.append(binding)

    for group_name, group_bindings in grouped.items():
        lines.append("")
        lines.append(f"=== {group_name} ===")
        for binding in group_bindings:
            lines.append(_format_binding(binding))

    if uncategorized:
        lines.append("")
        lines.append(f"=== {UNCATEGORIZED_GROUP} ===")
        for binding in sorted(uncategorized, key=lambda b: b.sequence.casefold()):
            lines.append(_format_binding(binding))

    return "\n".join(lines)
