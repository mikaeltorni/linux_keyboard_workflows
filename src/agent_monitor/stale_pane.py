"""Stale/blocked agent pane text patterns published by Agent Command Center."""

from __future__ import annotations

import re
import sys

from .status import AgentRunPhase

# Grok/Codex capacity and usage-limit messages that mean the run is blocked.
_STOPPED_PANE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"selected model is at capacity", re.IGNORECASE),
    re.compile(r"stop and wait for limit to reset", re.IGNORECASE),
)
_INTERRUPTED_PANE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"conversation interrupted", re.IGNORECASE),
)
# Agent input prompt / text-box markers (Grok Build, Codex, Claude TUIs).
# Keep in sync with live-text-box draft scanning below — all supported CLIs
# use one of these glyphs on the live prompt line in pane captures. Grok's
# boxed input may prefix the glyph with a box-drawing bar (``│ ❯ …``).
TEXT_BOX_PROMPT_MARKERS = ("›", "❯", ">")
_TEXT_BOX_LINE_RE = re.compile(r"^(?:[│┃]\s*)?([›❯>])\s*")
# --- Ghost/placeholder text in an empty prompt box -------------------------
# Agent CLIs draw a hint inside the *empty* input box (Grok: ``Build
# anything``). With ``capture-pane -p`` the colour is stripped, so the hint is
# indistinguishable from typed input and the pane is misread as ``DRAFT``.
# ``capture-pane -e`` keeps the SGR colour, which is the only reliable signal:
# placeholders render in the dark half of the xterm-256 greyscale ramp
# (232-243) or with the SGR faint attribute, while real input uses a bright or
# default foreground.
_SGR_RE = re.compile(r"\x1b\[([0-9;:?]*)([@-~])")
_DIM_GREY_MIN = 232
_DIM_GREY_MAX = 243
# Box-drawing/prompt glyphs are themselves dim; they are chrome, never a hint,
# and must survive blanking so border detection keeps working.
_BOX_CHROME_CHARS = frozenset("│┃╭╮╯╰┌┐┘└─━═┆┄┈ \t") | frozenset(
    TEXT_BOX_PROMPT_MARKERS
)
# Fallback for captures taken without colour (recorded panes, other callers).
_KNOWN_PLACEHOLDER_BODIES = frozenset(
    {
        "build anything",  # Grok
        "how can i help you today?",  # Grok alternate
    }
)
# Claude Code's session-goal status line, e.g. "◎ /goal active (19m)". It is
# right-aligned, so the match ignores leading padding but still anchors on the
# line start plus the ◎ glyph and the parenthesised age.
_GOAL_STATUS_LINE_RE = re.compile(
    r"^[^\S\n]*◎[^\S\n]*/goal[^\S\n]+active[^\S\n]*\(",
    re.MULTILINE,
)
# With a custom statusline, Claude paints the glyph at the end of that row
# instead. Only the footer below the input box's closing rule may match, so
# transcript and draft copies of such a row do not count.
_INPUT_BOX_RULE_RE = re.compile(r"^[^\S\n]*─{10,}[^\S\n]*$", re.MULTILINE)
_SHARED_GOAL_STATUS_RE = re.compile(r"[^\S\n]◎[^\S\n]*/goal[^\S\n]+active[^\S\n]*\(")


def _sgr_is_dim(params: str) -> bool:
    """Return whether one SGR parameter string selects placeholder styling.

    Args:
        params: Raw parameters of a CSI ``m`` sequence, e.g. ``"38;5;239"``.

    Returns:
        ``True`` for the faint attribute or a dark-greyscale 256-colour
        foreground, which is how agent CLIs render ghost text.
    """
    fields = [f for f in re.split(r"[;:]", params) if f != ""]
    if fields == ["2"]:
        return True
    for index in range(len(fields) - 2):
        if fields[index] == "38" and fields[index + 1] == "5":
            try:
                colour = int(fields[index + 2])
            except ValueError:
                return False
            return _DIM_GREY_MIN <= colour <= _DIM_GREY_MAX
    return False


def _blank_dim_placeholder_runs(styled_line: str) -> str:
    """Blank dim-styled ghost text on one styled prompt line.

    Chrome (borders, prompt glyph, whitespace) is preserved even though it is
    dim; only dim runs carrying other characters are treated as placeholder.

    Args:
        styled_line: One captured line, including SGR escape sequences.

    Returns:
        The line with placeholder runs replaced by spaces, styling intact.
    """
    out: list[str] = []
    dim = False
    position = 0
    for match in _SGR_RE.finditer(styled_line):
        run = styled_line[position : match.start()]
        if run:
            out.append(
                " " * len(run)
                if dim and any(ch not in _BOX_CHROME_CHARS for ch in run)
                else run
            )
        if match.group(2) == "m":
            dim = _sgr_is_dim(match.group(1))
        out.append(match.group(0))
        position = match.end()
    tail = styled_line[position:]
    if tail:
        out.append(
            " " * len(tail)
            if dim and any(ch not in _BOX_CHROME_CHARS for ch in tail)
            else tail
        )
    return "".join(out)


def strip_pane_styling(styled_text: str) -> str:
    """Convert a styled pane capture to the plain text the monitor expects.

    Ghost text inside the live input box is blanked using its dim colour
    before the escapes are removed, so an empty box reads as empty. Output is
    byte-identical to ``capture-pane -p`` (modulo trailing spaces, which every
    consumer already strips) for panes with no placeholder.

    Args:
        styled_text: Output of ``tmux capture-pane -e``.

    Returns:
        Plain pane text with placeholder hints removed.
    """
    lines: list[str] = []
    for styled_line in (styled_text or "").splitlines():
        plain = _SGR_RE.sub("", styled_line)
        if _TEXT_BOX_LINE_RE.match(plain.strip()):
            styled_line = _blank_dim_placeholder_runs(styled_line)
        lines.append(_SGR_RE.sub("", styled_line).rstrip())
    text = "\n".join(lines)
    return text + "\n" if styled_text.endswith("\n") and text else text
# Footer / chrome lines that may sit below (or just above) the text box.
_TRAILING_STATUS_CHROME_RE = re.compile(
    r"(?:"
    r"Context\s+\d+%\s+left|"
    r"^\s*(?:⚠\s*)?(?:Weekly|5h) limit(?: left)?:|"
    r"^\s*\? for shortcuts(?:\s+⚠\s*\d+ warnings? · f2 to view)?\s*$|"
    r"^\s*⚠\s*\d+ warnings? · f2 to view\s*$|"
    r"^\s*gpt-[\w.-]+\s+(?:low|medium|high|xhigh|max|ultra)\b.*$|"
    r"Goal achieved\s*\(|"
    r"bypass permissions|"
    r"Shift\+Tab:mode|"
    r"Ctrl\+x:shortcuts|"
    r"for agents|"
    r"^\s*─{8,}\s*$|"
    r"^\s*━{8,}\s*$|"
    r"^\s*[╭╮╯╰┌┐┘└][─━═\-╭╮╯╰┌┐┘└\s]*$|"
    # Box border carrying an inline label, e.g. Grok's closing edge
    # ``╰──── Grok 4.5 (high) · always-approve ─╯``. Draft lines start with a
    # vertical bar (``│ ❯ …``), never a corner, so this cannot eat real text.
    r"^\s*[╭╮╯╰┌┐┘└][─━═]{2,}.*[─━═]+\s*[╭╮╯╰┌┐┘└]?\s*$|"
    r"^→:expand\b"
    r")",
    re.IGNORECASE,
)
# Non-content notices that can sit between the interrupt banner and the prompt.
_PRE_PROMPT_STATUS_RE = re.compile(
    r"^\s*(?:•\s+You have \d+ usage limit resets? available\.|"
    r"(?:⚠\s*)?Heads up, you have less than \d+% of your (?:weekly|5h) limit left\.)",
    re.IGNORECASE,
)
_PANE_MAX_LINE_CHARS = 160
_CHAT_BULLET_PREFIX_RE = re.compile(r"^[•◆◇◈▪\-\*]\s")
_META_NARRATION_RE = re.compile(
    r"(?:Reason:|Evidence:|verifier|false positive|should have heard|"
    r"Re-ran|Fixed the|Audible verification)",
    re.IGNORECASE,
)


def _line_looks_like_status_ui(line: str) -> bool:
    """Return whether one pane line can be a real agent UI status message."""
    stripped = line.strip()
    if not stripped or len(stripped) > _PANE_MAX_LINE_CHARS:
        return False
    if re.match(r"^\d+\s+\S", stripped):
        return False
    if _CHAT_BULLET_PREFIX_RE.match(stripped):
        return False
    if _META_NARRATION_RE.search(stripped):
        return False
    if "we should make it STOPPED" in stripped:
        return False
    if re.search(r'stale like ["\']', stripped, re.IGNORECASE):
        return False
    if stripped.count('"') >= 2:
        return False
    return True


def _first_matching_line(
    pane_text: str,
    patterns: tuple[re.Pattern[str], ...],
) -> str | None:
    for line in (pane_text or "").splitlines():
        stripped = line.strip()
        if not _line_looks_like_status_ui(stripped):
            continue
        for pattern in patterns:
            if pattern.search(stripped):
                return stripped
    return None


# One "Key:action" cell of a shortcut legend, e.g. "Ctrl+x:shortcuts",
# "Shift+Tab:mode", "-:expand" or "↑↓:navigate".
_KEYBIND_SEGMENT = r"[\w+\-↑↓←→/ ]{1,20}:[\w \-+/]{1,24}"
_KEYBIND_LEGEND_RE = re.compile(
    rf"^{_KEYBIND_SEGMENT}(?:\s*[│|]\s*{_KEYBIND_SEGMENT})+$"
)


def is_keybinding_legend(line: str) -> bool:
    """Return whether *line* is a CLI keyboard-shortcut legend, not agent output.

    Grok and Claude paint a footer of ``Key:action`` cells under the input box,
    and they swap its contents when the selection mode changes (``Shift+Tab:mode``
    while typing versus ``-:expand │ Enter:open`` once a message is selected).
    That swap is pure chrome: it must never register as a pane write.

    Args:
        line: A single captured pane line, with or without surrounding space.

    Returns:
        True when the line is only shortcut cells separated by ``│``/``|``.
        A prose line that merely contains a colon needs at least two such cells
        to qualify, so "Note: merged on master" stays content.
    """
    stripped = line.strip()
    if not stripped:
        return False
    if _KEYBIND_LEGEND_RE.match(stripped):
        return True
    return "Ctrl+" in stripped and "│" in stripped


def _is_trailing_status_chrome(line: str) -> bool:
    """Return whether *line* is footer chrome that can sit under the text box."""
    stripped = line.strip()
    if not stripped:
        return True
    if _TRAILING_STATUS_CHROME_RE.search(stripped):
        return True
    # Pure horizontal rules / box borders used by Claude and Grok TUIs.
    if re.fullmatch(r"[─━═\-─]{8,}", stripped):
        return True
    # Model/stats footers: "gpt-… · Context … · … used"
    if stripped.count("·") >= 2 and re.search(
        r"(?:Context|tokens|used|always-approve|\bhigh\b|\bmedium\b|\blow\b)",
        stripped,
        re.IGNORECASE,
    ):
        return True
    # Claude-style model strip: "Opus 5 … · medium | 370k/1.0M | $28"
    if stripped.count("|") >= 2 and re.search(
        r"(?:/\$?\d|/1\.0M|context|\$\d|\bmedium\b|\bhigh\b|\blow\b|\+\d)",
        stripped,
        re.IGNORECASE,
    ):
        return True
    # Keyboard shortcut legends under Grok's input box.
    if is_keybinding_legend(stripped):
        return True
    return False


def _looks_like_agent_output_line(line: str) -> bool:
    """Return whether a line below a prompt is agent output, not draft wrap."""
    stripped = line.strip()
    if not stripped:
        return False
    if _CHAT_BULLET_PREFIX_RE.match(stripped):
        return True
    if _PRE_PROMPT_STATUS_RE.match(stripped):
        return True
    if re.match(r"^\s*✻\s", stripped) or re.match(r"^\s*◎\s", stripped):
        return True
    if re.match(r"^\s*•\s+(?:Working|Waiting|Continuing)\b", stripped, re.IGNORECASE):
        return True
    if re.match(r"^\s*■\s", stripped):
        return True
    return False


def _live_text_box_line_indices(lines: list[str]) -> tuple[int, int] | None:
    """Return inclusive ``(start, end)`` indices of the live input text box.

    Finds the bottom-most prompt glyph (``›`` / ``❯`` / ``>``) that still sits
    above only footer chrome and optional multi-line draft wrap. A prompt with
    agent/chat output beneath it is treated as a submitted historical prompt
    (mid-turn), not a live text box.

    Args:
        lines: Pane capture split into lines (``rstrip`` applied per line).

    Returns:
        Inclusive start/end indices of the live text box, or ``None`` when no
        live prompt glyph is present (for example mid-turn agent output).
    """
    # Skip trailing footer chrome to find the bottom content edge.
    bottom = len(lines) - 1
    while bottom >= 0:
        stripped = lines[bottom].strip()
        if not stripped or _is_trailing_status_chrome(stripped):
            bottom -= 1
            continue
        break
    if bottom < 0:
        return None

    # Locate the bottom-most text-box prompt at or above the content edge.
    prompt_index: int | None = None
    for index in range(bottom, -1, -1):
        stripped = lines[index].strip()
        if not stripped:
            # A blank above the bottom content ends the live region search;
            # prompts higher than that blank are historical.
            if index < bottom:
                break
            continue
        if _TEXT_BOX_LINE_RE.match(stripped):
            prompt_index = index
            break
        if _looks_like_agent_output_line(stripped):
            # Agent output at the bottom means mid-turn; no live text box.
            return None
        # Non-prompt, non-agent line: may be multi-line draft wrap; keep
        # scanning upward for the prompt glyph.
        continue
    if prompt_index is None:
        return None

    # Agent/chat content between the prompt and the bottom edge means the
    # prompt was already submitted (historical).
    for index in range(prompt_index + 1, bottom + 1):
        if _looks_like_agent_output_line(lines[index]):
            return None

    return prompt_index, bottom


def live_text_box_draft_text(pane_text: str) -> str:
    """Return the live input text-box draft body, without the prompt glyph.

    Shared by phase resolution (``DRAFT`` vs ``DONE``) and activity
    fingerprinting. Multi-line drafts that continue after the prompt line are
    included. Whitespace-only boxes yield ``""``.

    Args:
        pane_text: Raw tmux pane capture, typically including the bottom prompt.

    Returns:
        Stripped draft text, or ``""`` when the box is empty or absent.
    """
    lines = [ln.rstrip() for ln in (pane_text or "").splitlines()]
    region = _live_text_box_line_indices(lines)
    if region is None:
        return ""
    start, end = region
    parts: list[str] = []
    for index in range(start, end + 1):
        stripped = lines[index].strip()
        if not stripped or _is_trailing_status_chrome(stripped):
            continue
        match = _TEXT_BOX_LINE_RE.match(stripped)
        if match:
            # Drop the prompt glyph (and optional box bar); keep draft body.
            body = stripped[match.end() :]
        else:
            body = stripped
        # Grok boxed inputs pad the draft and close with a trailing ``│``.
        body = re.sub(r"\s*│\s*$", "", body).rstrip()
        if body:
            parts.append(body)
    # Unicode NBSP / thin spaces after an empty Claude/Grok glyph are not draft.
    draft = "\n".join(parts).strip()
    # Captures taken without colour cannot use the dim-styling signal, so fall
    # back to the known ghost hints; an untouched box must never read as draft.
    if draft.casefold() in _KNOWN_PLACEHOLDER_BODIES:
        return ""
    return draft


def live_text_box_has_draft(pane_text: str) -> bool:
    """Return whether the live input text box holds non-whitespace draft text.

    Args:
        pane_text: Raw tmux pane capture used for phase and activity inference.

    Returns:
        ``True`` when the bottom-most prompt box contains draft text.
    """
    return bool(live_text_box_draft_text(pane_text))


def pane_has_active_goal(pane_text: str) -> bool:
    """Return whether the pane shows the ``/goal`` Stop-hook status.

    Claude Code paints ``◎ /goal active (19m)`` on its own right-aligned line,
    or at the end of the custom statusline row, while a session goal is armed.

    Parameters: pane_text - raw tmux pane capture for the run's session.
    Returns: True when a goal is currently active in that pane.
    """
    print(f"pane_text=<{len(pane_text or '')} chars>", file=sys.stderr)
    text = strip_pane_styling(pane_text) if pane_text else ""
    active = bool(_GOAL_STATUS_LINE_RE.search(text))
    if text and not active:
        rules = list(_INPUT_BOX_RULE_RE.finditer(text))
        active = bool(rules and _SHARED_GOAL_STATUS_RE.search(text, rules[-1].end()))
    print(active, file=sys.stderr)
    return active


# Harness welcome banners reuse the thinking glyph (``✻ Welcome to Claude
# Code!``), so they must not count as agent output during startup.
_WELCOME_BANNER_RE = re.compile(r"^[✻✳✽◎*]?\s*Welcome to\b", re.IGNORECASE)


def pane_shows_agent_output(pane_text: str) -> bool:
    """Return whether the pane contains any agent output, anywhere.

    Distinguishes a harness that is doing something (chat bullets, thinking
    glyphs, ``• Working…`` status lines) from a terminal that is merely
    starting up: a shell prompt, the launcher command, or the welcome splash
    all render before any run exists.

    Args:
        pane_text: Raw tmux pane capture for the run's session.

    Returns:
        ``True`` when at least one line looks like agent output.
    """
    if not pane_text:
        return False
    return any(
        _looks_like_agent_output_line(line) and not _WELCOME_BANNER_RE.match(line.strip())
        for line in strip_pane_styling(pane_text).splitlines()
    )


def live_text_box_present(pane_text: str) -> bool:
    """Return whether a live input prompt box is visible in the pane capture.

    Mid-turn agent output (no prompt glyph above chrome) returns ``False``.
    An empty ``›`` / ``❯`` / ``>`` prompt still returns ``True``.

    Args:
        pane_text: Raw tmux pane capture used for phase inference.

    Returns:
        ``True`` when the live text box (empty or with draft) is present.
    """
    lines = [ln.rstrip() for ln in (pane_text or "").splitlines()]
    return _live_text_box_line_indices(lines) is not None


def strip_live_text_box_draft(pane_text: str) -> str:
    """Return pane text with live text-box draft normalized to an empty prompt.

    Empty and non-empty drafts produce the same residual content so pure typing
    does not look like agent pane activity in fingerprints. Historical prompts
    above the live box are preserved.

    Args:
        pane_text: Raw tmux pane capture.

    Returns:
        Pane text with the live draft body removed (prompt glyph kept when present).
    """
    lines = [ln.rstrip() for ln in (pane_text or "").splitlines()]
    region = _live_text_box_line_indices(lines)
    if region is None:
        return pane_text or ""
    start, end = region
    prompt_glyph = ">"
    for index in range(start, end + 1):
        stripped = lines[index].strip()
        match = _TEXT_BOX_LINE_RE.match(stripped)
        if match:
            prompt_glyph = match.group(1)
            break
    # Keep a single empty prompt line so residual structure stays stable.
    new_lines = lines[:start] + [prompt_glyph] + lines[end + 1 :]
    return "\n".join(new_lines)


def _last_line_before_text_box(pane_text: str) -> str | None:
    """Return the last non-empty content line above the agent input text box.

    Walks upward from the pane bottom, skipping footer chrome, the newest text
    box prompt (``›`` / ``❯`` / ``>``), and pre-prompt status notices. The first
    remaining content line is the only candidate for a live interrupt banner —
    historical banners buried under newer assistant output are ignored.

    Args:
        pane_text: Raw tmux pane capture, typically including the bottom prompt.

    Returns:
        The stripped pre-prompt content line, or ``None`` when the pane has no
        usable content above the text box.
    """
    lines = [ln.rstrip() for ln in (pane_text or "").splitlines()]
    region = _live_text_box_line_indices(lines)
    if region is not None:
        start, _end = region
        search_from = start - 1
    else:
        search_from = len(lines) - 1
    for index in range(search_from, -1, -1):
        stripped = lines[index].strip()
        if not stripped:
            continue
        if _is_trailing_status_chrome(stripped):
            continue
        if _PRE_PROMPT_STATUS_RE.match(stripped):
            continue
        return stripped
    return None


def interrupted_pane_message(pane_text: str) -> str | None:
    """Return the conversation-interrupted banner only when it is pre-prompt.

    Historical interrupt banners remain in scrollback after the user continues.
    Only the last non-empty line before the text box may mark INTERRUPTED.

    Args:
        pane_text: Raw tmux pane capture used for ACC-published fallback.

    Returns:
        The matched interrupt line, or ``None`` when the banner is absent or
        buried above newer content.
    """
    candidate = _last_line_before_text_box(pane_text)
    if candidate is None or not _line_looks_like_status_ui(candidate):
        return None
    for pattern in _INTERRUPTED_PANE_PATTERNS:
        if pattern.search(candidate):
            return candidate
    return None


def stale_pane_message(pane_text: str) -> str | None:
    """Return the first matched stale-pane snippet, or ``None`` when the pane is clear."""
    return _first_matching_line(pane_text, _STOPPED_PANE_PATTERNS)


def agent_run_phase_from_tracker(agent: dict) -> str:
    """Return the ACC-published ``run_phase`` string when present."""
    return str(agent.get("run_phase") or "").strip().upper()


def resolve_blocked_run_phase(
    agent: dict,
    *,
    pane_text: str = "",
) -> AgentRunPhase | None:
    """Resolve current blocked UI while respecting newer native start evidence.

    Parameters: agent - ACC tracker record; pane_text - live capture for banner verification.
    Returns: blocked phase or None after resumed work.
    """
    print(f"agent={agent} pane_text={pane_text}")
    # Import at call time: mapper owns timestamp parsing and imports this
    # pane parser while loading its dispatch path.
    from .mapper import parse_iso_timestamp

    interrupted_at = parse_iso_timestamp(agent.get("interrupted_at") or agent.get("stopped_at"))
    started_at = parse_iso_timestamp(agent.get("active_started_at"))
    resumed = bool(interrupted_at and started_at and started_at > interrupted_at)
    published = agent_run_phase_from_tracker(agent)
    live_interrupted = interrupted_pane_message(pane_text) is not None
    native_interrupted = parse_iso_timestamp(agent.get("native_interrupted_at")) is not None
    result = None
    if not resumed and (native_interrupted or live_interrupted or (published == AgentRunPhase.INTERRUPTED.value and not pane_text)):
        result = AgentRunPhase.INTERRUPTED
    elif published == AgentRunPhase.STOPPED.value or stale_pane_message(pane_text) is not None:
        result = AgentRunPhase.STOPPED
    print(result)
    return result


def agent_is_stopped(
    agent: dict,
    *,
    pane_text: str = "",
) -> bool:
    """Return whether ACC (or pane fallback) reports a blocked STOPPED run."""
    return resolve_blocked_run_phase(agent, pane_text=pane_text) == AgentRunPhase.STOPPED
