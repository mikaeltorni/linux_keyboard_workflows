//! Session bus connection that publishes and refreshes the taskbar item.

use super::state::{lock, Shared, State};
use super::{guard, item, menu};
use crate::trace;
use serde::Serialize;
use std::sync::mpsc::{channel, Receiver};
use std::sync::{Arc, Mutex};
use zbus::blocking::connection::Builder;
use zbus::blocking::{Connection, MessageIterator};
use zbus::zvariant::DynamicType;
use zbus::MatchRule;

const WATCHER: &str = "org.kde.StatusNotifierWatcher";
const WATCHER_PATH: &str = "/StatusNotifierWatcher";
const JOBS: &str = "org.linuxkeyboardworkflows.Jobs";
const JOBS_PATH: &str = "/org/linuxkeyboardworkflows/Jobs";

/// The published item.
pub struct Taskbar {
    connection: Connection,
    state: Shared,
}

impl Taskbar {
    /// Serve a hidden item and register it with every desktop that starts.
    ///
    /// Parameters: none.
    /// Returns: the item, or an error without a session bus.
    pub fn connect() -> zbus::Result<Self> {
        trace!("Taskbar::connect: parameters=none");
        let state: Shared = Arc::new(Mutex::new(State::default()));
        let connection = Builder::session()?
            .serve_at(item::PATH, item::Item(state.clone()))?
            .serve_at(menu::PATH, menu::Menu(state.clone()))?
            .build()?;
        // Listen before registering, so that a desktop starting now is not missed.
        let owners = signals(
            &connection,
            "org.freedesktop.DBus",
            "NameOwnerChanged",
            None,
        )?;
        let watched = connection.clone();
        std::thread::spawn(move || follow_owners(&watched, owners));
        trace!("Taskbar::connect: published");
        Ok(Self { connection, state })
    }

    /// Show a job summary.
    ///
    /// Parameters: self - item; body - header line and detail lines.
    /// Returns: unit, or a bus error.
    pub fn show(&self, body: &str) -> zbus::Result<()> {
        trace!("Taskbar::show: length={}", body.len());
        let (label, revision, was_active) = {
            let mut state = lock(&self.state);
            let was_active = state.active;
            state.show(body);
            (state.label.clone(), state.revision, was_active)
        };
        self.emit(
            menu::PATH,
            menu::INTERFACE,
            "LayoutUpdated",
            &(revision, 0i32),
        )?;
        self.emit(
            item::PATH,
            item::INTERFACE,
            "XAyatanaNewLabel",
            &(label, ""),
        )?;
        if !was_active {
            self.emit_status(true)?;
        }
        trace!("Taskbar::show: revision={revision}");
        Ok(())
    }

    /// Hide the item.
    ///
    /// Parameters: self - item.
    /// Returns: unit, or a bus error.
    pub fn hide(&self) -> zbus::Result<()> {
        trace!("Taskbar::hide: self=item");
        let was_active = std::mem::replace(&mut lock(&self.state).active, false);
        if was_active {
            self.emit_status(false)?;
        }
        trace!("Taskbar::hide: was_active={was_active}");
        Ok(())
    }

    /// Tell a predecessor that this item took over.
    ///
    /// Parameters: self - item.
    /// Returns: unit, or a bus error.
    pub fn announce(&self) -> zbus::Result<()> {
        trace!("Taskbar::announce: self=item");
        self.emit(JOBS_PATH, JOBS, "Ready", &())?;
        trace!("Taskbar::announce: done");
        Ok(())
    }

    /// Watch for the item that takes over from this one.
    ///
    /// Parameters: self - item.
    /// Returns: a channel that receives one message per successor.
    pub fn successor(&self) -> zbus::Result<Receiver<()>> {
        trace!("Taskbar::successor: self=item");
        let ready = signals(&self.connection, JOBS, "Ready", Some(JOBS_PATH))?;
        let (sender, receiver) = channel();
        std::thread::spawn(move || {
            for _ in ready.flatten() {
                if sender.send(()).is_err() {
                    break;
                }
            }
        });
        trace!("Taskbar::successor: watching");
        Ok(receiver)
    }

    /// Announce the item's visibility.
    ///
    /// Parameters: self - item; active - whether it is visible.
    /// Returns: unit, or a bus error.
    fn emit_status(&self, active: bool) -> zbus::Result<()> {
        trace!("Taskbar::emit_status: active={active}");
        let status = item::status_name(active);
        self.emit(item::PATH, item::INTERFACE, "NewStatus", &status)?;
        trace!("Taskbar::emit_status: done");
        Ok(())
    }

    /// Broadcast a signal.
    ///
    /// Parameters: self - item; path, interface, name - signal; body - arguments.
    /// Returns: unit, or a bus error.
    fn emit<B>(&self, path: &str, interface: &str, name: &str, body: &B) -> zbus::Result<()>
    where
        B: Serialize + DynamicType,
    {
        trace!("Taskbar::emit: name={name}");
        self.connection
            .emit_signal(None::<&str>, path, interface, name, body)?;
        trace!("Taskbar::emit: sent");
        Ok(())
    }
}

/// Subscribe to one signal.
///
/// Parameters: connection - bus; interface, member, path - signal to receive.
/// Returns: the received messages, or a bus error.
fn signals(
    connection: &Connection,
    interface: &str,
    member: &str,
    path: Option<&str>,
) -> zbus::Result<MessageIterator> {
    trace!("signals: interface={interface}, member={member}, path={path:?}");
    let mut rule = MatchRule::builder()
        .msg_type(zbus::message::Type::Signal)
        .interface(interface)?
        .member(member)?;
    if let Some(path) = path {
        rule = rule.path(path)?;
    }
    let result = MessageIterator::for_match_rule(rule.build(), connection, None)?;
    trace!("signals: subscribed");
    Ok(result)
}

/// Offer the item to the desktop. Without one, registration waits for its start.
///
/// Parameters: connection - bus.
/// Returns: nothing.
fn register(connection: &Connection) {
    trace!("register: connection=session");
    let result = connection.call_method(
        Some(WATCHER),
        WATCHER_PATH,
        Some(WATCHER),
        "RegisterStatusNotifierItem",
        &item::PATH,
    );
    trace!("register: succeeded={}", result.is_ok());
}

/// Register with new desktops and stop indicators leaked by test runs.
///
/// Parameters: connection - bus; owners - name ownership changes.
/// Returns: nothing.
fn follow_owners(connection: &Connection, owners: MessageIterator) {
    trace!("follow_owners: owners=stream");
    // A busy desktop answers late, which must not delay the summary.
    register(connection);
    for message in owners.flatten() {
        let body = message.body();
        let Ok((name, _, owner)) = body.deserialize::<(&str, &str, &str)>() else {
            continue;
        };
        if owner.is_empty() {
            continue;
        }
        if name == WATCHER {
            register(connection);
        } else if name.starts_with(':') {
            guard::check_client(connection, name);
        }
    }
    trace!("follow_owners: closed");
}
