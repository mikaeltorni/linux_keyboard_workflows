//! Image attachment selection and worker operations.
use super::*;

/// Clamp the image cursor after opening or changing an attachment list.
/// Parameters: c - controller; names - current attachment names.
/// Returns: None.
fn clamp(c: &Obj, names: &Obj) -> PyResult<()> {
    trace!("c=<notes> names=<private>");
    let index = c.getattr("_image_cursor")?.extract::<usize>()?;
    c.setattr("_image_cursor", index.min(names.len()?.saturating_sub(1)))?;
    trace!("result=()");
    Ok(())
}

/// Open the attachment manager for the compose draft or selected card.
/// Parameters: c - controller; compose - use draft; history - use archive; paste - import from clipboard.
/// Returns: None.
#[pyfunction]
pub(super) fn open_images(c: &Obj, compose: bool, history: bool, paste: bool) -> PyResult<()> {
    trace!("c=<notes> compose={compose} history={history} paste={paste}");
    let context = PyDict::new(c.py());
    let names = if compose {
        context.set_item("kind", "compose")?;
        c.getattr("_compose_images")?
    } else {
        let Some(index) = cursor(c, &c.getattr("notes")?)? else {
            trace!("result=()");
            return Ok(());
        };
        let (store, row) = if history {
            (
                c.call_method0("_aux_store")?,
                c.getattr("entries")?.get_item(index)?,
            )
        } else {
            (
                c.call_method1("_store_for_section", (c.call_method0("_cursor_section")?,))?,
                c.call_method1("_entry_at_unified_index", (index,))?,
            )
        };
        if row.is_none() {
            trace!("result=()");
            return Ok(());
        }
        context.set_item("kind", "note")?;
        context.set_item("store", store)?;
        context.set_item("note_id", row.getattr("id")?)?;
        row.getattr("images")?
    };
    c.setattr("_image_context", context)?;
    clamp(c, &names)?;
    c.setattr("mode", "images")?;
    paint(c, "images")?;
    if paste {
        c.call_method(
            "_queue_image_import",
            (),
            Some(&[("clipboard", true)].into_py_dict(c.py())?),
        )?;
    }
    trace!("result=()");
    Ok(())
}

/// Check whether the image context refers to a draft.
/// Parameters: context - optional attachment target.
/// Returns: true for a compose draft.
fn draft(context: &Obj) -> PyResult<bool> {
    trace!("context=<private>");
    let result = !context.is_none() && context.call_method1("get", ("kind",))?.eq("compose")?;
    trace!("result={result}");
    Ok(result)
}

/// Resolve a valid persisted note context before accessing attachments.
/// Parameters: context - optional attachment target; kind - accepted store class.
/// Returns: store and identity or None.
fn owner<'py>(context: &Obj<'py>, kind: &Obj) -> PyResult<Option<(Obj<'py>, Obj<'py>)>> {
    trace!("context=<private> kind=<store class>");
    if !context.is_none() {
        let store = context.call_method1("get", ("store",))?;
        let id = context.call_method1("get", ("note_id",))?;
        if store.is_instance(kind)? && id.is_instance_of::<PyString>() {
            trace!("result=(<store>,<private>)");
            return Ok(Some((store, id)));
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Close attachments and restore the originating screen.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
pub(super) fn leave_images(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let mode = if draft(&c.getattr("_image_context")?)? {
        "compose"
    } else {
        "view"
    };
    c.setattr("_image_context", c.py().None())?;
    c.setattr("_pending_image_delete", c.py().None())?;
    c.setattr("mode", mode)?;
    paint(c, mode)?;
    trace!("result=()");
    Ok(())
}

/// Read draft or persisted attachments by identity.
/// Parameters: c - controller; kind - accepted store class.
/// Returns: current attachment names.
#[pyfunction]
pub(super) fn image_names<'py>(c: &Obj<'py>, kind: &Obj) -> PyResult<Obj<'py>> {
    trace!("c=<notes> kind=<store class>");
    let context = c.getattr("_image_context")?;
    let mut result = PyList::empty(c.py()).into_any();
    if draft(&context)? {
        result = c.getattr("_compose_images")?;
    } else if let Some((store, id)) = owner(&context, kind)? {
        if let Some((_, row)) = find(&store.call_method0("read_entries_sorted")?, &id)? {
            result = row.getattr("images")?;
        }
    }
    trace!("result=<private>");
    Ok(result)
}

/// Route a worker import to draft storage or an existing note.
/// Parameters: c - controller; context - captured target; kind - accepted store class; clipboard - skip file picker.
/// Returns: imported attachment names.
#[pyfunction]
pub(super) fn import_images<'py>(
    c: &Obj<'py>,
    context: &Obj<'py>,
    kind: &Obj,
    clipboard: bool,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> context=<private> kind=<store class> clipboard={clipboard}");
    let manager = c.getattr("image_manager")?;
    let result = if draft(context)? {
        if clipboard {
            manager.call_method0("import_clipboard")?
        } else {
            manager.call_method1("import_files", (manager.call_method0("pick_files")?,))?
        }
    } else if let Some((store, id)) = owner(context, kind)? {
        if clipboard {
            manager.call_method1("attach_clipboard", (store, id))?
        } else {
            manager.call_method1(
                "attach_files",
                (store, id, manager.call_method0("pick_files")?),
            )?
        }
    } else {
        PyList::empty(c.py()).into_any()
    };
    trace!("result=<private>");
    Ok(result)
}

/// Discard an owned draft image or detach the named note image.
/// Parameters: c - controller; context - captured target; kind - accepted store class; name - image name.
/// Returns: whether removal succeeded.
#[pyfunction]
pub(super) fn remove_image(c: &Obj, context: &Obj, kind: &Obj, name: &Obj) -> PyResult<bool> {
    trace!("c=<notes> context=<private> kind=<store class> name=<private>");
    let mut removed = false;
    if draft(context)? {
        removed = c.getattr("_compose_images")?.contains(name)?;
        if removed {
            c.getattr("image_manager")?
                .call_method1("discard_draft_images", (PyList::new(c.py(), [name])?,))?;
        }
    } else if let Some((store, id)) = owner(context, kind)? {
        removed = c
            .getattr("image_manager")?
            .call_method1("remove_attachment", (store, id, name))?
            .is_truthy()?;
    }
    trace!("result={removed}");
    Ok(removed)
}

/// Apply completed edits and refresh the currently visible screen.
/// Parameters: c - controller; result - pending action and names or None.
/// Returns: None.
#[pyfunction]
pub(super) fn drain_images(c: &Obj, result: &Obj) -> PyResult<()> {
    trace!("c=<notes> result=<private>");
    if !result.is_none() {
        if draft(&c.getattr("_image_context")?)? {
            let action = result.get_item(0)?;
            let names = result.get_item(1)?;
            let images = c.getattr("_compose_images")?;
            if action.eq("import")? {
                for name in names.try_iter()? {
                    let name = name?;
                    if !images.contains(&name)? {
                        images.call_method1("append", (name,))?;
                    }
                }
            } else if action.eq("remove")? {
                let keep = PyList::empty(c.py());
                for name in images.try_iter()? {
                    let name = name?;
                    if !names.contains(&name)? {
                        keep.append(name)?;
                    }
                }
                c.setattr("_compose_images", keep)?;
            }
        }
        clamp(c, &c.call_method0("_image_names")?)?;
        if c.getattr("active")?.is_truthy()? {
            let mode = c.getattr("mode")?;
            if mode.eq("images")? {
                paint(c, "images")?;
            } else if mode.eq("view")? {
                c.call_method0("_reload_active_lists")?;
                paint(c, "view")?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}
