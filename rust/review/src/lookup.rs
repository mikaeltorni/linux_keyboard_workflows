//! Key handling for saved-command search and directory shorthand entry.
use keyboard_workflows::trace;
use pyo3::prelude::*;

pub type Decision = (bool, Option<Py<PyAny>>, Option<Vec<i32>>);
const CONSUMED: Decision = (false, None, None);
const ESC: i32 = 1;
const ENTER: i32 = 28;
const KEYPAD_ENTER: i32 = 96;
const UP: i32 = 103;
const RIGHT: i32 = 106;
const DOWN: i32 = 108;

/// Route a release to the desktop only if its press reached the desktop.
/// Parameters: event - keyboard event; code - input key; held - forwarded presses; forward - release callback.
/// Returns: a decision on releases and None on presses or repeats.
pub fn release(
    event: &Bound<'_, PyAny>,
    code: i32,
    held: Option<&Bound<'_, PyAny>>,
    forward: Option<&Bound<'_, PyAny>>,
) -> PyResult<Option<Decision>> {
    trace!(
        "release: event=<private> code=<private> held=<private> forward={}",
        forward.is_some()
    );
    let mut result = None;
    if event.getattr("value")?.extract::<i32>()? == 0 {
        result = Some(CONSUMED);
        if let (Some(keys), Some(callback)) = (held, forward) {
            if keys.contains(code)? {
                result = Some(callback.call1((event,))?.extract()?);
            }
        }
    }
    trace!("release: result=<decision:{}>", result.is_some());
    Ok(result)
}

/// Translate a lookup key with explicit shifted symbols taking precedence over Caps Lock.
/// Parameters: translator - layout; code - key; shift - shift held; caps - caps lock state.
/// Returns: translated character or None.
fn character<'py>(
    translator: &Bound<'py, PyAny>,
    code: i32,
    shift: bool,
    caps: bool,
) -> PyResult<Bound<'py, PyAny>> {
    trace!("character: translator=<layout> code=<private> shift={shift} caps={caps}");
    let mut result = translator.py().None().into_bound(translator.py());
    if shift {
        result = translator.call_method1("keycode_to_shifted_char", (code,))?;
    }
    if !result.is_truthy()? {
        result = translator.call_method1("keycode_to_char", (code,))?;
        if caps && result.is_truthy()? && result.call_method0("isalpha")?.is_truthy()? {
            result = result.call_method0("upper")?;
        }
    }
    trace!("character: result=<private>");
    Ok(result)
}

/// Apply a translated character if the current overlay accepts it.
/// Parameters: editor - line editor; text - translated key; search - allow spaces and preserve case for search.
/// Returns: whether the buffer changed.
fn insert(editor: &Bound<'_, PyAny>, text: &Bound<'_, PyAny>, search: bool) -> PyResult<bool> {
    trace!("insert: editor=<editor> text=<private> search={search}");
    let accepted = text.is_truthy()?
        && text.call_method0("isprintable")?.is_truthy()?
        && (search || !text.call_method0("isspace")?.is_truthy()?);
    if accepted {
        let value = if search {
            text.clone()
        } else {
            text.call_method0("lower")?
        };
        editor.call_method1("insert", (value,))?;
    }
    trace!("insert: result={accepted}");
    Ok(accepted)
}

/// Move a saved-command highlight by one result for wheel and arrow navigation.
/// Parameters: controller - search overlay; down - direction toward later results.
/// Returns: consumed event.
#[pyfunction]
pub fn move_search(controller: &Bound<'_, PyAny>, down: bool) -> PyResult<Decision> {
    trace!("move_search: controller=<search> down={down}");
    let count = controller.call_method0("_results")?.len()?;
    if count > 0 {
        let selected: usize = controller.getattr("_selection")?.extract()?;
        let next = if down {
            (selected + 1) % count
        } else {
            (selected + count - 1) % count
        };
        controller.setattr("_selection", next)?;
        controller
            .getattr("overlay")?
            .call_method1("update", (controller.call_method0("_render")?,))?;
    }
    trace!("move_search: result=(false,None,None)");
    Ok(CONSUMED)
}

/// Edit the current lookup text and refresh only on changes.
/// Parameters: controller - overlay; search - command search or directory shorthand; code - key; shift - shift held; ctrl - control held; caps - caps lock state.
/// Returns: consumed event.
fn edit(
    controller: &Bound<'_, PyAny>,
    search: bool,
    code: i32,
    shift: bool,
    ctrl: bool,
    caps: bool,
) -> PyResult<Decision> {
    trace!("edit: controller=<overlay> search={search} code=<private> shift={shift} ctrl={ctrl} caps={caps}");
    let editor = controller.getattr("_editor")?;
    let mut changed = editor
        .call_method1("apply_editing_key", (code, ctrl))?
        .is_truthy()?;
    if !changed && !ctrl {
        let text = character(&controller.getattr("translator")?, code, shift, caps)?;
        changed = insert(&editor, &text, search)?;
    }
    if changed {
        if search {
            controller.setattr("_selection", 0)?;
        } else {
            controller.call_method0("_refresh_existing_binding")?;
        }
        controller
            .getattr("overlay")?
            .call_method1("update", (controller.call_method0("_render")?,))?;
    }
    trace!("edit: result=(false,None,None)");
    Ok(CONSUMED)
}

/// Dispatch one already classified lookup overlay event.
/// Parameters: controller - overlay; search - saved command mode; event - input; shift - shift held; ctrl - control held; caps - caps lock state; held - desktop keys; forward - release callback.
/// Returns: routing decision with optional selected binding.
#[pyfunction]
#[pyo3(signature=(controller,search,event,shift,ctrl,caps,held=None,forward=None))]
#[allow(clippy::too_many_arguments)]
pub fn lookup_key(
    controller: &Bound<'_, PyAny>,
    search: bool,
    event: &Bound<'_, PyAny>,
    shift: bool,
    ctrl: bool,
    caps: bool,
    held: Option<&Bound<'_, PyAny>>,
    forward: Option<&Bound<'_, PyAny>>,
) -> PyResult<Decision> {
    trace!("lookup_key: controller=<overlay> search={search} event=<private> shift={shift} ctrl={ctrl} caps={caps} held=<private> forward={}",forward.is_some());
    let code: i32 = event.getattr("code")?.extract()?;
    let result = if let Some(decision) = release(event, code, held, forward)? {
        decision
    } else if code == ESC {
        controller.call_method0("reset")?;
        CONSUMED
    } else if matches!(code, ENTER | KEYPAD_ENTER) || (search && code == RIGHT && !ctrl) {
        controller
            .call_method0(if search { "_select_current" } else { "_submit" })?
            .extract()?
    } else if search && matches!(code, UP | DOWN) {
        move_search(controller, code == DOWN)?
    } else {
        edit(controller, search, code, shift, ctrl, caps)?
    };
    trace!(
        "lookup_key: result=({},binding={},flush={:?})",
        result.0,
        result.1.is_some(),
        result.2
    );
    Ok(result)
}
