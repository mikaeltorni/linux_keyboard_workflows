//! Open notes that resemble a new one.

use crate::notes::{store::Document, ACTIVE_COLLECTIONS};
use crate::report::rounded;
use crate::similar::{self, score::Corpus, words};
use crate::trace;
use serde::Serialize;
use serde_json::Value;

/// Most notes shown.
const SHOWN: usize = 5;
/// Lowest similarity still worth showing.
const MINIMUM: f64 = 0.30;

/// One open note resembling the new one.
#[derive(Serialize)]
pub struct Similar {
    pub score: f64,
    pub collection: &'static str,
    note_id: String,
    pub text: String,
}

/// Rank the open notes by their similarity to a text.
///
/// Parameters: document - notes before the new one; wanted - its text.
/// Returns: the closest notes, best first; equal scores keep their stored order.
pub fn find(document: &Document, wanted: &str) -> Vec<Similar> {
    trace!("closest::find: document=<private> wanted=<private>");
    let text = |note: &Value, name: &str| note.get(name).and_then(Value::as_str).unwrap_or_default().to_owned();
    let mut notes: Vec<Similar> = ACTIVE_COLLECTIONS
        .iter()
        .flat_map(|&collection| document.notes(collection).iter().map(move |note| (collection, note)))
        .map(|(collection, note)| Similar { score: 0.0, collection, note_id: text(note, "id"), text: text(note, "text") })
        .collect();
    let prepared: Vec<(String, String)> =
        std::iter::once(wanted).chain(notes.iter().map(|note| note.text.as_str())).map(words::prepare).collect();
    let mut scores = vec![None; notes.len()];
    for (index, score) in similar::rank(&Corpus::new(&prepared), MINIMUM) {
        scores[index] = Some(score);
    }
    notes.iter_mut().zip(&scores).for_each(|(note, score)| note.score = score.unwrap_or(-1.0));
    notes.retain(|note| note.score >= MINIMUM);
    notes.sort_by(|left, right| right.score.total_cmp(&left.score));
    notes.truncate(SHOWN);
    notes.iter_mut().for_each(|note| note.score = rounded(note.score));
    trace!("closest::find: result={}", notes.len());
    notes
}
