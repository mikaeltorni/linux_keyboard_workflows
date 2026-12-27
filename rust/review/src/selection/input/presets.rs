use super::*;

/// Change model visibility and schedule persistence for the selected harness.
/// Parameters: c - controller; rows - model options; all - bulk value or None to toggle current selection.
/// Returns: None.
fn visibility(c: &Obj, rows: &Obj, all: Option<bool>) -> PyResult<()> {
    trace!("c=<notes> rows=<private> all={all:?}");
    let prefs = c.getattr("model_catalog_preferences")?;
    let harness = c.getattr("_model_catalog_harness")?;
    let name = if harness.is_truthy()? {
        harness.extract::<String>()?
    } else {
        String::new()
    };
    if let Some(enabled) = all {
        prefs.call_method1("set_all", (name, enabled, rows))?;
        let label = if enabled {
            "notes_mode.py__model_catalog_enable_all"
        } else {
            "notes_mode.py__model_catalog_disable_all"
        };
        event!(c,label,"harness"=>harness);
    } else {
        let id = rows
            .get_item(c.getattr("_model_catalog_model_cursor")?)?
            .getattr("model_id")?;
        let enabled = !prefs
            .call_method1("is_enabled", (&name, &id))?
            .is_truthy()?;
        prefs.call_method1("set_enabled", (name, &id, enabled, rows))?;
        event!(c,"notes_mode.py__model_catalog_toggle","harness"=>harness,"model"=>id,"enabled"=>enabled);
    }
    c.call_method0("_queue_model_catalog_save")?;
    trace!("result=()");
    Ok(())
}

/// Navigate harnesses and configure their model list.
/// Parameters: c - controller; k - private press.
/// Returns: routing decision.
pub(super) fn catalog<'py>(c: &Obj<'py>, k: &Key) -> Decision<'py> {
    trace!("c=<notes> k=<private>");
    let harness = c.getattr("_model_catalog_stage")?.eq("harness")?;
    let (method, cursor) = if harness {
        (
            "_model_catalog_harness_rows",
            "_model_catalog_harness_cursor",
        )
    } else {
        ("_model_catalog_model_rows", "_model_catalog_model_cursor")
    };
    let rows = c.call_method0(method)?;
    let count = rows.len()?;
    let accept = k.is("KEY_ENTER")? || k.horizontal == Some(1);
    let back = k.is("KEY_ESC")? || k.horizontal == Some(-1);
    let mut screen = "model_catalog";
    if let Some(step) = k.vertical.filter(|_| count > 0) {
        rotate(c, cursor, step, count as i64, true)?;
    } else if harness {
        if accept && count > 0 {
            let name = rows.get_item(c.getattr(cursor)?)?.get_item(1)?;
            c.setattr("_model_catalog_harness", &name)?;
            c.setattr("_model_catalog_stage", "models")?;
            c.setattr("_model_catalog_model_cursor", 0)?;
            event!(c,"notes_mode.py__model_catalog_select_harness","harness"=>name);
        } else if back {
            screen = "view";
            c.setattr("mode", screen)?;
        }
    } else if k.is("KEY_SPACE")? && count > 0 {
        visibility(c, &rows, None)?;
    } else if k.is("KEY_A")? || k.is("KEY_N")? {
        visibility(c, &rows, Some(k.is("KEY_A")?))?;
    } else if k.is("KEY_R")? {
        c.call_method0("_start_model_catalog_refresh")?;
    } else if accept || back {
        c.setattr("_model_catalog_stage", "harness")?;
        c.setattr("_model_catalog_harness", c.py().None())?;
        c.setattr("_model_catalog_harness_cursor", 0)?;
    }
    paint(c, screen)?;
    let result = swallowed(c)?;
    trace!("result=<route>");
    Ok(result)
}

/// Reorder a preset and follow its stable identity.
/// Parameters: c - controller; rows - existing presets; step - direction.
/// Returns: None.
fn reorder(c: &Obj, rows: &Obj, step: i32) -> PyResult<()> {
    trace!("c=<notes> rows=<private> step={step}");
    let old = c.getattr("_agent_preset_cursor")?.extract::<usize>()?;
    let id = rows.get_item(old)?.getattr("id")?;
    let updated = c
        .getattr("store")?
        .call_method1("move_agent_preset", (&id, step))?;
    c.setattr("_agent_presets", &updated)?;
    let index = find(&updated, &id)?.map_or(old, |(i, _)| i);
    c.setattr("_agent_preset_cursor", index)?;
    if old != index {
        event!(c,"notes_mode.py__reorder_agent_preset","preset_id"=>id,"from_slot"=>old+1,"to_slot"=>index+1);
    }
    trace!("result=()");
    Ok(())
}

/// Manage saved presets or apply one to a draft.
/// Parameters: c - controller; k - private press; picking - return to compose after selection.
/// Returns: routing decision.
pub(super) fn menu<'py>(c: &Obj<'py>, k: &Key, picking: bool) -> Decision<'py> {
    trace!("c=<notes> k=<private> picking={picking}");
    let rows = c.getattr("_agent_presets")?;
    let count = rows.len()?;
    let cursor = "_agent_preset_cursor";
    let mut redraw = true;
    let mut result = swallowed(c)?;
    if let Some(step) = k.vertical.filter(|_| count > 0) {
        if !picking && k.alt {
            reorder(c, &rows, step)?;
        } else {
            rotate(c, cursor, step, count as i64, true)?;
        }
    } else if k.is("KEY_ESC")? || k.horizontal == Some(-1) {
        let screen = if picking { "compose" } else { "view" };
        c.setattr("mode", screen)?;
        paint(c, screen)?;
        redraw = false;
    } else if picking {
        let slot = if (k.is("KEY_ENTER")? || k.horizontal == Some(1)) && count > 0 {
            Some(c.getattr(cursor)?.extract::<usize>()?)
        } else {
            digit(k)?.filter(|s| *s < count)
        };
        if let Some(index) = slot {
            c.call_method1("_apply_compose_agent_preset", (rows.get_item(index)?,))?;
            c.setattr("mode", "compose")?;
            paint(c, "compose")?;
            redraw = false;
        }
    } else if k.is("KEY_A")? || (k.is("KEY_E")? && count > 0) {
        let preset = if k.is("KEY_A")? {
            c.py().None().into_bound(c.py())
        } else {
            rows.get_item(c.getattr(cursor)?)?
        };
        c.call_method1("_begin_agent_preset_editor", (preset,))?;
        redraw = false;
    } else if k.is("KEY_DELETE")? && count > 0 {
        let id = rows.get_item(c.getattr(cursor)?)?.getattr("id")?;
        c.getattr("store")?
            .call_method1("remove_agent_preset", (id,))?;
        result = c.call_method0("_enter_agent_presets")?;
        redraw = false;
    }
    if redraw {
        if picking {
            let view = c.call_method(
                "_render_agent_presets",
                (),
                Some(&[("picking", true)].into_py_dict(c.py())?),
            )?;
            c.getattr("overlay")?.call_method1("update", (view,))?;
        } else {
            paint(c, "agent_presets")?;
        }
    }
    trace!("result=<route>");
    Ok(result)
}
