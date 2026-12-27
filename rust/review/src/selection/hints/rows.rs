use super::*;

/// Resolve live agent metadata and format the configured badge.
/// Parameters: api - rendering callbacks; c - controller; entry - optional note.
/// Returns: badge or empty text.
#[pyfunction]
pub(super) fn notes_agent_config_badge(api: &Obj, c: &Obj, entry: &Obj) -> PyResult<String> {
    if entry.is_none() || !entry.getattr("agent_harness")?.is_truthy()? {
        return Ok(String::new());
    }
    let harness = entry.getattr("agent_harness")?;
    let live = c.call_method1("_live_agent_model_for_entry", (entry,))?;
    let model = if live.is_truthy()? {
        live
    } else {
        entry.getattr("agent_model")?
    };
    let pair = c.call_method1(
        "_resolved_agent_metadata",
        (&harness, model, entry.getattr("agent_effort")?),
    )?;
    api.call_method1(
        "build_agent_config_badge",
        (
            harness,
            pair.get_item(0)?,
            pair.get_item(1)?,
            c.call_method1("_effective_codex_instance", (entry,))?,
        ),
    )?
    .extract()
}

/// Find the longest fitting Unicode prefix using the overlay's display widths.
/// Parameters: api - rendering callbacks; text - plain label; width - available columns.
/// Returns: fitted label.
#[pyfunction]
pub(super) fn notes_truncate_column_cell(api: &Obj, text: &str, width: i64) -> PyResult<String> {
    let measure = |s: &str| {
        api.call_method1("text_display_width", (s,))?
            .extract::<i64>()
    };
    if measure(text)? <= width {
        return Ok(text.into());
    }
    let budget = (width - 1).max(1);
    let mut offsets: Vec<_> = text.char_indices().map(|(i, _)| i).collect();
    offsets.push(text.len());
    let (mut low, mut high) = (0, offsets.len() - 1);
    while low < high {
        let mid = (low + high).div_ceil(2);
        if measure(&text[..offsets[mid]])? <= budget {
            low = mid;
        } else {
            high = mid - 1;
        }
    }
    Ok(format!("{}…", text[..offsets[low]].trim_end()))
}

/// Render the full active row, including any editor caret.
/// Parameters: c - controller; index - unified index.
/// Returns: formatted note row.
fn active_row(c: &Obj, index: i64) -> PyResult<String> {
    let kwargs = PyDict::new(c.py());
    kwargs.set_item("is_history", false)?;
    c.call_method("_render_note_row", (index,), Some(&kwargs))?
        .extract()
}

/// Decorate the task column unless it contains a live editor.
/// Parameters: api - rendering callbacks; c - controller; index - unified index; entry - blocked note; width - column width.
/// Returns: task cell.
fn task(api: &Obj, c: &Obj, index: i64, entry: &Obj, width: i64) -> PyResult<String> {
    let selected = c.getattr("cursor")?.eq(index)?;
    if selected
        && matches!(
            c.getattr("mode")?.extract::<String>()?.as_str(),
            "text_edit" | "deadline" | "notify_before" | "event" | "schedule"
        )
    {
        return active_row(c, index);
    }
    let mut label = String::from(if selected { "▶ " } else { "  " });
    let id = entry.getattr("id")?;
    if c.getattr("_marked_ids")?.contains(&id)? {
        label.push_str("☑ ");
    }
    let picked = c.getattr("_chain_pick")?;
    if !picked.is_none() && id.eq(picked.getattr("id")?)? {
        label.push_str("⛓ ");
    }
    let title = c.call_method1("_agent_title_for_entry", (entry,))?;
    if title.is_truthy()? {
        label.push_str(&format!("{title} "));
    }
    label.push_str(
        &api.call_method1("note_first_line", (entry.getattr("text")?,))?
            .extract::<String>()?,
    );
    c.call_method1("_truncate_column_cell", (label, width))?
        .extract()
}

/// Align waiting tasks and their dependencies in display columns.
/// Parameters: api - rendering callbacks; c - controller.
/// Returns: packed table rows.
#[pyfunction]
pub(super) fn notes_blocked_relation_table<'py>(
    api: &Obj<'py>,
    c: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    let width = ((c
        .call_method0("_completion_max_line_chars")?
        .extract::<i64>()?
        - 5)
        / 2)
    .max(12);
    let cells = PyList::new(c.py(), ["WAITING TASK", "│", "STARTS AFTER"])?;
    let start = c.call_method0("_in_progress_count")?.extract::<i64>()?
        + c.call_method0("_scheduled_count")?.extract::<i64>()?
        + c.getattr("entries")?.len()? as i64;
    let visible = PyDict::new(c.py());
    for (field, _) in BLOCKS {
        for row in c.getattr(field)?.try_iter()? {
            let row = row?;
            visible.set_item(row.getattr("id")?, row)?;
        }
    }
    for (offset, entry) in c.getattr("blocked_entries")?.try_iter()?.enumerate() {
        let entry = entry?;
        cells.append(task(api, c, start + offset as i64, &entry, width)?)?;
        cells.append("│")?;
        let id = entry.getattr("blocked_on")?;
        let key = if id.is_truthy()? {
            id.extract::<String>()?
        } else {
            String::new()
        };
        let dependency = match visible.get_item(key)? {
            Some(parent) => api
                .call_method1("note_first_line", (parent.getattr("text")?,))?
                .extract::<String>()?,
            None if id.is_none() => "Manually blocked".into(),
            None => "Hidden dependency".into(),
        };
        cells.append(c.call_method1("_truncate_column_cell", (dependency, width))?)?;
    }
    let kwargs = PyDict::new(c.py());
    kwargs.set_item("columns", 3)?;
    kwargs.set_item("gutter", 2)?;
    api.call_method("pack_display_columns", (cells,), Some(&kwargs))
}

/// Check whether the hovered note is the picked chain source.
/// Parameters: c - controller; picked - chain source; index - unified row.
/// Returns: true when the source and row match.
fn same_note(c: &Obj, picked: &Obj, index: i64) -> PyResult<bool> {
    let entry = c.call_method1("_entry_at_unified_index", (index,))?;
    Ok(!entry.is_none() && entry.getattr("id")?.eq(picked.getattr("id")?)?)
}

/// Mark the picked note in the active list.
/// Parameters: c - controller; index - unified row.
/// Returns: rendered row.
#[pyfunction]
pub(super) fn notes_chain_marked_row(c: &Obj, index: i64) -> PyResult<String> {
    let mut row = active_row(c, index)?;
    let picked = c.getattr("_chain_pick")?;
    if !picked.is_none() && same_note(c, &picked, index)? {
        row.push_str("  ⛓·picked up");
    }
    Ok(row)
}

/// Show the pending chain beneath the selected row.
/// Parameters: api - rendering callbacks; c - controller; lines - output rows; index - unified row.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_append_chain_preview(
    api: &Obj,
    c: &Obj,
    lines: &Obj,
    index: i64,
) -> PyResult<()> {
    let picked = c.getattr("_chain_pick")?;
    if !picked.is_none() && c.getattr("cursor")?.eq(index)? {
        let mut text = api
            .call_method1("note_first_line", (picked.getattr("text")?,))?
            .extract::<String>()?;
        let limit = api
            .getattr("_CHAIN_PREVIEW_MAX_CHARS")?
            .extract::<usize>()?;
        if same_note(c, &picked, index)? {
            text = "(pick a different note to chain after)".into();
        } else if text.chars().count() > limit {
            text = text.chars().take(limit.saturating_sub(1)).collect();
            text.push('…');
        }
        lines.call_method1("append", (format!("       ⛓↳ {text}"),))?;
    }
    Ok(())
}
