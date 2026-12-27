//! Key handling runs on the input thread. The shared decoder and Help
//! path must stay silent even with debugging enabled.
use super::{find, screens::paint, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList, PySet, PyTuple},
};
mod agents;
mod backlog;
mod categories;
mod confirm;
mod date;
mod dispatch;
mod management;
mod navigation;
mod presets;
mod projects;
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
pub(super) fn swallowed<'py>(c: &Obj<'py>) -> Decision<'py> {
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
        "project_export" | "project_prompt" | "github_activity" => management::status(c, &k, mode),
        "project_merge_confirmation" => management::merge(c, &k),
        "project_delete_confirmation" => management::delete(c, &k),
        "project_rename" => management::rename(c, &k),
        "project_config" => categories::config(c, &k, "project"),
        "original_restore_confirmation" => backlog::restore(c, &k),
        "goal_refinement" => backlog::goal(c, &k),
        "task_split" => backlog::split(c, &k),
        "task_split_prompt" => backlog::prompt(c, &k),
        "backlog_review" => backlog::review(c, &k),
        "filter" => categories::filter(c, &k),
        "group" | "tag" => categories::menu(c, &k, mode == "tag"),
        "group_config" | "tag_config" => {
            categories::config(c, &k, if mode == "tag_config" { "tag" } else { "group" })
        }
        "group_members" => categories::members(c, &k),
        "dispatch_prompt" => dispatch::prompt(c, &k),
        "dispatch_skills" => dispatch::skills(c, &k),
        "project_repo" | "note_worktree" => projects::pick(c, &k, mode == "project_repo"),
        "commit_log" => projects::commits(c, &k),
        "worktree_diff" => projects::diff(c, &k),
        "unpushed_push_menu" => projects::push(c, &k),
        "transfer" => agents::transfer(c, &k),
        "agent" => agents::select(c, &k),
        "agent_untagged_confirmation" => agents::untagged(c, &k),
        "model_catalog" => presets::catalog(c, &k),
        "agent_preset_pick" | "agent_presets" => presets::menu(c, &k, mode == "agent_preset_pick"),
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
    module.add_function(wrap_pyfunction!(dispatch::compose_input, module)?)?;
    module.add_function(wrap_pyfunction!(management::project_input, module)?)?;
    trace!("result=()");
    Ok(())
}

/// Resolve a project digit from the live keymap.
/// Parameters: k - private press.
/// Returns: optional zero-based slot.
fn digit(k: &Key) -> PyResult<Option<usize>> {
    trace!("k=<private>");
    let slots = k.api.getattr("_PROJECT_DIGIT_SLOTS")?;
    let result = if slots.contains(k.code)? {
        Some(slots.get_item(k.code)?.extract::<usize>()?)
    } else {
        None
    };
    trace!("result={result:?}");
    Ok(result)
}

/// Move a nonempty menu's cursor by one step.
/// Parameters: c - controller; cursor - position field; step - direction; count - row count; modulo - wrap even stale positions by remainder.
/// Returns: None.
fn rotate(c: &Obj, cursor: &str, step: i32, count: i64, modulo: bool) -> PyResult<()> {
    trace!("c=<notes> cursor={cursor} step={step} count={count} modulo={modulo}");
    let old = c.getattr(cursor)?.extract::<i64>()?;
    let next = if modulo {
        (old + i64::from(step)).rem_euclid(count)
    } else if step < 0 && old <= 0 {
        count - 1
    } else if step > 0 && old >= count - 1 {
        0
    } else {
        old + i64::from(step)
    };
    c.setattr(cursor, next)?;
    trace!("result=()");
    Ok(())
}

/// Move and repaint a selector on vertical arrows.
/// Parameters: c - controller; k - private press; rows - selectable entries; cursor - position field; screen - overlay suffix.
/// Returns: whether the selector consumed the key.
fn scroll(c: &Obj, k: &Key, rows: &Obj, cursor: &str, screen: &str) -> PyResult<bool> {
    trace!("c=<notes> k=<private> rows=<private> cursor={cursor} screen={screen}");
    let result = if let Some(step) = k.vertical {
        if rows.is_truthy()? {
            rotate(c, cursor, step, rows.len()? as i64, false)?;
            paint(c, screen)?;
            true
        } else {
            false
        }
    } else {
        false
    };
    trace!("result={result}");
    Ok(result)
}
