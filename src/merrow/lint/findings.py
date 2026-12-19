"""Lint finding ids: the name each finding prints first, which a profile waives it by."""

from collections.abc import Collection, Iterable

IDS = frozenset(
    {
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
