"""On-screen overlay package for visualising in-progress § hotkey sequences.

While the section (``§``) key is held and a sequence is being typed, the
captured characters are suppressed by the interceptor and therefore never
appear in the focused application. This package renders a small, semi
transparent text box centred on the configured primary monitor so the user can see
exactly what they have typed so far, along with the matching command suggestions.

Modules:
    - overlay_protocol: Interface definition and a no-op NullOverlayController.
    - caret_locator: Resolves the configured primary monitor used for placement.
    - overlay_window: GTK popup widget that renders the captured buffer.
    - overlay_controller: Threaded GTK controller exposing show/update/hide.
"""

from .overlay_protocol import NullOverlayController, OverlayController

__all__ = ["NullOverlayController", "OverlayController"]
