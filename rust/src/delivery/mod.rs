//! Decides which default-branch commits the user approved, and publishes only those.
//!
//! A Git command that fails never counts as an answer: approval and publishing stop instead.
pub mod api;
pub mod approvals;
pub mod history;
mod pinned;
pub mod publish;
pub mod requests;
pub mod session;

use crate::project::{query, targets};
use crate::trace;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::{BTreeSet, HashMap};
use std::path::Path;

/// A default branch and its push destination, pinned at one moment.
#[derive(Clone, Serialize, Deserialize, Debug, PartialEq)]
pub struct Destination {
    pub path: String,
    pub remote: String,
    #[serde(rename = "ref")]
    pub reference: String,
    pub tracking_ref: String,
    pub fingerprint: String,
    pub published: String,
    pub head: String,
    /// Branch the project list requires, or empty text to detect it.
    #[serde(default)]
    pub declared: String,
    /// Commits of upstream releases. Without them, imported commits need a review.
    #[serde(default)]
    pub releases: Vec<String>,
}

/// The range a user reviewed, with the destination shown at that time.
#[derive(Clone, Deserialize, Debug)]
pub struct Reviewed {
    pub delivery_repo: String,
    pub push_remote: String,
    pub push_ref: String,
    pub review_remote_fingerprint: String,
    pub review_base: String,
    pub review_head: String,
    pub delivery_head: String,
}

/// Hash text as lowercase hexadecimal.
///
/// Parameters: text - text to hash.
/// Returns: the SHA-256 digest.
fn digest(text: &str) -> String {
    trace!("delivery::digest: bytes={}", text.len());
    let result = format!("{:x}", Sha256::digest(text.as_bytes()));
    trace!("delivery::digest: result={result}");
    result
}

/// Identify a remote's push address without revealing it.
///
/// Parameters: folder - checkout; remote - remote name.
/// Returns: the hash, or nothing unless there is exactly one address.
fn fingerprint(folder: &Path, remote: &str) -> Option<String> {
    trace!("delivery::fingerprint: folder={} remote={remote}", folder.display());
    let text = query(folder, &["remote", "get-url", "--push", "--all", remote])?;
    let addresses: Vec<&str> = text.lines().collect();
    let result = (addresses.len() == 1).then(|| digest(addresses[0]));
    trace!("delivery::fingerprint: result={result:?}");
    result
}

/// Where releases imported from an upstream project are kept.
const RELEASES: &str = "refs/remotes/upstream/releases/";

/// Local and remote-tracking refs of the possible default branches, read in one step.
struct Refs {
    /// Commit of each ref.
    commits: HashMap<String, String>,
    /// Target of each symbolic ref.
    links: HashMap<String, String>,
    /// Commits of upstream releases.
    releases: Vec<String>,
}

impl Refs {
    /// Read the refs of some branches and the default branch of every remote.
    ///
    /// Parameters: folder - checkout; branches - branch names.
    /// Returns: the refs, or nothing when Git failed.
    fn read(folder: &Path, branches: &[&str]) -> Option<Self> {
        trace!("Refs::read: folder={} branches={branches:?}", folder.display());
        let mut arguments: Vec<String> =
            ["for-each-ref", "--format=%(objecttype) %(objectname) %(*objectname) %(refname) %(symref)", "refs/remotes/**/HEAD", RELEASES]
                .map(str::to_owned)
                .to_vec();
        for branch in branches {
            arguments.extend([format!("refs/heads/{branch}"), format!("refs/remotes/**/{branch}")]);
        }
        let arguments: Vec<&str> = arguments.iter().map(String::as_str).collect();
        let mut result = Self { commits: HashMap::new(), links: HashMap::new(), releases: Vec::new() };
        for row in query(folder, &arguments)?.lines() {
            // A single space separates fields, so an empty one keeps its place.
            let fields: Vec<&str> = row.split(' ').collect();
            let [kind, id, tagged, name, link @ ..] = fields.as_slice() else { continue };
            if name.starts_with(RELEASES) {
                // An annotated tag points at the release commit.
                result.releases.push((*if tagged.is_empty() { id } else { tagged }).to_owned());
            }
            if *kind == "commit" {
                result.commits.insert((*name).to_owned(), (*id).to_owned());
                if let Some(link) = link.first().filter(|link| !link.is_empty()) {
                    result.links.insert((*name).to_owned(), (*link).to_owned());
                }
            }
        }
        trace!("Refs::read: commits={} links={}", result.commits.len(), result.links.len());
        Some(result)
    }
}

impl Destination {
    /// Pin the default branch of a primary checkout.
    ///
    /// Parameters: primary - checkout; declared - required branch, or empty text to detect it.
    /// Returns: the destination, or nothing when it is missing or unclear.
    pub fn read(primary: &str, declared: &str) -> Option<Self> {
        trace!("Destination::read: primary={primary} declared={declared}");
        let folder = Path::new(primary);
        let branches = if declared.is_empty() { vec!["master", "main"] } else { vec![declared] };
        // These reads do not depend on each other, so they run together.
        let (remotes, settings, refs) = std::thread::scope(|scope| {
            let remotes = scope.spawn(|| query(folder, &["remote"]));
            let settings = scope.spawn(|| targets::settings(folder));
            let refs = Refs::read(folder, &branches);
            (remotes.join().ok().flatten(), settings.join().ok(), refs)
        });
        let (settings, refs) = (settings?, refs?);
        let remotes: BTreeSet<String> = remotes?.lines().map(str::to_owned).collect();
        let mut first = None;
        for branch in branches {
            let setting = |name: &str| settings.get(name).cloned();
            let Some(remote) = targets::choose_remote(setting, branch, &remotes) else { continue };
            let Some(found) = Self::pin(folder, branch, declared, remote, &refs) else { continue };
            let default_ref = format!("refs/remotes/{}/HEAD", found.remote);
            if !declared.is_empty() || refs.links.get(&default_ref) == Some(&found.tracking_ref) {
                first = Some(found);
                break;
            }
            first = first.or(Some(found));
        }
        trace!("Destination::read: result={first:?}");
        first
    }

    /// Pin one branch.
    ///
    /// Parameters: folder - checkout; branch - branch name; declared - required branch or empty text;
    ///     remote - its push remote; refs - current refs.
    /// Returns: the destination, or nothing when a part of it is missing.
    fn pin(folder: &Path, branch: &str, declared: &str, remote: String, refs: &Refs) -> Option<Self> {
        trace!("Destination::pin: branch={branch} remote={remote}");
        let reference = format!("refs/heads/{branch}");
        let tracking_ref = format!("refs/remotes/{remote}/{branch}");
        let result = Self {
            published: refs.commits.get(&tracking_ref)?.clone(),
            head: refs.commits.get(&reference)?.clone(),
            fingerprint: fingerprint(folder, &remote)?,
            path: folder.to_str()?.to_owned(),
            declared: declared.to_owned(),
            remote,
            reference,
            tracking_ref,
            releases: refs.releases.clone(),
        };
        trace!("Destination::pin: result={result:?}");
        Some(result)
    }

    /// Give the branch name without its Git prefix.
    ///
    /// Parameters: self - destination.
    /// Returns: the short name.
    pub fn branch(&self) -> &str {
        trace!("Destination::branch: self={self:?}");
        let result = self.reference.strip_prefix("refs/heads/").unwrap_or(&self.reference);
        trace!("Destination::branch: result={result}");
        result
    }

    /// Run Git in this checkout, reusing answers that cannot change.
    ///
    /// Parameters: self - destination; arguments - Git operands.
    /// Returns: trimmed output, or nothing when Git failed.
    pub fn git(&self, arguments: &[&str]) -> Option<String> {
        trace!("Destination::git: self={} arguments={arguments:?}", self.path);
        let result = pinned::answer(&self.path, arguments, || query(Path::new(&self.path), arguments));
        trace!("Destination::git: result={:?}", result.as_ref().map(String::len));
        result
    }

    /// Tell whether a review was made for this same destination.
    ///
    /// Parameters: self - current destination; reviewed - reviewed range.
    /// Returns: whether remote, branch and address all match.
    pub fn accepts(&self, reviewed: &Reviewed) -> bool {
        trace!("Destination::accepts: self={self:?} reviewed={reviewed:?}");
        let result = self.remote == reviewed.push_remote
            && self.reference == reviewed.push_ref
            && self.fingerprint == reviewed.review_remote_fingerprint;
        trace!("Destination::accepts: result={result}");
        result
    }
}
