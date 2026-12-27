use super::*;

/// Build a project press and silently run the ordered project callbacks.
/// Parameters: c - controller; factory - press constructor; handlers - ordered actions; unhandled - continuation sentinel; event - private input; alt - Alt; ctrl - Control; shift - Shift keys; left_alt - left Alt; left_ctrl - left Control; right_ctrl - right Control; meta - Super.
/// Returns: first handled decision or swallowed.
#[pyfunction(signature=(c,factory,handlers,unhandled,event,alt,ctrl,shift,left_alt,left_ctrl,right_ctrl,meta))]
#[allow(clippy::too_many_arguments)]
pub(super) fn project_input<'py>(
    c: &Obj<'py>,
    factory: &Obj<'py>,
    handlers: &Obj<'py>,
    unhandled: &Obj<'py>,
    event: &Obj<'py>,
    alt: bool,
    ctrl: bool,
    shift: &Obj<'py>,
    left_alt: Option<bool>,
    left_ctrl: Option<bool>,
    right_ctrl: bool,
    meta: bool,
) -> Decision<'py> {
    let shifts = if shift.is_truthy()? {
        shift.clone()
    } else {
        PySet::empty(c.py())?.into_any()
    };
    let key = factory.call1((
        event,
        event.getattr("code")?,
        alt,
        ctrl,
        shift,
        left_alt.unwrap_or(alt),
        left_ctrl.unwrap_or(ctrl && !right_ctrl),
        right_ctrl,
        meta,
        shifts,
        c.getattr("_pending_project_merge")?,
    ))?;
    dispatch::compose_input(c, handlers, &key, unhandled)
}

/// Leave a status view when dismissed or completed.
/// Parameters: c - controller; k - private press; mode - active status.
/// Returns: consumed decision.
pub(super) fn status<'py>(c: &Obj<'py>, k: &Key, mode: &str) -> Decision<'py> {
    trace!("c=<notes> k=<private> mode={mode}");
    let activity = mode == "github_activity";
    if k.cancel
        || k.horizontal == Some(-1)
        || (k.enter
            && (activity
                || !c
                    .getattr(format!("_{mode}_running").as_str())?
                    .is_truthy()?))
    {
        c.setattr("mode", "project")?;
        if !activity {
            c.getattr("overlay")?
                .call_method1("set_color", (k.api.getattr("NOTES_OVERLAY_COLOR")?,))?;
        }
        paint(c, "project_menu")?;
    }
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}

/// Resolve a merge only after its destination is confirmed.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn merge<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let pending = c.getattr("_pending_project_merge")?;
    let result = if pending.is_none() || !pending.call_method1("get", ("stage",))?.eq("confirm")? {
        swallowed(c)?
    } else if k.enter {
        c.call_method0("_execute_project_merge")?
    } else if k.is("KEY_ESC")? {
        c.call_method0("_cancel_project_merge")?
    } else {
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Check the exact project name before authorizing removal.
/// Parameters: c - controller; pending - selected project.
/// Returns: whether the name matches.
fn matches_name(c: &Obj, pending: &Obj) -> PyResult<bool> {
    trace!("c=<notes> pending=<private>");
    let typed = c
        .getattr("_project_delete_name_editor")?
        .getattr("buffer")?;
    let expected = pending.get_item("name")?;
    let matched = typed.eq(&expected)?;
    if !matched {
        event!(c,"notes_mode.py__project_delete_name_mismatch","project_id"=>pending.get_item("id")?,"typed_len"=>typed.len()?,"expected_len"=>expected.len()?);
        c.call_method0("_show_project_delete_confirm_popup")?;
    }
    trace!("result={matched}");
    Ok(matched)
}

/// Edit, cancel or confirm project removal.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn delete<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let pending = c.getattr("_pending_project_delete")?;
    let result = if pending.is_none() {
        swallowed(c)?
    } else if k.enter && matches_name(c, &pending)? {
        c.call_method0("_execute_project_delete")?
    } else {
        if k.is("KEY_ESC")? {
            event!(c,"notes_mode.py__cancel_project_delete","project_id"=>pending.get_item("id")?);
            c.setattr("_pending_project_delete", c.py().None())?;
            c.getattr("_project_delete_name_editor")?
                .call_method1("reset", ("",))?;
            c.call_method0("_hide_confirm_popup")?;
            paint(c, "project_menu")?;
        } else if !k.enter {
            text::type_key(c, k, "project_delete")?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Edit the repository name while no rename is running.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn rename<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let result = if c.getattr("_project_rename_running")?.is_truthy()? {
        swallowed(c)?
    } else if k.enter {
        c.call_method0("_save_project_rename")?
    } else {
        if k.is("KEY_ESC")? {
            event!(c,"notes_mode.py__cancel_project_rename","project_id"=>c.getattr("_project_rename_id")?);
            c.setattr("_project_rename_id", c.py().None())?;
            c.getattr("_project_rename_editor")?
                .call_method1("reset", ("",))?;
            c.setattr("mode", "project")?;
            paint(c, "project_menu")?;
        } else {
            text::type_key(c, k, "project_rename")?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}
