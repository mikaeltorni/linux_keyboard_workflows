//! Worktree assignment, transfer and diff overlays.
use super::{projects::marker, *};

/// Share the worktree list across assignment and transfer screens.
/// Parameters: c - controller; f - facade; entry - active note; heading - screen name.
/// Returns: title, message and choices.
fn choices(c: &Obj, f: &Obj, entry: &Obj, heading: &str) -> PyResult<String> {
    trace!("c=<private> f=<display> entry=<private> heading={heading}");
    let (preview, current) = if entry.is_none() {
        (String::new(), None)
    } else {
        (
            f.call_method1("_one_line_preview", (entry.getattr("text")?, 40))?
                .to_string(),
            Some(entry.getattr("agent_worktree")?),
        )
    };
    let mut text = format!("{heading} — {preview}");
    let message = c.getattr("_worktree_message")?;
    if message.is_truthy()? {
        text.push_str(&format!("\n   {message}"));
    }
    let now = f
        .getattr("datetime")?
        .call_method1("now", (f.getattr("timezone")?.getattr("utc")?,))?
        .call_method0("timestamp")?;
    for (i, row) in c.getattr("_worktree_choices")?.try_iter()?.enumerate() {
        let row = row?;
        let path = row.get_item(0)?;
        let label = display_or(&row.get_item(1)?, "(detached)")?;
        let focus = marker(c.getattr("_worktree_cursor")?.eq(i)?);
        let assigned = if current
            .as_ref()
            .map(|x| x.eq(&path))
            .transpose()?
            .unwrap_or(false)
        {
            " ✓"
        } else {
            ""
        };
        let age = c.call_method1("_worktree_age_label", (row.get_item(2)?, &now))?;
        let name = f
            .getattr("os")?
            .getattr("path")?
            .call_method1("basename", (path,))?;
        text.push_str(&format!("\n{focus}{name} [{label}, {age}]{assigned}"));
    }
    trace!("result=<private>");
    Ok(text)
}

/// Display assignment options for the selected note.
/// Parameters: c - controller; f - display facade.
/// Returns: worktree chooser.
#[pyfunction]
pub fn render_note_worktree(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let entry = c.call_method1("_entry_at_unified_index", (c.getattr("cursor")?,))?;
    let mut text = choices(c, f, &entry, "⎇ WIP worktree")?;
    let hint = f.call_method1(
        "_join_hint_segments",
        ("↑↓-move", "→/enter-assign", "del-clear", "←/esc-back"),
    )?;
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Describe transfer configuration and context budgets.
/// Parameters: c - controller; f - facade; entry - note; editor - transfer prompt.
/// Returns: transcript details and context bars.
fn budgets(c: &Obj, f: &Obj, entry: &Obj, editor: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display> entry=<private> editor=<private>");
    let mode = if c.getattr("_transfer_compact")?.is_truthy()? {
        "COMPACT"
    } else {
        "FULL"
    };
    let mut text = format!(
        "\ntranscript: {mode}  ({} toggles)",
        f.getattr("TRANSFER_COMPACT_KEY_LABEL")?
    );
    let free = f.call_method1("estimate_transfer_tokens", (editor.getattr("buffer")?,))?;
    let estimate = c.getattr("_transfer_token_estimate")?;
    let tokens = if estimate.is_truthy()? {
        estimate
    } else {
        free
    };
    let mut config = Vec::new();
    let mut models = Vec::new();
    for (key, default) in [
        ("agent_harness", "no harness"),
        ("agent_model", "default model"),
        ("agent_effort", "default effort"),
    ] {
        let mut field = default.to_string();
        if !entry.is_none() {
            let value = entry.getattr(key)?;
            if value.is_truthy()? {
                field = value.to_string();
                if key == "agent_model" {
                    models.push(field.clone());
                }
            }
        }
        config.push(field);
    }
    text.push_str(&format!(
        "\nagent: {}  (Alt+K/L model · Alt+,/. effort)\nest. tokens: {tokens}",
        config.join(" · ")
    ));
    for fallback in ["gpt-5.5", "opus-5", "grok-4.7"] {
        if !models.iter().any(|m| m == fallback) {
            models.push(fallback.into());
        }
    }
    for model in models {
        let window = f.call_method1("model_context_window", (&model,))?;
        let bar = f.call_method1("context_fill_bar", (&tokens, window))?;
        text.push_str(&format!("\n  {model}: {bar}"));
    }
    trace!("result=<private>");
    Ok(text)
}

/// Show assignment or continued work with a prompt.
/// Parameters: c - controller; f - display facade.
/// Returns: transfer screen.
#[pyfunction]
pub fn render_transfer(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let entry = c.call_method1(
        "_entry_by_id",
        (display_or(&c.getattr("_transfer_note_id")?, "")?,),
    )?;
    let active = c.getattr("_transfer_section")?.eq("in_progress")?;
    let mut text = choices(
        c,
        f,
        &entry,
        if active {
            "⇄ Transfer continue"
        } else {
            "⇄ Assign worktree"
        },
    )?;
    let editor = c.getattr("_transfer_editor")?;
    text.push_str(&format!("\nprompt: {}", editor.call_method0("render")?));
    if active {
        text.push_str(&budgets(c, f, &entry, &editor)?);
    }
    let message = c.getattr("_transfer_message")?;
    if message.is_truthy()? {
        text.push_str(&format!("\n   {message}"));
    }
    let hint = if active {
        f.call_method1(
            "_join_hint_segments",
            (
                "↑↓-worktree",
                "type-prompt",
                format!("{}-compact", f.getattr("TRANSFER_COMPACT_KEY_LABEL")?),
                "Alt+K/L-model",
                "enter-launch",
                "esc-back",
            ),
        )?
    } else {
        f.call_method1(
            "_join_hint_segments",
            ("↑↓-worktree", "enter-assign", "esc-back"),
        )?
    };
    text.push_str(&format!("\n{hint}"));
    trace!("result=<private>");
    Ok(text)
}

/// Count changes across all checkouts including off-screen entries.
/// Parameters: rows - scan rows; f - display facade.
/// Returns: worktree summary.
fn summary(rows: &Obj, f: &Obj) -> PyResult<String> {
    trace!("rows=<private> f=<display>");
    let (mut added, mut removed, mut dirty, mut total, mut agents) = (0i64, 0i64, 0, 0, 0);
    let mut projects = std::collections::HashSet::new();
    for row in rows.try_iter()? {
        let row = row?;
        projects.insert(row.getattr("project_name")?.to_string());
        agents += row.getattr("sessions")?.len()?;
        let entry = row.getattr("entry")?;
        if !entry.is_none() {
            let stat = entry.getattr("stat")?;
            let a = stat.getattr("added")?.extract::<i64>()?;
            let r = stat.getattr("removed")?.extract::<i64>()?;
            added += a;
            removed += r;
            total += 1;
            dirty += i32::from(a != 0 || r != 0);
        }
    }
    let mut text = format!(
        "⎇ worktree diffs — {dirty} dirty of {total} checkout{} in {} project{}{}",
        if total == 1 { "" } else { "s" },
        projects.len(),
        if projects.len() == 1 { "" } else { "s" },
        f.call_method1("format_diff_stat_suffix", (added, removed))?
    );
    if agents > 0 {
        text.push_str(&format!(
            "  ⟳ {agents} agent{}",
            if agents > 1 { "s" } else { "" }
        ));
    }
    trace!("result=<private>");
    Ok(text)
}

/// Group visible checkout rows and expand selected sessions.
/// Parameters: c - controller; f - display facade.
/// Returns: worktree changes screen.
#[pyfunction]
pub fn render_worktree_diff(c: &Obj, f: &Obj) -> PyResult<String> {
    trace!("c=<private> f=<display>");
    let rows = c.getattr("_worktree_diff_rows")?;
    let mut lines = vec![
        summary(&rows, f)?,
        f.call_method0("full_width_rule")?.to_string(),
    ];
    if !rows.is_truthy()? {
        lines.push("   no project is tagged with a repository".into());
    }
    let partial = c.getattr("_worktree_diff_partial")?;
    if partial.is_truthy()? {
        lines.push(format!(
            "   partial scan: {}",
            partial.extract::<Vec<String>>()?.join(", ")
        ));
    }
    let projects = c.call_method0("_worktree_diff_project_lines")?;
    let budget = c.call_method1("_worktree_diff_row_budget", (lines.len(), projects.len()?))?;
    let cursor = c.getattr("_worktree_diff_cursor")?;
    let start = f
        .call_method1("_menu_window_start", (&cursor, rows.len()?, &budget))?
        .extract::<usize>()?;
    let shown = c.call_method1("_fit_worktree_diff_rows", (rows, start, budget))?;
    extend_rows(c, f, &shown, start, &cursor, &mut lines)?;
    lines.extend(projects.extract::<Vec<String>>()?);
    let mut hints = vec![
        "↑↓-scroll",
        "a-new agent here",
        "1-9,0-filter project",
        "rctrl+digit-11-20",
        "r-reset filter",
        "ctrl+r-refresh",
        "←/esc-back",
    ];
    if f.call_method1(
        "_slot_page_count",
        (c.getattr("_worktree_diff_projects")?.len()?,),
    )?
    .gt(1)?
    {
        hints.insert(2, "ctrl+←/→-page");
    }
    lines.push(
        f.call_method1(
            "_join_hint_segments",
            pyo3::types::PyTuple::new(f.py(), hints)?,
        )?
        .to_string(),
    );
    let text = lines.join("\n");
    trace!("result=<private>");
    Ok(text)
}

/// Group fitted rows with project headers and focused session details.
/// Parameters: c - controller; f - facade; shown - fitted rows; start - window offset; cursor - selection; lines - output buffer.
/// Returns: None.
fn extend_rows(
    c: &Obj,
    f: &Obj,
    shown: &Obj,
    start: usize,
    cursor: &Obj,
    lines: &mut Vec<String>,
) -> PyResult<()> {
    trace!("c=<private> f=<display> shown=<private> start={start} cursor={cursor} lines=<private>");
    let mut previous = None;
    for (offset, row) in shown.try_iter()?.enumerate() {
        let row = row?;
        let name = row.getattr("project_name")?.to_string();
        if previous.as_ref() != Some(&name) {
            lines.push(format!(
                "  {}",
                c.call_method1("_project_metrics_for_name", (&name,))?
            ));
            previous = Some(name);
        }
        let selected = cursor.eq(start + offset)?;
        let focus = marker(selected);
        let entry = row.getattr("entry")?;
        if entry.is_none() {
            lines.push(format!("{focus}  ⋯ {}", row.getattr("status")?));
            continue;
        }
        let kind = if entry.getattr("is_main")?.is_truthy()? {
            "●"
        } else {
            "·"
        };
        let branch = display_or(&entry.getattr("branch")?, "detached")?;
        let stat = entry.getattr("stat")?;
        let suffix = display_or(
            &f.call_method1(
                "format_diff_stat_suffix",
                (stat.getattr("added")?, stat.getattr("removed")?),
            )?,
            "  clean",
        )?;
        let sessions = row.getattr("sessions")?;
        let agents = f.call_method1("_worktree_session_tag", (&sessions,))?;
        lines.push(format!(
            "{focus}  {kind} {} [{branch}]{suffix}{agents}",
            entry.getattr("label")?
        ));
        if selected && sessions.is_truthy()? {
            for session in sessions
                .try_iter()?
                .take(f.getattr("_WORKTREE_DIFF_SESSION_LINES")?.extract()?)
            {
                lines.push(format!(
                    "      ↳ {}",
                    f.call_method1("_worktree_session_line", (session?,))?
                ));
            }
        }
    }
    trace!("result=()");
    Ok(())
}
