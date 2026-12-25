//! The few X11 requests the launchers need.

use crate::trace;
use std::collections::HashMap;
use x11rb::connection::Connection;
use x11rb::protocol::randr::ConnectionExt as _;
use x11rb::protocol::xproto::{
    Atom, AtomEnum, ClientMessageEvent, ConnectionExt as _, EventMask, Window,
};
use x11rb::rust_connection::RustConnection;

/// `_NET_MOVERESIZE_WINDOW` flags: x and y are set, sent by an application.
const MOVE_FLAGS: u32 = 1 << 8 | 1 << 9 | 1 << 12;

/// Connection to the X server and its root window.
pub struct Desktop {
    connection: RustConnection,
    root: Window,
}

impl Desktop {
    /// Connect to the server named by `DISPLAY`.
    ///
    /// Parameters: none.
    /// Returns: the desktop, or None when no server is reachable.
    pub fn connect() -> Option<Self> {
        trace!("Desktop::connect: parameters=none");
        let (connection, screen) = x11rb::connect(None).ok()?;
        let root = connection.setup().roots.get(screen)?.root;
        trace!("Desktop::connect: root={root}");
        Some(Self { connection, root })
    }

    /// Look up an atom.
    ///
    /// Parameters: self - desktop; name - atom name.
    /// Returns: the atom, or None when the request failed.
    fn atom(&self, name: &str) -> Option<Atom> {
        let cookie = self.connection.intern_atom(false, name.as_bytes()).ok()?;
        let atom = cookie.reply().ok()?.atom;
        trace!("Desktop::atom: name={name}, atom={atom}");
        Some(atom)
    }

    /// Read a window property of 32-bit values.
    ///
    /// Parameters: self - desktop; window - owner; name - property name.
    /// Returns: the values, or None when the property is missing.
    fn numbers(&self, window: Window, name: &str) -> Option<Vec<u32>> {
        trace!("Desktop::numbers: window={window}, name={name}");
        let atom = self.atom(name)?;
        let cookie = self
            .connection
            .get_property(false, window, atom, AtomEnum::ANY, 0, u32::MAX / 4)
            .ok()?;
        let values = cookie.reply().ok()?.value32()?.collect::<Vec<_>>();
        trace!("Desktop::numbers: count={}", values.len());
        Some(values)
    }

    /// Find the process that owns the focused window.
    ///
    /// Parameters: self - desktop.
    /// Returns: its process ID, or None when nothing is focused.
    pub fn active_window_pid(&self) -> Option<u32> {
        trace!("Desktop::active_window_pid: root={}", self.root);
        let window = *self.numbers(self.root, "_NET_ACTIVE_WINDOW")?.first()?;
        let pid = *self.numbers(window, "_NET_WM_PID")?.first()?;
        trace!("Desktop::active_window_pid: pid={pid}");
        Some(pid)
    }

    /// Find the top-left corner of the primary monitor.
    ///
    /// Uses the server's cached state, because probing the hardware can make
    /// the screens flicker.
    ///
    /// Parameters: self - desktop.
    /// Returns: x and y of the primary, or first active, monitor.
    pub fn primary_corner(&self) -> Option<(i32, i32)> {
        trace!("Desktop::primary_corner: root={}", self.root);
        let randr = &self.connection;
        let resources = randr.randr_get_screen_resources_current(self.root).ok()?;
        let resources = resources.reply().ok()?;
        let primary = randr.randr_get_output_primary(self.root).ok()?;
        let primary = primary.reply().ok()?.output;
        let corner = std::iter::once(primary)
            .chain(resources.outputs)
            .filter(|output| *output != 0)
            .find_map(|output| {
                let info = randr.randr_get_output_info(output, 0).ok()?.reply().ok()?;
                let crtc = Some(info.crtc).filter(|crtc| *crtc != 0)?;
                let info = randr.randr_get_crtc_info(crtc, 0).ok()?.reply().ok()?;
                (info.width > 0).then_some((i32::from(info.x), i32::from(info.y)))
            });
        trace!("Desktop::primary_corner: corner={corner:?}");
        corner
    }

    /// Find managed windows by the instance part of WM_CLASS.
    ///
    /// Parameters: self - desktop.
    /// Returns: windows keyed by instance name.
    pub fn windows_by_instance(&self) -> HashMap<String, Window> {
        trace!("Desktop::windows_by_instance: root={}", self.root);
        let windows = self
            .numbers(self.root, "_NET_CLIENT_LIST")
            .unwrap_or_default();
        let found: HashMap<String, Window> = windows
            .into_iter()
            .filter_map(|window| {
                let cookie = self
                    .connection
                    .get_property(false, window, AtomEnum::WM_CLASS, AtomEnum::ANY, 0, 1024)
                    .ok()?;
                let class = cookie.reply().ok()?.value;
                let instance = class.split(|byte| *byte == 0).next()?;
                Some((String::from_utf8_lossy(instance).into_owned(), window))
            })
            .collect();
        trace!("Desktop::windows_by_instance: count={}", found.len());
        found
    }

    /// Ask the window manager to move a window.
    ///
    /// Parameters: self - desktop; window - target; x and y - new corner.
    /// Returns: true when the request was sent.
    pub fn move_window(&self, window: Window, x: i32, y: i32) -> bool {
        trace!("Desktop::move_window: window={window}, x={x}, y={y}");
        let sent = self
            .atom("_NET_MOVERESIZE_WINDOW")
            .and_then(|atom| {
                let data = [MOVE_FLAGS, x.cast_unsigned(), y.cast_unsigned(), 0, 0];
                let event = ClientMessageEvent::new(32, window, atom, data);
                let mask = EventMask::SUBSTRUCTURE_NOTIFY | EventMask::SUBSTRUCTURE_REDIRECT;
                let cookie = self
                    .connection
                    .send_event(false, self.root, mask, event)
                    .ok()?;
                cookie.check().ok()
            })
            .is_some();
        trace!("Desktop::move_window: sent={sent}");
        sent
    }
}
