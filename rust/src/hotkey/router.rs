//! Held keys, and the choice of who handles each keyboard event.
//!
//! Python runs the chosen action on its controllers. It passes the open modes
//! as one number, so an event needs two calls and copies no text.

use crate::trace;

const EV_KEY: u16 = 1;
/// Mouse and trackpad buttons arrive as key events in this range.
const POINTER_BUTTONS: std::ops::RangeInclusive<u16> = 0x100..=0x117;
/// One more than the largest evdev key code.
const KEY_COUNT: usize = 768;

const ESC: u16 = 1;
const DIGITS: std::ops::RangeInclusive<u16> = 2..=11;
const BACKSPACE: u16 = 14;
const ENTER: u16 = 28;
const KEYPAD_ENTER: u16 = 96;
const LEFT_CTRL: u16 = 29;
const RIGHT_CTRL: u16 = 97;
const LEFT_SHIFT: u16 = 42;
const RIGHT_SHIFT: u16 = 54;
const LEFT_ALT: u16 = 56;
const RIGHT_ALT: u16 = 100;
const LEFT_META: u16 = 125;
const RIGHT_META: u16 = 126;
const CAPS_LOCK: u16 = 58;
const UP: u16 = 103;
const PAGE_UP: u16 = 104;
const LEFT: u16 = 105;
const RIGHT: u16 = 106;
const DOWN: u16 = 108;
const PAGE_DOWN: u16 = 109;

/// Bits of the mode number. `src/hotkey/key_router.py` holds the same list.
pub mod mode {
    pub const NOTES: u32 = 1;
    pub const REVIEW: u32 = 1 << 1;
    pub const EDITING_QUESTION: u32 = 1 << 2;
    /// A taskbar tile was hovered, even if that is now too old to use.
    pub const HOVER: u32 = 1 << 3;
    pub const LIVE_HOVER: u32 = 1 << 4;
    /// The key is a configured section key.
    pub const SECTION_KEY: u32 = 1 << 5;
    /// The key is a section key or types a section character.
    pub const TRIGGER: u32 = 1 << 6;
    pub const HISTORY: u32 = 1 << 7;
    pub const HISTORY_PENDING: u32 = 1 << 8;
    pub const COPY_PENDING: u32 = 1 << 9;
    pub const REVIEW_PREPARING: u32 = 1 << 10;
    pub const REVIEW_CARD: u32 = 1 << 11;
    pub const HELP: u32 = 1 << 12;
    pub const BIND: u32 = 1 << 13;
    pub const SEARCH: u32 = 1 << 14;
    pub const COMMAND: u32 = 1 << 15;
    pub const HAS_NOTES: u32 = 1 << 16;
    pub const CAPTURING: u32 = 1 << 17;
    pub const TYPED: u32 = 1 << 18;
    pub const SUGGESTIONS: u32 = 1 << 19;
    /// The current keymap assigns this press to a console action.
    pub const CONSOLE_KEY: u32 = 1 << 20;
    pub const QUESTION_KEY: u32 = 1 << 21;
    pub const REVIEW_KEY: u32 = 1 << 22;
}

/// What Python does next. `src/hotkey/key_router.py` holds the same list.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub enum Step {
    /// Send the key to the desktop.
    Forward = 0,
    /// Drop the key.
    Swallow,
    /// The desktop does not own the key; ask `route`.
    Continue,
    History,
    CancelHistory,
    CancelHistoryForward,
    ConfirmCopy,
    CancelCopy,
    /// Close the loading review and finish.
    CloseReview,
    /// Close the loading review, then ask again.
    ClosePreparing,
    /// Close the result card, then ask again.
    DismissCard,
    /// Cancel the capture and drop the key.
    Reset,
    /// Cancel the capture and send the key.
    ResetForward,
    SkipWalkthrough,
    SkipQueue,
    ReviewKey,
    Notes,
    Help,
    Bind,
    Search,
    Command,
    /// Ask again when the action declines the key.
    BrainDump,
    /// Ask again when the action declines the key.
    Console,
    /// Accept the highlighted suggestion, else reset and forward.
    Accept,
    StartCapture,
    RestartCapture,
    /// Try the actions bound to this key, then type it.
    CaptureAction,
    /// Add the key's character to the capture.
    CaptureCharacter,
}

/// Where `route` resumes after Python ran a step that did not finish the key.
pub mod stage {
    pub const PREPARED: u8 = 1;
    pub const CARD: u8 = 2;
    pub const BRAIN_DUMP: u8 = 3;
    pub const CONSOLE: u8 = 4;
}

/// Physical and forwarded key state. The layout is shared with
/// `src/hotkey/modifier_tracker.py`. In each pair, bit 0 is the left key.
#[derive(Clone, Debug, Default)]
#[repr(C)]
pub struct KeyState {
    /// One bit for each key whose press reached the desktop.
    forwarded: [u64; KEY_COUNT / 64],
    pub ctrl: u8,
    pub alt: u8,
    pub meta: u8,
    pub shift: u8,
    pub caps_lock: u8,
}

impl KeyState {
    /// Find the held pair and bit of a modifier.
    /// Parameters: self - the state; code - the key.
    /// Returns: the pair and the key's bit, or None for other keys.
    fn modifier(&mut self, code: u16) -> Option<(&mut u8, u8)> {
        trace!("KeyState::modifier: code={code}");
        let result = match code {
            LEFT_CTRL => Some((&mut self.ctrl, 1)),
            RIGHT_CTRL => Some((&mut self.ctrl, 2)),
            LEFT_ALT => Some((&mut self.alt, 1)),
            RIGHT_ALT => Some((&mut self.alt, 2)),
            LEFT_META => Some((&mut self.meta, 1)),
            RIGHT_META => Some((&mut self.meta, 2)),
            LEFT_SHIFT => Some((&mut self.shift, 1)),
            RIGHT_SHIFT => Some((&mut self.shift, 2)),
            _ => None,
        };
        trace!("KeyState::modifier: result={result:?}");
        result
    }

    /// Record a press or release of a modifier. Repeats change nothing.
    /// Parameters: self - the state; code - the key; value - 0 up, 1 down, 2 repeat.
    /// Returns: None.
    pub fn observe(&mut self, code: u16, value: i32) {
        trace!("KeyState::observe: code={code} value={value}");
        if code == CAPS_LOCK && value == 1 {
            self.caps_lock ^= 1;
        } else if let Some((held, bit)) = self.modifier(code) {
            match value {
                1 => *held |= bit,
                0 => *held &= !bit,
                _ => {}
            }
        }
        trace!("KeyState::observe: result=()");
    }

    /// Record that a press or release reached the desktop.
    /// Parameters: self - the state; code - the key; value - 0 up, 1 down, 2 repeat.
    /// Returns: None.
    pub fn note_forwarded(&mut self, code: u16, value: i32) {
        trace!("KeyState::note_forwarded: code={code} value={value}");
        let bit = 1u64 << (code % 64);
        if let Some(word) = self.forwarded.get_mut(usize::from(code) / 64) {
            match value {
                1 => *word |= bit,
                0 => *word &= !bit,
                _ => {}
            }
        }
        trace!("KeyState::note_forwarded: result=()");
    }

    /// Report whether the desktop still holds a key.
    /// Parameters: self - the state; code - the key.
    /// Returns: whether its press was forwarded and its release was not.
    pub fn is_forwarded(&self, code: u16) -> bool {
        trace!("KeyState::is_forwarded: code={code}");
        let word = self.forwarded.get(usize::from(code) / 64).copied();
        let result = word.unwrap_or(0) >> (code % 64) & 1 == 1;
        trace!("KeyState::is_forwarded: result={result}");
        result
    }

    /// Send a key to the desktop.
    /// Parameters: self - the state; code - the key; value - its press state.
    /// Returns: the forward step.
    fn forward(&mut self, code: u16, value: i32) -> Step {
        trace!("KeyState::forward: code={code} value={value}");
        self.note_forwarded(code, value);
        trace!("KeyState::forward: result=Forward");
        Step::Forward
    }

    /// Send a key only when the desktop saw its press.
    /// Parameters: self - the state; code - the key; value - its press state.
    /// Returns: the forward or swallow step.
    fn finish(&mut self, code: u16, value: i32) -> Step {
        trace!("KeyState::finish: code={code} value={value}");
        let result = if self.is_forwarded(code) {
            self.forward(code, value)
        } else {
            Step::Swallow
        };
        trace!("KeyState::finish: result={result:?}");
        result
    }

    /// Record an event and settle it when the desktop owns it.
    /// Parameters: self - the state; kind - event type; code - the key;
    /// value - its press state; modes - open modes.
    /// Returns: Forward, Swallow or Continue.
    pub fn begin(&mut self, kind: u16, code: u16, value: i32, modes: u32) -> Step {
        trace!("KeyState::begin: kind={kind} code={code} value={value} modes={modes:#x}");
        let result = if kind != EV_KEY {
            Step::Forward
        } else if POINTER_BUTTONS.contains(&code) {
            self.forward(code, value)
        } else {
            self.observe(code, value);
            if self.is_desktop_key(code, value, modes) {
                self.forward(code, value)
            } else if value == 2 && self.meta != 0 {
                // The press was captured before Super went down.
                Step::Swallow
            } else {
                Step::Continue
            }
        };
        trace!("KeyState::begin: result={result:?}");
        result
    }

    /// Report whether the desktop owns a key before any overlay sees it.
    /// Parameters: self - the state; code - the key; value - its press state;
    /// modes - open modes.
    /// Returns: whether to forward it.
    fn is_desktop_key(&mut self, code: u16, value: i32, modes: u32) -> bool {
        trace!("KeyState::is_desktop_key: code={code} value={value} modes={modes:#x}");
        let is = |bit| modes & bit != 0;
        let result = if value != 1 {
            self.is_forwarded(code)
        } else if matches!(
            code,
            LEFT_CTRL | RIGHT_CTRL | LEFT_ALT | RIGHT_ALT | LEFT_SHIFT | RIGHT_SHIFT
        ) {
            // Shift can precede Super in a desktop chord.
            true
        } else if self.meta == 0 {
            false
        } else if is(mode::EDITING_QUESTION) {
            true
        } else if is(mode::REVIEW) {
            !(is(mode::REVIEW_KEY) && self.console(value, modes, 0))
        } else if is(mode::NOTES) {
            // Ctrl+Super+digit picks a preset in Notes.
            !(DIGITS.contains(&code) && self.ctrl != 0 && self.shift == 0 && self.alt == 0)
        } else {
            !(is(mode::HOVER) && is(mode::CONSOLE_KEY))
        };
        trace!("KeyState::is_desktop_key: result={result}");
        result
    }

    /// Choose who handles a key that the desktop does not own.
    /// Parameters: self - the state; code - the key; value - its press state;
    /// modes - open modes; stage - where to resume, 0 for a new key.
    /// Returns: the next step.
    pub fn route(&mut self, code: u16, value: i32, modes: u32, stage: u8) -> Step {
        trace!("KeyState::route: code={code} value={value} modes={modes:#x} stage={stage}");
        let result = self
            .popup(code, value, modes, stage)
            .or_else(|| self.owner(code, value, modes, stage))
            .unwrap_or_else(|| self.capture(code, value, modes));
        trace!("KeyState::route: result={result:?}");
        result
    }

    /// Settle keys for the desktop section chord and the temporary popups.
    /// Parameters: self - the state; code - the key; value - its press state;
    /// modes - open modes; stage - where to resume.
    /// Returns: the step, or None when no popup wants the key.
    fn popup(&mut self, code: u16, value: i32, modes: u32, stage: u8) -> Option<Step> {
        trace!("KeyState::popup: code={code} value={value} modes={modes:#x} stage={stage}");
        let is = |bit| modes & bit != 0;
        let down = value == 1;
        let forwarded = self.is_forwarded(code);
        let mut result = None;
        if stage < stage::PREPARED {
            if is(mode::TRIGGER) && (self.meta != 0 || self.alt & 1 != 0 || forwarded) {
                result = Some(self.forward(code, value));
            } else if is(mode::HISTORY) {
                result = Some(match value {
                    1 | 2 => Step::History,
                    _ => self.finish(code, value),
                });
            } else if is(mode::HISTORY_PENDING) {
                result = Some(match (down, code) {
                    (true, ESC) => Step::CancelHistory,
                    // Typing again cancels the query and keeps the key.
                    (true, _) => Step::CancelHistoryForward,
                    _ => self.finish(code, value),
                });
            } else if is(mode::COPY_PENDING) {
                result = Some(match (value, code) {
                    (0, _) => self.finish(code, value),
                    (1, ENTER | KEYPAD_ENTER) => Step::ConfirmCopy,
                    (1, ESC) => Step::CancelCopy,
                    _ => Step::Swallow,
                });
            } else if is(mode::REVIEW) && is(mode::REVIEW_KEY) && self.console(value, modes, stage)
            {
                result = Some(Step::Console);
            } else if is(mode::REVIEW_PREPARING) {
                result = Some(match (down, code) {
                    (true, _) if is(mode::TRIGGER) => Step::ClosePreparing,
                    (true, ESC) => Step::CloseReview,
                    (true, _) => self.forward(code, value),
                    _ => self.finish(code, value),
                });
            }
        }
        if result.is_none() && stage < stage::CARD && is(mode::REVIEW_CARD) {
            result = Some(if down && is(mode::TRIGGER) {
                Step::DismissCard
            } else {
                self.forward(code, value)
            });
        }
        trace!("KeyState::popup: result={result:?}");
        result
    }

    /// Check whether this press can dispatch the mapped console command.
    /// Parameters: self - held modifiers; value - press state; modes - active contexts; stage - routing progress.
    /// Returns: whether the console may receive this press.
    fn console(&self, value: i32, modes: u32, stage: u8) -> bool {
        trace!("KeyState::console: value={value} modes={modes:#x} stage={stage}");
        let is = |bit| modes & bit != 0;
        let console = stage < stage::CONSOLE
            && value == 1
            && !is(mode::CAPTURING)
            && is(mode::CONSOLE_KEY)
            && self.ctrl | self.alt | self.shift == 0
            && (self.meta == 0 || is(mode::LIVE_HOVER));
        trace!("KeyState::console: result={console}");
        console
    }

    /// Settle keys for the overlays that own the whole keyboard.
    /// Parameters: self - the state; code - the key; value - its press state;
    /// modes - open modes; stage - where to resume.
    /// Returns: the step, or None when no overlay or global key wants it.
    fn owner(&mut self, code: u16, value: i32, modes: u32, stage: u8) -> Option<Step> {
        trace!("KeyState::owner: code={code} value={value} modes={modes:#x} stage={stage}");
        let is = |bit| modes & bit != 0;
        let down = value == 1;
        let console = self.console(value, modes, stage);
        let result = if down && is(mode::SECTION_KEY) && self.ctrl != 0 {
            Some(Step::Reset)
        } else if is(mode::REVIEW) {
            Some(if console && is(mode::QUESTION_KEY) {
                Step::Console
            } else {
                self.review(code, value)
            })
        } else if is(mode::NOTES) {
            Some(Step::Notes)
        } else if is(mode::HELP) {
            Some(Step::Help)
        } else if is(mode::BIND) {
            Some(Step::Bind)
        } else if is(mode::SEARCH) {
            Some(Step::Search)
        } else if is(mode::COMMAND) {
            Some(Step::Command)
        } else if stage < stage::BRAIN_DUMP
            && down
            && is(mode::HAS_NOTES)
            && code == LEFT
            && self.alt != 0
            && self.shift != 0
        {
            Some(Step::BrainDump)
        } else if console {
            Some(Step::Console)
        } else {
            None
        };
        trace!("KeyState::owner: result={result:?}");
        result
    }

    /// Settle a key while the review overlay is open.
    /// Parameters: self - the state; code - the key; value - its press state.
    /// Returns: the step.
    fn review(&mut self, code: u16, value: i32) -> Step {
        trace!("KeyState::review: code={code} value={value}");
        let result = if value == 0 {
            self.finish(code, value)
        } else if value == 2 && !matches!(code, UP | DOWN | PAGE_UP | PAGE_DOWN) {
            Step::Swallow
        } else if matches!(code, ENTER | KEYPAD_ENTER)
            && self.alt == 1
            && self.shift | self.meta == 0
        {
            if self.ctrl == 0 {
                Step::SkipWalkthrough
            } else {
                Step::SkipQueue
            }
        } else {
            Step::ReviewKey
        };
        trace!("KeyState::review: result={result:?}");
        result
    }

    /// Settle a key when no overlay is open.
    /// Parameters: self - the state; code - the key; value - its press state;
    /// modes - open modes.
    /// Returns: the step.
    fn capture(&mut self, code: u16, value: i32, modes: u32) -> Step {
        trace!("KeyState::capture: code={code} value={value} modes={modes:#x}");
        let is = |bit| modes & bit != 0;
        let down = value == 1;
        let result = if matches!(code, ENTER | KEYPAD_ENTER | BACKSPACE) {
            if !is(mode::CAPTURING) {
                self.forward(code, value)
            } else if down && code != BACKSPACE && is(mode::TYPED) && is(mode::SUGGESTIONS) {
                Step::Accept
            } else {
                Step::ResetForward
            }
        } else if !is(mode::CAPTURING) {
            if down && is(mode::TRIGGER) {
                Step::StartCapture
            } else {
                self.forward(code, value)
            }
        } else if !down {
            match code {
                // A Ctrl or Shift held since before the capture must not stick.
                LEFT_CTRL | RIGHT_CTRL | LEFT_SHIFT | RIGHT_SHIFT if !self.is_forwarded(code) => {
                    self.observe(code, 0);
                    self.forward(code, value)
                }
                _ => self.finish(code, value),
            }
        } else if code == ESC {
            Step::Reset
        } else if is(mode::SECTION_KEY) {
            Step::RestartCapture
        } else if !is(mode::TYPED) || matches!(code, UP | DOWN | LEFT | RIGHT) {
            Step::CaptureAction
        } else {
            Step::CaptureCharacter
        };
        trace!("KeyState::capture: result={result:?}");
        result
    }
}
