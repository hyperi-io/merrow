"""A chart's look in one theme: the active profile's `chart` tokens, the destination's canvas and scale."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from merrow import profile
from merrow.lint import findings

# Text meets this contrast on the canvas, and marks the next.
TEXT_FLOOR = 4.5
MARK_FLOOR = 3.0
_TEXT = ("ink", "muted", "loss", *(f"category-text.{n}" for n in range(1, 5)))
_MARKS = ("parity", "loss", *(f"category.{n}" for n in range(1, 5)))
# Sizes that scale with a destination, as the JS names them, from `chart.size.*`
# and `chart.mark.*`. A dot's size is an area, so it scales by the square.
_SIZES = {
    "title": "size.title",
    "sub": "size.subtitle",
    "label": "size.label",
    "small": "size.small",
    "value": "size.value",
    "tick": "size.tick",
    "stemW": "mark.stem",
    "parityW": "mark.parity",
    "gridW": "mark.grid",
    "rangeW": "mark.range",
    "row": "mark.row",
    "gap": "mark.gap",
    "labelGap": "mark.label-gap",
    "w": "mark.width",
    "cell": "mark.cell",
}
_COLOURS = {
    "canvas": "canvas",
    "ink": "ink",
    "muted": "muted",
    "grid": "grid",
    "parityC": "parity",
    "range": "range",
    "loss": "loss",
    "wash": "wash",
    "ramp-low": "ramp.low",
    "ramp-high": "ramp.high",
    "warm-low": "warm.low",
    "warm-high": "warm.high",
    "on-warm": "warm.on-high",
}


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


def _px(text: str) -> float:
    return float(str(text).removesuffix("px"))


@dataclass(frozen=True, slots=True)
class Theme:
    """One theme's chart look.

    Attributes:
        name: The theme, such as `light`.
        values: What the drawing functions read: colours, sizes, the font.
        problems: Contrast findings: a colour under its floor on the canvas.
    """

    name: str
    values: Mapping[str, Any]
    problems: tuple[str, ...]


def load(
    settings: Any,
    name: str,
    look: Mapping[str, Any],
    pages: Mapping[str, Mapping[str, Any]],
    profile_name: str | None = None,
    scale: float = 1.0,
) -> Theme:
    """Return the chart look of theme `name`, the destination's `look` for it, at `scale`.

    The canvas is the theme's `chart_canvas`, else the `chart.canvas` token.

    Raises:
        ProfileError: The profile, or a token it names, isn't defined.
        KeyError: The profile has no `chart` token a chart needs.
    """
    scope = profile.token_scope(settings, profile_name, name, pages)

    def token(key: str) -> str:
        found = scope.get(f"chart.{key}")
        if found is None:
            raise KeyError(f"profile has no chart.{key} token")
        return found

    values: dict[str, Any] = {key: token(path) for key, path in _COLOURS.items()}
    values["canvas"] = str(look.get("chart_canvas") or values["canvas"])
    values["c1"] = token("category.1")
    values["cats"] = [token(f"category.{n}") for n in range(1, 5)]
    values["catText"] = [token(f"category-text.{n}") for n in range(1, 5)]
    values |= {key: _px(token(path)) * scale for key, path in _SIZES.items()}
    point = float(token("mark.point")) * scale * scale
    values["pt"] = point
    # A value label sits its gap past the dot's edge: the radius, from the area.
    values["pad"] = math.sqrt(point / math.pi) + values["labelGap"]
    values["font"] = token("font.family")
    values["titleFont"] = token("font.title")
    values |= {
        f"{key}W": float(token(f"weight.{key}")) for key in ("title", "label", "value")
    }
    canvas = values["canvas"]
    problems = []
    for key, floor in [
        *((k, TEXT_FLOOR) for k in _TEXT),
        *((k, MARK_FLOOR) for k in _MARKS),
    ]:
        colour = token(key) if key != "loss" else values["loss"]
        got = contrast(colour, canvas)
        if got < floor:
            problems.append(
                findings.finding(
                    "chart-contrast",
                    f"{name}: chart.{key} {colour} is {got:.2f}:1 on {canvas}, under {floor}:1",
                )
            )
    return Theme(name, values, tuple(problems))
