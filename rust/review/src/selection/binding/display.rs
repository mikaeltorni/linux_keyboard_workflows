//! Picker labels, completion highlights and matching navigation order.
use super::*;

/// Ignore the changing six-digit color when matching rendered rows.
/// Parameters: row - rendered line; marker - color prefix.
/// Returns: row content without the background.
fn identity<'a>(row: &'a str, marker: &str) -> &'a str {
    row.strip_prefix(marker)
        .and_then(|s| s.get(6..))
        .unwrap_or(row)
}

/// Highlight a bound note or a flashing completion.
/// Parameters: c - controller; index - note position; history - historical list; row - original text; marker - color prefix; clock - monotonic time callback.
/// Returns: decorated row.
#[pyfunction]
pub(super) fn acc_row(
    c: &Obj,
    index: isize,
    history: bool,
    row: String,
    marker: &str,
    clock: &Obj,
) -> PyResult<String> {
    if history {
        return Ok(row);
    }
    let entry = c.call_method1("_entry_at_unified_index", (index,))?;
    if !entry.is_truthy()? {
        return Ok(row);
    }
    let alert = alerts(c)?.call_method1("get", (entry.getattr("id")?,))?;
    let flash = alert.is_truthy()?;
    if !flash
        && !c
            .py()
            .import("builtins")?
            .call_method1("any", (current(&entry)?,))?
            .is_truthy()?
    {
        return Ok(row);
    }
    let mut name = if flash {
        alert
            .get_item(1)?
            .extract::<Option<String>>()?
            .unwrap_or_default()
    } else {
        String::new()
    };
    for key in [
        "watched_acc_session_name",
        "watched_acc_tmux_name",
        "watched_acc_key",
    ] {
        if !name.is_empty() {
            break;
        }
        name = entry
            .getattr(key)?
            .extract::<Option<String>>()?
            .unwrap_or_default();
    }
    let (color, symbol) = if flash {
        let even = (clock.call0()?.extract::<f64>()? * 2.) as u64 % 2 == 0;
        (if even { "653316" } else { "38230f" }, "!")
    } else {
        ("38465b", "↗")
    };
    Ok(format!(
        "{marker}{color}{}\u{e090}{symbol} {name}\u{e091}",
        identity(&row, marker)
    ))
}

/// Partition the section indices without reordering notes within either group.
/// Parameters: c - controller.
/// Returns: promoted order or None without alerts.
#[pyfunction]
pub(super) fn acc_order(c: &Obj) -> PyResult<Option<Vec<usize>>> {
    let pending = alerts(c)?;
    if !pending.is_truthy()? {
        return Ok(None);
    }
    let mut first = Vec::new();
    let mut rest = Vec::new();
    for section in c.getattr("_SECTION_ORDER")?.try_iter()? {
        for entry in c
            .call_method1("_section_entries", (section?,))?
            .try_iter()?
        {
            let i = first.len() + rest.len();
            if pending.contains(entry?.getattr("id")?)? {
                first.push(i)
            } else {
                rest.push(i)
            }
        }
    }
    first.extend(rest);
    Ok(Some(first))
}

/// Move flashing rows above pinned notes, removing exactly one original each.
/// Parameters: c - controller; body - rendered view; marker - color prefix.
/// Returns: view in display order.
#[pyfunction]
pub(super) fn acc_promote(c: &Obj, body: String, marker: &str) -> PyResult<String> {
    let pending = alerts(c)?;
    if !pending.is_truthy()? {
        return Ok(body);
    }
    let mut lines: Vec<_> = body.split('\n').collect();
    let mut promoted = Vec::new();
    for index in 0..c.getattr("notes")?.len()? {
        let entry = c.call_method1("_entry_at_unified_index", (index,))?;
        if !entry.is_none() && pending.contains(entry.getattr("id")?)? {
            let row = c
                .call_method1("_chain_marked_row", (index,))?
                .extract::<String>()?;
            let key = identity(&row, marker);
            if let Some(i) = lines.iter().position(|line| identity(line, marker) == key) {
                lines.remove(i);
            }
            promoted.push(row);
        }
    }
    promoted.extend(lines.into_iter().map(str::to_owned));
    Ok(promoted.join("\n"))
}

/// Match only the most specific known identifier.
/// Parameters: ids - original binding; row - candidate.
/// Returns: whether this candidate is already bound.
fn selected(ids: &Obj, row: &Obj) -> PyResult<bool> {
    for (i, key) in ["session_id", "tmux_name", "key"].iter().enumerate() {
        let id = ids.get_item(i)?;
        if id.is_truthy()? {
            return id.eq(row.getattr(*key)?);
        }
    }
    Ok(false)
}

/// Resolve the provider short name and ask the existing badge formatter.
/// Parameters: display - overlay callbacks; row - candidate.
/// Returns: badge or empty text.
fn badge(display: &Obj, row: &Obj) -> PyResult<String> {
    let mut harness = row.getattr("harness")?.extract::<String>()?;
    let model = row.getattr("model")?.extract::<String>()?;
    if model.is_empty() && harness.is_empty() {
        return Ok(String::new());
    }
    if harness.is_empty() {
        let kind = row.getattr("kind")?.extract::<String>()?;
        harness = match kind.to_lowercase().as_str() {
            "codex" => "ca",
            "claude" => "cca",
            "grok" => "ga",
            "qwen" => "qa",
            _ => &kind,
        }
        .to_owned();
    }
    let effort = row.getattr("effort")?.extract::<String>()?;
    display
        .call_method1(
            "build_agent_config_badge",
            (
                harness,
                (!model.is_empty()).then_some(model),
                (!effort.is_empty()).then_some(effort),
            ),
        )?
        .extract()
}

/// Build a session line with priority and model ahead of long task text.
/// Parameters: display - overlay callbacks; row - candidate; focus - highlighted; bound - current association.
/// Returns: rendered line.
fn label(display: &Obj, row: &Obj, focus: bool, bound: bool) -> PyResult<String> {
    let field = |key: &str| row.getattr(key)?.extract::<String>();
    let priority = field("priority")?;
    let mut line = display
        .getattr("PRIORITY_ROW_MARKERS")?
        .call_method1("get", (&priority, ""))?
        .extract::<String>()?;
    line.push_str(if focus { "▶ " } else { "  " });
    let mut details = Vec::new();
    if !priority.is_empty() {
        details.push(format!("[{}]", priority.to_uppercase()))
    }
    let config = badge(display, row)?;
    if !config.is_empty() {
        details.push(config)
    }
    let phase = field("phase")?;
    if !phase.is_empty() {
        details.push(format!("[{phase}]"))
    }
    if !details.is_empty() {
        line.push_str(&details.join(" "));
        line.push_str("  ")
    }
    if bound {
        line.push_str("✓ ")
    }
    let name = field("name")?;
    line.push_str(&name);
    let project = field("project")?;
    let note = field("note_text")?;
    if !project.is_empty() {
        line.push_str(&format!("  · {project}"))
    }
    if !note.is_empty() && note != name {
        line.push_str(if project.is_empty() { "  · " } else { " · " });
        line.push_str(&note);
    }
    let mut id = field("tmux_name")?;
    if id.is_empty() {
        id = field("key")?
    }
    Ok(format!("{line}  [{id}]"))
}

/// Render loading, empty and populated picker states.
/// Parameters: pending - picker; display - overlay callbacks.
/// Returns: complete picker.
#[pyfunction]
pub(super) fn acc_picker(pending: &Obj, display: &Obj) -> PyResult<String> {
    let mut lines = vec!["Bind note to ACC session".to_owned()];
    let rows = pending.get_item("candidates")?;
    if pending.get_item("loading")?.is_truthy()? {
        lines.push("  Loading sessions…".into())
    } else if !rows.is_truthy()? {
        lines.push("  No visible ACC sessions".into())
    }
    for (i, row) in rows.try_iter()?.enumerate() {
        let row = row?;
        lines.push(label(
            display,
            &row,
            pending.get_item("cursor")?.eq(i)?,
            selected(&pending.get_item("current")?, &row)?,
        )?);
    }
    lines.push("↑/↓ choose  Enter bind  Esc cancel".into());
    Ok(lines.join("\n"))
}
