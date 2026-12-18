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
import re
import time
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
        f'"node_modules/mermaid": {{\n      "version": "{dc.mermaid_version()}"' in lock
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
        ("Proportion", dc.MIN_RATIO),
        ("Rendered height", PAGE.limits["max_height"]),
        ("Natural width (SVG `viewBox`)", PAGE.limits["max_width"]),
        ("Nodes", dc.MAX_NODES),
        ("Subgraphs", dc.MAX_SUBGRAPHS),
        ("Arrows", dc.EXTRA_ARROWS),
        ("Arrows on one node", dc.MAX_NODE_ARROWS),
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
        (r"(\d+) colour classes or fewer", dc.MAX_COLOUR_CLASSES),
        (r"(\d+) participants or fewer", dc.MAX_PARTICIPANTS),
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
    ],
)
def test_a_source_fault_is_named(old, new, said):
    assert old in GOOD
    found = _problems(GOOD.replace(old, new))
    assert any(said in problem for problem in found), found


CHAIN = '\n    topic -->|rows| loader["Loader"]'
PAIR = '\n    apps["Apps"] -->|logs| logs[("Logs")]'


@pytest.mark.parametrize(
    ("extra", "chain"), [("", False), (PAIR, False), (CHAIN, True)]
)
def test_tb_draws_two_rows_but_never_a_chain(extra, chain):
    source = GOOD.replace("flowchart LR", "flowchart TB").replace(
        'topic[("Topic")]', 'topic[("Topic")]' + extra, 1
    )
    found = any("a vertical chain" in problem for problem in _problems(source))
    assert found is chain


@pytest.mark.parametrize(
    "label",
    ['sources["a == b"]', 'sources["f((x)) <--> g{{y}}"]', 'sources["style guide"]'],
    ids=["equals", "brackets", "a_word_that_is_a_keyword"],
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


@pytest.mark.parametrize(
    "source",
    [HOUSE, OTHER, HOUSE.replace('topic[("<b>Kafka</b>")]', ICON_NODE)],
    ids=["flowchart", "sequence", "icon-node"],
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
    ],
    ids=["dotted_back", "labelled_back", "split_boxes", "dots_in_a_label"],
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
            "*Figure 1. L0 Landscape -- Acme.*",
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
    dense = dataclasses.replace(PROFILE, name="dense", limits=node_limits)
    assert dc.layout_problems(WIDE, where, dense) == said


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


def test_a_long_whitespace_run_is_read_in_linear_time():
    start = time.perf_counter()
    assert dc._EDGE.match("a" + " " * 100_000 + "b") is None
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("name", ["missing.md", "."], ids=["missing", "directory"])
def test_a_path_that_cannot_be_read_is_named_not_a_traceback(
    tmp_path, monkeypatch, capsys, name
):
    monkeypatch.chdir(tmp_path)
    assert dc.main([name, "--no-render"]) == 2
    assert capsys.readouterr().err.startswith(f"merrow: {name}: ")


def test_the_render_page_is_offline_before_any_content_goes_in(monkeypatch):
    calls: list[str] = []

    class Recorder:
        def __getattr__(self, name):
            return lambda *args, **kwargs: calls.append(name) or {"ok": True}

        def new_page(self, **kwargs):
            return self

    class Driver:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    recorder = Recorder()
    monkeypatch.setattr("playwright.sync_api.sync_playwright", Driver)
    monkeypatch.setattr(dc, "launch", lambda driver, settings: recorder)
    monkeypatch.setattr(dc, "offline", lambda page: calls.append("offline"))
    dc.render([dc.Block("b", GOOD)], Path("mermaid.js"), 600, {})
    assert calls.index("offline") < calls.index("set_content")


def test_a_page_with_no_diagrams_starts_no_browser(monkeypatch):
    def refuse(*args):
        raise AssertionError("a browser started")

    monkeypatch.setattr(dc, "launch", refuse)
    assert dc.render([], Path("mermaid.js"), 600, {}) == []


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
    settings = config.load()
    rendered = dc.render(
        [dc.Block(name, source) for name, source in layouts.items()],
        bundle.path(settings),
        PAGE.limits["column"],
        settings,
    )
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
    settings = config.load()
    rendered = dc.render(
        [dc.Block(name, source) for name, source in layouts.items()],
        bundle.path(settings),
        PAGE.limits["column"],
        settings,
    )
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
    # A cylinder and a two-line box in one rank differ in height.
    Path("flow.mmd").write_text(
        GOOD + '    sources -->|rejects| dead["Dead letter<br/>topic"]\n',
        encoding="utf-8",
    )
    assert dc.main(["flow.mmd"]) == code
    out = capsys.readouterr().out
    for line in said:
        assert line in out, out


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
    ],
    ids=[
        "fan_in",
        "fan_out",
        "fan_in_joined_to_a_fan_out",
        "two_arrows_on_one_line",
        "nothing_shared",
        "a_two_way_pair",
        "no_arrows",
    ],
)
def test_arrows_drawn_as_one_line_imply_every_source_to_every_target(
    arrows, joins, implied
):
    result = {"arrows": [list(arrow) for arrow in arrows], "joins": joins}
    assert dc.implied_arrows(result) == implied
    found = dc.alignment_problems(result, "LR", ALIGNED)
    assert [findings.finding_id(problem) for problem in found] == [
        "implied-arrow"
    ] * len(implied)
