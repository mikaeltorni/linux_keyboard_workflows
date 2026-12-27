//! Defaults for agent catalog.
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{PyDict, PyList},
};
/// Reset catalog state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn catalog(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_agent_stage", "cli")?;
    c.setattr("_agent_cursor", 0)?;
    c.setattr("_agent_cli", c.py().None())?;
    c.setattr("_agent_model_flag", c.py().None())?;
    c.setattr("_agent_effort_flag", c.py().None())?;
    c.setattr("_agent_note", c.py().None())?;
    c.setattr("_agent_note_id", c.py().None())?;
    c.setattr("_handoff_session_id", c.py().None())?;
    c.setattr("_handoff_note_id", c.py().None())?;
    c.setattr("_handoff_repo_path", c.py().None())?;
    c.setattr("_handoff_editor", module.getattr("LineEditor")?.call0()?)?;
    c.setattr("_agent_multi_ids", PyList::empty(c.py()))?;
    c.setattr("_agent_path", c.py().None())?;
    c.setattr("_agent_untagged_folder", c.py().None())?;
    c.setattr("_agent_projects", PyList::empty(c.py()))?;
    c.setattr("_agent_config_store", c.py().None())?;
    c.setattr("_agent_config_index", c.py().None())?;
    c.setattr("_agent_config_id", c.py().None())?;
    c.setattr("_agent_config_note", c.py().None())?;
    c.setattr("_agent_config_path", c.py().None())?;
    c.setattr("_agent_config_extra_env", PyDict::new(c.py()))?;
    c.setattr("_agent_presets", PyList::empty(c.py()))?;
    c.setattr("_agent_preset_cursor", 0)?;
    c.setattr("_agent_preset_mode", false)?;
    c.setattr("_agent_preset_edit_id", c.py().None())?;
    c.setattr("_model_catalog_stage", "harness")?;
    c.setattr("_model_catalog_harness_cursor", 0)?;
    c.setattr("_model_catalog_model_cursor", 0)?;
    c.setattr("_model_catalog_harness", c.py().None())?;
    c.setattr("_search_query", "")?;
    c.setattr("_search_caret", 0)?;
    trace!("result=()");
    Ok(())
}
