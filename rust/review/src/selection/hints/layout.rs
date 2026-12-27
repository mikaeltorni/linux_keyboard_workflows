use super::*;

/// Append inline help under the selected editor.
/// Parameters: api - rendering callbacks; c - controller; lines - output rows; index - unified index.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_append_event_edit_help_panel(
    api: &Obj,
    c: &Obj,
    lines: &Obj,
    index: i64,
) -> PyResult<()> {
    let mode = c.getattr("mode")?;
    if api.getattr("INLINE_EDIT_HELP_MODES")?.contains(&mode)?
        && c.getattr("_inline_edit_help_visible")?.is_truthy()?
        && c.getattr("cursor")?.eq(index)?
    {
        lines.call_method1(
            "extend",
            (api.call_method1("render_inline_edit_help_lines", (mode,))?,),
        )?;
    }
    Ok(())
}

/// Copy the shutdown banner and append the event payload.
/// Parameters: c - controller.
/// Returns: pinned lines.
#[pyfunction]
pub(super) fn notes_pinned_top_lines<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let lines = c
        .py()
        .import("builtins")?
        .call_method1("list", (c.call_method0("_shutdown_banner_lines")?,))?;
    let timeline = c.getattr("_event_timeline_text")?;
    if timeline.is_truthy()? {
        lines.call_method1("extend", (timeline.call_method1("split", ("\n",))?,))?;
    }
    Ok(lines)
}

/// Count banner rows and expanded timeline height.
/// Parameters: api - rendering callbacks; c - controller.
/// Returns: number of reserved rows.
#[pyfunction]
pub(super) fn notes_event_timeline_line_count(api: &Obj, c: &Obj) -> PyResult<i64> {
    let mut rows = c.call_method0("_shutdown_banner_lines")?.len()? as i64;
    if c.getattr("_event_timeline_text")?.is_truthy()? {
        let items = c.getattr("_event_timeline_items")?;
        let kwargs = PyDict::new(c.py());
        kwargs.set_item("show_empty", items.eq(0)?)?;
        rows += api
            .call_method("timeline_line_count", (items,), Some(&kwargs))?
            .extract::<i64>()?;
    }
    Ok(rows)
}

/// Prepend nonempty pinned content to the body.
/// Parameters: c - controller; body - active list.
/// Returns: combined overlay text.
#[pyfunction]
pub(super) fn notes_with_event_timeline(c: &Obj, body: &str) -> PyResult<String> {
    let mut lines = c
        .call_method0("_pinned_top_lines")?
        .extract::<Vec<String>>()?;
    if !body.is_empty() {
        lines.push(body.into());
    }
    Ok(lines.join("\n"))
}

/// Reserve timeline rows before computing the screen window.
/// Parameters: c - controller.
/// Returns: start and exclusive end.
#[pyfunction]
pub(super) fn notes_viewport<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    let budget = c.getattr("_max_visible_rows")?.extract::<i64>()?
        - c.call_method0("_event_timeline_line_count")?
            .extract::<i64>()?;
    c.getattr("_screen")?.call_method1("viewport", (budget,))
}

/// Read the primary monitor width through the existing display query.
/// Parameters: api - environment and process callbacks.
/// Returns: optional width in pixels.
fn monitor(api: &Obj) -> PyResult<Option<i64>> {
    let process = api.getattr("subprocess")?;
    let kwargs = PyDict::new(api.py());
    kwargs.set_item("capture_output", true)?;
    kwargs.set_item("text", true)?;
    kwargs.set_item("timeout", 5)?;
    kwargs.set_item("check", false)?;
    let argv = api.call_method1("xrandr_current_argv", ("--query",))?;
    let result = match process.call_method("run", (argv,), Some(&kwargs)) {
        Ok(output) => output,
        Err(error)
            if error.is_instance_of::<pyo3::exceptions::PyOSError>(api.py())
                || error.is_instance(api.py(), &process.getattr("SubprocessError")?) =>
        {
            return Ok(None)
        }
        Err(error) => return Err(error),
    };
    let matched = api.getattr("re")?.call_method1(
        "search",
        (r"\bprimary (\d+)x(\d+)", result.getattr("stdout")?),
    )?;
    if matched.is_none() {
        Ok(None)
    } else {
        Ok(Some(
            matched
                .call_method1("group", (1,))?
                .extract::<String>()?
                .parse()?,
        ))
    }
}

/// Cache a footer budget from the override, monitor geometry or headless fallback.
/// Parameters: api - module holding display callbacks and cached width.
/// Returns: available character count.
#[pyfunction]
pub(super) fn notes_completion_max_line_chars(api: &Obj) -> PyResult<i64> {
    let cache = "_COMPLETION_MAX_LINE_CACHE";
    let cached = api.getattr(cache)?;
    if !cached.is_none() {
        return cached.extract();
    }
    let value = api
        .getattr("os")?
        .getattr("environ")?
        .call_method1("get", ("KBW_COMPLETION_MAX_CHARS",))?;
    let requested = if value.is_truthy()? {
        api.py()
            .import("builtins")?
            .call_method1("int", (value,))
            .and_then(|v| v.extract::<i64>())
            .ok()
    } else {
        None
    };
    let budget = match requested {
        Some(n) => n,
        None => monitor(api)?.map_or(400, |pixels| (pixels - 48) / 8),
    }
    .max(40);
    api.setattr(cache, budget)?;
    Ok(budget)
}
