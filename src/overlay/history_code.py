"""Parse fenced history text and carry exact copy contents through overlay rows."""
from __future__ import annotations

import base64
import binascii
import re
import textwrap

CODE_ROW_START = "\ue040"
CODE_ROW_END = "\ue041"


def parse_history_segments(text: str) -> list[tuple[bool, str, str]]:
    """Separate complete backtick fences from literal prose within one turn.

    Parameters: text - original single-turn transcript text.
    Returns: code flag, contents and language label for each segment.
    """
    print(f"text={text}")
    lines = text.splitlines(keepends=True)
    segments = []
    prose = []
    index = 0
    while index < len(lines):
        opening = re.fullmatch(r" {0,3}(`{3,})([^`\r\n]*)", lines[index].rstrip("\r\n"))
        closing = None
        if opening:
            closing = next((end for end in range(index + 1, len(lines))
                            if re.fullmatch(r" {0,3}`{" + str(len(opening[1])) + r",}[ \t]*",
                                            lines[end].rstrip("\r\n"))), None)
        if closing is None:
            prose.append(lines[index])
            index += 1
            continue
        if prose:
            segments.append((False, "".join(prose), ""))
            prose.clear()
        contents = "".join(lines[index + 1:closing])
        # The line ending immediately before the closing fence separates the
        # fence from its body. Additional blank lines belong to the contents.
        if contents.endswith("\r\n"):
            contents = contents[:-2]
        elif contents.endswith("\n"):
            contents = contents[:-1]
        segments.append((True, contents, opening[2].strip()))
        index = closing + 1
    if prose:
        segments.append((False, "".join(prose), ""))
    print(segments)
    return segments


def merge_history_code_segments(segments: list[tuple[bool, str, str]]) -> list[tuple[bool, str, str]]:
    """Join code chains separated only by whitespace within one transcript turn.

    Parameters: segments - parsed code/prose segments in source order.
    Returns: segments with adjacent code contents joined by a newline.
    """
    print(f"segments={segments}")
    result = []
    index = 0
    while index < len(segments):
        is_code, contents, language = segments[index]
        index += 1
        if is_code:
            labels = [language] if language else []
            while index < len(segments):
                next_index = index
                if not segments[next_index][0] and not segments[next_index][1].strip():
                    next_index += 1
                if next_index >= len(segments) or not segments[next_index][0]:
                    break
                _, following, label = segments[next_index]
                contents += "\n" + following
                if label and label not in labels:
                    labels.append(label)
                index = next_index + 1
            language = "/".join(labels)
        result.append((is_code, contents, language))
    print(result)
    return result


def frame_history_code(contents: str, language: str, width: int, prefix: str) -> list[str]:
    """Frame wrapped code while retaining its original clipboard payload.

    Parameters: contents - exact code body; language - fence label; width - row budget; prefix - visual indentation.
    Returns: framed rows with hidden copy metadata on every visible fragment.
    """
    print(f"contents={contents} language={language} width={width} prefix={prefix}")
    inner = max(1, width - len(prefix.expandtabs(8)) - 4)
    label = (language + " · " if language else "") + "click to copy"
    heading = label[:inner].ljust(inner, "─")
    payload = CODE_ROW_START + base64.b64encode(contents.encode("utf-8")).decode("ascii") + CODE_ROW_END
    rows = [prefix + "┌─" + heading + "─┐"]
    for line in contents.split("\n"):
        for part in textwrap.wrap(line.expandtabs(4), width=inner, replace_whitespace=False,
                                  drop_whitespace=False, break_on_hyphens=False) or [""]:
            rows.append(prefix + "│ " + part.ljust(inner) + " │")
    rows.append(prefix + "└─" + "─" * inner + "─┘")
    result = [payload + row for row in rows]
    print(result)
    return result


def render_history_lines(text: str, width: int, marker: str = "", prefix: str = "", merge_adjacent: bool = True) -> list[str]:
    """Render one transcript turn using prose wrapping and framed code.

    Parameters: text - raw transcript turn; width - row budget; marker - prose color marker; prefix - prose and code indentation; merge_adjacent - join consecutive code blocks.
    Returns: ordered display rows with copy payloads for complete code fences.
    """
    print(f"text={text} width={width} marker={marker} prefix={prefix} merge_adjacent={merge_adjacent}")
    rows = []
    segments = parse_history_segments(text)
    if merge_adjacent:
        segments = merge_history_code_segments(segments)
    for is_code, contents, language in segments:
        if is_code:
            rows.extend(frame_history_code(contents, language, width, prefix))
        else:
            for line in contents.splitlines() or [""]:
                wrapped = textwrap.wrap(line, width=max(1, width - len(prefix)),
                                        replace_whitespace=False, drop_whitespace=False,
                                        break_on_hyphens=False) or [""]
                rows.extend(marker + prefix + part for part in wrapped)
    result = rows or [marker + prefix]
    print(result)
    return result


def split_history_code_row(row: str) -> tuple[str, str | None]:
    """Decode reserved row metadata without interpreting its visible contents.

    Parameters: row - one display row, optionally carrying code-copy metadata.
    Returns: visible row text and exact code contents, or None for ordinary rows.
    """
    print(f"row={row}")
    result = (row, None)
    if row.startswith(CODE_ROW_START) and CODE_ROW_END in row:
        encoded, visible = row[1:].split(CODE_ROW_END, 1)
        try:
            contents = base64.b64decode(encoded, validate=True).decode("utf-8")
            result = (visible, contents)
        except (ValueError, binascii.Error, UnicodeDecodeError):
            pass
    print(result)
    return result
