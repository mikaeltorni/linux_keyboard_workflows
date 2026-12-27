"""Apply native note field edits within the store's existing write lock."""
from .. import native
from ..lazy_facade import facade_loader

_facade = facade_loader(__package__, "notes_store")

# Preserve the existing change history and structured event names.
_UPDATES = {
    "schedule": ("schedule", ("schedule_duration",)),
    "deadline": ("deadline", ("deadline",)),
    "notify_before": ("notify-before", ("notify_before", "notify")),
    "event_date": ("event date", ("event_date", "recurrence")),
    "event_end": ("event end", ("event_end",)),
    "recurrence": ("recurrence", ("recurrence",)),
    "recurrence_window": ("recurrence window", ("recurrence_start", "recurrence_end")),
}
_TOGGLES = {
    "notification": ("notification", "notify"),
    "night_mode": ("night mode", "night_mode"),
    "cannot_one_agent": ("cannot-one-agent mark", "cannot_one_agent"),
    "pin": ("pin", "pinned"),
    "bench": ("bench", "benched"),
}


def _require_ordered_bounds(start, end):
    """Reject an inverted interval before reading the document.
    Parameters: start - optional normalized first day; end - optional normalized last day.
    Returns: None.
    """
    print(f"start={start} end={end}")
    if start is not None and end is not None and start > end:
        raise ValueError(f"recurrence start {start} is after end {end}")
    print(None)


def _patch(target, action, values):
    """Pass only metadata required for the selected edit to Rust.
    Parameters: target - selected note; action - edit name; values - normalized inputs.
    Returns: replacement fields, or None for a protected deadline.
    """
    print(f"target=<private note> action={action} values={values}")
    arguments = dict(values)
    if action in _TOGGLES:
        arguments["enabled"] = bool(getattr(target, _TOGGLES[action][1]))
    elif action == "schedule":
        arguments["blocked"] = target.blocked_on is not None
        arguments["now"] = _facade().datetime.now(_facade().timezone.utc).isoformat(
            timespec="microseconds"
        )
    elif action in ("deadline", "recurrence", "event_end"):
        arguments["dated"] = target.event_date is not None
    elif action == "recurrence_window":
        arguments["repeating"] = target.is_recurring()
    result = native.call("notes_edit", action=action, **arguments)
    print(result)
    return result


def _report(store, action, updated):
    """Record a committed edit and dismiss disabled alerts outside the lock.
    Parameters: store - owning collection; action - edit name; updated - saved note.
    Returns: None.
    """
    print(f"store={object.__repr__(store)} action={action} updated=<private note>")
    if action in _TOGGLES:
        label, field = _TOGGLES[action]
        event = "benched" if action == "bench" else action
        name = "enabled" if action == "notification" else field
        details = {name: getattr(updated, field)}
        verb = "toggle"
    else:
        label, fields = _UPDATES[action]
        details = {field: getattr(updated, field) for field in fields}
        event = action
        verb = "update"
    store.logger.info(f"notes_store.py:{verb}_{event}_at", note_id=updated.id, **details)
    store._record_change(f"{verb.title()} note {label}")
    if action == "notification" and not updated.notify:
        store._emit_notification_dismissed(updated.id)
    print(None)


def edit_selected(store, sorted_index, action, **values):
    """Write a patch to the selected note while preserving unknown document fields.
    Parameters: store - owning collection; sorted_index - sorted row; action - edit name; values - normalized inputs.
    Returns: selected note after editing or None if absent.
    """
    print(f"store={object.__repr__(store)} sorted_index={sorted_index} action={action} values={values}")
    if action == "recurrence_window":
        _require_ordered_bounds(values["start"], values["end"])
    with store._lock:
        document = store._read_document()
        target = store._entry_at(document, sorted_index)
        if target is None:
            print(None)
            return None
        patch = _patch(target, action, values)
        if patch is None:
            print("result=<private note>")
            return target
        updated = _facade().NoteEntry(**{**_facade().asdict(target), **patch})
        store._replace(document, updated)
        store._write_document(document)
    _report(store, action, updated)
    print("result=<private note>")
    return updated
