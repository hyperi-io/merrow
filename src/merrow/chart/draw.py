"""Draw charts in merrow's offline page: an SVG a theme, a PNG on request, and the boxes the lint measures."""

import contextlib
import copy
import re
from collections.abc import Generator, Mapping, Sequence
from pathlib import Path
from typing import Any

from merrow import MerrowError, bundle, render
from merrow.chart.build import Drawn
from merrow.colour import contrast, mix
from merrow.font import Font, embedded, font

SCRIPT = Path(__file__).with_name("chart.js")
# Attributes a picture in a page never reads, and opacity at its default.
_DROP = re.compile(
    r' (?:class|role|aria-roledescription|aria-label|aria-hidden|pointer-events)="[^"]*"'
    r'| (?:stroke-|fill-)?opacity="1"'
)
_FONT = re.compile(r' font-family="([^"]*)"')
_SIZE = re.compile(r'<svg[^>]* width="([\d.]+)" height="([\d.]+)"')
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


class ChartRenderError(MerrowError):
    """Vega failed on a chart."""


def scripts(settings: Any) -> list[Path]:
    """Return the pinned Vega bundles, fetched when missing, then merrow's chart script."""
    bundles = settings.get("chart")["bundles"]
    return [bundle.fetch(settings, wanted) for wanted in bundles] + [SCRIPT]


def trimmed(svg: str) -> str:
    """Return Vega's SVG with unread attributes dropped and its commonest font named once on the root."""
    fonts = _FONT.findall(svg)
    svg = _DROP.sub("", svg)
    if fonts:
        common = max(sorted(set(fonts)), key=fonts.count)
        svg = svg.replace(f' font-family="{common}"', "")
        svg = svg.replace("<svg ", f'<svg font-family="{common}" ', 1)
    return svg


def size(svg: str) -> tuple[float, float]:
    """Return an SVG's width and height in px.

    Raises:
        ChartRenderError: The root has no width and height.
    """
    found = _SIZE.search(svg)
    if found is None:
        raise ChartRenderError("the SVG root has no width and height")
    return float(found[1]), float(found[2])


def themed(drawn: Drawn, values: Mapping[str, Any]) -> dict[str, Any]:
    """Return a chart's spec in one theme: a heatmap's cell fills, and the text colour that reads best on each.

    Raises:
        ChartRenderError: A heatmap stop names no chart colour.
    """
    spec = copy.deepcopy(drawn.spec)
    if drawn.kind != "heat":
        return spec
    stops = []
    for at, name in spec["stops"]:
        colour = str(values.get(name, name))
        if not _HEX.fullmatch(colour):
            raise ChartRenderError(
                f"{drawn.name}: stop colour {name!r} is no chart colour"
            )
        stops.append((float(at), colour))
    inks = (values["ink"], values["on-warm"])
    for row in spec["rows"]:
        row["fills"] = [mix(stops, value) for value in row["values"]]
        row["inks"] = [
            max(inks, key=lambda ink, fill=fill: contrast(ink, fill))
            for fill in row["fills"]
        ]
    return spec


class Drawer:
    """A page with Vega, Vega-Lite and the chart kinds loaded, which draws, measures and shoots charts.

    Attributes:
        page: The playwright page, offline.
        browser: The browser it runs in, as `browser.launch` names it.
    """

    def __init__(self, page: Any, browser_name: str, chart_font: Font) -> None:
        """Hold a page `drawing` set up, and the chart font each SVG embeds."""
        self.page = page
        self.browser = browser_name
        self._font = chart_font
        self._shots = render.Shots(page.context.browser)

    def svg(
        self, drawn: Drawn, values: Mapping[str, Any]
    ) -> tuple[str, dict[str, Any], dict[str, Any]]:
        """Return a chart's SVG in a theme, the boxes the lint reads, and the spec it drew.

        Raises:
            ChartRenderError: Vega failed on the chart, or a heatmap stop names no colour.
        """
        # Imported here so the steps that need no page run without playwright.
        from playwright.sync_api import Error

        spec = themed(drawn, values)
        try:
            raw = self.page.evaluate(
                "async ([k, d, t]) => await window.chart[k](d, t)",
                [drawn.kind, spec, dict(values)],
            )
            boxes = self.page.evaluate(
                "async (s) => await window.chart.measure(s)", raw
            )
        except Error as failure:
            raise ChartRenderError(f"{drawn.name}: {failure.message}") from failure
        return embedded(trimmed(raw), self._font), boxes, spec

    def png(
        self,
        svg: str,
        target: Path,
        canvas: str,
        scale: float,
        frame: Sequence[int] | None = None,
    ) -> None:
        """Write an SVG as a PNG at `scale`, fitted to a `frame` of width and height in px when given.

        Raises:
            ChartRenderError: The SVG root has no width and height.
        """
        self._shots.png(svg, target, canvas, scale, frame, size(svg))


@contextlib.contextmanager
def drawing(settings: Any) -> Generator[Drawer]:
    """Yield a chart drawer in merrow's offline page, closing its browser however the block ends."""
    chart_font = font(settings)
    head = f"<style>{chart_font.face()}</style>"
    with render.page(settings, scripts(settings), head=head) as (opened, name):
        opened.evaluate(
            "f => Promise.all(['400', '500', '600', '650'].map(w => document.fonts.load(`${w} 13px ${f}`)))",
            chart_font.family,
        )
        yield Drawer(opened, name, chart_font)
