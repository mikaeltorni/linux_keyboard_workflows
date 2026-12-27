//! Clipboard selection, prompt confirmation and paste safety.
use super::{find, open::load_collection, paste::cursor, screens::paint, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyBool, PyDict, PyList, PySlice, PyString},
};
mod handoff;
mod images;

/// Limit clipboard previews to the existing character budget.
/// Parameters: text - private content; first - restrict to the first line.
/// Returns: display preview.
fn preview<'py>(text: &Obj<'py>, first: bool) -> PyResult<Obj<'py>> {
    trace!("text=<private> first={first}");
    let mut value = if first && text.is_truthy()? {
        text.call_method0("splitlines")?.get_item(0)?
    } else {
        text.clone()
    };
    if value.len()? > 60 {
        value = value
            .get_item(PySlice::new(text.py(), 0, 57, 1))?
            .call_method1("__add__", ("…",))?;
    }
    trace!("result=<private>");
    Ok(value)
}

/// Normalize clipboard text without logging its contents.
/// Parameters: text - private content or None.
/// Returns: trimmed text.
fn clean<'py>(text: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("text=<private>");
    let result = if text.is_truthy()? {
        text.call_method0("strip")?
    } else {
        PyString::new(text.py(), "").into_any()
    };
    trace!("result=<private>");
    Ok(result)
}

/// Prefix a goal command only if the selected note lacks one.
/// Parameters: text - selected note content.
/// Returns: private prompt.
#[pyfunction]
fn goal_prompt<'py>(text: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("text=<private>");
    let value = clean(text)?;
    let result =
        if value.eq("/goal")? || value.call_method1("startswith", ("/goal ",))?.is_truthy()? {
            value
        } else {
            PyString::new(text.py(), "/goal ").call_method1("__add__", (value,))?
        };
    trace!("result=<private>");
    Ok(result)
}

/// Capture the confirmed identity only for one active task.
/// Parameters: c - controller; text - copy content; index - display cursor; history - archive view; count - marked notes.
/// Returns: None.
fn arm_prompt(c: &Obj, text: &Obj, index: isize, history: bool, count: usize) -> PyResult<()> {
    trace!("c=<notes> text=<private> index={index} history={history} count={count}");
    let prompt = c.call_method1("_cursor_ready_prompt", (text,))?;
    let pending = PyDict::new(c.py());
    pending.set_item("text", &prompt)?;
    pending.set_item("preview", preview(&prompt, true)?)?;
    if count == 0 && !history && c.getattr("list_kind")?.eq("active")? {
        let row = c.call_method1("_entry_at_unified_index", (index,))?;
        if !row.is_none() {
            pending.set_item("note_id", row.getattr("id")?)?;
            pending.set_item("note_text", row.getattr("text")?)?;
            let harness = row.getattr("agent_harness")?;
            if harness.is_truthy()? {
                pending.set_item("harness", harness)?;
            } else {
                pending.set_item("harness", "ca")?;
            }
            pending.set_item("section", c.call_method0("_cursor_section")?)?;
        }
    }
    c.setattr("_pending_prompt_copy", pending)?;
    event!(c,"notes_mode.py__arm_prompt_copy","is_history"=>history,"marked_count"=>count);
    c.call_method0("_show_prompt_copy_popup")?;
    paint(c, "view")?;
    trace!("result=()");
    Ok(())
}

/// Select a single note or join marks while leaving selection state unchanged.
/// Parameters: c - controller; history - archive view; prompt - arm a goal confirmation.
/// Returns: private text for plain copy or None.
#[pyfunction]
fn copy_selection<'py>(c: &Obj<'py>, history: bool, prompt: bool) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> history={history} prompt={prompt}");
    let notes = c.getattr("notes")?;
    if notes.is_truthy()? && !c.getattr("clipboard_manager")?.is_none() {
        let marks = if history {
            PyList::empty(c.py()).into_any()
        } else {
            c.call_method0("_marked_texts")?
        };
        let count = marks.len()?;
        let index = cursor(c, &notes)?.unwrap_or(0);
        let text = if count > 0 {
            PyString::new(c.py(), "\n\n").call_method1("join", (marks,))?
        } else {
            notes.get_item(index)?
        };
        if prompt {
            arm_prompt(c, &text, index, history, count)?;
        } else {
            if count > 0 {
                event!(c,"notes_mode.py__copy_selected_multi","count"=>count);
            } else {
                event!(c,"notes_mode.py__copy_selected","index"=>index,"is_history"=>history);
            }
            trace!("result=<private>");
            return Ok(Some(text));
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Build the same confirmation for the footer and dedicated popup.
/// Parameters: c - controller; join - hint formatter; paste - clipboard import instead of prompt copy.
/// Returns: formatted confirmation.
#[pyfunction]
fn clipboard_hint<'py>(c: &Obj<'py>, join: &Obj<'py>, paste: bool) -> PyResult<Obj<'py>> {
    trace!("c=<notes> join=<formatter> paste={paste}");
    let (field, label) = if paste {
        ("_pending_paste", "paste text from clipboard")
    } else {
        ("_pending_prompt_copy", "copy prompt")
    };
    let pending = c.getattr(field)?;
    if pending.is_none() {
        trace!("result=<empty>");
        return Ok(PyString::new(c.py(), "").into_any());
    }
    let value = pending.get_item("preview")?;
    let result = join.call1((
        format!("📋 {label} «{value}»?"),
        "enter-confirm",
        "esc-cancel",
    ))?;
    trace!("result=<private>");
    Ok(result)
}

/// Show the pending confirmation only when a dedicated overlay is available.
/// Parameters: c - controller; paste - clipboard import instead of prompt copy.
/// Returns: None.
#[pyfunction]
fn clipboard_popup(c: &Obj, paste: bool) -> PyResult<()> {
    trace!("c=<notes> paste={paste}");
    let (field, line) = if paste {
        ("_pending_paste", "_paste_confirmation_line")
    } else {
        ("_pending_prompt_copy", "_prompt_copy_confirmation_line")
    };
    if !c.getattr("confirm_overlay")?.is_none() && !c.getattr(field)?.is_none() {
        let pending = c.getattr(field)?;
        let body = c.call_method0(line)?;
        if !pending.is_none() && c.getattr(field)?.is(&pending) {
            c.call_method1("_show_confirmation_popup", (body,))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Clear the pending copy and enqueue only an explicitly accepted prompt.
/// Parameters: c - controller; confirm - accept or cancel; enqueue - Python thread adapter.
/// Returns: None.
#[pyfunction]
fn confirm_prompt(c: &Obj, confirm: bool, enqueue: &Obj) -> PyResult<()> {
    trace!("c=<notes> confirm={confirm} enqueue=<runner>");
    let pending = c.getattr("_pending_prompt_copy")?;
    if !confirm {
        event!(c, "notes_mode.py__cancel_prompt_copy");
    }
    c.setattr("_pending_prompt_copy", c.py().None())?;
    c.call_method0("_hide_confirm_popup")?;
    if confirm && !pending.is_none() {
        event!(c, "notes_mode.py__confirm_prompt_copy");
        enqueue.call1((pending,))?;
    }
    paint(c, "view")?;
    trace!("result=()");
    Ok(())
}

/// Apply the clipboard read only if the user remains in the browser.
/// Parameters: c - controller; text - raw read result.
/// Returns: None.
#[pyfunction]
fn arm_paste(c: &Obj, text: &Obj) -> PyResult<()> {
    trace!("c=<notes> text=<private>");
    let value = clean(text)?;
    let armed =
        value.is_truthy()? && c.getattr("active")?.is_truthy()? && c.getattr("mode")?.eq("view")?;
    let pending = PyDict::new(c.py());
    if armed {
        pending.set_item("text", &value)?;
        pending.set_item("preview", preview(&value, false)?)?;
        c.setattr("_pending_paste", &pending)?;
    }
    event!(c,"notes_mode.py__paste_read_result","armed"=>armed);
    if armed && c.getattr("_pending_paste")?.is(&pending) {
        c.call_method0("_show_paste_confirm_popup")?;
        // Python renderers release the GIL. Enter or Escape can consume the
        // prompt and replace the list while its old rows are being read.
        let body = c.call_method0("_render_view");
        let current = c.getattr("_pending_paste")?.is(&pending)
            && c.getattr("active")?.is_truthy()?
            && c.getattr("mode")?.eq("view")?;
        match body {
            Ok(body) if current => {
                c.getattr("overlay")?.call_method1("update", (body,))?;
            }
            Err(error)
                if current || !error.is_instance_of::<pyo3::exceptions::PyIndexError>(c.py()) =>
            {
                return Err(error);
            }
            _ => {}
        }
    }
    trace!("result=()");
    Ok(())
}

/// Block synthetic paste only after an explicit negative focus report.
/// Parameters: c - controller; focused - probe result or None; color - warning color.
/// Returns: whether paste must be blocked.
#[pyfunction]
fn paste_blocked(c: &Obj, focused: &Obj, color: &Obj) -> PyResult<bool> {
    trace!("c=<notes> focused={focused:?} color={color:?}");
    let blocked = focused.is_instance_of::<PyBool>() && !focused.is_truthy()?;
    if blocked {
        event!(c, "notes_mode.py__paste_blocked");
        let overlay = c.getattr("overlay")?;
        overlay.call_method1("set_color", (color,))?;
        overlay.call_method(
            "show",
            ("⚠ Can't paste: no text field is focused",),
            Some(&[("centered", true)].into_py_dict(c.py())?),
        )?;
    }
    trace!("result={blocked}");
    Ok(blocked)
}

/// Register clipboard, handoff and attachment operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(goal_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(copy_selection, module)?)?;
    module.add_function(wrap_pyfunction!(clipboard_hint, module)?)?;
    module.add_function(wrap_pyfunction!(clipboard_popup, module)?)?;
    module.add_function(wrap_pyfunction!(confirm_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(arm_paste, module)?)?;
    module.add_function(wrap_pyfunction!(paste_blocked, module)?)?;
    module.add_function(wrap_pyfunction!(handoff::export_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(handoff::clipboard_index, module)?)?;
    module.add_function(wrap_pyfunction!(handoff::queue_handoff, module)?)?;
    module.add_function(wrap_pyfunction!(handoff::copy_handoff, module)?)?;
    module.add_function(wrap_pyfunction!(handoff::flash_handoff, module)?)?;
    module.add_function(wrap_pyfunction!(images::open_images, module)?)?;
    module.add_function(wrap_pyfunction!(images::leave_images, module)?)?;
    module.add_function(wrap_pyfunction!(images::image_names, module)?)?;
    module.add_function(wrap_pyfunction!(images::import_images, module)?)?;
    module.add_function(wrap_pyfunction!(images::remove_image, module)?)?;
    module.add_function(wrap_pyfunction!(images::drain_images, module)?)?;
    trace!("result=()");
    Ok(())
}
