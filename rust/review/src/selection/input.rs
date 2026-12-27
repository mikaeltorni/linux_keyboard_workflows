//! Key handling runs on the input thread. The shared decoder and Help
//! path must stay silent even with debugging enabled.
use super::{find, screens::paint, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList, PySet, PyTuple},
};
mod confirm;
mod date;
mod navigation;
mod text;
type Decision<'py> = PyResult<Obj<'py>>;

struct Key<'py> {
    code: i32,
    codes: Obj<'py>,
    api: Obj<'py>,
    enter: bool,
    cancel: bool,
    horizontal: Option<i32>,
    vertical: Option<i32>,
    shift: Obj<'py>,
    ctrl: bool,
    alt: bool,
    meta: bool,
    caps: bool,
    left: Option<bool>,
    right: bool,
}

impl Key<'_> {
    /// Compare a key to the live evdev definitions.
    /// Parameters: self - current press; name - evdev symbol.
    /// Returns: whether the key matches.
    fn is(&self, name: &str) -> PyResult<bool> {
        self.codes.getattr(name)?.eq(self.code)
    }

    /// Check a shortcut from the application's keymap.
    /// Parameters: self - current press; name - shortcut constant.
    /// Returns: whether the shortcut matches.
    fn shortcut(&self, name: &str) -> PyResult<bool> {
        self.api.getattr(name)?.eq(self.code)
    }
}

/// Resolve navigation from the keymap once for all input screens.
/// Parameters: api - key facade; code - private key; shift - Shift keys; ctrl - Control flag;
/// alt - Alt flag; meta - Super flag; caps - Caps Lock flag; left - left Ctrl; right - right Ctrl.
/// Returns: typed press with shared direction and confirmation decisions.
#[allow(clippy::too_many_arguments)]
fn decode<'py>(
    api: Obj<'py>,
    code: i32,
    shift: Option<Obj<'py>>,
    ctrl: bool,
    alt: bool,
    meta: bool,
    caps: bool,
    left: Option<bool>,
    right: bool,
) -> PyResult<Key<'py>> {
    let codes = api.getattr("ecodes")?;
    let matches = |name: &str| codes.getattr(name)?.eq(code);
    let direction = |a, b| -> PyResult<Option<i32>> {
        Ok(if matches(a)? {
            Some(-1)
        } else if matches(b)? {
            Some(1)
        } else {
            None
        })
    };
    Ok(Key {
        code,
        enter: matches("KEY_ENTER")? || matches("KEY_KPENTER")?,
        cancel: matches("KEY_ESC")? || matches("KEY_BACKSPACE")?,
        horizontal: direction("KEY_LEFT", "KEY_RIGHT")?,
        vertical: direction("KEY_UP", "KEY_DOWN")?,
        shift: match shift {
            Some(s) => s,
            None => PySet::empty(api.py())?.into_any(),
        },
        codes,
        api,
        ctrl,
        alt,
        meta,
        caps,
        left,
        right,
    })
}

/// Consume the key without forwarding a replacement.
/// Parameters: c - notes controller.
/// Returns: the consumed routing decision.
fn swallowed<'py>(c: &Obj<'py>) -> Decision<'py> {
    Ok((false, c.py().None(), c.py().None())
        .into_pyobject(c.py())?
        .into_any())
}

/// Identify read-only lists for editing and refresh operations.
/// Parameters: c - controller.
/// Returns: whether the active collection is historical.
fn history(c: &Obj) -> PyResult<bool> {
    trace!("c=<notes>");
    let kind = c.getattr("list_kind")?;
    let result = !kind.eq("active")? && !kind.eq("daily")?;
    trace!("result={result}");
    Ok(result)
}

/// Move to a neighboring row without changing the list.
/// Parameters: c - controller; direction - vertical arrow sign.
/// Returns: None.
fn move_row(c: &Obj, direction: i32) -> PyResult<()> {
    trace!("c=<notes> direction={direction}");
    c.call_method0(if direction < 0 {
        "_move_up"
    } else {
        "_move_down"
    })?;
    trace!("result=()");
    Ok(())
}

/// Dispatch an editor press using the controller's existing callbacks.
/// Parameters: c - notes controller; api - live input facade; mode - handler; code - private key;
/// shift - Shift keys; ctrl - Control flag; alt - Alt flag; meta - Super flag; caps - Caps Lock;
/// left - left Ctrl; right - right Ctrl; enqueue - optional asynchronous push callback.
/// Returns: key routing decision.
#[pyfunction(signature=(c,api,mode,code,*,shift=None,ctrl=false,alt=false,meta=false,caps=false,left=None,right=false,enqueue=None))]
#[allow(clippy::too_many_arguments)]
fn note_input<'py>(
    c: &Obj<'py>,
    api: Obj<'py>,
    mode: &str,
    code: i32,
    shift: Option<Obj<'py>>,
    ctrl: bool,
    alt: bool,
    meta: bool,
    caps: bool,
    left: Option<bool>,
    right: bool,
    enqueue: Option<Obj<'py>>,
) -> Decision<'py> {
    let k = decode(api, code, shift, ctrl, alt, meta, caps, left, right)?;
    match mode {
        "help" | "help_search" => navigation::help(c, &k, mode),
        "recurring" | "calendar" => navigation::calendar(c, &k, mode == "recurring"),
        "chain_pick" => navigation::chain(c, &k),
        "images" | "image_confirmation" => confirm::images(c, &k, mode == "image_confirmation"),
        "paste_confirmation"
        | "delete_confirmation"
        | "cannot_one_agent_confirmation"
        | "unpushed_push_confirmation" => confirm::resolve(c, &k, mode, enqueue),
        "recurrence_window" => date::window(c, &k),
        "event" | "schedule" | "deadline" | "notify_before" => date::editor(c, &k, mode),
        "text_edit" | "retry_prompt" => text::editor(c, &k, mode == "retry_prompt"),
        _ => Err(pyo3::exceptions::PyValueError::new_err(
            "unknown note input screen",
        )),
    }
}

/// Register the native input dispatcher.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(note_input, module)?)?;
    trace!("result=()");
    Ok(())
}
