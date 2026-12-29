"""merrow command line: `merrow <noun> <verb>`."""

import json
import re
import shutil
import sys
from collections.abc import Mapping
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml
from scalo.cli import Argument, Option, Typer
from scalo.cli.version import version_option
from scalo.logger import logger
from typer import BadParameter, Exit

from merrow import (
    MerrowError,
    apply,
    browser,
    bundle,
    config,
    destination,
    objects,
    packs,
    patterns,
    profile,
    render,
    spec,
    write,
)
from merrow.lint import diagram_check, findings
from merrow.sources import lock

app = Typer(
    help="Style, render and lint Mermaid diagrams and charts.", no_args_is_help=True
)
# The modules each extra brings, which a core install lacks.
config_app = Typer(help="The resolved configuration.", no_args_is_help=True)
tools_app = Typer(
    help="The pinned Mermaid and chart bundles, the browser render runs on, and clip's VHS.",
    no_args_is_help=True,
)
source_app = Typer(
    help="Publisher sources: detect releases, pin, fetch.", no_args_is_help=True
)
diagram_app = Typer(help="Diagrams: render to SVG and lint.", no_args_is_help=True)
pack_app = Typer(help="Icon packs built from publisher sources.", no_args_is_help=True)
profile_app = Typer(help="Profiles: the look a diagram takes.", no_args_is_help=True)
skill_app = Typer(help="The agent skill merrow ships.", no_args_is_help=True)
graph_app = Typer(
    help="Diagram files: a Graph or an L2 pattern, drawn in a profile.",
    no_args_is_help=True,
)
app.add_typer(config_app, name="config")
app.add_typer(tools_app, name="tools")
app.add_typer(source_app, name="source")
app.add_typer(pack_app, name="pack")
app.add_typer(diagram_app, name="diagram")
app.add_typer(profile_app, name="profile")
app.add_typer(graph_app, name="graph")
app.add_typer(skill_app, name="skill")
chart_app = Typer(
    help="Charts: a data file and a chart file, drawn to SVG and linted.",
    no_args_is_help=True,
)
app.add_typer(chart_app, name="chart")
clip_app = Typer(
    help="Clips: a terminal or web walkthrough as an animated image or video.",
    no_args_is_help=True,
)
app.add_typer(clip_app, name="clip")


@app.callback()
def main(version: bool = version_option("merrow")) -> None:
    """Style, render and lint Mermaid diagrams and charts."""


def _needs(extra: str, command: str) -> None:
    """Stop with the install line when an extra this command needs isn't installed.

    Raises:
        Exit: Code 2, a module of the extra is missing.
    """
    if not packs.installed(extra):
        print(
            f"merrow: {command} needs merrow[{extra}]: "
            "uv tool install --python 3.15 'merrow[all]'",
            file=sys.stderr,
        )
        raise Exit(2)


@config_app.command("get")
def config_get() -> None:
    """Print the resolved settings as JSON, `objects` with every built pack's icons."""
    settings = config.load()
    shown = {key.lower(): value for key, value in settings.as_dict().items()}
    generated = {
        key: {
            field: value
            for field, value in asdict(found).items()
            if value and field != "id"
        }
        for key, found in objects.generated(settings).items()
    }
    shown["objects"] = generated | (shown.get("objects") or {})
    print(json.dumps(shown))


@profile_app.command("show")
def profile_show(
    name: str = Argument("", help="Profile name, default the configured one"),
    family: str = Option(
        "flowchart", help="Diagram family: flowchart, or other for the rest"
    ),
) -> None:
    """Print a profile's frontmatter, class lines and subgraph boundary style."""
    shown = profile.load(config.load(), name or None)
    if family not in shown.fronts:
        raise BadParameter(f"{family}: one of {', '.join(shown.fronts)}")
    print(shown.fronts[family])
    if family == "flowchart":
        print(
            "\n".join(
                ["", *shown.class_lines, "", f"style <subgraph> {shown.boundary}"]
            )
        )


@tools_app.command("ensure")
def tools_ensure(
    install_deps: bool = Option(
        False,
        "--install-deps",
        help="Also install the browser's system libraries (Debian and Ubuntu, asks for sudo)",
    ),
    clip: bool = Option(
        False,
        "--clip",
        help="Also fetch the pinned VHS and check ffmpeg can write the clip formats",
    ),
) -> None:
    """Fetch the pinned Mermaid and chart bundles and install the browser if missing, then print them."""
    _needs("render", "tools ensure")
    settings = config.load()
    browser.ensure(settings, deps=install_deps)
    charts = {
        wanted["package"]: {
            "version": bundle.version(settings, wanted["package"]),
            "bundle": str(bundle.fetch(settings, wanted)),
        }
        for wanted in settings.get("chart")["bundles"]
    }
    shown: dict[str, Any] = {
        "mermaid": bundle.version(settings),
        "bundle": str(bundle.path(settings)),
        "charts": charts,
        "browser": settings.get("browser"),
    }
    if clip:
        shown["clip"] = _clip_tools(settings)
    print(json.dumps(shown))


def _clip_tools(settings: Any) -> dict[str, Any]:
    """Fetch VHS and check ttyd and ffmpeg, returning what `tools ensure --clip` prints.

    Raises:
        ClipError: ttyd or ffmpeg is missing, or ffmpeg can't write a format `clip.formats` names.
    """
    from merrow.clip import encode, publish, vhs

    binary = vhs.ensure(settings)
    ttyd = vhs.ttyd_path()
    ffmpeg = encode.ffmpeg_path(settings)
    encode.check(ffmpeg, settings, publish.formats(settings))
    lacking = encode.missing(ffmpeg, settings, list(encode.FORMATS))
    return {
        "vhs": str(binary),
        "version": settings.get("clip")["vhs"]["version"],
        "ttyd": ttyd,
        "ffmpeg": ffmpeg,
        "formats": {name: name not in lacking for name in encode.FORMATS},
    }


@pack_app.command("build")
def pack_build(
    source_ids: list[str] = Argument(help="Source ids from the `sources` config"),
    from_path: Path | None = Option(
        None,
        "--from",
        help="A download to build from, with one source. Default: the locked download, fetched.",
    ),
) -> None:
    """Build each source into the packs dir and print a JSON line for each.

    Raises:
        BadParameter: An unknown source or format, or `--from` with several sources.
    """
    _needs("packs", "pack build")
    settings = config.load()
    if from_path and len(source_ids) > 1:
        raise BadParameter("--from builds one source: name only that one")
    known = config.sources(settings)
    for source_id in source_ids:
        if source_id not in known:
            raise BadParameter(f"no source {source_id!r} in the sources config")
    for source_id in source_ids:
        try:
            print(json.dumps(packs.build(settings, source_id, from_path)))
        except packs.UnlockedError as error:
            raise BadParameter(str(error)) from error


@source_app.command("update")
def source_update(
    lock_path: Path = Option(..., "--lock", help="The lock file to rewrite"),
) -> None:
    """Detect each source's newest release, re-pin what moved, rewrite the lock.

    Prints one JSON object per changed or failed source. Exits 1 when any failed.
    """
    _needs("packs", "source update")
    from merrow.sources import detect

    settings = config.load()
    limits = config.limits(settings)
    sources = list(config.sources(settings).values())
    found = detect.detect(
        sources, settings.get("tokens") or {}, limits.detect_timeout_seconds
    )
    pins, changes = detect.update(sources, lock.read(lock_path), found, limits)
    lock.write(lock_path, pins)
    for change in changes:
        print(json.dumps(asdict(change)))
    if any(change.error for change in changes):
        raise Exit(1)


@source_app.command("fetch")
def source_fetch(
    source_ids: list[str] | None = Argument(
        None, help="Source ids. Default: every locked one"
    ),
) -> None:
    """Download each locked source into the cache, checked against its SHA-256."""
    _needs("packs", "source fetch")
    settings = config.load()
    pins = lock.pins(settings.get("lock"))
    limits = config.limits(settings)
    for source_id in source_ids or sorted(pins):
        try:
            path = packs.fetch_locked(settings, source_id, limits)
        except packs.UnlockedError as error:
            raise BadParameter(str(error)) from error
        print(json.dumps({"source": source_id, "path": str(path)}))


@diagram_app.command("render")
def diagram_render(
    files: list[Path] = Argument(
        help="`.mmd` files, or Markdown whose mermaid fences render"
    ),
    out_dir: Path = Option(..., "--out", help="Directory for the SVGs"),
    where: str = Option(
        "", "--destination", help="Destination, default the configured one"
    ),
) -> None:
    """Render each diagram once per theme of the destination. Prints one JSON line per SVG.

    A diagram a profile manages takes that profile's look in each theme first,
    so a dark render isn't the light frontmatter on a dark page. Its profile is
    the one whose frontmatter it carries, else the configured one.

    Raises:
        BadParameter: Two diagrams write one name, or a diagram can't take its profile.
    """
    _needs("render", "diagram render")
    settings = config.load()
    target = destination.load(settings, where or None)
    pages = target.themes
    found = [(path, item) for path in files for item in render.diagrams(path)]
    _one_name_each([(path, item.name) for path, item in found])
    packs.ensure_for(
        settings, [ref for _, item in found for ref in packs.mermaid_refs(item.source)]
    )
    by_ref = objects.by_class_name(objects.library(settings))
    looks = apply.Looks(settings, pages, by_ref, profile.load(settings))
    items = []
    for path, item in found:
        try:
            themed = looks.themed(item.source)
        except ValueError as error:
            raise BadParameter(f"{path} ({item.name}): {error}") from error
        paints = looks.paints(item.source)
        items.append(render.Diagram(item.name, item.source, themed, paints))
    for written in render.render(items, out_dir, settings, None, target):
        print(json.dumps(written))


type Loaded = dict[tuple[str | None, str | None], profile.Profile]


def _written(
    path: Path,
    settings: Any,
    name: str,
    loaded: Loaded,
    library: Mapping[str, objects.L1Object],
    theme: str | None = None,
    pages: Mapping[str, Mapping[str, Any]] | None = None,
    direction: str | None = None,
) -> tuple[str, profile.Profile]:
    """Return a diagram file as Mermaid and the profile it's drawn in.

    The profile is `name`, else the file's own, else the configured one, and
    `loaded` caches each by name and theme. `library` is the object library,
    which the file's own objects add to. `pages` is a destination's themes,
    and `direction` a destination's, over the file's own.

    Raises:
        ValueError: The file isn't YAML or JSON, or its graph or objects can't be drawn.
    """
    found = spec.read(path)
    graph = spec.graph(found, patterns.library(settings))
    named = [part.object for part in (*graph.nodes, *graph.groups) if part.object]
    icons = [
        str(fields["icon"]) for fields in found.objects.values() if fields.get("icon")
    ]
    icons += [icon for ref in named if ref in library and (icon := library[ref].icon)]
    if packs.ensure_for(
        settings, [*(ref for ref in named if ref not in library), *icons]
    ):
        loaded.clear()
        library = objects.library(settings)
    key = (name or found.profile, theme)
    if key not in loaded:
        loaded[key] = profile.load(settings, key[0], theme, pages)
    shown = loaded[key]
    own = {key: objects.entry(key, fields) for key, fields in found.objects.items()}
    source = write.diagram(
        graph,
        shown,
        {**library, **own},
        found.title,
        found.description,
        direction or found.direction,
        [findings.marker(item["findings"], item["reason"]) for item in found.accept],
    )
    return source, shown


@graph_app.command("schema")
def graph_schema() -> None:
    """Print the diagram file's JSON Schema."""
    print(json.dumps(spec.schema(), indent=1))


@graph_app.command("validate")
def graph_validate(
    files: list[Path] = Argument(help="Diagram files, YAML or JSON"),
    name: str = Option("", "--profile", help="Profile, default the configured one"),
    as_json: bool = Option(False, "--json", help="Print the results as JSON"),
) -> None:
    """Check each file draws and passes lint's source pass. Exits 1 on any problem."""
    settings = config.load()
    loaded: Loaded = {}
    library = objects.library(settings)
    report = {}
    for path in files:
        try:
            source, shown = _written(path, settings, name, loaded, library)
        except ValueError as error:
            report[str(path)] = [str(error)]
            continue
        names = frozenset(objects.by_class_name(objects.library(settings)))
        block = diagram_check.Block(path.name, source, None, None)
        found = diagram_check.source_problems(
            block, diagram_check.CLASS_LINES, shown, names
        )
        left, _ = findings.accepted(source, found, rendered=False)
        report[str(path)] = findings.unwaived(left, shown.waive)
    if as_json:
        print(json.dumps(report, indent=1))
    else:
        for path, problems in report.items():
            print(f"{'FAIL' if problems else 'ok  '}  {path}")
            print("".join(f"        {problem}\n" for problem in problems), end="")
    if any(report.values()):
        raise Exit(1)


@skill_app.command("install")
def skill_install(
    to: Path | None = Option(None, "--to", help="Skills dir, default `skill_dir`"),
) -> None:
    """Copy merrow's agent skill into a skills dir. Prints the installed SKILL.md."""
    source = Path(str(files("merrow") / "skill"))
    front = (source / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
    root = to or Path(str(config.load().get("skill_dir"))).expanduser()
    target = root / str(yaml.safe_load(front)["name"])
    shutil.copytree(source, target, dirs_exist_ok=True)
    print(target / "SKILL.md")


def _one_output_each(files: list[Path]) -> None:
    """Refuse two files that would write the same output name.

    Raises:
        BadParameter: Two files share a stem.
    """
    _one_name_each([(path, path.stem) for path in files])


def _one_name_each(named: list[tuple[Path, str]]) -> None:
    """Refuse two diagrams that would write the same output name.

    Raises:
        BadParameter: Two diagrams share a name.
    """
    seen: dict[str, Path] = {}
    for path, name in named:
        if name in seen:
            raise BadParameter(f"{seen[name]} and {path} both write {name}")
        seen[name] = path


@graph_app.command("write")
def graph_write(
    files: list[Path] = Argument(help="Diagram files, YAML or JSON"),
    out_dir: Path = Option(..., "--out", help="Directory for the .mmd files"),
    name: str = Option("", "--profile", help="Profile, default the configured one"),
) -> None:
    """Write each file as Mermaid, with no browser and no SVG. Prints one JSON line per file."""
    _one_output_each(files)
    settings = config.load()
    out_dir.mkdir(parents=True, exist_ok=True)
    loaded: Loaded = {}
    library = objects.library(settings)
    for path in files:
        try:
            source = _written(path, settings, name, loaded, library)[0]
        except ValueError as error:
            raise BadParameter(f"{path}: {error}") from error
        target = out_dir / f"{path.stem}.mmd"
        target.write_text(source, encoding="utf-8", newline="\n")
        print(json.dumps({"diagram": path.stem, "mmd": str(target)}))


@graph_app.command("render")
def graph_render(
    files: list[Path] = Argument(help="Diagram files, YAML or JSON"),
    out_dir: Path = Option(..., "--out", help="Directory for the .mmd and SVGs"),
    name: str = Option("", "--profile", help="Profile, default the configured one"),
    where: str = Option(
        "", "--destination", help="Destination, default the configured one"
    ),
    page: bool = Option(
        False, "--page", help="Print the Markdown that puts each diagram on a page"
    ),
) -> None:
    """Write each file as Mermaid, then render it. Prints one JSON line per SVG.

    Each theme of the destination draws from the profile in that theme, and
    `<file>.mmd` is the profile with no theme, the same for every destination.
    `--page` adds a JSON line a diagram with its `page`: the fence, or the
    image lines where the destination's renderer can't draw it.
    """
    _needs("render", "graph render")
    _one_output_each(files)
    settings = config.load()
    out_dir.mkdir(parents=True, exist_ok=True)
    target = destination.load(settings, where or None)
    pages = target.themes
    themes = list(pages)
    icon_refs = [re.compile(p) for p in settings.get("lint")["icon_refs"]]
    loaded: Loaded = {}
    library = objects.library(settings)
    items: list[render.Diagram] = []
    blocks: list[dict[str, str]] = []
    for path in files:
        try:
            turn = target.direction
            sources: dict[str | None, str] = {
                None: _written(path, settings, name, loaded, library, None, None, turn)[
                    0
                ]
            }
            paints = {}
            for theme in themes:
                sources[theme], shown = _written(
                    path, settings, name, loaded, library, theme, pages, turn
                )
                if shown.paint:
                    paints[theme] = shown.paint
        except ValueError as error:
            raise BadParameter(f"{path}: {error}") from error
        (out_dir / f"{path.stem}.mmd").write_text(
            sources[None], encoding="utf-8", newline="\n"
        )
        themed = {theme: sources[theme] for theme in themes}
        items.append(render.Diagram(path.stem, sources[None], themed, paints))
        if page:
            has_icon = any(found.search(sources[None]) for found in icon_refs)
            blocks.append(
                {
                    "diagram": path.stem,
                    "page": target.page_block(path.stem, sources[None], has_icon),
                }
            )
    for written in render.render(items, out_dir, settings, None, target):
        print(json.dumps(written))
    for block in blocks:
        print(json.dumps(block))


@source_app.command("list")
def source_list(
    quiet: bool = Option(
        False, "--quiet", "-q", help="Print bare source ids, one per line"
    ),
) -> None:
    """List every configured source with its format, prefix and pinned version."""
    settings = config.load()
    pins = lock.pins(settings.get("lock"))
    for source in config.sources(settings).values():
        if quiet:
            print(source.id)
            continue
        pin = pins.get(source.id)
        locked = pin.version if pin else None
        print(
            json.dumps(
                {
                    "id": source.id,
                    "format": source.format,
                    "prefix": source.prefix,
                    "locked": locked,
                }
            )
        )


@diagram_app.command("apply")
def diagram_apply(
    files: list[Path] = Argument(help="`.mmd` files, or Markdown with mermaid fences"),
    name: str = Option("", "--profile", help="Profile, default the configured one"),
) -> None:
    """Set each diagram's frontmatter and class block from the profile, in place.

    Prints `changed` or `unchanged` a file and exits 0. A missing file or
    profile, an object the profile can't style, or a class block marker with
    no partner exits 2 with the reason, and no file is written.
    """
    settings = config.load()
    refs = [
        ref
        for path in files
        if path.is_file()
        for ref in packs.mermaid_refs(path.read_text(encoding="utf-8"))
    ]
    packs.ensure_for(settings, refs)
    shown = profile.load(settings, name or None)
    by_ref = objects.by_class_name(objects.library(settings))
    planned = {}
    for path in files:
        try:
            planned[path] = apply.applied(path, shown, by_ref)
        except ValueError as error:
            raise BadParameter(f"{path}: {error}") from error
    for path, (old, new) in planned.items():
        if new != old:
            path.write_text(new, encoding="utf-8", newline="\n")
        print(f"{'changed' if new != old else 'unchanged'}  {path}")


@diagram_app.command("lint")
def diagram_lint(
    files: list[Path] = Argument(
        help="`.mmd` files, or Markdown whose fences are checked"
    ),
    no_render: bool = Option(
        False, "--no-render", help="Source checks only, no browser"
    ),
    as_json: bool = Option(False, "--json", help="Print the results as JSON"),
    name: str = Option("", "--profile", help="Profile, default the configured one"),
    where: str = Option(
        "", "--destination", help="Destination, default the configured one"
    ),
    png: Path | None = Option(
        None, "--png", help="Save a screenshot of each diagram in each theme here"
    ),
    mermaid: Path | None = Option(
        None, "--mermaid", help="A local mermaid.min.js, default the pinned release"
    ),
) -> None:
    """Check diagrams against the standard and the built packs. Exits 1 on any failure."""
    if not no_render:
        _needs("render", "diagram lint (--no-render needs no extra)")
    argv = [str(path) for path in files]
    argv += ["--png", str(png)] if png else []
    argv += ["--mermaid", str(mermaid)] if mermaid else []
    argv += ["--profile", name] if name else []
    argv += ["--destination", where] if where else []
    argv += ["--no-render"] if no_render else []
    argv += ["--json"] if as_json else []
    code = diagram_check.main(argv)
    if code:
        raise Exit(code)


def _charts(files: list[Path], settings: Any, flags: Mapping[str, str]) -> list[Any]:
    """Return every chart the files draw, each name once.

    Raises:
        BadParameter: Two charts write one name.
    """
    from merrow.chart import publish

    charts = [drawn for path in files for drawn in publish.load(path, settings, flags)]
    _one_name_each([(Path(drawn.name), drawn.name) for drawn in charts])
    return charts


@chart_app.command("schema")
def chart_schema() -> None:
    """Print the chart file's JSON Schema."""
    from merrow.chart import model

    print(json.dumps(model.schema(), indent=1))


@chart_app.command("render")
def chart_render(
    files: list[Path] = Argument(help="Chart files, YAML or JSON, or TSV data files"),
    out_dir: Path = Option(..., "--out", help="Directory for the SVGs and PNGs"),
    name: str = Option("", "--profile", help="Profile, default the configured one"),
    where: str = Option(
        "", "--destination", help="Destination: page, slide, video or your own"
    ),
    page: bool = Option(
        False, "--page", help="Print the <picture> block that puts each chart on a page"
    ),
    png: bool | None = Option(
        None,
        "--png/--no-png",
        help="Write PNGs too. Default: what the destination says",
    ),
    kind: str = Option("", "--kind", help="A TSV's kind: dot, dumbbell or heat"),
    title: str = Option("", "--title", help="A TSV's title"),
    conclusion: str = Option("", "--conclusion", help="A TSV's alt text"),
) -> None:
    """Draw each chart in each theme of the destination. Prints one JSON line a drawing.

    Each line names its SVG, any PNGs, the rows that couldn't be plotted and
    the lint findings. Exits 1 when any drawing has a finding.
    """
    _needs("render", "chart render")
    from merrow.chart import publish

    settings = config.load()
    target = destination.load(settings, where or None)
    charts = _charts(
        files, settings, {"kind": kind, "title": title, "conclusion": conclusion}
    )
    reports = publish.render(charts, out_dir, settings, target, name or None, png)
    for report in reports:
        print(json.dumps(report))
    if page:
        for drawn in charts:
            block = publish.picture(drawn.name, drawn.conclusion, list(target.themes))
            print(json.dumps({"chart": drawn.name, "page": block}))
    if any(report["findings"] for report in reports):
        raise Exit(1)


@chart_app.command("lint")
def chart_lint(
    files: list[Path] = Argument(help="Chart files, YAML or JSON, or TSV data files"),
    name: str = Option("", "--profile", help="Profile, default the configured one"),
    where: str = Option(
        "", "--destination", help="Destination: page, slide, video or your own"
    ),
    as_json: bool = Option(False, "--json", help="Print the results as JSON"),
    kind: str = Option("", "--kind", help="A TSV's kind: dot, dumbbell or heat"),
    conclusion: str = Option("", "--conclusion", help="A TSV's alt text"),
) -> None:
    """Draw each chart without writing it and check it. Exits 1 on any finding."""
    _needs("render", "chart lint")
    from merrow.chart import publish

    settings = config.load()
    target = destination.load(settings, where or None)
    charts = _charts(files, settings, {"kind": kind, "conclusion": conclusion})
    reports = publish.render(charts, None, settings, target, name or None, False)
    if as_json:
        print(json.dumps(reports, indent=1))
    else:
        for report in reports:
            shown = f"{report['chart']} ({report['theme']})"
            print(f"{'FAIL' if report['findings'] else 'ok  '}  {shown}")
            for problem in report["findings"]:
                print(f"        {problem}")
            for skipped in report.get("skipped", []):
                print(f"        skipped: {skipped}")
    if any(report["findings"] for report in reports):
        raise Exit(1)


@clip_app.command("schema")
def clip_schema() -> None:
    """Print the clip file's JSON Schema."""
    from merrow.clip import model

    print(json.dumps(model.schema(), indent=1))


@clip_app.command("render")
def clip_render(
    files: list[Path] = Argument(help="Clip files, YAML or JSON"),
    out_dir: Path = Option(..., "--out", help="Directory for the clips and posters"),
    theme: str = Option(
        "",
        "--theme",
        help="A terminal clip's theme: house, solarized-dark, solarized-light, "
        "one the config adds, or a VHS built-in. A web clip has none",
    ),
    formats: str = Option(
        "", "--format", help="Comma-separated: webp, mp4, gif, apng, jxl. Default webp"
    ),
    shots: bool = Option(
        False,
        "--shots",
        help="Also write each scene's last frame as <clip>-<n>.png, a web clip's steps as its scenes",
    ),
) -> None:
    """Record each clip file and cut it to each format, with a poster PNG.

    Prints one JSON line a file written: the clip, its kind, the theme of a
    terminal clip, the scene of a --shots frame, the format, the path and the size.
    """
    _needs("render", "clip render")
    from merrow.clip import model, publish

    settings = config.load()
    names = publish.formats(settings, formats)
    clips = [(path, model.read(path)) for path in files]
    _one_name_each([(path, clip.id) for path, clip in clips])
    for path, clip in clips:
        for report in publish.render(
            clip, path, out_dir, settings, theme, names, shots
        ):
            print(json.dumps(report))


def run() -> None:
    """Run the CLI, printing a bad file, config, profile, render, browser or download as one line."""
    # scalo's client logs each connection at DEBUG, which the default logger prints.
    logger.disable("scalo.http")
    try:
        app()
    except (OSError, ValueError, LookupError, MerrowError) as error:
        print(f"merrow: {error}", file=sys.stderr)
        sys.exit(2)
