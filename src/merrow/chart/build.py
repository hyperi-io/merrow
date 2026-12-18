"""A chart file's rows turned into the marks its kind draws: filtered, divided, picked, labelled and counted."""

import math
import re
import string
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from merrow.chart.data import Table, number
from merrow.chart.model import Chart, ChartError, Choose

# Log ticks run 1, 2, 5 a decade.
_STEPS = (1.0, 2.0, 5.0)
# A range's high end is labelled once it reaches this many times its dot.
_HIGH_LABEL = 2.2


@dataclass(frozen=True, slots=True)
class Drawn:
    """One chart ready to draw.

    Attributes:
        name: Its output stem.
        kind: The kind that draws it.
        spec: What the kind's drawing function takes, theme-free.
        conclusion: Its alt text.
        skipped: Rows it couldn't plot, each with the reason.
        values: Every value it plots, for the lint.
        log: Whether its value axis is log.
        needs_parity: A ratio chart's values fall on both sides of 1 with no parity rule.
        rows: How many rows it draws.
    """

    name: str
    kind: str
    spec: dict[str, Any]
    conclusion: str
    skipped: list[str] = field(default_factory=list)
    values: list[float] = field(default_factory=list)
    log: bool = False
    needs_parity: bool = False
    rows: int = 0


class _Fields(string.Formatter):
    """Format a template over a row's cells, refusing attribute and index access."""

    def get_field(self, field_name: str, args: Any, kwargs: Any) -> tuple[Any, str]:
        if any(mark in field_name for mark in ".["):
            raise ChartError(f"template field {{{field_name}}}: a plain column name")
        if field_name not in kwargs:
            raise ChartError(
                f"template field {{{field_name}}} is no column: {', '.join(sorted(kwargs))}"
            )
        return kwargs[field_name], field_name

    def format_field(self, value: Any, format_spec: str) -> str:
        if format_spec and isinstance(value, str) and number(value) is not None:
            value = number(value)
        return super().format_field(value, format_spec)


_FORMAT = _Fields()


def fill(template: str, fields: Mapping[str, Any]) -> str:
    """Return a template with `{column}` and `{column:spec}` filled from `fields`.

    Raises:
        ChartError: The template names no field, or reaches into one.
    """
    try:
        return _FORMAT.vformat(template, (), fields)
    except (ValueError, IndexError) as error:
        raise ChartError(f"template {template!r}: {error}") from None


def ratio_text(value: float, about: bool = False) -> str:
    """Return a ratio as the house writes it: `about 1x`, `1.03x`, `2.6x`, `38.3x`, `120x`."""
    if about:
        return f"about {value:g}x"
    if value >= 100:
        return f"{value:.0f}x"
    if value >= 10:
        return f"{value:.1f}x"
    return f"{value:.2f}x" if value < 1.2 else f"{value:.1f}x"


def _matches(row: Mapping[str, str], where: Mapping[str, str]) -> bool:
    return all(re.search(regex, row.get(column, "")) for column, regex in where.items())


def _chosen(rows: Sequence[dict[str, Any]], choose: Choose) -> dict[str, Any] | None:
    found = [row for row in rows if _matches(row, choose.where)]
    if not found:
        return None
    if choose.take == "min":
        return min(found, key=lambda row: row["_value"])
    if choose.take == "max":
        return max(found, key=lambda row: row["_value"])
    return found[0]


def _by(rows: Iterable[dict[str, Any]], column: str) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row.get(column, ""), []).append(row)
    return grouped


def _log_ticks(low: float, high: float) -> list[float]:
    ticks = []
    for decade in range(math.floor(math.log10(low)), math.ceil(math.log10(high)) + 1):
        ticks += [step * 10.0**decade for step in _STEPS]
    below = max(t for t in ticks if t <= low * 1.0000001)
    above = min(t for t in ticks if t >= high / 1.0000001)
    return [float(f"{t:.6g}") for t in ticks if below <= t <= above]


def _linear_ticks(low: float, high: float) -> list[float]:
    rough = (high - low) / 4 or abs(high) or 1.0
    power = 10.0 ** math.floor(math.log10(rough))
    step = min(
        (s * power for s in (*_STEPS, 10.0) if s * power >= rough), default=rough
    )
    first = math.floor(low / step) * step
    count = math.ceil((high - first) / step - 1e-9)
    return [float(f"{first + i * step:.6g}") for i in range(count + 1)]


class _Rules:
    """The parts of a chart file every kind reads: unit, scale, parity and value text."""

    def __init__(
        self,
        chart: Chart,
        table: Table,
        rows: Sequence[Mapping[str, str]],
        log_spread: float,
    ) -> None:
        self.chart = chart
        self.unit = _unit(chart, table, rows)
        ratio = self.unit == "ratio"
        if chart.parity == "none":
            self.parity: float | None = None
        else:
            self.parity = (
                chart.parity if chart.parity is not None else (1.0 if ratio else None)
            )
        self.suffix = (
            chart.suffix
            if chart.suffix is not None
            else ("x" if ratio else f" {self.unit}" if self.unit else "")
        )
        self.log_spread = log_spread

    def text(self, value: float, written: str = "") -> str:
        if self.chart.format:
            return format(value, self.chart.format)
        if self.unit == "ratio":
            return ratio_text(value, written.strip().startswith("about"))
        return f"{value:,.0f}" if abs(value) >= 100 else f"{value:.3g}"

    def loss(self, value: float, against: float | None) -> bool:
        if against is None:
            return False
        return value < against if self.chart.better == "higher" else value > against

    def needs_parity(self, values: Sequence[float]) -> bool:
        """Return whether ratios fall on both sides of 1 with no parity rule to read them by."""
        return (
            self.unit == "ratio"
            and self.parity is None
            and min(values) < 1 < max(values)
        )

    def level(self, value: float) -> bool:
        if self.parity is None:
            return False
        return abs(value / self.parity - 1) <= self.chart.level + 1e-12

    def axis(self, values: Sequence[float], zero: bool = False) -> dict[str, Any]:
        """Return the value axis: scale, domain and ticks, from the file or the data."""
        chart = self.chart
        low, high = min(values), max(values)
        if self.parity is not None:
            low, high = min(low, self.parity), max(high, self.parity)
        log = chart.scale == "log" or (
            chart.scale == "auto" and low > 0 and high / low > self.log_spread
        )
        if chart.domain:
            low, high = chart.domain
        if log and low <= 0:
            raise ChartError(f"{chart.data}: a log axis needs values above 0")
        if zero and not log:
            low = min(low, 0.0)
        ticks = chart.ticks or (
            _log_ticks(low, high) if log else _linear_ticks(low, high)
        )
        domain = list(chart.domain) if chart.domain else [ticks[0], ticks[-1]]
        return {
            "scale": "log" if log else "linear",
            "domain": domain,
            "ticks": ticks,
            "suffix": self.suffix,
            "parity": self.parity,
        }


def _unit(chart: Chart, table: Table, rows: Sequence[Mapping[str, str]]) -> str:
    """Return the unit of the values a chart plots: a ratio once divided, else its rows' `unit` cell or the header's."""
    if chart.divide is not None:
        return "ratio"
    plotted = [r for r in rows if not chart.pivot or r.get(chart.pivot) == chart.value]
    first = plotted[0] if plotted else {}
    return str(first.get("unit") or table.units.get(chart.value, ""))


def _numbered(
    chart: Chart, rows: Iterable[Mapping[str, str]], skipped: list[str]
) -> list[dict[str, Any]]:
    """Return the rows whose value is a number, `_value` holding it. The rest go in `skipped`."""
    # A pivoted dot plot's `value` names a pivoted column, so the cells are in `value`.
    cell = "value" if chart.pivot or chart.kind != "dot" else chart.value
    out = []
    for row in rows:
        found = number(row.get(cell, ""))
        if found is None:
            name = " / ".join(
                row.get(c, "") for c in ("subject", "baseline") if row.get(c)
            )
            skipped.append(f"{name}: {cell} {row.get(cell, '')!r} is not a number")
            continue
        out.append({**row, "_value": found, "_written": row.get(cell, "")})
    return out


def _divided(
    chart: Chart, rows: list[dict[str, Any]], skipped: list[str]
) -> list[dict[str, Any]]:
    """Return each row over its subject's reference row, the reference rows dropped."""
    if chart.divide is None:
        return rows
    out = []
    for subject, own in _by(rows, "subject").items():
        reference = _chosen(own, chart.divide)
        if reference is None:
            skipped.append(f"{subject}: no row to divide by")
            continue
        for row in own:
            if _matches(row, chart.divide.where):
                continue
            divisor = reference["_value"]
            out.append(
                {
                    **row,
                    "raw": row["_value"],
                    "reference": divisor,
                    "_value": row["_value"] / divisor,
                    "_written": "",
                }
            )
    return out


def _pivoted(
    table_rows: list[dict[str, Any]], across: str
) -> dict[str, dict[str, Any]]:
    """Return each subject's rows as one: each `across` value a column holding its row."""
    out: dict[str, dict[str, Any]] = {}
    for row in table_rows:
        out.setdefault(row.get("subject", ""), {})[row.get(across, "")] = row
    return out


def _short(chart: Chart, baseline: str) -> str:
    if chart.shorten is None:
        return baseline
    return re.sub(chart.shorten.pattern, chart.shorten.replace, baseline).strip()


def _counts(
    rules: _Rules, marks: Sequence[dict[str, Any]], values: Sequence[float]
) -> dict[str, Any]:
    losses = sum(bool(m.get("loss")) for m in marks)
    level = sum(not m.get("loss") and rules.level(m["value"]) for m in marks)
    wins = len(marks) - losses - level
    total = len(marks)
    return {
        "wins": wins,
        "losses": losses,
        "level": level,
        "total": total,
        "wins_of_total": f"all {wins}" if wins == total else f"{wins} of {total}",
        "min": min(values, default=0.0),
        "max": max(values, default=0.0),
    }


def _dot_marks(
    chart: Chart, rules: _Rules, rows: list[dict[str, Any]], skipped: list[str]
) -> list[dict[str, Any]]:
    """Return a dot plot's marks: one a row, or with `pick` one a subject over its range."""
    marks = []

    def mark(row: dict[str, Any], **extra: Any) -> dict[str, Any]:
        value = row["_value"]
        fields = {
            **row,
            "short": _short(chart, row.get("baseline", "")),
            "value": rules.text(value, row["_written"]),
        }
        loss = rules.loss(value, rules.parity)
        return {
            "label": fill(chart.label, fields),
            "sub": fill(chart.sub, fields) if chart.sub else "",
            "value": value,
            "text": fields["value"],
            "loss": loss,
            "side": "left" if loss else "right",
            "group": row.get(chart.group, "") if chart.group else "",
            **extra,
        }

    if chart.pick is None:
        first_filled: set[int] = set()
        if chart.filled is not None:
            for own in _by(rows, "subject").values():
                found = next((r for r in own if _matches(r, chart.filled)), None)
                if found is not None:
                    first_filled.add(id(found))
        for row in rows:
            filled = chart.filled is None or id(row) in first_filled
            made = mark(row)
            made["series"] = (
                "loss" if made["loss"] else ("filled" if filled else "hollow")
            )
            marks.append(made)
        return marks
    for subject, own in _by(rows, "subject").items():
        picked = _chosen(own, chart.pick)
        if picked is None:
            skipped.append(f"{subject}: no row matches pick")
            continue
        made = mark(picked)
        made["series"] = "loss" if made["loss"] else "filled"
        if chart.range and len(own) > 1:
            low = min(own, key=lambda r: r["_value"])
            high = max(own, key=lambda r: r["_value"])
            made |= {"lo": low["_value"], "hi": high["_value"]}
            ends = {
                "lo": rules.text(low["_value"]),
                "hi": rules.text(high["_value"]),
                "lo_short": _short(chart, low.get("baseline", "")),
                "hi_short": _short(chart, high.get("baseline", "")),
            }
            if chart.range_high and high["_value"] > made["value"] * _HIGH_LABEL:
                made |= {
                    "hiText": fill(chart.range_high, ends),
                    "hiPos": high["_value"],
                }
            parity = rules.parity
            if (
                chart.range_low
                and parity is not None
                and rules.loss(low["_value"], parity)
                and low["_value"] < made["value"]
            ):
                made |= {
                    "loText": fill(chart.range_low, ends),
                    "loName": ends["lo_short"],
                }
        marks.append(made)
    return marks


def _sorted(chart: Chart, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the marks in drawing order, a group's label on its first row only."""
    ranked = marks
    if chart.sort == "value" and not chart.group:
        return sorted(marks, key=lambda m: -m["value"])
    if chart.sort == "value":
        best: dict[str, float] = {}
        for m in marks:
            best[m["group"]] = max(best.get(m["group"], -math.inf), m["value"])
        order = sorted(best, key=lambda g: -best[g])
        ranked = sorted(marks, key=lambda m: (order.index(m["group"]), -m["value"]))
    if not chart.group:
        return ranked
    last = None
    for m in ranked:
        if m["label"] == last:
            m["label"] = ""
        else:
            last = m["label"]
    return ranked


def _series(chart: Chart, marks: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    names = {
        "filled": chart.legend.filled,
        "hollow": chart.legend.hollow,
        "loss": chart.legend.loss,
    }
    series: list[dict[str, Any]] = [
        {"key": "filled", "color": "c1"},
        {"key": "hollow", "color": "c1", "hollow": True},
        {"key": "loss", "color": "loss"},
    ]
    used = {m["series"] for m in marks}
    return [
        {
            **s,
            "name": names[s["key"]] or s["key"],
            "shown": bool(names[s["key"]]) and s["key"] in used,
        }
        for s in series
    ]


def _dot(
    chart: Chart,
    rules: _Rules,
    rows: list[dict[str, Any]],
    skipped: list[str],
    stem: str,
) -> list[Drawn]:
    if chart.pivot:
        rows = [
            {
                "subject": subject,
                **{key: r["_written"] for key, r in cells.items()},
                "_value": cells[chart.value]["_value"]
                if chart.value in cells
                else math.nan,
                "_written": cells[chart.value]["_written"]
                if chart.value in cells
                else "",
            }
            for subject, cells in _pivoted(rows, chart.pivot).items()
        ]
        missing = [r for r in rows if math.isnan(r["_value"])]
        skipped += [f"{r['subject']}: no {chart.value} row" for r in missing]
        rows = [r for r in rows if not math.isnan(r["_value"])]
    panels = _by(rows, chart.split) if chart.split else {"": rows}
    order = [p for p in chart.panels if p in panels] + [
        p for p in panels if p not in chart.panels
    ]
    built = {
        p: _sorted(chart, _dot_marks(chart, rules, panels[p], skipped)) for p in order
    }
    every = [m for marks in built.values() for m in marks]
    if not every:
        raise ChartError(f"{chart.data}: no row to plot")
    values = [
        v
        for m in every
        for v in (m["value"], m.get("lo"), m.get("hi"))
        if v is not None
    ]
    axis = rules.axis(values)
    longest = max((t for m in every for t in (m["label"], m["sub"])), key=len)
    out = []
    for panel, marks in built.items():
        counts = _counts(rules, marks, [m["value"] for m in marks])
        lows = [m for m in marks if m.get("loName")]
        counts |= {
            "lows": len(lows),
            "low_names": ", ".join(sorted({m["loName"] for m in lows})),
        }
        title_fields = {**counts, "panel": chart.panels.get(panel, panel)}
        title = (
            fill(chart.title, title_fields) if chart.title else title_fields["panel"]
        )
        spec = {
            "title": title,
            "subtitle": fill(chart.subtitle, title_fields),
            "rows": marks,
            **axis,
            "stems": chart.stems,
            "xTitle": chart.axis,
            "series": _series(chart, marks),
            "rangeLabels": bool(chart.range_high or chart.range_low),
            "groupGap": 0.45 if chart.group else 0,
            "alignLabel": longest if chart.split else "",
        }
        crosses = rules.needs_parity(values)
        out.append(
            Drawn(
                f"{stem}-{panel}" if chart.split else stem,
                "dot",
                spec,
                fill(chart.conclusion, title_fields),
                skipped,
                values,
                axis["scale"] == "log",
                crosses,
                len(marks),
            )
        )
    return out


def _bside(a: float, b: float, ref: float | None, span: float) -> str:
    """Return the side of b its value label goes: away from a, unless the reference tick sits there."""
    side = "left" if b < a else "right"
    if ref is not None and abs(b - ref) < 0.09 * span and (ref < b) == (side == "left"):
        side = "right" if side == "left" else "left"
    return side


def _dumbbell(
    chart: Chart,
    rules: _Rules,
    rows: list[dict[str, Any]],
    skipped: list[str],
    stem: str,
) -> list[Drawn]:
    if not chart.from_ or not chart.to:
        raise ChartError(f"{chart.data}: a dumbbell names its `from` and `to`")
    marks: list[dict[str, Any]] = []
    for subject, cells in _pivoted(rows, chart.across).items():
        if chart.from_ not in cells or chart.to not in cells:
            skipped.append(f"{subject}: no {chart.from_!r} or {chart.to!r} row")
            continue
        a, b = cells[chart.from_]["_value"], cells[chart.to]["_value"]
        ref = cells[chart.ref]["_value"] if chart.ref in cells else None
        fields = {**cells[chart.to], "short": _short(chart, subject)}
        marks.append(
            {
                "label": fill(chart.label, fields),
                "sub": fill(chart.sub, fields) if chart.sub else "",
                "a": a,
                "b": b,
                "ref": ref,
                "atext": rules.text(a),
                "btext": rules.text(b),
                "reftext": rules.text(ref) if ref is not None else "",
                "loss": rules.loss(b, a),
            }
        )
    if not marks:
        raise ChartError(f"{chart.data}: no row to plot")
    if chart.sort == "value":
        marks.sort(key=lambda m: -m["b"])
    values: list[float] = [
        v for m in marks for v in (m["a"], m["b"], m["ref"]) if v is not None
    ]
    axis = rules.axis(values, zero=True)
    span = axis["domain"][1] - axis["domain"][0]
    for m in marks:
        m["bside"] = _bside(m["a"], m["b"], m["ref"], span)
    drops = [1 - m["b"] / m["a"] for m in marks if m["a"]]
    counts = _counts(
        rules, [{"value": m["b"], "loss": m["loss"]} for m in marks], values
    )
    counts |= {
        "drop_min": min(drops, default=0.0),
        "drop_max": max(drops, default=0.0),
        "panel": "",
    }
    ends = {"from": "a", "to": "b", "ref": "ref"}
    notes = [
        {"x": marks[0][ends[n.at]], "text": n.text, "ink": n.ink}
        for n in chart.notes
        if marks[0][ends[n.at]] is not None
    ]
    spec = {
        "title": fill(chart.title, counts),
        "subtitle": fill(chart.subtitle, counts),
        "rows": marks,
        **axis,
        "xTitle": chart.axis,
        "notes": notes,
    }
    crosses = rules.needs_parity(values)
    return [
        Drawn(
            stem,
            "dumbbell",
            spec,
            fill(chart.conclusion, counts),
            skipped,
            values,
            axis["scale"] == "log",
            crosses,
            len(marks),
        )
    ]


def _heat(
    chart: Chart,
    rules: _Rules,
    rows: list[dict[str, Any]],
    skipped: list[str],
    stem: str,
) -> list[Drawn]:
    pivot = _pivoted(rows, chart.across)
    columns = chart.columns or list(
        dict.fromkeys(r.get(chart.across, "") for r in rows)
    )
    if chart.column_labels is not None and len(chart.column_labels) != len(columns):
        raise ChartError(
            f"{chart.data}: {len(columns)} columns, {len(chart.column_labels)} column_labels"
        )
    if not chart.stops:
        raise ChartError(f"{chart.data}: a heatmap names its colour `stops`")
    out: list[dict[str, Any]] = []
    for subject, cells in pivot.items():
        if any(c not in cells for c in columns):
            skipped.append(f"{subject}: a cell is missing")
            continue
        fields = {**next(iter(cells.values())), "short": _short(chart, subject)}
        out.append(
            {
                "label": fill(chart.label, fields),
                "sub": fill(chart.sub, fields) if chart.sub else "",
                "values": [cells[c]["_value"] for c in columns],
                "texts": [rules.text(cells[c]["_value"]) for c in columns],
            }
        )
    if not out:
        raise ChartError(f"{chart.data}: no row to plot")
    values: list[float] = [v for r in out for v in r["values"]]
    counts = {**_counts(rules, [], values), "panel": ""}
    spec = {
        "title": fill(chart.title, counts),
        "subtitle": fill(chart.subtitle, counts),
        "rows": out,
        "cols": columns,
        "colLabels": chart.column_labels or columns,
        "stops": [list(s) for s in chart.stops],
        "xTitle": chart.axis,
    }
    return [
        Drawn(
            stem,
            "heat",
            spec,
            fill(chart.conclusion, counts),
            skipped,
            values,
            False,
            False,
            len(out),
        )
    ]


_KINDS: dict[str, Callable[..., list[Drawn]]] = {
    "dot": _dot,
    "dumbbell": _dumbbell,
    "heat": _heat,
}


def build(
    chart: Chart, table: Table, stem: str, log_spread: float = 10.0
) -> list[Drawn]:
    """Return the charts a chart file draws from its data: one, or one a `split` panel.

    `log_spread` is how far the values spread before `scale: auto` goes log.

    Raises:
        ChartError: No row can be plotted, a template names no column, or the
            file lacks a field its kind needs.
    """
    skipped: list[str] = []
    rows = [row for row in table.rows if _matches(row, chart.where)]
    rules = _Rules(chart, table, rows, log_spread)
    rows = _divided(chart, _numbered(chart, rows, skipped), skipped)
    return _KINDS[chart.kind](chart, rules, rows, skipped, stem)
