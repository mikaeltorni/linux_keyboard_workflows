"""Rank evdev keyboards for the interceptor."""

import sys
from evdev import InputDevice

from ..base_component import BaseComponent
from ..native import review_module


class DeviceScorer(BaseComponent):
    """Provide device metadata to the native keyboard scorer."""

    def score(self, dev: InputDevice, caps: list[int]) -> int:
        """Rank a keyboard by its hardware and key capabilities.
        Parameters: self - scorer; dev - evdev device; caps - supported keys.
        Returns: preference score, higher for physical keyboards.
        """
        print(f"self={object.__repr__(self)} dev=<device> caps={caps}", file=sys.stderr)
        result = review_module().device_score(
            dev.name or "", dev.phys or "", dev.info.vendor, dev.info.product, len(caps)
        )
        print(result, file=sys.stderr)
        return result
