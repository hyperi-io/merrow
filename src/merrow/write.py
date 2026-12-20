"""Writers from a Graph to Mermaid. Every reader and pattern ends here.

`flowchart` writes structure only: subgraphs for groups, boxes, arrows and
labels. `diagram` adds a profile's frontmatter, label form and classes, so no
colour is named here.
"""

import re
from collections.abc import Callable, Mapping, Sequence

from merrow.compose import Layout, stacked, stages
from merrow.graph import Graph, Group, Node
from merrow.objects import L1Object, bind
from merrow.profile import Profile, fill

# Words Mermaid's flowchart grammar reserves, which can't be an id as written.
_RESERVED = {
    "end",
    "graph",
    "subgraph",
    "flowchart",
    "style",
    "class",
    "classdef",
    "click",
    "linkstyle",
    "direction",
}


def mermaid_id(raw: str, taken: dict[str, str]) -> str:
    """Return a Mermaid-safe id for `raw`, stable and unique across the diagram."""
    if raw in taken:
        return taken[raw]
    base = re.sub(r"[^A-Za-z0-9_]+", "_", raw).strip("_") or "n"
    if base[0].isdigit() or base.lower() in _RESERVED:
        base = f"n_{base}"
    candidate, n = base, 2
    used = set(taken.values())
    while candidate in used:
        candidate, n = f"{base}_{n}", n + 1
    taken[raw] = candidate
    return candidate


# Mermaid's entity codes for what would end a label or run as HTML in one. `#`
# goes first, so a `#` in the text never reads as the start of a code.
_ENTITIES = (("#", "#35;"), ('"', "#quot;"), ("<", "#lt;"), (">", "#gt;"))
# A pipe label takes no quotes, so what would end one goes in as a code too.
_PIPE_ENTITIES = (("|", "#124;"), ("(", "#40;"), (")", "#41;"))


def _one_line(text: str) -> str:
    """Return `text` on one line: a newline in a label or title would start a Mermaid statement."""
    return " ".join(text.split())


def _quoted(text: str) -> str:
    """Return label text safe inside a quoted label: one line, no quote, no HTML."""
    text = _one_line(text)
    for char, code in _ENTITIES:
        text = text.replace(char, code)
    return text


def _piped(text: str) -> str:
    """Return arrow label text safe between pipes, which take no quotes."""
    text = _quoted(text)
    for char, code in _PIPE_ENTITIES:
        text = text.replace(char, code)
    return text


def _label(node: Node) -> str:
    text = _quoted(node.label)
    if node.subtitle:
        text += "<br/>" + _quoted(node.subtitle)
    return f'["{text}"]'


# Mermaid's link for each (optional, directed) pair.
_ARROWS = {
    (False, True): "-->",
    (False, False): "---",
    (True, True): "-.->",
    (True, False): "-.-",
}


def flowchart(
    graph: Graph,
    direction: str,
    label: Callable[[Node], str] = _label,
    head: Sequence[str] = (),
    ids: dict[str, str] | None = None,
    inner: Mapping[str, str] | None = None,
    chains: Sequence[Sequence[str]] = (),
) -> str:
    """Return the graph as a Mermaid flowchart laid out in `direction` (LR, TB).

    `label` gives a node's shape and label, `head` the lines after the
    `flowchart` line, `ids` collects each graph id's Mermaid id, and `inner`
    sets the direction inside a group. Each of `chains` is joined with invisible
    `~~~` links, which holds a group's members in that order.

    Raises:
        ValueError: The graph has problems (dangling ids, shared ids, cycles).
    """
    problems = graph.problems()
    if problems:
        raise ValueError("; ".join(problems))
    ids = {} if ids is None else ids
    inner = {} if inner is None else inner
    children: dict[str | None, list[Group]] = {}
    for group in graph.groups:
        children.setdefault(group.parent, []).append(group)
    members: dict[str | None, list[Node]] = {}
    for node in graph.nodes:
        members.setdefault(node.group, []).append(node)

    lines = [f"flowchart {direction}", *(f"  {line}" for line in head)]

    def emit(group_id: str | None, indent: str) -> None:
        for node in members.get(group_id, []):
            lines.append(f"{indent}{mermaid_id(node.id, ids)}{label(node)}")
        for group in children.get(group_id, []):
            # Mermaid rejects an empty title, so an untitled group gets a space.
            title = _quoted(group.label) or " "
            lines.append(f'{indent}subgraph {mermaid_id(group.id, ids)}["{title}"]')
            if group.id in inner:
                lines.append(f"{indent}  direction {inner[group.id]}")
            emit(group.id, indent + "  ")
            lines.append(f"{indent}end")

    emit(None, "  ")
    for edge in graph.edges:
        source, target = mermaid_id(edge.source, ids), mermaid_id(edge.target, ids)
        arrow = _ARROWS[edge.optional, edge.directed]
        if edge.label:
            lines.append(f"  {source} {arrow}|{_piped(edge.label)}| {target}")
        else:
            lines.append(f"  {source} {arrow} {target}")
    for chain in chains:
        lines.append("  " + " ~~~ ".join(mermaid_id(node_id, ids) for node_id in chain))
    return "\n".join(lines) + "\n"


def _fan(inside: set[str], graph: Graph) -> bool:
    """Return whether every member of a group sends to one common node, or takes from one."""
    sent = [{e.target for e in graph.edges if e.source == n} for n in inside]
    taken = [{e.source for e in graph.edges if e.target == n} for n in inside]
    return bool(set.intersection(*sent) or set.intersection(*taken))


def rows(graph: Graph) -> dict[str, list[str]]:
    """Return each leaf group of 2 or more unlinked members, with its node ids.

    Mermaid stacks such a group's members down the page. Laid out left to right
    and chained in order, the group reads as a row of like things. A top-level
    group an arrow reaches or leaves whole is a step in the main flow, so its
    row would only lengthen the line: it stays a column. A fan, every member
    sending to one node or taking from one, stays a column too, which its
    arrows converge on.
    """
    parents = {group.parent for group in graph.groups}
    steps = {end for e in graph.edges for end in (e.source, e.target)} & {
        group.id for group in graph.groups if group.parent is None
    }
    members: dict[str, list[str]] = {}
    for node in graph.nodes:
        if node.group is not None and node.group not in parents:
            members.setdefault(node.group, []).append(node.id)
    found = {}
    for group_id, node_ids in members.items():
        if group_id in steps:
            continue
        inside = set(node_ids)
        linked = any(e.source in inside and e.target in inside for e in graph.edges)
        if len(node_ids) > 1 and not linked and not _fan(inside, graph):
            found[group_id] = node_ids
    return found


GROUP_ICON = "%% merrow:group-icon"
NODE_LOGO = "%% merrow:node-logo"
# The class a node with a logo joins, whose CSS pads its label for the logo.
LOGO_CLASS = "logo"


def misfits(profile: Profile, known: L1Object) -> list[str]:
    """Return why an object can't be drawn in the profile: its class or shape."""
    found = []
    if known.style and known.style not in profile.classes:
        found.append(
            f"{known.id} styles as {known.style!r}, not a {profile.name} class"
        )
    if known.shape is not None and known.shape not in profile.shapes:
        found.append(
            f"{known.id} has shape {known.shape!r}, not a {profile.name} shape"
        )
    return found


def profile_label(profile: Profile, node: Node, shape: str | None = None) -> str:
    """Return a node's shape and label in the profile's label form."""
    form = profile.node_label["subtitle" if node.subtitle else "plain"]
    opening, closing = profile.shapes[shape or profile.default_shape]
    fields = {"node.label": _quoted(node.label), "shape.open": opening}
    fields |= {"node.subtitle": _quoted(node.subtitle or ""), "shape.close": closing}
    return fill(form, fields)


def _unbuilt(profile: Profile, object_id: str, icon: str) -> str:
    """Return why the profile can't draw an object's icon, naming the packs it draws."""
    pack = icon.split(":")[0]
    drawn = sorted({key.split(":")[0] for key in profile.icon_sizes})
    if pack in drawn:
        return f"{object_id} icon {icon} is not in the built {pack} pack"
    packs = ", ".join(drawn) or "none built"
    return (
        f"{object_id} icon {icon} is in the {pack} pack, which the {profile.name}"
        f" profile doesn't draw from. It draws from: {packs}. Pick another object or"
        " profile, or run `merrow pack build` if the pack isn't built"
    )


def _icon_node(form: str, node: Node, icon: str, size: int) -> str:
    text = _quoted(node.label) + (
        f"<br/>{_quoted(node.subtitle)}" if node.subtitle else ""
    )
    return fill(form, {"node.icon": icon, "node.text": text, "node.size": str(size)})


def _group_style(profile: Profile, known: L1Object | None, problems: list[str]) -> str:
    """Return a group's boundary style: its object's group style, else the profile's."""
    name = known.group_style if known else None
    if known is None or not name or not profile.group_boundaries:
        return profile.boundary
    if name == profile.service_group and known.icon:
        name = f"{name}:{profile.icon_fills.get(known.icon, '')}"
    if name not in profile.group_boundaries:
        problems.append(
            f"{known.id} has group style {name!r}, not a {profile.name} one"
        )
    return profile.group_boundaries.get(name, profile.boundary)


def diagram(
    graph: Graph,
    profile: Profile,
    library: Mapping[str, L1Object],
    title: str,
    description: str,
    direction: str = "LR",
    accepts: Sequence[str] = (),
) -> str:
    """Return the graph as a flowchart in `profile`'s look, its objects bound.

    `title` is the `accTitle` (`L<n> <Level> -- <scope>`), `description` the
    `accDescr`. A chain past the profile's `max_ranks` is drawn as pattern B.
    Where the profile draws icons, a node whose object has one is drawn as it.
    `direction` TB draws it down the page, which lays pairs out as two rows.
    `accepts` are `%% merrow: accept` lines, written after the `accDescr`.

    Raises:
        ValueError: The graph has problems, names an unknown object, or an
            object's class, shape or group style isn't the profile's.
    """
    # The layout walks parents and edge ends, so a bad graph fails here, not inside it.
    broken = graph.problems()
    if broken:
        raise ValueError("; ".join(broken))
    bound, problems = bind(graph, library)
    styles: dict[str, list[str]] = {}
    labels: dict[str, str] = {}
    logos: dict[str, str] = {}
    for node in bound.nodes:
        known = library.get(node.object) if node.object else None
        if known is not None:
            wrong = misfits(profile, known)
            problems += wrong
            if wrong:
                continue
        if known is not None and known.icon and profile.icon_node:
            size = profile.icon_sizes.get(known.icon)
            if size is None:
                problems.append(_unbuilt(profile, known.id, known.icon))
                continue
            labels[node.id] = _icon_node(profile.icon_node, node, known.icon, size)
            continue
        style = (known.style if known else "") or profile.default_class
        styles.setdefault(style, []).append(node.id)
        # A profile with no logo class, so no room for one, draws the node without it.
        if known is not None and known.logo and LOGO_CLASS in profile.classes:
            logos[node.id] = known.logo
            styles.setdefault(LOGO_CLASS, []).append(node.id)
        labels[node.id] = profile_label(profile, node, known.shape if known else None)
    if direction == "TB":
        layout = Layout(bound, "TB")
    else:
        layout = stages(bound, profile.max_ranks, profile.stage_title)
        if layout.direction == "LR" and not layout.inner:
            layout = stacked(layout.graph, profile.stack_after) or layout
    group_objects = {
        g.id: library.get(g.object) if g.object else None for g in layout.graph.groups
    }
    group_styles = {
        group_id: _group_style(profile, known, problems)
        for group_id, known in group_objects.items()
    }
    if problems:
        raise ValueError("; ".join(problems))

    ids: dict[str, str] = {}
    head = [
        f"accTitle: {_one_line(title)}",
        f"accDescr: {_one_line(description)}",
        *accepts,
    ]
    candidates = rows(layout.graph) if profile.row_groups else {}
    found = {gid: row for gid, row in candidates.items() if gid not in layout.inner}
    body = flowchart(
        layout.graph,
        layout.direction,
        lambda node: labels[node.id],
        head,
        ids,
        {**layout.inner, **dict.fromkeys(found, "LR")},
        list(found.values()),
    )
    order = [line.split()[1] for line in profile.class_lines]
    tail = [
        f"class {','.join(mermaid_id(n, ids) for n in styles[name])} {name}"
        for name in sorted(styles, key=order.index)
    ]
    tail += profile.class_lines
    tail += [f"style {ids[gid]} {style}" for gid, style in group_styles.items()]
    if profile.group_icons:
        tail += [
            f"{GROUP_ICON} {ids[gid]} {known.icon}"
            for gid, known in group_objects.items()
            if known is not None and known.icon
        ]
    tail += [f"{NODE_LOGO} {mermaid_id(n, ids)} {key}" for n, key in logos.items()]
    return f"{profile.fronts['flowchart']}\n{body}" + "".join(
        f"  {line}\n" for line in tail
    )
