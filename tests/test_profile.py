import json
import re

import pytest
from typer.testing import CliRunner

from merrow import config, destination, objects, profile, write
from merrow.cli import app
from merrow.graph import Edge, Graph, Group, Node
from merrow.lint import diagram_check as dc

REALM = {"color": {"role": {"load": {"$type": "color", "$value": "#123456"}}}}


def realm(monkeypatch, tmp_path, merrow_yaml, tokens=None):
    monkeypatch.chdir(tmp_path)
    repo = tmp_path / "realm"
    repo.mkdir()
    (repo / "merrow.yaml").write_text(merrow_yaml, encoding="utf-8")
    if tokens is not None:
        (repo / "realm.tokens.json").write_text(json.dumps(tokens), encoding="utf-8")
    monkeypatch.setenv("MERROW_REFERENCES", json.dumps([str(repo)]))
    return config.load()


def luminance(hex_colour):
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def test_every_full_weight_class_border_reads_at_3_to_1_on_paper(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    house = profile.load(config.load(), "house")
    paper = luminance("#FFFFFF")
    full = [ln for ln in house.class_lines if "stroke-width:3px" in ln]
    assert len(full) == 9, "six data-flow classes and three role classes"
    for line in full:
        stroke = line.split("stroke:")[1][:7]
        ratio = (paper + 0.05) / (luminance(stroke) + 0.05)
        assert ratio >= 3, f"{line}: {ratio:.2f} to 1"


def test_a_realm_token_file_restyles_every_alias_to_it(monkeypatch, tmp_path):
    settings = realm(
        monkeypatch,
        tmp_path,
        "profiles:\n  house:\n    tokens: [profiles/house.tokens.json, realm.tokens.json]\n",
        REALM,
    )
    house = profile.load(settings)
    assert "classDef load fill:#FFFFFF,stroke:#123456," in "\n".join(house.class_lines)
    assert "stroke:#123456" in house.boundary, "color.group aliases color.role.load"
    assert 'clusterBorder: "#123456"' in house.fronts["flowchart"]
    assert ".load .label-icon{color:#123456}" in house.fronts["flowchart"]
    assert "#0072B2" not in house.fronts["flowchart"]


BRAND = """profiles:
  brand:
    extends: house
    tokens: [profiles/house.tokens.json, realm.tokens.json]
    themes:
      dark:
        tokens: [profiles/house.tokens.json, realm.tokens.json, dark.tokens.json]
"""
NAVY = {"color": {"group": {"$type": "color", "$value": "#000647"}}}
BLUE = {"color": {"group": {"$type": "color", "$value": "#2EA4F6"}}}


def test_a_profile_extending_house_restyles_it_per_theme(monkeypatch, tmp_path):
    settings = realm(monkeypatch, tmp_path, BRAND, NAVY)
    (tmp_path / "realm" / "dark.tokens.json").write_text(
        json.dumps(BLUE), encoding="utf-8"
    )
    house = profile.load(settings, "house")
    light = profile.load(settings, "brand", "light")
    dark = profile.load(settings, "brand", "dark")
    assert "stroke:#0072B2" in house.boundary, "house is untouched"
    assert "stroke:#000647" in light.boundary
    assert "stroke:#2EA4F6" in dark.boundary
    assert light.class_lines == house.class_lines, "only the group colour moved"
    assert light.limits == house.limits, "the rest comes from house"


PAINTED = """profiles:
  web:
    extends: house
    tokens: [profiles/house.tokens.json, realm.tokens.json]
    paint:
      ink: "{web.ink}"
      fills:
        navy: {stops: ["{web.navy.0}", "{web.navy.1}"], angle: 90}
      classes:
        load: {fill: navy, glow: true}
      glow: {std_deviation: 6, colour: "{web.blue}", opacity: 0.6}
"""


def _web(ink: str) -> dict:
    colour = {"$type": "color"}
    return {
        "web": {
            "ink": colour | {"$value": ink},
            "blue": colour | {"$value": "#2EA4F6"},
            "navy": {
                "0": colour | {"$value": "#081350"},
                "1": colour | {"$value": "{web.blue.dark}"},
            },
            "blue.dark": colour | {"$value": "#1259C9"},
        }
    }


@pytest.mark.parametrize(
    ("ink", "said"),
    [
        ("#FFFFFF", None),
        ("#081350", "class load: text #081350 on #081350 in fill navy is 1.00:1"),
    ],
    ids=["white-on-navy-loads", "navy-on-navy-is-refused"],
)
def test_a_profiles_paint_loads_its_fills_and_checks_its_text(
    monkeypatch, tmp_path, ink, said
):
    settings = realm(monkeypatch, tmp_path, PAINTED, _web(ink))
    if said:
        with pytest.raises(profile.ProfileError, match=re.escape(said)):
            profile.load(settings, "web")
        return
    web = profile.load(settings, "web")
    assert web.paint is not None
    assert web.paint.fills["navy"].stops == ("#081350", "#1259C9"), (
        "an alias to an alias resolves"
    )
    assert web.paint.classes == {"load": "navy"} and web.paint.glows == {"load"}
    assert profile.load(settings, "house").paint is None


@pytest.mark.parametrize(
    ("theme", "page_ink", "page"),
    [("light", "#0F172A", "#FFFFFF"), ("dark", "#E2E8F0", "#1B1B1D")],
    ids=["light", "dark"],
)
def test_house_draws_icons_on_a_card_and_text_in_the_page_colour(
    monkeypatch, tmp_path, theme, page_ink, page
):
    monkeypatch.chdir(tmp_path)
    house = profile.load(config.load(), "house", theme)
    flow, other = house.fronts["flowchart"], house.fronts["other"]
    assert 'nodeBorder: "#334155"' in flow, "icons stay slate on their card"
    assert f".icon-shape p{{background:transparent!important;color:{page_ink}}}" in flow
    assert f'signalTextColor: "{page_ink}"' in other
    assert f".messageText{{paint-order:stroke;stroke:{page}" in other


@pytest.mark.parametrize(
    ("merrow_yaml", "said"),
    [
        (
            "profiles:\n  a: {extends: b}\n  b: {extends: a}\n",
            "profiles extend in a loop: a -> b -> a",
        ),
        ("profiles:\n  a: {extends: a}\n", "profiles extend in a loop: a -> a"),
        ("profiles:\n  a: {extends: nothing}\n", "no profile nothing"),
    ],
    ids=["loop", "self", "missing_parent"],
)
def test_a_broken_extends_is_named(monkeypatch, tmp_path, merrow_yaml, said):
    settings = realm(monkeypatch, tmp_path, merrow_yaml)
    with pytest.raises(profile.ProfileError, match=said):
        profile.load(settings, "a")


@pytest.mark.parametrize(
    ("merrow_yaml", "env", "family"),
    [
        ("{}\n", None, "Inter, -apple-system"),
        (
            "font: [Arial, Helvetica, sans-serif]\n",
            None,
            "Arial, Helvetica, sans-serif",
        ),
        ("{}\n", "Verdana, sans-serif", "Verdana, sans-serif"),
        ("font: Arial\n", "", "Inter, -apple-system"),
    ],
    ids=["profile_font", "forced_list", "forced_by_env", "empty_env_unforces"],
)
def test_a_forced_font_replaces_every_font_family(
    monkeypatch, tmp_path, merrow_yaml, env, family
):
    if env is not None:
        monkeypatch.setenv("MERROW_FONT", env)
    house = profile.load(realm(monkeypatch, tmp_path, merrow_yaml))
    for front in house.fronts.values():
        assert f"fontFamily: {family}" in front
    if family != "Inter, -apple-system":
        assert all("Inter" not in front for front in house.fronts.values())


@pytest.mark.parametrize(
    ("merrow_yaml", "tokens", "error", "said"),
    [
        (
            "profiles:\n  house:\n    class_defaults:\n      color: '{color.nope}'\n",
            None,
            profile.ProfileError,
            "no token color.nope",
        ),
        (
            "profiles:\n  house:\n    tokens: [profiles/house.tokens.json, realm.tokens.json]\n",
            {
                "color": {
                    "ink": {"$value": "{color.paper}"},
                    "paper": {"$value": "{color.ink}"},
                }
            },
            profile.ProfileError,
            "nest deeper",
        ),
        ("profile: nothing\n", None, profile.ProfileError, "no profile nothing"),
        (
            "profiles:\n  house:\n    lint: {layout_waive: '^skip arrow'}\n",
            None,
            profile.ProfileError,
            r"profile house sets lint.layout_waive: .* under lint.waive",
        ),
        (
            "profiles:\n  house:\n    lint: {waive: [skip-arrow, skip-arow]}\n",
            None,
            profile.ProfileError,
            "profile house waives skip-arow, which is no lint finding",
        ),
        (
            "profiles:\n  house:\n    lint: {waive: [figure-numbers]}\n",
            None,
            profile.ProfileError,
            "profile house waives figure-numbers, a finding on the page",
        ),
        (
            "profiles:\n  house:\n    lint: {warn: [row-line, row-lien]}\n",
            None,
            profile.ProfileError,
            "profile house warns on row-lien, which is no lint finding",
        ),
        (
            "profiles:\n  house:\n    lint: {warn: [h1-anchor]}\n",
            None,
            profile.ProfileError,
            "profile house warns on h1-anchor, a finding on the page",
        ),
        (
            "profiles:\n  house:\n    limits: {column: 700}\n",
            None,
            profile.ProfileError,
            r"profile house sets limits.column: .* destinations.<name>.limits.column",
        ),
        (
            "profiles:\n  house:\n    tokens: [missing.tokens.json]\n",
            None,
            FileNotFoundError,
            "missing.tokens.json",
        ),
        (
            "profile: mine\nprofiles:\n  mine:\n    tokens: [profiles/house.tokens.json]\n",
            None,
            profile.ProfileError,
            "profile mine has no class_properties: set it, or extend a profile that does",
        ),
        (
            "profiles:\n  house:\n    layout: {max_ranks: -1}\n",
            None,
            profile.ProfileError,
            "layout.max_ranks can't be negative",
        ),
        (
            "profiles:\n  house:\n    default_class: nope\n",
            None,
            profile.ProfileError,
            "default_class nope isn't one of its classes",
        ),
    ],
    ids=[
        "unknown_token",
        "alias_loop",
        "unknown_profile",
        "waiver_by_text",
        "waiver_of_no_finding",
        "waiver_of_a_page_finding",
        "warning_of_no_finding",
        "warning_of_a_page_finding",
        "page_limit_in_a_profile",
        "missing_token_file",
        "a_key_left_out",
        "no_ranks",
        "unknown_default_class",
    ],
)
def test_a_broken_profile_is_named(
    monkeypatch, tmp_path, merrow_yaml, tokens, error, said
):
    settings = realm(monkeypatch, tmp_path, merrow_yaml, tokens)
    with pytest.raises(error, match=said):
        profile.load(settings)


SITE = """destinations:
  site:
    extends: page
    limits: {column: 692}
    mermaid: all
    themes:
      dark: {background: "#0D1117"}
"""


def test_a_destination_extending_page_changes_what_it_names(monkeypatch, tmp_path):
    settings = realm(monkeypatch, tmp_path, SITE)
    page = destination.load(settings)
    assert (page.name, page.limits) == (
        "page",
        {"column": 860, "max_width": 1250, "max_height": 600},
    ), "page is the default and holds the limits house had"
    pages = settings.get("render")["themes"]
    github_dark = {"chart_canvas": "#0D1117"}
    assert page.themes == {
        "light": pages["light"],
        "dark": pages["dark"] | github_dark,
    }, "page renders every configured theme, a chart on GitHub's dark page"
    site = destination.load(settings, "site")
    assert site.limits == {**page.limits, "column": 692}
    assert site.themes == {
        "light": pages["light"],
        "dark": pages["dark"] | {"background": "#0D1117"},
    }, "a theme entry replaces the one it extends, so the chart canvas is the token's"
    slide = destination.load(settings, "slide")
    assert slide.limits == {"column": 1600, "max_width": 2400, "max_height": 1600}
    assert list(slide.themes) == ["light"]
    video = destination.load(settings, "video")
    assert video.limits == slide.limits, "video extends slide"
    assert list(video.themes) == ["light", "dark"]
    # Charts: (scale, a PNG by default, PNG scales, frame).
    charts = {
        where.name: (
            where.chart["scale"],
            where.chart["png"],
            where.chart["png_scales"],
            where.chart.get("frame"),
        )
        for where in (page, slide, video)
    }
    assert charts == {
        "page": (1, False, [2], None),
        "slide": (1.7, True, [2], [1600, 900]),
        "video": (2, True, [1, 2], [1920, 1080]),
    }
    # A fence stays a fence where the renderer draws it: (plain, with an icon node).
    forms = {
        where.name: (where.images(False), where.images(True))
        for where in (page, site, slide)
    }
    assert forms == {
        "page": (False, True),
        "site": (False, False),
        "slide": (True, True),
    }
    assert (page.id_prefix, page.inline) == ("d-", None), "a linked file, d- ids"


@pytest.mark.parametrize(
    ("where", "drawn"),
    [("page", "flowchart LR"), ("portrait", "flowchart TB")],
    ids=["the_files_own", "the_destinations"],
)
def test_a_destination_direction_draws_every_diagram_its_way(
    monkeypatch, tmp_path, where, drawn
):
    realm(
        monkeypatch,
        tmp_path,
        "destinations:\n  portrait:\n    extends: page\n    direction: TB\n",
    )
    path = tmp_path / "pipe.yaml"
    path.write_text(
        "title: L2 Services -- Pipe\ndescription: A sends to B.\n"
        "nodes:\n  - {id: a, label: A}\n  - {id: b, label: B}\n"
        "edges:\n  - {source: a, target: b}\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    result = CliRunner().invoke(
        app, ["graph", "render", str(path), "--out", str(out), "--destination", where]
    )
    assert result.exit_code == 0, result.output
    assert f"\n{drawn}\n" in (out / "pipe.mmd").read_text(encoding="utf-8")


def test_an_inline_destination_holds_its_prefix_and_how_it_writes(
    monkeypatch, tmp_path
):
    settings = realm(
        monkeypatch,
        tmp_path,
        "destinations:\n  web:\n    extends: page\n    id_prefix: hy-\n"
        "    inline: {font: embed, background: transparent, responsive: true, max_bytes: 150000}\n"
        "  bare:\n    extends: page\n    inline: {}\n",
    )
    web = destination.load(settings, "web")
    assert web.id_prefix == "hy-"
    assert web.inline == destination.Inline(
        font=True, background=False, responsive=True, max_bytes=150000
    )
    assert destination.load(settings, "bare").inline == destination.Inline(), (
        "an empty entry keeps the theme's background and the drawn size, no font, no cap"
    )


ICON_PAGE = """# Deploy

The cluster sits in one zone.

```mermaid
flowchart LR
    accTitle: L4 Detail -- Deploy
    accDescr: A server.
    a@{ icon: "carbon:server", label: "A" }
```

*Figure 1. L4 Detail -- Deploy.* Up: top of demo.
"""


@pytest.mark.parametrize(
    ("name", "where", "said"),
    [
        ("page.md", "page", "an icon node in a fence"),
        ("page.md", "site", None),
        ("page.md", "slide", "a Mermaid fence: this destination draws no Mermaid"),
        ("page.mmd", "page", None),
    ],
    ids=["page", "a_site_that_loads_packs", "slide", "a_mmd_file_is_no_page"],
)
def test_a_fence_the_destination_cant_draw_is_named(
    monkeypatch, tmp_path, capsys, name, where, said
):
    realm(monkeypatch, tmp_path, SITE)
    path = tmp_path / name
    path.write_text(ICON_PAGE, encoding="utf-8")
    dc.main([str(path), "--no-render", "--json", "--destination", where])
    report = json.loads(capsys.readouterr().out)
    fences = [
        problem
        for entry in report["diagrams"]
        for problem in entry["problems"]
        if problem.startswith("[fence]")
    ]
    if said is None:
        assert fences == []
    else:
        assert len(fences) == 1
        assert said in fences[0]
        assert fences[0].endswith(f"(destination {where})")
    monkeypatch.setenv("MERROW_DESTINATION", "site")
    assert destination.load(config.load()).name == "site"


@pytest.mark.parametrize(
    ("merrow_yaml", "said"),
    [
        ("{}\n", "no destination a"),
        ("destinations:\n  a: {extends: a}\n", "destinations extend in a loop: a -> a"),
        ("destinations:\n  a: {extends: nothing}\n", "no destination nothing"),
        (
            "destinations:\n  a:\n    limits: {column: 1, max_width: 2}\n",
            "destination a has no limits.max_height",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    limits: {nodes: 30}\n",
            "destination a sets limits.nodes: .* go in a profile",
        ),
        (
            "destinations:\n  a:\n    limits: {column: 1, max_width: 2, max_height: 3}\n",
            "destination a has mermaid unset: one of all, no-icons, none",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    mermaid: sometimes\n",
            "destination a has mermaid sometimes: one of all, no-icons, none",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    images: {themes: [sepia]}\n",
            "destination a renders theme sepia, which render.themes doesn't define",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    motion: smil\n",
            "destination a has motion smil: one of css, hook, none",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    direction: BT\n",
            "destination a has direction 'BT': LR or TB",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    png: yes please\n",
            "destination a has png 'yes please': true or false",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    png_scales: [2, 0]\n",
            r"destination a has png_scales \[2, 0\]: a list of numbers above 0",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    id_prefix: 9x\n",
            "destination a has id_prefix '9x': a letter, then",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    inline: embed\n",
            "destination a has inline 'embed': a mapping",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    inline: {fonts: embed}\n",
            "destination a sets inline.fonts: inline takes font, background, responsive, max_bytes",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    inline: {background: none}\n",
            "destination a has inline.background 'none': one of theme, transparent",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    inline: {responsive: yes please}\n",
            "destination a has inline.responsive 'yes please': one of true, false",
        ),
        (
            "destinations:\n  a:\n    extends: page\n    inline: {max_bytes: -1}\n",
            r"destination a has inline.max_bytes -1: a whole number of bytes, 0 for no limit",
        ),
    ],
    ids=[
        "unknown",
        "loop",
        "missing_parent",
        "missing_limit",
        "a_profiles_limit",
        "no_mermaid",
        "unknown_mermaid",
        "unknown_theme",
        "unknown_motion",
        "bottom_up",
        "png_word",
        "png_zero_scale",
        "prefix_digit_first",
        "inline_not_a_mapping",
        "inline_unknown_key",
        "inline_unknown_background",
        "inline_word_for_a_bool",
        "inline_negative_bytes",
    ],
)
def test_a_broken_destination_is_named(monkeypatch, tmp_path, merrow_yaml, said):
    settings = realm(monkeypatch, tmp_path, merrow_yaml)
    with pytest.raises(profile.ProfileError, match=said):
        destination.load(settings, "a")
    path = tmp_path / "flow.mmd"
    path.write_text("flowchart LR\n    a --> b\n", encoding="utf-8")
    with pytest.raises(profile.ProfileError, match=said):
        dc.main([str(path), "--no-render", "--destination", "a"])


def test_profile_show_prints_the_blocks_lint_holds_diagrams_to(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    house = profile.load(config.load(), "house")
    runner = CliRunner()
    shown = runner.invoke(app, ["profile", "show"])
    assert shown.exit_code == 0
    assert shown.output.startswith(house.fronts["flowchart"] + "\n")
    assert all(line in shown.output for line in house.class_lines)
    other = runner.invoke(app, ["profile", "show", "house", "--family", "other"])
    assert other.output == house.fronts["other"] + "\n"
    assert runner.invoke(app, ["profile", "show", "--family", "gantt"]).exit_code == 2


KUBE = """profiles:
  k8s:
    extends: house
    icon_node: '@{ icon: "{node.icon}", label: "{node.text}", pos: "b", h: {node.size} }'
    icon_packs: [k8s]
objects:
  k8s.api: {label: API server, icon: "k8s:api"}
  k8s.kubelet: {label: kubelet, icon: "k8s:kubelet"}
  k8s.k-proxy: {label: kube-proxy, icon: "k8s:k-proxy"}
"""


def test_a_reference_repo_draws_another_publishers_icons_in_the_house_look(
    monkeypatch, tmp_path
):
    packs = tmp_path / "packs"
    packs.mkdir()
    icon = {"body": "<rect/>", "height": 17}
    pack = {
        "prefix": "k8s",
        "icons": dict.fromkeys(["api", "kubelet", "k-proxy"], icon),
    }
    (packs / "k8s.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setenv("MERROW_PACKS_DIR", str(packs))
    settings = realm(monkeypatch, tmp_path, KUBE)
    graph = Graph(
        [
            Node("kubelet", object="k8s.kubelet", group="nodes"),
            Node("kproxy", object="k8s.k-proxy", group="nodes"),
            Node("api", object="k8s.api", group="cp"),
        ],
        [Edge("nodes", "api")],
        [Group("nodes", "Nodes x2"), Group("cp", "Control plane")],
    )
    shown = profile.load(settings, "k8s")
    source = write.diagram(
        graph,
        shown,
        objects.library(settings),
        "L2 Services -- Cluster",
        "Nodes call the API server.",
    )
    assert 'api@{ icon: "k8s:api", label: "API server", pos: "b", h: 17 }' in source
    assert "kubelet ~~~ kproxy" not in source, (
        "a group the flow leaves whole stays a column"
    )
    block = dc.Block("cluster.mmd", source, None, None)
    assert dc.source_problems(block, frozenset(), shown) == []
