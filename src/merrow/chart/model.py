"""The chart file: which data file a chart draws, its kind, its words and how rows become marks.

The data file stays plain data, so one TSV feeds several charts.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ChartError(ValueError):
    """A chart file can't be read, or names a field its kind doesn't take."""


class _Strict(BaseModel):
    # A field the model doesn't know is an error, so a misspelt key never vanishes.
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class Choose(_Strict):
    """Which of a subject's rows to take.

    Attributes:
        where: Column to regex: a row is a candidate when each regex is found in its cell.
        take: The candidate to take: the first in file order, or the lowest or highest value.
    """

    where: dict[str, str] = Field(default_factory=dict)
    take: Literal["first", "min", "max"] = "first"


class Shorten(_Strict):
    """A regex replacement that makes `{short}` from the baseline, such as dropping versions.

    Attributes:
        pattern: The regex to replace.
        replace: What replaces each match.
    """

    pattern: str
    replace: str = ""


class Note(_Strict):
    """A word over the first row naming what a dumbbell end means.

    Attributes:
        at: The end it labels: `from`, `to` or `ref`.
        text: The word.
        ink: Draw it in ink, for the end the title is about, else muted.
    """

    at: Literal["from", "to", "ref"]
    text: str
    ink: bool = False


class Legend(_Strict):
    """A name for each series a dot plot draws. An unnamed series stays out of the key.

    Attributes:
        filled: Rows `filled` picks, or every row when it's unset.
        hollow: The other rows.
        loss: Rows on the wrong side of parity.
    """

    filled: str = ""
    hollow: str = ""
    loss: str = ""


class Chart(_Strict):
    """One chart file.

    Attributes:
        kind: `dot` (a dot a row on a value axis), `dumbbell` (a from and a to
            a row) or `heat` (a grid of cells coloured by value).
        data: The data file, relative to the chart file.
        title: The finding, as a sentence. `{wins}`, `{losses}`, `{level}`,
            `{total}`, `{wins_of_total}`, `{min}`, `{max}`, `{drop_min}`,
            `{drop_max}`, `{panel}`, and in a dot plot `{lows}` and
            `{low_names}` (rows whose range falls under parity, and those
            alternatives) fill from the data.
        subtitle: The measure, unit and scale. A newline starts a second line.
        conclusion: The alt text: what the chart shows and its conclusion.
        axis: The value axis title.
        where: Keep only rows whose cells match: column to regex.
        value: The column holding each row's value.
        scale: `log`, `linear`, or `auto` for log once values spread past the lint's limit.
        domain: The value axis's ends. Default from the data.
        ticks: The value axis's tick values. Default from the domain.
        suffix: After each tick label. Default `x` for a ratio, else the unit.
        format: A Python format spec for value labels, such as `,.0f`. Default
            a ratio's `2.3x` form, else 3 significant figures.
        parity: The value where neither side wins, ruled across the plot.
            Default 1 for a ratio, `none` for no rule.
        better: Which side of parity, or of a dumbbell's `from`, is a win.
        level: A value this share of parity away from it is level, neither win nor loss.
        divide: Per subject, the rows every other row is divided by, then dropped.
        pivot: Make one row a subject, each value of this column a column.
        pick: Per subject, the row drawn as the dot. Unset draws every row.
        range: Behind a picked dot, a faint bar over every row of its subject.
        range_high: The bar's high end label, `{hi}`, when it's past 2.2 times the dot.
        range_low: The bar's low end label, `{lo}` and `{lo_short}`, when it's under parity.
        filled: The rows drawn filled, the first match a subject. The rest are hollow.
        group: Rows sharing this column sit together under one label, a gap between groups.
        split: One chart a value of this column, on one shared axis: small multiples.
        panels: A split panel's title by value. Order here is panel order.
        label: A row's first line, a format string over its cells.
        sub: A row's second line, muted.
        shorten: Makes `{short}` from the baseline.
        legend: Series names. Unset names draw no key.
        stems: A line from parity to each dot.
        sort: `value` sorts by value, highest first, `file` keeps file order.
        across: A dumbbell's or heatmap's column whose values become its ends or columns.
        from_: The `across` value a dumbbell starts at, `from` in the file.
        to: The `across` value it ends at.
        ref: An `across` value drawn as a reference tick.
        notes: Words over the first row naming the ends.
        columns: A heatmap's columns in order. Default file order.
        column_labels: A heatmap's column headings, one a column.
        stops: A heatmap's colour stops: a value, then a chart colour such as
            `wash` or `warm-high`.
    """

    kind: Literal["dot", "dumbbell", "heat"]
    data: str
    title: str = ""
    subtitle: str = ""
    conclusion: str
    axis: str = ""
    where: dict[str, str] = Field(default_factory=dict)
    value: str = "value"
    scale: Literal["auto", "log", "linear"] = "auto"
    domain: tuple[float, float] | None = None
    ticks: list[float] | None = None
    suffix: str | None = None
    format: str = ""
    parity: float | Literal["none"] | None = None
    better: Literal["higher", "lower"] = "higher"
    level: float = 0.0
    divide: Choose | None = None
    pivot: str = ""
    pick: Choose | None = None
    range: bool = False
    range_high: str = ""
    range_low: str = ""
    filled: dict[str, str] | None = None
    group: str = ""
    split: str = ""
    panels: dict[str, str] = Field(default_factory=dict)
    label: str = "{subject}"
    sub: str = ""
    shorten: Shorten | None = None
    legend: Legend = Field(default_factory=Legend)
    stems: bool = True
    sort: Literal["value", "file"] = "value"
    across: str = "baseline"
    from_: str = Field("", alias="from")
    to: str = ""
    ref: str = ""
    notes: list[Note] = Field(default_factory=list)
    columns: list[str] | None = None
    column_labels: list[str] | None = None
    stops: list[tuple[float, str]] = Field(default_factory=list)


def schema() -> dict[str, Any]:
    """Return the chart file's JSON Schema."""
    return Chart.model_json_schema(by_alias=True)


def parse(fields: Mapping[str, Any], where: str) -> Chart:
    """Return a chart from its fields, `where` naming it in an error.

    Raises:
        ChartError: A field is unknown, missing or the wrong type.
    """
    try:
        return Chart.model_validate(fields)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in found['loc']) or 'file'}: {found['msg']}"
            for found in error.errors()
        )
        raise ChartError(f"{where}: {problems}") from None


def read(path: Path) -> Chart:
    """Return a YAML or JSON chart file.

    Raises:
        ChartError: It isn't a mapping, or a field is wrong.
        OSError: It can't be read.
    """
    text = path.read_text(encoding="utf-8")
    try:
        loaded = (
            json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
        )
    except (json.JSONDecodeError, yaml.YAMLError) as error:
        raise ChartError(f"{path}: {error}") from None
    if not isinstance(loaded, Mapping):
        raise ChartError(f"{path}: a chart file is a mapping of fields")
    return parse(loaded, str(path))
