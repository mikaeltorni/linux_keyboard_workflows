//! Locked access to the notes document.

use super::registry::{Edit, Registry};
use super::{file, lock, migrate, validate, Outcome};
use crate::trace;
use serde_json::{Map, Value};
use std::path::PathBuf;

/// Where one notes document lives and what it was made from.
#[derive(Clone, Debug)]
pub struct Store {
    /// The JSON document.
    pub path: PathBuf,
    /// Text file of active notes, imported when the document is missing.
    pub legacy_current: Option<PathBuf>,
    /// Text file of archived notes, imported when the document is missing.
    pub legacy_used: Option<PathBuf>,
    /// Shared project catalogue, when Agent Command Center is installed.
    pub registry: Option<Registry>,
}

/// A document as read, with the project rows it started from.
#[derive(Clone)]
pub struct Document {
    /// Every stored field, with the effective project catalogue.
    pub fields: Map<String, Value>,
    legacy: Vec<Value>,
    baseline: Vec<Value>,
}

impl Document {
    /// List the notes of one collection.
    ///
    /// Parameters: self - the document; collection - collection name.
    /// Returns: its notes in stored order.
    pub fn notes(&self, collection: &str) -> &[Value] {
        self.fields.get(collection).and_then(Value::as_array).map_or(&[], Vec::as_slice)
    }
}

impl Store {
    /// Read the current notes, upgrading an old document on disk.
    ///
    /// Parameters: self - the store.
    /// Returns: the document, or why it is unusable; an unusable file is never changed.
    pub fn read(&self) -> Outcome<Document> {
        trace!("Store::read: self={self:?}");
        let _held = lock::document(&self.path)?;
        let result = self.load()?;
        trace!("Store::read: result=<private>");
        Ok(result)
    }

    /// Change the notes while no other program can read or write them.
    ///
    /// Parameters: self - the store; change - edits the document, or fails to leave it untouched.
    /// Returns: the result of `change` once saved, or why nothing was saved.
    pub fn update<T>(&self, change: impl FnOnce(&mut Document) -> Outcome<T>) -> Outcome<T> {
        trace!("Store::update: self={self:?} change=<function>");
        let _held = lock::document(&self.path)?;
        let mut document = self.load()?;
        let result = change(&mut document)?;
        self.save(&mut document)?;
        trace!("Store::update: result=<private>");
        Ok(result)
    }

    /// Load the persisted fields while the calling store holds its document lock.
    /// Parameters: self - source paths, before resolving any project catalogue.
    /// Returns: validated fields after any complete legacy upgrade.
    pub(super) fn load_fields(&self) -> Outcome<Map<String, Value>> {
        trace!("Store::load_fields: self=<store>");
        let (fields, changed) = match file::read(&self.path)? {
            Some(Value::Object(mut fields)) => {
                let changed = migrate::upgrade(&mut fields)?;
                (fields, changed)
            }
            Some(_) => return Err("notes JSON document must be an object".into()),
            None => {
                let fields = migrate::from_legacy_files(
                    self.legacy_current.as_deref(),
                    self.legacy_used.as_deref(),
                )?;
                let filled = |name: &str| fields[name].as_array().is_some_and(|notes| !notes.is_empty());
                let changed = super::COLLECTIONS.into_iter().any(filled);
                (fields, changed)
            }
        };
        // Check first: an upgrade that failed the check must not reach the disk.
        validate::document(&fields)?;
        if changed {
            file::replace(&self.path, ".tmp", &fields)?;
        }
        trace!("Store::load_fields: result=<private>");
        Ok(fields)
    }

    /// Read, upgrade and check the document while holding its lock.
    ///
    /// Parameters: self - the store.
    /// Returns: the document with the effective project catalogue.
    fn load(&self) -> Outcome<Document> {
        trace!("Store::load: self={self:?}");
        let mut fields = self.load_fields()?;
        let legacy = fields["projects"].as_array().cloned().unwrap_or_default();
        let baseline = match &self.registry {
            Some(registry) => registry.rows(&legacy, &self.path)?,
            None => legacy.clone(),
        };
        fields.insert("projects".into(), Value::Array(baseline.clone()));
        trace!("Store::load: result=<private>");
        Ok(Document { fields, legacy, baseline })
    }

    /// Check and save the document while holding its lock.
    ///
    /// Parameters: self - the store; document - the edited document.
    /// Returns: unit once on disk, or why the old file was kept.
    fn save(&self, document: &mut Document) -> Outcome<()> {
        trace!("Store::save: self={self:?} document=<private>");
        validate::document(&document.fields)?;
        if let Some(registry) = &self.registry {
            let after = document.fields["projects"].as_array().cloned().unwrap_or_default();
            let rows = registry.merge(Edit {
                before: &document.baseline,
                after: &after,
                legacy: &document.legacy,
                source: &self.path,
            })?;
            document.fields.insert("projects".into(), Value::Array(rows));
        }
        file::replace(&self.path, ".tmp", &document.fields)?;
        trace!("Store::save: result=()");
        Ok(())
    }
}
