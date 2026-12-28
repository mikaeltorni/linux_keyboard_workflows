//! Combine selectable accounts with optional status data and navigate the picker.
use super::Obj;
mod limits;
use keyboard_workflows::trace;
use pyo3::{
    exceptions::{PyTypeError, PyValueError},
    prelude::*,
    types::{PyDict, PyList},
};

/// Read a status field with its display fallback.
/// Parameters: row - account data; key - field name; fallback - replacement for empty values.
/// Returns: string representation of the field.
fn field(row: &Obj, key: &str, fallback: &str) -> PyResult<String> {
    trace!("row=<account> key={key} fallback={fallback}");
    let v = row.call_method1("get", (key,))?;
    let result = if v.is_truthy()? {
        v.str()?.to_string()
    } else {
        fallback.to_owned()
    };
    trace!("result=<account field>");
    Ok(result)
}

/// Convert a status number using Python's conversion rules.
/// Parameters: value - untrusted status field; kind - numeric constructor.
/// Returns: converted number or no value for malformed input.
fn number<'p>(value: &Obj<'p>, kind: &str) -> PyResult<Option<Obj<'p>>> {
    trace!("value=<status> kind={kind}");
    let py = value.py();
    let result = match py.import("builtins")?.getattr(kind)?.call1((value,)) {
        Ok(n) => Some(n),
        Err(e) if e.is_instance_of::<PyTypeError>(py) || e.is_instance_of::<PyValueError>(py) => {
            None
        }
        Err(e) => return Err(e),
    };
    trace!("result=<status number>");
    Ok(result)
}

/// Format remaining capacity using nearest-even rounding.
/// Parameters: windows - optional sequence of usage records.
/// Returns: display percentages or a dash.
#[pyfunction]
fn account_remaining(windows: &Obj) -> PyResult<String> {
    trace!("windows=<usage>");
    let mut parts = Vec::new();
    if windows.is_truthy()? {
        for item in windows.try_iter()? {
            let row = item?;
            if !row.is_instance_of::<PyDict>() {
                continue;
            }
            let raw = row.call_method1("get", ("used_percent",))?;
            if let Some(n) = number(&raw, "float")? {
                let left = 100.0 - n.extract::<f64>()?;
                let rounded = windows
                    .py()
                    .import("builtins")?
                    .getattr("round")?
                    .call1((left,))?;
                parts.push(if rounded.lt(0)? {
                    "0".into()
                } else if rounded.gt(100)? {
                    "100".into()
                } else {
                    rounded.str()?.to_string()
                });
            }
        }
    }
    let result = if parts.is_empty() {
        "—".into()
    } else {
        parts.join("·")
    };
    trace!("result=<usage>");
    Ok(result)
}

/// Join the usage snapshot to registered account identifiers.
/// Parameters: registered - eligible identifiers; cli - Codex status record.
/// Returns: rows sorted by identifier.
#[pyfunction]
fn account_rows<'p>(registered: &Obj<'p>, cli: &Obj<'p>) -> PyResult<Bound<'p, PyList>> {
    trace!("registered=<accounts> cli=<status>");
    let py = cli.py();
    let one = 1i32.into_pyobject(py)?.into_any();
    let raw = cli.call_method1("get", ("selected",))?;
    let selected = if raw.is_truthy()? {
        number(&raw, "int")?.unwrap_or(one)
    } else {
        one
    };
    let usage = PyDict::new(py);
    let instances = cli.call_method1("get", ("instances",))?;
    if instances.is_instance_of::<PyList>() {
        for item in instances.try_iter()? {
            let row = item?;
            if !row.is_instance_of::<PyDict>() {
                continue;
            }
            let id = row.call_method1("get", ("id",))?;
            if !id.is_truthy()? {
                usage.set_item(0, row)?
            } else if let Some(key) = number(&id, "int")? {
                usage.set_item(key, row)?
            }
        }
    }
    if usage.is_empty() && cli.call_method1("get", ("windows",))?.is_truthy()? {
        usage.set_item(&selected, cli)?
    }
    let rows = PyList::empty(py);
    for item in py
        .import("builtins")?
        .getattr("sorted")?
        .call1((registered,))?
        .try_iter()?
    {
        let id = item?;
        let raw = usage
            .get_item(&id)?
            .unwrap_or_else(|| PyDict::new(py).into_any());
        let row = PyDict::new(py);
        row.set_item("id", &id)?;
        for key in ["label", "plan"] {
            row.set_item(key, field(&raw, key, "")?.trim())?
        }
        row.set_item(
            "remaining",
            account_remaining(&raw.call_method1("get", ("windows",))?)?,
        )?;
        row.set_item(
            "selected",
            raw.call_method1("get", ("selected",))?.is_truthy()? || id.eq(&selected)?,
        )?;
        rows.append(row)?;
    }
    trace!("result=<account rows>");
    Ok(rows)
}

/// Present one picker option.
/// Parameters: row - account details; marked - cursor indicator.
/// Returns: text for the overlay.
#[pyfunction]
fn account_line(row: &Obj, marked: bool) -> PyResult<String> {
    trace!("row=<account> marked={marked}");
    let marker = if marked { "▶ " } else { "  " };
    let id = field(row, "id", "?")?;
    let left = field(row, "remaining", "—")?;
    let label = field(row, "label", "")?;
    let plan = field(row, "plan", "")?;
    let extra = [label.trim(), plan.trim()]
        .into_iter()
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>()
        .join(" ");
    let mut result = format!("{marker}CX{id}  {left}");
    if !extra.is_empty() {
        result.push_str("  ");
        result.push_str(&extra);
    }
    trace!("result=<account line>");
    Ok(result)
}

/// Resolve a note override before consulting its project.
/// Parameters: c - notes controller; entry - optional note.
/// Returns: effective account identifier or None.
#[pyfunction]
fn account_effective<'p>(c: &Obj<'p>, entry: &Obj<'p>) -> PyResult<Obj<'p>> {
    trace!("c=<notes> entry=<note>");
    let mut value = entry.clone();
    if !entry.is_none() {
        value = entry.getattr("agent_codex_instance")?;
        if value.is_none() {
            for p in c.getattr("_projects")?.try_iter()? {
                let project = p?;
                if project.getattr("id")?.eq(entry.getattr("project")?)? {
                    value = project.getattr("agent_codex_instance")?;
                    break;
                }
            }
        }
    }
    trace!("result=<account>");
    Ok(value)
}

/// Initialize picker state and bind a matching note when changing defaults.
/// Parameters: c - controller; purpose - target type; rows - selectable accounts; tmux - pane session; note - target id; store - persistence owner; preferred - current override.
/// Returns: None.
#[pyfunction]
fn account_open(
    c: &Obj,
    purpose: &str,
    rows: &Obj,
    tmux: &str,
    note: &Obj,
    store: &Obj,
    preferred: &Obj,
) -> PyResult<()> {
    trace!("c=<notes> purpose={purpose} rows=<accounts> tmux=<session> note=<id> store=<store> preferred=<account>");
    let pending = PyDict::new(c.py());
    let mut cursor = 0;
    for (index, item) in rows.try_iter()?.enumerate() {
        let row = item?;
        if if preferred.is_none() {
            row.call_method1("get", ("selected",))?.is_truthy()?
        } else {
            row.call_method1("get", ("id",))?.eq(preferred)?
        } {
            cursor = index;
            break;
        }
    }
    pending.set_item("cursor", cursor)?;
    pending.set_item("purpose", purpose)?;
    pending.set_item("rows", rows)?;
    pending.set_item("tmux_name", tmux.trim())?;
    pending.set_item("note_id", note)?;
    pending.set_item("store", store)?;
    pending.set_item("override_id", preferred)?;
    c.setattr("_codex_instance_picker", &pending)?;
    if purpose == "note_override"
        || (purpose == "project_default" && !c.getattr("_project_return")?.eq("compose")?)
    {
        let entry = c.call_method1("_entry_at_unified_index", (c.getattr("cursor")?,))?;
        let key = if purpose == "note_override" {
            "id"
        } else {
            "project"
        };
        if !entry.is_none() && entry.getattr(key)?.eq(note)? {
            pending.set_item("entry", entry)?
        }
    }
    c.setattr("mode", "codex_instance")?;
    c.setattr("active", true)?;
    trace!("result=None");
    Ok(())
}

/// Restore the appropriate view after closing the picker.
/// Parameters: c - controller; pending - picker state.
/// Returns: None.
#[pyfunction]
fn account_close(c: &Obj, pending: &Obj) -> PyResult<()> {
    trace!("c=<notes> pending=<picker>");
    let purpose = field(pending, "purpose", "")?;
    let render = match purpose.as_str() {
        "project_default" => {
            c.setattr("_codex_instance_picker", c.py().None())?;
            c.setattr(
                "_projects",
                c.getattr("store")?.call_method0("read_projects")?,
            )?;
            let mode = pending.call_method1("get", ("return_mode", "project"))?;
            c.setattr("mode", &mode)?;
            if mode.eq("view")? {
                c.call_method1(
                    "_reload_active_selection",
                    (pending.get_item("selected_note_id")?,),
                )?;
                Some("_render_view")
            } else {
                Some("_render_project_menu")
            }
        }
        "note_override" => {
            let note = field(pending, "note_id", "")?;
            c.setattr("_codex_instance_picker", c.py().None())?;
            c.setattr("mode", "view")?;
            c.setattr("active", true)?;
            if !note.is_empty() {
                c.call_method1("_reload_active_selection", (note,))?;
            }
            Some("_render_view")
        }
        _ => {
            c.call_method0("reset")?;
            None
        }
    };
    if let Some(method) = render {
        c.getattr("overlay")?
            .call_method1("update", (c.call_method0(method)?,))?;
    }
    trace!("result=None");
    Ok(())
}

/// Classify a picker key using the installed evdev mapping.
/// Parameters: code - key number; keys - evdev module; digits - shortcut mapping; assignment - note or project mode.
/// Returns: action and optional shortcut account.
fn key<'p>(
    code: i32,
    keys: &Obj,
    digits: &Obj<'p>,
    assignment: bool,
) -> PyResult<(&'static str, Option<Obj<'p>>)> {
    trace!("code={code} keys=<evdev> digits=<mapping> assignment={assignment}");
    let pressed = |name: &str| keys.getattr(name)?.eq(code);
    let action = if pressed("KEY_ESC")? || pressed("KEY_BACKSPACE")? {
        ("cancel", None)
    } else if assignment && digits.contains(code)? {
        ("digit", Some(digits.get_item(code)?))
    } else if pressed("KEY_UP")? {
        ("up", None)
    } else if pressed("KEY_DOWN")? {
        ("down", None)
    } else if pressed("KEY_ENTER")? || pressed("KEY_KPENTER")? {
        ("enter", None)
    } else {
        ("ignore", None)
    };
    trace!("result={} <account>", action.0);
    Ok(action)
}

/// Validate numeric shortcuts against visible rows.
/// Parameters: rows - selectable accounts; id - requested identifier or None to clear.
/// Returns: unavailable identifiers list for the diagnostic, or None on success.
fn unavailable(rows: &Obj, id: &Obj) -> PyResult<Option<Vec<i64>>> {
    trace!("rows=<accounts> id=<account>");
    let mut ids = Vec::new();
    if !id.is_none() {
        let int = rows.py().import("builtins")?.getattr("int")?;
        for item in rows.try_iter()? {
            let raw = item?.call_method1("get", ("id",))?;
            let n = if raw.is_truthy()? {
                int.call1((raw,))?.extract()?
            } else {
                0i64
            };
            if id.eq(n)? {
                trace!("result=None");
                return Ok(None);
            }
            ids.push(n);
        }
        trace!("result=<available accounts>");
        return Ok(Some(ids));
    }
    trace!("result=None");
    Ok(None)
}

/// Advance the picker or resolve a selection for the side-effect callbacks.
/// Parameters: c - controller; pending - picker state; code - input key; keys - evdev module; digits - shortcut mapping.
/// Returns: action, selected account and unavailable shortcut diagnostic.
#[pyfunction]
fn account_action(
    c: &Obj,
    pending: &Obj,
    code: i32,
    keys: &Obj,
    digits: &Obj,
) -> PyResult<(&'static str, PyObject, Option<Vec<i64>>)> {
    trace!("c=<notes> pending=<picker> code={code} keys=<evdev> digits=<mapping>");
    let py = c.py();
    let assignment = matches!(
        field(pending, "purpose", "")?.as_str(),
        "note_override" | "project_default"
    );
    let rows = pending.call_method1("get", ("rows",))?;
    let count = if rows.is_truthy()? {
        rows.len()? as i64
    } else {
        0
    };
    let cursor = py
        .import("builtins")?
        .getattr("int")?
        .call1((field(pending, "cursor", "0")?,))?
        .extract::<i64>()?;
    let result = match key(code, keys, digits, assignment)? {
        ("cancel", _) => ("cancel", py.None(), None),
        (_, Some(id)) => {
            let missing = unavailable(&rows, &id)?;
            (
                if missing.is_some() {
                    "missing"
                } else {
                    "apply"
                },
                id.unbind(),
                missing,
            )
        }
        (direction @ ("up" | "down"), _) if count > 0 => {
            let delta = if direction == "up" { -1 } else { 1 };
            pending.set_item(
                "cursor",
                (cursor.rem_euclid(count) + delta).rem_euclid(count),
            )?;
            c.setattr("_codex_instance_picker", pending)?;
            c.getattr("overlay")?.call_method1(
                "update",
                (c.call_method0("_render_codex_instance_picker")?,),
            )?;
            ("ignore", py.None(), None)
        }
        ("enter", _) if count > 0 => {
            let id = py
                .import("builtins")?
                .getattr("int")?
                .call1((rows.get_item(cursor)?.get_item("id")?,))?;
            (
                if assignment { "apply" } else { "retarget" },
                id.unbind(),
                None,
            )
        }
        _ => ("ignore", py.None(), None),
    };
    trace!("result={} <account>", result.0);
    Ok(result)
}

/// Export picker operations to the overlay.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<review>");
    limits::register(module)?;
    module.add_function(wrap_pyfunction!(account_rows, module)?)?;
    module.add_function(wrap_pyfunction!(account_remaining, module)?)?;
    module.add_function(wrap_pyfunction!(account_line, module)?)?;
    module.add_function(wrap_pyfunction!(account_effective, module)?)?;
    module.add_function(wrap_pyfunction!(account_open, module)?)?;
    module.add_function(wrap_pyfunction!(account_close, module)?)?;
    module.add_function(wrap_pyfunction!(account_action, module)?)?;
    trace!("result=None");
    Ok(())
}
