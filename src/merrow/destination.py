"""Destinations: where a diagram is published, and the page it has there."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from merrow.profile import ProfileError, extended, fill

# The limits a destination sets. Node and subgraph counts are a profile's.
_LIMITS = ("column", "max_width", "max_height")
# What a renderer draws from a fence: every diagram, all but icon nodes, or nothing.
_MERMAID = ("all", "no-icons", "none")
# How a profile's dots move: in the SVG's own CSS, by the page's script, or not at all.
_MOTION = ("css", "hook", "none")
# An id prefix starts a valid CSS identifier, so `#<root>` selectors hold.
_PREFIX = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_INLINE = {
    "font": ("embed", "none"),
    "background": ("theme", "transparent"),
    "responsive": (True, False),
}


@dataclass(frozen=True, slots=True)
class Inline:
    """How an SVG is written for a page that puts it inline, in its own markup.

    Attributes:
        font: Whether the SVG embeds the glyphs it draws, under a family of its own.
        background: Whether the SVG keeps its theme's background.
        responsive: Whether the SVG scales to its container, up to its drawn width.
        max_bytes: The most bytes one SVG may take, 0 for no limit.
    """

    font: bool = False
    background: bool = True
    responsive: bool = False
    max_bytes: int = 0


@dataclass(frozen=True, slots=True)
class Destination:
    """Where a diagram is published.

    Attributes:
        name: The destination's key under `destinations`.
        limits: Rendered `column`, `max_width` and `max_height`, in px. A
            diagram wider than `column` is shown scaled to it.
        themes: The themes it renders to SVG, in order, each `render.themes`
            entry with the destination's changes on top.
        mermaid: What its renderer draws from a fence: `all`, `no-icons` or `none`.
        link: An image's link, `{diagram.name}` and `{theme.name}` left to fill.
        fence_config: The Mermaid config its renderer draws a fence with, over
            `render.mermaid_config`, so lint lays a fence out as readers see it.
        chart: How a chart is drawn here: `scale`, `png`, `png_scales`,
            `frame` and `max_rows`.
        id_prefix: What each diagram's SVG id starts with.
        inline: How an SVG is written for a page that puts it inline, None
            for a page that links it as a file.
        motion: How a profile's dots move here: `css` in the SVG, `hook`
            marks each arrow for the page's own script, or `none`.
        png: Whether a diagram gets a PNG beside each SVG.
        png_scales: The scale of each PNG, 2 for twice the SVG's size.
        direction: `LR` or `TB`, over a diagram file's own, such as a narrow
            column that draws every diagram down the page. None keeps the file's.
    """

    name: str
    limits: Mapping[str, int]
    themes: Mapping[str, Mapping[str, Any]]
    mermaid: str
    link: str
    fence_config: Mapping[str, Any] = field(default_factory=dict)
    chart: Mapping[str, Any] = field(default_factory=dict)
    id_prefix: str = "d-"
    inline: Inline | None = None
    motion: str = "none"
    png: bool = False
    png_scales: tuple[float, ...] = (2.0,)
    direction: str | None = None

    def images(self, icons: bool) -> bool:
        """Return whether a diagram is published here as images, not a fence.

        `icons` is whether the diagram has an icon node.
        """
        return self.mermaid == "none" or (icons and self.mermaid == "no-icons")

    def page_block(self, name: str, source: str, icons: bool) -> str:
        """Return the Markdown that puts a diagram on a page here.

        It is the fence, or one image a theme with the title and `accDescr` as
        alt text, then a caption with its number and parent left to write.

        Raises:
            ProfileError: The diagram goes in as images and the destination
                has no `images.link`.
        """
        said = {
            key: line.split(":", 1)[1].strip()
            for line in source.splitlines()
            for key in ("accTitle", "accDescr")
            if line.strip().startswith(f"{key}:")
        }
        title = said.get("accTitle", "")
        if not self.images(icons):
            shown = [f"```mermaid\n{source.rstrip()}\n```"]
        elif not self.link:
            raise ProfileError(f"destination {self.name} has no images.link")
        else:
            alt = f"{title}. {said.get('accDescr', '')}".strip()
            shown = [
                f"![{alt}]({fill(self.link, {'diagram.name': name, 'theme.name': theme})})"
                for theme in self.themes
            ]
        return "\n".join([*shown, "", f"*Figure N. {title}.* Up: <parent>.", ""])


def load(settings: Any, name: str | None = None) -> Destination:
    """Return the named destination, else the configured one.

    A destination that `extends` another overrides that one's entries, a
    mapping entry key by key.

    Raises:
        ProfileError: The destination, or one it extends, isn't defined, it
            lacks a page limit or `mermaid`, a limit isn't a positive whole
            number, it sets a limit that is a profile's, or it renders no theme
            or one `render.themes` doesn't define.
    """
    name = name or str(settings.get("destination"))
    entry = extended(settings.get("destinations") or {}, name, "destination")
    limits = entry.get("limits") or {}
    for key in limits:
        if key not in _LIMITS:
            raise ProfileError(
                f"destination {name} sets limits.{key}: a destination's limits are "
                f"{', '.join(_LIMITS)}, and node and subgraph counts go in a profile"
            )
    for key in _LIMITS:
        if key not in limits:
            raise ProfileError(f"destination {name} has no limits.{key}")
        if not str(limits[key]).isdigit() or int(limits[key]) < 1:
            raise ProfileError(
                f"destination {name} has limits.{key} {limits[key]!r}: "
                "a whole number of px, 1 or more"
            )
    mermaid = str(entry.get("mermaid") or "")
    if mermaid not in _MERMAID:
        raise ProfileError(
            f"destination {name} has mermaid {mermaid or 'unset'}: "
            f"one of {', '.join(_MERMAID)}"
        )
    pages = settings.get("render")["themes"]
    changed = entry.get("themes") or {}
    images = entry.get("images") or {}
    themes = {}
    listed = images.get("themes")
    if listed is not None and not listed:
        raise ProfileError(
            f"destination {name} renders no theme: images.themes is empty"
        )
    for theme in listed or pages:
        if theme not in pages:
            raise ProfileError(
                f"destination {name} renders theme {theme}, which render.themes "
                "doesn't define"
            )
        themes[str(theme)] = {**pages[theme], **(changed.get(theme) or {})}
    prefix = str(entry.get("id_prefix", "d-"))
    if not _PREFIX.fullmatch(prefix):
        raise ProfileError(
            f"destination {name} has id_prefix {prefix!r}: a letter, then "
            "letters, digits, '_' or '-'"
        )
    motion = str(entry.get("motion", "none"))
    if motion not in _MOTION:
        raise ProfileError(
            f"destination {name} has motion {motion}: one of {', '.join(_MOTION)}"
        )
    png = entry.get("png", False)
    scales = entry.get("png_scales", [2])
    if not isinstance(png, bool):
        raise ProfileError(f"destination {name} has png {png!r}: true or false")
    if not (
        isinstance(scales, list)
        and scales
        and all(
            isinstance(each, int | float) and not isinstance(each, bool) and each > 0
            for each in scales
        )
    ):
        raise ProfileError(
            f"destination {name} has png_scales {scales!r}: a list of numbers above 0"
        )
    direction = entry.get("direction")
    if direction not in (None, "LR", "TB"):
        raise ProfileError(f"destination {name} has direction {direction!r}: LR or TB")
    return Destination(
        name,
        {key: int(limits[key]) for key in _LIMITS},
        themes,
        mermaid,
        str(images.get("link") or ""),
        dict(entry.get("fence_config") or {}),
        dict(entry.get("chart") or {}),
        prefix,
        _inline(name, entry.get("inline")),
        motion,
        png,
        tuple(float(each) for each in scales),
        direction,
    )


def _inline(name: str, given: Any) -> Inline | None:
    """Return a destination's `inline` entry, None where it has none.

    Raises:
        ProfileError: The entry isn't a mapping, has a key or value it doesn't
            take, or `max_bytes` isn't a whole number.
    """
    if given is None:
        return None
    if not isinstance(given, Mapping):
        raise ProfileError(f"destination {name} has inline {given!r}: a mapping")
    for key, value in given.items():
        if key == "max_bytes":
            if not str(value).isdigit():
                raise ProfileError(
                    f"destination {name} has inline.max_bytes {value!r}: "
                    "a whole number of bytes, 0 for no limit"
                )
        elif key not in _INLINE:
            raise ProfileError(
                f"destination {name} sets inline.{key}: inline takes "
                f"{', '.join([*_INLINE, 'max_bytes'])}"
            )
        elif value not in _INLINE[key]:
            raise ProfileError(
                f"destination {name} has inline.{key} {value!r}: one of "
                f"{', '.join(str(each).lower() for each in _INLINE[key])}"
            )
    return Inline(
        font=given.get("font") == "embed",
        background=given.get("background", "theme") == "theme",
        responsive=bool(given.get("responsive", False)),
        max_bytes=int(given.get("max_bytes", 0)),
    )
