//! Answers the Python service's questions about approvals and publishing.
use super::{approvals, history, publish, requests, session, Destination, Reviewed};
use crate::project::policy;
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

/// Everything an operation may need; each one reads only its own fields.
#[derive(Deserialize, Default)]
#[serde(default)]
struct Question {
    place: Option<Destination>,
    reviewed: Option<Reviewed>,
    primary: String,
    base: String,
    tip: String,
    landed_base: String,
    landed_tip: String,
    steps: Vec<history::Step>,
    allowed: Option<Vec<String>>,
    path: PathBuf,
    exact: bool,
    approved: Option<session::Approved>,
}

/// Run one `delivery_` operation.
///
/// Parameters: name - operation; arguments - its JSON values.
/// Returns: the result, or why the request is invalid or was refused.
pub fn answer(name: &str, arguments: Value) -> Result<Value, String> {
    trace!("delivery::answer: name={name}");
    let asked: Question =
        serde_json::from_value(arguments).map_err(|error| format!("invalid request: {error}"))?;
    let place = || asked.place.as_ref().ok_or("invalid request: place is missing");
    let reviewed = || asked.reviewed.as_ref().ok_or("invalid request: reviewed is missing");
    let declared = || match &asked.reviewed {
        Some(reviewed) => policy::declared(&reviewed.delivery_repo),
        None => policy::declared(&asked.primary),
    };
    let result = match name {
        "delivery_default" => json!(Destination::read(&asked.primary, &declared())),
        "delivery_refresh" => json!(publish::refresh(place()?)),
        "delivery_contains" => json!(history::is_ancestor(place()?, &asked.base, &asked.tip)),
        "delivery_steps" => json!(history::deliveries(place()?)),
        "delivery_diverged" => json!(history::is_diverged(place()?)),
        "delivery_releases" => json!(history::release_bases(place()?, &asked.steps)),
        "delivery_prefix" => json!(approvals::prefix(place()?)),
        "delivery_covered" => json!(approvals::covered(place()?, reviewed()?)),
        "delivery_verify" => json!(approvals::verify(reviewed()?, &declared())),
        "delivery_record" => json!(approvals::record(reviewed()?, &declared())),
        "delivery_approved" => json!(approvals::read(place()?)),
        "delivery_missing" => json!(approvals::missing(place()?, &asked.tip)),
        "delivery_publish" => json!(publish::publish(place()?, &asked.tip)),
        "delivery_session" => json!(session::review(&asked.path, Path::new(&asked.primary), asked.exact)),
        "delivery_session_push" => {
            json!(session::push(asked.approved.as_ref().ok_or("invalid request: approved is missing")?))
        }
        "delivery_unchanged" => json!(requests::is_unchanged(
            place()?,
            (&asked.base, &asked.tip),
            (&asked.landed_base, &asked.landed_tip),
        )),
        "delivery_save" => json!(requests::save(reviewed()?, &declared())?),
        "delivery_advance" => {
            json!(requests::advance(&asked.primary, &declared(), asked.allowed.as_deref()))
        }
        "delivery_pending" => json!(requests::pending(&asked.primary, &declared())
            .map(|(place, state)| json!({"place": place, "requests": state.requests, "blockers": state.blockers}))),
        "delivery_base" => {
            json!(requests::reviewed_base(&asked.primary, &declared(), &asked.base, &asked.tip))
        }
        "delivery_clear" => json!(requests::clear_diverged(&asked.primary, &declared())),
        other => return Err(format!("unknown operation {other}")),
    };
    trace!("delivery::answer: result={result}");
    Ok(result)
}
