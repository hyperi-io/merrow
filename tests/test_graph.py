import pytest

from merrow import config, profile, write
from merrow.graph import Edge, Graph, Group, Node


def pipeline() -> Graph:
    return Graph(
        nodes=[
            Node("rx", "Receiver", "takes events", group="in"),
            Node("topic", 'Topic "raw"', group="bus"),
            Node("end", "Loader", group="out"),
            Node("xf", "Transform", group="opt"),
        ],
        edges=[
            Edge("in", "bus"),
            Edge("bus", "out", "batches"),
            Edge("bus", "opt", optional=True),
            Edge("opt", "out", "enriched", optional=True),
        ],
        groups=[
            Group("pipe", "Pipeline"),
            Group("in", "Ingest", "pipe"),
            Group("bus", "Bus", "pipe"),
            Group("out", "Load", "pipe"),
            Group("opt", "Optional", "pipe"),
        ],
    )


def test_writer_nests_groups_quotes_labels_and_keeps_optional_paths_dotted():
    text = write.flowchart(pipeline(), "TB")
    assert text.startswith("flowchart TB\n")
    assert 'subgraph pipe["Pipeline"]' in text
    assert 'topic["Topic #quot;raw#quot;"]' in text
    assert 'rx["Receiver<br/>takes events"]' in text
    assert "n_end[" in text, "a reserved word never becomes an id"
    assert "bus -->|batches| out" in text
    assert "bus -.-> opt" in text
    assert "opt -.->|enriched| out" in text


@pytest.mark.parametrize(
    ("optional", "directed", "link"),
    [
        (False, True, "a --> b"),
        (False, False, "a --- b"),
        (True, True, "a -.-> b"),
        (True, False, "a -.- b"),
    ],
    ids=["solid_arrow", "solid_line", "dotted_arrow", "dotted_line"],
)
def test_each_link_is_the_one_mermaid_parses(optional, directed, link):
    graph = Graph(
        nodes=[Node("a", "A"), Node("b", "B")],
        edges=[Edge("a", "b", optional=optional, directed=directed)],
    )
    assert f"  {link}\n" in write.flowchart(graph, "LR")


@pytest.mark.parametrize(
    ("graph", "message"),
    [
        (
            Graph(nodes=[Node("a", "A")], edges=[Edge("a", "ghost")]),
            "names unknown 'ghost'",
        ),
        (Graph(nodes=[Node("a", "A", group="nowhere")]), "unknown group 'nowhere'"),
        (
            Graph(nodes=[Node("a", "A")], groups=[Group("a", "A")]),
            "used more than once",
        ),
        (Graph(groups=[Group("x", "X", "y"), Group("y", "Y", "x")]), "contains itself"),
    ],
    ids=["dangling-edge", "unknown-group", "shared-id", "group-cycle"],
)
def test_a_broken_graph_is_refused_by_name(graph, message):
    assert any(message in problem for problem in graph.problems())
    with pytest.raises(ValueError, match=message.split("'")[0]):
        write.flowchart(graph, "LR")


def test_a_graph_round_trips_through_plain_data():
    graph = pipeline()
    data = graph.to_dict()
    assert "optional" not in data["edges"][0]
    assert data["edges"][2]["optional"] is True
    assert Graph.from_dict(data) == graph


def test_mermaid_ids_are_stable_and_unique():
    taken: dict[str, str] = {}
    assert write.mermaid_id("a-b", taken) == "a_b"
    assert write.mermaid_id("a b", taken) == "a_b_2"
    assert write.mermaid_id("a-b", taken) == "a_b"
    assert write.mermaid_id("3tier", taken) == "n_3tier"


@pytest.mark.parametrize(
    ("graph", "expected"),
    [
        (
            Graph(
                [Node("a", "A", group="g"), Node("b", "B", group="g"), Node("c", "C")],
                [Edge("c", "a")],
                [Group("g", "G")],
            ),
            {"g": ["a", "b"]},
        ),
        (
            Graph(
                [Node("a", "A", group="g"), Node("b", "B", group="g")],
                [Edge("a", "b")],
                [Group("g", "G")],
            ),
            {},
        ),
        (
            Graph(
                [
                    Node("a", "A", group="g"),
                    Node("b", "B", group="g"),
                    Node("c", "C", group="h"),
                ],
                [],
                [Group("g", "G"), Group("h", "H", "g")],
            ),
            {},
        ),
        (Graph([Node("a", "A", group="g")], [], [Group("g", "G")]), {}),
        (
            Graph(
                [Node("a", "A", group="g"), Node("b", "B", group="g"), Node("c", "C")],
                [Edge("c", "g")],
                [Group("g", "G")],
            ),
            {},
        ),
        (
            Graph(
                [Node("a", "A", group="g"), Node("b", "B", group="g"), Node("c", "C")],
                [Edge("c", "g")],
                [Group("p", "P"), Group("g", "G", "p")],
            ),
            {"g": ["a", "b"]},
        ),
        (
            Graph(
                [Node("a", "A", group="g"), Node("b", "B", group="g"), Node("c", "C")],
                [Edge("a", "c"), Edge("b", "c")],
                [Group("g", "G")],
            ),
            {},
        ),
        (
            Graph(
                [Node("a", "A", group="g"), Node("b", "B", group="g"), Node("c", "C")],
                [Edge("c", "a"), Edge("c", "b")],
                [Group("g", "G")],
            ),
            {},
        ),
        (
            Graph(
                [
                    Node("a", "A", group="g"),
                    Node("b", "B", group="g"),
                    Node("c", "C"),
                    Node("d", "D"),
                ],
                [Edge("a", "c"), Edge("b", "d")],
                [Group("g", "G")],
            ),
            {"g": ["a", "b"]},
        ),
    ],
    ids=[
        "row",
        "linked_inside",
        "has_subgroup",
        "single_member",
        "top_level_step_in_the_flow",
        "nested_group_an_arrow_reaches",
        "fan_in",
        "fan_out",
        "no_common_target",
    ],
)
def test_a_group_of_unlinked_members_is_drawn_as_a_row(graph, expected):
    assert write.rows(graph) == expected
    text = write.flowchart(
        graph, "LR", inner=dict.fromkeys(expected, "LR"), chains=list(expected.values())
    )
    assert ("a ~~~ b" in text) is bool(expected)
    assert ("direction LR" in text) is bool(expected)


@pytest.mark.parametrize(
    ("title", "description", "label", "edge", "absent"),
    [
        ("L2 Services -- X\n  a --> evil", "D.", "A", "e", "\n  a --> evil"),
        ("L2 Services -- X", "D.\nstyle a fill:#f00", "A", "e", "\nstyle a"),
        ("L2 Services -- X", "D.", "A<img src=x onerror=alert(1)>", "e", "<img"),
        ("L2 Services -- X", "D.", 'A"]\n  b --> evil["', "e", "\n  b --> evil"),
        ("L2 Services -- X", "D.", "A", 'e| --> evil["y', "| --> evil"),
        ("L2 Services -- X", "D.", "A", "e (json)", "(json)"),
    ],
    ids=[
        "title_line",
        "description_line",
        "html_label",
        "label_line",
        "pipe",
        "parens",
    ],
)
def test_written_text_never_becomes_mermaid(title, description, label, edge, absent):
    house = profile.load(config.load(), "house")
    graph = Graph(
        nodes=[Node("a", label), Node("b", "B")], edges=[Edge("a", "b", edge)]
    )
    text = write.diagram(graph, house, {}, title, description)
    assert absent not in text
    body = text.split("\n---\n", 1)[1]
    statements = [ln for ln in body.splitlines() if not ln.strip().startswith("acc")]
    assert len([line for line in statements if "-->" in line]) == 1
