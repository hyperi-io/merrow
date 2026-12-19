"""Mermaid to SVG in a browser page, once per configured theme, with every built icon pack registered.

Packs are read from the packs dir as local files and the page is offline, so
a diagram reaches no network. The first render may install the pinned browser
and fetch the pinned Mermaid bundle. A Markdown file renders each of its
`mermaid` fences.
"""

import contextlib
import re
from collections.abc import Generator, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from merrow import MerrowError, browser, bundle, config, iconpack, post
from merrow.fence import fences

_ICONIFY_ID = re.compile(r"IconifyId[0-9a-f]+")
_ID = re.compile(r'\bid="([^"]+)"')
_PATH_DATA = re.compile(r'( d=")([^"]*)(")')
_LONG_DECIMAL = re.compile(r"(-?\d+\.\d{2})\d+")

MARKDOWN = (".md", ".markdown", ".mdx")


def is_markdown(path: Path) -> bool:
    """Return whether `path` is a Markdown page, whose diagrams sit in fences."""
    return path.suffix.lower() in MARKDOWN


# Runs in the page with [source, id, Mermaid config, background colour]. Mermaid's
# HTML labels are not valid XML, so the SVG is parsed as HTML and written as XML.
# Strict comes last because that parse runs whatever a label carries.
_RENDER = """async ([source, id, options, background]) => {
  mermaid.initialize({startOnLoad: false, ...options, securityLevel: 'strict'});
  const { svg } = await mermaid.render(id, source);
  const host = document.createElement('div');
  host.innerHTML = svg;
  const root = host.querySelector('svg');
  root.style.backgroundColor = background;
  return new XMLSerializer().serializeToString(root);
}"""
_PACKS = (
    "packs => mermaid.registerIconPacks(packs.map(p => ({name: p.prefix, icons: p})))"
)


class RenderError(MerrowError):
    """Mermaid failed on a diagram."""


@dataclass(frozen=True, slots=True)
class Diagram:
    """One diagram to render.

    Attributes:
        name: Output stem: the file stem, plus `-<n>` for a Markdown fence.
        source: The Mermaid text.
        themed: The text a theme draws in place of `source`, by theme.
    """

    name: str
    source: str
    themed: Mapping[str, str] = field(default_factory=dict)


def diagrams(path: Path) -> Iterator[Diagram]:
    """Yield the diagrams in a `.mmd` file, or each `mermaid` fence in Markdown."""
    text = path.read_text(encoding="utf-8")
    if not is_markdown(path):
        yield Diagram(path.stem, text)
        return
    drawn = [found for found in fences(text.split("\n")) if found.kind == "mermaid"]
    for number, found in enumerate(drawn, 1):
        yield Diagram(f"{path.stem}-{number}", found.body)


def _trimmed(svg: str) -> str:
    """Return the SVG with path coordinates cut to 2 decimals, a hundredth of a pixel.

    Mermaid's stadium and neo-look paths carry 15-digit coordinates, half the file.
    """
    return _PATH_DATA.sub(
        lambda found: found[1] + _LONG_DECIMAL.sub(r"\1", found[2]) + found[3], svg
    )


def _stable_ids(svg: str, prefix: str) -> str:
    """Return the SVG with Iconify's random per-render ids renamed in order, so a render repeats byte for byte."""
    names: dict[str, str] = {}
    return _ICONIFY_ID.sub(
        lambda found: names.setdefault(found[0], f"{prefix}-icon{len(names)}"), svg
    )


def unscoped(svg: str, root: str) -> list[str]:
    """Return the ids in `svg` that don't carry the diagram's `root` id, which collide when two diagrams share a page."""
    return sorted({found for found in _ID.findall(svg) if root not in found})


def _scoped_ids(svg: str, root: str) -> str:
    """Return the SVG with every id that lacks `root` renamed under it, and each `#` reference to one renamed to match.

    Mermaid's edge ids and placed group-icon bodies don't carry the diagram's id.
    """
    loose = unscoped(svg, root)
    if not loose:
        return svg
    named = "|".join(re.escape(found) for found in sorted(loose, key=len, reverse=True))
    svg = re.sub(rf'\bid="({named})"', rf'id="{root}-\1"', svg)
    return re.sub(rf"#({named})(?![\w-])", rf"#{root}-\1", svg)


def svg_id(name: str, theme: str) -> str:
    """Return the SVG id a diagram renders under: from its name, so a render repeats whatever else is in the batch."""
    return "d-" + re.sub(r"[^A-Za-z0-9_-]", "-", f"{name}-{theme}")


class Session:
    """One browser page with the pinned Mermaid and every built icon pack, which render and lint both draw in.

    Attributes:
        page: The playwright page, offline.
        browser: The browser it runs in, as `browser.launch` names it.
    """

    def __init__(self, page: Any, browser_name: str, settings: Any) -> None:
        """Hold a page `session` set up, and the render config it draws with."""
        self.page = page
        self.browser = browser_name
        self._options: Mapping[str, Any] = settings.get("render")
        self._packs = config.pack_files(settings)

    def draw(
        self,
        name: str,
        source: str,
        theme: str,
        look: Mapping[str, Any],
        extra: Mapping[str, Any] | None = None,
    ) -> str:
        """Return one diagram's SVG in a theme, as merrow publishes it.

        `look` is the theme's `render.themes` entry. `extra` is Mermaid config
        over `render.mermaid_config`, such as a renderer's own layout.

        Raises:
            RenderError: Mermaid failed on the diagram.
        """
        # Imported here so the steps that need no page run without playwright.
        from playwright.sync_api import Error

        suffix = str(look.get("icon_suffix", ""))
        text = post.themed(source, suffix, self._packs)
        mermaid = {**self._options["mermaid_config"], **(extra or {})}
        mermaid["theme"] = look["mermaid"]
        shown_id = svg_id(name, theme)
        try:
            svg = self.page.evaluate(
                _RENDER, [text, shown_id, mermaid, look["background"]]
            )
        except Error as failure:
            raise RenderError(f"{name} ({theme}): {failure.message}") from failure
        if groups := post.marks(source):
            svg = post.group_icons(self.page, svg, groups, self._packs, suffix)
        return _trimmed(_scoped_ids(_stable_ids(svg, shown_id), shown_id))


@contextlib.contextmanager
def page(
    settings: Any, scripts: Sequence[Path], column: int = 0, head: str = ""
) -> Generator[tuple[Any, str]]:
    """Yield an offline page running `scripts` and the browser's name, closing it however the block ends.

    `column` is the page width a laid-out drawing is measured in, 0 for any.
    `head` is markup for the page's head, such as a font's `@font-face`.
    """
    # Imported here so the steps that need no page run without playwright.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as driver:
        shown, name = browser.launch(driver, settings)
        try:
            opened = shown.new_page(
                viewport={"width": (column or 1240) + 40, "height": 700}
            )
            browser.offline(opened)
            opened.set_content(
                f'<!doctype html><head>{head}</head><div id="o" style="width:{column or 1240}px;padding:16px"></div>'
            )
            for script in scripts:
                opened.add_script_tag(path=str(script))
            yield opened, name
        finally:
            shown.close()


@contextlib.contextmanager
def session(
    settings: Any, column: int = 0, script: Path | None = None
) -> Generator[Session]:
    """Yield a drawing session, closing its browser however the block ends.

    `column` is the page width a laid-out diagram is measured in, 0 for any.
    `script` is a Mermaid bundle in place of the pinned one.
    """
    with page(settings, [script or bundle.path(settings)], column) as (opened, name):
        packs = config.pack_files(settings)
        opened.evaluate(
            _PACKS, [pack.data for pack in iconpack.read_all(packs.values())]
        )
        yield Session(opened, name, settings)


def render(
    items: list[Diagram],
    out_dir: Path,
    settings: Any,
    themes: Sequence[str] | None = None,
    pages: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Render each diagram once per theme into `out_dir` and return what was written.

    `themes` limits it to those themes. `pages` is a destination's themes, in
    place of `render.themes`. Each entry names the browser it was drawn in.

    Raises:
        RenderError: Mermaid failed on a diagram.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    with session(settings) as drawing:
        for item in items:
            for theme, look in (pages or settings.get("render")["themes"]).items():
                if themes is not None and theme not in themes:
                    continue
                text = item.themed.get(theme, item.source)
                svg = drawing.draw(item.name, text, theme, look)
                target = out_dir / f"{item.name}-{theme}.svg"
                target.write_text(svg, encoding="utf-8", newline="\n")
                written.append(
                    {
                        "diagram": item.name,
                        "theme": theme,
                        "svg": str(target),
                        "browser": drawing.browser,
                    }
                )
    return written
