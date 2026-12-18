"""Chart files in, SVGs, PNGs and lint findings out: the steps `merrow chart` runs."""

import html
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from merrow.chart import build, data, lint, model, theme
from merrow.chart.draw import drawing
from merrow.destination import Destination

DATA_SUFFIXES = (".tsv",)


def load(
    path: Path, settings: Any, flags: Mapping[str, str] | None = None
) -> list[build.Drawn]:
    """Return the charts a chart file draws, or a TSV drawn with `flags` as its chart file.

    `flags` holds the chart fields a bare data file takes from the command line:
    `kind`, `title` and `conclusion`.

    Raises:
        ChartError: The chart file is wrong, or its data can't be drawn.
        DataError: The data file can't be read as rows.
        OSError: A file can't be read.
    """
    if path.suffix.lower() in DATA_SUFFIXES:
        fields = {key: value for key, value in (flags or {}).items() if value}
        chart = model.parse({"kind": "dot", **fields, "data": path.name}, str(path))
    else:
        chart = model.read(path)
    table = data.read(path.parent / chart.data)
    spread = float(settings.get("chart")["lint"]["log_spread"])
    return build.build(chart, table, path.stem, spread)


def picture(name: str, conclusion: str, themes: Sequence[str]) -> str:
    """Return the `<picture>` block that puts a chart's SVGs on a page, the light one as the `<img>`."""
    light = themes[0]
    dark = next((t for t in themes if t != light), "")
    lines = ["<picture>"]
    if dark:
        lines.append(
            f'  <source media="(prefers-color-scheme: dark)" srcset="{name}-{dark}.svg">'
        )
    alt = html.escape(conclusion, quote=True)
    lines += [f'  <img alt="{alt}" src="{name}-{light}.svg">', "</picture>"]
    return "\n".join(lines)


def render(
    charts: Sequence[build.Drawn],
    out_dir: Path | None,
    settings: Any,
    target: Destination,
    profile_name: str | None = None,
    png: bool | None = None,
) -> list[dict[str, Any]]:
    """Draw each chart in each theme of the destination and return a report a drawing.

    With `out_dir` it writes `<name>-<theme>.svg`, and PNGs when `png` or the
    destination asks. With none it only measures, for lint.

    Raises:
        ChartRenderError: Vega failed on a chart.
        ProfileError: The profile, or a token it names, isn't defined.
        KeyError: The profile has no `chart` token a chart needs.
    """
    options = target.chart
    scale = float(options.get("scale", 1))
    looks = {
        name: theme.load(settings, name, look, target.themes, profile_name, scale)
        for name, look in target.themes.items()
    }
    shoot = bool(options.get("png")) if png is None else png
    limits = settings.get("chart")["lint"]
    reports = []
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
    with drawing(settings) as drawer:
        for drawn in charts:
            for name, shown in looks.items():
                svg, boxes, spec = drawer.svg(drawn, shown.values)
                found = lint.check(
                    drawn,
                    svg,
                    boxes,
                    spec,
                    shown,
                    limits,
                    int(options.get("max_rows", 0)),
                )
                report: dict[str, Any] = {"chart": drawn.name, "theme": name}
                if out_dir is not None:
                    target_svg = out_dir / f"{drawn.name}-{name}.svg"
                    target_svg.write_text(svg, encoding="utf-8", newline="\n")
                    report["svg"] = str(target_svg)
                    pngs = []
                    for each in options.get("png_scales", [2]) if shoot else []:
                        suffix = (
                            ""
                            if len(options.get("png_scales", [2])) == 1
                            else f"@{each}x"
                        )
                        path = out_dir / f"{drawn.name}-{name}{suffix}.png"
                        drawer.png(
                            svg,
                            path,
                            shown.values["canvas"],
                            float(each),
                            options.get("frame"),
                        )
                        pngs.append(str(path))
                    if pngs:
                        report["png"] = pngs
                report |= {"browser": drawer.browser, "findings": found}
                if drawn.skipped:
                    report["skipped"] = drawn.skipped
                reports.append(report)
    return reports
