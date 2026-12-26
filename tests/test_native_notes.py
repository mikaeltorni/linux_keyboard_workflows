"""The native notes document behaves like the Python store on the same files."""

import copy
import json
import random
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from src.notes.document_lock import document_lock
from src.notes.notes_store import NotesStore, _parse_datetime
from tests.native_tools import PROJECT, example
from tests.notes_documents import COLLECTIONS, CURRENT_VERSION, document_for

JUNK = (None, True, 0, 1, 7, -1, 1.0, 2.5, "", " ", "x", "p1", "00:61:00", "1:2:3", [], ["x"], [1], [" "], {}, {"a": 1})


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Keep locks and the project catalogue inside the test folder.

    Parameters: tmp_path - isolated folder; monkeypatch - environment override.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("ACC_PROJECTS_BACKEND", str(tmp_path / "absent.py"))
    monkeypatch.delenv("ACC_PROJECTS_FILE", raising=False)
    print(None)


def native(command, path, argument=""):
    """Run the native driver.

    Parameters: command - driver command; path - its file; argument - command detail.
    Returns: the decoded reply holding either `ok` or `error`.
    """
    print(f"command={command} path={path} argument=<{len(str(argument))} characters>")
    done = subprocess.run(
        [str(example("notes_document")), command, str(path), str(argument)],
        capture_output=True, timeout=60, check=True,
    )
    result = json.loads(done.stdout)
    print(f"result={list(result)}")
    return result


def python_read(path):
    """Read a document with the Python store.

    Parameters: path - notes document.
    Returns: the reply shape of `native`.
    """
    print(f"path={path}")
    store = NotesStore(path=path, collection="current_notes")
    try:
        with store._lock:
            result = {"ok": dict(store._read_document())}
    except Exception as error:  # Any refusal counts; Python raises several types.
        result = {"error": repr(error)}
    print(f"result={list(result)}")
    return result


def pair(tmp_path, payload):
    """Write the same bytes for each implementation.

    Parameters: tmp_path - isolated folder; payload - file contents.
    Returns: the Python and native document paths.
    """
    print(f"tmp_path={tmp_path} payload=<{len(payload)} bytes>")
    paths = []
    for name in ("python", "native"):
        folder = tmp_path / name
        folder.mkdir(exist_ok=True)
        (folder / "notes.json").write_bytes(payload)
        paths.append(folder / "notes.json")
    print(paths)
    return paths


def encoded(document):
    """Encode a document exactly as the Python store saves it.

    Parameters: document - notes mapping.
    Returns: UTF-8 bytes.
    """
    print("document=<private>")
    result = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()
    print(f"bytes={len(result)}")
    return result


def without_new_ids(document):
    """Blank values created during a version 1 upgrade.

    Parameters: document - upgraded document.
    Returns: a comparable copy.
    """
    print("document=<private>")
    result = copy.deepcopy(document)
    for _, name in COLLECTIONS:
        for note in result[name]:
            assert len(note["id"]) == 36 and _parse_datetime(note["created_at"])
            note["id"] = note["created_at"] = ""
    print("result=<private>")
    return result


@pytest.mark.parametrize("version", range(1, CURRENT_VERSION + 1))
def test_every_version_upgrades_like_python(tmp_path, version):
    """Compare the returned document and the saved file.

    Parameters: tmp_path - isolated folder; version - stored schema version.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} version={version}")
    old, new = pair(tmp_path, encoded(document_for(version)))
    expected, actual = python_read(old)["ok"], native("read", new)["ok"]
    saved, native_saved = json.loads(old.read_bytes()), json.loads(new.read_bytes())
    if version == 1:
        expected, actual, saved, native_saved = map(
            without_new_ids, (expected, actual, saved, native_saved)
        )
    assert actual == expected
    assert native_saved == saved == expected
    assert [path.name for path in new.parent.iterdir()] == ["notes.json"]
    print(None)


@pytest.mark.parametrize("version", (None, 0, 24, 99, "23", 7.5))
def test_unknown_versions_stay_opaque(tmp_path, version):
    """Reading and saving must not touch a version this revision does not know.

    Parameters: tmp_path - isolated folder; version - stored metadata.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} version={version}")
    payload = encoded(document_for(CURRENT_VERSION) | {"version": version})
    old, new = pair(tmp_path, payload)
    assert native("read", new) == python_read(old)
    assert native("rewrite", new) == {"ok": None}
    assert new.read_bytes() == payload
    print(None)


def test_saved_bytes_match_python(tmp_path):
    """Rewrite a document full of unknown and unusual values.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    document = document_for(CURRENT_VERSION, notes=3)
    document["odd"] = ["".join(map(chr, range(0xA0))), 1e300, -0.0, 0.1, 10**40, {"å": [[], {}, [[]]]}]
    payload = encoded(document)
    _, path = pair(tmp_path, payload)
    assert native("rewrite", path) == {"ok": None}
    assert path.read_bytes() == payload
    print(None)


@pytest.mark.parametrize(
    "payload",
    (
        b"", b"{", b"null", b"[]", b"3", b"{}", b"\xff\xfe", b"\xef\xbb\xbf{}", b'{"version": 2}',
        b'{"version": 1, "current_notes": [1], "used_notes": []}',
        b'{"version": 22, "current_notes": {}}',
        encoded(document_for(CURRENT_VERSION))[:-40],
        encoded(document_for(CURRENT_VERSION)) + b"}",
        encoded(document_for(9) | {"tags": 4}),
        encoded(document_for(CURRENT_VERSION)).replace(b"caf\xc3\xa9", b"caf\xc3"),
    ),
)
def test_damaged_files_are_refused_and_kept(tmp_path, payload):
    """Refuse a damaged file for reading and for writing without changing it.

    Parameters: tmp_path - isolated folder; payload - damaged contents.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} payload=<{len(payload)} bytes>")
    old, new = pair(tmp_path, payload)
    assert "error" in python_read(old)
    assert old.read_bytes() == payload
    for command in ("read", "rewrite", "append"):
        assert "error" in native(command, new, "1")
    assert new.read_bytes() == payload
    assert [path.name for path in new.parent.iterdir()] == ["notes.json"]
    print(None)


def broken_documents():
    """Change one field at a time in every record type.

    Parameters: none.
    Returns: descriptions and documents, valid and invalid.
    """
    print("parameters=none")
    base = document_for(CURRENT_VERSION, notes=1)
    extra = {
        "agent_codex_instance", "agent_task", "agent_worktree", "dispatch_skills",
        "system_tags", "original_text", "chronotype", "watched_acc_key",
    }
    # Another version number selects an upgrade, which has its own tests.
    spots = [((), name) for name in base if name != "version"]
    for name in ("projects", "tags", "groups", "agent_presets"):
        spots += [((name, 0), field) for field in {*base[name][0], "path", "workspace", "hidden"}]
    for name in ("current_notes", "blocked_notes"):
        spots += [((name, 0), field) for field in {*base[name][0], *extra}]
    spots += [(("browse_filters",), name) for name in base["browse_filters"]]
    spots += [(("workspace_filters",), name) for name in ("3", "x", "")]
    spots += [(("workspace_placements", "3"), name) for name in ("monitor", "tile")]
    result = []
    for steps, field in spots:
        values = [*JUNK, "2030-01-01T10:00+02:00", "2030-01-01T10:00", "high", "night", " LEFT ",
                  "a" * 32 + ".PNG", ["a" * 32 + ".png"], ["../" + "a" * 29 + ".png"], [0, 0, 256],
                  [0, 0, True], [9, 9, 9], ["p1"], ["t1"], 10, 11, 10**30]
        for value in [*values, KeyError]:
            document = copy.deepcopy(base)
            target = document
            for step in steps:
                target = target[step]
            if value is KeyError:
                target.pop(field, None)
            else:
                target[field] = value
            result.append((f"{steps}/{field}={value!r}", document))
    print(f"count={len(result)}")
    return result


def test_validation_accepts_and_refuses_the_same_documents(tmp_path):
    """Compare the verdict for every single-field change.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    different, accepted = [], 0
    path = tmp_path / "notes.json"
    for label, document in broken_documents():
        try:
            NotesStore._validate_document(document)
            expected = True
        except Exception:  # Any refusal counts; Python raises several types.
            expected = False
        path.write_bytes(encoded(document))
        actual = "ok" in native("read", path)
        accepted += actual
        if actual != expected:
            different.append((label, expected, actual))
    assert different == []
    assert accepted > 500
    print(None)


def test_timestamps_parse_like_python(tmp_path):
    """Compare native parsing with the independent standard-library ISO parser.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    chance = random.Random(4)
    dates = ("2030-01-31", "20300131", "2030-W05-4", "2030W054", "2030-W05", "2030W05", "2028-02-29",
             "2027-02-29", "2026-W53-7", "2027-W53-1", "0001-01-01", "9999-12-31", "2030-13-01")
    # Python ignores some stray characters, but only before an offset.
    stray = ("103", "10:", "10:305", "10:30:", "10:30:00x", "10:30:00.", "10:3", "10ø", "10:30:00.5x",
             "10:30:00.123456x", "10:30:00.12345678,x",
             "1030591", "10305912", "10305912345678", "10Z", "10+")
    clocks = (*stray, "", "10", "1030", "10:30", "103059", "10:30:59", "10:30:59.5", "103059,123456789",
              "24:00", "24:01", "23:59:60", "10:30:5", "24", "10.5", "1030.5")
    zones = ("", "Z", "z", "+02", "-0230", "+02:30", "-00:00", "+23:59:59.999999", "+24:00", "+01:60",
             "+01:59:60", "Z1", "+", "+02:30:15")
    values = [f"{date}{mark}{clock}{zone}" for date in dates for mark in "T ø-" for clock in clocks for zone in zones]
    for value in chance.sample(values, 6000):
        text = list(value)
        for _ in range(chance.randint(1, 2)):
            text[chance.randrange(len(text))] = chance.choice("0123456789:-+.,TWZ ")
        values.append("".join(text)[: chance.randint(5, 40)])
    source = tmp_path / "values.json"
    source.write_text(json.dumps(values), encoding="utf-8")
    epoch = datetime.fromisoformat("1970-01-01T00:00+00:00")
    microsecond = epoch.resolution
    different, valid = [], 0
    for value, actual in zip(values, native("instants", source)["ok"], strict=True):
        try:
            moment = datetime.fromisoformat(value)
            if moment.tzinfo is None:
                raise ValueError("note timestamps must include a timezone")
            expected = [(moment.replace(tzinfo=None) - epoch.replace(tzinfo=None) - moment.utcoffset()) // microsecond,
                        moment.utcoffset() // microsecond]
        except ValueError:
            expected = None
        valid += expected is not None
        if actual != expected:
            different.append((value, expected, actual))
    assert different[:20] == []
    assert valid > 1000
    print(None)


def test_python_datetime_wrapper_matches_standard_library():
    """Verify native constructor fields preserve local time and offset exactly.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    values = (
        "2030-W05-4T10:30:59.123456+02:30",
        "2028-02-29 23:59:59.999999-05:00",
        "0001-01-01T00:00+00:00",
        "9999-12-31T23:59:59.999999+02:00",
    )
    for value in values:
        expected = datetime.fromisoformat(value)
        actual = _parse_datetime(value)
        assert (actual.replace(tzinfo=None), actual.utcoffset()) == (
            expected.replace(tzinfo=None),
            expected.utcoffset(),
        )
    with pytest.raises(ValueError, match="timezone"):
        _parse_datetime("2030-01-01T10:00:00")
    print(None)


@pytest.mark.parametrize("used", (None, "old\r\n\r\n  gammel ☕ \x0bnext\u2028last"))
def test_legacy_text_files_are_imported(tmp_path, used):
    """Import text notes when no document exists.

    Parameters: tmp_path - isolated folder; used - archived notes file contents.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} used={used!r}")
    saved = []
    for name in ("python", "native"):
        folder = tmp_path / name
        folder.mkdir()
        if used is not None:
            (folder / "notes.txt").write_bytes(b" first\x1c\nsecond \n\n")
            (folder / "used_notes.txt").write_bytes(used.encode())
        path = folder / "notes.json"
        if name == "python":
            NotesStore(path=path, collection="current_notes", legacy_current_path=folder / "notes.txt",
                       legacy_used_path=folder / "used_notes.txt").read_entries_sorted()
        else:
            assert "ok" in native("read", path)
        saved.append(path.exists() and without_new_ids(json.loads(path.read_bytes())))
    assert saved[0] == saved[1]
    assert bool(saved[1]) == (used is not None)
    print(None)


def test_failed_save_keeps_the_old_file(tmp_path):
    """Refuse a save in a folder that cannot hold the replacement.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    payload = encoded(document_for(CURRENT_VERSION))
    _, path = pair(tmp_path, payload)
    path.parent.chmod(0o500)
    try:
        assert "cannot save" in native("rewrite", path)["error"]
    finally:
        path.parent.chmod(0o700)
    assert path.read_bytes() == payload
    print(None)


@pytest.mark.parametrize("linked", (False, True))
def test_native_lock_excludes_python(tmp_path, linked):
    """Hold the native lock while Python tries to read.

    Parameters: tmp_path - isolated folder; linked - whether Python uses a symbolic link.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} linked={linked}")
    folder = tmp_path / "Å data"
    folder.mkdir()
    (tmp_path / "link").symlink_to("Å data/../Å data")
    seen = (tmp_path / "link" if linked else folder) / "missing.json"
    holder = subprocess.Popen(
        [str(example("notes_document")), "hold", str(folder / "missing.json")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    assert holder.stdout.readline() == "held\n"
    code = "import sys\nfrom src.notes.document_lock import document_lock\nwith document_lock(sys.argv[1]): print('entered')"
    waiting = subprocess.Popen([sys.executable, "-c", code, str(seen)], cwd=PROJECT, stdout=subprocess.PIPE, text=True)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            waiting.wait(timeout=1.5)
        holder.communicate("\n", timeout=10)
        assert waiting.communicate(timeout=10)[0] == "entered\n"
    finally:
        holder.kill()
        waiting.kill()
    with document_lock(seen):
        blocked = subprocess.Popen(
            [str(example("notes_document")), "read", str(folder / "missing.json")], stdout=subprocess.PIPE
        )
        time.sleep(0.5)
        assert blocked.poll() is None
    assert blocked.wait(timeout=10) == 0
    print(None)


def test_concurrent_writers_lose_nothing(tmp_path):
    """Append from Python and native processes at once while reading the file.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    count = 40
    path = tmp_path / "notes.json"
    original = document_for(9)
    path.write_bytes(encoded(original))
    code = (
        "import sys\nfrom pathlib import Path\nfrom src.notes.notes_store import NotesStore\n"
        "for index in range(int(sys.argv[2])):\n"
        "    NotesStore(path=Path(sys.argv[1]), collection='current_notes').add(f'python {index}')\n"
    )
    python = [sys.executable, "-c", code, str(path), str(count)]
    rust = [str(example("notes_document")), "append", str(path), str(count)]
    writers = [
        subprocess.Popen(command, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        for command in (python, rust, python, rust, rust)
    ]
    reads = 0
    while any(writer.poll() is None for writer in writers):
        json.loads(path.read_bytes())
        reads += 1
    for writer in writers:
        assert writer.returncode == 0
    assert b"error" not in b"".join(writer.stdout.read() for writer in writers)
    notes = json.loads(path.read_bytes())["current_notes"]
    texts = [note["text"] for note in notes]
    assert len({note["id"] for note in notes}) == len(notes) == 5 * count + 2
    assert all(texts.count(f"rust {index}") == 3 for index in range(count))
    assert all(texts.count(f"python {index}") == 2 for index in range(count))
    assert reads > 5
    print(None)


def edited_rows(rows, chance):
    """Make a random valid or conflicting project edit.

    Parameters: rows - current project rows; chance - seeded random source.
    Returns: the requested rows.
    """
    print(f"rows={len(rows)} chance={chance}")
    result = copy.deepcopy(rows)
    for _ in range(chance.randint(0, 3)):
        action = chance.choice(("name", "path", "drop", "add", "swap", "extra", "workspace", "blank"))
        row = chance.choice(result) if result else None
        if action == "add" or row is None:
            result.append({"id": f"n{chance.randint(0, 5)}", "name": "Ny", "color": [1, 1, 1]})
        elif action == "name":
            row["name"] = f"Navn {chance.randint(0, 9)}"
        elif action == "path":
            row["path"] = f"/srv/repo{chance.randint(0, 4)}"
        elif action == "drop":
            result.remove(row)
        elif action == "swap":
            result.reverse()
        elif action == "extra":
            row["future"] = chance.randint(0, 9)
        elif action == "workspace":
            row.pop("workspace", None) if "workspace" in row else row.update(workspace=chance.randint(1, 10))
        elif chance.random() < 0.2:
            row["name"] = " "
    print(f"result={len(result)}")
    return result


@pytest.mark.parametrize("seed", range(12))
def test_project_catalogue_edits_match_python(tmp_path, monkeypatch, seed):
    """Apply the same random edits through both implementations.

    Parameters: tmp_path - isolated folder; monkeypatch - environment override; seed - random seed.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} seed={seed}")
    backend = Path.home() / ".local/bin/acc_project_registry.py"
    for candidate in (PROJECT.parents[2] / "linux_agent_command_center", Path("/home/mk/projects/linux_agent_command_center")):
        if (candidate / "scripts/acc_project_registry.py").is_file():
            backend = candidate / "scripts/acc_project_registry.py"
    if not backend.is_file():
        pytest.skip("Agent Command Center is not available")
    monkeypatch.setenv("ACC_PROJECTS_BACKEND", str(backend))
    from src.notes import acc_projects

    acc_projects.backend.cache_clear()
    chance = random.Random(seed)
    document = document_for(CURRENT_VERSION, notes=1)
    document["projects"] += [
        {"id": f"n{index}", "name": f"N{index}", "color": [index, 0, 0], "path": f"/srv/repo{index}"}
        for index in range(3)
    ]
    path = tmp_path / "notes.json"
    catalogue = tmp_path / "config/agent-command-center/projects.json"
    try:
        for _ in range(12):
            before = document if not path.exists() else json.loads(path.read_bytes())
            stored = catalogue.read_bytes() if catalogue.exists() else None
            if stored and chance.random() < 0.4:
                changed = json.loads(stored)
                changed["projects"] = edited_rows(changed["projects"], chance) or changed["projects"]
                changed["workspace_overrides"][f"/srv/repo{chance.randint(0, 4)}"] = chance.choice((None, 2, 9))
                if chance.random() < 0.2:
                    changed["notes_source"] = str(tmp_path / "other.json")
                stored = json.dumps(changed).encode()
            path.write_bytes(encoded(before))
            if stored:
                catalogue.write_bytes(stored)
            view = python_read(path)
            assert native("read", path) == view or "error" in view
            if "error" in view:
                assert "error" in native("read", path)
                path.write_bytes(encoded(before))
                catalogue.unlink()
                continue
            wanted = edited_rows(view["ok"]["projects"], chance)
            outcomes = []
            for name in ("python", "native"):
                path.write_bytes(encoded(before))
                if stored:
                    catalogue.write_bytes(stored)
                elif catalogue.exists():
                    catalogue.unlink()
                if name == "native":
                    failed = "error" in native("projects", path, json.dumps(wanted))
                else:
                    store = NotesStore(path=path, collection="current_notes")
                    try:
                        with store._lock:
                            latest = store._read_document()
                            latest["projects"] = copy.deepcopy(wanted)
                            store._write_document(latest)
                        failed = False
                    except ValueError:
                        failed = True
                saved = json.loads(catalogue.read_bytes()) if catalogue.exists() else None
                outcomes.append((failed, json.loads(path.read_bytes()), saved))
            assert outcomes[0] == outcomes[1]
    finally:
        acc_projects.backend.cache_clear()
    print(None)
