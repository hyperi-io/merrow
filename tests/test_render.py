import contextlib
import json
import re
import sys
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

import pytest
from typer.testing import CliRunner

from merrow import MerrowError, config, destination, font, iconpack, post, render
from merrow.cli import app, run
from merrow.lint import icons

ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8" height="8"/></svg>'


def group(pattern: str | re.Pattern[str], text: str) -> str:
    """Return the first group of `pattern` in `text`, failing the test where none matches."""
    found = re.search(pattern, text)
    assert found is not None, f"{pattern} not in {text[:200]}"
    return found[1]


def test_markdown_yields_each_mermaid_fence_and_mmd_yields_the_file(tmp_path):
    page = tmp_path / "arch.md"
    page.write_text(
        "# A\n```mermaid\nflowchart LR\n  a --> b\n```\n"
        "```text\nnot a diagram\n```\n```mermaid\nsequenceDiagram\n  a->>b: hi\n```\n",
        encoding="utf-8",
    )
    lone = tmp_path / "one.mmd"
    lone.write_text("flowchart LR\n  x --> y\n", encoding="utf-8")
    names = [d.name for d in render.diagrams(page)] + [
        d.name for d in render.diagrams(lone)
    ]
    assert names == ["arch-1", "arch-2", "one"]
    assert next(render.diagrams(page)).source.startswith("flowchart LR")


def test_only_iconify_packs_are_read_and_a_group_pack_swaps_nothing(tmp_path):
    aws = {
        "prefix": "aws",
        "icons": {"s3": {"body": "<g/>"}, "s3-dark": {"body": "<g/>"}},
        "aliases": {"bucket": {"parent": "s3"}, "old": {"parent": "bucket"}},
    }
    (tmp_path / "aws.json").write_text(json.dumps(aws), encoding="utf-8")
    (tmp_path / "aws-groups.json").write_text(
        json.dumps({"light": []}), encoding="utf-8"
    )
    packs = sorted(tmp_path.glob("*.json"))
    assert [pack.data for pack in iconpack.read_all(packs)] == [aws]
    assert iconpack.read_all([]) == []
    assert icons.known_keys(packs) == {"aws:s3", "aws:s3-dark", "aws:bucket", "aws:old"}
    by_prefix = {path.stem: path for path in packs}
    source = 'a@{ icon: "aws:s3" }\nb@{ icon: "aws-groups:x" }'
    swapped = post.themed(source, "-dark", by_prefix)
    assert swapped == 'a@{ icon: "aws:s3-dark" }\nb@{ icon: "aws-groups:x" }'
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    with pytest.raises(MerrowError, match="bad.json is not a JSON icon pack"):
        iconpack.read_all([tmp_path / "bad.json"])


def test_render_writes_one_svg_per_theme_with_local_icons(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    packs = tmp_path / "packs"
    packs.mkdir()
    pack = {
        "prefix": "demo",
        "icons": {
            "box": {
                "body": '<defs><linearGradient id="g"/></defs>'
                '<rect width="8" height="8" fill="url(#g)"/>',
                "width": 8,
                "height": 8,
            }
        },
    }
    (packs / "demo.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setenv("MERROW_PACKS_DIR", str(packs))
    source = tmp_path / "d.mmd"
    source.write_text(
        'flowchart LR\n  a@{ icon: "demo:box", label: "A" }\n  a --> b(["B"])\n'
        "  b --> c\n  a --> c\n",
        encoding="utf-8",
    )
    settings = config.load()

    written = render.render(list(render.diagrams(source)), tmp_path / "out", settings)

    themes = settings.get("render")["themes"]
    assert [w["theme"] for w in written] == list(themes)
    first = tmp_path / "c.mmd"
    first.write_text("flowchart LR\n  x --> y\n", encoding="utf-8")
    # Second in a batch, the diagram renders the bytes it renders alone.
    batch = [*render.diagrams(first), *render.diagrams(source)]
    render.render(batch, tmp_path / "again", settings)
    for entry in written:
        name = f"d-{entry['theme']}.svg"
        svg = (tmp_path / "out" / name).read_text(encoding="utf-8")
        assert "<svg" in svg
        assert "IconifyId" not in svg, "icon ids are renamed in order"
        assert not re.search(r' d="[^"]*\d\.\d{3}', svg), "path data to 2 decimals"
        again = (tmp_path / "again" / name).read_text(encoding="utf-8")
        assert svg == again, "a render repeats byte for byte, a stadium included"


def test_every_id_carries_the_diagrams_own_so_two_share_a_page(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    packs = tmp_path / "packs"
    packs.mkdir()
    body = '<defs><linearGradient id="g"/></defs><rect width="8" height="8" fill="url(#g)"/>'
    pack = {"prefix": "demo", "icons": {"box": {"body": body, "width": 8, "height": 8}}}
    (packs / "demo.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setenv("MERROW_PACKS_DIR", str(packs))
    source = tmp_path / "g.mmd"
    source.write_text(
        'flowchart LR\n  subgraph grp["Group"]\n    a --> b\n  end\n'
        "  %% merrow:group-icon grp demo:box\n",
        encoding="utf-8",
    )
    for entry in render.render(
        list(render.diagrams(source)), tmp_path / "o", config.load()
    ):
        root = render.svg_id("g", entry["theme"])
        svg = (tmp_path / "o" / f"g-{entry['theme']}.svg").read_text(encoding="utf-8")
        assert render.unscoped(svg, root) == []
        ids = set(re.findall(r'\bid="([^"]+)"', svg))
        refs = re.findall(r'url\(#([^)]+)\)|href="#([^"]+)"', svg)
        assert refs and all((url or href) in ids for url, href in refs)
        assert f"{root}-L_a_b_0" in ids, "Mermaid's edge id takes the root"


def test_a_painted_class_fills_its_box_with_the_gradient_and_glows(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    from merrow import paint

    painted = paint.from_entry(
        {
            "ink": "#FFFFFF",
            "fills": {"navy": {"stops": ["#081350", "#1259C9"]}},
            "classes": {"load": {"fill": "navy", "glow": True}},
            "glow": {"std_deviation": 6, "colour": "#2EA4F6", "opacity": 0.6},
        },
        lambda text: text,
        ("load",),
    )
    source = "flowchart LR\n  a[A]:::load --> b[B]\n  classDef load fill:#0E1F6E,color:#FFFFFF\n"
    settings = config.load()
    theme, look = next(iter(settings.get("render")["themes"].items()))
    with render.session(settings) as drawing:
        svg = drawing.draw("p", source, theme, look, None, painted)
    root = render.svg_id("p", theme)
    assert f'<linearGradient id="{root}-fill-navy"' in svg
    assert f'<filter id="{root}-glow"' in svg
    node_a = re.search(
        r'<g class="node[^"]*load[^"]*"[^>]*>.*?</g></g>', svg, re.DOTALL
    )
    assert node_a and f'filter="url(#{root}-glow)"' in node_a[0]
    assert f"fill: url(&quot;#{root}-fill-navy&quot;) !important" in node_a[0]
    node_b = re.search(r'<g class="node default"[^>]*>.*?</g>', svg, re.DOTALL)
    assert node_b and "-fill-navy" not in node_b[0], "an unpainted class keeps its fill"
    assert render.unscoped(svg, root) == []


def test_boxes_of_one_rank_share_a_centre_line():
    """Fails when a Mermaid bump moves the code `centred` patches."""
    root = Path(__file__).resolve().parents[1]
    source = (root / "docs/examples/c4-big-bank/context.mmd").read_text(
        encoding="utf-8"
    )
    settings = config.load()
    theme, look = next(iter(settings.get("render")["themes"].items()))
    with render.session(settings) as drawing:
        svg = drawing.draw("p", source, theme, look, None, None)
    at = {
        name: float(x)
        for name, x in re.findall(
            r'id="[^"]*flowchart-(\w+)-\d+"[^>]*transform="translate\(([\d.]+)', svg
        )
    }
    assert at["mainframe"] == pytest.approx(at["email"], abs=1)


def test_an_inline_destination_writes_a_responsive_svg_drawing_in_its_own_font_cut(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    settings = config.load()
    pages = settings.get("render")["themes"]
    web = destination.Destination(
        "web",
        {"column": 1200, "max_width": 1200, "max_height": 600},
        {"dark": pages["dark"]},
        "none",
        "",
        id_prefix="hy-",
        inline=destination.Inline(font=True, background=False, responsive=True),
    )
    source = (
        "---\nconfig:\n  fontFamily: Inter, Helvetica, sans-serif\n---\n"
        "flowchart LR\n  a[Ingest] --> b[Store]\n"
    )
    [written] = render.render(
        [render.Diagram("p", source)], tmp_path / "o", settings, None, web
    )
    svg = (tmp_path / "o" / "p-dark.svg").read_text(encoding="utf-8")
    root = "hy-p-dark"
    opened = re.match(r"<svg\b[^>]*>", svg)
    assert opened and f'id="{root}"' in opened[0]
    viewbox = re.search(r'viewBox="[^ ]+ [^ ]+ ([^ ]+) ', opened[0])
    assert viewbox, "the viewBox stays, so the drawing scales"
    assert 'width="100%"' in opened[0] and " height=" not in opened[0]
    assert f"max-width: {viewbox[1]}px" in opened[0], "never wider than drawn"
    assert "background" not in opened[0], "the page's own background shows through"
    face = f'@font-face{{font-family:"{root}-font";'
    assert face in svg and "src:url(data:font/woff2;base64," in svg
    stacks = re.findall(r"font-family:\s*([^;}<>]+)", svg)
    inter = [stack for stack in stacks if "Inter" in stack]
    assert inter and all(stack.startswith(f'"{root}-font",') for stack in inter)
    own = re.sub(r'"http://www\.w3\.org/[^"]*"', "", svg)
    for outside in ("http:", "https:", "@import"):
        assert outside not in own
    assert render.unscoped(svg, root) == []
    assert written["svg"].endswith("p-dark.svg")


@pytest.mark.parametrize("motion", ["css", "hook", "none"])
def test_motion_runs_a_dot_down_each_arrow_or_marks_it_for_the_page(
    tmp_path, monkeypatch, motion
):
    monkeypatch.chdir(tmp_path)
    from merrow import paint

    painted = paint.from_entry(
        {
            "ink": "#FFFFFF",
            "fills": {"navy": {"stops": ["#081350", "#1259C9"]}},
            "classes": {"load": {"fill": "navy"}},
            "dots": {"colours": ["#2EA4F6", "#1FB87A"], "radius": 3, "seconds": 2},
        },
        lambda text: text,
        ("load",),
    )
    source = "flowchart LR\n  a_1[A]:::load --> b[B]\n  b --> c[C]\n  a_1 --> c\n  classDef load fill:#0E1F6E\n"
    settings = config.load()
    pages = settings.get("render")["themes"]
    where = destination.Destination(
        "web", {}, {"dark": pages["dark"]}, "none", "", motion=motion
    )
    with render.session(settings, where=where) as drawing:
        svg = drawing.draw("m", source, "dark", pages["dark"], None, painted)
        root = drawing.root("m", "dark")
        arrows = re.findall(r"<path [^>]*flowchart-link[^>]*>", svg)
        assert len(arrows) == 3
        steps = {
            group(r'data-id="[^"]*-L_(\w+?)_\d+"', arrow): arrow for arrow in arrows
        }
        dots = re.findall(rf'<path [^>]*class="{root}-dot"[^>]*>', svg)
        if motion == "hook":
            assert dots == [] and f"@keyframes {root}-flow" not in svg
            for ends, step, colour in [
                ("a_1_b", 0, "#2EA4F6"),
                ("b_c", 1, "#1FB87A"),
                ("a_1_c", 0, "#2EA4F6"),
            ]:
                arrow = steps[ends]
                assert " flow" in group(r'class="([^"]*)"', arrow)
                assert f"--step: {step}" in arrow and f'data-colour="{colour}"' in arrow
            return
        if motion == "none":
            assert dots == [] and 'flow"' not in svg and "--step" not in svg
            return
        assert len(dots) == 3 and all('pathLength="100"' in dot for dot in dots)
        path = re.compile(r'\sd="([^"]*)"')
        assert [group(path, dot) for dot in dots] == [
            group(path, arrow) for arrow in arrows
        ], "each dot runs the path of the arrow before it"
        assert f"@keyframes {root}-flow" in svg
        assert f"animation:{root}-flow 2s linear 2" in svg
        drawing.page.emulate_media(reduced_motion="reduce")
        names = drawing.page.evaluate(
            "([svg, cls]) => { const o = document.getElementById('o'); o.innerHTML = svg;"
            " return [...o.querySelectorAll('.' + cls)].map(d => getComputedStyle(d).animationName); }",
            [svg, f"{root}-dot"],
        )
        assert names == ["none"] * 3, "no dot moves under reduced motion"


@pytest.mark.parametrize(
    ("place", "pad", "clear"),
    [
        (
            "left",
            "padding-left: 28px",
            "range.getBoundingClientRect().left - logo.right",
        ),
        (
            "above",
            "padding-top: 28px",
            "range.getBoundingClientRect().top - logo.bottom",
        ),
    ],
    ids=["left", "above"],
)
def test_a_node_logo_sits_clear_of_its_label_in_the_themes_variant(
    tmp_path, monkeypatch, place, pad, clear
):
    monkeypatch.chdir(tmp_path)
    from merrow import paint

    packs = tmp_path / "packs"
    packs.mkdir()
    icons = {
        name: {
            "body": f'<rect width="8" height="8" fill="{fill}"/>',
            "width": 8,
            "height": 8,
        }
        for name, fill in (("box", "#111111"), ("box-dark", "#EEEEEE"))
    }
    (packs / "demo.json").write_text(
        json.dumps({"prefix": "demo", "icons": icons}), encoding="utf-8"
    )
    monkeypatch.setenv("MERROW_PACKS_DIR", str(packs))
    painted = paint.from_entry(
        {
            "ink": "#FFFFFF",
            "fills": {},
            "classes": {},
            "logo": {"size": 20, "place": place},
        },
        lambda text: text,
        (),
    )
    source = (
        f"---\nconfig:\n  themeCSS: '.node.logo .label foreignObject div {{ {pad} }}'\n---\n"
        "flowchart LR\n  a[Engine] --> b[Store]\n  class a logo\n  classDef logo color:#000\n"
        "  %% merrow:node-logo a demo:box\n"
    )
    settings = config.load()
    with render.session(settings) as drawing:
        for theme, look in settings.get("render")["themes"].items():
            svg = drawing.draw("l", source, theme, look, None, painted)
            fill = "#EEEEEE" if look.get("icon_suffix") else "#111111"
            placed = re.findall(
                r'<svg x="[^"]*" y="[^"]*" width="20" height="20"[^>]*>(.*?)</svg>', svg
            )
            assert len(placed) == 1 and f'fill="{fill}"' in placed[0], theme
            gap = drawing.page.evaluate(
                "svg => { const o = document.getElementById('o'); o.innerHTML = svg;"
                " const label = o.querySelector('g.node.logo g.label');"
                " const logo = label.querySelector('svg').getBoundingClientRect();"
                " const range = document.createRange(); range.selectNodeContents(label.querySelector('foreignObject span, foreignObject p'));"
                f" return {clear}; }}",
                svg,
            )
            assert gap >= 0, "the logo stays clear of the label text"
        with pytest.raises(render.RenderError, match="sets no logo.size"):
            drawing.draw("l", source, theme, look)


def test_a_png_destination_shoots_each_svg_at_its_scale_with_no_dots(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    import struct

    from merrow import paint

    painted = paint.from_entry(
        {
            "ink": "#FFFFFF",
            "fills": {},
            "classes": {},
            "dots": {"colours": ["#2EA4F6"], "radius": 4, "seconds": 2},
        },
        lambda text: text,
        (),
    )
    settings = config.load()
    pages = settings.get("render")["themes"]
    shot = {}
    for motion in ("css", "none"):
        where = destination.Destination(
            "web", {}, {"dark": pages["dark"]}, "none", "", motion=motion, png=True
        )
        item = render.Diagram(
            "p", "flowchart LR\n  a --> b\n", paints={"dark": painted}
        )
        [written] = render.render([item], tmp_path / motion, settings, None, where)
        assert written["png"] == [str(tmp_path / motion / "p-dark.png")]
        shot[motion] = (tmp_path / motion / "p-dark.png").read_bytes()
    svg = (tmp_path / "css" / "p-dark.svg").read_text(encoding="utf-8")
    assert 'class="d-p-dark-dot"' in svg, "the SVG runs dots"
    assert shot["css"] == shot["none"], "a still shows no dot"
    width = float(group(r'<svg[^>]* width="([\d.]+)"', svg))
    png_width = struct.unpack(">I", shot["css"][16:20])[0]
    assert abs(png_width - 2 * width) <= 2, "twice the SVG's size"


def test_dots_past_five_seconds_are_refused():
    from merrow import paint

    entry = {
        "ink": "#FFFFFF",
        "fills": {"navy": {"stops": ["#081350"]}},
        "classes": {},
        "dots": {"colours": ["#2EA4F6"], "seconds": 2, "passes": 3},
    }
    with pytest.raises(paint.PaintError, match="3 passes of 2 s run 6 s, past 5 s"):
        paint.from_entry(entry, lambda text: text, ())


@pytest.mark.parametrize("embed", [True, False], ids=["embedded", "system-font"])
def test_an_embedded_font_lays_each_label_out_in_its_box_with_no_inter_installed(
    tmp_path, monkeypatch, embed
):
    monkeypatch.chdir(tmp_path)
    settings = config.load()
    pages = settings.get("render")["themes"]
    web = destination.Destination(
        "web",
        {"column": 1200, "max_width": 1200, "max_height": 600},
        {"dark": pages["dark"]},
        "none",
        "",
        inline=destination.Inline(font=embed),
    )
    source = (
        "---\nconfig:\n  fontFamily: Inter, sans-serif\n---\n"
        "flowchart LR\n  a[Windows event collection] --> b[Security analytics warehouse]\n"
    )
    render.render([render.Diagram("f", source)], tmp_path / "o", settings, None, web)
    svg = (tmp_path / "o" / "f-dark.svg").read_text(encoding="utf-8")
    measure = (
        "async svg => { document.body.innerHTML = svg;"
        " await Promise.all([...document.fonts].map(face => face.load()));"
        " return [...document.querySelectorAll('g.node .nodeLabel')].map(label => {"
        " label.style.whiteSpace = 'nowrap'; label.style.display = 'inline-block';"
        " return label.getBoundingClientRect().width; }); }"
    )
    inter = f"<style>{font.font(settings).face()}</style>"
    with render.page(settings, [], head=inter) as (laid_out, _):
        drawn = laid_out.evaluate(measure, svg)
    # A page with no font in its head, so a label falls back to the host's own.
    with render.page(settings, []) as (fresh, _):
        shown = fresh.evaluate(measure, svg)
    gaps = [abs(a - b) for a, b in zip(drawn, shown, strict=True)]
    assert len(gaps) == 2
    if embed:
        assert max(gaps) <= 1, "each label reads at the width it was laid out at"
    else:
        assert max(gaps) > 1, "the host's own font draws a label at another width"


def test_render_names_the_diagram_mermaid_rejects(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    bad = tmp_path / "bad.mmd"
    bad.write_text("flowchart LR\n  a -->\n", encoding="utf-8")
    with pytest.raises(render.RenderError, match="bad"):
        render.render(list(render.diagrams(bad)), tmp_path / "out", config.load())
    monkeypatch.setattr(
        sys, "argv", ["merrow", "diagram", "render", "bad.mmd", "--out", "o"]
    )
    with pytest.raises(SystemExit) as stopped:
        run()
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith("merrow: bad")
    assert "Traceback" not in err


def test_a_diagram_reaches_no_network(tmp_path, monkeypatch, site):
    root, base = site
    (root / "beacon.png").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)
    page = tmp_path / "beacon.mmd"
    page.write_text(
        f'flowchart LR\n  a["<img src={base}/beacon.png>"] --> b@{{ img: "{base}/beacon.png" }}\n',
        encoding="utf-8",
    )
    requests: list[str] = []
    original = SimpleHTTPRequestHandler.log_message
    monkeypatch.setattr(
        SimpleHTTPRequestHandler,
        "log_message",
        lambda self, *args: requests.append(self.path) or original(self, *args),
    )
    # An image shape can't load its blocked image, so its render fails by name.
    with contextlib.suppress(render.RenderError):
        render.render(list(render.diagrams(page)), tmp_path / "out", config.load())
    assert requests == []


GITHUB = """destinations:
  github:
    extends: page
    themes:
      dark: {background: "#0D1117"}
"""


@pytest.mark.parametrize("where", ["page", "github", "slide"])
def test_diagram_render_draws_each_theme_in_its_own_look(tmp_path, monkeypatch, where):
    monkeypatch.chdir(tmp_path)
    repo = tmp_path / "realm"
    repo.mkdir()
    (repo / "merrow.yaml").write_text(GITHUB, encoding="utf-8")
    monkeypatch.setenv("MERROW_REFERENCES", json.dumps([str(repo)]))
    page = tmp_path / "page.md"
    page.write_text(
        "# Login\n\n```mermaid\nsequenceDiagram\n"
        "    accTitle: L4 Detail -- Login\n    accDescr: A sign-in.\n"
        "    a->>b: hi\n```\n",
        encoding="utf-8",
    )
    command = ["diagram", "render", str(page), "--out", "out", "--destination", where]
    result = CliRunner().invoke(app, command)
    assert result.exit_code == 0, result.output
    pages = destination.load(config.load(), where).themes
    wanted = {
        "page": {"light": "#FFFFFF", "dark": "#1B1B1D"},
        "github": {"light": "#FFFFFF", "dark": "#0D1117"},
        "slide": {"light": "#FFFFFF"},
    }[where]
    assert {theme: look["background"] for theme, look in pages.items()} == wanted
    written = sorted(path.name for path in (tmp_path / "out").iterdir())
    assert written == sorted(f"page-1-{theme}.svg" for theme in wanted)
    for theme, look in pages.items():
        svg = (tmp_path / "out" / f"page-1-{theme}.svg").read_text(encoding="utf-8")
        hexed = look["background"].lstrip("#")
        rgb = ", ".join(str(int(hexed[i : i + 2], 16)) for i in (0, 2, 4))
        assert f"stroke:rgb({rgb})" in svg, f"{theme} halo is its page"


PLAIN = """profiles:
  plain:
    extends: house
    front:
      flowchart: |-
        ---
        config:
          theme: base
        ---
"""


def test_diagram_render_keeps_the_profile_a_diagram_carries(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    repo = tmp_path / "realm"
    repo.mkdir()
    (repo / "merrow.yaml").write_text(PLAIN, encoding="utf-8")
    monkeypatch.setenv("MERROW_REFERENCES", json.dumps([str(repo)]))
    flows = {
        "plain": "---\nconfig:\n  theme: base\n---\nflowchart LR\n  a --> b\n",
        "house": "%% merrow:begin\n%% merrow:end\nflowchart LR\n  a --> b\n",
    }
    for name, text in flows.items():
        (tmp_path / f"{name}.mmd").write_text(text, encoding="utf-8")
    command = ["diagram", "render", "plain.mmd", "house.mmd", "--out", "out"]
    result = CliRunner().invoke(app, command)
    assert result.exit_code == 0, result.output
    for theme in ("light", "dark"):
        plain = (tmp_path / "out" / f"plain-{theme}.svg").read_text(encoding="utf-8")
        house = (tmp_path / "out" / f"house-{theme}.svg").read_text(encoding="utf-8")
        assert "letter-spacing:-0.01em" in house, "house takes the house look"
        assert "letter-spacing:-0.01em" not in plain, "plain keeps its own look"


def test_diagram_render_refuses_two_diagrams_of_one_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "demo.md").write_text(
        "```mermaid\nflowchart LR\n  a --> b\n```\n", encoding="utf-8"
    )
    (tmp_path / "demo-1.mmd").write_text("flowchart LR\n  c --> d\n", encoding="utf-8")
    command = ["diagram", "render", "demo.md", "demo-1.mmd", "--out", "out"]
    result = CliRunner().invoke(app, command)
    assert result.exit_code == 2
    assert "both write demo-1" in result.output
    assert not (tmp_path / "out").exists()


def test_a_group_icon_puts_nothing_that_runs_or_reaches_out_in_the_page(
    tmp_path, monkeypatch, site
):
    root, base = site
    monkeypatch.chdir(tmp_path)
    packs = tmp_path / "packs"
    packs.mkdir()
    body = (
        f"<style>@import url({base}/a.css);</style>"
        f'<image href="{base}/b.png" onerror="alert(1)" width="8" height="8"/>'
        '<rect width="8" height="8" onclick="alert(2)" style="fill:red"/>'
        "<script>alert(3)</script><foreignObject><div>x</div></foreignObject>"
        f'<embed src="{base}/c"/><object data="{base}/d"/>'
    )
    pack = {"prefix": "demo", "icons": {"box": {"body": body, "width": 8, "height": 8}}}
    (packs / "demo.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setenv("MERROW_PACKS_DIR", str(packs))
    source = tmp_path / "g.mmd"
    source.write_text(
        'flowchart LR\n  subgraph grp["Group"]\n    a --> b\n  end\n'
        "  %% merrow:group-icon grp demo:box\n",
        encoding="utf-8",
    )
    requests: list[str] = []
    original = SimpleHTTPRequestHandler.log_message
    monkeypatch.setattr(
        SimpleHTTPRequestHandler,
        "log_message",
        lambda self, *args: requests.append(self.path) or original(self, *args),
    )
    [first, *_] = render.render(
        list(render.diagrams(source)), tmp_path / "o", config.load()
    )
    svg = (tmp_path / "o" / f"g-{first['theme']}.svg").read_text(encoding="utf-8")
    assert "fill:red" in svg, "the artwork stays"
    for gone in (
        "onerror",
        "onclick",
        "<script",
        "<style>@import",
        "foreignObject><div",
        "<embed",
        "<object",
        base,
    ):
        assert gone not in svg, gone
    assert requests == []
