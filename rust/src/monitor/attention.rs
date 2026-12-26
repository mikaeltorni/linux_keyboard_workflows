//! Questions that agents asked, read from the announcement log.

use super::clock::Moment;
use super::paths::Paths;
use super::row::Row;
use crate::pattern;
use crate::trace;
use serde_json::{Value, json};
use std::collections::{BTreeSet, HashMap};
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

/// Seconds after which a stored question is dropped.
const KEPT_SECONDS: f64 = 3600.0;
/// Seconds a log entry may lie in the future because clocks differ.
const FUTURE_SECONDS: f64 = 30.0;

/// Where an agent asked its question.
#[derive(Clone, Debug, Default, PartialEq)]
struct Place {
    folder: String,
    project: String,
}

/// What one log line says.
#[derive(Debug, PartialEq)]
enum Line {
    /// An agent event, whether it asks the user, and whether a later line can turn it into a question.
    Event { place: Place, asks: bool, may_ask: bool },
    /// The announcement for the previous event was spoken.
    Confirmed,
}

/// Follows announcement logs and remembers recent questions.
#[derive(Debug)]
pub struct Attention {
    logs: Vec<PathBuf>,
    store: PathBuf,
    offsets: HashMap<PathBuf, u64>,
    pending: HashMap<PathBuf, (Place, bool, bool)>,
    /// Questions kept even when the file cannot be written.
    recent: Vec<(String, Moment)>,
}

impl Attention {
    /// Prepare to follow the logs.
    ///
    /// Parameters: logs - candidate log files; store - file that keeps questions across restarts.
    /// Returns: a reader that has read nothing yet.
    pub fn new(logs: Vec<PathBuf>, store: PathBuf) -> Self {
        trace!("Attention::new: logs={} store={}", logs.len(), store.display());
        let result = Self { logs, store, offsets: HashMap::new(), pending: HashMap::new(), recent: Vec::new() };
        trace!("Attention::new: result={}", result.logs.len());
        result
    }

    /// Read new log lines and list the open questions.
    ///
    /// Parameters: self - reader; agents - tracked agents; now - current moment; limit - seconds a question stays open.
    /// Returns: newest question by note.
    pub fn follow(&mut self, agents: &[Row], now: Moment, limit: f64) -> HashMap<String, Moment> {
        trace!("Attention::follow: agents={} limit={limit}", agents.len());
        let (paths, mut asked) = (Paths::default(), Vec::new());
        for log in self.logs.clone() {
            for line in self.added(&log).lines() {
                let Some(found) = read_line(line) else { continue };
                // An old log replayed at start must not raise new questions.
                let Some(at) = line_moment(line).filter(|at| (-FUTURE_SECONDS..=limit.max(0.0)).contains(&now.since(*at)))
                else {
                    continue;
                };
                let place = match found {
                    Line::Confirmed => {
                        self.pending.remove(&log).filter(|(_, asks, may_ask)| *asks || *may_ask).map(|found| found.0)
                    }
                    Line::Event { place, asks, may_ask } => {
                        self.pending.insert(log.clone(), (place.clone(), asks, may_ask));
                        asks.then_some(place)
                    }
                };
                let notes = place.map(|place| notes_at(agents, &place, &paths)).unwrap_or_default();
                asked.extend(notes.into_iter().map(|note| (note, at)));
            }
        }
        if !asked.is_empty() {
            self.save(asked);
        }
        let mut result: HashMap<String, Moment> = HashMap::new();
        for (note, at) in self.recent.iter().cloned().chain(stored(&self.store).iter().filter_map(question)) {
            if now.since(at) <= limit.max(0.0) {
                result.entry(note).and_modify(|kept| *kept = (*kept).max(at)).or_insert(at);
            }
        }
        trace!("Attention::follow: result={}", result.len());
        result
    }

    /// Read what was appended to a log since the last call.
    ///
    /// Parameters: self - reader; log - log file.
    /// Returns: the new text, empty when there is none.
    fn added(&mut self, log: &Path) -> String {
        trace!("Attention::added: log={}", log.display());
        let start = self.offsets.get(log).copied().unwrap_or(0);
        let mut bytes = Vec::new();
        let read = std::fs::File::open(log).and_then(|mut file| {
            // A shorter file was replaced.
            let start = if start > file.metadata()?.len() { 0 } else { start };
            file.seek(SeekFrom::Start(start))?;
            file.read_to_end(&mut bytes)?;
            Ok(start + bytes.len() as u64)
        });
        if let Ok(end) = read {
            self.offsets.insert(log.to_owned(), end);
        }
        trace!("Attention::added: result={} bytes", bytes.len());
        String::from_utf8_lossy(&bytes).into_owned()
    }

    /// Remember questions, in memory and on disk.
    ///
    /// Parameters: self - reader; asked - note ids and moments.
    /// Returns: nothing; a file that cannot be written leaves the copy in memory.
    fn save(&mut self, asked: Vec<(String, Moment)>) {
        trace!("Attention::save: asked={}", asked.len());
        let newest = asked.iter().map(|entry| entry.1).max().unwrap_or_else(Moment::now);
        let mut kept = stored(&self.store);
        kept.extend(asked.iter().map(|(note, at)| json!({"note_id": note, "at": at, "run_token": ""})));
        kept.retain(|entry| question(entry).is_some_and(|(_, at)| newest.since(at) <= KEPT_SECONDS));
        self.recent.extend(asked);
        self.recent.retain(|(_, at)| newest.since(*at) <= KEPT_SECONDS);
        let text = serde_json::to_string_pretty(&json!({"pulses": kept})).unwrap_or_default() + "\n";
        let folder = self.store.parent().map_or(Ok(()), std::fs::create_dir_all);
        let written = folder.and_then(|()| std::fs::write(&self.store, text));
        trace!("Attention::save: written={}", written.is_ok());
    }
}

/// Read the stored questions.
///
/// Parameters: store - questions file.
/// Returns: its entries, none when it is missing or unusable.
fn stored(store: &Path) -> Vec<Value> {
    trace!("attention::stored: store={}", store.display());
    let text = std::fs::read(store).unwrap_or_default();
    let mut document: Value = serde_json::from_slice(&text).unwrap_or_default();
    let result = match document.get_mut("pulses").map(Value::take) {
        Some(Value::Array(entries)) => entries,
        _ => Vec::new(),
    };
    trace!("attention::stored: result={}", result.len());
    result
}

/// Read one stored question.
///
/// Parameters: entry - stored value.
/// Returns: its note and moment, or nothing when it is malformed.
fn question(entry: &Value) -> Option<(String, Moment)> {
    let note = entry.get("note_id")?.as_str()?.trim();
    let result = Moment::parse(entry.get("at")?.as_str()?).filter(|_| !note.is_empty()).map(|at| (note.to_owned(), at));
    trace!("attention::question: result={result:?}");
    result
}

/// Read the moment at the start of a log line.
///
/// Parameters: line - log line.
/// Returns: the moment, or nothing. A time without a timezone is local.
fn line_moment(line: &str) -> Option<Moment> {
    trace!("attention::line_moment: line=<{} bytes>", line.len());
    let form = pattern!(r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[,.]\d+)?)(Z|[+-]\d{2}:?\d{2})?");
    let found = form.captures(line)?;
    let wall = Moment::parse(&found[1].replace(',', "."))?;
    let result = match found.get(2) {
        Some(zone) => Moment::parse(&format!("{}{}", &found[1].replace(',', "."), zone.as_str())),
        None => Some(from_local(wall)),
    };
    trace!("attention::line_moment: result={result:?}");
    result
}

/// Convert a local clock reading to a moment.
///
/// Parameters: wall - the reading, counted as if it were UTC.
/// Returns: the real moment.
fn from_local(wall: Moment) -> Moment {
    trace!("attention::from_local: wall={wall:?}");
    let seconds = wall.0.div_euclid(1_000_000);
    // SAFETY: both calls only read and write the values passed to them.
    let real = unsafe {
        let mut parts: libc::tm = std::mem::zeroed();
        libc::gmtime_r(&seconds, &mut parts);
        parts.tm_isdst = -1;
        libc::mktime(&mut parts)
    };
    let result = Moment(real * 1_000_000 + wall.0.rem_euclid(1_000_000));
    trace!("attention::from_local: result={result:?}");
    result
}

/// Recognize an agent event in a log line.
///
/// Parameters: line - log line.
/// Returns: what it says, or nothing for other lines.
fn read_line(line: &str) -> Option<Line> {
    let event = |folder: &str, asks| {
        let place = Place { folder: folder.to_owned(), project: String::new() };
        Some(Line::Event { place, asks, may_ask: false })
    };
    let result = if !line.contains("[notify]") && !line.contains("tracker ok") {
        None
    } else if pattern!(r"skip clarify for idle notification:\s+'[^']*'").is_match(line) {
        None
    } else if let Some(found) = pattern!(r"\[notify\]\s+Claude event=(\S+)(?:\s+project=\S+)?\s+cwd=(\S+)").captures(line) {
        event(&found[2], matches!(&found[1], "PermissionRequest" | "Notification"))
    } else if let Some(found) =
        pattern!(r"\[notify\]\s+Grok event=(\S+)(?:\s+project=\S+)?(?:\s+session_scoped=\S+)?\s+cwd=(\S+)").captures(line)
    {
        event(&found[2], found[1].eq_ignore_ascii_case("approval_required"))
    } else if let Some(found) = pattern!(r"\[notify\]\s+Cline event=(\S+)(?:\s+project=(\S+))?").captures(line) {
        let project = found.get(2).map_or("", |found| found.as_str()).to_owned();
        // The log leaves out which tool ran. Only a question is announced, so
        // the confirmation that follows identifies it.
        let may_ask = matches!(&found[1], "PreToolUse" | "tool_call");
        Some(Line::Event { place: Place { folder: String::new(), project }, asks: false, may_ask })
    } else if let Some(found) = pattern!(r"\[notify\]\s+\S+\s+type=(\S+)\s+cwd=(\S+)").captures(line) {
        event(&found[2], &found[1] == "PermissionRequest")
    } else if pattern!(r"tracker ok for args \['clarify'\]").is_match(line) {
        Some(Line::Confirmed)
    } else {
        None
    };
    trace!("attention::read_line: result={result:?}");
    result
}

/// Find the notes whose agent works at a place.
///
/// Parameters: agents - tracked agents; place - folder or project label; paths - path resolver.
/// Returns: note ids.
fn notes_at(agents: &[Row], place: &Place, paths: &Paths) -> BTreeSet<String> {
    trace!("attention::notes_at: agents={} place={place:?}", agents.len());
    let (folder, project) = (paths.normalize(&place.folder), label(&place.project));
    let here = |agent: &&Row| {
        let path = agent.project_path.get();
        let name = Path::new(path).file_name().map_or_else(String::new, |name| name.to_string_lossy().into_owned());
        (!folder.is_empty() && [agent.cwd.get(), path].iter().any(|path| paths.normalize(path) == folder))
            || (!project.is_empty() && [agent.project_name.get(), path, &name].iter().any(|name| label(name) == project))
    };
    let linked = agents.iter().filter(|agent| !agent.agent_note().is_empty());
    let result: BTreeSet<String> = linked.filter(here).map(|agent| agent.agent_note().to_owned()).collect();
    trace!("attention::notes_at: result={result:?}");
    result
}

/// Bring a project label into comparable form.
///
/// Parameters: name - label as written.
/// Returns: lowercase words.
fn label(name: &str) -> String {
    let result = name.to_lowercase().replace('_', " ").split_whitespace().collect::<Vec<_>>().join(" ");
    trace!("attention::label: name={name} result={result}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Describe the event of a line.
    ///
    /// Parameters: line - log line.
    /// Returns: folder, project, whether it asks and whether it may ask.
    fn event(line: &str) -> (String, String, bool, bool) {
        trace!("event: line={line}");
        let Some(Line::Event { place, asks, may_ask }) = read_line(line) else { panic!("no event in {line}") };
        let result = (place.folder, place.project, asks, may_ask);
        trace!("event: result={result:?}");
        result
    }

    /// Each agent program writes its own kind of line.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reads_lines() {
        trace!("reads_lines: parameters=none");
        let folder = |asks| ("/p".to_owned(), String::new(), asks, false);
        assert_eq!(event("[notify] Claude event=PermissionRequest project=a cwd=/p"), folder(true));
        assert_eq!(event("[notify] Claude event=Stop cwd=/p"), folder(false));
        assert_eq!(event("[notify] Grok event=approval_required session_scoped=1 cwd=/p"), folder(true));
        assert_eq!(event("[notify] codex type=PermissionRequest cwd=/p"), folder(true));
        assert_eq!(event("[notify] codex type=turn-done cwd=/p"), folder(false));
        assert_eq!(event("[notify] Cline event=tool_call project=web"), (String::new(), "web".into(), false, true));
        assert_eq!(read_line("tracker ok for args ['clarify']"), Some(Line::Confirmed));
        assert_eq!(read_line("[notify] skip clarify for idle notification: 'waiting'"), None);
        trace!("reads_lines: result=()");
    }

    /// A confirmed question is stored, expires, and is not raised again from an old log.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn follows_a_log() {
        trace!("follows_a_log: parameters=none");
        let folder = tempfile::tempdir().unwrap();
        let (log, store) = (folder.path().join("notify.log"), folder.path().join("state/pulses.json"));
        let agents = super::super::row::rows(vec![json!({"phrase_automation_note_id": "n", "project_name": "My_Web"})]);
        let asked = "2026-01-02 03:04:05Z [notify] Cline event=tool_call project=my_web\n2026-01-02 03:04:06Z tracker ok for args ['clarify']\n";
        std::fs::write(&log, asked).unwrap();
        let at = Moment::parse("2026-01-02T03:04:06Z").unwrap();
        let later = |seconds: i64| Moment(at.0 + seconds * 1_000_000);
        let mut reader = Attention::new(vec![log.clone()], store.clone());
        assert_eq!(reader.follow(&agents, later(5), 120.0), HashMap::from([("n".to_owned(), at)]));
        assert_eq!(Attention::new(Vec::new(), store.clone()).follow(&agents, later(5), 120.0).len(), 1);
        assert!(reader.follow(&agents, later(121), 120.0).is_empty());
        std::fs::remove_file(&store).unwrap();
        assert!(Attention::new(vec![log], store).follow(&agents, later(500), 120.0).is_empty());
        trace!("follows_a_log: result=()");
    }

    /// A question may be confirmed one look later, and an old log raises nothing.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn joins_lines_across_looks() {
        trace!("joins_lines_across_looks: parameters=none");
        let folder = tempfile::tempdir().unwrap();
        let (log, store) = (folder.path().join("notify.log"), folder.path().join("pulses.json"));
        let agents = super::super::row::rows(vec![json!({"phrase_automation_note_id": "n", "cwd": "/proj/demo", "project_name": "demo"})]);
        let now = Moment::parse("2026-01-24T03:04:05Z").unwrap();
        let old = "2026-01-02 03:04:05 INFO [notify] Claude event=PermissionRequest project=demo cwd=/proj/demo\n";
        std::fs::write(&log, old).unwrap();
        let mut reader = Attention::new(vec![log.clone()], store);
        assert!(reader.follow(&agents, now, 120.0).is_empty(), "an old question is over");
        let mut append = |line: &str| {
            let mut text = std::fs::read_to_string(&log).unwrap();
            text.push_str(line);
            std::fs::write(&log, text).unwrap();
            reader.follow(&agents, now, 120.0).len()
        };
        assert_eq!(append("2026-01-24T03:04:00Z [notify] Cline event=tool_call project=demo cwd=/proj/demo\n"), 0);
        assert_eq!(append("2026-01-24T03:04:01Z skip clarify for idle notification: 'waiting'\n"), 0);
        assert_eq!(append("2026-01-24T03:04:01Z tracker ok for args ['clarify']\n"), 1);
        trace!("joins_lines_across_looks: result=()");
    }
}
