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

from merrow import MerrowError, browser, bundle, config, font, iconpack, post
from merrow.destination import Destination
from merrow.fence import fences
from merrow.paint import Paint
from merrow.write import NODE_LOGO

_ICONIFY_ID = re.compile(r"IconifyId[0-9a-f]+")
_ID = re.compile(r'\bid="([^"]+)"')
_PATH_DATA = re.compile(r'( d=")([^"]*)(")')
_LONG_DECIMAL = re.compile(r"(-?\d+\.\d{2})\d+")

MARKDOWN = (".md", ".markdown", ".mdx")


def is_markdown(path: Path) -> bool:
    """Return whether `path` is a Markdown page, whose diagrams sit in fences."""
    return path.suffix.lower() in MARKDOWN


# Runs in the page with [source, id, Mermaid config, background colour or null].
# Mermaid's HTML labels are not valid XML, so the SVG is parsed as HTML and
# written as XML. Strict comes last because that parse runs whatever a label carries.
_RENDER = """async ([source, id, options, background]) => {
  mermaid.initialize({startOnLoad: false, ...options, securityLevel: 'strict'});
  const { svg } = await mermaid.render(id, source);
  const host = document.createElement('div');
  host.innerHTML = svg;
  const root = host.querySelector('svg');
  if (background) root.style.backgroundColor = background;
  return new XMLSerializer().serializeToString(root);
}"""
_ROOT = re.compile(r"<svg\b[^>]*>")
_SIZE = re.compile(r'\s(width|height)="([^"]*)"')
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
        paints: The paint its profile gives each theme, where it has one.
    """

    name: str
    source: str
    themed: Mapping[str, str] = field(default_factory=dict)
    paints: Mapping[str, Paint] = field(default_factory=dict)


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


# Runs in the page with [svg text, root id, defs, {class: fill}, [glowing classes]].
# Only a node's box takes the gradient: its label and icon keep their own colours.
_PAINT = """([text, root, defs, classes, glows]) => {
  const svg = new DOMParser().parseFromString(text, 'image/svg+xml').documentElement;
  const held = new DOMParser().parseFromString(
    '<svg xmlns="http://www.w3.org/2000/svg">' + defs + '</svg>', 'image/svg+xml').documentElement;
  for (const child of [...held.childNodes].reverse()) svg.insertBefore(document.importNode(child, true), svg.firstChild);
  for (const [name, fill] of Object.entries(classes)) {
    for (const node of svg.querySelectorAll('g.node.' + CSS.escape(name))) {
      for (const box of node.querySelectorAll(':scope > .label-container, :scope > .label-container *')) {
        box.style.setProperty('fill', `url(#${root}-fill-${fill})`, 'important');
      }
      if (glows.includes(name)) node.setAttribute('filter', `url(#${root}-glow)`);
    }
  }
  return new XMLSerializer().serializeToString(svg);
}"""


# Runs in the page with [svg text, root id, 'css' or 'hook', dot colours].
# Mermaid names an arrow `L_<from>_<to>_<n>` and a name may hold `_`, so ids split against node names.
_MOTION = """([text, root, mode, colours]) => {
  const svg = new DOMParser().parseFromString(text, 'image/svg+xml').documentElement;
  const nodeId = root + '-flowchart-';
  const names = [...svg.querySelectorAll('g.node')].map(n => n.id)
    .filter(id => id.startsWith(nodeId)).map(id => id.slice(nodeId.length).replace(/-\\d+$/, ''));
  const ends = id => {
    for (const from of [...names].sort((a, b) => b.length - a.length)) {
      if (!id.startsWith(from + '_')) continue;
      const rest = id.slice(from.length + 1);
      const to = names.find(n => rest.startsWith(n + '_') && /^\\d+$/.test(rest.slice(n.length + 1)));
      if (to !== undefined) return [from, to];
    }
    return null;
  };
  const arrows = [...svg.querySelectorAll('path.flowchart-link')].map(path => {
    const id = (path.getAttribute('data-id') || path.id).replace(root + '-', '');
    return {path, ends: id.startsWith('L_') ? ends(id.slice(2)) : null};
  });
  // An arrow's step is its source's depth, back arrows left out.
  const next = new Map(names.map(n => [n, []]));
  for (const {ends: e} of arrows) if (e) next.get(e[0]).push(e[1]);
  const into = new Set(arrows.filter(a => a.ends).map(a => a.ends[1]));
  const state = new Map(), back = new Set();
  const visit = n => {
    state.set(n, 1);
    for (const m of next.get(n)) {
      if (state.get(m) === 1) back.add(n + '>' + m);
      else if (!state.has(m)) visit(m);
    }
    state.set(n, 2);
  };
  for (const n of [...names.filter(n => !into.has(n)), ...names]) if (!state.has(n)) visit(n);
  const depth = new Map(names.map(n => [n, 0]));
  for (let round = 0; round < names.length; round++) {
    for (const {ends: e} of arrows) {
      if (e && !back.has(e[0] + '>' + e[1])) depth.set(e[1], Math.max(depth.get(e[1]), depth.get(e[0]) + 1));
    }
  }
  for (const {path, ends: e} of arrows) {
    const step = e ? depth.get(e[0]) : 0, colour = colours[step % colours.length];
    if (mode === 'hook') {
      path.classList.add('flow');
      path.style.setProperty('--step', step);
      path.setAttribute('data-colour', colour);
      continue;
    }
    const dot = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    dot.setAttribute('d', path.getAttribute('d'));
    dot.setAttribute('pathLength', '100');
    dot.setAttribute('class', root + '-dot');
    dot.setAttribute('style', `stroke:${colour};--step:${step}`);
    path.after(dot);
  }
  return new XMLSerializer().serializeToString(svg);
}"""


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


def svg_id(name: str, theme: str, prefix: str = "d-") -> str:
    """Return the SVG id a diagram renders under: from its name, so a render repeats whatever else is in the batch."""
    return prefix + re.sub(r"[^A-Za-z0-9_-]", "-", f"{name}-{theme}")


def _responsive(svg: str) -> str:
    """Return the SVG scaling to its container's width, never past its drawn width, its viewBox kept."""
    opened = _ROOT.search(svg)
    if not opened:
        return svg
    tag = opened[0]
    width = dict(_SIZE.findall(tag)).get("width", "")
    tag = _SIZE.sub("", tag)
    tag = re.sub(r"^<svg\b", '<svg width="100%"', tag)
    if width:
        if ' style="' in tag:
            tag = tag.replace(' style="', f' style="max-width: {width}px; ', 1)
        else:
            tag = tag[:-1] + f' style="max-width: {width}px;">'
    return svg[: opened.start()] + tag + svg[opened.end() :]


class Session:
    """One browser page with the pinned Mermaid and every built icon pack, which render and lint both draw in.

    Attributes:
        page: The playwright page, offline.
        browser: The browser it runs in, as `browser.launch` names it.
    """

    def __init__(
        self,
        page: Any,
        browser_name: str,
        settings: Any,
        where: Destination | None = None,
        chart_font: font.Font | None = None,
    ) -> None:
        """Hold a page `session` set up, the render config it draws with, and the destination it draws for.

        `chart_font` is the font the page lays text out in, when the destination embeds it.
        """
        self.page = page
        self.browser = browser_name
        self._options: Mapping[str, Any] = settings.get("render")
        self._packs = config.pack_files(settings)
        self._prefix = where.id_prefix if where else "d-"
        self._inline = where.inline if where else None
        self._motion = where.motion if where else "none"
        self._font = chart_font

    def root(self, name: str, theme: str) -> str:
        """Return the SVG id this session draws a diagram under in a theme."""
        return svg_id(name, theme, self._prefix)

    def published(self, svg: str, root: str) -> str:
        """Return a drawn SVG as the destination takes it inline: responsive, its font embedded."""
        if not self._inline:
            return svg
        if self._inline.responsive:
            svg = _responsive(svg)
        if self._font:
            svg = font.inlined(svg, self._font, f"{root}-font")
        return svg

    def draw(
        self,
        name: str,
        source: str,
        theme: str,
        look: Mapping[str, Any],
        extra: Mapping[str, Any] | None = None,
        paint: Paint | None = None,
    ) -> str:
        """Return one diagram's SVG in a theme, as merrow publishes it.

        `look` is the theme's `render.themes` entry. `extra` is Mermaid config
        over `render.mermaid_config`, such as a renderer's own layout. `paint`
        fills the profile's painted classes with gradients and a glow.

        Raises:
            RenderError: Mermaid failed on the diagram.
        """
        # Imported here so the steps that need no page run without playwright.
        from playwright.sync_api import Error

        suffix = str(look.get("icon_suffix", ""))
        text = post.themed(source, suffix, self._packs)
        mermaid = {**self._options["mermaid_config"], **(extra or {})}
        mermaid["theme"] = look["mermaid"]
        shown_id = self.root(name, theme)
        kept = not self._inline or self._inline.background
        background = look["background"] if kept else None
        try:
            svg = self.page.evaluate(_RENDER, [text, shown_id, mermaid, background])
        except Error as failure:
            raise RenderError(f"{name} ({theme}): {failure.message}") from failure
        if groups := post.marks(source):
            svg = post.group_icons(self.page, svg, groups, self._packs, suffix)
        if logos := post.marks(source, NODE_LOGO):
            if not (paint and paint.logo_size):
                raise RenderError(
                    f"{name} ({theme}): a node has a logo, and the profile's "
                    "paint sets no logo.size"
                )
            svg = post.node_logos(
                self.page,
                svg,
                logos,
                self._packs,
                suffix,
                paint.logo_size,
                paint.logo_place,
            )
        if paint and paint.classes:
            classes, glows = dict(paint.classes), sorted(paint.glows)
            defs = paint.defs(shown_id)
            svg = self.page.evaluate(_PAINT, [svg, shown_id, defs, classes, glows])
        if paint and paint.dots and self._motion != "none":
            colours = list(paint.dots.colours)
            svg = self.page.evaluate(_MOTION, [svg, shown_id, self._motion, colours])
            if self._motion == "css":
                style = f"<style>{paint.dots.css(shown_id)}</style>"
                svg = _ROOT.sub(lambda opened: opened[0] + style, svg, count=1)
        return _trimmed(_scoped_ids(_stable_ids(svg, shown_id), shown_id))


class Shots:
    """Offline pages that screenshot an SVG to PNG, one a scale, with motion reduced so no dot shows."""

    def __init__(self, browser_handle: Any) -> None:
        """Hold the browser the screenshot pages open in."""
        self._browser = browser_handle
        self._pages: dict[float, Any] = {}

    def png(
        self,
        svg: str,
        target: Path,
        canvas: str,
        scale: float,
        frame: Sequence[int] | None = None,
        drawn: tuple[float, float] | None = None,
    ) -> None:
        """Write an SVG as a PNG at `scale` on `canvas`, fitted to a `frame` of width and height in px when given.

        `drawn` is the SVG's width and height, which a `frame` needs.
        """
        if scale not in self._pages:
            shot = self._browser.new_page(device_scale_factor=scale)
            shot.route("**/*", lambda route: route.abort())
            shot.emulate_media(reduced_motion="reduce")
            self._pages[scale] = shot
        shot = self._pages[scale]
        if frame and drawn:
            width, height = drawn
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


def png_names(stem: str, scales: Sequence[float]) -> list[tuple[float, str]]:
    """Return each scale and its PNG's file name: `<stem>.png` for one scale, `<stem>@<n>x.png` for several."""
    if len(scales) == 1:
        return [(float(scales[0]), f"{stem}.png")]
    return [(float(each), f"{stem}@{each:g}x.png") for each in scales]


# Where Mermaid hands ELK a box's size.
_ELK_BOX = re.compile(
    r"(\w)(\.width=(\w)\.width\?\?0,\1\.height=\3\.height\?\?0,\3\.spreadPorts)"
)


def centred(bundled: str) -> str:
    """Return the Mermaid bundle with each box centred in its ELK layer.

    ELK's default places a box by the share of its arrows on each side, so boxes
    of different widths share no centre line. Mermaid has no key for the option.
    """
    return _ELK_BOX.sub(r'\1.layoutOptions={"elk.alignment":"CENTER"},\1\2', bundled)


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
    settings: Any,
    column: int = 0,
    script: Path | None = None,
    where: Destination | None = None,
) -> Generator[Session]:
    """Yield a drawing session, closing its browser however the block ends.

    `column` is the page width a laid-out diagram is measured in, 0 for any.
    `script` is a Mermaid bundle in place of the pinned one. `where` is the
    destination it draws for: a destination that embeds the font has the page
    lay text out in it, so the embedded glyphs fit the boxes drawn round them.
    """
    inline = where.inline if where else None
    chart_font = font.font(settings) if inline and inline.font else None
    head = f"<style>{chart_font.face()}</style>" if chart_font else ""
    mermaid = (script or bundle.path(settings)).read_text(encoding="utf-8")
    with page(settings, [], column, head) as (opened, name):
        opened.add_script_tag(content=centred(mermaid))
        if chart_font:
            opened.evaluate("f => document.fonts.load(`16px ${f}`)", chart_font.family)
        packs = config.pack_files(settings)
        opened.evaluate(
            _PACKS, [pack.data for pack in iconpack.read_all(packs.values())]
        )
        yield Session(opened, name, settings, where, chart_font)


def render(
    items: list[Diagram],
    out_dir: Path,
    settings: Any,
    themes: Sequence[str] | None = None,
    where: Destination | None = None,
) -> list[dict[str, Any]]:
    """Render each diagram once per theme into `out_dir` and return what was written.

    `themes` limits it to those themes. `where` is the destination, whose
    themes replace `render.themes`, and whose `png` adds a PNG of each SVG at
    each of its `png_scales`. Each entry names the browser it was drawn in.

    Raises:
        RenderError: Mermaid failed on a diagram.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    pages = where.themes if where else settings.get("render")["themes"]
    scales = where.png_scales if where and where.png else ()
    with session(settings, where=where) as drawing:
        shots = Shots(drawing.page.context.browser)
        for item in items:
            for theme, look in pages.items():
                if themes is not None and theme not in themes:
                    continue
                text = item.themed.get(theme, item.source)
                paint = item.paints.get(theme)
                drawn = drawing.draw(item.name, text, theme, look, None, paint)
                svg = drawing.published(drawn, drawing.root(item.name, theme))
                target = out_dir / f"{item.name}-{theme}.svg"
                target.write_text(svg, encoding="utf-8", newline="\n")
                entry: dict[str, Any] = {
                    "diagram": item.name,
                    "theme": theme,
                    "svg": str(target),
                    "browser": drawing.browser,
                }
                pngs = []
                for scale, file_name in png_names(f"{item.name}-{theme}", scales):
                    shots.png(drawn, out_dir / file_name, look["background"], scale)
                    pngs.append(str(out_dir / file_name))
                if pngs:
                    entry["png"] = pngs
                written.append(entry)
    return written
