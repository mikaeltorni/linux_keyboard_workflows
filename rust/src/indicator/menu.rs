//! The `com.canonical.dbusmenu` object listing one row per job line.

use super::state::{lock, Shared};
use crate::trace;
use std::collections::HashMap;
use zbus::interface;
use zbus::zvariant::{OwnedValue, StructureBuilder, Value};

pub const PATH: &str = "/org/ayatana/NotificationItem/phrase_automation_jobs/Menu";
pub const INTERFACE: &str = "com.canonical.dbusmenu";
const ROOT: i32 = 0;

type Properties = HashMap<String, OwnedValue>;
type Layout = (i32, Properties, Vec<OwnedValue>);
type MenuEvent = (i32, String, OwnedValue, u32);

/// Menu opened by clicking the item. Its rows are read-only.
pub struct Menu(pub Shared);

/// Build the only property of an entry.
///
/// Parameters: name - property name; text - its value.
/// Returns: the property map.
fn single(name: &str, text: &str) -> Properties {
    trace!("single: name={name}, length={}", text.len());
    let value = Value::from(text)
        .try_to_owned()
        .expect("text holds no file descriptor");
    let result = HashMap::from([(name.to_owned(), value)]);
    trace!("single: count=1");
    result
}

impl Menu {
    /// Describe one entry.
    ///
    /// Parameters: self - menu; id - entry ID.
    /// Returns: its properties, or None for a replaced row.
    fn properties(&self, id: i32) -> Option<Properties> {
        trace!("Menu::properties: id={id}");
        let result = if id == ROOT {
            Some(single("children-display", "submenu"))
        } else {
            lock(&self.0)
                .rows
                .iter()
                .find(|(row, _)| *row == id)
                .map(|(_, text)| single("label", text))
        };
        trace!("Menu::properties: found={}", result.is_some());
        result
    }
}

#[interface(name = "com.canonical.dbusmenu")]
impl Menu {
    /// Describe an entry and the rows below it.
    ///
    /// Parameters: parent - entry ID; depth - levels to include, negative for all.
    /// Returns: the revision and the layout tree.
    fn get_layout(
        &self,
        parent: i32,
        depth: i32,
        _names: Vec<String>,
    ) -> zbus::fdo::Result<(u32, Layout)> {
        trace!("Menu::get_layout: parent={parent}, depth={depth}");
        let properties = self
            .properties(parent)
            .ok_or_else(|| zbus::fdo::Error::InvalidArgs(format!("unknown menu row {parent}")))?;
        let state = lock(&self.0);
        let mut children = Vec::new();
        if parent == ROOT && depth != 0 {
            for (id, text) in &state.rows {
                let row = StructureBuilder::new()
                    .add_field(*id)
                    .add_field(single("label", text))
                    .add_field(Vec::<Value>::new())
                    .build();
                children.push(Value::from(row).try_to_owned().map_err(zbus::Error::from)?);
            }
        }
        trace!("Menu::get_layout: children={}", children.len());
        Ok((state.revision, (parent, properties, children)))
    }

    /// Describe several entries.
    ///
    /// Parameters: ids - entries, all when empty.
    /// Returns: the ID and properties of each existing entry.
    fn get_group_properties(&self, ids: Vec<i32>, _names: Vec<String>) -> Vec<(i32, Properties)> {
        trace!("Menu::get_group_properties: ids={ids:?}");
        let wanted = if ids.is_empty() {
            let state = lock(&self.0);
            let rows = state.rows.iter().map(|(id, _)| *id);
            std::iter::once(ROOT).chain(rows).collect()
        } else {
            ids
        };
        let result: Vec<_> = wanted
            .into_iter()
            .filter_map(|id| Some((id, self.properties(id)?)))
            .collect();
        trace!("Menu::get_group_properties: count={}", result.len());
        result
    }

    /// Read one property.
    ///
    /// Parameters: id - entry; name - property.
    /// Returns: its value, or an error when absent.
    fn get_property(&self, id: i32, name: String) -> zbus::fdo::Result<OwnedValue> {
        trace!("Menu::get_property: id={id}, name={name}");
        let result = self
            .properties(id)
            .and_then(|mut properties| properties.remove(&name))
            .ok_or_else(|| zbus::fdo::Error::InvalidArgs(format!("no {name} on row {id}")));
        trace!("Menu::get_property: found={}", result.is_ok());
        result
    }

    /// Ignore a click. Parameters: D-Bus event values. Returns: nothing.
    fn event(&self, _id: i32, _event: String, _data: Value<'_>, _timestamp: u32) {
        trace!("Menu::event: ignored");
    }

    /// Ignore several clicks. Parameters: events. Returns: no failed IDs.
    fn event_group(&self, events: Vec<MenuEvent>) -> Vec<i32> {
        trace!("Menu::event_group: ignored={}", events.len());
        Vec::new()
    }

    /// Prepare to open. Parameters: id - entry. Returns: false, it is current.
    fn about_to_show(&self, id: i32) -> bool {
        trace!("Menu::about_to_show: id={id}, result=false");
        false
    }

    /// Prepare to open entries. Parameters: ids. Returns: no updates or errors.
    fn about_to_show_group(&self, ids: Vec<i32>) -> (Vec<i32>, Vec<i32>) {
        trace!("Menu::about_to_show_group: ids={ids:?}, result=none");
        (Vec::new(), Vec::new())
    }

    /// Protocol version. Parameters: none. Returns: 3.
    #[zbus(property)]
    fn version(&self) -> u32 {
        trace!("Menu::version: result=3");
        3
    }

    /// Text direction. Parameters: none. Returns: left to right.
    #[zbus(property)]
    fn text_direction(&self) -> &str {
        trace!("Menu::text_direction: result=ltr");
        "ltr"
    }

    /// Menu urgency. Parameters: none. Returns: normal.
    #[zbus(property)]
    fn status(&self) -> &str {
        trace!("Menu::status: result=normal");
        "normal"
    }

    /// Extra icon folders. Parameters: none. Returns: none.
    #[zbus(property)]
    fn icon_theme_path(&self) -> Vec<String> {
        trace!("Menu::icon_theme_path: count=0");
        Vec::new()
    }
}
