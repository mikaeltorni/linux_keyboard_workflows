"""Tests for test_notes_display: misc2 scenarios (moved from tests/test_notes_display.py)."""

from tests.test_notes_display_support import *  # noqa: F401,F403
from tests.test_notes_display_support import _age_column, _age_start_px, _assert_project_rows_are_left_aligned_in_order, _commit_graph_counts, _footer_line_has_intact_project, _long_note, _measure_stub, _repack_footer_for_test, _split_age_pad  # noqa: F401



def test_many_projects_remain_left_aligned_and_ordered_before_the_graph():
    """Every project stays in order when the status footer wraps many rows."""
    from datetime import date

    from src.overlay.notes_display import (
        COMMIT_GRAPH_GRID_CHARS,
        commit_graph_payload,
        format_notes_overlay_text,
    )

    wrap_width = 474
    names = [f"project_{index:02d}_with_a_long_name" for index in range(23)]
    footer = format_completion_footer(
        [(index + 1, name, "0a141e", 50, 1, 2, 0) for index, name in enumerate(names)],
        max_line_chars=wrap_width,
    )
    payload = commit_graph_payload(_commit_graph_counts(date.today()))
    wrapped = format_notes_overlay_text("\n".join([payload, *footer]), wrap_width)
    graph_start = wrap_width - COMMIT_GRAPH_GRID_CHARS
    statuses = [
        notes_overlay_markup(line)[0][:graph_start]
        for line in wrapped.splitlines()
    ]
    _assert_project_rows_are_left_aligned_in_order(statuses, names)




def test_week_token_counter_headers_remain_plain_text():
    from datetime import date
    from src.overlay.notes_display import _commit_graph_lines
    lines = _commit_graph_lines({}, token_counts={"2026-09-07": 1_000_000},
                                weeks=2, end_date=date(2026, 9, 9))
    plain, markup = notes_overlay_markup(lines[0])
    assert plain.split() == ["37", "1.0M", "36", "0K"]
    assert "background" not in markup
    assert markup == plain




def test_prompt_history_counter_uses_a_distinct_protocol_marker():
    """History styling must not reuse another overlay feature's wire token."""
    from src.overlay import notes_display

    marker = notes_display.PROMPT_HISTORY_COUNTER_ROW_MARKER
    other_markers = {
        name: value for name, value in vars(notes_display).items()
        if name != 'PROMPT_HISTORY_COUNTER_ROW_MARKER'
        and name.endswith(('MARKER', 'END')) and isinstance(value, str)
    }
    assert marker not in other_markers.values(), other_markers




def test_acc_session_label_stays_at_right_edge_of_its_alert_row():
    """Keep a completion session label on the same row at the right edge.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    raw = "\ue010653316▶ dependent task\ue090! Research agent\ue091"
    rendered = format_notes_overlay_text(raw, 40)
    plain, markup = notes_overlay_markup(rendered)
    assert plain.count("\n") == 0
    assert plain.rstrip().endswith("! Research agent")
    assert "dependent" in plain
    assert "\ue090" not in rendered and "\ue091" not in rendered
    assert 'background="#3e203d"' in markup
    assert '! Research agent' in markup
    print(None)




def test_acc_session_popup_escapes_markup_and_keeps_long_note_on_one_line():
    """Keep a long note and untrusted session title safe in one alert row.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    raw = "\ue010653316▶ A long task that needs to be truncated in this row\ue090! <agent & session>\ue091"
    formatted = format_notes_overlay_text(raw, 40)
    plain, markup = notes_overlay_markup(formatted)
    assert "\n" not in plain
    assert plain.rstrip().endswith("! <agent & session>")
    assert "&lt;agent &amp; session&gt;" in markup
    assert "<agent & session>" not in markup
    print(None)
