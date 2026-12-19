"""After render: put each group's icon flush in its top-left corner, title beside it, and each node's logo beside its label.

A writer marks which group takes which icon with `%% merrow:group-icon <id>
<prefix:name>` lines, and which node takes which logo with `%% merrow:node-logo
<id> <prefix:name>`. The rendered SVG is changed in a browser page, because
the label size is known only once laid out, and written back as XML.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from merrow import MerrowError, iconpack
from merrow.sanitise import safe_body
from merrow.write import GROUP_ICON

# Runs in the page with [svg text, {group id: icon}]. Each icon draws at its own artwork size.
# Each body comes allowlisted from `safe_body`, and is parsed as XML in its own document,
# where nothing in it runs, before it joins the page.
_PLACE = """([text, groups]) => {
  const svg = new DOMParser().parseFromString(text, 'image/svg+xml').documentElement;
  document.body.appendChild(svg);
  const keys = Object.keys(groups);
  const inert = body => new DOMParser().parseFromString(
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">' + body + '</svg>',
    'image/svg+xml').documentElement;
  for (const cluster of svg.querySelectorAll('g.cluster')) {
    const id = keys.find(k => cluster.id === k) || keys.find(k => cluster.id.endsWith('-' + k));
    const rect = cluster.querySelector('rect');
    if (!id || !rect) continue;
    const icon = groups[id];
    const x = +rect.getAttribute('x'), y = +rect.getAttribute('y');
    const box = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    box.setAttribute('x', x); box.setAttribute('y', y);
    box.setAttribute('width', icon.width); box.setAttribute('height', icon.height);
    box.setAttribute('viewBox', `${icon.left} ${icon.top} ${icon.width} ${icon.height}`);
    for (const child of [...inert(icon.body).childNodes]) box.appendChild(document.importNode(child, true));
    cluster.parentNode.insertBefore(box, cluster.nextSibling);
    const label = cluster.querySelector('.cluster-label');
    if (label) {
      const bb = label.getBBox();
      label.setAttribute('transform', `translate(${x + icon.width + 8}, ${y + (icon.height - bb.height) / 2})`);
    }
  }
  const out = new XMLSerializer().serializeToString(svg);
  svg.remove();
  return out;
}"""


# Runs in the page with [svg text, {node id: logo}, size, 'left' or 'above']. The
# profile's `logo` class pads each label on that side, where the logo goes.
_LOGOS = """([text, nodes, size, place]) => {
  const svg = new DOMParser().parseFromString(text, 'image/svg+xml').documentElement;
  document.body.appendChild(svg);
  const inert = body => new DOMParser().parseFromString(
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">' + body + '</svg>',
    'image/svg+xml').documentElement;
  const prefix = svg.id + '-flowchart-';
  for (const node of svg.querySelectorAll('g.node')) {
    const name = node.id.startsWith(prefix) ? node.id.slice(prefix.length).replace(/-\\d+$/, '') : '';
    const label = node.querySelector(':scope > g.label');
    if (!(name in nodes) || !label) continue;
    const logo = nodes[name], bb = label.getBBox();
    const box = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const above = place === 'above';
    box.setAttribute('x', above ? bb.x + (bb.width - size) / 2 : bb.x);
    box.setAttribute('y', above ? bb.y : bb.y + (bb.height - size) / 2);
    box.setAttribute('width', size); box.setAttribute('height', size);
    box.setAttribute('viewBox', `${logo.left} ${logo.top} ${logo.width} ${logo.height}`);
    for (const child of [...inert(logo.body).childNodes]) box.appendChild(document.importNode(child, true));
    label.appendChild(box);
  }
  const out = new XMLSerializer().serializeToString(svg);
  svg.remove();
  return out;
}"""


def marks(source: str, mark: str = GROUP_ICON) -> dict[str, str]:
    """Return each Mermaid id a `mark` line names, and its icon key."""
    line = re.compile(rf"^\s*{re.escape(mark)}\s+(\S+)\s+(\S+)\s*$", re.MULTILINE)
    return dict(line.findall(source))


def _icons(
    packs: Mapping[str, Path], keys: Sequence[str], suffix: str, what: str
) -> dict[str, dict[str, Any]]:
    """Return each icon's body and box by key, its `suffix` variant where one exists.

    `what` names the icon's use in an error, such as `group icon`.

    Raises:
        MerrowError: A key has no `prefix:` part, its pack isn't built, the
            pack lacks it, or its body isn't SVG.
    """
    found = {}
    for key in keys:
        prefix, colon, name = key.partition(":")
        if not colon:
            raise MerrowError(f"{what} {key!r} has no pack prefix, as in aws:s3")
        if prefix not in packs:
            raise MerrowError(
                f"{what} {key}: no {prefix} pack, run merrow pack build {prefix}"
            )
        pack = iconpack.read(packs[prefix])
        base = pack.resolve(name) if pack else None
        if pack is None or base is None:
            raise MerrowError(f"{what} {key}: the {prefix} pack has no {name}")
        variant = pack.resolve(f"{base}{suffix}") if suffix else None
        found[key] = pack.box(variant or base)
        try:
            found[key]["body"] = safe_body(str(found[key]["body"]))
        except ET.ParseError as error:
            raise MerrowError(f"{what} {key}: its body is not SVG: {error}") from error
    return found


def group_icons(
    page: Any,
    svg: str,
    groups: Mapping[str, str],
    packs: Mapping[str, Path],
    suffix: str,
) -> str:
    """Return a rendered SVG with each marked group's icon placed, laid out in `page`.

    `suffix` picks each icon's variant for the theme, where one exists.

    Raises:
        MerrowError: A marked icon, or its pack, isn't there.
    """
    icons = _icons(packs, sorted(set(groups.values())), suffix, "group icon")
    by_group = {gid: icons[key] for gid, key in groups.items()}
    return page.evaluate(_PLACE, [svg, by_group])


def node_logos(
    page: Any,
    svg: str,
    nodes: Mapping[str, str],
    packs: Mapping[str, Path],
    suffix: str,
    size: float,
    place: str = "left",
) -> str:
    """Return a rendered SVG with each marked node's logo `size` px square, `left` of its label or `above` it.

    `suffix` picks each logo's variant for the theme, where one exists.

    Raises:
        MerrowError: A marked logo, or its pack, isn't there.
    """
    logos = _icons(packs, sorted(set(nodes.values())), suffix, "node logo")
    by_node = {node: logos[key] for node, key in nodes.items()}
    return page.evaluate(_LOGOS, [svg, by_node, size, place])


_ICON_REF = re.compile(r'(icon:\s*")([a-z0-9-]+):([a-z0-9-]+)(")')


def themed(source: str, suffix: str, packs: Mapping[str, Path]) -> str:
    """Return the source with each node icon swapped for its `suffix` variant, where one exists."""
    if not suffix:
        return source
    read: dict[str, iconpack.IconPack | None] = {}

    def swap(match: re.Match[str]) -> str:
        prefix, name = match.group(2), match.group(3)
        if prefix not in read:
            path = packs.get(prefix)
            read[prefix] = iconpack.read(path) if path is not None else None
        pack = read[prefix]
        if pack is not None and pack.resolve(f"{name}{suffix}"):
            name = f"{name}{suffix}"
        return f"{match.group(1)}{prefix}:{name}{match.group(4)}"

    return _ICON_REF.sub(swap, source)
