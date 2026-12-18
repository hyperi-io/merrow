"""The SVG a clip ends on: drawn in merrow's Chrome at the clip's size."""

from pathlib import Path
from typing import Any

from merrow import render
from merrow.clip.model import ClipError


def background(settings: Any, theme: str) -> str:
    """Return the colour behind the SVG: the terminal theme's background, else the config's."""
    themes = settings.get("clip")["themes"]
    if theme in themes and themes[theme].get("background"):
        return str(themes[theme]["background"])
    return str(settings.get("clip")["end_frame"]["background"])


def draw(
    svg: Path, target: Path, size: tuple[int, int], colour: str, settings: Any
) -> None:
    """Write `svg` as a PNG of `size` at `target`, fitted to the frame on `colour`.

    Raises:
        ClipError: The SVG can't be read.
        BrowserError: No browser starts.
    """
    try:
        text = svg.read_text(encoding="utf-8")
    except OSError as failed:
        raise ClipError(f"end_frame {svg}: {failed.strerror}") from failed
    fitted = text.replace("<svg ", '<svg style="width:94%;height:94%" ', 1)
    width, height = size
    body = (
        f'<div id="f" style="width:{width}px;height:{height}px;display:flex;'
        f'align-items:center;justify-content:center;background:{colour}">{fitted}</div>'
    )
    with render.page(settings, []) as (opened, _):
        shot = opened.context.browser.new_page(
            viewport={"width": width, "height": height}
        )
        # An SVG is drawn from its own markup, never from the network.
        shot.route("**/*", lambda route: route.abort())
        shot.set_content(f"<!doctype html><style>body{{margin:0}}</style>{body}")
        shot.evaluate("document.fonts.ready.then(() => true)")
        shot.locator("#f").screenshot(path=str(target))
