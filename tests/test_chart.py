import base64
import io
import json
import re
import struct

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from typer.testing import CliRunner

from merrow import colour, config, destination, font
from merrow.chart import build, data, lint, model, publish, theme
from merrow.chart.draw import trimmed
from merrow.cli import app

JOBS = """# source: scripts/how_fast.py
subject\tbaseline\tvalue\tunit\tfamily\tdefault_choice
Parse a stamp\tchrono 0.4.42\t3.50\tratio\ttime\tyes
Parse a stamp\tjiff 1.1.1\t0.92\tratio\ttime\t
Parse a stamp\thand-written\t30.5\tratio\ttime\t
Read CSV\tcsv 1.4.0\t5.30\tratio\tformats\tyes
Read INI\tconfigparser\tabout 1\tratio\tformats\tyes
Read TOML\ttoml\t1.01\tratio\tformats\tyes
Split lines\tmemchr loop\t0.77\tratio\tstreams\t
"""

ARMS = """subject\tbaseline\tvalue\tunit\tmeasure
iso\tgrippo-a\t100\tinstructions\tInstructions
iso\tgrippo-b\t90\tinstructions\tInstructions
iso\tchrono-x\t450\tinstructions\tInstructions
iso\tchrono-y\t360\tinstructions\tInstructions
iso\tjiff-z\t81\tinstructions\tInstructions
iso\tchrono-x\t40\tns\tns
clf\tgrippo-a\t200\tinstructions\tInstructions
clf\tchrono-x\t1,000\tinstructions\tInstructions
"""

STEPS = """subject\tbaseline\tvalue\tunit
log line\tstart\t1,600\tns
log line\tnow\t800\tns
log line\tbar\t700\tns
flow pair\tstart\t300\tns
flow pair\tnow\t330\tns
"""
# The bar's value hangs below its tick, onto the next row's labels.
CLASH = STEPS.replace("300\tns", "500\tns").replace("330\tns", "550\tns")

GRID = """subject\tbaseline\tvalue\tunit\tthreads
shared\tone a thread\t1.00\tratio\t1
shared\tone a thread\t1.90\tratio\t2
counted\tone a thread\t1.05\tratio\t1
"""


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def chart_file(tmp_path, name, data_name, text, fields):
    write(tmp_path, data_name, text)
    return write(tmp_path, name, json.dumps({"data": data_name, **fields}))


def drawn(tmp_path, data_text, fields, name="c.json"):
    path = chart_file(tmp_path, name, "d.tsv", data_text, fields)
    return publish.load(path, config.load())


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("1,637", 1637.0),
        ("about 1", 1.0),
        (" 0.77 ", 0.77),
        ("-0.5", -0.5),
        ("2x to 3x", None),
        ("", None),
        ("n/a", None),
    ],
)
def test_a_cell_reads_as_a_number_only_when_it_is_one(cell, expected):
    assert data.number(cell) == expected


def test_a_tsv_skips_comments_strips_units_and_pads_short_rows(tmp_path):
    path = write(tmp_path, "t.tsv", "# source: x\nName\tTime [ms]\na\t5\nb\n")
    table = data.read(path)
    assert table.columns == ("Name", "Time")
    assert table.units == {"Time": "ms"}
    assert table.rows == ({"Name": "a", "Time": "5"}, {"Name": "b", "Time": ""})


@pytest.mark.parametrize(
    ("name", "text", "said"),
    [
        ("long.tsv", "a\tb\n1\t2\t3\n", "data row 2 has 3 cells, the header 2"),
        ("empty.tsv", "# only a comment\n", "no header row"),
        ("rows.yaml", "rows: 3\n", "a list of rows"),
        ("rows.json", '[{"a": 1}, 2]', "a list of rows"),
    ],
)
def test_a_data_file_that_isnt_rows_is_refused(tmp_path, name, text, said):
    with pytest.raises(data.DataError, match=said):
        data.read(write(tmp_path, name, text))


def test_yaml_and_json_rows_read_as_text(tmp_path):
    yaml_rows = data.read(write(tmp_path, "r.yaml", 'rows:\n- {x: 1, "y [s]": 2.5}\n'))
    json_rows = data.read(write(tmp_path, "r.json", '[{"x": 1, "y [s]": null}]'))
    assert yaml_rows.rows == ({"x": "1", "y": "2.5"},)
    assert yaml_rows.units == {"y": "s"}
    assert json_rows.rows == ({"x": "1", "y": ""},)


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"kind": "dot", "data": "d.tsv"}, "conclusion: Field required"),
        ({"kind": "pie", "data": "d.tsv", "conclusion": "x"}, "kind"),
        ({"kind": "dot", "data": "d.tsv", "conclusion": "x", "colour": 1}, "colour"),
    ],
    ids=["no_alt_text", "unknown_kind", "misspelt_field"],
)
def test_a_wrong_chart_file_is_named(fields, said):
    with pytest.raises(model.ChartError, match=said):
        model.parse(fields, "c.yaml")


def test_one_dot_a_row_fills_the_first_choice_and_reports_what_it_skips(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    fields = {
        "kind": "dot",
        "conclusion": "up to {max:.0f}x",
        "title": "{wins_of_total} rows",
        "filled": {"default_choice": "yes"},
        "sub": "against {baseline}",
        "legend": {"filled": "first", "hollow": "other", "loss": "lost"},
    }
    [chart] = drawn(tmp_path, JOBS + "Odd one\tx\t2x to 3x\tratio\tx\t\n", fields)
    rows = {(r["label"], r["sub"]): r for r in chart.spec["rows"]}
    assert rows["Parse a stamp", "against chrono 0.4.42"]["series"] == "filled"
    assert rows["Parse a stamp", "against hand-written"]["series"] == "hollow"
    assert rows["Parse a stamp", "against jiff 1.1.1"]["series"] == "loss"
    assert rows["Parse a stamp", "against jiff 1.1.1"]["side"] == "left"
    assert rows["Read INI", "against configparser"]["text"] == "about 1x"
    assert [r["value"] for r in chart.spec["rows"]][:2] == [30.5, 5.3], "highest first"
    assert chart.skipped == ["Odd one / x: value '2x to 3x' is not a number"]
    assert chart.spec["parity"] == 1.0, "a ratio is ruled at 1"
    assert chart.log, "30.5 over 0.77 is past 10x, so auto goes log"
    assert chart.spec["title"] == "4 of 7 rows"
    assert chart.conclusion == "up to 30x"
    shown = [s["name"] for s in chart.spec["series"] if s["shown"]]
    assert shown == ["first", "other", "lost"]


def test_a_picked_dot_carries_its_subject_range_and_the_ends_worth_naming(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    fields = {
        "kind": "dot",
        "conclusion": "x",
        "title": "{wins} win, {level} level, {lows} under",
        "level": 0.05,
        "pick": {"where": {"default_choice": "yes"}},
        "range": True,
        "range_high": "up to {hi}",
        "range_low": "{lo_short} {lo}",
        "shorten": {"pattern": r" \d+\.\d+(\.\d+)?"},
        "sub": "against {short}",
    }
    [chart] = drawn(tmp_path, JOBS, fields)
    rows = {r["label"]: r for r in chart.spec["rows"]}
    stamp = rows["Parse a stamp"]
    assert (stamp["value"], stamp["lo"], stamp["hi"]) == (3.5, 0.92, 30.5)
    assert stamp["hiText"] == "up to 30.5x"
    assert stamp["loText"] == "jiff 0.92x"
    assert stamp["sub"] == "against chrono"
    assert "lo" not in rows["Read CSV"], "one row has no range"
    assert chart.skipped == ["Split lines: no row matches pick"]
    assert chart.spec["title"] == "2 win, 2 level, 1 under"


def test_dividing_by_the_quickest_reference_row_turns_counts_into_ratios(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    fields = {
        "kind": "dot",
        "conclusion": "x",
        "where": {"measure": "^Instructions$"},
        "divide": {"where": {"baseline": "^grippo"}, "take": "min"},
        "pick": {"where": {"baseline": "^chrono"}, "take": "min"},
        "range": True,
        "shorten": {"pattern": "-.*"},
        "sub": "{short} {raw:,.0f} against {reference:,.0f}",
    }
    [chart] = drawn(tmp_path, ARMS, fields)
    rows = {r["label"]: r for r in chart.spec["rows"]}
    assert rows["iso"]["value"] == pytest.approx(4.0), "chrono-y 360 over grippo-b 90"
    assert rows["iso"]["sub"] == "chrono 360 against 90"
    assert rows["iso"]["text"] == "4.0x", "a divided value is a ratio"
    assert (rows["iso"]["lo"], rows["iso"]["hi"]) == pytest.approx((0.9, 5.0))
    assert rows["clf"]["sub"] == "chrono 1,000 against 200"


def test_split_draws_a_panel_a_value_on_one_axis_with_a_label_a_group(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    fields = {
        "kind": "dot",
        "conclusion": "{panel}",
        "split": "family",
        "panels": {"formats": "Formats", "time": "Timestamps"},
        "group": "subject",
        "sub": "{baseline}",
    }
    charts = drawn(tmp_path, JOBS, fields, name="job.json")
    assert [c.name for c in charts] == ["job-formats", "job-time", "job-streams"]
    assert [c.spec["title"] for c in charts] == ["Formats", "Timestamps", "streams"]
    assert len({json.dumps(c.spec["domain"]) for c in charts}) == 1, "one shared axis"
    time = charts[1].spec["rows"]
    assert [r["label"] for r in time] == ["Parse a stamp", "", ""]
    assert charts[0].spec["alignLabel"] == "Parse a stamp", "panels line up"


def test_a_dumbbell_reads_a_loss_from_the_side_that_is_better(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    fields = {
        "kind": "dumbbell",
        "conclusion": "cut {drop_max:.0%}",
        "title": "{wins} of {total}",
        "from": "start",
        "to": "now",
        "ref": "bar",
        "better": "lower",
        "sort": "file",
        "notes": [
            {"at": "ref", "text": "bar"},
            {"at": "to", "text": "now", "ink": True},
        ],
    }
    [chart] = drawn(tmp_path, STEPS, fields)
    line, flow = chart.spec["rows"]
    assert (line["atext"], line["btext"], line["loss"]) == ("1,600", "800", False)
    assert flow["loss"], "330 ns after 300 ns is slower"
    assert flow["ref"] is None
    assert chart.spec["title"] == "1 of 2"
    assert chart.conclusion == "cut 50%"
    assert chart.spec["domain"][0] == 0, "a dumbbell's linear axis starts at 0"
    assert chart.spec["notes"] == [
        {"x": 700.0, "text": "bar", "ink": False},
        {"x": 800.0, "text": "now", "ink": True},
    ]


def test_a_heatmap_skips_a_row_with_a_missing_cell(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    fields = {
        "kind": "heat",
        "conclusion": "x",
        "across": "threads",
        "format": ".2f",
        "stops": [[1.0, "wash"], [1.9, "warm-high"]],
    }
    [chart] = drawn(tmp_path, GRID, fields)
    assert chart.spec["cols"] == ["1", "2"]
    assert chart.spec["rows"] == [
        {"label": "shared", "sub": "", "values": [1.0, 1.9], "texts": ["1.00", "1.90"]}
    ]
    assert chart.skipped == ["counted: a cell is missing"]


@pytest.mark.parametrize(
    ("data_text", "fields", "said"),
    [
        (
            JOBS,
            {"kind": "dot", "label": "{nope}"},
            r"template field \{nope\} is no column",
        ),
        (JOBS, {"kind": "dot", "label": "{subject.upper}"}, "a plain column name"),
        (STEPS, {"kind": "dumbbell", "from": "start"}, "names its `from` and `to`"),
        (GRID, {"kind": "heat", "across": "threads"}, "names its colour `stops`"),
        (
            GRID,
            {
                "kind": "heat",
                "across": "threads",
                "stops": [[1, "wash"]],
                "column_labels": ["a"],
            },
            "2 columns, 1 column_labels",
        ),
        (JOBS, {"kind": "dot", "where": {"subject": "^Nothing$"}}, "no row to plot"),
        (
            "subject\tvalue\tunit\na\t0\tms\nb\t5\tms\n",
            {"kind": "dot", "scale": "log"},
            "above 0",
        ),
    ],
    ids=[
        "unknown_field",
        "attribute",
        "no_to",
        "no_stops",
        "labels",
        "empty",
        "log_zero",
    ],
)
def test_a_chart_that_cant_be_drawn_is_named(
    monkeypatch, tmp_path, data_text, fields, said
):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(model.ChartError, match=said):
        drawn(tmp_path, data_text, {"conclusion": "x", **fields})


@pytest.mark.parametrize(
    ("low", "high", "log", "ticks"),
    [
        (0.77, 30.5, True, [0.5, 1, 2, 5, 10, 20, 50]),
        (2.0, 9.0, False, [0, 2, 4, 6, 8, 10]),
    ],
)
def test_auto_ticks_run_1_2_5_on_a_log_axis_and_even_steps_on_a_linear_one(
    monkeypatch, tmp_path, low, high, log, ticks
):
    monkeypatch.chdir(tmp_path)
    text = f"subject\tvalue\tunit\na\t{low}\tratio\nb\t{high}\tratio\n"
    [chart] = drawn(tmp_path, text, {"kind": "dot", "conclusion": "x"})
    assert chart.log is log
    assert chart.spec["ticks"] == ticks


def test_house_chart_colours_meet_their_floors_and_scale_with_the_destination(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    settings = config.load()
    page = destination.load(settings)
    for name, look in page.themes.items():
        shown = theme.load(settings, name, look, page.themes)
        assert shown.problems == (), name
    dark = theme.load(settings, "dark", page.themes["dark"], page.themes)
    assert dark.values["canvas"] == "#0D1117", (
        "GitHub's dark page, from the destination"
    )
    light = theme.load(settings, "light", page.themes["light"], page.themes, scale=2)
    assert light.values["pt"] == 70 * 4, "a dot's area scales by the square"
    assert light.values["pad"] == pytest.approx((280 / 3.141592653589793) ** 0.5 + 8)
    assert colour.contrast(light.values["grid"], "#FFFFFF") < 1.6, (
        "gridlines stay quiet"
    )


def test_a_profile_colour_under_its_floor_is_a_finding(monkeypatch, tmp_path):
    repo = tmp_path / "realm"
    repo.mkdir()
    pale = {"chart": {"muted": {"$type": "color", "$value": "#BBBBBB"}}}
    (repo / "pale.tokens.json").write_text(json.dumps(pale), encoding="utf-8")
    (repo / "merrow.yaml").write_text(
        "profiles:\n  pale:\n    extends: house\n"
        "    tokens: [profiles/house.tokens.json, pale.tokens.json]\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MERROW_REFERENCES", json.dumps([str(repo)]))
    settings = config.load()
    page = destination.load(settings)
    shown = theme.load(settings, "light", page.themes["light"], page.themes, "pale")
    assert shown.problems == (
        "[chart-contrast] light: chart.muted #BBBBBB is 1.92:1 on #FFFFFF, under 4.5:1",
    )


def box(text, x, y, w=20, h=10, halo=False):
    return {"text": text, "x": x, "y": y, "w": w, "h": h, "halo": halo}


LIMITS = {"overlap_px": 1, "log_spread": 10, "max_bytes": 100}


@pytest.mark.parametrize(
    ("texts", "dots", "finding"),
    [
        ([box("Operating \u2026", 0, 0)], [], "chart-truncated"),
        ([box("wide", 90, 0)], [], "chart-outside"),
        ([box("2.6x", 10, 10)], [{"x": 12, "y": 12, "w": 8, "h": 8}], "chart-overlap"),
        ([box("2.6x", 10, 10), box("down to 0.7x", 15, 12)], [], "chart-overlap"),
        ([box("2.6x", 10, 10, halo=True), box("2.6x", 10, 10)], [], None),
        ([box("2.6x", 10, 10)], [{"x": 31, "y": 10, "w": 8, "h": 8}], None),
    ],
    ids=["truncated", "outside", "on_a_dot", "on_a_label", "halo_copy", "clear"],
)
def test_lint_reads_laid_out_text(texts, dots, finding):
    chart = build.Drawn("c", "dot", {}, "alt", values=[1.0, 2.0], log=False)
    boxes = {"texts": texts, "dots": dots, "width": 100, "height": 50}
    shown = theme.Theme("light", {}, ())
    found = lint.check(chart, "<svg/>", boxes, {}, shown, LIMITS)
    assert [f[1 : f.index("]")] for f in found] == ([finding] if finding else [])


@pytest.mark.parametrize(
    ("drawn_fields", "svg", "max_rows", "finding"),
    [
        ({"values": [1.0, 40.0], "log": False}, "<svg/>", 0, "chart-log-axis"),
        ({"values": [0.5, 2.0], "needs_parity": True}, "<svg/>", 0, "chart-parity"),
        ({"values": [1.0, 2.0]}, "<svg>" + "x" * 200 + "</svg>", 0, "chart-size"),
        ({"values": [1.0, 2.0], "rows": 13}, "<svg/>", 12, "chart-rows"),
        ({"values": [1.0, 40.0], "log": True}, "<svg/>", 0, None),
    ],
    ids=["linear_past_10x", "no_parity", "too_big", "too_many_rows", "clean"],
)
def test_lint_reads_the_data_and_the_file(drawn_fields, svg, max_rows, finding):
    chart = build.Drawn("c", "dot", {}, "alt", **drawn_fields)
    boxes = {"texts": [], "dots": [], "width": 100, "height": 50}
    found = lint.check(
        chart, svg, boxes, {}, theme.Theme("light", {}, ()), LIMITS, max_rows
    )
    assert [f[1 : f.index("]")] for f in found] == ([finding] if finding else [])
    empty_alt = build.Drawn("c", "dot", {}, " ", values=[1.0, 2.0], log=True)
    assert lint.check(empty_alt, "<svg/>", boxes, {}, theme.Theme("l", {}, ()), LIMITS)[
        0
    ].startswith("[chart-alt]")


def test_trimming_names_the_common_font_once_and_drops_unread_attributes():
    raw = (
        '<svg class="marks" width="10" height="5"><g role="graphics-object" opacity="1">'
        '<text font-family="Inter" fill-opacity="1">a</text>'
        '<text font-family="Inter">b</text><text font-family="Serif">c</text></g></svg>'
    )
    assert trimmed(raw) == (
        '<svg font-family="Inter" width="10" height="5"><g>'
        '<text>a</text><text>b</text><text font-family="Serif">c</text></g></svg>'
    )


def tiny_font(cmap):
    built = FontBuilder(1000, isTTF=True)
    glyphs = [".notdef", *cmap.values()]
    built.setupGlyphOrder(glyphs)
    built.setupCharacterMap({ord(char): name for char, name in cmap.items()})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((400, 0))
    pen.closePath()
    built.setupGlyf({name: pen.glyph() for name in glyphs})
    built.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    built.setupHorizontalHeader(ascent=800, descent=-200)
    built.setupNameTable({"familyName": "Tiny", "styleName": "Regular"})
    built.setupOS2()
    built.setupPost()
    out = io.BytesIO()
    built.save(out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("svg", "glyphs"),
    [
        (
            '<svg width="9"><text>a&amp;</text><tspan>a</tspan></svg>',
            {".notdef", "a", "ampersand"},
        ),
        ('<svg width="9"><text>b</text></svg>', {".notdef", "b"}),
        ('<svg width="9"><g/></svg>', None),
    ],
)
def test_an_svg_embeds_only_the_glyphs_its_text_draws(svg, glyphs):
    chart_font = font.Font(
        "Tiny", tiny_font({"a": "a", "b": "b", "c": "c", "&": "ampersand"})
    )
    out = font.embedded(svg, chart_font)
    if glyphs is None:
        assert out == svg
        return
    found = re.search(
        r"<svg [^>]*><style>@font-face\{font-family:Tiny;.*base64,([^)]*)\)", out
    )
    assert found is not None
    cut = TTFont(io.BytesIO(base64.b64decode(found[1])))
    assert cut.flavor == "woff2"
    assert set(cut.getGlyphOrder()) == glyphs


FILES = {
    "jobs.tsv": JOBS,
    "dot.yaml": "kind: dot\ndata: jobs.tsv\nconclusion: grippo wins {wins} of {total}\n"
    "pick: {where: {default_choice: 'yes'}}\nrange: true\nsub: against {baseline}\n",
    "steps.tsv": STEPS,
    "pairs.yaml": "kind: dumbbell\ndata: steps.tsv\nconclusion: cut\nfrom: start\nto: now\n"
    "ref: bar\nbetter: lower\n",
    "grid.tsv": GRID,
    "heat.yaml": "kind: heat\ndata: grid.tsv\nconclusion: costs\nacross: threads\n"
    "stops: [[1.0, wash], [1.9, warm-high]]\n",
}


@pytest.fixture
def charts(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name, text in FILES.items():
        write(tmp_path, name, text)
    return tmp_path


def test_render_draws_each_kind_in_each_theme_the_same_bytes_twice(charts):
    files = [str(charts / n) for n in ("dot.yaml", "pairs.yaml", "heat.yaml")]
    runner = CliRunner()
    first = runner.invoke(app, ["chart", "render", *files, "--out", "a", "--page"])
    second = runner.invoke(app, ["chart", "render", *files, "--out", "b"])
    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    lines = [json.loads(line) for line in first.output.strip().splitlines()]
    drawings = [line for line in lines if "theme" in line]
    assert [(d["chart"], d["theme"]) for d in drawings] == [
        (name, theme_name)
        for name in ("dot", "pairs", "heat")
        for theme_name in ("light", "dark")
    ]
    assert all(d["findings"] == [] for d in drawings), drawings
    assert "png" not in drawings[0], "a docs page takes SVGs unless asked"
    assert drawings[0]["skipped"] == ["Split lines: no row matches pick"]
    for d in drawings:
        svg = (charts / "a" / f"{d['chart']}-{d['theme']}.svg").read_text(
            encoding="utf-8"
        )
        again = (charts / "b" / f"{d['chart']}-{d['theme']}.svg").read_text(
            encoding="utf-8"
        )
        assert svg == again, f"{d['chart']} {d['theme']} repeats byte for byte"
        assert "\u2026" not in svg
    dark = (charts / "a" / "dot-dark.svg").read_text(encoding="utf-8")
    assert 'fill="#0D1117"' in dark, "GitHub's dark canvas"
    pages = [line for line in lines if "page" in line]
    assert pages[0] == {
        "chart": "dot",
        "page": '<picture>\n  <source media="(prefers-color-scheme: dark)" '
        'srcset="dot-dark.svg">\n  <img alt="grippo wins 3 of 4" src="dot-light.svg">\n'
        "</picture>",
    }


def test_a_slide_writes_a_16_by_9_png_at_2x_and_lint_fails_a_finding(charts):
    write(
        charts,
        "flat.yaml",
        "kind: dot\ndata: jobs.tsv\nconclusion: x\nscale: linear\n",
    )
    result = CliRunner().invoke(
        app,
        [
            "chart",
            "render",
            str(charts / "pairs.yaml"),
            "--out",
            "s",
            "--destination",
            "slide",
        ],
    )
    assert result.exit_code == 0, result.output
    [report] = [json.loads(line) for line in result.output.strip().splitlines()]
    png = (charts / "s" / "pairs-light.png").read_bytes()
    assert report["png"] == ["s/pairs-light.png"]
    assert struct.unpack(">II", png[16:24]) == (3200, 1800)
    write(charts, "clash.tsv", CLASH)
    write(charts, "clash.yaml", FILES["pairs.yaml"].replace("steps.tsv", "clash.tsv"))
    files = [str(charts / name) for name in ("flat.yaml", "clash.yaml")]
    linted = CliRunner().invoke(app, ["chart", "lint", *files])
    assert linted.exit_code == 1
    assert "[chart-log-axis] values spread 40x on a linear axis" in linted.output
    assert "[chart-overlap] '700' and '550' overlap" in linted.output, "measured"
