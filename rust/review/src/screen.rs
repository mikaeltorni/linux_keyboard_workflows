//! Build review screens while keeping Git paths in their original Python strings.
use crate::prompt::{close_prompt, empty_review};
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString};
mod push;
mod page;

type Object<'py> = Bound<'py, PyAny>;
type Lines<'py> = Bound<'py, PyList>;

/// Show unique repository names in CLI order, wrapping between names.
/// Parameters: lines - review body; names - projects of the selected terminal.
/// Returns: None.
fn repositories(lines: &Lines, names: Vec<String>) -> PyResult<()> {
    trace!("lines=<private> names={names:?}");
    let mut seen = std::collections::HashSet::new();
    let mut row = String::new();
    for name in names.into_iter().filter(|name| seen.insert(name.clone())) {
        if row.is_empty() {
            row.push_str("CLI repositories · ");
        } else if row.chars().count() + name.chars().count() > 74 {
            lines.append(&row)?;
            row.clear();
            row.push_str("    ");
        } else {
            row.push_str(", ");
        }
        row.push_str(&name);
    }
    if !row.is_empty() {
        lines.append(row)?;
    }
    trace!("result=()");
    Ok(())
}

/// Append the rows returned by a renderer without copying the diff text.
/// Parameters: target - visible lines; rows - produced lines.
/// Returns: None.
fn extend(target: &Lines, rows: &Object) -> PyResult<()> {
    trace!("target=<private> rows=<private>");
    target.call_method1("extend", (rows,))?;
    trace!("result=()");
    Ok(())
}

/// Render isolated changes after editing a file.
/// Parameters: c - active controller; facade - shared display constants.
/// Returns: editor walkthrough with a fixed footer.
#[pyfunction]
fn render_edits<'py>(c: &Object<'py>, facade: &Object<'py>) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module>");
    let py = c.py();
    let edits = c.getattr("_edits")?;
    let combined = c.getattr("_combined")?.is_truthy()?;
    let title = if combined {
        "Review commit including earlier edits to overlapping files"
    } else {
        "Review saved edits"
    };
    let subject = edits.getattr("subject")?;
    let action = if !c.getattr("confirm_accept")?.is_truthy()? {
        "↑/↓ scroll · PgUp/PgDn pages · → review/next"
    } else if !combined && edits.getattr("combined")?.is_truthy()? {
        "Enter review overlapping files"
    } else if subject.is_truthy()? {
        "Enter commit"
    } else {
        "Enter continue"
    };
    let lines = PyList::new(py, [title])?;
    if subject.is_truthy()? {
        lines.append(subject)?;
    } else {
        lines.append("Already committed or reverted")?;
    }
    lines.append(c.getattr("message")?)?;
    extend(&lines, &c.call_method0("_render_page_with_map")?)?;
    lines.append(c.getattr("_review_notice")?)?;
    let nonempty = py
        .import("builtins")?
        .call_method1("filter", (py.None(), lines))?;
    let text = PyString::new(py, "\n").call_method1("join", (nonempty,))?;
    let result = text
        .add(facade.getattr("REVIEW_FOOTER")?)?
        .add(action)?
        .add(" · Esc cancel")?;
    trace!("result=<review>");
    Ok(result)
}

/// Resolve transient overlays before displaying a session or committed review.
/// Parameters: c - active controller; facade - display constants; prompt - skip confirmation or None.
/// Returns: a complete overlay or None for a normal session.
fn transient<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    prompt: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    trace!("c=<controller> facade=<module> prompt=<private>");
    let py = c.py();
    let footer = facade.getattr("REVIEW_FOOTER")?;
    let set = |key: &str| c.getattr(key)?.is_truthy();
    let waiting = || -> PyResult<bool> {
        let ready = c.getattr("review_sessions_ready")?;
        Ok(!ready.is_none() && !ready.call_method0("is_set")?.is_truthy()?)
    };
    let text = if prompt.is_truthy()? {
        prompt.getattr("text")?
    } else if set("_scan_message")? {
        c.getattr("_scan_message")?
            .add(footer)?
            .add("Esc = cancel")?
    } else if set("preparing_open")? && set("loading")? && waiting()? {
        PyString::new(py, "Waiting for live sessions…")
            .add(footer)?
            .add("Esc = cancel")?
    } else if c
        .getattr("_decline_generation")?
        .eq(c.getattr("_generation")?)?
    {
        let workspace = c.getattr("workspace")?;
        PyString::new(py, "Decline {}?\n{} · {}{}Enter creates a commit reverting this file to the review base · Esc cancels")
            .call_method1("format", (c.call_method0("_file")?.getattr("path")?,workspace.getattr("branch")?,workspace.getattr("root")?,footer))?
    } else if set("_edits")? {
        c.call_method0("_render_edits")?
    } else if set("_push_review")? {
        c.call_method0("_render_unpushed_review")?
    } else if set("_vibe_confirm_ui")? {
        let body = c.getattr("message")?;
        let body = if body.is_truthy()? {
            body.call_method0("strip")?
        } else {
            body
        };
        if body.is_truthy()? {
            body
        } else {
            PyString::new(py, "Completion result unavailable.").into_any()
        }
    } else if !set("sessions")? {
        PyString::new(py, "🔎 worktree review\n{}{}Esc-close")
            .call_method1("format", (c.getattr("message")?, footer))?
    } else {
        trace!("result=None");
        return Ok(None);
    };
    trace!("result=<overlay>");
    Ok(Some(text))
}

/// Separate pending confirmation shortcuts from the session message.
/// Parameters: c - active controller; lines - session body; controls - footer commands.
/// Returns: None.
fn session_message(c: &Object, lines: &Lines, controls: &Lines) -> PyResult<()> {
    trace!("c=<controller> lines=<private> controls=<footer>");
    let hint = c.call_method0("_side_push_hint")?;
    if hint.is_truthy()? {
        controls.append(hint.call_method1("removesuffix", (" · ",))?)?;
    }
    let message = c.getattr("message")?;
    if message.is_truthy()? {
        let rows = message.call_method0("splitlines")?;
        if c.getattr("pending_completion")?.is_truthy()? {
            while rows.is_truthy()?
                && rows
                    .get_item(-1)?
                    .call_method1("startswith", (("Enter =", "C ="),))?
                    .is_truthy()?
            {
                controls.insert(0, rows.call_method0("pop")?)?;
            }
        }
        extend(lines, &rows)?;
    }
    trace!("result=()");
    Ok(())
}

/// Display the selected checkout, its progress and available actions.
/// Parameters: c - active controller; facade - display helpers; task_progress - task totals formatter;
/// session - current terminal; lines - body rows; controls - fixed footer.
/// Returns: None.
fn checkout(
    c: &Object,
    facade: &Object,
    task_progress: &Object,
    session: &Object,
    lines: &Lines,
    controls: &Lines,
) -> PyResult<()> {
    trace!("c=<controller> facade=<module> task_progress=<formatter> session=<private> lines=<private> controls=<footer>");
    let workspace = c.getattr("workspace")?;
    if !c.call_method0("_multiple_cli_worktrees")?.is_truthy()? {
        extend(lines, &c.call_method0("_review_worktree_indicator")?)?;
    }
    lines.append(PyString::new(c.py(), "{} · {}").call_method1(
        "format",
        (
            c.call_method0("_worktree_branch")?,
            c.call_method0("_worktree_path")?,
        ),
    )?)?;
    extend(
        lines,
        &facade.call_method1("external_summary", (workspace.getattr("external_delta")?,))?,
    )?;
    if workspace.getattr("viewing_published")?.is_truthy()? {
        lines.append("Published task diff (read-only)")?;
        extend(lines, &c.call_method0("_render_page_with_map")?)?;
        controls
            .append("↑/↓ or wheel scroll · PgUp/PgDn pages · Alt+←/→ files · H / Esc = back")?;
    } else if !workspace.getattr("files")?.is_truthy()? {
        let required = c.getattr("_required_close")?.is_truthy()?;
        let (notes, actions) = empty_review(
            &workspace,
            !c.getattr("pending_completion")?.is_none(),
            c.getattr("_completion_review")?.is_truthy()?
                && (session.getattr("note_id")?.is_truthy()? || required),
            required,
            c.call_method0("_summary_step")?.is_truthy()?,
        )?;
        for note in notes {
            lines.append(note)?;
        }
        extend(lines, &c.call_method0("_standalone_sidebar")?)?;
        for action in actions {
            controls.append(action)?;
        }
    } else {
        let progress = task_progress.call1((
            workspace,
            c.getattr("reviewed_files")?,
            c.getattr("reader")?.getattr("DIFF_COLUMN_CHARS")?,
            session.getattr("review_worktrees")?,
            c.getattr("_scope")?,
            c.getattr("_scope_progress")?,
        ))?;
        lines.append(facade.getattr("REVIEW_HUNK_ROW_MARKER")?.add(progress)?)?;
        extend(lines, &c.call_method0("_render_page_with_map")?)?;
        let notice = c.getattr("_review_notice")?;
        if notice.is_truthy()? {
            lines.append(notice)?;
        }
        extend(controls, &c.call_method1("_file_controls", (session,))?)?;
    }
    trace!("result=()");
    Ok(())
}

/// Render the selected terminal, retaining navigation during checkout loads.
/// Parameters: c - current controller; facade - display helpers; task_progress - task totals formatter.
/// Returns: a complete session frame or close prompt.
fn session_frame<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    task_progress: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module> task_progress=<formatter>");
    let py = c.py();
    let workspace = c.getattr("workspace")?;
    let scope = c.getattr("_scope")?;
    let required = c.getattr("_required_close")?.is_truthy()?;
    let loading = c.getattr("loading")?.is_truthy()?;
    let pending = !c.getattr("pending_completion")?.is_none();
    let visible = c.getattr("_overlay_presented")?.is_truthy()?
        && c.getattr("_presented_color")?
            .eq(facade.getattr("CODE_REVIEW_OVERLAY_COLOR")?)?;
    let message = c.getattr("message")?;
    let prompt = close_prompt(
        (!workspace.is_none()).then_some(&workspace),
        message.extract()?,
        (!scope.is_none()).then_some(&scope),
        required,
        loading,
        pending,
        visible,
    )?;
    if !prompt.is_empty() {
        trace!("result=<close prompt>");
        return Ok(PyString::new(py, &prompt).into_any());
    }
    let sessions = c.getattr("sessions")?;
    let index = c.getattr("session_index")?;
    let session = sessions.get_item(&index)?;
    let lines = PyList::empty(py);
    let controls = PyList::empty(py);
    lines.append(
        PyString::new(py, "🔎 review session {}/{} · {} · {} #{}").call_method1(
            "format",
            (
                index.add(1)?,
                sessions.len()?,
                session.getattr("project_name")?,
                session.getattr("kind")?,
                session.getattr("instance_number")?,
            ),
        )?,
    )?;
    let paths = session.getattr("review_worktrees")?;
    if !scope.is_none() && paths.is_truthy()? {
        let projects = scope.getattr("repositories")?;
        let mut names = Vec::new();
        for path in paths.try_iter()? {
            if let Some(name) = projects.call_method1("get", (path?,))?.extract::<Option<String>>()? {
                names.push(name);
            }
        }
        repositories(&lines, names)?;
    }
    let description = session.getattr("task_description")?;
    if description.is_truthy()? {
        lines.append(description)?;
    }
    if !workspace.is_truthy()? || !workspace.getattr("viewing_published")?.is_truthy()? {
        session_message(c, &lines, &controls)?;
    }
    if loading || workspace.is_none() {
        extend(&lines, &c.call_method0("_standalone_sidebar")?)?;
        controls.append(if required && !pending {
            "Ctrl+Enter skip review · Esc-close"
        } else {
            "Alt+↑/↓ sessions · Esc-close"
        })?;
    } else {
        checkout(c, facade, task_progress, &session, &lines, &controls)?;
    }
    let result = facade.call_method1("review_frame", (lines, controls))?;
    trace!("result=<review>");
    Ok(result)
}

/// Choose the topmost active screen before drawing the current diff.
/// Parameters: c - active controller; facade - display helpers; prompt - skip card; task_progress - task totals formatter.
/// Returns: visible overlay text.
#[pyfunction]
fn render_review<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    prompt: &Object<'py>,
    task_progress: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module> prompt=<private> task_progress=<formatter>");
    let result = match transient(c, facade, prompt)? {
        Some(text) => text,
        None => session_frame(c, facade, task_progress)?,
    };
    trace!("result=<review>");
    Ok(result)
}

/// Install the review screen entrypoints.
/// Parameters: module - Python review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(page::visible_rows, module)?)?;
    module.add_function(wrap_pyfunction!(page::fixed_page, module)?)?;
    module.add_function(wrap_pyfunction!(page::mapped_page, module)?)?;
    module.add_function(wrap_pyfunction!(page::map_lines, module)?)?;
    module.add_function(wrap_pyfunction!(page::worktree_indicator, module)?)?;
    module.add_function(wrap_pyfunction!(render_review, module)?)?;
    module.add_function(wrap_pyfunction!(render_edits, module)?)?;
    module.add_function(wrap_pyfunction!(push::render_push, module)?)?;
    module.add_function(wrap_pyfunction!(push::render_confirmation, module)?)?;
    trace!("result=()");
    Ok(())
}
