//! Keeps the user's saved push requests as Git refs and publishes them in order.
use super::history::{self, Step};
use super::{approvals, publish, Destination, Reviewed};
use crate::project::query;
use crate::trace;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

/// Where all requests are kept.
const REQUESTS: &str = "refs/acc/push/";
/// Longest wait for a worktree conflict probe.
const MERGE_PROBE_LIMIT: Duration = Duration::from_secs(10);

/// What a saved request asks for.
#[derive(Debug, PartialEq)]
enum Kind {
    /// Publish a reviewed update of the default branch.
    Merged,
    /// Publish a reviewed worktree, which starts at this commit, once it is merged.
    Worktree(String),
}

/// One saved request.
#[derive(Debug)]
struct Request {
    name: String,
    head: String,
    kind: Kind,
}

/// Requests and reviews that wait for one destination.
#[derive(Debug, Default)]
pub struct Pending {
    pub requests: BTreeSet<String>,
    pub blockers: Vec<String>,
}

/// Name the refs that hold requests for one exact destination.
///
/// Parameters: place - destination.
/// Returns: the ref prefix.
pub fn prefix(place: &Destination) -> String {
    trace!("requests::prefix: place={place:?}");
    let result = approvals::prefix(place).replacen("refs/acc/review/", REQUESTS, 1);
    trace!("requests::prefix: result={result}");
    result
}

/// Tell whether a checkout has any saved request.
///
/// Parameters: primary - checkout.
/// Returns: whether one exists.
fn any(primary: &str) -> bool {
    trace!("requests::any: primary={primary}");
    let result = query(Path::new(primary), &["for-each-ref", "--count=1", "--format=%(refname)", REQUESTS])
        .is_some_and(|text| !text.is_empty());
    trace!("requests::any: result={result}");
    result
}

/// Read the well-formed requests for a destination.
///
/// Parameters: place - destination.
/// Returns: the requests.
fn list(place: &Destination) -> Vec<Request> {
    trace!("requests::list: place={place:?}");
    let names = prefix(place);
    let text = place.git(&["for-each-ref", "--format=%(refname) %(objectname)", &names]).unwrap_or_default();
    let result: Vec<Request> = text
        .lines()
        .filter_map(|line| {
            let (name, head) = line.split_once(' ')?;
            let parts: Vec<&str> = name.strip_prefix(&names)?.split('/').collect();
            let kind = match parts[..] {
                ["merged", tip] if tip == head => Kind::Merged,
                ["worktree", base, tip] if tip == head => Kind::Worktree(base.to_owned()),
                _ => return None,
            };
            Some(Request { name: name.to_owned(), head: head.to_owned(), kind })
        })
        .collect();
    trace!("requests::list: result={result:?}");
    result
}

/// Delete a request, unless it changed meanwhile.
///
/// Parameters: place - destination; request - request to delete.
/// Returns: nothing.
fn forget(place: &Destination, request: &Request) {
    trace!("requests::forget: request={request:?}");
    place.git(&["update-ref", "-d", &request.name, &request.head]);
    trace!("requests::forget: result=()");
}

/// Compare the patch a user reviewed with the patch that was integrated.
///
/// Parameters: place - checkout; reviewed - reviewed base and tip; landed - integrated parent and tip.
/// Returns: whether both are the same patch and it is not empty.
pub fn is_unchanged(place: &Destination, reviewed: (&str, &str), landed: (&str, &str)) -> bool {
    trace!("requests::is_unchanged: reviewed={reviewed:?} landed={landed:?}");
    let patch = |(base, tip): (&str, &str)| {
        place.git(&[
            "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", "--binary",
            "--full-index", base, tip,
        ])
    };
    let before = patch(reviewed).filter(|text| !text.is_empty());
    let result = before.is_some() && before == patch(landed);
    trace!("requests::is_unchanged: result={result}");
    result
}

/// Tell whether a worktree request's patch is already live on the published branch.
///
/// Requires `base` to be an ancestor of `place.published` and the worktree range
/// to change the tree, so intentional empty commits and unpublished bases stay queued.
///
/// Parameters: place - destination; base - reviewed start; head - reviewed tip.
/// Returns: whether merging `head` from `base` onto `place.published` yields the published tree.
fn is_worktree_published(place: &Destination, base: &str, head: &str) -> bool {
    trace!("requests::is_worktree_published: base={base} head={head}");
    let result = history::is_ancestor(place, base, &place.published) == Some(true)
        && (|| {
            let base_tree = place.git(&["rev-parse", &format!("{base}^{{tree}}")])?;
            let head_tree = place.git(&["rev-parse", &format!("{head}^{{tree}}")])?;
            if base_tree == head_tree {
                return None;
            }
            let published_tree = place.git(&["rev-parse", &format!("{}^{{tree}}", place.published)])?;
            let merge_base = format!("--merge-base={base}");
            let merged = place.git(&["merge-tree", "--write-tree", &merge_base, &place.published, head])?;
            Some(merged.lines().next() == Some(published_tree.as_str()))
        })()
        .unwrap_or(false);
    trace!("requests::is_worktree_published: result={result}");
    result
}

/// Tell whether merging a worktree tip into the local default branch definitely conflicts.
///
/// Only Git exit code `1` counts as a conflict; spawn errors, timeouts, and other exit codes return false.
///
/// Parameters: place - destination; head - reviewed worktree tip.
/// Returns: whether `git merge-tree --write-tree` exited with code 1.
fn is_worktree_conflicting(place: &Destination, head: &str) -> bool {
    trace!("requests::is_worktree_conflicting: head={head}");
    let mut child = match Command::new("git")
        .current_dir(&place.path)
        .args(["merge-tree", "--write-tree", &place.head, head])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    {
        Ok(child) => child,
        Err(_) => {
            trace!("requests::is_worktree_conflicting: result=false");
            return false;
        }
    };
    let deadline = Instant::now() + MERGE_PROBE_LIMIT;
    let result = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status.code() == Some(1),
            Ok(None) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(5)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                break false;
            }
        }
    };
    trace!("requests::is_worktree_conflicting: result={result}");
    result
}

/// Approve an update that integrated a reviewed worktree without changes.
///
/// Parameters: place - destination; base - reviewed start; head - reviewed tip; step - integrated update.
/// Returns: whether the update is approved now.
fn approve_unchanged(place: &Destination, base: &str, head: &str, step: &Step) -> bool {
    trace!("requests::approve_unchanged: base={base} head={head} step={step:?}");
    let (parent, tip) = step;
    let result = is_unchanged(place, (base, head), (parent, tip)) && {
        let imported = history::release_bases(place, std::slice::from_ref(step)).remove(tip);
        let reviewed = Reviewed {
            delivery_repo: place.path.clone(),
            push_remote: place.remote.clone(),
            push_ref: place.reference.clone(),
            review_remote_fingerprint: place.fingerprint.clone(),
            review_base: imported.unwrap_or_else(|| parent.clone()),
            review_head: tip.clone(),
            delivery_head: tip.clone(),
        };
        approvals::record(&reviewed, &place.declared)
    };
    trace!("requests::approve_unchanged: result={result}");
    result
}

/// Match requests to approved updates, and delete requests that are finished.
///
/// A request is kept whenever Git could not tell that it is finished.
///
/// Parameters: place - destination; steps - updates, oldest first; allowed - only these requests, if given.
/// Returns: requests by the update that would fulfil them.
fn resolve(place: &Destination, steps: &[Step], allowed: Option<&[String]>) -> BTreeMap<String, Vec<Request>> {
    trace!("requests::resolve: steps={steps:?} allowed={allowed:?}");
    let diverged = history::is_diverged(place);
    let mut result: BTreeMap<String, Vec<Request>> = BTreeMap::new();
    for request in list(place) {
        if allowed.is_some_and(|heads| !heads.contains(&request.head)) {
            continue;
        }
        if history::is_ancestor(place, &request.head, &place.published) == Some(true) {
            forget(place, &request);
            continue;
        }
        match &request.kind {
            Kind::Merged => {
                if !diverged && history::is_ancestor(place, &request.head, &place.head) == Some(false) {
                    forget(place, &request);
                } else {
                    result.entry(request.head.clone()).or_default().push(request);
                }
            }
            Kind::Worktree(base) => {
                if is_worktree_published(place, base, &request.head) {
                    forget(place, &request);
                    continue;
                }
                let Some(step) =
                    steps.iter().find(|(_, tip)| history::is_ancestor(place, &request.head, tip) == Some(true))
                else {
                    continue;
                };
                let approved = approvals::missing(place, &step.1).is_some_and(|waiting| {
                    !waiting.contains(&step.1) || approve_unchanged(place, base, &request.head, step)
                });
                if approved {
                    result.entry(step.1.clone()).or_default().push(request);
                }
            }
        }
    }
    trace!("requests::resolve: result={result:?}");
    result
}

/// Publish the furthest requested update whose earlier updates are all approved.
///
/// Parameters: primary - checkout; declared - required branch or empty text;
///     allowed - only these requests, if given.
/// Returns: the published commit, or nothing.
pub fn advance(primary: &str, declared: &str, allowed: Option<&[String]>) -> Option<String> {
    trace!("requests::advance: primary={primary} declared={declared} allowed={allowed:?}");
    let mut result = None;
    let mut place = any(primary).then(|| Destination::read(primary, declared)).flatten();
    // A second attempt is made only when the first one found that the remote moved.
    for _ in 0..2 {
        let Some(current) = place.take() else { break };
        let steps = history::deliveries(&current);
        let requests = resolve(&current, &steps, allowed);
        let ready = steps
            .iter()
            .map(|(_, tip)| tip)
            .filter(|tip| requests.contains_key(*tip))
            .take_while(|tip| approvals::missing(&current, tip).is_some_and(|waiting| waiting.is_empty()))
            .last();
        let Some(tip) = ready else { break };
        if publish::publish(&current, tip).ok {
            for (commit, finished) in &requests {
                if history::is_ancestor(&current, commit, tip) == Some(true) {
                    finished.iter().for_each(|request| forget(&current, request));
                }
            }
            result = Some(tip.clone());
        } else {
            place = Destination::read(primary, declared).filter(|now| now.published != current.published);
        }
    }
    trace!("requests::advance: result={result:?}");
    result
}

/// Save a request to publish what the user reviewed.
///
/// Parameters: reviewed - reviewed range; declared - required branch or empty text.
/// Returns: whether a request was saved, false when it is already published, or why it was refused.
pub fn save(reviewed: &Reviewed, declared: &str) -> Result<bool, String> {
    trace!("requests::save: reviewed={reviewed:?} declared={declared}");
    let place = Destination::read(&reviewed.delivery_repo, declared)
        .filter(|place| place.accepts(reviewed))
        .ok_or("The default push destination changed. Open REVIEW again.")?;
    let (base, head) = (&reviewed.review_base, &reviewed.review_head);
    let suffix = if !reviewed.delivery_head.is_empty() {
        if !approvals::record(reviewed, declared) {
            if history::is_ancestor(&place, &reviewed.delivery_head, &place.published) == Some(true) {
                trace!("requests::save: result=false");
                return Ok(false);
            }
            return Err("The reviewed delivery changed. Open REVIEW again.".into());
        }
        format!("merged/{}", reviewed.delivery_head)
    } else {
        if base.is_empty() || head.is_empty() || history::is_ancestor(&place, base, head) != Some(true) {
            return Err("This worktree has no verifiable committed review.".into());
        }
        format!("worktree/{base}/{head}")
    };
    let name = format!("{}{suffix}", prefix(&place));
    place.git(&["update-ref", &name, head]);
    if place.git(&["rev-parse", "--verify", &name]).as_ref() != Some(head) {
        return Err("Git could not save the push request.".into());
    }
    trace!("requests::save: result=true");
    Ok(true)
}

/// Read the requests of a checkout and the reviews that block them.
///
/// Parameters: primary - checkout; declared - required branch or empty text.
/// Returns: the destination and what waits for it, or nothing without requests.
pub fn pending(primary: &str, declared: &str) -> Option<(Destination, Pending)> {
    trace!("requests::pending: primary={primary} declared={declared}");
    let place = any(primary).then(|| Destination::read(primary, declared)).flatten()?;
    let diverged = history::is_diverged(&place);
    let mut state = Pending::default();
    let (mut merged, mut worktrees) = (BTreeSet::new(), BTreeSet::new());
    for request in list(&place) {
        if history::is_ancestor(&place, &request.head, &place.published) == Some(true) {
            continue;
        }
        match &request.kind {
            Kind::Merged => {
                if !diverged && history::is_ancestor(&place, &request.head, &place.head) == Some(false) {
                    continue;
                }
                merged.insert(request.head.clone());
            }
            Kind::Worktree(base) => {
                if is_worktree_published(&place, base, &request.head) {
                    continue;
                }
                worktrees.insert(request.head.clone());
            }
        }
        state.requests.insert(request.head);
    }
    let steps = if diverged { Vec::new() } else { history::deliveries(&place) };
    for (_, tip) in &steps {
        let before = worktrees.len();
        worktrees.retain(|head| history::is_ancestor(&place, head, tip) != Some(true));
        if merged.contains(tip) || worktrees.len() < before {
            if let Some(waiting) = approvals::missing(&place, tip) {
                state.blockers = waiting;
            }
        }
    }
    trace!("requests::pending: result={state:?}");
    Some((place, state))
}

/// Move the start of a task past everything the user already reviewed.
///
/// Parameters: primary - checkout; declared - required branch or empty text;
///     base - start of the task; head - its latest commit.
/// Returns: the last reviewed commit of the task, or its start.
pub fn reviewed_base(primary: &str, declared: &str, base: &str, head: &str) -> String {
    trace!("requests::reviewed_base: primary={primary} base={base} head={head}");
    let mut covered = base.to_owned();
    let refs = ["for-each-ref", "--count=1", "--format=%(refname)", "refs/acc/review", REQUESTS];
    let known = query(Path::new(primary), &refs).is_some_and(|text| !text.is_empty());
    if let Some(place) = known.then(|| Destination::read(primary, declared)).flatten() {
        let approved = approvals::read(&place);
        let task = history::commits(&place, base, head).unwrap_or_default();
        let positions: HashMap<&str, usize> =
            task.iter().enumerate().map(|(index, commit)| (commit.as_str(), index)).collect();
        if !approved.is_empty() && !task.is_empty() {
            // Merges are matched by parent, because other worktrees may be merged in between.
            let range = format!("{base}..{}", place.head);
            let rows = place.git(&["rev-list", "--first-parent", "--reverse", "--parents", &range]);
            for row in rows.unwrap_or_default().lines() {
                let fields: Vec<&str> = row.split_whitespace().collect();
                let (tip, parent, revision) = match fields[..] {
                    [tip, parent] => (tip, parent, tip),
                    [tip, parent, side] => (tip, parent, side),
                    _ => continue,
                };
                if approved.contains(tip)
                    && positions.get(revision) > positions.get(covered.as_str())
                    && is_unchanged(&place, (&covered, revision), (parent, tip))
                {
                    covered = revision.to_owned();
                    if covered == head {
                        break;
                    }
                }
            }
        }
        // Before the merge, a saved request marks the exact range that was reviewed.
        let name = format!("{}worktree/{covered}/{head}", prefix(&place));
        if covered != head && place.git(&["rev-parse", "--verify", &name]).as_deref() == Some(head) {
            covered = head.to_owned();
        }
    }
    trace!("requests::reviewed_base: result={covered}");
    covered
}

/// Delete diverged push requests, or conflicting worktree push requests when not diverged.
///
/// Parameters: primary - checkout; declared - required branch or empty text.
/// Returns: whether any request was deleted.
pub fn clear_diverged(primary: &str, declared: &str) -> bool {
    trace!("requests::clear_diverged: primary={primary} declared={declared}");
    let place = any(primary).then(|| Destination::read(primary, declared)).flatten();
    let mut result = false;
    if let Some(place) = place {
        let diverged = history::is_diverged(&place);
        for request in list(&place) {
            let remove = diverged
                || (matches!(request.kind, Kind::Worktree(_))
                    && history::is_ancestor(&place, &request.head, &place.head) != Some(true)
                    && is_worktree_conflicting(&place, &request.head));
            if remove {
                forget(&place, &request);
                result = true;
            }
        }
    }
    trace!("requests::clear_diverged: result={result}");
    result
}

#[cfg(test)]
#[path = "requests_tests.rs"]
mod tests;
