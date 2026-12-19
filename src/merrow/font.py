"""The embedded font: the pinned woff2, cut to the glyphs an SVG draws so any viewer lays it out alike."""

import base64
import dataclasses
import functools
import html
import io
import re
from typing import Any

from merrow import bundle, config

_TEXT = re.compile(r"<t(?:ext|span)\b[^>]*>([^<]*)")
_OPEN = re.compile(r"<svg\b[^>]*>")
_UNDRAWN = re.compile(r"<(style|title|desc)\b[^>]*>.*?</\1>", re.DOTALL)
_NODE_TEXT = re.compile(r">([^<]+)<")
_STACK = re.compile(r"(font-family:\s*)([^;}<>]+)")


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


def inlined(svg: str, chart_font: Font, family: str) -> str:
    """Return the SVG drawing in a cut of `chart_font` named `family`, first in each font stack that names `chart_font`.

    The cut holds the glyphs of every drawn text node, HTML labels included.
    An inline SVG's `@font-face` is document-wide, so the family is the
    diagram's own: a cut named `Inter` would shadow the page's own Inter. An
    SVG with no stack naming `chart_font` comes back as it is.
    """

    def first(found: re.Match[str]) -> str:
        named = (item.strip().strip("\"'") for item in found[2].split(","))
        if chart_font.family not in named:
            return found[0]
        return f'{found[1]}"{family}",{found[2]}'

    stacked = _STACK.sub(first, svg)
    drawn = _UNDRAWN.sub("", svg)
    text = "".join(html.unescape(found) for found in _NODE_TEXT.findall(drawn))
    if stacked == svg or not text.strip():
        return svg
    cut = _cut(chart_font.data, "".join(sorted(set(text))))
    face = dataclasses.replace(chart_font, family=f'"{family}"').face(cut)
    return _OPEN.sub(
        lambda opened: f"{opened[0]}<style>{face}</style>", stacked, count=1
    )
