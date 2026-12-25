"""Match a confirmed ACC taskbar completion to its exact bound session."""

from pathlib import Path

from ..json_document_cache import file_signature
from ..service_console import show_message


def parse_taskbar_rows(payload):
    """Collect session records from a published ACC taskbar payload.

    Parameters: payload - decoded ACC taskbar document.
    Returns: list of session dictionaries, ignoring malformed containers.
    """
    print(f"payload={object.__repr__(payload)}")
    providers = payload.get("providers", []) if isinstance(payload, dict) else []
    result = []
    for provider in providers if isinstance(providers, list) else []:
        if isinstance(provider, dict):
            rows = provider.get("agents", [])
            if isinstance(rows, list):
                result.extend(row for row in rows if isinstance(row, dict))
    print(object.__repr__(result))
    return result


def require_unique_session(rows, session_id, tmux_name, key):
    """Choose a unique exact identity, preferring the bound ACC registry id.

    Parameters: rows - decoded session records; session_id - saved ACC id; tmux_name - saved tmux name; key - saved tracker key.
    Returns: unique matching record, or None when absent or ambiguous.
    """
    print(f"rows={object.__repr__(rows)} session_id={session_id} tmux_name={tmux_name} key={key}")
    field, identity = next(((field, str(value).strip()) for field, value in (
        ("session_id", session_id), ("tmux_name", tmux_name), ("key", key)
    ) if value and str(value).strip()), ("", ""))
    matches = [row for row in rows if field and str(row.get(field) or "").strip() == identity]
    result = matches[0] if len(matches) == 1 else None
    print(result)
    return result


def completed_session_for(payload, session_id, tmux_name, key):
    """Return ACC's confirmed completion timestamp and name for one bound session.

    Parameters: payload - decoded ACC taskbar document; session_id - saved ACC id; tmux_name - saved tmux name; key - saved tracker key.
    Returns: completion timestamp and session name, or None without a unique confirmed finish.
    """
    print(f"payload={object.__repr__(payload)} session_id={session_id} tmux_name={tmux_name} key={key}")
    rows = parse_taskbar_rows(payload)
    row = require_unique_session(rows, session_id, tmux_name, key)
    result = confirmed_completion(row)
    print(result)
    return result


def confirmed_completion(row):
    """Extract the confirmed finished turn from a matched taskbar row.

    Parameters: row - unique session row or None.
    Returns: completion timestamp and session title, or None for an unconfirmed turn.
    """
    print(f"row={row}")
    result = None
    if row is not None and str(row.get("phase") or "").upper() == "DONE" and not row.get("run_active"):
        timestamp = str(row.get("ready_completed_at") or "").strip()
        if timestamp:
            result = (timestamp, " ".join(str(row.get("title") or "").split()))
    print(result)
    return result


def merge_done_session_rows(payload, registry, done_ids):
    """Add confirmed Done evidence for sessions whose exact source note is done.

    Parameters: payload - decoded ACC taskbar document; registry - saved ACC session records; done_ids - source note ids in the Done collection.
    Returns: taskbar-shaped snapshot with uniquely owned Done sessions represented.
    """
    print(f"payload={object.__repr__(payload)} registry={object.__repr__(registry)} done_ids={done_ids}")
    rows = parse_taskbar_rows(payload)
    owners = {}
    for entry in registry:
        if not isinstance(entry, dict):
            continue
        session_id = str(entry.get("id") or "").strip()
        env = entry.get("launch_env")
        source_id = str(env.get("KBW_IN_PROGRESS_NOTE_ID") or "").strip() if isinstance(env, dict) else ""
        if session_id:
            owners.setdefault(session_id, []).append((source_id, entry))
    replaced = set()
    added = []
    for session_id, matches in owners.items():
        if len(matches) != 1 or not matches[0][0] or matches[0][0] not in done_ids:
            continue
        source_id, entry = matches[0]
        replaced.add(session_id)
        added.append({"session_id": session_id, "tmux_name": str(entry.get("tmux_name") or ""),
                     "phase": "DONE", "run_active": False,
                     "ready_completed_at": "notes-done:" + source_id,
                     "title": str(entry.get("summary") or ""), "_notes_done": True})
    rows = [row for row in rows if str(row.get("session_id") or "").strip() not in replaced]
    result = {"providers": [{"agents": rows + added}]}
    print(object.__repr__(result))
    return result


_STORE_VALUES = {}


def _read_store_once(store, name, read_value):
    """Reuse a value derived from a notes store until its file changes.

    Copying and sorting every note twice a second is the slow part of polling.

    Parameters: store - notes store; name - label of the derived value;
        read_value - callable deriving the value from the sorted entries.
    Returns: the derived value, shared between polls and never modified.
    """
    # No trace here: the completion poller calls this ten times a second.
    path = getattr(store, "path", None)
    try:
        signature = file_signature(Path(path)) if path is not None else None
    except OSError:
        signature = None
    key = (str(path), getattr(store, "collection", None), name)
    cached = _STORE_VALUES.get(key)
    if signature is not None and cached is not None and cached[0] == signature:
        return cached[1]
    value = read_value(store.read_entries_sorted())
    if signature is None:
        _STORE_VALUES.pop(key, None)
    else:
        _STORE_VALUES[key] = (signature, value)
    return value


def _entry_ids(entries):
    """Collect the note ids of one collection.

    Parameters: entries - iterable of notes.
    Returns: the set of ids.
    """
    print(f"entries={object.__repr__(entries)}")
    result = frozenset(entry.id for entry in entries)
    print(object.__repr__(result))
    return result


def _entry_bindings(entries):
    """Collect the session-watch bindings of one collection.

    Parameters: entries - iterable of notes.
    Returns: note ids mapped to ACC session identity tuples.
    """
    print(f"entries={object.__repr__(entries)}")
    result = {}
    for entry in entries:
        binding = (entry.watched_acc_session_id, entry.watched_acc_tmux_name, entry.watched_acc_key)
        if any(binding):
            result[entry.id] = binding
    print(result)
    return result


def read_done_session_snapshot(done_store, registry_reader):
    """Read exact ACC session ownership and source note identities in Done.

    Parameters: done_store - Done notes store; registry_reader - ACC session registry reader.
    Returns: registry records for this notes document and its Done note ids.
    """
    print(f"done_store={object.__repr__(done_store)} registry_reader={registry_reader}")
    if done_store is None:
        result = ([], set())
        print(result)
        return result
    path = Path(done_store.path).resolve()
    registry = []
    # Many sessions name the same few files, so resolve each name once.
    matches = {}
    for entry in registry_reader():
        env = entry.get("launch_env") if isinstance(entry, dict) else None
        source = env.get("KBW_NOTES_FILE") if isinstance(env, dict) else None
        if not source:
            continue
        source = str(source)
        if source not in matches:
            matches[source] = Path(source).expanduser().resolve() == path
        if matches[source]:
            registry.append(entry)
    result = (registry, _read_store_once(done_store, "ids", _entry_ids))
    print(object.__repr__(result))
    return result


class AccCompletionTracker:
    """Remember the last observed completion separately for each note binding."""

    def __init__(self):
        """Initialize in-memory completion observations.

        Parameters: self - completion tracker.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._observations = {}
        print(None)

    def observe(self, note_id, binding, payload):
        """Report a newly confirmed completion after the binding was observed.

        Parameters: self - completion tracker; note_id - stable note identity; binding - session id, tmux name and tracker key; payload - ACC taskbar document.
        Returns: new completion timestamp and session name, or None.
        """
        print(f"self={object.__repr__(self)} note_id={note_id} binding={binding} payload={object.__repr__(payload)}")
        result = None
        rows = parse_taskbar_rows(payload)
        row = require_unique_session(rows, *binding)
        if row is not None:
            completion = confirmed_completion(row)
            current = str(row.get("ready_completed_at") or "").strip()
            previous = self._observations.get(note_id)
            if previous is not None and previous[0] == binding:
                old_stamp = previous[1]
                if completion is not None and completion[0] != old_stamp:
                    result = completion
                self._observations[note_id] = (binding, completion[0] if completion else old_stamp)
            else:
                self._observations[note_id] = (binding, current)
                if completion is not None and row.get("_notes_done") is True:
                    result = completion
        print(result)
        return result


    def forget(self, note_id):
        """Discard the baseline for a note whose binding has been removed.

        Parameters: self - completion tracker; note_id - stable note identity.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_id={note_id}")
        self._observations.pop(note_id, None)
        print(None)


class AccCompletionWatch:
    """Track unacknowledged session completions for the current note bindings."""

    def __init__(self):
        """Initialize a completion tracker and an empty alert collection.

        Parameters: self - completion watch.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._tracker = AccCompletionTracker()
        self._bindings = {}
        self._alerts = {}
        print(None)

    def poll(self, bindings, payload):
        """Observe one ACC snapshot for each bound note and retain new alerts.

        Parameters: self - completion watch; bindings - note ids to exact session identity tuples; payload - ACC taskbar document.
        Returns: current unacknowledged alerts keyed by note id.
        """
        print(f"self={object.__repr__(self)} bindings={bindings} payload={object.__repr__(payload)}")
        for note_id in self._bindings.keys() - bindings.keys():
            self._tracker.forget(note_id)
        for note_id in list(self._alerts):
            if note_id not in bindings or self._bindings.get(note_id) != bindings[note_id]:
                del self._alerts[note_id]
        for note_id, binding in bindings.items():
            completion = self._tracker.observe(note_id, binding, payload)
            if completion is not None:
                self._alerts[note_id] = completion
        self._bindings = dict(bindings)
        result = dict(self._alerts)
        print(result)
        return result

    def acknowledge(self, note_id):
        """Clear one displayed completion without changing its note or session.

        Parameters: self - completion watch; note_id - stable note identity.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_id={note_id}")
        self._alerts.pop(note_id, None)
        print(None)


class AccCompletionPoller:
    """Read bindings and ACC state on a worker and publish alert changes."""

    def __init__(self, read_bindings, read_payload, on_change, interval=0.5, on_tick=None, read_done_sessions=None):
        """Prepare an independently stoppable polling worker.

        Parameters: self - completion poller; read_bindings - note-binding reader; read_payload - ACC snapshot reader; on_change - alert callback; interval - seconds between polls; on_tick - optional animation callback; read_done_sessions - optional registry and Done snapshot reader.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} read_bindings={read_bindings} read_payload={read_payload} on_change={on_change} interval={interval} on_tick={on_tick} read_done_sessions={read_done_sessions}")
        import threading

        self._read_bindings = read_bindings
        self._read_payload = read_payload
        self._read_done_sessions = read_done_sessions
        self._on_change = on_change
        self._on_tick = on_tick
        self._interval = max(float(interval), 0.1)
        self._watch = AccCompletionWatch()
        self._alerts = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        print(None)

    def poll_once(self):
        """Read current inputs and notify consumers when alerts change.

        Parameters: self - completion poller.
        Returns: a copy of the current pending alerts.
        """
        print(f"self={object.__repr__(self)}")
        bindings = self._read_bindings()
        payload = self._read_payload()
        if self._read_done_sessions is not None:
            registry, done_ids = self._read_done_sessions()
            payload = merge_done_session_rows(payload, registry, done_ids)
        with self._lock:
            alerts = self._watch.poll(bindings, payload)
            changed = alerts != self._alerts
            self._alerts = alerts
            result = dict(alerts)
        if changed:
            self._on_change(dict(result))
        if result and self._on_tick is not None:
            self._on_tick(dict(result))
        print(result)
        return result

    def acknowledge(self, note_id):
        """Acknowledge a displayed note alert and notify consumers of the change.

        Parameters: self - completion poller; note_id - stable note identity.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} note_id={note_id}")
        with self._lock:
            self._watch.acknowledge(note_id)
            changed = note_id in self._alerts
            self._alerts.pop(note_id, None)
            result = dict(self._alerts)
        if changed:
            self._on_change(result)
        print(None)

    def start(self):
        """Start a daemon worker unless this poller is already running.

        Parameters: self - completion poller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        import threading

        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="notes-acc-completions", daemon=True)
            self._thread.start()
        print(None)

    def stop(self):
        """Stop the polling worker without modifying note or session data.

        Parameters: self - completion poller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            if not self._thread.is_alive():
                self._thread = None
        print(None)

    def _run(self):
        """Poll until stopped, waiting between reads without blocking input.

        Parameters: self - completion poller.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception as error:
                show_message(f"ACC completion polling failed: {error!r}")
            self._stop.wait(self._interval)
        print(None)


def read_note_bindings(stores):
    """Read session-watch bindings from each active notes collection.

    Parameters: stores - iterable of optional notes stores.
    Returns: stable note ids mapped to ACC session identity tuples.
    """
    print(f"stores={object.__repr__(stores)}")
    result = {}
    for store in stores:
        if store is None:
            continue
        result.update(_read_store_once(store, "bindings", _entry_bindings))
    print(result)
    return result
