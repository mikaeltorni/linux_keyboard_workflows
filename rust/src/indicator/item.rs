//! The `org.kde.StatusNotifierItem` object with Ubuntu's label extension.

use super::state::{lock, Shared};
use crate::trace;
use zbus::interface;
use zbus::zvariant::ObjectPath;

pub const PATH: &str = "/org/ayatana/NotificationItem/phrase_automation_jobs";
pub const INTERFACE: &str = "org.kde.StatusNotifierItem";

/// Taskbar item served to the desktop.
pub struct Item(pub Shared);

/// Name a visibility the way the desktop expects it.
///
/// Parameters: active - whether the item is visible.
/// Returns: the status name.
pub fn status_name(active: bool) -> &'static str {
    trace!("status_name: active={active}");
    let result = if active { "Active" } else { "Passive" };
    trace!("status_name: result={result}");
    result
}

/// Pass a property value through with its trace.
///
/// Parameters: name - property; value - its value.
/// Returns: the value.
fn property<T: std::fmt::Debug>(name: &str, value: T) -> T {
    trace!("Item::{name}: value={value:?}");
    value
}

/// Parameters of every property: self - served item. Returns: its value.
#[interface(name = "org.kde.StatusNotifierItem")]
impl Item {
    /// Ignore scrolling. Parameters: scroll amount and direction. Returns: nothing.
    fn scroll(&self, _delta: i32, _orientation: String) {
        trace!("Item::scroll: ignored");
    }

    /// Ignore a middle click. Parameters: screen position. Returns: nothing.
    fn secondary_activate(&self, _x: i32, _y: i32) {
        trace!("Item::secondary_activate: ignored");
    }

    /// Ignore a middle click. Parameters: event time. Returns: nothing.
    #[zbus(name = "XAyatanaSecondaryActivate")]
    fn ayatana_secondary_activate(&self, _timestamp: u32) {
        trace!("Item::ayatana_secondary_activate: ignored");
    }

    /// Identify the item.
    #[zbus(property)]
    fn id(&self) -> &str {
        property("id", "phrase-automation-jobs")
    }

    /// Name the item for people.
    #[zbus(property)]
    fn title(&self) -> &str {
        property("title", "Background jobs")
    }

    /// Classify the item.
    #[zbus(property)]
    fn category(&self) -> &str {
        property("category", "ApplicationStatus")
    }

    /// Report whether the item is visible.
    #[zbus(property)]
    fn status(&self) -> &str {
        property("status", status_name(lock(&self.0).active))
    }

    /// Name the themed icon.
    #[zbus(property)]
    fn icon_name(&self) -> &str {
        property("icon_name", "emblem-system-symbolic")
    }

    /// Use the default icon theme.
    #[zbus(property)]
    fn icon_theme_path(&self) -> &str {
        property("icon_theme_path", "")
    }

    /// Describe the icon.
    #[zbus(property)]
    fn icon_accessible_desc(&self) -> &str {
        property("icon_accessible_desc", "")
    }

    /// Use no attention icon.
    #[zbus(property)]
    fn attention_icon_name(&self) -> &str {
        property("attention_icon_name", "")
    }

    /// Describe the attention icon.
    #[zbus(property)]
    fn attention_accessible_desc(&self) -> &str {
        property("attention_accessible_desc", "")
    }

    /// Locate the menu object.
    #[zbus(property)]
    fn menu(&self) -> ObjectPath<'_> {
        property(
            "menu",
            ObjectPath::from_static_str_unchecked(super::menu::PATH),
        )
    }

    /// Show the summary beside the icon.
    #[zbus(property, name = "XAyatanaLabel")]
    fn ayatana_label(&self) -> String {
        property("ayatana_label", lock(&self.0).label.clone())
    }

    /// Reserve no fixed label width.
    #[zbus(property, name = "XAyatanaLabelGuide")]
    fn ayatana_label_guide(&self) -> &str {
        property("ayatana_label_guide", "")
    }

    /// Leave the order to the desktop.
    #[zbus(property, name = "XAyatanaOrderingIndex")]
    fn ayatana_ordering_index(&self) -> u32 {
        property("ayatana_ordering_index", 0)
    }
}
