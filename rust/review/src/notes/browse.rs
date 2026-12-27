//! Visible list sections and project footer.
use super::*;

/// Render the search field with a Unicode character offset.
/// Parameters: c - notes controller; f - display facade.
/// Returns: query row.
#[pyfunction]
pub fn render_search_box(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    let query = c.getattr("_search_query")?.extract::<String>()?;
    let offset = c.getattr("_search_caret")?.extract::<isize>()?.max(0) as usize;
    let byte = query
        .char_indices()
        .nth(offset)
        .map_or(query.len(), |(i, _)| i);
    let (left, right) = query.split_at(byte);
    let total = c.getattr("notes")?.len()?;
    let status = match (query.is_empty(), total) {
        (true, _) => "type to filter, esc/enter close".to_owned(),
        (_, 0) => "no matches".to_owned(),
        (_, 1) => "1 match".to_owned(),
        _ => format!("{total} matches"),
    };
    let text = format!(
        "{}🔎 {left}{}{right} ({status})",
        f.getattr("SEARCH_QUERY_MARKER")?,
        f.getattr("CARET")?
    );
    trace!("result=<private>");
    Ok(text)
}

/// Pack completion bars and optional counters under the graph.
/// Parameters: c - notes controller; f - display facade.
/// Returns: footer lines.
#[pyfunction]
pub fn render_completion_footer<'py>(c: &Obj<'py>, f: &Obj<'py>) -> PyResult<Lines<'py>> {
    trace!("c=<private> f=<module>");
    let py = c.py();
    let width = c.call_method0("_completion_max_line_chars")?;
    let rows = c.call_method0("_project_completion_rows")?;
    let graph = c.call_method0("_commit_graph_payload_line")?;
    let lines = PyList::empty(py);
    if graph.is_truthy()? {
        lines.append(&graph)?;
    }
    if rows.is_truthy()? {
        let options = [("graph_present", graph.is_truthy()?)].into_py_dict(py)?;
        let budget = f.call_method("completion_footer_status_budget", (&width,), Some(&options))?;
        let bars = f.call_method(
            "format_completion_footer",
            (&rows,),
            Some(&[("max_line_chars", budget)].into_py_dict(py)?),
        )?;
        let public = c.call_method0("_public_unpushed_total")?;
        let other = f.call_method1(
            "_nonpublic_unpushed_total",
            (c.call_method0("_local_unpushed_commit_total")?, &public),
        )?;
        let (mut done, mut total) = (0usize, 0usize);
        for row in rows.try_iter()? {
            let row = row?;
            done += row.get_item(4)?.extract::<usize>()?;
            total += row.get_item(5)?.extract::<usize>()?;
        }
        let cached = f.call_method0("cached_completion_footer_wrap_budget")?;
        let pack = if cached.is_truthy()? { cached } else { width };
        let budget = f.call_method("completion_footer_status_budget", (pack,), Some(&options))?;
        let block = f.call_method(
            "completion_footer_block_width",
            (&bars,),
            Some(&[("budget", budget)].into_py_dict(py)?),
        )?;
        let kwargs = [("total_done", done), ("total_total", total)].into_py_dict(py)?;
        kwargs.set_item("block_width", block)?;
        kwargs.set_item("public_unpushed_total", public)?;
        kwargs.set_item(
            "auto_push_disabled",
            c.call_method0("_notes_auto_push_disabled")?,
        )?;
        let header = f.call_method("format_completion_footer_header", (other,), Some(&kwargs))?;
        if !header.is_none() {
            lines.append(header)?;
        }
        lines.call_method1("extend", (bars,))?;
    }
    trace!("result=<private>");
    Ok(lines)
}

/// Append editor actions, search and footer after the visible rows.
/// Parameters: c - notes controller; lines - painted rows; end - visible end; total - list size; active - grouped list; history - archived list.
/// Returns: joined overlay.
fn finish(
    c: &Obj,
    lines: &Lines,
    end: usize,
    total: usize,
    active: bool,
    history: bool,
) -> PyResult<String> {
    trace!("c=<private> lines=<private> end={end} total={total} active={active} history={history}");
    let revealed = c.getattr("revealed")?.extract::<usize>()?;
    if end < revealed || revealed < total {
        lines.append("   ↓ more")?;
    }
    if active && !c.getattr("_chain_pick")?.is_none() {
        lines.append(c.call_method0("_chain_pick_hint")?)?;
    }
    let mode = c.getattr("mode")?.extract::<String>()?;
    let hint = match mode.as_str() {
        "text_edit" => Some("_text_edit_hint"),
        "deadline" => Some("_time_edit_hint"),
        "notify_before" => Some("_notify_before_edit_hint"),
        "event" => Some("_event_edit_hint"),
        "schedule" => Some("_schedule_edit_hint"),
        _ => None,
    };
    if let Some(action) = hint {
        lines.append(c.call_method0(action)?)?;
    }
    if active {
        lines.call_method1("extend", (c.call_method0("_render_completion_footer")?,))?;
    }
    if mode == "search" {
        lines.append(c.call_method0("_render_search_box")?)?;
    }
    c.call_method1("_append_view_footer", (lines, history))?;
    let text = PyString::new(c.py(), "\n")
        .call_method1("join", (lines,))?
        .extract()?;
    trace!("result=<private>");
    Ok(text)
}

/// Add expanded text and contextual edit controls.
/// Parameters: c - notes controller; lines - painted rows; index - unified index; history - archived list; active - include chain preview.
/// Returns: None.
fn details(c: &Obj, lines: &Lines, index: usize, history: bool, active: bool) -> PyResult<()> {
    trace!("c=<private> lines=<private> index={index} history={history} active={active}");
    c.call_method(
        "_append_multiline_affordance",
        (lines, index),
        Some(&[("is_history", history)].into_py_dict(c.py())?),
    )?;
    if active {
        c.call_method1("_append_chain_preview", (lines, index))?;
    }
    c.call_method1("_append_event_edit_help_panel", (lines, index))?;
    trace!("result=()");
    Ok(())
}

/// Paint daily and archived notes or delegate to the active timeline.
/// Parameters: c - notes controller; _f - display facade.
/// Returns: list overlay.
#[pyfunction]
pub fn render_view(c: &Obj, _f: &Obj) -> PyResult<String> {
    trace!("c=<private> _f=<module>");
    let kind = c.getattr("list_kind")?;
    let total = c.getattr("notes")?.len()?;
    let history = !kind.eq("daily")?;
    let text = if kind.eq("active")? {
        c.call_method1(
            "_with_event_timeline",
            (c.call_method0("_render_active_view")?,),
        )?
        .extract()?
    } else if total == 0 {
        c.call_method1("_empty_text", (history,))?.extract()?
    } else {
        let (start, end) = c.call_method0("_viewport")?.extract::<(usize, usize)>()?;
        let lines = PyList::new(c.py(), [c.call_method1("_header", (total, history))?])?;
        if start > 0 {
            lines.append("   ↑ more")?;
        }
        let kwargs = [("is_history", history)].into_py_dict(c.py())?;
        for index in start..end {
            lines.append(c.call_method("_render_note_row", (index,), Some(&kwargs))?)?;
            details(c, &lines, index, history, false)?;
        }
        finish(c, &lines, end, total, false, history)?
    };
    trace!("result=<private>");
    Ok(text)
}

/// Use the relationship table only if at least one blocked task has a parent.
/// Parameters: c - notes controller.
/// Returns: optional table with its header.
fn table<'py>(c: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<private>");
    let mut result = None;
    for item in c.getattr("blocked_entries")?.try_iter()? {
        if !item?.getattr("blocked_on")?.is_none() {
            let rows = c.call_method0("_blocked_relation_table")?;
            if rows.is_truthy()? {
                result = Some(rows);
            }
            break;
        }
    }
    trace!("result=<private>");
    Ok(result)
}

/// Paint one active section, keeping row positions in unified list coordinates.
/// Parameters: c - controller; f - facade; lines - display rows; section - list name; offset - first list position; count - section length; viewport - visible bounds.
/// Returns: None.
fn section(
    c: &Obj,
    f: &Obj,
    lines: &Lines,
    section: &str,
    offset: usize,
    count: usize,
    viewport: (usize, usize),
) -> PyResult<()> {
    trace!("c=<private> f=<module> lines=<private> section={section} offset={offset} count={count} viewport={viewport:?}");
    let (start, end) = viewport;
    let ip = section == "in_progress";
    let blocked = section == "blocked";
    let cursor = if c.call_method0("_cursor_section")?.eq(section)? {
        c.call_method0("_section_local_index")?.extract::<isize>()?
    } else if section == "todo" {
        0
    } else {
        -1
    };
    lines.append(c.call_method1(format!("_{section}_header").as_str(), (cursor, count))?)?;
    if count > 0 && start > offset && (!ip || start < count) {
        lines.append("   ↑ more")?;
    }
    let first = start.max(offset);
    let last = end.min(offset + count);
    let rows = if blocked { table(c)? } else { None };
    if let Some(rows) = &rows {
        if first < last {
            lines.append(rows.get_item(0)?)?;
        }
    }
    for index in first..last {
        if blocked
            && c.call_method1("_entry_at_unified_index", (index,))?
                .is_none()
        {
            continue;
        }
        let line = match &rows {
            Some(rows) => rows.get_item(index - offset + 1)?,
            None => c.call_method1("_chain_marked_row", (index,))?,
        };
        lines.append(line)?;
        details(c, lines, index, false, true)?;
        if ip
            && index + 1 < last
            && c.hasattr("_workspace_top_count")?
            && c.getattr("_workspace_top_count")?.eq(index + 1)?
        {
            lines.append(f.call_method0("workspace_top_rule")?)?;
        }
    }
    if ip {
        let bench = c.call_method0("_bench_footer_line")?;
        if !bench.is_none() {
            lines.append(bench)?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Paint four active sections or a filter-specific empty message.
/// Parameters: c - notes controller; f - display facade.
/// Returns: active list.
#[pyfunction]
pub fn render_active_view(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<module>");
    c.call_method0("_refresh_worktree_behind_scale")?;
    let groups = [
        (
            "in_progress",
            c.call_method0("_in_progress_count")?.extract::<usize>()?,
        ),
        ("scheduled", c.call_method0("_scheduled_count")?.extract()?),
        ("todo", c.getattr("entries")?.len()?),
        ("blocked", c.getattr("blocked_entries")?.len()?),
    ];
    let total = groups.iter().map(|(_, n)| n).sum::<usize>();
    let text = if total == 0 && !c.getattr("mode")?.eq("search")? {
        let label = c.call_method0("_active_filter_label")?;
        if label.is_truthy()? {
            format!("🔎 no notes matching {label} — press s to change the filter")
        } else {
            let empty = c.call_method1("_empty_text", (false,))?;
            let bench = c.call_method0("_bench_footer_line")?;
            if bench.is_none() {
                empty.to_string()
            } else {
                format!("{empty}\n{bench}")
            }
        }
    } else {
        let viewport = c.call_method0("_viewport")?.extract::<(usize, usize)>()?;
        let lines = PyList::empty(c.py());
        let mut offset = 0;
        for (name, count) in groups {
            section(c, f, &lines, name, offset, count, viewport)?;
            offset += count;
        }
        finish(c, &lines, viewport.1, total, true, false)?
    };
    trace!("result=<private>");
    Ok(text)
}
