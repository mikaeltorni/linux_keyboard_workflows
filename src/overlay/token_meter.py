"""Extract and paint weekly activity backgrounds without importing GTK."""
from __future__ import annotations

from dataclasses import dataclass
from xml.etree import ElementTree as ET

METER_HEX = "164e63"
TIME_METER_HEX = "6e599e"
METER_COLORS = {
    f"#{METER_HEX}": (22 / 255, 78 / 255, 99 / 255),
    f"#{TIME_METER_HEX}": (110 / 255, 89 / 255, 158 / 255),
}


@dataclass(frozen=True)
class TokenMeterRegion:
    """UTF-8 byte range in a Pango layout and its vertical fill fraction."""
    start: int
    end: int
    fraction: float
    color: str = METER_HEX


def extract_token_meter_regions(markup: str) -> tuple[str, list[TokenMeterRegion]]:
    """Remove reserved meter backgrounds, retaining text and all other styling.

    Parameters: markup - Pango label markup.
    Returns: cleaned markup and the meter regions to paint.
    """
    print(f"markup=<redacted chars={len(markup)}>")
    if not any(f'background="{color}"' in markup for color in METER_COLORS):
        result = markup, []
        print(f"markup=<redacted chars={len(result[0])}> regions={result[1]}")
        return result
    root = ET.fromstring("<root>" + markup + "</root>")
    regions: list[TokenMeterRegion] = []
    offset = 0

    def walk(node):
        """Collect meter regions while advancing across UTF-8 text.

        Parameters: node - current XML element.
        Returns: None.
        """
        print(f"node={node}")
        nonlocal offset
        start = offset
        offset += len((node.text or "").encode("utf-8"))
        for child in node:
            walk(child)
            offset += len((child.tail or "").encode("utf-8"))
        color = node.get("background")
        if color in METER_COLORS:
            node.attrib.pop("background")
            fraction = max(0, min(int(node.attrib.pop("background_alpha", "0")), 65535)) / 65535
            if fraction > 0:
                regions.append(TokenMeterRegion(start, offset, fraction, color[1:]))
        print(None)

    walk(root)
    clean = ET.tostring(root, encoding="unicode")
    result = clean[len("<root>"):-len("</root>")], regions
    print(f"markup=<redacted chars={len(result[0])}> regions={result[1]}")
    return result


def paint_token_meter_regions(context, layout, regions, origin_x, origin_y):
    """Paint exact bottom-up rectangles with a one-pixel minimum fill.

    Parameters: context - drawing context; layout - Pango text layout; regions -
        meter spans; origin_x - layout x offset; origin_y - layout y offset.
    Returns: None.
    """
    print(f"context={context} layout={layout} regions={regions} origin_x={origin_x} origin_y={origin_y}")
    context.save()
    for region in regions:
        opacity = .62 if region.color == TIME_METER_HEX else .93
        context.set_source_rgba(*METER_COLORS[f"#{region.color}"], opacity)
        left = layout.index_to_pos(region.start)
        right = layout.index_to_pos(region.end)
        x = origin_x + left.x / 1024
        y = origin_y + left.y / 1024
        width = (right.x - left.x) / 1024
        height = left.height / 1024
        fill_height = min(height, max(1, height * region.fraction))
        context.rectangle(x, y + height - fill_height, width, fill_height)
        context.fill()
    context.restore()
    print(None)
