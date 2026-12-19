"""WCAG 2.x colour maths: relative luminance, contrast ratio, the floors text and marks meet, and sRGB mixing."""

# Text meets this contrast on the canvas, and marks the next.
TEXT_FLOOR = 4.5
MARK_FLOOR = 3.0


def luminance(colour: str) -> float:
    """Return a `#RRGGBB` colour's WCAG 2.x relative luminance."""
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(one: str, other: str) -> float:
    """Return the WCAG 2.x contrast ratio of two `#RRGGBB` colours."""
    high, low = sorted((luminance(one), luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def mix(stops: list[tuple[float, str]], value: float) -> str:
    """Return the colour at `value` on a scale of stops, mixed in sRGB and clamped at the ends."""
    if value <= stops[0][0]:
        return stops[0][1]
    for (low, below), (high, above) in zip(stops, stops[1:], strict=False):
        if value <= high:
            share = (value - low) / (high - low) if high > low else 1.0
            parts = [
                round(
                    int(below[i : i + 2], 16) * (1 - share)
                    + int(above[i : i + 2], 16) * share
                )
                for i in (1, 3, 5)
            ]
            return "#" + "".join(f"{p:02X}" for p in parts)
    return stops[-1][1]
