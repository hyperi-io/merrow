"""PowerPoint slides to Graphs, one per slide.

A box with text is a node. A connector glued at both ends (`a:stCxn` and
`a:endCxn`) is an edge, exact whatever the layout. A box whose bounds hold other
boxes is a group, the way a frame on a slide holds its parts. Group shapes nest
their children in their own coordinates, so every box is mapped to slide units.
"""

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Mapping

from merrow.convert import opc
from merrow.graph import Box, Edge, Graph, Group, Node, nest_by_bounds
from merrow.read import Drawing, options, skipper

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
NS = {"a": A, "p": P}

# A group's child coordinates: (child offset x, y, slide offset x, y, scale x, y).
type Frame = tuple[float, float, float, float, float, float]
_IDENTITY: Frame = (0.0, 0.0, 0.0, 0.0, 1.0, 1.0)


def _text(shape: ET.Element) -> list[str]:
    lines = []
    for paragraph in shape.iter(f"{{{A}}}p"):
        line = "".join(t.text or "" for t in paragraph.iter(f"{{{A}}}t")).strip()
        if line:
            lines.append(re.sub(r"\s+", " ", line))
    return lines


def _box(xfrm: ET.Element | None, frame: Frame) -> Box | None:
    if xfrm is None:
        return None
    off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return None
    cx, cy, ox, oy, sx, sy = frame
    x = ox + (float(off.get("x", 0)) - cx) * sx
    y = oy + (float(off.get("y", 0)) - cy) * sy
    return (x, y, x + float(ext.get("cx", 0)) * sx, y + float(ext.get("cy", 0)) * sy)


def _child_frame(group: ET.Element, frame: Frame) -> Frame:
    xfrm = group.find("p:grpSpPr/a:xfrm", NS)
    box = _box(xfrm, frame)
    if xfrm is None or box is None:
        return frame
    ch_off, ch_ext = xfrm.find("a:chOff", NS), xfrm.find("a:chExt", NS)
    if ch_off is None or ch_ext is None:
        return frame
    width, height = float(ch_ext.get("cx", 0)) or 1.0, float(ch_ext.get("cy", 0)) or 1.0
    return (
        float(ch_off.get("x", 0)),
        float(ch_off.get("y", 0)),
        box[0],
        box[1],
        (box[2] - box[0]) / width,
        (box[3] - box[1]) / height,
    )


def _walk(tree: ET.Element, frame: Frame, shapes: list, connectors: list) -> None:
    """Collect every shape and connector under `tree`, boxes in slide units."""
    for child in tree:
        tag = child.tag.split("}")[-1]
        if tag == "grpSp":
            _walk(child, _child_frame(child, frame), shapes, connectors)
        elif tag == "sp":
            info = child.find("p:nvSpPr/p:cNvPr", NS)
            box = _box(child.find("p:spPr/a:xfrm", NS), frame)
            if info is not None and box is not None:
                shapes.append((info.get("id", ""), child, box))
        elif tag == "cxnSp":
            connectors.append(child)


def read_slide(number: int, slide: ET.Element, rules: Mapping[str, object]) -> Drawing:
    """Return one slide's Graph. `rules` holds the `readers.pptx` config."""
    result = Drawing(str(number), Graph())
    tree = slide.find("p:cSld/p:spTree", NS)
    if tree is None:
        return result
    shapes: list[tuple[str, ET.Element, Box]] = []
    connectors: list[ET.Element] = []
    _walk(tree, _IDENTITY, shapes, connectors)
    optional_dash = options(rules, "optional_dash")
    placeholder = skipper(rules.get("skip_labels"))

    labelled = {}
    for shape_id, shape, box in shapes:
        is_placeholder = shape.find("p:nvSpPr/p:nvPr/p:ph", NS) is not None
        lines = [
            ln for ln in _text(shape) if not (placeholder and placeholder.fullmatch(ln))
        ]
        if is_placeholder or not lines:
            result.dropped.append(
                f"{shape_id}: {'slide placeholder' if is_placeholder else 'no text'}"
            )
            continue
        labelled[shape_id] = (lines, box)

    boxes = {shape_id: box for shape_id, (_, box) in labelled.items()}
    enclosing = nest_by_bounds(boxes, set(boxes))
    groups = set(enclosing.values())
    for shape_id, (lines, _) in labelled.items():
        if shape_id in groups:
            result.graph.groups.append(
                Group(shape_id, lines[0], enclosing.get(shape_id))
            )
        else:
            subtitle = " ".join(lines[1:]) or None
            result.graph.nodes.append(
                Node(shape_id, lines[0], subtitle, group=enclosing.get(shape_id))
            )

    for connector in connectors:
        start = connector.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn", NS)
        end = connector.find("p:nvCxnSpPr/p:cNvCxnSpPr/a:endCxn", NS)
        info = connector.find("p:nvCxnSpPr/p:cNvPr", NS)
        name = info.get("id", "?") if info is not None else "?"
        if start is None or end is None:
            result.dropped.append(f"{name}: connector not glued at both ends")
            continue
        source, target = start.get("id", ""), end.get("id", "")
        if source not in labelled or target not in labelled:
            result.dropped.append(f"{name}: connector glued to an unlabelled shape")
            continue
        dash = connector.find("p:spPr/a:ln/a:prstDash", NS)
        is_optional = dash is not None and dash.get("val") in optional_dash
        # DrawingML draws `headEnd` at the line's start and `tailEnd` at its end.
        head, tail = (
            _arrowhead(connector.find(f"p:spPr/a:ln/a:{end}", NS))
            for end in ("headEnd", "tailEnd")
        )
        if head and not tail:
            source, target = target, source
        directed = head or tail
        result.graph.edges.append(Edge(source, target, None, is_optional, directed))
    return result


def _arrowhead(end: ET.Element | None) -> bool:
    """Return whether a line end draws an arrowhead: a `type` other than `none`."""
    return end is not None and end.get("type", "none") != "none"


def _slide_parts(deck: zipfile.ZipFile, part_bytes: int) -> list[str]:
    """Return the slide parts in deck order: the order `ppt/presentation.xml` lists them.

    A deck whose presentation lists none falls back to the slide file numbers.

    Raises:
        ValueError: The presentation lists a slide whose part isn't in the package.
    """
    names = {n for n in deck.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)}
    by_number = sorted(names, key=lambda n: int(re.sub(r"\D", "", n)))
    if "ppt/presentation.xml" not in deck.namelist():
        return by_number
    rels = opc.relationships(deck, "ppt/presentation.xml", part_bytes)
    listed = opc.xml(deck, "ppt/presentation.xml", part_bytes).iter(f"{{{P}}}sldId")
    ordered = [rels.get(slide.get(R_ID, ""), "") for slide in listed]
    missing = [part or "(no relationship)" for part in ordered if part not in names]
    if missing:
        raise ValueError(f"the deck lists slides it doesn't hold: {', '.join(missing)}")
    return ordered or by_number


def slides(data: bytes, rules: Mapping[str, object]) -> list[Drawing]:
    """Return every slide in a deck as a Graph, in deck order.

    Raises:
        ValueError: The bytes are not a PPTX package, a slide is not XML, or a part is
            over `part_bytes`.
    """
    part_bytes = int(str(rules["part_bytes"]))
    with (
        opc.bad_package("PPTX"),
        zipfile.ZipFile(io.BytesIO(data)) as deck,
    ):
        return [
            read_slide(i, opc.xml(deck, n, part_bytes), rules)
            for i, n in enumerate(_slide_parts(deck, part_bytes), 1)
        ]
