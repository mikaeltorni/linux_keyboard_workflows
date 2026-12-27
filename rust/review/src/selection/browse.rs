//! Guard collection moves across mirrored input devices and route draft navigation.
use super::Obj;
use keyboard_workflows::trace;
use pyo3::{prelude::*, types::IntoPyDict};

/// Classify movement keys before applying the hold latch.
/// Parameters: c - controller; code - key; shift - Shift state; ctrl - Ctrl state; alt - Alt state; keys - evdev constants; done - completion key.
/// Returns: whether the key moves a note.
#[pyfunction]
fn collection_key(
    c: &Obj,
    code: i32,
    shift: bool,
    ctrl: bool,
    alt: bool,
    keys: &Obj,
    done: i32,
) -> PyResult<bool> {
    trace!("c=<notes> code={code} shift={shift} ctrl={ctrl} alt={alt} keys=<evdev> done={done}");
    let result = if ctrl || alt || !c.getattr("mode")?.eq("view")? {
        false
    } else if keys.getattr("KEY_RIGHT")?.eq(code)? || keys.getattr("KEY_DELETE")?.eq(code)? {
        true
    } else {
        let kind = c.getattr("list_kind")?;
        if kind.eq("history")? || kind.eq("done")? {
            keys.getattr("KEY_R")?.eq(code)? && !(shift && kind.eq("done")?)
        } else if code == done || keys.getattr("KEY_B")?.eq(code)? {
            true
        } else if shift && keys.getattr("KEY_LEFT")?.eq(code)? {
            let section = c.call_method0("_cursor_section")?;
            section.eq("in_progress")? || section.eq("blocked")?
        } else {
            false
        }
    };
    trace!("result={result}");
    Ok(result)
}

/// Extend cooldown or arm a new hold, counting an immediate mirrored press only once.
/// Parameters: c - controller; code - key; now - monotonic timestamp; repeat - kernel autorepeat.
/// Returns: whether a press is suppressed.
#[pyfunction]
fn browse_press(c: &Obj, code: i32, now: f64, repeat: bool) -> PyResult<bool> {
    trace!("c=<notes> code={code} now={now} repeat={repeat}");
    let fired = c.getattr("_browse_move_fired")?;
    let depth = c.getattr("_browse_move_press_depth")?;
    let first = c.getattr("_browse_move_first_press_at")?;
    let cool = c.getattr("_browse_move_cool_until")?;
    let held = fired.contains(code)?;
    let blocked = held || now < cool.call_method1("get", (code, 0.0))?.extract::<f64>()?;
    let count = depth.call_method1("get", (code, 0))?.extract::<i32>()?;
    if !repeat || blocked || depth.contains(code)? {
        if (!repeat && !blocked) || (repeat && count <= 0) {
            depth.set_item(code, 1)?;
            first.set_item(code, now)?;
        } else if !repeat
            && held
            && count == 1
            && now - first.call_method1("get", (code, now))?.extract::<f64>()?
                <= c.getattr("_BROWSE_MOVE_MULTI_DEVICE_JOIN_S")?
                    .extract::<f64>()?
        {
            depth.set_item(code, 2)?;
        }
        if repeat || !blocked || count > 0 {
            fired.call_method1("add", (code,))?;
        }
        cool.set_item(
            code,
            now + c.getattr("_BROWSE_MOVE_COOLDOWN_S")?.extract::<f64>()?,
        )?;
    }
    trace!("result={blocked}");
    Ok(blocked)
}

/// Release one device or clear all latches when a new view opens.
/// Parameters: c - controller; code - key, absent for reset.
/// Returns: None.
#[pyfunction]
#[pyo3(signature=(c,code=None))]
fn browse_release(c: &Obj, code: Option<i32>) -> PyResult<()> {
    trace!("c=<notes> code={code:?}");
    let depth = c.getattr("_browse_move_press_depth")?;
    let first = c.getattr("_browse_move_first_press_at")?;
    let fired = c.getattr("_browse_move_fired")?;
    let logged = c.getattr("_browse_move_suppression_logged")?;
    if let Some(key) = code {
        let count = depth.call_method1("get", (key, 0))?.extract::<i32>()?;
        if count > 1 {
            depth.set_item(key, count - 1)?;
        } else {
            for table in [depth, first] {
                table.call_method1("pop", (key, c.py().None()))?;
            }
            for set in [fired, logged] {
                set.call_method1("discard", (key,))?;
            }
        }
    } else {
        for table in [
            depth,
            first,
            fired,
            logged,
            c.getattr("_browse_move_cool_until")?,
        ] {
            table.call_method0("clear")?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Refresh only active lists with a live timer or agent badge.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
fn browse_tick(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    if c.getattr("active")?.is_truthy()?
        && c.getattr("mode")?.eq("view")?
        && c.getattr("list_kind")?.eq("active")?
    {
        'rows: for (name, agent) in [("in_progress_entries", true), ("entries", false)] {
            for entry in c.getattr(name)?.try_iter()? {
                let entry = entry?;
                if !entry.call_method0("schedule_due_at")?.is_none()
                    || agent
                        && c.call_method1("_agent_status_prefix_for_entry", (entry,))?
                            .is_truthy()?
                {
                    c.setattr(
                        "_agent_monitor_prefix_snapshot",
                        c.call_method0("_current_agent_prefix_snapshot")?,
                    )?;
                    c.call_method0("_reload_active_lists")?;
                    c.getattr("overlay")?
                        .call_method1("update", (c.call_method0("_render_view")?,))?;
                    break 'rows;
                }
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Enter browsing with a pending draft or return to compose on escape.
/// Parameters: c - controller; top - initial position or None on escape.
/// Returns: routing decision.
#[pyfunction]
#[pyo3(signature=(c,top=None))]
fn draft_navigation<'py>(c: &Obj<'py>, top: Option<bool>) -> PyResult<Obj<'py>> {
    trace!("c=<notes> top={top:?}");
    let swallowed = (false, c.py().None(), c.py().None())
        .into_pyobject(c.py())?
        .into_any();
    let result = if let Some(top) = top {
        if c.getattr("store")?
            .call_method0("read_newest_first")?
            .is_truthy()?
        {
            c.setattr("_draft_pending", true)?;
            c.call_method(
                "enter_view",
                (),
                Some(&[("from_top", top), ("paginated", false)].into_py_dict(c.py())?),
            )?
        } else {
            swallowed
        }
    } else if c.getattr("_draft_pending")?.is_truthy()? {
        c.call_method(
            "enter_compose",
            (),
            Some(&[("preserve", true)].into_py_dict(c.py())?),
        )?
    } else {
        c.call_method0("reset")?;
        swallowed
    };
    trace!("result=<route>");
    Ok(result)
}

/// Register browse transitions.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(collection_key, module)?)?;
    module.add_function(wrap_pyfunction!(browse_press, module)?)?;
    module.add_function(wrap_pyfunction!(browse_release, module)?)?;
    module.add_function(wrap_pyfunction!(browse_tick, module)?)?;
    module.add_function(wrap_pyfunction!(draft_navigation, module)?)?;
    trace!("result=()");
    Ok(())
}
