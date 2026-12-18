# Project:   merrow
# File:      src/merrow/lint/diagram_check.py
# Purpose:   Check Mermaid diagrams against the diagrams standard, as source and as rendered
# Language:  Python
#
# License:   Apache-2.0
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Check Mermaid diagrams against ``style/diagrams.md``.

Nobody writing Mermaid can see the layout from the source, so each diagram gets
two passes. The source pass reads the text: type, direction, class lines, the
accessibility lines, the caption and the banned syntax. The render pass lays the
diagram out with Mermaid in a browser page and measures what a reader sees:
its size, and for a flowchart the node and arrow counts, crossed lines, lines
through boxes, overlapping labels, skip arrows, orphan boxes, labels that wrap
past 2 lines, the alignment rules A1 to A6 and marks drawn away from the
diagram. A state diagram gets the same line checks, less the back-arrow
limit, and a sequence diagram's autonumber badges are checked against its labels.

    python -m merrow.lint.diagram_check FILE... [--no-render] [--png DIR] [--json]
                                            [--mermaid PATH] [--profile NAME]
                                            [--destination NAME]

FILE is a Markdown page or a ``.mmd`` file. A page has every ``mermaid`` fence
checked, apart from fences nested inside another fence, and its ``text`` and
untagged fences read for a text-box diagram. Exit 1 when a diagram fails.

Layout differs between Mermaid releases, so the bundle is the one merrow renders
with, pinned by its npm lock and downloaded into the cache. ``--mermaid`` takes a
local bundle, for a host with no network or a site on another version.
"""

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from merrow import bundle as pinned
from merrow import config, destination
from merrow.browser import launch, offline
from merrow.destination import Destination
from merrow.lint import icons
from merrow.lint.findings import finding, finding_id, unwaived
from merrow.objects import by_class_name, library
from merrow.profile import Profile, ProfileError, load
from merrow.render import is_markdown

# The standard's Colour section, byte for byte. tests/test_diagram_check.py holds the two in step.
CLASS_LINES = frozenset(
    {
        "classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A",
        "classDef core fill:#DCEBF7,stroke:#0072B2,stroke-width:2px,color:#0B2A3F",
        "classDef store fill:#DDF3EC,stroke:#00785A,stroke-width:1px,color:#0B3327",
        "classDef async fill:#F6E6EF,stroke:#A8517F,stroke-width:1px,color:#3D1529",
        "classDef decision fill:#FCF1D6,stroke:#9A6700,stroke-width:1px,color:#3D2A00",
        "classDef error fill:#FBE3D6,stroke:#C2410C,stroke-width:1px,color:#4A1A05",
        "classDef ext fill:#EEF0F2,stroke:#6B7280,stroke-width:1px,stroke-dasharray:4 3,color:#1F2937",
        "classDef group fill:none,stroke:#64748B,stroke-width:1px,stroke-dasharray:2 4",
    }
)

# The standard's limits. tests/test_diagram_check.py holds the two in step. Width,
# height and the column are the profile's.
MIN_RATIO = 1.3
MAX_NODES = 12
MAX_SUBGRAPHS = 4
EXTRA_ARROWS = 2
MAX_NODE_ARROWS = 5
MAX_COLOUR_CLASSES = 4
MAX_PARTICIPANTS = 6

TYPES = ("flowchart", "sequenceDiagram", "stateDiagram-v2", "erDiagram", "classDiagram")
LEVELS = ("L0 Landscape", "L1 Context", "L2 Services", "L3 Components", "L4 Detail")
UNCOLOURED = ("sequenceDiagram", "erDiagram", "classDiagram")
# The canvases a screenshot is taken on.
CANVASES = {"light": ("neutral", "#FFFFFF"), "dark": ("dark", "#1B1B1D")}

# A fence opener and the first word of its info string: ```mermaid, ~~~c++, ```{mermaid} title="x".
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})[ \t]*([^\s`]*)")
# Fences read for a text-box diagram. Terminal output goes in a `console` fence, which is not.
_SCANNED = frozenset({"", "text", "txt", "plain", "ascii"})
# An ASCII box top, and the box corners a directory tree never draws: light, rounded and double.
_BOX_ART = re.compile(
    r"[+.]-{3,}[+.]|\+-{2,}\+|[\u250c\u2510\u2518\u256d\u256e\u256f\u2570\u2554\u2557\u255a\u255d]"
)
# An arrow between two words. Two on one line is a flow drawn in text, where a symlink in `ls -l` has one.
_ARROW = re.compile(r"(?<=\S)\s*(?:-{1,2}>|=>|\u2192)\s*(?=\S)")
# What follows `Up:` in a caption: a link, the top of a repo, or the parent's title.
_UP = re.compile(r"Up: (?:\[|top of \S|L[0-4] )")
# A markdown link with an anchor: the file part (empty for this page) and the anchor.
_LINK_ANCHOR = re.compile(r"\]\(([^)#\s]*)#([^)\s]+)\)")
# One arrow in a flowchart line: its source id, the arrow and its target id.
_EDGE = re.compile(
    r"^\s*([A-Za-z_]\w*)[\s\[\](){}>]*(?:-->|-\.->|---|-\.-|==>)(?:\|[^|]*\|)?\s*([A-Za-z_]\w*)"
)
# A line that opens its own markdown block, so a wrapped paragraph never runs into it.
_BLOCK = ("#", "|", "```", "~~~", "- ", "* ", "> ", "*Figure", "_Figure")
# An intro that announces the diagram instead of adding what it cannot show.
_ANNOUNCES = re.compile(
    r"\b(?:this|the following) (?:diagram|figure|chart)\b|\b(?:diagram|figure|chart) below\b|^below\b|^here is\b",
    re.IGNORECASE,
)
_QUOTED = re.compile(r'"[^"]*"')
_TITLE = re.compile(r"accTitle:\s*(L[0-4] \w+) -- \S")
# Prettier rewrites `*...*` emphasis to `_..._`, so a caption takes either.
_CAPTION = re.compile(r"[*_]Figure \d+\. ")
_BANNED = (
    (re.compile(r"^%%\{"), "R9 an init directive"),
    (re.compile(r"^(style|linkStyle|click)\s"), "R9 `style`, `linkStyle` or `click`"),
)
# Read after quoted labels are emptied: a rounded box is `id(` with no `[` or `(` after it, a flag is `id>...]`.
_FLOW_BANNED = (
    (
        re.compile(r"^(?:class|end)\s*[\[\({]"),
        "a reserved word as a node id (`class`, `end`): it fails to parse",
    ),
    (re.compile(r"={2,}>?"), "a thick arrow"),
    (re.compile(r"<-[-.]*>"), "a double-headed arrow"),
    (
        re.compile(r"@\{|\(\(|\{\{|\[/|\[\\|\w\((?![\[(])|\w>[^\]\n]*\]"),
        "R6 an outline outside the five",
    ),
)
# An icon node `id@{ icon: ... }`, allowed where the profile draws icons. Any other
# `@{ ... }` form, `shape:` included, stays an R6 outline.
_ICON_NODE = re.compile(r"\w@\{\s*icon:[^}]*\}")
# A house flowchart's rounded `id("...")` label, read after quoted labels are emptied.
_ROUNDED = re.compile(r'\w\(""\)')
_SUBGRAPH = re.compile(r"^subgraph\s+([A-Za-z_]\w*)")
_STYLE = re.compile(r"^style\s+(\S+)\s+(.*)$")
# `id:::name` applies a class inline. Read after quoted labels are emptied.
_SHORTHAND = re.compile(r":::([A-Za-z_][\w-]*)")
_ENTITY = re.compile(r"&#?\w+;")
_FIGURE = re.compile(r"[*_]Figure (\d+)\.")
_SEQUENCE_COLOUR = re.compile(
    r"^(?:rect\b|box\s+(?:rgba?\(|hsla?\(|#|transparent\b|(?:aqua|black|blue|fuchsia|gray|grey|green|lime|maroon"
    r"|navy|olive|orange|pink|purple|red|silver|teal|white|yellow)\b))",
    re.IGNORECASE,
)
_PARTICIPANT = re.compile(r"^(?:participant|actor)\s+(\w+)")
_MESSAGE = re.compile(r"^(\w+)\s*(?:<<)?--?(?:>>|>|x|\))\s*[+-]?(\w+)\s*:")
_LANDSCAPE = ("flowchart", "graph", "stateDiagram-v2")


@dataclass(frozen=True, slots=True)
class Block:
    """One diagram and the page lines around it. ``intro`` and ``caption`` are None for a ``.mmd`` file."""

    name: str
    source: str
    intro: str | None = None
    caption: str | None = None


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the checker found on one diagram. ``measured`` is None when it was not rendered.

    ``warnings`` are findings the profile prints without failing the diagram.
    """

    name: str
    problems: list[str]
    measured: dict | None
    warnings: list[str] = field(default_factory=list)

    def line(self) -> str:
        """Return the verdict line: ``ok`` or ``FAIL``, the name, and the rendered size and counts."""
        size = self.measured
        shape = ""
        if size and size["ok"]:
            shape = f"  {size['width']}x{size['height']} nodes={size['nodes']} arrows={size['edges']}"
        return f"{'FAIL' if self.problems else 'ok  '}  {self.name}{shape}"


def page_blocks(path: Path) -> tuple[list[Block], list[str]]:
    """Return the diagrams on ``path`` and the page-level problems: box art in a text fence.

    A fence closes on a line of its own character alone, at least as long as its
    opener, or at the end of the page.
    """
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if not is_markdown(path):
        return [Block(str(path), text)], []
    lines = text.splitlines()
    blocks: list[Block] = []
    problems: list[str] = []
    opener = ""
    kind = ""
    start = 0
    boxed = False
    numbers: list[int] = []
    shown: list[str | None] = []
    for number, line in enumerate([*lines, None], 1):
        if not opener:
            # A caption under an image or a table numbers a figure as one under a fence does.
            if figure := _FIGURE.match((line or "").strip()):
                numbers.append(int(figure[1]))
            fence = _FENCE.match(line) if line is not None else None
            if fence:
                opener, kind, start, boxed = (
                    fence.group(1),
                    fence.group(2).strip("{}.").lower(),
                    number,
                    False,
                )
            continue
        closer = line.strip() if line is not None else opener
        if set(closer) != {opener[0]} or len(closer) < len(opener):
            drawn = _BOX_ART.search(line or "") or len(_ARROW.findall(line or "")) > 1
            if kind in _SCANNED and not boxed and drawn:
                boxed = True
                problems.append(
                    f"{path}:{start} "
                    + finding(
                        "text-diagram",
                        "R1 a text diagram: draw it in Mermaid, or a numbered list when it has no branches",
                    )
                )
            continue
        if kind == "mermaid":
            # A generator's marker comment is not on the rendered page, so it is neither intro nor caption.
            shown = shown or _shown(lines)
            before = _paragraph(shown[: start - 1][::-1])[::-1]
            after = _paragraph(shown[number:])
            blocks.append(
                Block(
                    f"{path}:{start}",
                    "\n".join(lines[start : number - 1]),
                    " ".join(before),
                    " ".join(after),
                )
            )
        opener = ""
    problems += [
        f"{block.name} {problem}"
        for block in blocks
        for problem in _title_anchors(path, block.caption)
    ]
    if numbers and numbers != list(range(1, len(numbers) + 1)):
        problems.append(
            f"{path} "
            + finding(
                "figure-numbers",
                f"R7 figures are numbered {numbers}: number a page's figures from 1",
            )
        )
    return blocks, problems


def _shown(lines: list[str]) -> list[str | None]:
    """``lines`` with each line of an HTML comment outside a fence as None: a renderer shows none of it."""
    shown: list[str | None] = []
    opener = ""
    comment = False
    for line in lines:
        text = line.strip()
        if opener:
            if set(text) == {opener[0]} and len(text) >= len(opener):
                opener = ""
        elif comment:
            comment = "-->" not in text
            shown.append(None)
            continue
        elif text.startswith("<!--") and ("-->" not in text or text.endswith("-->")):
            comment = "-->" not in text[4:]
            shown.append(None)
            continue
        elif fence := _FENCE.match(line):
            opener = fence.group(1)
        shown.append(line)
    return shown


def _paragraph(lines: Sequence[str | None]) -> list[str]:
    """The stripped lines of the first paragraph in ``lines``, which a formatter may have wrapped.

    Comment lines (None) are skipped, and blank lines before it. It ends at a
    blank line, or before a line that opens a block (a heading, list, table,
    quote, fence or another caption).
    """
    found: list[str] = []
    for text in lines:
        if text is None:
            continue
        line = text.strip()
        if not line:
            if found:
                break
            continue
        if found and (line.startswith(_BLOCK) or found[-1].startswith("#")):
            break
        found.append(line)
    return found


def _h1_slug(text: str) -> str:
    """The anchor a renderer gives the page's first `# ` heading outside a fence, or "" where it has none."""
    opener = ""
    for line in text.splitlines():
        if opener:
            closer = line.strip()
            if set(closer) == {opener[0]} and len(closer) >= len(opener):
                opener = ""
        elif fence := _FENCE.match(line):
            opener = fence.group(1)
        elif line.startswith("# "):
            return re.sub(r"[^\w\- ]", "", line[2:].strip().lower()).replace(" ", "-")
    return ""


def _title_anchors(path: Path, caption: str | None) -> list[str]:
    """An Up or Down link to a page's H1 anchor: a docs site makes the H1 the page title, so the anchor does not exist."""
    found = []
    for target, anchor in _LINK_ANCHOR.findall(caption or ""):
        page = (path.parent / target) if target else path
        try:
            slug = _h1_slug(page.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            continue
        if slug and anchor == slug:
            found.append(
                finding(
                    "h1-anchor",
                    f"R8 a link to the page's H1 anchor `#{anchor}`: link the page itself",
                )
            )
    return found


def diagram_type(source: str) -> tuple[str, str]:
    """Return the diagram's type keyword and the direction beside it, each empty when absent.

    Frontmatter is skipped, so a source with it reads as its body does.
    """
    for line in split_front(source)[1].splitlines():
        words = line.split()
        if words and not line.strip().startswith("%%"):
            return words[0], words[1] if len(words) > 1 else ""
    return "", ""


def split_front(source: str) -> tuple[str | None, str]:
    """Return the diagram's frontmatter, from its opening ``---`` to its closing one, and the source after it."""
    if not source.startswith("---\n"):
        return None, source
    end = source.find("\n---", 3)
    if end < 0 or source[end + 4 : end + 5] not in ("", "\n"):
        return source, ""
    return source[: end + 4], source[end + 5 :]


def _house_style_problems(
    lines: list[str], boundaries: frozenset[str]
) -> tuple[list[str], set[str]]:
    """Return a profile flowchart's boundary-line problems and the `style` lines that are its boundaries."""
    subgraphs = [match.group(1) for line in lines if (match := _SUBGRAPH.match(line))]
    allowed: set[str] = set()
    problems: list[str] = []
    styled: list[str] = []
    for line in lines:
        match = _STYLE.match(line)
        if match and match.group(2) in boundaries:
            styled.append(match.group(1))
            if match.group(1) in subgraphs:
                allowed.add(line)
            else:
                problems.append(
                    finding(
                        "boundary-phantom",
                        f"R9 a boundary line for `{match.group(1)}`, which is no subgraph: it draws a phantom node",
                    )
                )
    problems += [
        finding("boundary-missing", f"R9 subgraph `{name}` has no house boundary line")
        for name in subgraphs
        if name not in styled
    ]
    return problems, allowed


def source_problems(
    block: Block,
    class_lines: frozenset[str],
    profile: Profile,
    object_names: frozenset[str] = frozenset(),
) -> list[str]:
    """Return what the diagram's text breaks in the standard, without rendering it.

    `object_names` are the L1 objects' class names, which a `:::` may apply
    with no class line of their own.

    A diagram with frontmatter is held to `profile`'s generated blocks instead
    of `class_lines`.
    """
    front, body = split_front(block.source)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    kind, direction = diagram_type(body)
    flow = kind in ("flowchart", "graph")
    house = front is not None
    if house and front != profile.fronts["flowchart" if flow else "other"]:
        return [
            finding(
                "frontmatter",
                f"R9 frontmatter that is not the {profile.name} block, byte for byte: `merrow diagram apply` sets it",
            )
        ]
    problems: list[str] = []
    house_lines: set[str] = set()
    house_classes = frozenset(profile.class_lines)
    if house and flow:
        class_lines = house_classes
        found, house_lines = _house_style_problems(lines, profile.boundaries)
        problems += found
    if flow:
        pairs = {
            match.groups()
            for line in lines
            if (match := _EDGE.match(_QUOTED.sub("", line)))
        }
        problems += [
            finding(
                "two-way",
                f"R4 arrows both ways between `{a}` and `{b}` lie on top of each other: split one box into an intake and a return box",
            )
            for a, b in sorted(pairs)
            if a < b and (b, a) in pairs
        ]
    if kind == "graph":
        problems.append(finding("graph-keyword", "R2 `graph`: write `flowchart`"))
    elif kind not in TYPES:
        problems.append(
            finding("type", f"`{kind}` is not one of the five diagram types")
        )
    if flow and direction not in ("LR", "TB"):
        problems.append(
            finding(
                "direction",
                f"R2 direction `{direction}`: `flowchart LR`, or `TB` for the stacked forms",
            )
        )
    two_rows = flow and not {a for a, _ in pairs} & {b for _, b in pairs}
    if flow and direction == "TB" and "direction LR" not in lines and not two_rows:
        problems.append(
            finding(
                "vertical-chain",
                "R2 a vertical chain: `flowchart LR`, stage subgraphs with `direction LR`,"
                " or TB for two rows, where no arrow leaves a box an arrow enters",
            )
        )
    if kind == "stateDiagram-v2" and "direction LR" not in lines:
        problems.append(
            finding("state-direction", "R2 a state diagram needs `direction LR`")
        )

    title = next((line for line in lines if line.startswith("accTitle:")), "")
    level = _TITLE.match(title)
    if not title:
        problems.append(finding("acc-title", "R7 no `accTitle`"))
    elif not level or level.group(1) not in LEVELS:
        problems.append(
            finding(
                "title-level", "R8 `accTitle` is not `L<n> <Level name> -- <scope>`"
            )
        )
    if not any(line.startswith("accDescr:") for line in lines):
        problems.append(finding("acc-descr", "R7 no `accDescr`"))

    bare = [
        _QUOTED.sub('""', line)
        for line in lines
        if not line.startswith(("accTitle:", "accDescr:")) and line not in house_lines
    ]
    if house and flow:
        bare = [_ROUNDED.sub('_[""]', line) for line in bare]
    if house and flow and profile.icon_node:
        bare = [_ICON_NODE.sub('_[""]', line) for line in bare]
    for pattern, what in _BANNED + (_FLOW_BANNED if flow else ()):
        if any(pattern.search(line) for line in bare):
            problems.append(finding("banned-syntax", f"{what} is not allowed"))
    if any(_ENTITY.search(line) for line in lines):
        problems.append(
            finding(
                "html-entity",
                "an HTML entity, which shows literally: write the character",
            )
        )
    labels = [text for line in lines for text in _QUOTED.findall(line)]
    if any(profile.label_styling.search(text) for text in labels):
        problems.append(
            finding(
                "label-styling",
                "R5 styling inside a label: colour and line come from the class lines",
            )
        )

    defined = [line for line in lines if line.startswith("classDef ")]
    if defined and kind in UNCOLOURED:
        problems.append(finding("uncoloured-type", f"R5 a `{kind}` takes no colour"))
    problems += [
        finding("class-line", f"R5 a class line differs from the standard: `{line}`")
        for line in defined
        if line not in class_lines
    ]
    names = {line.split()[1] for line in defined}
    if house and flow:
        missing = sorted(line.split()[1] for line in house_classes - set(defined))
        if missing:
            problems.append(
                finding(
                    "class-lines-incomplete",
                    f"R5 the house class lines are incomplete, missing: {', '.join(missing)}",
                )
            )
    elif flow and "default" not in names:
        problems.append(
            finding("default-class", "R5 the `default` class line is missing")
        )
    if kind == "stateDiagram-v2" and "default" in names:
        problems.append(
            finding(
                "state-default-class",
                "R5 a `stateDiagram-v2` takes no `default` class line: it fails to parse",
            )
        )
    colours = names - {"default", "group"}
    if len(colours) > MAX_COLOUR_CLASSES and not (house and flow):
        problems.append(
            finding(
                "colour-classes",
                f"R5 {len(colours)} colour classes, limit {MAX_COLOUR_CLASSES}",
            )
        )
    if flow or kind == "stateDiagram-v2":
        applied = {
            words[2]
            for line in lines
            if (words := line.split())[0] == "class" and len(words) == 3
        }
        applied |= {name for line in bare for name in _SHORTHAND.findall(line)}
        problems += [
            finding(
                "class-undefined",
                f"R5 class `{name}` is applied and its class line is missing",
            )
            for name in sorted(applied - names - object_names)
        ]
    if kind == "sequenceDiagram":
        if any(_SEQUENCE_COLOUR.match(line) for line in lines):
            problems.append(
                finding(
                    "sequence-colour",
                    "R5 a coloured `box` or `rect`: write `box Title` with no colour",
                )
            )
        people = {
            match.group(1) for line in lines if (match := _PARTICIPANT.match(line))
        }
        people |= {
            name
            for line in lines
            if (match := _MESSAGE.match(line))
            for name in match.groups()
        }
        if len(people) > MAX_PARTICIPANTS:
            problems.append(
                finding(
                    "participants",
                    f"{len(people)} participants, limit {MAX_PARTICIPANTS}",
                )
            )

    if block.intro and _ANNOUNCES.search(block.intro):
        problems.append(
            finding(
                "intro-announces",
                "R7 the intro announces the diagram: say what the picture cannot show",
            )
        )
    if block.caption is not None:
        if found := profile.caption_styling.search(block.caption):
            problems.append(
                finding(
                    "caption-styling",
                    f"R7 the caption names styling (`{found.group()}`), which goes stale when the profile changes",
                )
            )
        if not _CAPTION.match(block.caption):
            problems.append(
                finding(
                    "caption", "R7 no caption `*Figure N. <title>.*` under the diagram"
                )
            )
        elif level and level.group(1) != LEVELS[0] and not _UP.search(block.caption):
            problems.append(
                finding(
                    "caption-up",
                    "R8 the caption's `Up:` names no parent: a link, `top of <repo>.` or the parent's title",
                )
            )
    return problems


def layout_problems(
    result: dict, where: Destination, profile: Profile, landscape: bool = True
) -> list[str]:
    """Return what the rendered diagram breaks in the standard, from the page's measurements.

    The width, height and column are the destination's. The node and subgraph
    limits are the standard's unless the profile sets them, and a finding names
    the destination or profile that set its limit.
    ``landscape`` is False for the types that are not held to the proportion: sequence, ER and class.
    """
    if not result["ok"]:
        return [finding("parse", f"R10 does not parse: {result['error']}")]
    problems: list[str] = []
    width, height = result["width"], result["height"]
    page, limits = where.limits, profile.limits
    by_page, by_profile = f" (destination {where.name})", f" (profile {profile.name})"
    # A diagram wider than the column is scaled down to it, and its height with it.
    shown = round(height * min(1, page["column"] / max(width, 1)))
    if width > page["max_width"]:
        problems.append(
            finding("width", f"{width} px wide, limit {page['max_width']}{by_page}")
        )
    if shown > page["max_height"]:
        problems.append(
            finding(
                "height",
                f"{shown} px tall on the page, limit {page['max_height']}{by_page}",
            )
        )
    if landscape and width < MIN_RATIO * height:
        problems.append(
            finding(
                "landscape",
                f"R2 not landscape: width is {width / max(height, 1):.2f} x height, minimum {MIN_RATIO}",
            )
        )
    max_nodes = limits.get("nodes", MAX_NODES)
    max_groups = limits.get("subgraphs", MAX_SUBGRAPHS)
    if result["nodes"] > max_nodes:
        set_by = by_profile if "nodes" in limits else ""
        problems.append(
            finding("nodes", f"R3 {result['nodes']} nodes, limit {max_nodes}{set_by}")
        )
    if result["groups"] > max_groups:
        set_by = by_profile if "subgraphs" in limits else ""
        problems.append(
            finding(
                "subgraphs", f"{result['groups']} subgraphs, limit {max_groups}{set_by}"
            )
        )
    if result["edges"] > result["nodes"] + EXTRA_ARROWS:
        problems.append(
            finding(
                "arrows",
                f"{result['edges']} arrows on {result['nodes']} nodes, limit is nodes plus {EXTRA_ARROWS}",
            )
        )
    if result["busiest"] > MAX_NODE_ARROWS:
        problems.append(
            finding(
                "node-arrows",
                f"{result['busiest']} arrows on `{result['busiest_name']}`, limit {MAX_NODE_ARROWS}",
            )
        )
    problems += [
        finding("crossing", f"R4 crossing: {line}") for line in result["crossings"]
    ]
    problems += [
        finding("through-box", f"R4 line through a box: {line}")
        for line in result["through"]
    ]
    problems += [
        finding("overlap", f"R4 overlap: {line}") for line in result["overlaps"]
    ]
    problems += [
        finding("skip-arrow", f"skip arrow, it jumps a box between its ends: {line}")
        for line in result["skips"]
    ]
    if len(result["backward"]) > 1:
        problems.append(
            finding("back-arrows", "more than one arrow against the flow: ")
            + ", ".join(result["backward"])
        )
    elif result.get("solid_back"):
        problems.append(
            finding(
                "back-arrow",
                f"a solid arrow against the flow, the one feedback arrow is dotted: {result['solid_back'][0]}",
            )
        )
    problems += [
        finding("orphan", f"an orphan box, no arrow and no subgraph: {name}")
        for name in result.get("orphans", [])
    ]
    problems += [
        finding(
            "label-wrap",
            f"a label wraps past 2 lines or breaks a name mid-word: {name}",
        )
        for name in result.get("wrapped", [])
    ]
    problems += [
        finding("stray-mark", f"a mark drawn away from the diagram: {mark}")
        for mark in result.get("strays", [])
    ]
    return problems


@dataclass(frozen=True, slots=True)
class Alignment:
    """How far a rendered flowchart may stray from the standard's alignment rules, from ``lint.alignment``.

    Attributes:
        line_px: Centres on one rank's line differ by no more than this.
        row_px: Paired boxes in two neighbouring ranks differ by no more than this across the flow.
        size_share: Boxes in one rank differ in width and in height by no more than this share of the larger.
        fan_share: A fan's hub sits within this share of its own height (width, top-down) of its boxes' middle.
        port_px: Arrows on one side of a box attach this close to evenly spaced points round its middle.
    """

    line_px: float
    row_px: float
    size_share: float
    fan_share: float
    port_px: float


@dataclass(frozen=True, slots=True)
class Rank:
    """Boxes one step along the flow.

    Attributes:
        along: The axis the flow runs on: 0 for x, 1 for y.
        boxes: The boxes' indices, in order across the flow.
    """

    along: int
    boxes: list[int]


def _centre(box: Sequence[float]) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _side(box: Sequence[float], point: Sequence[float]) -> int:
    """Return the side of ``box`` nearest ``point``: 0 left, 1 top, 2 right, 3 bottom."""
    return min(range(4), key=lambda side: abs(point[side % 2] - box[side]))


def _ranks(
    boxes: Sequence[Mapping[str, Any]],
    links: Sequence[Mapping[str, Any]],
    direction: str,
) -> list[list[Rank]]:
    """Return each subgraph's ranks in flow order.

    A subgraph flows along the axis most of its own arrows run on, else the
    diagram's direction. A box joins a rank when its centre lies inside the
    rank's span along the flow.
    """
    found: list[list[Rank]] = []
    for group in sorted({box["group"] for box in boxes}):
        centres = {
            i: _centre(box["box"])
            for i, box in enumerate(boxes)
            if box["group"] == group
        }
        inner = [
            link for link in links if link["from"] in centres and link["to"] in centres
        ]
        steps = [
            (
                centres[link["to"]][0] - centres[link["from"]][0],
                centres[link["to"]][1] - centres[link["from"]][1],
            )
            for link in inner
        ]
        across = sum(abs(dx) >= abs(dy) for dx, dy in steps)
        along = (
            int(2 * across < len(steps))
            if steps
            else int(direction not in ("LR", "RL"))
        )
        ranks: list[list[int]] = []
        low, high = 0.0, -1.0
        for i in sorted(centres, key=lambda i: centres[i][along]):
            box = boxes[i]["box"]
            if not low <= centres[i][along] <= high:
                ranks.append([])
                low, high = box[along], box[along + 2]
            ranks[-1].append(i)
            low, high = min(low, box[along]), max(high, box[along + 2])
        found.append(
            [
                Rank(along, sorted(rank, key=lambda i: centres[i][1 - along]))
                for rank in ranks
            ]
        )
    return found


def _rank_problems(
    boxes: Sequence[Mapping[str, Any]], ranks: Sequence[Rank], limits: Alignment
) -> list[str]:
    """Return A1, A2 and A5 for one subgraph's ranks."""
    problems: list[str] = []
    name = [f"`{box['name']}`" for box in boxes]
    centre = [_centre(box["box"]) for box in boxes]
    size = [
        (box["box"][2] - box["box"][0], box["box"][3] - box["box"][1]) for box in boxes
    ]
    for rank, after in zip(ranks, [*ranks[1:], None], strict=True):
        along, members = rank.along, rank.boxes
        spread = max(centre[i][along] for i in members) - min(
            centre[i][along] for i in members
        )
        if spread > limits.line_px:
            problems.append(
                finding(
                    "rank-line",
                    f"A1 a rank off its line: {', '.join(name[i] for i in members)} centres "
                    f"{spread:.0f} px apart along the flow, limit {limits.line_px:g}",
                )
            )
        # An icon node's box holds its label, whose length sets the size.
        shaped = [i for i in members if not boxes[i]["icon"]]
        for axis, word in ((0, "width"), (1, "height")):
            sizes = [size[i][axis] for i in shaped]
            if len(sizes) > 1 and max(sizes) - min(sizes) > limits.size_share * max(
                sizes
            ):
                problems.append(
                    finding(
                        "same-size",
                        f"A2 one rank, {word}s differ: "
                        + ", ".join(f"{name[i]} {size[i][axis]:.0f}" for i in shaped)
                        + f" px, limit {limits.size_share:.0%}",
                    )
                )
        if after is None or len(after.boxes) != len(members):
            continue
        for i, j in zip(members, after.boxes, strict=True):
            gap = abs(centre[i][1 - along] - centre[j][1 - along])
            if gap > limits.row_px:
                problems.append(
                    finding(
                        "row-line",
                        f"A5 two ranks of {len(members)} out of line: {name[i]} and {name[j]} "
                        f"centres {gap:.0f} px apart, limit {limits.row_px:g}",
                    )
                )
    return problems


def _end_problems(
    boxes: Sequence[Mapping[str, Any]],
    links: Sequence[Mapping[str, Any]],
    limits: Alignment,
) -> list[str]:
    """Return A3 and A4: each box side two or more arrows attach to."""
    problems: list[str] = []
    name = [f"`{box['name']}`" for box in boxes]
    centre = [_centre(box["box"]) for box in boxes]
    size = [
        (box["box"][2] - box["box"][0], box["box"][3] - box["box"][1]) for box in boxes
    ]
    # Each arrow end by the box and side it attaches to, with the box and side at the other end.
    sides: dict[tuple[int, int], list[tuple[float, int, int]]] = {}
    for link in links:
        ends = ((link["from"], link["to"], 0), (link["to"], link["from"], 1))
        for this, other, at in ends if link["from"] != link["to"] else ():
            side = _side(boxes[this]["box"], link["ends"][at])
            facing = _side(boxes[other]["box"], link["ends"][1 - at])
            sides.setdefault((this, side), []).append(
                (link["ends"][at][(side + 1) % 2], other, facing)
            )
    for (this, side), ends in sides.items():
        if len(ends) < 2:
            continue
        cross = (side + 1) % 2
        middle = centre[this][cross]
        others = [other for _, other, _ in ends]
        # A pure fan: each box at the other end has no other arrow on the side facing this one.
        pure = len(set(others)) == len(others) and all(
            len(sides[(other, facing)]) == 1 for _, other, facing in ends
        )
        off = abs(sum(centre[other][cross] for other in others) / len(others) - middle)
        if pure and off > limits.fan_share * size[this][cross]:
            problems.append(
                finding(
                    "centred-fan",
                    f"A3 a fan off centre: {name[this]} sits {off:.0f} px from the middle of "
                    f"{', '.join(name[other] for other in others)}, limit "
                    f"{limits.fan_share:g} of its {('width', 'height')[cross]}",
                )
            )
        # An icon node's arrows end on the icon inside its box, so the box has no ports to measure.
        if boxes[this]["icon"]:
            continue
        # Merged arrows share one point, so ends within a pixel are one port.
        ports: list[float] = []
        for point in sorted(point for point, _, _ in ends):
            if not ports or point - ports[-1] > 1:
                ports.append(point)
        gaps = [
            later - earlier for earlier, later in zip(ports, ports[1:], strict=False)
        ]
        skew = max(
            abs(sum(ports) / len(ports) - middle),
            max(gaps, default=0) - min(gaps, default=0),
        )
        if skew > limits.port_px:
            problems.append(
                finding(
                    "even-ports",
                    f"A4 uneven arrows on the {('left', 'top', 'right', 'bottom')[side]} of "
                    f"{name[this]}: {skew:.0f} px off even spacing round its middle, "
                    f"limit {limits.port_px:g}",
                )
            )
    return problems


def implied_arrows(result: Mapping[str, Any]) -> list[str]:
    """Return each arrow a reader sees but the diagram doesn't have, as ``source -> target``.

    Arrows drawn on one line, as ``joins`` pairs them, make one track, and a
    track reads as an arrow from each of its sources to each of its targets.
    """
    arrows = [tuple(pair) for pair in result.get("arrows", [])]
    track = list(range(len(arrows)))

    def root(i: int) -> int:
        while track[i] != i:
            i = track[i]
        return i

    for i, j in result.get("joins", []):
        track[root(j)] = root(i)
    tracks: dict[int, list[tuple[str, ...]]] = {}
    for i, arrow in enumerate(arrows):
        tracks.setdefault(root(i), []).append(arrow)
    implied: list[str] = []
    for drawn in tracks.values():
        sources = dict.fromkeys(source for source, _ in drawn)
        targets = dict.fromkeys(target for _, target in drawn)
        implied += [
            f"{source} -> {target}"
            for source in sources
            for target in targets
            if source != target and (source, target) not in drawn
        ]
    return implied


def alignment(settings: Any) -> Alignment:
    """Return the alignment limits ``lint.alignment`` sets."""
    limits = settings.get("lint")["alignment"]
    return Alignment(
        **{item.name: float(limits[item.name]) for item in fields(Alignment)}
    )


def alignment_problems(
    result: Mapping[str, Any], direction: str, limits: Alignment
) -> list[str]:
    """Return the rendered flowchart's breaks of the standard's alignment rules A1 to A6.

    ``result`` carries the page's ``boxes``, ``links``, ``arrows`` and ``joins``. ``direction`` is the
    diagram's, which a subgraph flows along when it has no arrows of its own.
    """
    boxes, links = result.get("boxes", []), result.get("links", [])
    problems: list[str] = []
    for ranks in _ranks(boxes, links, direction):
        problems += _rank_problems(boxes, ranks, limits)
    problems += _end_problems(boxes, links, limits)
    return problems + [
        finding(
            "implied-arrow",
            f"A6 arrows drawn as one line read as {arrow}, an arrow the diagram doesn't have",
        )
        for arrow in implied_arrows(result)
    ]


# Runs in the page. Geometry comes from the laid-out SVG, so transforms and curves are already applied.
_MEASURE = r"""
window.measure = async (src, cfg, id, dir) => {
  mermaid.initialize(Object.assign({startOnLoad: false}, cfg, {securityLevel: 'strict'}));
  let out;
  try { out = await mermaid.render(id, src); }
  catch (e) { return {ok: false, error: String(e).replace(/\s+/g, ' ').slice(0, 300)}; }
  const host = document.getElementById('o');
  host.innerHTML = out.svg;
  const svg = host.querySelector('svg'), vb = svg.viewBox.baseVal;
  const corner = (el, m, x, y) => { const p = svg.createSVGPoint(); p.x = x; p.y = y; return p.matrixTransform(m); };
  const box = el => {
    const b = el.getBBox(), m = el.getCTM();
    const c = [corner(el, m, b.x, b.y), corner(el, m, b.x + b.width, b.y),
               corner(el, m, b.x, b.y + b.height), corner(el, m, b.x + b.width, b.y + b.height)];
    return {x0: Math.min(...c.map(p => p.x)), y0: Math.min(...c.map(p => p.y)),
            x1: Math.max(...c.map(p => p.x)), y1: Math.max(...c.map(p => p.y))};
  };
  const text = el => {
    // Text nodes joined by a space, because a <br/> in a label leaves none.
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), parts = [];
    while (walk.nextNode()) parts.push(walk.currentNode.nodeValue.trim());
    return parts.filter(Boolean).join(' ').replace(/\s+/g, ' ').slice(0, 40).trim();
  };
  const inside = (p, b, pad) => p[0] > b.x0 - pad && p[0] < b.x1 + pad && p[1] > b.y0 - pad && p[1] < b.y1 + pad;
  const gap = (p, b) => Math.hypot(Math.max(b.x0 - p[0], 0, p[0] - b.x1), Math.max(b.y0 - p[1], 0, p[1] - b.y1));
  const overlap = (a, b, pad) => a.x0 < b.x1 - pad && b.x0 < a.x1 - pad && a.y0 < b.y1 - pad && b.y0 < a.y1 - pad;
  const meet = (a, b, c, d) => {
    const r = [b[0] - a[0], b[1] - a[1]], s = [d[0] - c[0], d[1] - c[1]], den = r[0] * s[1] - r[1] * s[0];
    if (Math.abs(den) < 1e-9) return null;
    const t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den, u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den;
    // Half-open, so a crossing on a sampled point belongs to one segment, never to none.
    return t >= 0 && t < 1 && u >= 0 && u < 1 ? [a[0] + t * r[0], a[1] + t * r[1]] : null;
  };
  // Rendered lines are the distinct tops of a label's line boxes. Written lines are its <br/> count plus one.
  const lines = el => {
    const label = el.querySelector('.nodeLabel');
    if (!label) return [0, 0];
    const walk = document.createTreeWalker(label, NodeFilter.SHOW_TEXT), tops = [];
    while (walk.nextNode()) {
      const range = document.createRange();
      range.selectNodeContents(walk.currentNode);
      for (const r of range.getClientRects()) if (r.width > 0 && !tops.some(t => Math.abs(t - r.top) < 4)) tops.push(r.top);
    }
    return [tops.length, label.querySelectorAll('br').length + 1];
  };
  const nodes = [...svg.querySelectorAll('g.node, g.icon-shape')].map(el => ({name: text(el), b: box(el), lines: lines(el), icon: el.classList.contains('icon-shape')}));
  const groups = [...svg.querySelectorAll('g.cluster')].map(el => ({name: text(el) || '(group)', b: box(el), group: true}));
  const ends = nodes.concat(groups);
  const near = p => ends.reduce((best, n) => gap(p, n.b) + (n.group ? 6 : 0) < gap(p, best.b) + (best.group ? 6 : 0) ? n : best);
  const points = path => {
    const m = path.getCTM(), n = path.getTotalLength(), out = [];
    for (let d = 0; d <= n; d += 3) { const p = path.getPointAtLength(d).matrixTransform(m); out.push([p.x, p.y]); }
    const last = path.getPointAtLength(n).matrixTransform(m); out.push([last.x, last.y]);
    return out;
  };
  // A state diagram draws its transitions as `path.transition` between `g.node` states, so the flowchart checks read it too.
  const edges = ends.length ? [...svg.querySelectorAll('path.flowchart-link, path.transition')].map(el => {
    const p = points(el); return {p, from: near(p[0]), to: near(p[p.length - 1]), dotted: el.classList.contains('edge-pattern-dotted')};
  }).filter(e => e.p.length > 2) : [];
  const name = e => e.from.name + ' -> ' + e.to.name;
  const res = {ok: true, width: Math.round(vb.width), height: Math.round(vb.height), nodes: nodes.length,
               groups: groups.length, edges: edges.length, crossings: [], through: [], overlaps: [], backward: [],
               solid_back: [], skips: [], orphans: [], wrapped: [], boxes: [], links: [], arrows: [], joins: []};
  // Past the 2-line cap, or an identifier with no space broken mid-word, often at a hyphen.
  res.wrapped = nodes.filter(n => n.lines[0] > 2 || (n.lines[0] > n.lines[1] && !n.name.includes(' ')))
    .map(n => n.name + ' (' + n.lines[1] + ' written, ' + n.lines[0] + ' shown)');
  // A `~~~` link pins a box on purpose, so it counts against orphans and nothing else.
  const pins = ends.length ? [...svg.querySelectorAll('path.edge-thickness-invisible')].map(el => points(el)) : [];
  const touched = new Set(edges.flatMap(e => [e.from, e.to]).concat(pins.flatMap(p => [near(p[0]), near(p[p.length - 1])])));
  const flowchart = (svg.getAttribute('aria-roledescription') || '').startsWith('flowchart');
  const state = (svg.getAttribute('aria-roledescription') || '').startsWith('stateDiagram');
  if (flowchart) res.orphans = nodes.filter(n => !touched.has(n) && !groups.some(g => inside([(n.b.x0 + n.b.x1) / 2, (n.b.y0 + n.b.y1) / 2], g.b, 0))).map(n => n.name);
  // Box and arrow-end geometry for the alignment checks in Python. A box's group is the smallest subgraph round its centre.
  if (flowchart) {
    const tenth = v => Math.round(v * 10) / 10, area = b => (b.x1 - b.x0) * (b.y1 - b.y0);
    const home = n => groups.reduce((best, g, i) => inside([(n.b.x0 + n.b.x1) / 2, (n.b.y0 + n.b.y1) / 2], g.b, 0)
      && (best < 0 || area(g.b) < area(groups[best].b)) ? i : best, -1);
    res.boxes = nodes.map(n => ({name: n.name, box: [n.b.x0, n.b.y0, n.b.x1, n.b.y1].map(tenth), group: home(n), icon: n.icon}));
    res.links = edges.filter(e => !e.from.group && !e.to.group).map(e => ({from: nodes.indexOf(e.from), to: nodes.indexOf(e.to),
      ends: [e.p[0], e.p[e.p.length - 1]].map(p => p.map(tenth))}));
    // Two arrows drawn on one line: 3 or more of one's points, 3 px apart, lie on the other. A crossing shares one.
    const gapTo = (p, a, b) => {
      const dx = b[0] - a[0], dy = b[1] - a[1], len = dx * dx + dy * dy;
      const t = len ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len)) : 0;
      return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
    };
    const onLine = (p, q) => q.slice(1).some((b, k) => gapTo(p, q[k], b) <= 1.5);
    res.arrows = edges.map(e => [e.from.name, e.to.name]);
    for (let i = 0; i < edges.length; i++) for (let j = i + 1; j < edges.length; j++) {
      if (edges[i].p.filter(p => onLine(p, edges[j].p)).length >= 3) res.joins.push([i, j]);
    }
  }
  for (let i = 0; i < edges.length; i++) for (let j = i + 1; j < edges.length; j++) {
    const A = edges[i], B = edges[j];
    // Two arrows on one node meet at its border, which is no crossing.
    const shared = [A.from, A.to].filter(n => n === B.from || n === B.to);
    let hit = false;
    for (let a = 0; a < A.p.length - 1 && !hit; a++) for (let b = 0; b < B.p.length - 1 && !hit; b++) {
      const at = meet(A.p[a], A.p[a + 1], B.p[b], B.p[b + 1]);
      // 20 px, because two transitions into a state diagram's small end circle merge about 13 px out from it.
      hit = !!at && !shared.some(n => inside(at, n.b, 20));
    }
    if (hit) res.crossings.push(name(A) + '  x  ' + name(B));
  }
  for (const e of edges) for (const n of nodes) {
    if (n !== e.from && n !== e.to && e.p.some(p => inside(p, n.b, -3))) res.through.push(name(e) + '  through  ' + n.name);
  }
  // An autonumber badge is a 9 px circle drawn round its number at the message's start.
  const badge = el => { const b = box(el), x = (b.x0 + b.x1) / 2, y = (b.y0 + b.y1) / 2; return {x0: x - 9, y0: y - 9, x1: x + 9, y1: y + 9}; };
  const badges = [...svg.querySelectorAll('text.sequenceNumber')].map(el => ({name: 'badge ' + text(el), b: badge(el)}));
  const messages = [...svg.querySelectorAll('text.messageText')].filter(text).map(el => ({name: 'label "' + text(el) + '"', b: box(el)}));
  badges.forEach((one, i) => {
    for (const other of badges.slice(i + 1)) if (overlap(one.b, other.b, 1)) res.overlaps.push(one.name + '  on  ' + other.name);
    for (const m of messages) if (overlap(one.b, m.b, 1)) res.overlaps.push(one.name + '  on  ' + m.name);
  });
  const labels = [...svg.querySelectorAll('g.edgeLabel')].filter(text).map(el => ({name: 'label "' + text(el) + '"', b: box(el)}));
  labels.forEach((label, i) => {
    for (const other of labels.slice(i + 1)) if (overlap(label.b, other.b, 1)) res.overlaps.push(label.name + '  on  ' + other.name);
    for (const n of nodes) if (overlap(label.b, n.b, 2)) res.overlaps.push(label.name + '  on box  ' + n.name);
  });
  for (const e of edges) {
    const a = e.p[0], z = e.p[e.p.length - 1];
    // In a top-down chart a stage runs left to right, so back is up without moving right, or left along a row.
    const dx = z[0] - a[0], dy = z[1] - a[1];
    const back = dir === 'LR' || state ? dx < -20 : (dy < -20 && dx <= 20) || (dx < -20 && Math.abs(dy) <= 20);
    // A state machine loops by design, so its back transitions are neither counted nor skips.
    if (back && state) continue;
    if (back) res.backward.push(name(e));
    if (back && !e.dotted) res.solid_back.push(name(e));
    // A box whose whole column lies between the two ends is a column the arrow jumps. Inside a
    // left-to-right stage of a top-down chart the columns are the stage's own, so the box shares the row.
    const across = dir === 'LR' || Math.abs(dx) > Math.abs(dy);
    const lo = across ? e.from.b.x1 : e.from.b.y1, hi = across ? e.to.b.x0 : e.to.b.y0;
    const top = Math.min(e.from.b.y0, e.to.b.y0), bottom = Math.max(e.from.b.y1, e.to.b.y1);
    const row = n => dir === 'LR' || !across || (n.b.y0 < bottom && n.b.y1 > top);
    const jumped = n => (across ? n.b.x0 > lo && n.b.x1 < hi : n.b.y0 > lo && n.b.y1 < hi) && row(n);
    // The one dotted feedback arrow runs back across the columns by design.
    if (!(back && e.dotted) && nodes.some(n => n !== e.from && n !== e.to && jumped(n))) res.skips.push(name(e));
  }
  // A painted mark away from the drawing: a blank arrow label, a label never moved off the origin, or
  // anything clear of every box, subgraph, arrow and the title. Positions are px from the diagram's top-left.
  res.strays = [];
  if (ends.length) {
    const at = svg.getBoundingClientRect(), rect = el => el.getBoundingClientRect();
    const drawn = 'g.node, g.icon-shape, g.cluster, path.flowchart-link, path.transition, text.flowchartTitleText, text.statediagramTitleText';
    const parts = [...svg.querySelectorAll(drawn)].map(rect);
    const hull = {x0: Math.min(...parts.map(r => r.left)) - 4, y0: Math.min(...parts.map(r => r.top)) - 4,
                  x1: Math.max(...parts.map(r => r.right)) + 4, y1: Math.max(...parts.map(r => r.bottom)) + 4};
    const seen = c => !!c && c !== 'none' && c !== 'transparent' && !/rgba\([^)]*,\s*0\)$/.test(c);
    const painted = el => {
      const s = getComputedStyle(el), r = rect(el);
      if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity === 0 || r.width + r.height === 0) return false;
      if (el instanceof SVGElement) return el.tagName === 'text' ? !!el.textContent.trim() : seen(s.fill) || (seen(s.stroke) && parseFloat(s.strokeWidth) > 0);
      const own = [...el.childNodes].some(n => n.nodeType === 3 && n.nodeValue.trim());
      return r.width * r.height > 0 && (own || seen(s.backgroundColor) || (parseFloat(s.borderTopWidth) > 0 && seen(s.borderTopColor)));
    };
    const marks = new Map();
    for (const el of svg.querySelectorAll('rect, path, polygon, circle, ellipse, line, polyline, text, foreignObject *')) {
      if (el.closest('defs, marker, style, title, desc') || !painted(el)) continue;
      const owner = el.closest('g.edgeLabel, g.node, g.icon-shape, g.cluster') || el, r = rect(el);
      const label = owner.matches('g.edgeLabel'), words = text(owner);
      const clear = r.right < hull.x0 || r.left > hull.x1 || r.bottom < hull.y0 || r.top > hull.y1;
      const why = label && !words ? 'a blank arrow label'
        : label && !owner.getAttribute('transform') ? 'arrow label "' + words + '" left at the origin'
        : clear ? (words ? '"' + words + '"' : 'a ' + el.tagName) + ' clear of the drawing' : '';
      if (why && !marks.has(owner)) marks.set(owner, why + ' at ' + Math.round(r.left - at.left) + ', ' + Math.round(r.top - at.top));
    }
    res.strays = [...marks.values()];
  }
  const counts = ends.map(n => edges.filter(e => e.from === n || e.to === n).length);
  res.busiest = Math.max(0, ...counts);
  res.busiest_name = res.busiest ? ends[counts.indexOf(res.busiest)].name : '';
  return res;
};
"""


def mermaid_version() -> str:
    """Return the Mermaid version merrow's npm lock pins."""
    return pinned.version(config.load())


def render(
    blocks: list[Block],
    library: Path,
    column: int,
    settings: Any,
    png: Path | None = None,
) -> list[dict]:
    """Lay each diagram out in a ``column`` px page and return its measurements, with screenshots under ``png``."""
    # Imported here so the source pass runs on a host without playwright.
    from playwright.sync_api import sync_playwright

    results: list[dict] = []
    if not blocks:
        return results
    with sync_playwright() as driver:
        browser = launch(driver, settings)
        page = browser.new_page(viewport={"width": column + 40, "height": 700})
        offline(page)
        page.set_content(
            f'<!doctype html><div id="o" style="width:{column}px;padding:16px"></div>'
        )
        page.add_script_tag(path=str(library))
        page.add_script_tag(content=_MEASURE)
        for number, block in enumerate(blocks):
            direction = diagram_type(block.source)[1]
            for canvas, (theme, background) in (
                CANVASES.items() if png else [("light", CANVASES["light"])]
            ):
                page.evaluate(
                    "colour => { document.body.style.background = colour; }", background
                )
                call = [block.source, {"theme": theme}, f"d{number}{canvas}", direction]
                result = page.evaluate("args => window.measure(...args)", call)
                if png and result["ok"]:
                    png.mkdir(parents=True, exist_ok=True)
                    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", block.name)
                    page.locator("#o").screenshot(
                        path=str(png / f"{stem}-{canvas}.png")
                    )
            results.append(result)
        browser.close()
    return results


def _profile_of(
    block: Block, settings: Any, default: Profile, loaded: dict[str, Profile | None]
) -> Profile:
    """Return the profile whose frontmatter the diagram carries, else `default`.

    A profile that can't load here, such as one whose pack isn't built, is skipped.
    `loaded` caches each profile by name across a run.
    """
    front = split_front(block.source)[0]
    if front is None or front in default.fronts.values():
        return default
    for name in settings.get("profiles") or {}:
        if name not in loaded:
            try:
                loaded[name] = load(settings, name)
            except ProfileError, FileNotFoundError:
                loaded[name] = None
        candidate = loaded[name]
        if candidate and front in candidate.fronts.values():
            return candidate
    return default


def main(argv: list[str] | None = None) -> int:
    """Check every diagram in the files named, print one verdict a diagram, and return the exit code."""
    parser = argparse.ArgumentParser(
        description="Check Mermaid diagrams against the diagrams standard."
    )
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument(
        "--no-render", action="store_true", help="source pass only, no browser"
    )
    parser.add_argument(
        "--png",
        type=Path,
        help="save a light and a dark screenshot of each diagram here",
    )
    parser.add_argument(
        "--mermaid",
        type=Path,
        help="a local mermaid.min.js (default: the version merrow pins)",
    )
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument(
        "--profile", default="", help="profile, default the configured one"
    )
    parser.add_argument(
        "--destination", default="", help="destination, default the configured one"
    )
    args = parser.parse_args(argv)

    blocks: list[Block] = []
    page_level: list[str] = []
    for path in args.files:
        try:
            found, problems = page_blocks(path)
        except OSError as error:
            print(f"merrow: {path}: {error.strerror or error}", file=sys.stderr)
            return 2
        blocks += found
        page_level += problems
    settings = config.load()
    where = destination.load(settings, args.destination or None)
    default = load(settings, args.profile or None)
    loaded: dict[str, Profile | None] = {}
    chosen = (
        [default] * len(blocks)
        if args.profile
        else [_profile_of(block, settings, default, loaded) for block in blocks]
    )
    measured: list[dict | None] = [None] * len(blocks)
    how = "source only, not rendered"
    if not args.no_render:
        script = args.mermaid or pinned.path(settings)
        column = where.limits["column"]
        measured[:] = render(blocks, script, column, settings, args.png)
        how = (
            f"rendered with {args.mermaid.name}"
            if args.mermaid
            else f"rendered with Mermaid {mermaid_version()}"
        )

    patterns = [re.compile(p) for p in settings.get("lint")["icon_refs"]]
    known = icons.known_keys(config.pack_files(settings).values())
    object_names = frozenset(by_class_name(library(settings)))
    aligned = alignment(settings)
    report: list[Verdict] = []
    for block, result, profile in zip(blocks, measured, chosen, strict=True):
        problems = source_problems(block, CLASS_LINES, profile, object_names)
        has_icon = any(pattern.search(block.source) for pattern in patterns)
        # A block with a caption is a fence on a Markdown page, not a `.mmd` file.
        if block.caption is not None and where.images(has_icon):
            why = (
                "a Mermaid fence: this destination draws no Mermaid"
                if where.mermaid == "none"
                else "an icon node in a fence: this page's renderer loads no icon pack"
            )
            problems.append(
                finding(
                    "fence",
                    f"R1 {why}, so publish the SVGs `merrow graph render` writes "
                    f"(destination {where.name})",
                )
            )
        problems += [
            finding(
                "icon-pack",
                f"icon {key} is in no built pack: run `merrow pack build` for its source",
            )
            for key in icons.unresolved(block.source, patterns, known)
        ]
        if result:
            kind, direction = diagram_type(block.source)
            problems += layout_problems(result, where, profile, kind in _LANDSCAPE)
            problems += alignment_problems(result, direction, aligned)
        kept = unwaived(problems, profile.waive)
        warned = [problem for problem in kept if finding_id(problem) in profile.warn]
        report.append(Verdict(block.name, unwaived(kept, profile.warn), result, warned))
    if args.json:
        print(
            json.dumps(
                {
                    "how": how,
                    "destination": where.name,
                    "page": page_level,
                    "diagrams": [asdict(entry) for entry in report],
                },
                indent=1,
            )
        )
    else:
        for line in page_level:
            print(f"FAIL  {line}")
        for entry in report:
            print(entry.line())
            for problem in entry.problems:
                print(f"        {problem}")
            for warning in entry.warnings:
                print(f"        warn {warning}")
        failed = sum(bool(entry.problems) for entry in report)
        warns = sum(bool(entry.warnings) for entry in report)
        print(
            f"{len(report)} diagram(s), {failed} failing, {warns} warned, "
            f"{len(page_level)} page finding(s) ({how})"
        )
    return 1 if page_level or any(entry.problems for entry in report) else 0


if __name__ == "__main__":
    sys.exit(main())
