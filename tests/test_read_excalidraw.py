import json

import pytest

from merrow import write
from merrow.read import excalidraw

RULES = {
    "shapes": "rectangle,ellipse,diamond",
    "optional_stroke": "dashed,dotted",
    "skip_labels": [r"\d{1,2}"],
}


def box(eid, x, y, w, h, kind="rectangle", **extra):
    return {"id": eid, "type": kind, "x": x, "y": y, "width": w, "height": h, **extra}


def label(eid, container, text):
    return {
        "id": eid,
        "type": "text",
        "containerId": container,
        "originalText": text,
        "x": 0,
        "y": 0,
    }


def arrow(eid, start, end, style="solid", **heads):
    binding = lambda target: {"elementId": target} if target else None  # noqa: E731
    return {
        "id": eid,
        "type": "arrow",
        "startBinding": binding(start),
        "endBinding": binding(end),
        "strokeStyle": style,
        **heads,
    }


SCENE = {
    "elements": [
        {
            "id": "f1",
            "type": "frame",
            "name": "Production",
            "x": 0,
            "y": 0,
            "width": 900,
            "height": 600,
        },
        box("zone", 10, 10, 500, 400, frameId="f1"),
        label("t0", "zone", "Zone A"),
        box("api", 50, 50, 100, 50),
        label("t1", "api", "API\nREST"),
        box("db", 200, 50, 100, 50, kind="ellipse"),
        label("t2", "db", "Database"),
        box("mark", 300, 300, 10, 10),
        label("t3", "mark", "3"),
        box("gone", 700, 500, 50, 50, isDeleted=True),
        arrow("a1", "api", "db"),
        arrow("a2", "api", "zone", style="dashed"),
        arrow("a3", "api", None),
    ]
}


def test_a_scene_reads_into_a_graph():
    scene = excalidraw.read(json.dumps(SCENE).encode(), RULES)
    graph = scene.graph
    nodes = {n.id: n for n in graph.nodes}
    groups = {g.id: g for g in graph.groups}
    assert set(nodes) == {"api", "db"}
    assert nodes["api"].subtitle == "REST"
    assert nodes["api"].group == "zone"
    assert groups["zone"].parent == "f1"
    assert groups["f1"].label == "Production"
    edges = {(e.source, e.target): e for e in graph.edges}
    assert set(edges) == {("api", "db"), ("api", "zone")}
    assert edges[("api", "zone")].optional is True
    assert any("a3" in d for d in scene.dropped)
    assert any("mark" in d for d in scene.dropped), "a numbered marker is no label"
    assert graph.problems() == []
    assert "api -.-> zone" in write.flowchart(graph, "LR")


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"junk", "JSON is bad"),
        (b"", "JSON is bad"),
        (b"[]", "no `elements` list"),
        (b'{"elements": {}}', "no `elements` list"),
        (b"{}", "no `elements` list"),
        (b'{"elements": [1]}', "element 0 has no id"),
        (b'{"elements": [{"type": "frame"}]}', "element 0 has no id"),
        (
            json.dumps(
                {"elements": [box("a", "wide", 0, 9, 9), label("t", "a", "Hi")]}
            ).encode(),
            "x is not a number",
        ),
        (
            json.dumps(
                {
                    "elements": [
                        {**label("t", "a", "Hi"), "originalText": 7},
                        box("a", 0, 0, 9, 9),
                    ]
                }
            ).encode(),
            "wrong type",
        ),
    ],
    ids=[
        "junk",
        "empty",
        "list",
        "elements-dict",
        "no-elements",
        "not-object",
        "no-id",
        "bad-number",
        "label-not-text",
    ],
)
def test_malformed_scenes_are_a_value_error(data, message):
    with pytest.raises(ValueError, match=message):
        excalidraw.read(data, RULES)


def test_rule_lists_may_have_spaces_after_the_commas():
    scene = {
        "elements": [box("a", 0, 0, 10, 10, kind="ellipse"), label("t", "a", "Hi")]
    }
    read = excalidraw.read(
        json.dumps(scene).encode(), {**RULES, "shapes": "rectangle, ellipse"}
    )
    assert [n.label for n in read.graph.nodes] == ["Hi"]


@pytest.mark.parametrize(
    ("heads", "edge"),
    [
        ({}, ("api", "db", True)),
        ({"startArrowhead": "arrow", "endArrowhead": None}, ("db", "api", True)),
        ({"startArrowhead": None, "endArrowhead": None}, ("api", "db", False)),
        ({"startArrowhead": "arrow", "endArrowhead": "arrow"}, ("api", "db", True)),
    ],
    ids=["default_end", "start_only", "none", "both"],
)
def test_an_arrow_points_where_its_arrowhead_does(heads, edge):
    scene = {
        "elements": [
            box("api", 50, 50, 100, 50),
            label("t1", "api", "API"),
            box("db", 300, 50, 100, 50),
            label("t2", "db", "Database"),
            arrow("a1", "api", "db", **heads),
        ]
    }
    [found] = excalidraw.read(json.dumps(scene).encode(), RULES).graph.edges
    assert (found.source, found.target, found.directed) == edge
