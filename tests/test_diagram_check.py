# Project:   merrow
# File:      tests/test_diagram_check.py
# Purpose:   Unit tests for the source pass, page parsing and verdicts of merrow.lint.diagram_check
#
# License:   Apache-2.0
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The diagram checker's source pass, page parsing and layout verdicts.

The alignment tests at the end render in playwright's browser with the pinned
Mermaid bundle. The rest of the render pass runs by hand.
"""

import dataclasses
import json
import re
import time
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

import pytest
from typer.testing import CliRunner

from merrow import bundle, config, destination, profile
from merrow.cli import app
from merrow.lint import diagram_check as dc
from merrow.lint import findings

PROFILE = profile.load(config.load(), "house")
PAGE = destination.load(config.load(), "page")
FLOW_FRONT = PROFILE.fronts["flowchart"]
OTHER_FRONT = PROFILE.fronts["other"]
ROOT = Path(__file__).resolve().parents[1]
STANDARD_PATH = ROOT / "style" / "diagrams.md"
STANDARD = STANDARD_PATH.read_text(encoding="utf-8")
_COLOUR = STANDARD.split("\n## Colour\n", 1)[1].split("\n## ", 1)[0]
CLASS_LINES = frozenset(
    line.strip()
    for line in _COLOUR.splitlines()
    if line.strip().startswith("classDef ")
)
DEFAULT = "classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A"
GOOD = f"""flowchart LR
    accTitle: L2 Services -- Pipeline
    accDescr: Sources publish to a topic and the loader writes tables.
    sources["Sources"] -->|events| topic[("Topic")]
    {DEFAULT}
"""
CAPTION = (
    "*Figure 2. L2 Services -- Pipeline.* Up: [L1 Context -- Pipeline](../overview.md)."
)
MEASURED = {
    "ok": True,
    "width": 900,
    "height": 300,
    "nodes": 6,
    "groups": 1,
    "edges": 5,
    "busiest": 3,
    "busiest_name": "Loader",
    "crossings": [],
    "through": [],
    "overlaps": [],
    "skips": [],
    "backward": [],
}


def _problems(
    source: str, intro: str | None = None, caption: str | None = None
) -> list[str]:
    return dc.source_problems(
        dc.Block("page.md:1", source, intro, caption), CLASS_LINES, PROFILE
    )


def test_the_standard_lists_its_eight_class_lines():
    assert len(CLASS_LINES) == 8
    assert DEFAULT in CLASS_LINES


def test_the_script_carries_the_standards_class_lines():
    assert dc.CLASS_LINES == CLASS_LINES


def test_the_render_bundle_is_the_version_merrows_lock_pins():
    lock = (ROOT / "src" / "merrow" / "npm" / "package-lock.json").read_text(
        encoding="utf-8"
    )
    assert (
        f'"node_modules/mermaid": {{\n      "version": "{bundle.version(config.load())}"'
        in lock
    )


@pytest.mark.parametrize(
    ("path", "count"),
    [
        ("style/diagram-templates.md", 8),
        ("docs/architecture.md", 2),
        ("docs/examples/oidc-login/login.md", 1),
    ],
    ids=["the_standards_templates", "architecture", "oidc_example"],
)
def test_every_diagram_on_merrows_own_pages_passes_the_source_pass(path, count):
    blocks, page = dc.page_blocks(ROOT / path)
    assert page == []
    assert len(blocks) == count
    assert {
        block.name: dc.source_problems(block, CLASS_LINES, PROFILE) for block in blocks
    } == {block.name: [] for block in blocks}


@pytest.mark.parametrize(
    ("row", "limit"),
    [
        ("Proportion", PROFILE.limits["min_ratio"]),
        ("Rendered height", PAGE.limits["max_height"]),
        ("Natural width (SVG `viewBox`)", PAGE.limits["max_width"]),
        ("Nodes", PROFILE.limits["nodes"]),
        ("Columns", PROFILE.limits["columns"]),
        ("Subgraphs", PROFILE.limits["subgraphs"]),
        ("Arrows", PROFILE.limits["extra_arrows"]),
        ("Arrows on one node", PROFILE.limits["node_arrows"]),
    ],
)
def test_a_limit_matches_the_standards_layout_table(row, limit):
    cell = re.search(rf"^\| {re.escape(row)} \| (.+?) \|$", STANDARD, re.MULTILINE)
    assert cell, f"the Layout table has no `{row}` row"
    number = re.search(r"\d+(?:\.\d+)?", cell.group(1))
    assert number, f"the `{row}` row has no number"
    assert float(number.group()) == limit


@pytest.mark.parametrize(
    ("phrase", "limit"),
    [
        (r"(\d+) colour classes or fewer", PROFILE.limits["colour_classes"]),
        (r"(\d+) participants or fewer", PROFILE.limits["participants"]),
        (r"Subgraphs \| \d+, nested (\d+) deep", PROFILE.limits["depth"]),
    ],
)
def test_a_limit_matches_the_standards_prose(phrase, limit):
    found = re.search(phrase, STANDARD)
    assert found, f"the standard never says {phrase!r}"
    assert int(found.group(1)) == limit


@pytest.mark.parametrize(
    "caption",
    [CAPTION, CAPTION.replace("*", "_")],
    ids=["asterisk", "prettier-underscore"],
)
def test_a_diagram_to_the_standard_has_no_source_problems(caption):
    assert (
        _problems(
            GOOD,
            "Every event reaches the pipeline's tables through one topic and the loader.",
            caption,
        )
        == []
    )


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("flowchart LR", "graph LR", "R2 `graph`"),
        ("flowchart LR", "flowchart TD", "R2 direction `TD`"),
        ("flowchart LR", "gantt", "`gantt` is not one of the five"),
        ("flowchart LR", "stateDiagram-v2", "needs `direction LR`"),
        ("    accTitle: L2 Services -- Pipeline\n", "", "R7 no `accTitle`"),
        ("L2 Services -- Pipeline", "The services of Pipeline", "R8 `accTitle`"),
        ("L2 Services -- Pipeline", "L2 Containers -- Pipeline", "R8 `accTitle`"),
        (
            "    accDescr: Sources publish to a topic and the loader writes tables.\n",
            "",
            "R7 no `accDescr`",
        ),
        (
            "flowchart LR",
            "%%{init: {'theme': 'forest'}}%%\nflowchart LR",
            "R9 an init directive",
        ),
        (DEFAULT, f"style sources fill:#f00\n    {DEFAULT}", "R9 `style`"),
        (
            DEFAULT,
            f'click sources href "https://example.com"\n    {DEFAULT}',
            "R9 `style`",
        ),
        ("-->|events|", "==>", "a thick arrow"),
        ("-->|events|", "<-->", "a double-headed arrow"),
        ('sources["Sources"]', 'sources(("Sources"))', "R6 an outline"),
        (
            'sources["Sources"]',
            'sources@{ shape: hex, label: "Sources" }',
            "R6 an outline",
        ),
        ('sources["Sources"]', 'sources("Sources")', "R6 an outline"),
        ('sources["Sources"]', "sources(Sources)", "R6 an outline"),
        ('sources["Sources"]', 'sources>"Sources"]', "R6 an outline"),
        (DEFAULT, f"class sources core\n    {DEFAULT}", "R5 class `core` is applied"),
        ("#64748B", "#64748C", "R5 a class line differs"),
        (DEFAULT, "", "R5 the `default` class line is missing"),
        ('sources["Sources"]', 'class["Sources"]', "a reserved word as a node id"),
        ('sources["Sources"]', 'sources["Env &#123;x&#125;"]', "an HTML entity"),
        (DEFAULT, "\n    ".join(sorted(CLASS_LINES)), "R5 6 colour classes"),
        (DEFAULT, f"a --> b; style a fill:#f00\n    {DEFAULT}", "R9 `style`"),
        (
            "Sources publish to a topic and the loader writes tables.",
            "",
            "R7 an empty `accDescr`",
        ),
        (
            "Sources publish to a topic",
            "Sources: publish to a topic",
            "R7 `accDescr` holds a colon",
        ),
        (
            DEFAULT,
            'subgraph a["A"]\n    subgraph b["B"]\n    subgraph c["C"]\n    x["X"]\n'
            f"    end\n    end\n    end\n    {DEFAULT}",
            "R3 subgraphs nested 3 deep, limit 2",
        ),
    ],
)
def test_a_source_fault_is_named(old, new, said):
    assert old in GOOD
    found = _problems(GOOD.replace(old, new))
    assert any(said in problem for problem in found), found


CHAIN = '\n    topic -->|rows| loader["Loader"]'
PAIR = '\n    apps["Apps"] -->|logs| logs[("Logs")]'


@pytest.mark.parametrize(
    ("extra", "chain"),
    [
        ("", False),
        (PAIR, False),
        (CHAIN, True),
        ('\n    topic --> loader["Loader"] --> store[("Store")]', True),
        ('\n    loader@{ icon: "starter:server" }\n    topic --> loader', True),
        ("\n    topic e1@--> loader", True),
        ("\n    topic ~~~ loader", False),
    ],
    ids=[
        "one_pair",
        "two_pairs",
        "chain",
        "chained_arrows",
        "icon_node",
        "edge_id",
        "pin",
    ],
)
def test_tb_draws_two_rows_but_never_a_chain(extra, chain):
    source = GOOD.replace("flowchart LR", "flowchart TB").replace(
        'topic[("Topic")]', 'topic[("Topic")]' + extra, 1
    )
    found = any("a vertical chain" in problem for problem in _problems(source))
    assert found is chain


@pytest.mark.parametrize(
    "label",
    [
        'sources["a == b"]',
        'sources["f((x)) <--> g{{y}}"]',
        'sources["style guide"]',
        'sources["Sources"]\n    %% a == b, style x fill:#f00',
    ],
    ids=["equals", "brackets", "a_word_that_is_a_keyword", "a_comment"],
)
def test_quoted_label_text_is_never_read_as_syntax(label):
    assert _problems(GOOD.replace('sources["Sources"]', label)) == []


_HOUSE = STANDARD.split("\n## House style\n", 1)[1].split("\n## ", 1)[0]
_HOUSE_FENCES = re.findall(
    r"^```(?:yaml|text)\n(.*?)^```$", _HOUSE, re.MULTILINE | re.DOTALL
)
BOUNDARY = f"style edge {PROFILE.boundary}"
HOUSE = (
    FLOW_FRONT
    + """
flowchart LR
    accTitle: L2 Services -- Pipeline
    accDescr: The receiver publishes to a topic and the loader writes tables.
    subgraph edge["Edge"]
        receiver("<b>demo-receiver</b><br/><span>HTTP intake</span>")
    end
    receiver -->|events| topic[("<b>Kafka</b>")]
    class receiver ingest
    class topic bus
"""
    + "".join(f"  {line}\n" for line in PROFILE.class_lines)
    + f"  {BOUNDARY}\n"
)
OTHER = (
    OTHER_FRONT
    + "\nsequenceDiagram\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n    a->>b: Call\n"
)


def test_the_standard_shows_the_house_profiles_generated_blocks():
    flow_front, other_front, classes = _HOUSE_FENCES
    assert flow_front.rstrip("\n") == FLOW_FRONT
    assert other_front.rstrip("\n") == OTHER_FRONT
    assert frozenset(line.strip() for line in classes.splitlines()) == frozenset(
        PROFILE.class_lines
    )
    assert PROFILE.boundary in _HOUSE


ICON_NODE = 'topic@{ icon: "aws:amazon-msk", label: "Kafka", pos: "b", h: 48 }'
# The house block before balanced placement and hidden blank labels, as the
# standard printed it.
PREVIOUS = HOUSE.replace(
    "    nodePlacementStrategy: BRANDES_KOEPF\n    nodePlacementAlignment: BALANCED\n",
    "",
).replace("    span.edgeLabel:empty{display:none}\n", "")


@pytest.mark.parametrize(
    "source",
    [HOUSE, OTHER, HOUSE.replace('topic[("<b>Kafka</b>")]', ICON_NODE), PREVIOUS],
    ids=["flowchart", "sequence", "icon-node", "previous_block"],
)
def test_a_house_diagram_has_no_source_problems(source):
    assert _problems(source) == []


@pytest.mark.parametrize(
    ("source", "said"),
    [
        (
            "---\nconfig:\n  theme: dark\n---\n" + GOOD,
            "R9 frontmatter that is not the house block",
        ),
        (
            HOUSE.replace("look: neo", "look: classic"),
            "R9 frontmatter that is not the house block",
        ),
        (
            OTHER.replace(OTHER_FRONT, FLOW_FRONT),
            "R9 frontmatter that is not the house block",
        ),
        (
            HOUSE.replace(FLOW_FRONT, OTHER_FRONT),
            "R9 frontmatter that is not the house block",
        ),
        (
            "---\nconfig:\n  theme: base\n" + GOOD,
            "R9 frontmatter that is not the house block",
        ),
        (
            PREVIOUS.replace("look: neo", "look: classic"),
            "R9 frontmatter that is not the house block",
        ),
        (
            HOUSE.replace("  classDef part", "  classDef pert"),
            "R5 the house class lines are incomplete, missing: part",
        ),
        (HOUSE.replace("stroke:#334155", "stroke:#334156"), "R5 a class line differs"),
        (
            HOUSE.replace(BOUNDARY, BOUNDARY.replace("style edge", "style demo")),
            "which is no subgraph",
        ),
        (
            HOUSE.replace(f"  {BOUNDARY}\n", ""),
            "subgraph `edge` has no house boundary line",
        ),
        (HOUSE.replace(BOUNDARY, "style edge fill:#f00"), "R9 `style`"),
        (HOUSE.replace("-->|events|", "==>"), "a thick arrow"),
        (HOUSE.replace('topic[("', 'topic{{"').replace('")]', '"}}'), "R6 an outline"),
        (
            HOUSE.replace(
                'topic[("<b>Kafka</b>")]', 'topic@{ shape: hex, label: "Kafka" }'
            ),
            "R6 an outline",
        ),
        (OTHER + "    classDef x fill:#fff\n", "takes no colour"),
    ],
)
def test_a_house_fault_is_named(source, said):
    found = _problems(source)
    assert any(said in problem for problem in found), found


CAPTION = "*Figure 1. L2 Services -- Pipeline.* Up: [Context](context.md)."


@pytest.mark.parametrize(
    ("source", "caption", "said"),
    [
        (
            HOUSE.replace(
                "<span>HTTP intake</span>", "<span style='color:red'>HTTP</span>"
            ),
            CAPTION,
            "R5 styling inside a label",
        ),
        (
            HOUSE.replace(
                "<b>demo-receiver</b>", "<font color='red'>demo-receiver</font>"
            ),
            CAPTION,
            "R5 styling inside a label",
        ),
        (
            HOUSE.replace("class topic bus", "topic:::neon"),
            CAPTION,
            "R5 class `neon` is applied and its class line is missing",
        ),
        (
            HOUSE,
            CAPTION.replace("Pipeline.*", "Pipeline.* The blue boxes are ours."),
            "the caption names styling (`blue boxes`)",
        ),
        (
            HOUSE,
            CAPTION.replace("Pipeline.*", "Pipeline.* Dashed arrows are optional."),
            "the caption names styling (`Dashed`)",
        ),
    ],
    ids=["span_style", "font_tag", "undefined_shorthand", "colour_word", "dash_word"],
)
def test_styling_outside_the_profile_is_named(source, caption, said):
    found = _problems(source, caption=caption)
    assert any(said in problem for problem in found), found


@pytest.mark.parametrize(
    "caption",
    [
        CAPTION,
        CAPTION.replace("Pipeline.*", "Pipeline.* Blue/green rollout keeps one live."),
    ],
    ids=["plain", "blue_green_is_no_styling"],
)
def test_a_caption_without_styling_passes(caption):
    assert _problems(HOUSE, caption=caption) == []


@pytest.mark.parametrize(
    ("source", "said"),
    [
        (
            f"sequenceDiagram\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n    {DEFAULT}\n",
            "takes no colour",
        ),
        (
            "sequenceDiagram\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n"
            + "".join(f"    participant p{n}\n" for n in range(7)),
            "7 participants",
        ),
        (
            "sequenceDiagram\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n"
            + "".join(f"    p{n}->>p{n + 1}: Call\n" for n in range(6)),
            "7 participants",
        ),
        (
            "sequenceDiagram\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n    box Aqua Loader\n",
            "a coloured `box`",
        ),
        (
            "sequenceDiagram\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n    rect rgb(1, 2, 3)\n",
            "a coloured `box`",
        ),
    ],
    ids=[
        "coloured_sequence",
        "seven_participants",
        "seven_named_in_messages",
        "coloured_box",
        "rect",
    ],
)
def test_a_sequence_fault_is_named(source, said):
    assert any(said in problem for problem in _problems(source))


@pytest.mark.parametrize(
    ("arrows", "flagged"),
    [
        ('bridge["Bridge"] --> vec["Vector"]\n    vec -.-> bridge', True),
        ("bridge --> vec\n    vec -->|ack| bridge", True),
        ('intake["Intake"] --> vec["Vector"]\n    vec -.-> reply["Return"]', False),
        ('read["demo.main-x"] --> write["Write"]', False),
        ("bridge --> vec --> bridge", True),
        ("bridge & tap --> vec\n    vec --> tap", True),
    ],
    ids=[
        "dotted_back",
        "labelled_back",
        "split_boxes",
        "dots_in_a_label",
        "one_chain",
        "ampersand",
    ],
)
def test_arrows_both_ways_between_one_pair_are_named(arrows, flagged):
    source = GOOD.replace("flowchart LR", f"flowchart LR\n    {arrows}", 1)
    assert (
        any("arrows both ways" in problem for problem in _problems(source)) is flagged
    )


@pytest.mark.parametrize(
    ("numbers", "flagged"),
    [([1, 2], False), ([3, 4], True), ([1, 3], True)],
    ids=["from_one", "continued", "gap"],
)
def test_a_pages_figures_number_from_one(tmp_path, monkeypatch, numbers, flagged):
    monkeypatch.chdir(tmp_path)
    page = Path("page.md")
    fences = "".join(
        f"Intro {n}.\n\n```mermaid\nflowchart LR\n```\n\n*Figure {n}. L4 Detail -- X.* Up: top of r.\n\n"
        for n in numbers
    )
    page.write_text(fences, encoding="utf-8")
    _, problems = dc.page_blocks(page)
    assert any("figures are numbered" in problem for problem in problems) is flagged


@pytest.mark.parametrize(
    ("first", "flagged"),
    [(3, False), (1, True)],
    ids=["continues_the_images", "restarts_after_the_images"],
)
def test_a_caption_under_an_image_pair_numbers_a_figure(
    tmp_path, monkeypatch, first, flagged
):
    monkeypatch.chdir(tmp_path)
    page = Path("page.md")
    images = "".join(
        f"![T. D.](d{n}-light.svg#gh-light-mode-only)\n"
        f"![T. D.](d{n}-dark.svg#gh-dark-mode-only)\n\n"
        f"*Figure {n}. L4 Detail -- X.* Up: top of r.\n\n"
        for n in (1, 2)
    )
    fence = f"Intro.\n\n```mermaid\nflowchart LR\n```\n\n*Figure {first}. L4 Detail -- Y.* Up: top of r.\n"
    page.write_text(images + fence, encoding="utf-8")
    _, problems = dc.page_blocks(page)
    assert any("figures are numbered" in problem for problem in problems) is flagged


def test_an_up_or_down_link_to_the_pages_h1_anchor_is_named(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "extractors.md").write_text(
        "# Extractors\n\nBody.\n", encoding="utf-8"
    )
    page = Path("README.md")
    caption = "*Figure 1. L3 Components -- Fetcher.* Up: top of demo-fetcher. Down: [L4 Detail -- Extractors](docs/extractors.md#extractors), [Other](docs/extractors.md#body)."
    page.write_text(
        f"# Fetcher\n\nThe fetcher pulls from sources.\n\n```mermaid\nflowchart LR\n```\n\n{caption}\n",
        encoding="utf-8",
    )
    _, problems = dc.page_blocks(page)
    assert problems == [
        "README.md:5 [h1-anchor] R8 a link to the page's H1 anchor `#extractors`: link the page itself"
    ]


@pytest.mark.parametrize(
    ("lines", "flagged"),
    [(DEFAULT, True), ("", False)],
    ids=["with_default", "without"],
)
def test_a_state_diagram_takes_no_default_class_line(lines, flagged):
    source = f"stateDiagram-v2\n    direction LR\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n    [*] --> Open\n    {lines}\n"
    assert (
        any("takes no `default` class line" in problem for problem in _problems(source))
        is flagged
    )


def test_an_uncoloured_box_and_six_participants_are_allowed():
    source = (
        "sequenceDiagram\n    accTitle: L4 Detail -- X\n    accDescr: Y.\n    box Loader\n"
        "    participant loader as Loader\n    end\n    topic->>loader: Poll batch\n    loader-->>topic: Ack\n"
    )
    assert _problems(source) == []


@pytest.mark.parametrize(
    ("intro", "caption", "said"),
    [
        ("This diagram shows Pipeline.", CAPTION, "R7 the intro announces the diagram"),
        (
            "Below is the flow through Pipeline.",
            CAPTION,
            "R7 the intro announces the diagram",
        ),
        (
            "The following diagram maps Pipeline.",
            CAPTION,
            "R7 the intro announces the diagram",
        ),
        (
            "The diagram below maps Pipeline.",
            CAPTION,
            "R7 the intro announces the diagram",
        ),
        (
            "Pipeline writes every event through one loader.",
            "The loader then writes rows.",
            "R7 no caption",
        ),
        ("Pipeline writes every event through one loader.", "", "R7 no caption"),
        (
            "Pipeline writes every event through one loader.",
            "*Figure 2. L2 Services -- Pipeline.*",
            "R8 the caption's `Up:` names no parent",
        ),
        (
            "Pipeline writes every event through one loader.",
            "*Figure 2. L2 Services -- Pipeline.* Up: the overview.",
            "R8 the caption's `Up:` names no parent",
        ),
        (
            "Pipeline writes every event through one loader.",
            CAPTION.replace("-- Pipeline", "-- Loader"),
            "R7 the caption's title is not the `accTitle`",
        ),
    ],
    ids=[
        "intro_announces",
        "intro_below_is",
        "intro_following_diagram",
        "intro_diagram_below",
        "prose_as_caption",
        "no_caption",
        "no_up_link",
        "up_names_nothing",
        "caption_title",
    ],
)
def test_a_wrapper_fault_is_named(intro, caption, said):
    found = _problems(GOOD, intro, caption)
    assert [problem for problem in found if said in problem], found


@pytest.mark.parametrize(
    "up",
    [
        "Up: [L1 Context -- Pipeline](../overview.md).",
        "Up: top of demo-infra.",
        "Up: L1 Context -- Pipeline.",
    ],
    ids=["link", "top_of_repo", "parent_title"],
)
def test_an_up_that_names_a_parent_passes(up):
    assert (
        _problems(
            GOOD,
            "Pipeline writes every event through one loader.",
            f"*Figure 2. L2 Services -- Pipeline.* {up}",
        )
        == []
    )


def test_an_intro_that_names_a_chart_as_a_thing_passes():
    intro = "One CI run builds the image and the chart from the contract."
    assert _problems(GOOD, intro, CAPTION) == []


@pytest.mark.parametrize(
    "intro",
    ["", "## Architecture", "| Step | Built on |"],
    ids=["none", "heading", "table"],
)
def test_a_diagram_needs_no_intro_sentence(intro):
    assert _problems(GOOD, intro, CAPTION) == []


def test_the_top_level_needs_no_up_link():
    top = GOOD.replace("L2 Services", "L0 Landscape")
    assert (
        _problems(
            top,
            "Acme sells three products on one data plane.",
            "*Figure 1. L0 Landscape -- Pipeline.*",
        )
        == []
    )


def test_a_page_gives_its_diagrams_and_one_finding_a_text_box(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    corner = "\u250c\u2500\u2500\u2510"
    page = Path("page.md")
    lines = [
        "# Page",
        "",
        "````markdown",
        "```mermaid",
        "flowchart LR",
        "```",
        "````",
        "",
        "Pipeline writes every event through one loader.",
        "",
        "```mermaid",
        "flowchart LR",
        '    a["A"]',
        "```",
        "",
        "*Figure 1. L2 Services -- Pipeline.*",
        "",
        "```text",
        corner,
        "+-----+",
        corner,
        "```",
        "",
        "```text",
        "src/",
        "\u251c\u2500\u2500 a.py",
        "\u2514\u2500\u2500 b.py",
        "```",
    ]
    page.write_text("\n".join(lines), encoding="utf-8")
    blocks, problems = dc.page_blocks(page)
    assert [(block.name, block.intro, block.caption) for block in blocks] == [
        (
            "page.md:11",
            "Pipeline writes every event through one loader.",
            "*Figure 1. L2 Services -- Pipeline.*",
        )
    ]
    assert blocks[0].source == 'flowchart LR\n    a["A"]'
    assert problems == [
        "page.md:18 [text-diagram] R1 a text diagram: draw it in Mermaid, or a numbered list when it has no branches"
    ]


@pytest.mark.parametrize(
    ("page", "names", "problems"),
    [
        ("```c++\nint x;\n```\n\n```mermaid\nflowchart LR\n```\n", ["page.md:5"], 0),
        ('```mermaid title="Flow"\nflowchart LR\n```\n', ["page.md:1"], 0),
        ("```{mermaid}\nflowchart LR\n```\n", ["page.md:1"], 0),
        ("~~~mermaid\nflowchart LR\n~~~\n", ["page.md:1"], 0),
        ("1. A step\n\n    ```mermaid\n    flowchart LR\n    ```\n", ["page.md:3"], 0),
        ("Intro.\n\n```mermaid\nflowchart LR\n", ["page.md:3"], 0),
        ("```console\n+----+------+\n| id | name |\n+----+------+\n```\n", [], 0),
        ("```sql\n+----+\n```\n\n```text\n+----+\n```\n", [], 1),
        ("```\n+----+\n| a  |\n+----+\n```\n", [], 1),
        ("```text\n\u256d\u2500\u2500\u256e\n\u2570\u2500\u2500\u256f\n```\n", [], 1),
        ("```text\n\u2554\u2550\u2557\n\u255a\u2550\u255d\n```\n", [], 1),
        ("```text\n.-----.\n| box |\n'-----'\n```\n", [], 1),
        (
            "```text\nsrc/\n\u251c\u2500\u2500 a.py\n\u2514\u2500\u2500 b.py\n```\n",
            [],
            0,
        ),
        ("```text\nclient -> stunnel -> openvpn\n```\n", [], 1),
        ("```\nreceiver --> topic --> loader\n```\n", [], 1),
        ("```text\nread \u2192 route \u2192 write\n```\n", [], 1),
        ("```text\nlrwxrwxrwx 1 root root 7 bin -> usr/bin\n```\n", [], 0),
        ("```text\nx->y\n```\n", [], 0),
    ],
    ids=[
        "info_string_with_symbols",
        "info_string_with_attributes",
        "braced_kind",
        "tilde_fence",
        "fence_in_a_list",
        "open_at_the_end_of_the_page",
        "terminal_output_is_not_a_diagram",
        "only_a_text_fence_is_scanned",
        "untagged_fence_is_scanned",
        "rounded_corners",
        "double_corners",
        "dotted_ascii_box",
        "a_directory_tree_is_no_diagram",
        "arrow_chain",
        "long_arrow_chain_untagged",
        "glyph_arrow_chain",
        "one_symlink_arrow_is_no_diagram",
        "one_arrow_is_no_diagram",
    ],
)
def test_a_fence_is_read_as_markdown_reads_it(
    tmp_path, monkeypatch, page, names, problems
):
    monkeypatch.chdir(tmp_path)
    path = Path("page.md")
    path.write_text(page, encoding="utf-8")
    blocks, found = dc.page_blocks(path)
    assert [block.name for block in blocks] == names
    assert all(block.source.strip() == "flowchart LR" for block in blocks)
    assert len(found) == problems


FENCE = "```mermaid\nflowchart LR\n```\n"


@pytest.mark.parametrize(
    ("page", "intro", "caption"),
    [
        pytest.param(
            f"Intro.\n\n<!-- gen:begin x -->\n{FENCE}<!-- gen:end x -->\n\n*Figure 1. T.*\n",
            "Intro.",
            "*Figure 1. T.*",
            id="a_generators_marker_is_neither",
        ),
        pytest.param(
            f"Every event reaches\nthe loader.\n\n{FENCE}\n_Figure 1. L2 Services -- Pipeline._\nUp: [L1](a.md).\n\nNext paragraph.\n",
            "Every event reaches the loader.",
            "_Figure 1. L2 Services -- Pipeline._ Up: [L1](a.md).",
            id="a_formatter_wrapped_both",
        ),
        pytest.param(
            f"## Heading\nIntro.\n\n{FENCE}\n*Figure 1. T.*\n| a | b |\n",
            "Intro.",
            "*Figure 1. T.*",
            id="a_heading_and_a_table_end_it",
        ),
        pytest.param(
            f"- item one\n- item two\n\n{FENCE}\n<!-- prettier-ignore -->\n*Figure 1. T.*\n\n*Figure 2. U.*\n",
            "- item two",
            "*Figure 1. T.*",
            id="a_list_item_and_a_comment",
        ),
        pytest.param(
            f"Intro.\n<!--\n  a note\n-->\n\n{FENCE}\n<!-- a\nb -->\n*Figure 1. T.*\n",
            "Intro.",
            "*Figure 1. T.*",
            id="a_comment_over_several_lines",
        ),
        pytest.param(
            f"```html\n<!-- open\n```\n\nIntro.\n\n{FENCE}\n*Figure 1. T.*\n",
            "Intro.",
            "*Figure 1. T.*",
            id="a_comment_opener_in_a_fence_is_code",
        ),
        pytest.param(
            f"Intro.\n\n{FENCE}\n<!-- x --> *Figure 1. T.*\n",
            "Intro.",
            "<!-- x --> *Figure 1. T.*",
            id="text_after_a_comment_is_shown",
        ),
    ],
)
def test_the_intro_and_caption_are_whole_paragraphs(tmp_path, page, intro, caption):
    path = tmp_path / "page.md"
    path.write_text(page, encoding="utf-8")
    blocks, _ = dc.page_blocks(path)
    assert [(block.intro, block.caption) for block in blocks] == [(intro, caption)]


def test_a_mermaid_file_is_one_diagram_with_no_wrapper(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = Path("flow.mmd")
    path.write_text(GOOD, encoding="utf-8")
    blocks, problems = dc.page_blocks(path)
    assert problems == []
    assert [(block.name, block.intro, block.caption) for block in blocks] == [
        ("flow.mmd", None, None)
    ]


def test_a_diagram_inside_the_limits_has_no_layout_problems():
    assert dc.layout_problems(MEASURED, PAGE, PROFILE) == []
    assert (
        dc.layout_problems(MEASURED | {"backward": ["Write -> Read"]}, PAGE, PROFILE)
        == []
    )
    # 1240 px is scaled to the 860 px column, so its 620 px shows as 430.
    assert (
        dc.layout_problems(MEASURED | {"width": 1240, "height": 620}, PAGE, PROFILE)
        == []
    )
    # A sequence, ER or class diagram is not held to the proportion.
    assert (
        dc.layout_problems(
            MEASURED | {"width": 389, "height": 300}, PAGE, PROFILE, landscape=False
        )
        == []
    )
    # Three stacked stages of 4 boxes stand in 4 columns, however they line up.
    stages = [
        {"box": [x + 30 * row, 100 * row, x + 30 * row + 100, 100 * row + 60]}
        for row in range(3)
        for x in range(0, 800, 200)
    ]
    assert dc.layout_problems(MEASURED | {"boxes": stages}, PAGE, PROFILE) == []


@pytest.mark.parametrize(
    ("measured", "said"),
    [
        (
            {"ok": False, "error": "Parse error on line 3"},
            "R10 does not parse: Parse error on line 3",
        ),
        ({"width": 1251}, "1251 px wide, limit 1250 (destination page)"),
        (
            {"height": 601, "width": 800},
            "601 px tall on the page, limit 600 (destination page)",
        ),
        ({"width": 389, "height": 300}, "R2 not landscape"),
        ({"nodes": 13, "edges": 12}, "R3 13 nodes"),
        ({"groups": 5}, "5 subgraphs"),
        ({"edges": 9}, "9 arrows on 6 nodes"),
        ({"busiest": 6}, "6 arrows on `Loader`"),
        ({"crossings": ["A -> D  x  B -> C"]}, "R4 crossing: A -> D  x  B -> C"),
        ({"through": ["A -> C  through  B"]}, "R4 line through a box"),
        ({"overlaps": ['label "yes"  on box  B']}, "R4 overlap"),
        ({"skips": ["Read -> Write"]}, "skip arrow"),
        (
            {"backward": ["Write -> Read", "Route -> Read"]},
            "more than one arrow against the flow",
        ),
        (
            {"backward": ["Write -> Read"], "solid_back": ["Write -> Read"]},
            "a solid arrow against the flow",
        ),
        ({"orphans": ["Stray"]}, "an orphan box, no arrow and no subgraph: Stray"),
        (
            {"wrapped": ["schema-registry-checker (1 written, 3 shown)"]},
            "a label wraps past 2 lines or breaks a name mid-word: schema-registry-checker",
        ),
        (
            {"strays": ["a blank arrow label at 6, 14"]},
            "[stray-mark] a mark drawn away from the diagram: a blank arrow label at 6, 14",
        ),
        (
            {"boxes": [{"box": [x, 0, x + 100, 60]} for x in range(0, 1200, 200)]},
            "[columns] R3 6 columns, limit 5: split it, or move the detail a level down",
        ),
    ],
)
def test_a_layout_fault_is_named(measured, said):
    found = dc.layout_problems(MEASURED | measured, PAGE, PROFILE)
    assert any(said in problem for problem in found), found
    ids = {problem[1 : problem.index("]")] for problem in found}
    assert ids <= findings.IDS, "every finding opens with its id"


def test_a_profile_waives_a_finding_by_its_id_whatever_its_text_says():
    aws = dataclasses.replace(PROFILE, waive=frozenset({"skip-arrow", "back-arrow"}))
    measured = MEASURED | {
        "skips": ["Read -> Write"],
        "backward": ["Write -> Read"],
        "solid_back": ["Write -> Read"],
        "nodes": 13,
        "edges": 12,
    }
    found = dc.layout_problems(measured, PAGE, aws)
    assert [problem.split("]")[0] for problem in found] == [
        "[nodes",
        "[skip-arrow",
        "[back-arrow",
    ]
    kept = findings.unwaived([*found, "[skip-arrow] reworded"], aws.waive)
    assert kept == ["[nodes] R3 13 nodes, limit 12"]
    assert findings.unwaived(found, frozenset()) == found
    with pytest.raises(KeyError, match="skip-arow"):
        findings.finding("skip-arow", "a misspelt id never prints")


LANDSCAPE = "[landscape] R2 not landscape: width is 1.17 x height, minimum 1.3"
NODES = "[nodes] R3 13 nodes, limit 12"


@pytest.mark.parametrize(
    ("marker", "rendered", "left", "kept"),
    [
        (
            "%% merrow: accept landscape -- a tier list reads top down",
            True,
            [NODES],
            [f"{LANDSCAPE} (accepted: a tier list reads top down)"],
        ),
        (
            "  %%merrow:accept landscape, nodes -- the page explains both",
            True,
            [],
            [
                f"{LANDSCAPE} (accepted: the page explains both)",
                f"{NODES} (accepted: the page explains both)",
            ],
        ),
        (
            "%% merrow: accept landscape",
            True,
            ["[accept] `%% merrow: accept landscape` is not ", LANDSCAPE, NODES],
            [],
        ),
        (
            "%% merrow: accept -- no id",
            True,
            ["[accept] `%% merrow: accept -- no id` is not ", LANDSCAPE, NODES],
            [],
        ),
        (
            "%% merrow: accept landscap -- misspelt",
            True,
            ["[accept] `landscap` is no finding", LANDSCAPE, NODES],
            [],
        ),
        (
            "%% merrow: accept figure-numbers -- a page finding",
            True,
            ["[accept] `figure-numbers` is no finding", LANDSCAPE, NODES],
            [],
        ),
        (
            "%% merrow: accept crossing -- fixed since",
            True,
            [LANDSCAPE, NODES, "[accept] `crossing` matches no finding"],
            [],
        ),
        (
            "%% merrow: accept crossing -- unmeasured without a render",
            False,
            [LANDSCAPE, NODES],
            [],
        ),
        ("%% another comment", True, [LANDSCAPE, NODES], []),
    ],
    ids=[
        "accepts_named_id",
        "accepts_a_list",
        "no_reason",
        "no_id",
        "unknown_id",
        "page_id",
        "stale_once_rendered",
        "stale_unknown_unrendered",
        "not_a_marker",
    ],
)
def test_a_diagram_accepts_a_finding_with_a_reason(marker, rendered, left, kept):
    source = f"flowchart LR\n{marker}\n  a --> b"
    got_left, got_kept = findings.accepted(source, [LANDSCAPE, NODES], rendered)
    assert len(got_left) == len(left)
    assert all(got.startswith(want) for got, want in zip(got_left, left, strict=True))
    assert got_kept == kept


WIDE = MEASURED | {"width": 2000, "height": 900, "nodes": 20, "edges": 19}


@pytest.mark.parametrize(
    ("limits", "node_limits", "said"),
    [
        (
            PAGE.limits,
            {},
            [
                "[width] 2000 px wide, limit 1250 (destination page)",
                "[nodes] R3 20 nodes, limit 12",
            ],
        ),
        (
            {"column": 1600, "max_width": 2400, "max_height": 1600},
            {},
            ["[nodes] R3 20 nodes, limit 12"],
        ),
        (
            PAGE.limits,
            {"nodes": 15},
            [
                "[width] 2000 px wide, limit 1250 (destination page)",
                "[nodes] R3 20 nodes, limit 15 (profile dense)",
            ],
        ),
        ({"column": 1600, "max_width": 2400, "max_height": 1600}, {"nodes": 30}, []),
    ],
    ids=["page", "wider_destination", "page_and_profile", "both_allow_it"],
)
def test_a_limit_is_the_destinations_or_the_profiles_and_says_which(
    limits, node_limits, said
):
    where = dataclasses.replace(PAGE, limits=limits)
    dense = dataclasses.replace(
        PROFILE,
        name="dense",
        limits={**PROFILE.limits, **node_limits},
        limits_set=frozenset(node_limits),
    )
    assert dc.layout_problems(WIDE, where, dense) == said


@pytest.mark.parametrize(
    ("inline", "drawn", "said"),
    [
        (None, 500_000, []),
        (destination.Inline(max_bytes=0), 500_000, []),
        (destination.Inline(max_bytes=150_000), 150_000, []),
        (
            destination.Inline(max_bytes=150_000),
            150_001,
            [
                "[bytes] 150001 bytes as page takes it inline, limit 150000 (inline.max_bytes)"
            ],
        ),
    ],
    ids=["linked_file", "no_cap", "at_the_cap", "past_the_cap"],
)
def test_an_inline_svg_past_its_destinations_bytes_fails(inline, drawn, said):
    where = dataclasses.replace(PAGE, inline=inline)
    assert dc.layout_problems(MEASURED | {"bytes": drawn}, where, PROFILE) == said


@pytest.mark.parametrize(
    ("moving", "said"),
    [
        (0, []),
        (
            2,
            [
                "[motion] 2 dots still move under reduced motion or leave their arrow's path"
            ],
        ),
    ],
    ids=["still", "moving"],
)
def test_a_dot_moving_under_reduced_motion_fails(moving, said):
    where = dataclasses.replace(PAGE, motion="css")
    assert dc.layout_problems(MEASURED | {"moving": moving}, where, PROFILE) == said


@pytest.mark.parametrize(
    ("source", "code", "verdict"),
    [
        (GOOD, 0, "ok    docs/flow.mmd"),
        (GOOD.replace("flowchart LR", "graph TD"), 1, "FAIL  docs/flow.mmd"),
    ],
    ids=["clean", "faulty"],
)
def test_the_source_pass_runs_without_a_browser(
    tmp_path, monkeypatch, capsys, source, code, verdict
):
    """The verdict names the page by the path as given, so two README.md pages stay apart."""
    monkeypatch.chdir(tmp_path)
    path = Path("docs") / "flow.mmd"
    path.parent.mkdir()
    path.write_text(source, encoding="utf-8")
    assert dc.main([str(path), "--no-render"]) == code
    out = capsys.readouterr().out
    assert verdict in out
    assert "source only, not rendered" in out


@pytest.mark.parametrize(
    ("page", "slug"),
    [
        ("# Real title\n", "real-title"),
        ("```bash\n# install\n```\n\n# Real title\n", "real-title"),
        ("~~~\n# in a tilde fence\n~~~\n", ""),
        ("no heading here\n", ""),
    ],
    ids=["plain", "after-a-fence-comment", "only-in-a-fence", "none"],
)
def test_the_h1_anchor_ignores_fenced_lines(page, slug):
    assert dc._h1_slug(page) == slug


def test_a_byte_order_mark_is_not_part_of_the_diagram(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("flow.mmd").write_bytes(b"\xef\xbb\xbf" + GOOD.encode())
    [block], _ = dc.page_blocks(Path("flow.mmd"))
    assert dc.diagram_type(block.source)[0] == "flowchart"


@pytest.mark.parametrize(
    "statement",
    [
        "a" + " " * 100_000 + "b",
        "a -- " + " " * 100_000 + "b",
        "a" + "[" * 50_000 + "]" * 50_000,
        "a -- " * 30_000,
    ],
    ids=["spaces", "arrow_text", "nested_brackets", "open_arrow_texts"],
)
def test_a_long_statement_is_read_in_linear_time(statement):
    start = time.perf_counter()
    dc._edges(statement)
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("name", ["missing.md", "."], ids=["missing", "directory"])
def test_a_path_that_cannot_be_read_is_named_not_a_traceback(
    tmp_path, monkeypatch, capsys, name
):
    monkeypatch.chdir(tmp_path)
    assert dc.main([name, "--no-render"]) == 2
    assert capsys.readouterr().err.startswith(f"merrow: {name}: ")


def test_lint_reaches_no_network(tmp_path, monkeypatch, site):
    root, base = site
    (root / "beacon.png").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)
    Path("beacon.mmd").write_text(
        f'flowchart LR\n  a["<img src={base}/beacon.png>"] --> b\n', encoding="utf-8"
    )
    requests: list[str] = []
    original = SimpleHTTPRequestHandler.log_message
    monkeypatch.setattr(
        SimpleHTTPRequestHandler,
        "log_message",
        lambda self, *args: requests.append(self.path) or original(self, *args),
    )
    dc.main(["beacon.mmd"])
    assert requests == []


def test_a_page_with_no_diagrams_starts_no_browser():
    # Settings with nothing in them would fail any browser start.
    assert dc.render([], PAGE, {}, lambda source: {}, []) == ([], "")


def _as_written(source):
    return dict.fromkeys(PAGE.themes, source)


def _rendered(layouts):
    found, _ = dc.render(
        [dc.Block(name, source) for name, source in layouts.items()],
        PAGE,
        config.load(),
        _as_written,
        [False] * len(layouts),
    )
    return [measured["light"] for measured in found]


ALIGNED = dc.alignment(config.load())


def _box(name, x, y, height=70, icon=False):
    return {
        "name": name,
        "box": [x - 90, y - height / 2, x + 90, y + height / 2],
        "group": -1,
        "icon": icon,
    }


def _parts():
    """Two primitives, two parsers, a record and two readers, laid out the way A1 to A5 ask."""
    boxes = [
        _box("A", 100, 50),
        _box("B", 100, 150),
        _box("C", 330, 50),
        _box("D", 330, 150),
        _box("R", 560, 100),
        _box("E", 790, 50, 56),
        _box("F", 790, 150, 56),
    ]
    links = [
        (0, 2, (190, 50), (240, 50)),
        (1, 2, (190, 150), (240, 50)),
        (1, 3, (190, 150), (240, 150)),
        (2, 4, (420, 50), (470, 100)),
        (3, 4, (420, 150), (470, 100)),
        (4, 5, (650, 100), (700, 50)),
        (4, 6, (650, 100), (700, 150)),
    ]
    return {
        "boxes": boxes,
        "links": [
            {"from": a, "to": b, "ends": [list(start), list(end)]}
            for a, b, start, end in links
        ],
    }


def _shift(result, index, dx=0, dy=0, grow=0):
    x0, y0, x1, y1 = result["boxes"][index]["box"]
    result["boxes"][index]["box"] = [x0 + dx, y0 + dy - grow, x1 + dx, y1 + dy + grow]
    for link in result["links"]:
        for end, at in ((0, link["from"]), (1, link["to"])):
            if at == index:
                link["ends"][end] = [
                    link["ends"][end][0] + dx,
                    link["ends"][end][1] + dy,
                ]


def _ends(result, index, *points):
    for link, point in zip(
        [link for link in result["links"] if link["from"] == index], points, strict=True
    ):
        link["ends"][0] = list(point)


def _third_reader(result):
    _shift(result, 5, dy=-50)
    _shift(result, 6, dy=-50)
    result["boxes"].append(_box("G", 790, 200, 56))
    result["links"].append({"from": 4, "to": 7, "ends": [[650, 100], [700, 200]]})
    _ends(result, 4, (650, 85), (650, 95), (650, 120))


def _icons(result):
    for index in (4, 5, 6):
        result["boxes"][index]["icon"] = True
    _shift(result, 6, grow=20)
    _ends(result, 4, (650, 90), (650, 125))


def _cylinders(result, *indices):
    for index in indices:
        result["boxes"][index]["cylinder"] = True
    _shift(result, 3, grow=10)


def _transposed(result):
    for box in result["boxes"]:
        x0, y0, x1, y1 = box["box"]
        box["box"] = [y0, x0, y1, x1]
    for link in result["links"]:
        link["ends"] = [[y, x] for x, y in link["ends"]]


@pytest.mark.parametrize(
    ("edit", "direction", "said"),
    [
        (lambda result: None, "LR", []),
        (_transposed, "TB", []),
        (_transposed, "LR", []),
        (lambda result: result.update(boxes=[], links=[]), "LR", []),
        (_icons, "LR", []),
        (
            lambda result: _shift(result, 3, dx=10),
            "LR",
            [("rank-line", "A1 a rank off its line: `C`, `D` centres 10 px apart")],
        ),
        (
            lambda result: _shift(result, 3, grow=10),
            "LR",
            [("same-size", "A2 one rank, heights differ: `C` 70, `D` 90 px")],
        ),
        (lambda result: _cylinders(result, 3), "LR", []),
        (
            lambda result: _cylinders(result, 2, 3),
            "LR",
            [("same-size", "A2 one rank, heights differ: `C` 70, `D` 90 px")],
        ),
        (
            lambda result: _shift(result, 4, dy=-30),
            "LR",
            [
                ("centred-fan", "`R` sits 30 px from the middle of `C`, `D`"),
                ("centred-fan", "`R` sits 30 px from the middle of `E`, `F`"),
            ],
        ),
        (
            lambda result: _ends(result, 4, (650, 90), (650, 120)),
            "LR",
            [("even-ports", "A4 uneven arrows on the right of `R`: 5 px off")],
        ),
        (
            _third_reader,
            "LR",
            [("even-ports", "A4 uneven arrows on the right of `R`: 15 px off")],
        ),
        (
            lambda result: _shift(result, 2, dy=12),
            "LR",
            [("row-line", "A5 two ranks of 2 out of line: `A` and `C` centres 12 px")],
        ),
    ],
    ids=[
        "aligned",
        "aligned_top_down",
        "axis_from_the_arrows",
        "nothing_drawn",
        "icon_sizes_and_ports",
        "rank_line",
        "same_size",
        "a_cylinder_beside_a_box",
        "two_cylinders_differ",
        "centred_fan",
        "even_ports_off_centre",
        "even_ports_uneven_gaps",
        "row_line",
    ],
)
def test_an_alignment_fault_is_named(edit, direction, said):
    result = _parts()
    edit(result)
    found = dc.alignment_problems(result, direction, ALIGNED)
    assert [findings.finding_id(problem) for problem in found] == [
        key for key, _ in said
    ], found
    for problem, (_, text) in zip(found, said, strict=True):
        assert text in problem


def test_a_wide_fan_still_flows_left_to_right():
    hub = _box("H", 100, 400)
    leaves = [_box(f"L{i}", 400, 400 + 160 * (i - 3)) for i in range(7)]
    result = {
        "boxes": [hub, *leaves],
        "links": [
            {"from": 0, "to": i + 1, "ends": [[190, 400], [310, leaf["box"][1] + 35]]}
            for i, leaf in enumerate(leaves)
        ],
    }
    [ranks] = dc._ranks(result["boxes"], result["links"], "TB")
    assert [rank.along for rank in ranks] == [0, 0]
    assert [len(rank.boxes) for rank in ranks] == [1, 7]


def test_a_fan_whose_boxes_link_elsewhere_on_that_side_is_not_held_to_centre():
    result = _parts()
    # C sits on the row of A, not between A and B, because B also feeds D.
    assert "centred-fan" not in {
        findings.finding_id(problem)
        for problem in dc.alignment_problems(result, "LR", ALIGNED)
    }
    result["links"] = [link for link in result["links"] if link["to"] != 3]
    found = dc.alignment_problems(result, "LR", ALIGNED)
    assert any("`C` sits 50 px from the middle of `A`, `B`" in p for p in found), found


BALANCED = (
    "    nodePlacementStrategy: BRANDES_KOEPF\n    nodePlacementAlignment: BALANCED\n"
)


def test_the_house_placement_lines_up_what_the_old_placement_left_off_centre(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    parts = ROOT / "tests" / "fixtures" / "parts.yaml"
    result = CliRunner().invoke(
        app, ["graph", "write", str(parts), "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    written = (tmp_path / "parts.mmd").read_text(encoding="utf-8")
    assert BALANCED in written, "the house front sets the balanced placement"
    layouts = {
        "house": written,
        "network_simplex": written.replace(BALANCED, ""),
        "merged": written.replace(BALANCED, BALANCED + "    mergeEdges: true\n"),
    }
    rendered = _rendered(layouts)
    said = {
        name: dc.alignment_problems(measured, "LR", ALIGNED)
        for name, measured in zip(layouts, rendered, strict=True)
    }
    found = {
        name: sorted({findings.finding_id(problem) for problem in problems})
        for name, problems in said.items()
    }
    # Two in-arrows on one side of a box attach either side of its middle, and
    # the box lines up with one of them, so its rank sits 9 px off the row:
    # inside the A5 limit.
    assert found["house"] == []
    assert found["network_simplex"] == ["centred-fan"]
    # Merged arrows join the matcher's line to the bus the field scanners
    # split from, so it reads as an arrow on to the formats.
    assert said["merged"] == [
        "[implied-arrow] A6 arrows drawn as one line read as Matcher primitive -> "
        "Formats and nesting parser, an arrow the diagram doesn't have"
    ]


HIDE_BLANK = "    span.edgeLabel:empty{display:none}\n"


def test_a_blank_arrow_label_or_a_mark_clear_of_the_drawing_is_a_stray(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    parts = ROOT / "tests" / "fixtures" / "parts.yaml"
    result = CliRunner().invoke(
        app, ["graph", "write", str(parts), "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    written = (tmp_path / "parts.mmd").read_text(encoding="utf-8")
    assert HIDE_BLANK in written, "the house front hides a blank arrow label"
    dagre = written.replace("config:\n", "config:\n  layout: dagre\n", 1)
    layouts = {
        "house": written,
        "dagre": dagre,
        "dagre_unhidden": dagre.replace(HIDE_BLANK, ""),
        "moved_label": '---\nconfig:\n  themeCSS: "g.edgeLabel{transform:translate'
        '(900px,300px)}"\n---\nflowchart LR\n  A[Read] -- yes --> B[Write]\n',
        "titled": "---\ntitle: Parts\n---\nflowchart LR\n  A[Read] --> B[Write]\n",
    }
    rendered = _rendered(layouts)
    strays = {
        name: measured["strays"]
        for name, measured in zip(layouts, rendered, strict=True)
    }
    assert strays["house"] == strays["dagre"] == strays["titled"] == []
    assert rendered[1]["width"] < rendered[2]["width"], "a hidden label takes no room"
    # dagre gives each of the 7 unlabelled arrows an empty label at the origin,
    # and the house pill border and padding paint it.
    blank = strays["dagre_unhidden"]
    assert len(blank) == 7, blank
    assert all(mark.startswith("a blank arrow label at ") for mark in blank), blank
    found = dc.layout_problems(rendered[2], PAGE, PROFILE)
    assert sum(findings.finding_id(problem) == "stray-mark" for problem in found) == 7
    [moved] = strays["moved_label"]
    assert moved.startswith('"yes" clear of the drawing at '), moved


def test_a_fence_in_an_older_look_names_apply_not_its_marks(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    parts = ROOT / "tests" / "fixtures" / "parts.yaml"
    result = CliRunner().invoke(
        app, ["graph", "write", str(parts), "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    written = (tmp_path / "parts.mmd").read_text(encoding="utf-8")
    old = written.replace("config:\n", "config:\n  layout: dagre\n", 1).replace(
        HIDE_BLANK, ""
    )
    for name, source in (("old", old), ("current", written)):
        fence = [
            "Parts reach the record through two parsers.",
            "",
            "```mermaid",
            source.rstrip("\n"),
            "```",
        ]
        page = [*fence, "", "*Figure 1. L4 Parts -- Parsers.*", ""]
        Path(f"{name}.md").write_text("\n".join(page), encoding="utf-8")
    dc.main(["old.md", "current.md"])
    said = capsys.readouterr().out
    old_says, current_says = said.split("current.md", 1)
    assert "[stale]" in old_says and "merrow diagram apply" in old_says
    assert "[stray-mark]" not in old_says
    assert "[stale]" not in current_says


@pytest.mark.parametrize(
    ("merrow_yaml", "code", "said"),
    [
        ("", 0, ["ok    flow.mmd", "warn [same-size] A2", "0 failing, 1 warned"]),
        # A reference layer's list adds to the base one, so null clears it.
        (
            "profiles:\n  house:\n    lint: {warn: null}\n",
            1,
            ["FAIL  flow.mmd", "        [same-size] A2", "1 failing, 0 warned"],
        ),
    ],
    ids=["house_warns", "a_profile_that_fails_it"],
)
def test_an_alignment_finding_warns_unless_the_profile_fails_it(
    tmp_path, monkeypatch, capsys, merrow_yaml, code, said
):
    monkeypatch.chdir(tmp_path)
    repo = tmp_path / "realm"
    repo.mkdir()
    (repo / "merrow.yaml").write_text(merrow_yaml, encoding="utf-8")
    monkeypatch.setenv("MERROW_REFERENCES", f'["{repo}"]')
    # A one-line and a two-line box in one rank differ in height.
    Path("flow.mmd").write_text(
        GOOD
        + '    sources -->|rejects| dead["Dead letter<br/>topic"]\n'
        + '    sources -->|copies| copy["Copy"]\n',
        encoding="utf-8",
    )
    assert dc.main(["flow.mmd"]) == code
    out = capsys.readouterr().out
    for line in said:
        assert line in out, out


def test_a_rendered_cylinder_keeps_its_own_height(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    repo = tmp_path / "realm"
    repo.mkdir()
    (repo / "merrow.yaml").write_text("", encoding="utf-8")
    monkeypatch.setenv("MERROW_REFERENCES", f'["{repo}"]')
    Path("flow.mmd").write_text(
        GOOD + '    sources -->|rejects| dead["Dead letter<br/>topic"]\n',
        encoding="utf-8",
    )
    assert dc.main(["flow.mmd"]) == 0
    assert "same-size" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("arrows", "joins", "implied"),
    [
        ([("A", "C"), ("B", "C")], [(0, 1)], []),
        ([("B", "C"), ("B", "D")], [(0, 1)], []),
        (
            [("A", "C"), ("B", "C"), ("B", "D")],
            [(0, 1), (1, 2)],
            ["A -> D"],
        ),
        ([("A", "C"), ("B", "D")], [(0, 1)], ["A -> D", "B -> C"]),
        ([("A", "C"), ("B", "C"), ("B", "D")], [], []),
        ([("A", "B"), ("B", "A")], [(0, 1)], []),
        ([], [], []),
        ([("A", "C"), ("B", "D"), ("A", "D"), ("B", "C")], [(0, 1)], []),
        ([(0, 2), (1, 3)], [(0, 1)], ["Box -> Box", "Box -> Box"]),
    ],
    ids=[
        "fan_in",
        "fan_out",
        "fan_in_joined_to_a_fan_out",
        "two_arrows_on_one_line",
        "nothing_shared",
        "a_two_way_pair",
        "no_arrows",
        "implied_arrows_drawn_elsewhere",
        "two_boxes_of_one_label",
    ],
)
def test_arrows_drawn_as_one_line_imply_every_source_to_every_target(
    arrows, joins, implied
):
    result = {"arrows": [list(arrow) for arrow in arrows], "joins": joins}
    if arrows and isinstance(arrows[0][0], int):
        result["names"] = ["Box"] * 4
    assert dc.implied_arrows(result) == implied
    found = dc.alignment_problems(result, "LR", ALIGNED)
    assert [findings.finding_id(problem) for problem in found] == [
        "implied-arrow"
    ] * len(implied)


@pytest.mark.parametrize(
    ("found", "merged"),
    [
        ({"light": ["[a] x"], "dark": ["[a] x"]}, ["[a] x"]),
        ({"light": ["[a] x"], "dark": []}, ["[a] x (light only)"]),
        ({"light": [], "dark": ["[b] y"]}, ["[b] y (dark only)"]),
        ({"light": []}, []),
        (
            {"light": ["[a] x", "[a] x"], "dark": []},
            ["[a] x (light only)", "[a] x (light only)"],
        ),
    ],
    ids=["both", "light_only", "dark_only", "one_theme", "repeated"],
)
def test_each_themes_findings_are_reported(found, merged):
    assert dc.by_theme(found) == merged


@pytest.mark.parametrize(
    ("links", "skipped"),
    [
        ("api --> etcd\n  api --> control", False),
        ("api --> control\n  control --> etcd\n  api --> etcd", True),
    ],
    ids=["beside_a_wide_group", "past_a_wide_group"],
)
def test_a_group_counts_as_one_column(tmp_path, monkeypatch, capsys, links, skipped):
    monkeypatch.chdir(tmp_path)
    source = (
        'flowchart LR\n  api["API server"]\n  etcd["etcd"]\n  subgraph control["Controllers"]\n'
        '    one["Scheduler"]\n    two["Controller manager"]\n    three["Cloud manager"]\n'
        f"    one ~~~ two ~~~ three\n  end\n  {links}\n"
    )
    Path("d.mmd").write_text(source, encoding="utf-8")
    assert CliRunner().invoke(app, ["diagram", "apply", "d.mmd"]).exit_code == 0
    dc.main(["d.mmd"])
    assert ("[skip-arrow]" in capsys.readouterr().out) is skipped


def test_a_fence_is_laid_out_as_its_destinations_renderer_lays_it_out():
    source = (ROOT / "tests" / "fixtures" / "smoke.mmd").read_text(encoding="utf-8")
    settings = config.load()
    found, _ = dc.render(
        [dc.Block("a.md:1", source, "", ""), dc.Block("a.mmd", source)],
        PAGE,
        settings,
        _as_written,
        [True, False],
    )
    fence, mmd = (measured["light"] for measured in found)
    assert PAGE.fence_config == {"layout": "dagre"}
    assert (fence["width"], fence["height"]) != (mmd["width"], mmd["height"]), (
        "GitHub's dagre lays the fence out, merrow's ELK the file"
    )
    same = dataclasses.replace(PAGE, fence_config={})
    found, _ = dc.render(
        [dc.Block("a.md:1", source, "", "")], same, settings, _as_written, [True]
    )
    assert found[0]["light"]["width"] == mmd["width"]


def test_lint_measures_the_svg_render_publishes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("icons.mmd").write_text(
        HOUSE.replace(
            'topic[("<b>Kafka</b>")]',
            'topic@{ icon: "starter:server", label: "Kafka", pos: "b", h: 48 }',
        ),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["diagram", "render", "icons.mmd", "--out", "o"])
    assert result.exit_code == 0, result.output
    linted = CliRunner().invoke(
        app, ["diagram", "lint", "icons.mmd", "--json", "--png", "shots"]
    )
    [verdict] = json.loads(linted.output)["diagrams"]
    assert sorted(p.name for p in Path("shots").iterdir()) == [
        "icons.mmd-dark.png",
        "icons.mmd-light.png",
    ]
    svg = Path("o/icons-light.svg").read_text(encoding="utf-8")
    box = re.search(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+) ([\d.]+)"', svg)
    assert box, "the published SVG has a viewBox"
    published = (round(float(box[1])), round(float(box[2])))
    assert (verdict["measured"]["width"], verdict["measured"]["height"]) == published
    assert any(box["icon"] for box in verdict["measured"]["boxes"])


# A subgraph with arrows out of it, drawn as GitHub draws a fence.
LEAVING = """flowchart TB
    accTitle: L3 Components -- Box
    accDescr: An app calls the box, and the box feeds a sink and an engine.
    app("<b>App</b>")
    subgraph box["Box"]
        direction LR
        a("<b>A</b>") --> b("<b>B</b>")
    end
    sink("<b>Sink</b>")
    engine("<b>Engine</b>")
    app -->|bytes| box
    box -->|fields| sink
    box -->|patterns| engine
"""


# A one-node group an arrow ends on, where the node inside sits at the group's edge.
HUGGED = """flowchart LR
    accTitle: L3 Components -- Hugged
    accDescr: An app calls a group holding one box.
    app("<b>App</b>")
    subgraph box["Box"]
        a("<b>A</b>")
    end
    app --> box
"""
BARE_GROUPS = FLOW_FRONT.replace(
    "\n---", "\n    .cluster rect{fill:none!important;stroke:none!important}\n---"
)


@pytest.mark.parametrize(
    ("front", "body", "loose"),
    [
        (FLOW_FRONT, LEAVING, []),
        (PREVIOUS.split("\nflowchart", 1)[0], LEAVING, ["start", "start"]),
        (BARE_GROUPS, LEAVING, ["end", "start", "start"]),
        (FLOW_FRONT, HUGGED, []),
        (BARE_GROUPS, HUGGED, ["end"]),
    ],
    ids=[
        "house_block",
        "previous_block",
        "group_with_no_border",
        "bordered_group_one_box",
        "no_border_one_box",
    ],
)
def test_an_arrow_end_on_nothing_is_named(front, body, loose):
    block = dc.Block("a.md:1", f"{front}\n{body}", "", "")
    found, _ = dc.render([block], PAGE, config.load(), _as_written, [True])
    for measured in found[0].values():
        ends = [end.split(",")[0].rsplit(" ", 1)[1] for end in measured["loose"]]
        assert sorted(ends) == sorted(loose), measured["loose"]
        named = dc.layout_problems(measured, PAGE, PROFILE)
        assert sum(findings.finding_id(p) == "loose-end" for p in named) == len(loose)


@pytest.mark.parametrize(
    "target",
    ["/dev/zero", "../outside.md", "{outside}", "notes.txt"],
    ids=["device", "above_the_run", "absolute", "not_markdown"],
)
def test_a_caption_link_reads_only_markdown_under_the_run(
    tmp_path, monkeypatch, target
):
    outside = tmp_path / "outside.md"
    outside.write_text("# Outside\n", encoding="utf-8")
    run = tmp_path / "repo"
    run.mkdir()
    (run / "notes.txt").write_text("# Notes\n", encoding="utf-8")
    monkeypatch.chdir(run)
    link = target.format(outside=outside)
    anchor = {"/dev/zero": "x", "notes.txt": "notes"}.get(target, "outside")
    Path("page.md").write_text(
        f"```mermaid\nflowchart LR\n```\n\n*Figure 1. T.* Up: [x]({link}#{anchor}).\n",
        encoding="utf-8",
    )
    start = time.perf_counter()
    assert dc.page_blocks(Path("page.md"))[1] == []
    assert time.perf_counter() - start < 1
