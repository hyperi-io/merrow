"""Publisher SVG icon sets to an Iconify JSON pack for Mermaid's `registerIconPacks`.

Per icon: keep only allowlisted SVG shape, paint, gradient, clip, mask, filter and
text elements and attributes, so a pack body is safe to paste into a page. Simple CSS
class rules are inlined (a pack puts many icons on one page, so a shared `.st1`
would recolour its neighbours) and every id is prefixed so gradients and clip paths
can't collide. The artwork is never changed. Which file becomes which icon key is the source's
`names` rules, never code.
"""

import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from xml.sax.saxutils import quoteattr

from merrow import archive, naming, sanitise
from merrow.model import Built, Limits, Source, tally
from merrow.sanitise import SVG, XLINK

# What a root <svg> sets for every shape in it, kept on a wrapping <g>.
_INHERITED = {
    "fill",
    "fill-rule",
    "clip-rule",
    "stroke",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
    "opacity",
    "color",
}


@dataclass(slots=True)
class Report:
    """What one conversion did, for the CLI and for review."""

    icons: int = 0
    unmatched: int = 0
    skipped: int = 0
    duplicates: list[str] = field(default_factory=list)
    oversized: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    broken_aliases: list[str] = field(default_factory=list)
    titled: int = 0
    notes: dict[str, int] = field(default_factory=dict)


_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _css_rules(text: str) -> tuple[dict[str, dict[str, str]], bool]:
    """Return `.class` rules from a `<style>` body, and whether any selector was more complex."""
    rules: dict[str, dict[str, str]] = {}
    complex_selector = False
    for selectors, body in re.findall(r"([^{}]+)\{([^}]*)\}", _COMMENT.sub("", text)):
        pairs = [part.split(":", 1) for part in body.split(";") if ":" in part]
        declarations = {name.strip(): value.strip() for name, value in pairs}
        for selector in (s.strip() for s in selectors.split(",")):
            if re.fullmatch(r"\.[\w-]+", selector):
                rules.setdefault(selector[1:], {}).update(declarations)
            elif selector:
                complex_selector = True
    return rules, complex_selector


def clean(
    svg: bytes, key: str, fill: str | None = None
) -> tuple[dict[str, object], list[str]]:
    """Return one icon's Iconify entry and the notes worth reviewing.

    `fill` paints a monochrome set that sets none, such as `currentColor`, so
    the icon takes the theme's colour. A fill the artwork sets wins.

    Raises:
        xml.etree.ElementTree.ParseError: The file isn't well-formed XML.
        ValueError: The file's size is missing, zero or not a number.
    """
    notes = []
    root = ET.fromstring(svg)  # noqa: S314 -- expat refuses entity expansion attacks
    css: dict[str, dict[str, str]] = {}
    for style in root.iter(f"{{{SVG}}}style"):
        rules, complex_selector = _css_rules(style.text or "")
        css.update(rules)
        if complex_selector:
            notes.append("complex-css")

    unsafe = sanitise.sanitise(root, css)
    if unsafe:
        notes.append("script-dropped")

    ids = {element.get("id") for element in root.iter() if element.get("id")}

    def prefixed(found: re.Match[str]) -> str:
        target = found.group(1)
        return f"#{key}-{target}" if target in ids else f"#{target}"

    for element in root.iter():
        if element.get("id"):
            element.set("id", f"{key}-{element.get('id')}")
        for attribute, value in list(element.attrib.items()):
            is_href = attribute in ("href", f"{{{XLINK}}}href") and value.startswith(
                "#"
            )
            if "url(#" in value or is_href:
                element.set(attribute, re.sub(r"#([^)\s\"']+)", prefixed, value))

    view_box = root.get("viewBox")
    if view_box:
        left, top, width, height = (
            float(v) for v in view_box.replace(",", " ").split()
        )
    else:
        left = top = 0.0
        width, height = (
            float(re.sub(r"[^\d.]", "", root.get(side, "0")) or 0)
            for side in ("width", "height")
        )
        notes.append("no-viewBox")
    if not all(math.isfinite(v) for v in (left, top, width, height)):
        raise ValueError(f"bad size: viewBox {view_box!r} isn't four finite numbers")
    if width <= 0 or height <= 0:
        raise ValueError("no size: the file has no viewBox, width or height")

    body = "".join(ET.tostring(child, encoding="unicode") for child in root)
    body = re.sub(r"\s+xmlns(:\w+)?=\"[^\"]+\"", "", body)
    body = re.sub(r">\s+<", "><", body).strip()
    inherited = {k: v for k, v in root.attrib.items() if k in _INHERITED}
    if fill and "fill" not in inherited:
        inherited["fill"] = fill
    if inherited:
        shared = " ".join(f"{k}={quoteattr(v)}" for k, v in sorted(inherited.items()))
        body = f"<g {shared}>{body}</g>"
    icon: dict[str, object] = {"body": body, "width": width, "height": height}
    if left or top:
        icon["left"], icon["top"] = left, top
    return icon, notes


def _squared(icon: dict[str, object], size: float) -> dict[str, object]:
    """Return the icon centred on a `size` square, its artwork unchanged inside.

    Mermaid draws an icon in a square box, so a wide logo fills the box's width.
    """
    width, height = float(str(icon["width"])), float(str(icon["height"]))
    left, top = float(str(icon.get("left", 0))), float(str(icon.get("top", 0)))
    factor = size / max(width, height)
    dx = (size - width * factor) / 2 - left * factor
    dy = (size - height * factor) / 2 - top * factor
    move = f"translate({dx:.6g} {dy:.6g}) scale({factor:.6g})"
    body = f'<g transform="{move}">{icon["body"]}</g>'
    return {"body": body, "width": size, "height": size}


def pack(
    members: Iterable[archive.Member],
    prefix: str,
    rules: Sequence[naming.NameRule],
    aliases: Mapping[str, str] | None = None,
    titles: Mapping[str, str] | None = None,
    fill: str | None = None,
    info: Mapping[str, object] | None = None,
    to_svg: Callable[[bytes], tuple[bytes, list[str]]] | None = None,
    size: float | None = None,
) -> tuple[dict[str, object], Report]:
    """Return the Iconify pack for a download's files and what was dropped.

    `aliases` maps a short name to an icon key. One whose key isn't in the pack
    is left out and listed in the report, never written. A rule's `title` goes
    into the pack's `titles`, by key, and an entry in `titles` wins over it.
    `info` is Iconify's pack info, the licence and author with it. `to_svg`
    turns another format's file into SVG first, with its own notes. `size`
    puts every icon on a square that size, for logos drawn at any size.
    """
    icons: dict[str, object] = {}
    titles_found: dict[str, str] = {}
    report = Report()
    for member in members:
        key = naming.key_for(member.path, rules)
        if key is False:
            report.unmatched += 1
            continue
        if key is None or not isinstance(key, str):
            report.skipped += 1
            continue
        if key in icons:
            report.duplicates.append(member.path)
            continue
        if member.data is None:
            report.oversized.append(member.path)
            continue
        try:
            data, notes = to_svg(member.data) if to_svg else (member.data, [])
            icon, cleaned = clean(data, key, fill)
            icons[key] = _squared(icon, size) if size else icon
            notes = [*notes, *cleaned]
        except (ET.ParseError, ValueError, RecursionError) as error:
            report.failed.append(f"{member.path}: {error}")
            continue
        for note in notes:
            tally(report.notes, note)
        if title := (titles or {}).get(key) or naming.title_for(member.path, rules):
            titles_found[key] = title
    report.icons = len(icons)
    report.titled = len(titles_found)
    built: dict[str, object] = {
        "prefix": prefix,
        "icons": icons,
        "titles": titles_found,
    }
    if info:
        built["info"] = dict(info)
    resolved = {}
    for short, target in (aliases or {}).items():
        if target in icons:
            resolved[short] = {"parent": target}
        else:
            report.broken_aliases.append(f"{short} -> {target}")
    if resolved:
        built["aliases"] = resolved
    return built, report


def build(
    download: Path,
    source: Source,
    limits: Limits,
    to_svg: Callable[[bytes], tuple[bytes, list[str]]] | None = None,
) -> Built:
    """Build a source's Iconify pack, `<prefix>.json`, through `to_svg` for a non-SVG format.

    Raises:
        ValueError: The download is not a file, directory, zip or tarball.
    """
    files = re.compile(source.options["files"])
    members = archive.members(download, files, limits.member_bytes, limits.ignore)
    rules = naming.rules(source.options["names"])
    options = source.options
    built, report = pack(
        members,
        source.prefix,
        rules,
        options.get("aliases"),
        options.get("titles"),
        options.get("fill"),
        options.get("info"),
        to_svg,
        options.get("size"),
    )
    return Built(f"{source.prefix}.json", built, asdict(report))
