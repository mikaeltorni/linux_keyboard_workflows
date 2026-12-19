"""Nonblocking keyboard capture for a question about a checkout."""

from dataclasses import dataclass, field
from queue import Empty, SimpleQueue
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
class Job:
    """One prompt, its independent renderer, and its cancellable worker."""

    review: object = field(repr=False)
    frames: SimpleQueue = field(default_factory=SimpleQueue)
    closed: Event = field(default_factory=Event)
    ready: bool = False


@dataclass
class Question:
    """Input state owned by the evdev thread. Only the worker touches GTK."""

    editing: bool = False
    text: str = field(default="", repr=False)
    held: set[int] = field(default_factory=set)
    job: Job | None = None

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
        if self.job:
            self.job.closed.set()
            self.job.frames.put(("cancel", None))
        self.job = Job(review)
        Thread(target=present, args=(self.job, source), daemon=True).start()
        return True

    def reset(self):
        """Drop input after a device reset without waiting for the renderer.
        Parameters: self - capture.
        Returns: None.

        Silent on the input thread.
        """
        self.held.clear()
        if self.job:
            self.job.closed.set()
            self.job.frames.put(("cancel", None))
            self.job = None
        self.editing = False
        self.text = ""

    def consume(self, event, modifiers, translator):
        """Edit one question and pair swallowed presses with their releases.
        Parameters: self - capture, event - key, modifiers - held keys, translator - active layout.
        Returns: whether to suppress the event.

        Silent on the input thread.
        """
        if self.job and self.job.closed.is_set():
            self.job = None
            self.editing = False
            self.text = ""
        code = event.code
        if not event.value:
            consumed = code in self.held
            self.held.discard(code)
            return consumed
        if not self.editing:
            if event.value == 2:
                return code in self.held
            action = keys.QUESTION_RESULTS.get(code)
            if (self.job and action and modifiers.alt_down == {keys.QUESTION_MODIFIER}
                    and not (modifiers.ctrl_pressed or modifiers.meta_pressed or modifiers.shift_down)
                    and (action == "cancel" or self.job.ready)):
                self.held.add(code)
                if action == "cancel":
                    self.job.closed.set()
                self.job.frames.put((action, None))
                self.job = None
                return True
            return False
        self.held.add(code)
        action = keys.QUESTION_KEYS.get(code)
        if action in ("cancel", "send"):
            if event.value == 1 and (action == "cancel" or self.text.strip()):
                self.editing = False
                self.job.frames.put((action, self.text.strip()))
                self.text = ""
        elif action == "erase":
            self.text = self.text[:-1]
            self.job.frames.put(("edit", self.text))
        elif not (modifiers.ctrl_pressed or modifiers.alt_pressed or modifiers.meta_pressed):
            char = (translator.keycode_to_shifted_char(code) if modifiers.shift_down else None)
            char = char or translator.keycode_to_char(code)
            if char and char.isprintable():
                self.text += char.swapcase() if modifiers.caps_lock else char
                self.job.frames.put(("edit", self.text))
        return True


def present(job, source):
    """Keep the non-focusing card responsive while the model runs.
    Parameters: job - one request, source - pinned checkout identity.
    Returns: None.
    """
    print(f"{job=} {source=}")
    overlay = None
    try:
        overlay = build_overlay_controller()
        if hasattr(overlay, "present_corner_toast") and not job.closed.is_set():
            show_card(job, source, overlay)
    finally:
        job.closed.set()
        if overlay:
            overlay.shutdown()
    print(None)


def show_card(job, source, overlay):
    """Process edits, search completion and one terminal action on a dedicated queue.
    Parameters: job - request, source - pinned identity, overlay - dedicated corner view.
    Returns: None.
    """
    print(f"{job=} {source=} {overlay=}")
    from ..code_review.location import open_location

    heading = "Find code  ·  Enter sends project code to OpenRouter\nEsc to cancel\n"
    dismiss = "Right Alt+Esc to close"
    overlay.present_corner_toast(heading + "Where is… ▏", corner="bottom-right",
                                 color="rgba(22, 46, 79, 0.97)")
    hit = None
    timeout = None
    while not job.closed.is_set():
        try:
            action, value = job.frames.get(timeout=timeout)
        except Empty:
            break
        if job.closed.is_set() or action == "cancel":
            break
        if action == "edit":
            overlay.update(heading + value[-100:] + "▏")
        elif action == "send":
            overlay.update("Looking for code…\nRight Alt+Esc to cancel")
            Thread(target=submit, args=(value, source, job), daemon=True).start()
        elif action == "progress":
            overlay.update(progress_card(*value))
        elif action == "result":
            hit = value
            job.ready = True
            overlay.update(f"Found in {hit.root.name}\n{hit.path}:{hit.line}\n"
                           f"{hit.quote.strip()[:90]}\nRight Alt+Enter to open  ·  {dismiss}")
        elif action == "notice":
            overlay.update(f"{value}\n{dismiss}")
            timeout = 15
        elif action == "open" and hit:
            try:
                open_location(hit, job.review)
            except Exception:
                overlay.update("Cannot open this line. Check the file and review state, then ask again.")
                job.closed.wait(5)
            break
    print(None)


def submit(question, source, job):
    """Queue a verified location or one terminal notice.
    Parameters: question - trimmed text, source - pinned identity, job - cancellation and UI queue.
    Returns: None.
    """
    print(f"question=<private length={len(question)}> {source=} {job=}")
    from ..code_review.search import locate

    try:
        hit = locate(question, source, cancelled=job.closed.is_set,
                     progress=lambda *step: job.frames.put(("progress", step)))
        frame = ("result", hit) if hit else ("notice", "No matching line found in the repository")
    except RuntimeError as error:
        frame = ("notice", str(error))
    except Exception:
        frame = ("notice", "Could not read the selected checkout")
    if not job.closed.is_set():
        job.frames.put(frame)
    print(None)


def progress_card(phase, done, total, label):
    """Show completed steps within the current phase, without predicting model time.
    Parameters: phase - search stage, done - completed steps, total - stage budget, label - current work.
    Returns: compact text for the non-focusing corner overlay.
    """
    print(f"{phase=} {done=} {total=} {label=}")
    title = {1: "Changed code", 2: "Agent search", 3: "Full repository"}[phase]
    width = 24
    filled = width * done // total
    bar = "█" * filled + "░" * (width - filled)
    result = f"Find code   {phase}/3  ·  {title}\n{bar}  {done}/{total}\n{label}\nRight Alt+Esc to cancel"
    print(result)
    return result
