use super::*;

/// Apply a line-editor command or insert the character from the current layout.
/// Parameters: c - controller; k - current press; retry - use retry context.
/// Returns: None.
fn type_key(c: &Obj, k: &Key, retry: bool) -> PyResult<()> {
    trace!("c=<notes> k=<private> retry={retry}");
    let editor = c.getattr(if retry { "_retry_editor" } else { "_editor" })?;
    let mut changed = editor
        .call_method1("apply_editing_key", (k.code, k.ctrl))?
        .is_truthy()?;
    if !changed && (retry || !(k.ctrl || k.alt || k.meta)) {
        if retry && k.is("KEY_SPACE")? {
            editor.call_method1("insert", (" ",))?;
            changed = true;
        } else {
            let ch = c.call_method1("_resolve_char", (k.code, &k.shift, k.caps))?;
            if ch.is_truthy()? {
                editor.call_method1("insert", (ch,))?;
                changed = true;
            }
        }
    }
    if changed {
        paint(c, if retry { "retry_prompt" } else { "view" })?;
    }
    trace!("result=()");
    Ok(())
}

/// Apply metadata shortcuts while preserving inline editing after reordering.
/// Parameters: c - controller; k - current press.
/// Returns: the action result or None for ordinary typing.
fn metadata<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let kwargs = PyDict::new(c.py());
    kwargs.set_item("left_ctrl_down", k.left)?;
    kwargs.set_item("right_ctrl_down", k.right)?;
    let result = c.call_method(
        "_apply_text_edit_metadata_key",
        (k.code, k.ctrl, k.alt, k.meta),
        Some(&kwargs),
    )?;
    if !result.is_none() {
        c.setattr("mode", "text_edit")?;
        c.call_method0("_reselect_editing_note")?;
    }
    trace!("result=<route>");
    Ok(result)
}

/// Route text editing and retry confirmation.
/// Parameters: c - controller; k - current press; retry - use retry context.
/// Returns: routing decision.
pub(super) fn editor<'py>(c: &Obj<'py>, k: &Key, retry: bool) -> Decision<'py> {
    trace!("c=<notes> k=<private> retry={retry}");
    let result = if retry && k.enter {
        c.call_method0("_launch_retry")?
    } else if retry && k.is("KEY_ESC")? {
        event!(c,"notes_mode.py__retry_prompt_cancelled","note_id"=>c.getattr("_retry_note_id")?);
        c.setattr("_retry_note_id", c.py().None())?;
        c.setattr("mode", "view")?;
        paint(c, "view")?;
        swallowed(c)?
    } else if k.enter && k.shift.is_truthy()? && !k.alt {
        c.getattr("_editor")?.call_method1("insert", ("\n",))?;
        c.getattr("logger")?
            .call_method1("info", ("notes_mode.py:text_edit_newline",))?;
        paint(c, "view")?;
        swallowed(c)?
    } else if k.enter || k.is("KEY_ESC")? {
        c.call_method(
            "_exit_text_edit",
            (),
            Some(&[("save", true)].into_py_dict(c.py())?),
        )?
    } else {
        let handled = if !retry && !history(c)? {
            metadata(c, k)?
        } else {
            c.py().None().into_bound(c.py())
        };
        if handled.is_none() {
            type_key(c, k, retry)?;
            swallowed(c)?
        } else {
            handled
        }
    };
    trace!("result=<route>");
    Ok(result)
}
