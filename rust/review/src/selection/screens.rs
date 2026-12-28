//! Shared note-screen transitions for the Python hotkey facade.
use super::{find, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList},
};

macro_rules! event {
 ($c:expr,$name:expr $(,$key:expr=>$val:expr)*) => {{
 let fields=PyDict::new($c.py());
 $(fields.set_item($key,$val)?;)*
 $c.call_method("log_entry",($name,),Some(&fields))?;
 }}
}
mod agents;
mod launch;
mod dispatch;
mod projects;

/// Paint the requested overlay after updating controller state.
/// Parameters: c - controller; screen - renderer suffix.
/// Returns: None.
pub(super) fn paint(c: &Obj, screen: &str) -> PyResult<()> {
    trace!("c=<notes> screen={screen}");
    c.getattr("overlay")?.call_method1(
        "update",
        (c.call_method0(format!("_render_{screen}").as_str())?,),
    )?;
    trace!("result=()");
    Ok(())
}

/// Apply a screen command, preserving the original repository detour decision.
/// Parameters: c - controller; api - screen facade; mode - command; arg - selected IDs, project or detour flag; origin - repo return screen.
/// Returns: the triggering key decision.
#[pyfunction(signature=(c,api,mode,arg,origin="project"))]
fn enter_screen<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    mode: &str,
    arg: &Obj<'py>,
    origin: &str,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<screens> mode={mode} arg=<private> origin={origin}");
    match mode {
        "retry_prompt" => agents::retry(c)?,
        "agent_menu_multi" => agents::multi(c, arg)?,
        "agent_menu" => agents::single(c, api)?,
        "worktree_diff_agent_menu" => agents::checkout(c, api)?,
        "dispatch_skills" => dispatch::skills(c, api)?,
        "dispatch_prompt" | "dispatch_prompt_for_project" => dispatch::prompt(c, api, arg)?,
        "project_repo" => projects::repo(c, api, arg, origin)?,
        "commit_log" => projects::commits(c, arg)?,
        "worktree_diff_menu" => projects::diff(c)?,
        "note_worktree" | "transfer_mode" => {
            if let Some(result) =
                projects::worktrees(c, api, mode == "transfer_mode", arg.is_truthy()?)?
            {
                trace!("result=<decision>");
                return Ok(result);
            }
        }
        _ => {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "unknown note screen",
            ))
        }
    }
    let result = (false, c.py().None(), c.py().None())
        .into_pyobject(c.py())?
        .into_any();
    trace!("result=(False,None,None)");
    Ok(result)
}

/// Register controller transitions.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    launch::register(module)?;
    module.add_function(wrap_pyfunction!(enter_screen, module)?)?;
    trace!("result=()");
    Ok(())
}
