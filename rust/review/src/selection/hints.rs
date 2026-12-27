//! Synchronous overlay rendering stays silent on the keyboard input thread.
use super::{Obj, BLOCKS};
use pyo3::{
    prelude::*,
    types::{PyDict, PyList, PyTuple},
};
mod labels;
mod layout;
mod popup;
mod rows;

/// Expose overlay callbacks to the existing controller.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    keyboard_workflows::trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(labels::notes_block_header, module)?)?;
    module.add_function(wrap_pyfunction!(labels::notes_compose_hint, module)?)?;
    module.add_function(wrap_pyfunction!(labels::notes_editor_hint, module)?)?;
    module.add_function(wrap_pyfunction!(labels::notes_empty_text, module)?)?;
    module.add_function(wrap_pyfunction!(labels::notes_event_edit_hint, module)?)?;
    module.add_function(wrap_pyfunction!(labels::notes_header, module)?)?;
    module.add_function(wrap_pyfunction!(labels::notes_hint, module)?)?;
    module.add_function(wrap_pyfunction!(
        layout::notes_append_event_edit_help_panel,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        layout::notes_completion_max_line_chars,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        layout::notes_event_timeline_line_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(layout::notes_pinned_top_lines, module)?)?;
    module.add_function(wrap_pyfunction!(layout::notes_viewport, module)?)?;
    module.add_function(wrap_pyfunction!(layout::notes_with_event_timeline, module)?)?;
    module.add_function(wrap_pyfunction!(popup::notes_append_view_footer, module)?)?;
    module.add_function(wrap_pyfunction!(popup::notes_confirmation_popup, module)?)?;
    module.add_function(wrap_pyfunction!(
        popup::notes_delete_confirmation_line,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(popup::notes_show_confirm_popup, module)?)?;
    module.add_function(wrap_pyfunction!(rows::notes_agent_config_badge, module)?)?;
    module.add_function(wrap_pyfunction!(rows::notes_append_chain_preview, module)?)?;
    module.add_function(wrap_pyfunction!(
        rows::notes_blocked_relation_table,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(rows::notes_chain_marked_row, module)?)?;
    module.add_function(wrap_pyfunction!(rows::notes_truncate_column_cell, module)?)?;
    keyboard_workflows::trace!("result=()");
    Ok(())
}
