"""Heuristics for scoring keyboard-like input devices."""

from evdev import InputDevice

from ..base_component import BaseComponent


class DeviceScorer(BaseComponent):
    """Calculates a preference score for candidate input devices."""

    def __init__(self, logger=None):
        """
        Prepare the scorer with a debug logger.

        Args:
            logger: Debug logger instance used for emitting entry logs.
        """
        super().__init__(logger)
        self.log_entry("device_scorer.py_DeviceScorer.__init__")

    def score(self, dev: InputDevice, caps: list[int]) -> int:
        """
        Score the device to prioritize real keyboards over virtual devices.

        Args:
            dev: Input device under evaluation.
            caps: Capability codes for the device.
        """
        self.log_entry(
            "device_scorer.py_score",
            dev=dev,
            caps_count=len(caps),
        )

        name = (dev.name or "").lower()
        phys = dev.phys or ""

        score = 0
        if phys:
            score += 2
        if phys.endswith("/input0"):
            score += 4
        if any(token in name for token in ("keyboard", "kbd", "at translated")):
            score += 3
        if "system control" in name or "consumer control" in name:
            score -= 1
        if "virtual" in name or "uinput" in name:
            score -= 5
        if dev.info.vendor == 0x0001 and dev.info.product == 0x0001:
            score -= 3
        if len(caps) > 70:
            score += 1

        return score
