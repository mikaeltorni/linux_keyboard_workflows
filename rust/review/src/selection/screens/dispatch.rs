//! Seed skill and project selections from the current catalog.
use super::*;

/// Open dispatch skills with valid saved choices checked.
/// Parameters: c - controller; api - skill provider.
/// Returns: None.
pub(super) fn skills(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens>");
    let row = c.call_method1("_entry_at_unified_index", (c.getattr("cursor")?,))?;
    if row.is_none() {
        trace!("result=()");
        return Ok(());
    }
    let catalog = api.call_method0("read_dispatch_skills")?;
    c.setattr("_dispatch_skill_catalog", &catalog)?;
    if !catalog.is_truthy()? {
        event!(c, "notes_mode.py__enter_dispatch_skills_empty_catalog");
        trace!("result=()");
        return Ok(());
    }
    let id = row.getattr("id")?;
    c.setattr("_dispatch_skill_note_id", &id)?;
    c.setattr("_dispatch_skill_cursor", 0)?;
    let saved = c.getattr("store")?.call_method0("read_entries_sorted")?;
    let source = find(&saved, &id)?.map_or(row, |(_, entry)| entry);
    let picked = PyList::empty(c.py());
    for name in source.getattr("dispatch_skills")?.try_iter()? {
        let name = name?;
        for skill in catalog.try_iter()? {
            if skill?.getattr("name")?.eq(&name)? {
                picked.append(name)?;
                break;
            }
        }
    }
    c.setattr("_dispatch_skill_picked", &picked)?;
    c.setattr("mode", "dispatch_skills")?;
    event!(c,"notes_mode.py__enter_dispatch_skills","note_id"=>id,"catalog"=>catalog.len()?,"picked"=>picked.call_method0("copy")?);
    paint(c, "dispatch_skills")?;
    trace!("result=()");
    Ok(())
}

/// Check whether a project has a nonblank checkout path.
/// Parameters: project - candidate project.
/// Returns: true for a selectable checkout.
pub(super) fn has_repo(project: &Obj) -> PyResult<bool> {
    trace!("project=<private>");
    let path = project.getattr("path")?;
    let result = path.is_truthy()? && path.call_method0("strip")?.is_truthy()?;
    trace!("result={result}");
    Ok(result)
}

/// Start scoped or global skill dispatch.
/// Parameters: c - controller; api - skill provider; project - preselected project or None.
/// Returns: None.
pub(super) fn prompt(c: &Obj, api: &Obj, project: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens> project=<private>");
    let scoped = !project.is_none();
    if scoped && !has_repo(project)? {
        event!(c,"notes_mode.py__enter_dispatch_prompt_for_project_no_repo","project_id"=>project.getattr("id")?);
        trace!("result=()");
        return Ok(());
    }
    let catalog = api.call_method0("read_dispatch_skills")?;
    c.setattr("_dispatch_prompt_catalog", &catalog)?;
    if !catalog.is_truthy()? {
        if scoped {
            event!(c,"notes_mode.py__enter_dispatch_prompt_for_project_empty_catalog","project_id"=>project.getattr("id")?);
        } else {
            event!(c, "notes_mode.py__enter_dispatch_prompt_empty_catalog");
        }
        trace!("result=()");
        return Ok(());
    }
    let rows = PyList::empty(c.py());
    let ids = PyList::empty(c.py());
    if scoped {
        rows.append(project)?;
        ids.append(project.getattr("id")?)?;
    } else {
        for row in c
            .getattr("store")?
            .call_method0("read_projects")?
            .try_iter()?
        {
            let row = row?;
            if has_repo(&row)? {
                rows.append(row)?;
            }
        }
    }
    c.setattr("_dispatch_prompt_rows", &rows)?;
    if rows.is_empty() {
        event!(c, "notes_mode.py__enter_dispatch_prompt_no_repo_projects");
        trace!("result=()");
        return Ok(());
    }
    c.setattr("_dispatch_prompt_projects", ids)?;
    c.setattr("_dispatch_prompt_scoped", scoped)?;
    c.setattr("_dispatch_prompt_stage", "skills")?;
    c.setattr("_dispatch_prompt_skills", PyList::empty(c.py()))?;
    c.setattr("_dispatch_prompt_cursor", 0)?;
    c.getattr("_dispatch_prompt_editor")?
        .call_method1("reset", ("",))?;
    c.setattr("mode", "dispatch_prompt")?;
    if scoped {
        event!(c,"notes_mode.py__enter_dispatch_prompt_for_project","catalog"=>catalog.len()?,"project_id"=>project.getattr("id")?,"project"=>project.getattr("name")?);
    } else {
        event!(c,"notes_mode.py__enter_dispatch_prompt","catalog"=>catalog.len()?,"projects"=>rows.len());
    }
    paint(c, "dispatch_prompt")?;
    trace!("result=()");
    Ok(())
}
