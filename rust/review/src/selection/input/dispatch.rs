use super::*;

/// Run composer or project actions in priority order, silently on the input thread.
/// Parameters: c - notes controller; handlers - ordered callbacks; key - typed private press; unhandled - sentinel for continuing.
/// Returns: first handled decision or swallowed.
#[pyfunction]
pub(super) fn compose_input<'py>(
    c: &Obj<'py>,
    handlers: &Obj<'py>,
    key: &Obj<'py>,
    unhandled: &Obj<'py>,
) -> Decision<'py> {
    for handler in handlers.try_iter()? {
        let result = handler?.call1((c, key))?;
        if !result.is(unhandled) {
            return Ok(result);
        }
    }
    swallowed(c)
}

/// Edit the ordered skill selection for a note.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn skills<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let rows = c.getattr("_dispatch_skill_catalog")?;
    let result = if k.enter {
        c.call_method0("_save_dispatch_skills")?
    } else if k.cancel || k.horizontal == Some(-1) {
        c.call_method0("_cancel_dispatch_skills")?
    } else {
        if (k.is("KEY_SPACE")? || k.horizontal == Some(1)) && rows.is_truthy()? {
            let name = rows
                .get_item(c.getattr("_dispatch_skill_cursor")?)?
                .getattr("name")?;
            let picked = c.getattr("_dispatch_skill_picked")?;
            picked.call_method1(
                if picked.contains(&name)? {
                    "remove"
                } else {
                    "append"
                },
                (name,),
            )?;
            paint(c, "dispatch_skills")?;
        } else {
            scroll(c, k, &rows, "_dispatch_skill_cursor", "dispatch_skills")?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}

/// Go back one stage or exit to the original screen.
/// Parameters: c - controller.
/// Returns: None.
fn retreat(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    if c.getattr("_dispatch_prompt_stage")?.eq("projects")? {
        c.setattr("_dispatch_prompt_stage", "skills")?;
        c.setattr("_dispatch_prompt_cursor", 0)?;
        paint(c, "dispatch_prompt")?;
    } else {
        let scoped = c.getattr("_dispatch_prompt_scoped")?.is_truthy()?;
        let skills = c
            .py()
            .import("builtins")?
            .call_method1("list", (c.getattr("_dispatch_prompt_skills")?,))?;
        event!(c,"notes_mode.py__cancel_dispatch_prompt","skills"=>skills,"projects"=>c.getattr("_dispatch_prompt_projects")?.len()?,"scoped"=>scoped);
        c.call_method0("_clear_dispatch_prompt")?;
        let (mode, screen) = if scoped && c.getattr("_projects")?.is_truthy()? {
            ("project", "project_menu")
        } else {
            ("view", "view")
        };
        c.setattr("mode", mode)?;
        paint(c, screen)?;
    }
    trace!("result=()");
    Ok(())
}

/// Select ranges of skills or projects and edit the dispatch context.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn prompt<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let count = c
        .call_method0("_dispatch_prompt_row_count")?
        .extract::<i64>()?;
    let shift = k.shift.is_truthy()?;
    let result = if k.enter {
        c.call_method0("_advance_dispatch_prompt")?
    } else {
        if k.is("KEY_ESC")? {
            retreat(c)?;
        } else if let Some(step) = k.vertical.filter(|_| count > 0) {
            if shift {
                c.call_method0("_toggle_dispatch_prompt_row")?;
            }
            rotate(c, "_dispatch_prompt_cursor", step, count, false)?;
            paint(c, "dispatch_prompt")?;
        } else if count > 0 && (k.is("KEY_TAB")? || (k.is("KEY_SPACE")? && !shift)) {
            c.call_method0("_toggle_dispatch_prompt_row")?;
            paint(c, "dispatch_prompt")?;
        } else {
            text::type_key(c, k, "dispatch_prompt")?;
        }
        swallowed(c)?
    };
    trace!("result=<route>");
    Ok(result)
}
