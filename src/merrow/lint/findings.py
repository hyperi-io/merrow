"""Lint finding ids: the name each finding prints first, which a profile waives it by."""

import re
from collections.abc import Collection, Iterable

IDS = frozenset(
    {
        "accept",
        "acc-descr",
        "acc-title",
        "arrows",
        "back-arrow",
        "back-arrows",
        "banned-syntax",
        "boundary-missing",
        "boundary-phantom",
        "bytes",
        "caption",
        "caption-styling",
        "caption-up",
        "centred-fan",
        "chart-alt",
        "chart-contrast",
        "chart-log-axis",
        "chart-outside",
        "chart-overlap",
        "chart-parity",
        "chart-rows",
        "chart-size",
        "chart-truncated",
        "class-line",
        "class-lines-incomplete",
        "class-undefined",
        "colour-classes",
        "columns",
        "crossing",
        "default-class",
        "direction",
        "even-ports",
        "fence",
        "figure-numbers",
        "frontmatter",
        "graph-keyword",
        "h1-anchor",
        "height",
        "html-entity",
        "icon-pack",
        "id-scope",
        "implied-arrow",
        "intro-announces",
        "label-styling",
        "label-wrap",
        "motion",
        "loose-end",
        "landscape",
        "node-arrows",
        "nesting",
        "nodes",
        "orphan",
        "overlap",
        "parse",
        "participants",
        "rank-line",
        "row-line",
        "same-size",
        "sequence-colour",
        "skip-arrow",
        "stale",
        "state-default-class",
        "state-direction",
        "stray-mark",
        "subgraphs",
        "text-diagram",
        "through-box",
        "title-level",
        "two-way",
        "type",
        "uncoloured-type",
        "vertical-chain",
        "width",
    }
)


# Findings on the page, not on one diagram, so no diagram's profile waives them.
PAGE_IDS = frozenset({"figure-numbers", "h1-anchor", "text-diagram"})


def finding(key: str, text: str) -> str:
    """Return a finding as lint prints it: `[id] text`.

    Raises:
        KeyError: The id isn't in `IDS`.
    """
    if key not in IDS:
        raise KeyError(key)
    return f"[{key}] {text}"


def finding_id(problem: str) -> str:
    """Return the id a finding prints first."""
    return problem[1 : problem.find("]")]


def unwaived(problems: Iterable[str], waive: Collection[str]) -> list[str]:
    """Return the findings whose id isn't in `waive`."""
    return [problem for problem in problems if finding_id(problem) not in waive]


ACCEPT = "%% merrow: accept"
_MARKER = re.compile(r"^\s*%%\s*merrow:\s*accept\b(.*)$")
_BODY = re.compile(r"^\s*([a-z0-9-]+(?:\s*,\s*[a-z0-9-]+)*)\s+--\s+(\S.*)$")


def marker(keys: Iterable[str], reason: str) -> str:
    """Return the accept line for `keys`, with the reason on one line."""
    return f"{ACCEPT} {', '.join(keys)} -- {' '.join(reason.split())}"


def accepted(
    source: str, problems: Iterable[str], rendered: bool
) -> tuple[list[str], list[str]]:
    """Split `problems` by the diagram's `%% merrow: accept <id>, ... -- <reason>` lines.

    Returns the findings left and each accepted one with its reason. A marker
    with no reason, an id lint doesn't have, a page id, or, once rendered, an
    id that no longer fires is a finding itself.
    """
    reasons: dict[str, str] = {}
    left: list[str] = []
    for line in source.splitlines():
        if not (marker := _MARKER.match(line)):
            continue
        body = _BODY.match(marker.group(1))
        if body is None:
            left.append(
                finding(
                    "accept", f"`{line.strip()}` is not `{ACCEPT} <id> -- <reason>`"
                )
            )
            continue
        for key in (part.strip() for part in body.group(1).split(",")):
            if key not in IDS or key in PAGE_IDS or key == "accept":
                left.append(
                    finding("accept", f"`{key}` is no finding a diagram accepts")
                )
            else:
                reasons[key] = body.group(2).strip()
    kept: list[str] = []
    fired: set[str] = set()
    for problem in problems:
        key = finding_id(problem)
        if key in reasons:
            fired.add(key)
            kept.append(f"{problem} (accepted: {reasons[key]})")
        else:
            left.append(problem)
    if rendered:
        left += [
            finding("accept", f"`{key}` matches no finding: drop it from the marker")
            for key in sorted(reasons.keys() - fired)
        ]
    return left, kept
