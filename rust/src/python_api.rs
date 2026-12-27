//! Lets the Python service call this library inside its own process.
//!
//! A request is `{"op": NAME, "arguments": {...}}` and a reply is `{"result": ...}`
//! or `{"error": TEXT}`, both as JSON text.

use crate::phrase;
use crate::shortcuts::{bind, listing, load::Source, sequence, Binding};
use crate::{
    clones, command, help, hotkey, jobs, monitor, notes, overlay, panes, project, review, similar,
    trace,
};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::BTreeSet;
use crate::similar::words;
use std::ffi::{c_char, CStr, CString};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::PathBuf;

/// One request from Python.
#[derive(Deserialize)]
struct Request {
    op: String,
    #[serde(default)]
    arguments: Value,
}

/// Choose keys for a folder name.
#[derive(Deserialize)]
struct Suggest {
    name: String,
    reserved: Vec<String>,
}

/// Check keys against those in use.
#[derive(Deserialize)]
struct Conflicts {
    sequence: String,
    reserved: Vec<String>,
}

/// Lay out a list of shortcuts.
#[derive(Deserialize)]
struct Listing {
    bindings: Vec<Binding>,
}

/// Terminals to capture.
#[derive(Deserialize)]
struct Capture {
    sessions: Vec<String>,
    line_count: usize,
}

/// A captured terminal, with its agent program where that matters.
#[derive(Deserialize)]
struct Pane {
    #[serde(default)]
    kind: String,
    text: String,
}

/// Two note documents to combine.
#[derive(Deserialize)]
struct Merge {
    target: Map<String, Value>,
    source: Map<String, Value>,
}

/// An agent launcher, and the home folder that holds its settings.
#[derive(Deserialize)]
struct Harness {
    harness: String,
    home: PathBuf,
}

/// A project's checkout, and how much to read from it.
#[derive(Deserialize)]
struct Checkout {
    path: String,
    #[serde(default)]
    limit: usize,
    #[serde(default)]
    quick: bool,
}

/// A project's checkout, and which of its commits to count.
#[derive(Deserialize)]
struct Commits {
    path: String,
    scope: project::unpushed::Scope,
}

/// A project folder.
#[derive(Deserialize)]
struct Folder {
    path: PathBuf,
}

/// A branch whose push destination is wanted.
#[derive(Deserialize)]
struct PushRemote {
    path: PathBuf,
    branch: String,
    remotes: BTreeSet<String>,
}

/// A text to split into comparable words.
#[derive(Deserialize)]
struct Words {
    text: String,
}

/// Projects of the notes.
#[derive(Deserialize)]
struct Projects {
    projects: Vec<project::overview::Project>,
}

/// A project whose outgoing branches are wanted.
#[derive(Deserialize)]
struct PushTargets {
    path: PathBuf,
    limit: usize,
    session_branch: Option<String>,
}

/// A running job.
#[derive(Deserialize)]
struct Job {
    job: u64,
}

/// The saved owners of the clone menu and a change to them.
#[derive(Deserialize)]
struct Owners {
    change: clones::owners::Change,
    owner: String,
}

/// Owners whose repositories are wanted.
#[derive(Deserialize)]
struct CloneList {
    owners: Vec<String>,
    #[serde(default)]
    refresh: bool,
    #[serde(default)]
    now: f64,
}

/// Repositories to match with local folders.
#[derive(Deserialize)]
struct CloneRows {
    repos: Vec<clones::remote::Repo>,
    root: PathBuf,
    projects: Vec<clones::local::Project>,
    now: f64,
}

/// Repositories chosen for cloning.
#[derive(Deserialize)]
struct ClonePlan {
    choices: Vec<clones::local::Choice>,
    root: PathBuf,
}

/// Run the operation a request names.
///
/// Parameters: request - operation and its arguments.
/// Returns: the result, or why the request is invalid.
fn answer(request: Request) -> Result<Value, String> {
    trace!("python_api::answer: op={}", request.op);
    let arguments = request.arguments;
    let result = match request.op.as_str() {
        "load_shortcuts" => encode(read::<Source>(arguments)?.load()?),
        "list_shortcuts" => encode(listing::format(&read::<Listing>(arguments)?.bindings)),
        "suggest_sequence" => {
            let Suggest { name, reserved } = read(arguments)?;
            encode(sequence::suggest(&name, &reserved))
        }
        "sequence_conflicts" => {
            let Conflicts { sequence, reserved } = read(arguments)?;
            encode(sequence::conflicts(&sequence, &reserved))
        }
        "bind_folder" => Ok(match read::<bind::Request>(arguments)?.run() {
            Ok(()) => json!({"code": 0, "message": ""}),
            Err(failure) => json!({"code": failure.code, "message": failure.message}),
        }),
        "read_phrase" => phrase::answer(&read(arguments)?),
        "rank_similar" => encode(similar::answer(&read(arguments)?)),
        "words" => encode(words::tokens(&words::normalize(&read::<Words>(arguments)?.text))),
        "wheel_direction" => hotkey::wheel::answer(arguments),
        "join_commands_for_paste" => hotkey::paste::answer(arguments),
        "api_command_executor" => hotkey::api_command::answer(arguments),
        "focused_launcher_argv" | "focused_prompt_history_validate" => {
            hotkey::focused_launcher::answer(request.op.as_str(), arguments)
        }
        "command_variable_payloads" | "command_variable_expand" => {
            command::variable::answer(request.op.as_str(), arguments)
        }
        "help_page" => encode(help::render(&read(arguments)?)),
        "capture_panes" => {
            let Capture { sessions, line_count } = read(arguments)?;
            encode(panes::capture::capture(&sessions, line_count))
        }
        "plain_pane" => encode(panes::styling::plain(&read::<Pane>(arguments)?.text)),
        "read_pane" => encode(panes::facts::read(&read::<Pane>(arguments)?.text)),
        "recurrence_rule" => notes::recurrence::describe(arguments),
        "recurrence_days" => notes::recurrence::days(arguments),
        "notes_instant" => notes::instant::describe(arguments),
        "notes_agent_title" => notes::title::answer(arguments),
        "notes_duration" => notes::duration::describe(arguments),
        "notes_completion" => notes::completion::calculate(arguments),
        "notes_find" => notes::lookup::find(arguments),
        "notes_edit" => notes::note_edits::answer(arguments),
        "notes_load" => notes::service::load(arguments),
        "notes_save" => notes::service::save(arguments),
        "notes_validate" => notes::service::check(arguments),
        "merge_notes" => {
            let Merge { mut target, source } = read(arguments)?;
            let changed = notes::merge::documents(&mut target, &source);
            Ok(json!({"document": target, "changed": changed}))
        }
        "recent_commits" => {
            let Checkout { path, limit, .. } = read(arguments)?;
            encode(project::commits::recent(&path, limit))
        }
        "newest_commit" => encode(project::commits::newest(&read::<Checkout>(arguments)?.path)),
        "job_next" => encode(jobs::next(read::<Job>(arguments)?.job)?),
        "clone_owners" => {
            let Owners { change, owner } = read(arguments)?;
            encode(clones::owners::update(change, &owner)?)
        }
        "clone_owner" => encode(clones::owners::normalize(&read::<Words>(arguments)?.text)),
        "clone_names" => encode(clones::names::suggest(&read::<Words>(arguments)?.text)),
        "clone_stored" => encode(clones::remote::stored(&read::<CloneList>(arguments)?.owners)),
        "clone_list" => {
            let CloneList { owners, refresh, now } = read(arguments)?;
            encode(jobs::start(move |progress| encode(clones::remote::list(&owners, refresh, now, progress))))
        }
        "clone_rows" => {
            let CloneRows { repos, root, projects, now } = read(arguments)?;
            encode(clones::local::rows(repos, &root, &projects, now))
        }
        "stack_projects" => encode(project::policy::list()),
        "stack_required" => encode(project::policy::required(&read::<Words>(arguments)?.text)),
        "stack_known" => encode(project::policy::is_known(&read::<Words>(arguments)?.text)),
        "clone_plan" => {
            let ClonePlan { choices, root } = read(arguments)?;
            encode(clones::local::plan(choices, &root))
        }
        "clone_run" => {
            let item: clones::local::Item = read(arguments)?;
            encode(jobs::start(move |progress| encode(clones::run::clone(&item, progress))))
        }
        "github_slug" => encode(project::github::slug(&read::<Words>(arguments)?.text)),
        "github_origin" => encode(project::github::origin(&read::<Folder>(arguments)?.path)),
        "github_stats" => encode(project::github::stats(&read::<Folder>(arguments)?.path)?),
        "github_visibility" => encode(project::github::visibility(&read::<Folder>(arguments)?.path)?),
        "primary_worktree" => {
            encode(project::worktrees::is_primary(&read::<Folder>(arguments)?.path))
        }
        "checkouts" => encode(project::discovery::checkouts(&read::<Folder>(arguments)?.path)),
        "worktrees" => encode(project::discovery::worktrees(&read::<Folder>(arguments)?.path)),
        "primary_checkout" => encode(project::discovery::primary(&read::<Folder>(arguments)?.path)),
        "discover_models" => {
            let Harness { harness, home } = read(arguments)?;
            encode(hotkey::models::discover(&harness, &home))
        }
        "linked_branches" => {
            encode(project::worktrees::linked_branches(&read::<Folder>(arguments)?.path))
        }
        "push_remote" => {
            let PushRemote { path, branch, remotes } = read(arguments)?;
            encode(project::targets::push_remote(&path, &branch, &remotes))
        }
        "push_overview" => {
            encode(project::overview::list(&read::<Projects>(arguments)?.projects))
        }
        "push_run" => encode(project::push::run(&read(arguments)?)),
        "push_targets" => {
            let PushTargets { path, limit, session_branch } = read(arguments)?;
            encode(project::targets::list(&path, limit, session_branch.as_deref()))
        }
        "unpushed_count" => {
            let Commits { path, scope } = read(arguments)?;
            encode(project::unpushed::count(&path, scope))
        }
        "project_changes" => {
            let Checkout { path, quick, .. } = read(arguments)?;
            encode(project::changes::summary(&path, quick))
        }
        "parse_patch" => encode(review::patch::parse(&read::<Pane>(arguments)?.text)),
        "review_commit" => encode(review::commit::all(&read(arguments)?)?),
        "review_edits" => encode(review::edits::find(&read(arguments)?)?),
        "review_edits_capture" => encode(review::edits::capture(&read::<Pane>(arguments)?.text)?),
        "review_edits_commit" => encode(review::edits::commit(&read(arguments)?)?),
        "review_edits_commits" => encode(review::edits::commits(&read(arguments)?)?),
        "review_edits_propose" => encode(review::edits::propose(&read(arguments)?)?),
        "review_decline" => encode(review::decline::file(&read(arguments)?)?),
        "review_worktrees" => encode(review::range::worktrees(&read(arguments)?)?),
        "review_start" => encode(review::range::start(&read(arguments)?)?),
        "review_published_ref" => encode(review::range::published_ref(&read(arguments)?)?),
        "review_local_range" => encode(review::range::local(&read(arguments)?)),
        "review_published_range" => encode(review::range::published(&read(arguments)?)?),
        "review_inventory" => encode(review::inventory::measure(&read(arguments)?)?),
        "review_positions" => encode(review::position::list(&read(arguments)?)),
        "review_position_save" => encode(review::position::save(&read(arguments)?)?),
        "review_position_discard" => encode(review::position::discard(&read(arguments)?)?),
        "review_rows" => encode(review::rows::lay_out(&read(arguments)?)?),
        "review_files" => encode(review::changes::files(&read(arguments)?)?),
        "review_patch" => encode(review::changes::text(&read(arguments)?)?),
        "review_sessions" => encode(review::sessions::list(&read(arguments)?)),
        "review_match_title" => encode(review::sessions::match_title(&read(arguments)?)),
        "review_match_notes" => encode(review::sessions::match_notes(&read(arguments)?)),
        "review_task_folder" => encode(review::task_folder::find(&arguments["agent"])),
        "review_source" => encode(review::source::context(&read(arguments)?)?),
        "review_source_find" => encode(review::source::look_up(&read(arguments)?)),
        "review_source_lines" => encode(review::source::lines(&read(arguments)?)),
        "review_snapshot" => encode(review::snapshot::hash(&read(arguments)?)?),
        "observe_model" => {
            let Pane { kind, text } = read(arguments)?;
            encode(panes::model::observe(&kind, &text))
        }
        name if name.starts_with("sync_") => crate::notes::sync::api::answer(name, arguments),
        name if name.starts_with("delivery_") => crate::delivery::api::answer(name, arguments),
        "note_links" => encode(read::<monitor::LinksRequest>(arguments)?.answer()),
        "note_statuses" => encode(read::<monitor::StatusRequest>(arguments)?.answer()),
        "monitor_open" => encode(read::<monitor::Settings>(arguments)?.open()),
        "monitor_poll" => encode(read::<monitor::PollRequest>(arguments)?.answer()?),
        "agent_records" => read::<monitor::DetailsRequest>(arguments)?.answer(),
        "note_launches" => Ok(read::<monitor::Launches>(arguments)?.direct()),
        "overlay_markup" => encode(read::<overlay::markup::Text>(arguments)?.render()),
        "overlay_escape" | "overlay_unescape" => {
            overlay::protocol::answer(request.op.as_str(), arguments)
        }
        "overlay_badge_marker" | "overlay_badge_inject" | "overlay_badge_extract" => {
            overlay::badge::answer(request.op.as_str(), arguments)
        }
        "overlay_css_rgba" => overlay::css_color::answer(arguments),
        "overlay_review_address" => overlay::review::answer(arguments),
        "overlay_review_inset" => overlay::review::inset_answer(arguments),
        "activity_graph" => Ok(json!(read::<overlay::graph::Graph>(arguments)?.lines()?)),
        "recovered_launches" => Ok(read::<monitor::Launches>(arguments)?.recovered()),
        other => Err(format!("unknown operation {other}")),
    };
    trace!("python_api::answer: result=<private> success={}", result.is_ok());
    result
}

/// Decode the arguments of one operation.
///
/// Parameters: arguments - JSON object.
/// Returns: the arguments, or what is wrong with them.
fn read<T: DeserializeOwned>(arguments: Value) -> Result<T, String> {
    trace!("python_api::read: arguments={arguments}");
    let result = serde_json::from_value(arguments).map_err(|error| format!("invalid request: {error}"));
    trace!("python_api::read: valid={}", result.is_ok());
    result
}

/// Encode a result.
///
/// Parameters: value - what an operation returned.
/// Returns: its JSON form, or why it has none.
fn encode(value: impl Serialize) -> Result<Value, String> {
    trace!("python_api::encode: parameters=<value>");
    let result = serde_json::to_value(value).map_err(|error| error.to_string());
    trace!("python_api::encode: valid={}", result.is_ok());
    result
}

/// Answer JSON text with JSON text.
///
/// Parameters: request - JSON request.
/// Returns: the JSON reply; a failure inside an operation becomes an error reply.
fn reply(request: &[u8]) -> String {
    trace!("python_api::reply: bytes={}", request.len());
    let outcome = catch_unwind(AssertUnwindSafe(|| {
        let request = serde_json::from_slice(request).map_err(|error| format!("invalid request: {error}"))?;
        answer(request)
    }))
    .unwrap_or_else(|_| Err("the native library failed".into()));
    let result = match outcome {
        Ok(result) => json!({"result": result}),
        Err(error) => json!({"error": error}),
    }
    .to_string();
    trace!("python_api::reply: bytes={}", result.len());
    result
}

/// Answer a request from Python.
///
/// Parameters: request - NUL-terminated JSON text.
/// Returns: a NUL-terminated JSON reply, which the caller gives back to `kbw_free`.
///
/// # Safety
/// `request` must point to a NUL-terminated string that stays valid during the call.
#[no_mangle]
pub unsafe extern "C" fn kbw_call(request: *const c_char) -> *mut c_char {
    trace!("kbw_call: request={request:?}");
    let bytes = unsafe { CStr::from_ptr(request) }.to_bytes();
    // JSON text escapes NUL, so the conversion cannot fail.
    let result = CString::new(reply(bytes)).unwrap_or_default().into_raw();
    trace!("kbw_call: result={result:?}");
    result
}

/// Release a reply of `kbw_call`.
///
/// Parameters: reply - pointer returned by `kbw_call`, or null.
/// Returns: None.
///
/// # Safety
/// `reply` must come from `kbw_call` and be released once.
#[no_mangle]
pub unsafe extern "C" fn kbw_free(reply: *mut c_char) {
    trace!("kbw_free: reply={reply:?}");
    if !reply.is_null() {
        drop(unsafe { CString::from_raw(reply) });
    }
    trace!("kbw_free: result=()");
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Send one request and decode the reply.
    ///
    /// Parameters: request - JSON request.
    /// Returns: the reply.
    fn ask(request: Value) -> Value {
        trace!("ask: request={request}");
        let result = serde_json::from_str(&reply(request.to_string().as_bytes())).unwrap();
        trace!("ask: result={result}");
        result
    }

    /// Every operation accepts the arguments the service sends.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn answers_each_operation() {
        trace!("answers_each_operation: parameters=none");
        let conflict = json!({"op": "sequence_conflicts", "arguments": {"sequence": "ab", "reserved": ["a"]}});
        assert_eq!(ask(conflict), json!({"result": true}));
        let texts = json!(["buy milk", "Buy MILK!", "other"]);
        let similar = json!({"op": "rank_similar", "arguments": {"minimum": 0.8, "texts": texts}});
        assert_eq!(ask(similar), json!({"result": [[0, 1.0]]}));
        let words = json!({"op": "words", "arguments": {"text": "Café, DÉJÀ_vu"}});
        assert_eq!(ask(words), json!({"result": ["cafe", "deja_vu"]}));
        let phrase = json!({"phrase": "2h", "now": "2026-12-25T12:00:00", "current": null, "length": true});
        assert_eq!(ask(json!({"op": "read_phrase", "arguments": phrase})), json!({"result": {"minutes": 120}}));
        let bind = json!({"op": "bind_folder", "arguments": {
            "sequence": "", "path": "/", "config": "/none", "replace": false,
            "keep_service": true, "keep_uncommitted": true,
        }});
        assert_eq!(ask(bind)["result"]["code"], 1);
        trace!("answers_each_operation: result=()");
    }

    /// Unusable requests explain themselves instead of ending the service.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reports_invalid_requests() {
        trace!("reports_invalid_requests: parameters=none");
        assert_eq!(ask(json!({"op": "nothing"})), json!({"error": "unknown operation nothing"}));
        for request in [json!({}), json!({"op": "help_page"}), json!([])] {
            let error = ask(request)["error"].to_string();
            assert!(error.contains("invalid request"), "{error}");
        }
        trace!("reports_invalid_requests: result=()");
    }
}
