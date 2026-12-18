"""Draw charts in merrow's offline page: an SVG a theme, a PNG on request, and the boxes the lint measures."""

import base64
import contextlib
import copy
import dataclasses
import functools
import html
import io
import re
from collections.abc import Generator, Mapping, Sequence
from pathlib import Path
from typing import Any

from merrow import MerrowError, bundle, config, render
from merrow.chart.build import Drawn
from merrow.chart.theme import contrast, mix

SCRIPT = Path(__file__).with_name("chart.js")
# Attributes a picture in a page never reads, and opacity at its default.
_DROP = re.compile(
    r' (?:class|role|aria-roledescription|aria-label|aria-hidden|pointer-events)="[^"]*"'
    r'| (?:stroke-|fill-)?opacity="1"'
)
_FONT = re.compile(r' font-family="([^"]*)"')
_SIZE = re.compile(r'<svg[^>]* width="([\d.]+)" height="([\d.]+)"')
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_TEXT = re.compile(r"<t(?:ext|span)\b[^>]*>([^<]*)")
_OPEN = re.compile(r"<svg\b[^>]*>")


class ChartRenderError(MerrowError):
    """Vega failed on a chart."""


@dataclasses.dataclass(frozen=True)
class Font:
    """The chart font: its family name and its woff2 bytes."""

    family: str
    data: bytes

    def face(self, data: bytes | None = None) -> str:
        """Return the `@font-face` rule for this font, or for `data`, a cut of it."""
        encoded = base64.b64encode(self.data if data is None else data).decode("ascii")
        return (
            f"@font-face{{font-family:{self.family};font-weight:100 900;"
            f"src:url(data:font/woff2;base64,{encoded}) format('woff2')}}"
        )


def font(settings: Any) -> Font:
    """Return the chart font: a reference repo's `path`, else the npm file the lock pins, fetched once."""
    wanted = settings.get("chart")["font"]
    if wanted.get("path"):
        path = config.data_file(settings, str(wanted["path"]))
    else:
        path = bundle.fetch(settings, wanted)
    return Font(str(wanted["family"]), path.read_bytes())


@functools.cache
def _cut(data: bytes, text: str) -> bytes:
    """Return `data` as a woff2 holding only the glyphs `text` draws, the weight axis kept."""
    # Imported here so the steps that draw nothing run without the render extra.
    from fontTools import subset
    from fontTools.ttLib import TTFont

    subsetter = subset.Subsetter(subset.Options())
    subsetter.populate(text=text)
    loaded = TTFont(io.BytesIO(data))
    subsetter.subset(loaded)
    loaded.flavor = "woff2"
    out = io.BytesIO()
    loaded.save(out)
    return out.getvalue()


def embedded(svg: str, chart_font: Font) -> str:
    """Return the SVG with a `@font-face` holding the glyphs its text draws, so any viewer lays it out alike."""
    text = "".join(html.unescape(found) for found in _TEXT.findall(svg))
    if not text:
        return svg
    cut = _cut(chart_font.data, "".join(sorted(set(text))))
    style = f"<style>{chart_font.face(cut)}</style>"
    return _OPEN.sub(lambda opened: opened[0] + style, svg, count=1)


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
        self._shots: dict[float, Any] = {}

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
        """Write an SVG as a PNG at `scale`, fitted to a `frame` of width and height in px when given."""
        if scale not in self._shots:
            shot = self.page.context.browser.new_page(device_scale_factor=scale)
            shot.route("**/*", lambda route: route.abort())
            self._shots[scale] = shot
        shot = self._shots[scale]
        width, height = size(svg)
        if frame:
            fit = min(frame[0] * 0.94 / width, frame[1] * 0.94 / height)
            fitted = svg.replace("<svg ", '<svg style="width:100%;height:100%" ', 1)
            body = (
                f'<div id="f" style="width:{frame[0]}px;height:{frame[1]}px;display:flex;'
                f'align-items:center;justify-content:center;background:{canvas}">'
                f'<div style="width:{width * fit}px;height:{height * fit}px">{fitted}</div></div>'
            )
        else:
            body = f'<div id="f" style="display:inline-block;background:{canvas}">{svg}</div>'
        shot.set_content(
            f"<!doctype html><style>body{{margin:0;background:{canvas}}}</style>{body}"
        )
        shot.evaluate("document.fonts.ready.then(() => true)")
        shot.locator("#f").screenshot(path=str(target))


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
