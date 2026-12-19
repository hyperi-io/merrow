"""Chart lint: what a rendered chart must hold, measured on its data, its theme and its laid-out text."""

from collections.abc import Mapping, Sequence
from typing import Any

from merrow.chart.build import Drawn
from merrow.chart.theme import Theme
from merrow.colour import TEXT_FLOOR, contrast
from merrow.lint.findings import finding

type Box = Mapping[str, Any]


def _overlap(one: Box, other: Box, slack: float) -> bool:
    """Return whether two boxes share more than `slack` px each way."""
    across = min(one["x"] + one["w"], other["x"] + other["w"]) - max(
        one["x"], other["x"]
    )
    down = min(one["y"] + one["h"], other["y"] + other["h"]) - max(one["y"], other["y"])
    return across > slack and down > slack


def _text_problems(boxes: Mapping[str, Any], slack: float) -> list[str]:
    """Return the findings on laid-out text: truncated, outside the canvas, or on a dot or another label."""
    problems = []
    texts = [t for t in boxes["texts"] if not t["halo"] and t["text"].strip()]
    width, height = boxes["width"], boxes["height"]
    for text in texts:
        if text["text"].endswith("\u2026"):
            problems.append(
                finding("chart-truncated", f"{text['text']!r} is cut short")
            )
        outside = (
            text["x"] < -0.5
            or text["y"] < -0.5
            or text["x"] + text["w"] > width + 0.5
            or text["y"] + text["h"] > height + 0.5
        )
        if outside:
            problems.append(
                finding("chart-outside", f"{text['text']!r} runs off the canvas")
            )
        if any(_overlap(text, dot, slack) for dot in boxes["dots"]):
            problems.append(finding("chart-overlap", f"{text['text']!r} sits on a dot"))
    for i, text in enumerate(texts):
        for other in texts[i + 1 :]:
            if _overlap(text, other, slack):
                problems.append(
                    finding(
                        "chart-overlap",
                        f"{text['text']!r} and {other['text']!r} overlap",
                    )
                )
    return problems


def _cell_problems(spec: Mapping[str, Any], theme: Theme) -> list[str]:
    """Return a heatmap's cells whose text is under the text floor on its fill."""
    problems = []
    for row in spec.get("rows", []):
        for text, fill, ink in zip(
            row.get("texts", []),
            row.get("fills", []),
            row.get("inks", []),
            strict=False,
        ):
            got = contrast(ink, fill)
            if got < TEXT_FLOOR:
                problems.append(
                    finding(
                        "chart-contrast",
                        f"{theme.name}: {row['label']} {text} is {got:.2f}:1 on {fill}",
                    )
                )
    return problems


def check(
    drawn: Drawn,
    svg: str,
    boxes: Mapping[str, Any],
    spec: Mapping[str, Any],
    theme: Theme,
    limits: Mapping[str, Any],
    max_rows: int = 0,
) -> list[str]:
    """Return every finding on one rendered chart in one theme.

    `limits` is `chart.lint` from the settings, and `max_rows` the destination's
    row limit, 0 for none.
    """
    problems = list(theme.problems)
    problems += _text_problems(boxes, float(limits["overlap_px"]))
    problems += _cell_problems(spec, theme)
    values: Sequence[float] = [v for v in drawn.values if v > 0]
    spread = max(values) / min(values) if values else 1.0
    if drawn.kind != "heat" and not drawn.log and spread > float(limits["log_spread"]):
        problems.append(
            finding(
                "chart-log-axis",
                f"values spread {spread:.0f}x on a linear axis: set `scale: log`",
            )
        )
    if drawn.needs_parity:
        problems.append(
            finding("chart-parity", "ratios fall both sides of 1 with no parity rule")
        )
    size = len(svg.encode("utf-8"))
    if size > int(limits["max_bytes"]):
        problems.append(
            finding("chart-size", f"{size} bytes, over {limits['max_bytes']}: cut rows")
        )
    if not drawn.conclusion.strip():
        problems.append(finding("chart-alt", "no `conclusion`: the alt text is empty"))
    if max_rows and drawn.rows > max_rows:
        problems.append(
            finding(
                "chart-rows",
                f"{drawn.rows} rows, over {max_rows} here: split it or keep the top rows",
            )
        )
    return problems
