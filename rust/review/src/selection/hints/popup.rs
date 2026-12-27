use super::*;

/// Pick the first pending prompt when no dedicated popup is wired.
/// Parameters: c - controller; lines - mutable rows; history - viewing past notes.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_append_view_footer(c: &Obj, lines: &Obj, history: bool) -> PyResult<()> {
    if c.getattr("confirm_overlay")?.is_none() {
        for name in [
            "reset_warning",
            "push_result",
            "project_delete",
            "project_merge",
            "delete",
            "paste",
            "prompt_copy",
            "agent_untagged",
            "cannot_one_agent",
            "original_restore",
            "unpushed_push",
        ] {
            let pending = c.getattr(format!("_pending_{name}").as_str())?;
            if pending.is_none()
                || (name == "project_merge"
                    && !pending.call_method1("get", ("stage",))?.eq("confirm")?)
            {
                continue;
            }
            let line = if matches!(name, "reset_warning" | "push_result") {
                pending
            } else {
                c.call_method0(format!("_{name}_confirmation_line").as_str())?
            };
            lines.call_method1("append", (line,))?;
            return Ok(());
        }
    }
    lines.call_method1("append", (c.call_method1("_hint", (history,))?,))?;
    Ok(())
}

/// Format the shared permanent deletion prompt.
/// Parameters: api - rendering callbacks; c - controller.
/// Returns: prompt text.
#[pyfunction]
pub(super) fn notes_delete_confirmation_line(api: &Obj, c: &Obj) -> PyResult<String> {
    let preview = c.getattr("_pending_delete")?.get_item("preview")?;
    api.call_method1(
        "_join_hint_segments",
        (
            format!("⚠ permanently delete «{preview}»?"),
            "enter-confirm",
            "esc-cancel",
        ),
    )?
    .extract()
}

/// Show the pending deletion prompt when the popup exists.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_show_confirm_popup(c: &Obj) -> PyResult<()> {
    if !c.getattr("confirm_overlay")?.is_none() && !c.getattr("_pending_delete")?.is_none() {
        c.call_method1(
            "_show_confirmation_popup",
            (c.call_method0("_delete_confirmation_line")?,),
        )?;
    }
    Ok(())
}

/// Advance the generation and show or hide the shared popup.
/// Parameters: api - rendering callbacks; c - controller; body - prompt or None to hide; color - optional background.
/// Returns: None.
#[pyfunction]
pub(super) fn notes_confirmation_popup(
    api: &Obj,
    c: &Obj,
    body: &Obj,
    color: &Obj,
) -> PyResult<()> {
    let overlay = c.getattr("confirm_overlay")?;
    if !overlay.is_none() {
        let generation = c.getattr("_confirm_popup_generation")?.extract::<i64>()?;
        c.setattr("_confirm_popup_generation", generation + 1)?;
        if body.is_none() {
            overlay.call_method0("hide")?;
        } else {
            let background = if color.is_truthy()? {
                color.clone()
            } else {
                api.getattr("CONFIRM_OVERLAY_COLOR")?
            };
            overlay.call_method1("set_color", (background,))?;
            let kwargs = PyDict::new(c.py());
            kwargs.set_item("centered", true)?;
            overlay.call_method("show", ("",), Some(&kwargs))?;
            overlay.call_method1("update", (body,))?;
        }
    }
    Ok(())
}
