"""Nonblocking keyboard capture for a question about a checkout."""

from dataclasses import dataclass, field
from queue import SimpleQueue
from threading import Event, Thread

from . import focus_probe
from ..code_review.models import ReviewWorkspace
from ..overlay.overlay_controller import build_overlay_controller
from . import notes_keymap as keys
from .focus_probe import FocusedKittyWindow


@dataclass(frozen=True)
class Source:
    """Identity captured at the initiating key press."""

    target: dict = field(default_factory=dict, repr=False)
    window: FocusedKittyWindow | None = field(default=None, repr=False)
    workspace: ReviewWorkspace | None = None
    file_index: int = 0


@dataclass
class Question:
    """Input state owned by the evdev thread. Only the worker touches GTK."""

    editing: bool = False
    text: str = field(default="", repr=False)
    held: set[int] = field(default_factory=set)
    frames: SimpleQueue = field(default_factory=SimpleQueue)
    closed: Event = field(default_factory=Event)

    def start(self, code, target, review):
        """Begin editing only for a terminal, registered hover or open review.
        Parameters: self - capture, code - trigger, target - hover snapshot, review - optional review.
        Returns: whether the trigger belongs to the prompt.

        Silent on the input thread.
        """
        if target:
            source = Source(target=target.copy())
        elif review is not None:
            if not review.workspace:
                return False
            source = Source(workspace=review.workspace, file_index=review.file_index)
        elif (window := focus_probe.active_kitty) is not None:
            source = Source(window=window)
        else:
            return False
        self.editing = True
        self.text = ""
        self.held.add(code)
        self.frames = SimpleQueue()
        self.closed = Event()
        Thread(target=present, args=(self.frames, source, self.closed), daemon=True).start()
        return True

    def reset(self):
        """Drop input after a device reset without waiting for the renderer.
        Parameters: self - capture.
        Returns: None.

        Silent on the input thread.
        """
        self.held.clear()
        if self.editing:
            self.frames.put(("cancel", ""))
        self.editing = False
        self.text = ""

    def consume(self, event, modifiers, translator):
        """Edit one question and pair swallowed presses with their releases.
        Parameters: self - capture, event - key, modifiers - held keys, translator - active layout.
        Returns: whether to suppress the event.

        Silent on the input thread.
        """
        if self.editing and self.closed.is_set():
            self.editing = False
            self.text = ""
        code = event.code
        if not event.value:
            consumed = code in self.held
            self.held.discard(code)
            return consumed
        if not self.editing:
            return event.value == 2 and code in self.held
        self.held.add(code)
        action = keys.QUESTION_KEYS.get(code)
        if action in ("cancel", "send"):
            if event.value == 1 and (action == "cancel" or self.text.strip()):
                self.editing = False
                self.frames.put((action, self.text.strip()))
                self.text = ""
        elif action == "erase":
            self.text = self.text[:-1]
            self.frames.put(("edit", self.text))
        elif not (modifiers.ctrl_pressed or modifiers.alt_pressed or modifiers.meta_pressed):
            char = (translator.keycode_to_shifted_char(code) if modifiers.shift_down else None)
            char = char or translator.keycode_to_char(code)
            if char and char.isprintable():
                self.text += char.swapcase() if modifiers.caps_lock else char
                self.frames.put(("edit", self.text))
        return True


def present(frames, source, closed):
    """Render a prompt without taking focus away from the session.
    Parameters: frames - input queue, source - pinned checkout identity, closed - renderer exit flag.
    Returns: None.
    """
    print(f"{frames=} {source=} {closed=}")
    overlay = build_overlay_controller()
    heading = "Find code  ·  Enter sends project code to OpenRouter  ·  Esc to cancel\n"
    try:
        if not hasattr(overlay, "present_corner_toast"):
            print(None)
            return
        overlay.present_corner_toast(heading + "Where is… ▏", corner="bottom-right",
                                     color="rgba(22, 46, 79, 0.97)")
        while True:
            action, text = frames.get()
            if action != "edit":
                if action == "send":
                    submit(text, source, overlay)
                break
            overlay.update(heading + text[-100:] + "▏")
    finally:
        closed.set()
        overlay.shutdown()
    print(None)


def submit(question, source, overlay):
    """Find the code on the worker and show the checked match.
    Parameters: question - trimmed text, source - pinned identity, overlay - prompt view.
    Returns: None.
    """
    print(f"question=<private length={len(question)}> {source=} {overlay=}")
    from ..code_review.search import locate
    from time import sleep

    overlay.update("Looking for code…")
    try:
        hit = locate(question, source)
        message = f"{hit.path} · line {hit.line}" if hit else "No matching line found in the repository"
    except RuntimeError as error:
        message = str(error)
    except Exception:
        message = "Could not read the selected checkout"
    overlay.update(message)
    sleep(6)
    print(None)
