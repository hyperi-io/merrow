"""A profile's paint: gradient fills and a glow for its classes, from its tokens.

Mermaid fills a class with one flat colour. Paint adds the SVG defs a gradient
and a glow need, each id under the diagram's root id, and checks the class's
text colour against every part of the gradient it sits on.
"""

import dataclasses
import math
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from merrow.colour import TEXT_FLOOR, contrast, mix

_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
# Colours checked between each pair of stops, past the stops themselves.
_SAMPLES = 64
# Motion that stops within 5 s needs no pause control (WCAG 2.2.2).
MOTION_SECONDS = 5.0


class PaintError(ValueError):
    """A profile's `paint` entry is wrong."""


@dataclasses.dataclass(frozen=True, slots=True)
class Fill:
    """A linear gradient: its stops in order and its angle, 0 left to right, 90 top to bottom."""

    stops: tuple[str, ...]
    angle: float = 90.0

    def colours(self) -> list[str]:
        """Return each stop and `_SAMPLES` mixes between each pair, the colours text can sit on."""
        if len(self.stops) == 1:
            return list(self.stops)
        last = len(self.stops) - 1
        scale = [(index / last, stop) for index, stop in enumerate(self.stops)]
        steps = _SAMPLES * last
        return [mix(scale, step / steps) for step in range(steps + 1)]


@dataclasses.dataclass(frozen=True, slots=True)
class Glow:
    """A blur of a shape's outline in one colour, drawn behind the shape."""

    std_deviation: float
    colour: str
    opacity: float


@dataclasses.dataclass(frozen=True, slots=True)
class Dots:
    """A dot run along each arrow, `passes` times, then gone.

    Attributes:
        colours: The dot colours, taken in turn by arrow depth.
        radius: The dot's radius, in px.
        seconds: One pass along an arrow.
        passes: How many times it runs.
    """

    colours: tuple[str, ...]
    radius: float
    seconds: float
    passes: int

    def css(self, root: str) -> str:
        """Return the rules that run the dots of diagram `root`, none under reduced motion."""
        dot = f"#{root} .{root}-dot"
        return (
            f"{dot}{{fill:none;stroke-width:{self.radius * 2:g}px;stroke-linecap:round;"
            "stroke-dasharray:0 100;opacity:0;"
            f"animation:{root}-flow {self.seconds:g}s linear {self.passes}}}"
            f"@keyframes {root}-flow{{0%{{stroke-dashoffset:0;opacity:1}}"
            f"100%{{stroke-dashoffset:-100;opacity:1}}}}"
            f"@media (prefers-reduced-motion: reduce){{{dot}{{display:none;animation:none}}}}"
        )


@dataclasses.dataclass(frozen=True, slots=True)
class Paint:
    """What a profile paints: text colour, fills by name, each class's fill and glow.

    Attributes:
        ink: The text colour on every painted fill.
        fills: Each gradient by name.
        classes: Each painted class and the fill it takes.
        glows: The painted classes that glow.
        glow: The glow, when any class takes it.
        dots: The dots its arrows run, where a destination plays motion.
        logo_size: A node logo's side in px, 0 where the profile draws none.
        pairs: Other text and the colour it sits on, by what it is, such as
            an arrow label on its pill.
        logo_place: Where a logo sits in the padding its class reserves:
            `left` of the label, or `above` it.
    """

    ink: str
    fills: Mapping[str, Fill]
    classes: Mapping[str, str]
    glows: frozenset[str]
    glow: Glow | None
    dots: Dots | None = None
    logo_size: float = 0.0
    pairs: Mapping[str, tuple[str, str]] = dataclasses.field(default_factory=dict)
    logo_place: str = "left"

    def defs(self, root: str) -> str:
        """Return the `<defs>` block for a diagram whose SVG id is `root`."""
        parts = [
            _gradient(f"{root}-fill-{name}", fill)
            for name, fill in sorted(self.fills.items())
        ]
        if self.glow and self.glows:
            parts.append(_filter(f"{root}-glow", self.glow))
        return f"<defs>{''.join(parts)}</defs>"

    def problems(self) -> list[str]:
        """Return each painted class whose text falls under the text floor somewhere on its fill."""
        found = []
        for class_name, fill_name in sorted(self.classes.items()):
            colours = self.fills[fill_name].colours()
            worst = min(colours, key=lambda colour: contrast(self.ink, colour))
            ratio = contrast(self.ink, worst)
            if ratio < TEXT_FLOOR:
                found.append(
                    f"class {class_name}: text {self.ink} on {worst} in fill "
                    f"{fill_name} is {ratio:.2f}:1, under {TEXT_FLOOR}:1"
                )
        for what, (text, under) in sorted(self.pairs.items()):
            ratio = contrast(text, under)
            if ratio < TEXT_FLOOR:
                found.append(
                    f"{what}: text {text} on {under} is {ratio:.2f}:1, under {TEXT_FLOOR}:1"
                )
        return found


def _hex(value: str, where: str) -> str:
    """Return `value` upper-cased when it is an opaque `#RRGGBB` colour.

    Raises:
        PaintError: It isn't one.
    """
    if not _HEX.fullmatch(value):
        raise PaintError(f"{where}: {value!r} is not an opaque #RRGGBB colour")
    return value.upper()


def _number(value: str, where: str) -> float:
    """Return `value` as a finite number.

    Raises:
        PaintError: It isn't one.
    """
    try:
        number = float(value)
    except ValueError:
        raise PaintError(f"{where}: {value!r} is not a number") from None
    if not math.isfinite(number):
        raise PaintError(f"{where}: {value!r} is not a finite number")
    return number


def _gradient(gradient_id: str, fill: Fill) -> str:
    """Return a `<linearGradient>` across the shape's box at the fill's angle."""
    radians = math.radians(fill.angle)
    dx, dy = math.cos(radians) / 2, math.sin(radians) / 2
    ends = (
        f'x1="{0.5 - dx:.4g}" y1="{0.5 - dy:.4g}" '
        f'x2="{0.5 + dx:.4g}" y2="{0.5 + dy:.4g}"'
    )
    last = max(len(fill.stops) - 1, 1)
    stops = "".join(
        f'<stop offset="{index / last:.4g}" stop-color="{stop}"/>'
        for index, stop in enumerate(fill.stops)
    )
    return f'<linearGradient id="{gradient_id}" {ends}>{stops}</linearGradient>'


def _filter(filter_id: str, glow: Glow) -> str:
    """Return a `<filter>` that draws a blurred outline in the glow colour under the shape."""
    return (
        f'<filter id="{filter_id}" x="-50%" y="-50%" width="200%" height="200%">'
        f'<feGaussianBlur in="SourceAlpha" stdDeviation="{glow.std_deviation:g}" result="blur"/>'
        f'<feFlood flood-color="{glow.colour}" flood-opacity="{glow.opacity:g}"/>'
        '<feComposite in2="blur" operator="in" result="glow"/>'
        '<feMerge><feMergeNode in="glow"/><feMergeNode in="SourceGraphic"/></feMerge>'
        "</filter>"
    )


def from_entry(
    entry: Mapping[str, Any], resolve: Callable[[str], str], classes: Sequence[str]
) -> Paint:
    """Return the paint a profile's `paint` entry describes, its aliases resolved by `resolve`.

    `classes` are the profile's own class names, the only ones paint may name.

    Raises:
        PaintError: A colour isn't opaque `#RRGGBB`, a number isn't one, a
            class isn't the profile's, or a class names a fill there isn't.
    """
    ink = _hex(resolve(str(entry.get("ink", ""))), "paint.ink")
    fills = {}
    for name, given in (entry.get("fills") or {}).items():
        where = f"paint.fills.{name}"
        stops = tuple(
            _hex(resolve(str(stop)), where) for stop in given.get("stops") or ()
        )
        if not stops:
            raise PaintError(f"{where}: no stops")
        angle = _number(resolve(str(given.get("angle", 90))), f"{where}.angle")
        fills[str(name)] = Fill(stops, angle)
    painted, glows = {}, set()
    for class_name, given in (entry.get("classes") or {}).items():
        where = f"paint.classes.{class_name}"
        if class_name not in classes:
            raise PaintError(f"{where}: the profile has no class {class_name}")
        fill_name = str(given.get("fill", ""))
        if fill_name not in fills:
            raise PaintError(f"{where}: no fill {fill_name!r} under paint.fills")
        painted[str(class_name)] = fill_name
        if given.get("glow"):
            glows.add(str(class_name))
    glow = None
    if given_glow := entry.get("glow"):
        glow = Glow(
            _number(
                resolve(str(given_glow.get("std_deviation", 6))),
                "paint.glow.std_deviation",
            ),
            _hex(resolve(str(given_glow.get("colour", ""))), "paint.glow.colour"),
            _number(resolve(str(given_glow.get("opacity", 1))), "paint.glow.opacity"),
        )
    if glows and glow is None:
        raise PaintError("paint.classes: a class glows but paint.glow is not set")
    given_dots = entry.get("dots")
    dots = _dots(given_dots, resolve) if given_dots else None
    logo_size, logo_place = 0.0, "left"
    if given_logo := entry.get("logo"):
        size = resolve(str(given_logo.get("size", "")))
        logo_size = _number(size, "paint.logo.size")
        if logo_size <= 0:
            raise PaintError("paint.logo.size: a logo's side is above 0 px")
        logo_place = str(given_logo.get("place", "left"))
        if logo_place not in ("left", "above"):
            raise PaintError(f"paint.logo.place: {logo_place!r} is not left or above")
    pairs = {}
    for what, given in (entry.get("pairs") or {}).items():
        where = f"paint.pairs.{what}"
        if not isinstance(given, Sequence) or isinstance(given, str) or len(given) != 2:
            raise PaintError(f"{where}: a text colour and the colour it sits on")
        text, under = (_hex(resolve(str(colour)), where) for colour in given)
        pairs[str(what)] = (text, under)
    return Paint(
        ink, fills, painted, frozenset(glows), glow, dots, logo_size, pairs, logo_place
    )


def _dots(given: Mapping[str, Any], resolve: Callable[[str], str]) -> Dots:
    """Return a `paint.dots` entry, its aliases resolved by `resolve`.

    Raises:
        PaintError: A colour isn't opaque `#RRGGBB`, a size or time isn't
            above 0, `passes` isn't a whole number from 1, or the run lasts
            past `MOTION_SECONDS`.
    """
    colours = tuple(
        _hex(resolve(str(colour)), "paint.dots.colours")
        for colour in given.get("colours") or ()
    )
    if not colours:
        raise PaintError("paint.dots.colours: no colours")
    radius = _number(resolve(str(given.get("radius", 3))), "paint.dots.radius")
    seconds = _number(resolve(str(given.get("seconds", 2))), "paint.dots.seconds")
    if radius <= 0 or seconds <= 0:
        raise PaintError("paint.dots: radius and seconds are above 0")
    passes = str(resolve(str(given.get("passes", 2))))
    if not passes.isdigit() or int(passes) < 1:
        raise PaintError(f"paint.dots.passes: {passes!r} is not a whole number from 1")
    if int(passes) * seconds > MOTION_SECONDS:
        raise PaintError(
            f"paint.dots: {passes} passes of {seconds:g} s run "
            f"{int(passes) * seconds:g} s, past {MOTION_SECONDS:g} s"
        )
    return Dots(colours, radius, seconds, int(passes))
