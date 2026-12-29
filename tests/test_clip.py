import hashlib
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from merrow import cli, config, proc
from merrow.cli import app
from merrow.clip import encode, endframe, model, publish, tape, vhs, web
from merrow.clip.model import ClipError, Terminal

ENCODERS = """Encoders:
 V..... = Video
 ------
 V....D libwebp_anim         libwebp WebP image (codec webp)
 V....D libx264              libx264 H.264 (codec h264)
 V....D gif                  GIF (Graphics Interchange Format)
 V....D apng                 APNG (Animated Portable Network Graphics) image
 V....D libjxl_anim          libjxl JPEG XL animated (codec jpegxl)
"""
FILTERS = """Filters:
  T.. = Timeline support
 ... palettegen         V->V       Find the optimal palette for a given stream.
 ... paletteuse         VV->V      Use a palette to downsample an input video stream.
"""
SESSION = {"open": "ssh lab", "prompt": r"[#$]\s*$", "setup": "cd x", "close": "exit"}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """merrow's shipped config, read from a clean directory."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MERROW_CACHE_DIR", str(tmp_path / "cache"))
    return config.load()


def clip_file(tmp_path, body, name="demo.yaml"):
    path = tmp_path / name
    path.write_text(yaml.safe_dump(body), encoding="utf-8")
    return path


def terminal(**fields):
    return {
        "kind": "terminal",
        "scenes": [{"title": "Go", "steps": [{"run": "ls", "wait": 100}]}],
    } | fields


def parsed(fields, where):
    clip = model.parse(fields, where)
    assert isinstance(clip, Terminal)
    return clip


def failing(argv, cwd=None, timeout=None):
    return subprocess.CompletedProcess(argv, 1, "", "no such file")


class Tools:
    """Stands in for ffmpeg and vhs: lists encoders, and writes the file each is asked for.

    Any other program runs, because a faked browser install leaves the web clips no Chrome.
    """

    _run = staticmethod(proc.run)

    def __init__(self, encoders=ENCODERS, filters=FILTERS):
        self.encoders, self.filters, self.calls, self.tapes = encoders, filters, [], []

    def run(self, argv, cwd=None, timeout=None):
        if argv[0] not in ("ffmpeg", "vhs"):
            return self._run(argv, cwd=cwd, timeout=timeout)
        self.calls.append((list(argv), cwd, timeout))
        out = ""
        if argv[0] == "ffmpeg" and "-encoders" in argv:
            out = self.encoders
        elif argv[0] == "ffmpeg" and "-filters" in argv:
            out = self.filters
        elif argv[0] == "ffmpeg":
            Path(argv[-1]).write_bytes(b"x" * 10)
        elif argv[0] == "vhs":
            text = Path(argv[1]).read_text(encoding="utf-8")
            self.tapes.append(text)
            video = json.loads(text.splitlines()[0].removeprefix("Output "))
            Path(video).write_bytes(b"v")
            for line in text.splitlines():
                if line.startswith("Screenshot "):
                    Path(json.loads(line.removeprefix("Screenshot "))).write_bytes(b"s")
        return subprocess.CompletedProcess(argv, 0, out, "")


@pytest.fixture
def tools(monkeypatch):
    fake = Tools()
    monkeypatch.setattr(proc, "run", fake.run)
    monkeypatch.setattr(encode, "ffmpeg_path", lambda _settings: "ffmpeg")
    monkeypatch.setattr(vhs, "ensure", lambda _settings: Path("vhs"))
    monkeypatch.setattr(vhs, "ttyd_path", lambda: "ttyd")
    return fake


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("ls", 'Type "ls"'),
        ('echo "hi"', 'Type `echo "hi"`'),
        ('echo "a" `b`', "Type 'echo \"a\" `b`'"),
    ],
)
def test_a_typed_line_takes_a_quote_the_text_lacks(text, line):
    assert tape.typed(text) == line


def test_text_with_all_three_quotes_cant_be_typed():
    with pytest.raises(ClipError, match="no VHS quote fits"):
        tape.typed("\"`'")


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        (
            {"setup": "cd demo"},
            [
                'Type "cd demo; export PS1=',
                '; clear"\nEnter\nWait+Line@90s /\\$\\s*$/\nShow',
                'Type "# Go"',
                "Sleep 100ms",
            ],
        ),
        (
            {"look": {"width": 800, "typing_ms": 10}},
            ["Set Width 800", "Set TypingSpeed 10ms", "Set Height 720"],
        ),
        ({"theme": "Dracula"}, ['Set Theme "Dracula"']),
        (
            {"session": SESSION},
            [
                'Type "ssh lab"',
                r"Wait+Line@90s /[#$]\s*$/",
                'Type "cd x"',
                'Hide\nType "exit"\nEnter\nSleep 1800ms',
            ],
        ),
    ],
)
def test_the_tape_sets_the_look_the_setup_and_a_session(settings, fields, expected):
    clip = parsed(terminal(id="t", **fields), "t")
    text = tape.tape(settings, clip, clip.theme or "house", Path("/o/v.mp4"))
    assert text.startswith('Output "/o/v.mp4"\nSet Shell bash\n')
    for piece in expected:
        assert piece in text


def test_each_scene_types_its_title_and_a_cut_step_hides_its_middle(settings):
    clip = parsed(
        terminal(
            id="t",
            scenes=[
                {"title": "One", "steps": [{"run": "a", "wait": 5}]},
                {
                    "title": "Two",
                    "steps": [{"run": "b", "cut_after": 300, "timeout": 7}],
                },
            ],
        ),
        "t",
    )
    lines = tape.tape(settings, clip, "house", Path("v.mp4")).splitlines()
    assert lines[lines.index("Show") + 1 :] == [
        "Sleep 700ms",
        'Type "# One"',
        "Enter",
        "Sleep 900ms",
        'Type "a"',
        "Enter",
        "Sleep 5ms",
        "Sleep 700ms",
        "Sleep 1800ms",
        "Ctrl+L",
        "Sleep 700ms",
        'Type "# Two"',
        "Enter",
        "Sleep 900ms",
        'Type "b"',
        "Enter",
        "Sleep 300ms",
        "Hide",
        r"Wait+Line@7s /\$\s*$/",
        "Show",
        "Sleep 700ms",
        "Sleep 1800ms",
    ]


def test_a_repl_scene_starts_the_interpreter_and_a_shell_scene_leaves_it(settings):
    clip = parsed(
        terminal(
            id="t",
            scenes=[
                {"title": "A", "in": "repl", "steps": [{"run": "1+1"}]},
                {"title": "B", "steps": [{"run": "ls"}]},
            ],
        ),
        "t",
    )
    text = tape.tape(settings, clip, "house", Path("v.mp4"))
    assert 'Type "python3 -q"\nEnter\nWait+Line@90s /' + r">>>\s*$/" in text
    assert 'Type "1+1"\nEnter\nWait+Line@90s /' + r">>>\s*$/" in text
    assert 'Hide\nType "exit()"' in text


def test_a_bare_on_key_reads_as_on_not_true(tmp_path):
    path = tmp_path / "s.yaml"
    path.write_text(
        "kind: terminal\nsession:\n  on: lab\nscenes:\n"
        "  - title: Go\n    steps:\n      - run: ls\n",
        encoding="utf-8",
    )
    clip = model.read(path)
    assert isinstance(clip, Terminal)
    assert clip.session is not None
    assert clip.session.on == "lab"


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"session": {"open": "ssh x"}}, "the session has no prompt"),
        ({"session": {"on": "lab"}}, "no session lab under clip.sessions"),
        (
            {
                "session": SESSION,
                "scenes": [{"title": "R", "in": "repl", "steps": [{"run": "1"}]}],
            },
            "no repl scenes",
        ),
        ({"session": SESSION | {"prompt": "a/b"}}, "can't hold a '/'"),
    ],
)
def test_a_tape_that_cant_run_is_refused(settings, fields, said):
    clip = parsed(terminal(id="t", **fields), "t")
    with pytest.raises(ClipError, match=said):
        tape.tape(settings, clip, "house", Path("v.mp4"))


def test_a_theme_is_the_configs_json_else_a_vhs_built_in(
    settings, tmp_path, monkeypatch
):
    house = json.loads(tape.theme_line(settings, "house"))
    assert house["name"] == "house" and house["background"] == "#1B1B1D"
    light = json.loads(tape.theme_line(settings, "solarized-light"))
    assert light["background"] == "#FDF6E3"
    assert tape.theme_line(settings, "Dracula") == '"Dracula"'
    repo = tmp_path / "realm"
    repo.mkdir()
    (repo / "merrow.yaml").write_text(
        "clip:\n  themes:\n    navy: {background: '#000647'}\n", encoding="utf-8"
    )
    monkeypatch.setenv("MERROW_REFERENCES", json.dumps([str(repo)]))
    mine = config.load()
    assert json.loads(tape.theme_line(mine, "navy")) == {
        "name": "navy",
        "background": "#000647",
    }
    assert "background" in json.loads(tape.theme_line(mine, "house"))


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ({"kind": "movie", "scenes": []}, "kind"),
        (terminal(speed=2), "speed: Extra inputs"),
        ({"kind": "terminal", "scenes": []}, "scenes: List should have at least 1"),
        (terminal(look={"width": 0}), "look.width"),
        ({"kind": "web", "steps": [{"wait": 1}]}, "url: Field required"),
        ({"kind": "web", "url": "p.html", "steps": [{"click": "x", "zap": 1}]}, "zap"),
        (
            {
                "kind": "web",
                "url": "p.html",
                "steps": [{"fill": {"label": "Password", "env": "no-dash"}}],
            },
            "steps.0.fill.env",
        ),
        (
            {
                "kind": "web",
                "url": "p.html",
                "steps": [{"choose": {"label": "Severity"}}],
            },
            "steps.0.choose.option",
        ),
        (
            {"kind": "web", "url": "p.html", "setup": [{"zap": 1}], "steps": [{}]},
            "setup.0.zap",
        ),
    ],
)
def test_a_clip_file_with_a_wrong_field_is_refused(tmp_path, body, said):
    with pytest.raises(ClipError, match=said):
        model.read(clip_file(tmp_path, body))


def test_a_clip_is_named_for_its_file_unless_it_sets_an_id(tmp_path):
    assert model.read(clip_file(tmp_path, terminal(), "tour.yaml")).id == "tour"
    assert model.read(clip_file(tmp_path, terminal(id="x"), "tour.yaml")).id == "x"
    bad = tmp_path / "bad.json"
    bad.write_text("[1]", encoding="utf-8")
    with pytest.raises(ClipError, match="a mapping"):
        model.read(bad)


def test_the_schema_names_both_kinds():
    shown = json.dumps(model.schema())
    assert '"terminal"' in shown and '"web"' in shown and '"in"' in shown


@pytest.mark.parametrize(
    ("asked", "expected"),
    [
        ("", ["webp"]),
        ("mp4, gif", ["mp4", "gif"]),
        ("gif,gif,webp", ["gif", "webp"]),
    ],
)
def test_the_default_format_is_webp_and_an_ask_picks_others(settings, asked, expected):
    assert publish.formats(settings, asked) == expected


def test_a_format_that_doesnt_exist_is_refused(settings):
    with pytest.raises(ClipError, match="avif: not a format"):
        publish.formats(settings, "webp,avif")


@pytest.mark.parametrize(
    ("encoders", "filters", "gone"),
    [
        (ENCODERS, FILTERS, {}),
        (
            ENCODERS.replace("libjxl_anim", "libjxl"),
            FILTERS,
            {"jxl": ["encoder libjxl_anim"]},
        ),
        (ENCODERS, FILTERS.replace("palettegen", "x"), {"gif": ["filter palettegen"]}),
        (
            ENCODERS.replace("libwebp_anim", "").replace("libx264", ""),
            FILTERS,
            {"webp": ["encoder libwebp_anim"], "mp4": ["encoder libx264"]},
        ),
    ],
)
def test_ffmpeg_is_checked_for_the_encoders_each_format_needs(
    settings, monkeypatch, encoders, filters, gone
):
    monkeypatch.setattr(proc, "run", Tools(encoders, filters).run)
    assert encode.missing("ffmpeg", settings, list(encode.FORMATS)) == gone
    if gone:
        with pytest.raises(ClipError, match=f"can't write {next(iter(gone))} "):
            encode.check("ffmpeg", settings, list(gone))
    else:
        encode.check("ffmpeg", settings, list(encode.FORMATS))


def test_a_failing_ffmpeg_is_reported_not_crashed_on(settings, monkeypatch):
    monkeypatch.setattr(proc, "run", failing)
    with pytest.raises(ClipError, match="no such file"):
        encode.check("ffmpeg", settings, ["webp"])


@pytest.mark.parametrize("installed", [True, False], ids=["on_path", "missing"])
def test_ttyd_is_found_on_path_or_named_missing(tmp_path, monkeypatch, installed):
    if installed:
        ttyd = tmp_path / "ttyd"
        ttyd.write_text("#!/bin/sh\n", encoding="utf-8")
        ttyd.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    if installed:
        assert vhs.ttyd_path() == str(tmp_path / "ttyd")
    else:
        with pytest.raises(ClipError, match="ttyd isn't installed"):
            vhs.ttyd_path()


def test_no_ffmpeg_on_the_host_is_a_clear_error(settings, monkeypatch):
    monkeypatch.setattr(encode.shutil, "which", lambda _name: None)
    with pytest.raises(ClipError, match="ffmpeg isn't installed"):
        encode.ffmpeg_path(settings)


@pytest.mark.parametrize(
    ("fmt", "codec", "in_graph"),
    [
        ("webp", "-c:v libwebp_anim -lossless 0 -q:v 80", "fps=10"),
        ("mp4", "-c:v libx264 -pix_fmt yuv420p -crf 28", "scale="),
        ("gif", "-loop 0", "palettegen=max_colors=48"),
        ("apng", "-c:v apng -plays 0", "fps=10"),
        ("jxl", "-c:v libjxl_anim -distance 1.0 -f image2pipe", "fps=10"),
    ],
)
def test_each_format_is_cut_with_its_own_codec_and_the_shared_scaling(
    settings, tmp_path, monkeypatch, fmt, codec, in_graph
):
    fake = Tools()
    monkeypatch.setattr(proc, "run", fake.run)
    target = tmp_path / f"c.{encode.FORMATS[fmt].suffix}"
    encode.cut(
        "ffmpeg", tmp_path / "in.mp4", fmt, target, settings, "crop=10:10:0:0", 2.5
    )
    argv, _, timeout = fake.calls[-1]
    graph = argv[argv.index("-vf") + 1]
    assert argv[argv.index("-ss") + 1] == "2.50"
    assert graph.startswith("crop=10:10:0:0,fps=10,scale='min(800,iw)':-2")
    assert in_graph in graph
    assert codec in " ".join(argv)
    assert argv[-1] == str(target)
    assert timeout == 600


def test_a_failed_encode_names_the_file_and_what_ffmpeg_said(
    settings, tmp_path, monkeypatch
):
    monkeypatch.setattr(proc, "run", failing)
    with pytest.raises(ClipError, match="writing c.webp: no such file"):
        encode.cut("ffmpeg", tmp_path / "i.mp4", "webp", tmp_path / "c.webp", settings)


def render(args):
    return CliRunner().invoke(app, ["clip", "render", *args])


def reports(result):
    assert result.exit_code == 0, result.output
    return [json.loads(line) for line in result.output.splitlines()]


def test_a_terminal_clip_renders_webp_by_default_and_a_poster(tmp_path, tools):
    path = clip_file(tmp_path, terminal(), "tour.yaml")
    found = reports(render([str(path), "--out", str(tmp_path / "out")]))
    assert [(r["format"], Path(r["path"]).name) for r in found] == [
        ("webp", "tour.webp"),
        ("png", "tour.png"),
    ]
    assert found[0] == {
        "clip": "tour",
        "kind": "terminal",
        "theme": "house",
        "format": "webp",
        "path": str(tmp_path / "out" / "tour.webp"),
        "bytes": 10,
    }
    vhs_call = next(call for call in tools.calls if call[0][0] == "vhs")
    assert vhs_call[1] == tmp_path.resolve()


@pytest.mark.parametrize(
    ("flags", "file_theme", "theme", "formats"),
    [
        ([], "", "house", ["webp"]),
        ([], "solarized-light", "solarized-light", ["webp"]),
        (["--theme", "solarized-dark"], "solarized-light", "solarized-dark", ["webp"]),
        (
            ["--theme", "Dracula", "--format", "mp4,gif,apng,jxl"],
            "",
            "Dracula",
            ["mp4", "gif", "apng", "jxl"],
        ),
    ],
)
def test_the_flag_beats_the_clip_files_theme_which_beats_the_configs(
    tmp_path, tools, flags, file_theme, theme, formats
):
    path = clip_file(tmp_path, terminal(theme=file_theme))
    found = reports(render([str(path), "--out", str(tmp_path / "o"), *flags]))
    assert [r["format"] for r in found] == [*formats, "png"]
    assert {r["theme"] for r in found} == {theme}
    assert tape.theme_line(config.load(), theme) in tools.tapes[0]


def test_a_format_ffmpeg_cant_write_stops_before_recording(tmp_path, monkeypatch):
    fake = Tools(ENCODERS.replace("libjxl_anim", "x"))
    monkeypatch.setattr(proc, "run", fake.run)
    monkeypatch.setattr(encode, "ffmpeg_path", lambda _settings: "ffmpeg")
    path = clip_file(tmp_path, terminal())
    result = render([str(path), "--out", str(tmp_path), "--format", "jxl"])
    assert "jxl (no encoder libjxl_anim)" in str(result.exception)
    assert not [call for call in fake.calls if call[0][0] == "vhs"]


def test_two_clip_files_that_write_one_name_are_refused(tmp_path, tools):
    one = clip_file(tmp_path, terminal(), "a.yaml")
    other = clip_file(tmp_path, terminal(id="a"), "b.yaml")
    result = render([str(one), str(other), "--out", str(tmp_path)])
    assert result.exit_code == 2
    assert "both write a" in result.output


def test_the_clip_schema_command_prints_json():
    result = CliRunner().invoke(app, ["clip", "schema"])
    assert result.exit_code == 0
    assert json.loads(result.output)["$defs"]["Terminal"]["required"] == [
        "kind",
        "scenes",
    ]


def release(site, member="vhs", body=b"#!/bin/sh\n"):
    root, base = site
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        info = tarfile.TarInfo(f"vhs_9/{member}")
        info.size = len(body)
        archive.addfile(info, io.BytesIO(body))
    data = out.getvalue()
    (root / "vhs.tar.gz").write_bytes(data)
    return f"{base}/vhs.tar.gz", hashlib.sha256(data).hexdigest()


@pytest.fixture
def pinned(site, tmp_path, monkeypatch):
    """Pin a VHS release on a local server in a reference repo's config."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MERROW_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(vhs, "platform_key", lambda: "linux-x86_64")

    def pin(url, sha256):
        repo = tmp_path / "realm"
        repo.mkdir(exist_ok=True)
        entry = {"url": url, "sha256": sha256}
        (repo / "merrow.yaml").write_text(
            yaml.safe_dump(
                {
                    "limits": {"download_schemes": ["http", "https"]},
                    "clip": {
                        "vhs": {"version": "9.9.9", "assets": {"linux-x86_64": entry}}
                    },
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("MERROW_REFERENCES", json.dumps([str(repo)]))
        return config.load()

    return pin


def test_vhs_is_fetched_once_checked_against_the_pinned_digest_and_made_runnable(
    site, pinned
):
    settings = pinned(*release(site))
    binary = vhs.ensure(settings)
    assert binary.name == "vhs" and binary.read_bytes() == b"#!/bin/sh\n"
    assert binary.stat().st_mode & 0o111
    (site[0] / "vhs.tar.gz").unlink()
    assert vhs.ensure(settings) == binary


def test_a_vhs_download_that_isnt_the_pinned_digest_is_refused(site, pinned):
    url, _ = release(site)
    with pytest.raises(ClipError, match="the config pins " + "0" * 64):
        vhs.ensure(pinned(url, "0" * 64))


def test_a_release_without_a_vhs_binary_is_refused(site, pinned):
    with pytest.raises(ClipError, match="has no vhs"):
        vhs.ensure(pinned(*release(site, member="README")))


def test_a_host_with_no_pinned_release_is_named(settings, monkeypatch):
    monkeypatch.setattr(vhs, "platform_key", lambda: "plan9-mips")
    with pytest.raises(ClipError, match="no pinned release for plan9-mips"):
        vhs.ensure(settings)


def test_the_shipped_pin_has_a_sha256_for_every_platform(settings):
    pin = settings.get("clip")["vhs"]
    assert set(pin["assets"]) == {
        "linux-x86_64",
        "linux-arm64",
        "darwin-x86_64",
        "darwin-arm64",
        "windows-x86_64",
    }
    for asset in pin["assets"].values():
        assert len(asset["sha256"]) == 64
        assert f"/v{pin['version']}/" in asset["url"]


def test_a_windows_release_is_a_zip():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("vhs_9/vhs.exe", b"MZ")
    assert vhs._member(out.getvalue(), "https://x/vhs.zip", "vhs.exe") == b"MZ"


def test_tools_ensure_clip_names_the_vhs_binary_and_each_formats_support(
    settings, tools, monkeypatch
):
    found = cli._clip_tools(settings)
    assert found["vhs"] == "vhs"
    assert found["version"] == settings.get("clip")["vhs"]["version"]
    assert found["formats"] == dict.fromkeys(encode.FORMATS, True)
    monkeypatch.setattr(proc, "run", Tools(ENCODERS.replace("libjxl_anim", "x")).run)
    assert cli._clip_tools(settings)["formats"]["jxl"] is False
    monkeypatch.setattr(proc, "run", Tools(ENCODERS.replace("libwebp_anim", "x")).run)
    with pytest.raises(ClipError, match=r"webp \(no encoder libwebp_anim\)"):
        cli._clip_tools(settings)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.com/a", "https://example.com/a"),
        ("file:///x/page.html", "file:///x/page.html"),
        ("page.html", "file:///base/page.html"),
        ("sub/p.html", "file:///base/sub/p.html"),
    ],
)
def test_a_web_clips_url_is_a_page_or_a_file_beside_the_clip_file(url, expected):
    assert web.address(url, Path("/base")) == expected


PAGE = """<!doctype html><title>t</title>
<label for="n">Name</label><input id="n">
<button onclick="o.textContent = n.value">Save</button>
<p id="o">none</p><h2>Result</h2>
"""


def test_a_web_clip_plays_its_steps_in_chrome_and_crops_to_the_anchor(tmp_path, tools):
    (tmp_path / "page.html").write_text(PAGE, encoding="utf-8")
    path = clip_file(
        tmp_path,
        {
            "kind": "web",
            "url": "page.html",
            "width": 400,
            "height": 300,
            "hold_ms": 100,
            "steps": [
                {"type": {"label": "Name", "text": "ana", "delay_ms": 1}, "wait": 50},
                {"press": "Save", "wait": 50},
            ],
            "crop": {"anchor": "Result", "dx": -10, "dy": -20, "height": 101},
        },
        "form.yaml",
    )
    found = reports(
        render([str(path), "--out", str(tmp_path / "o"), "--format", "gif"])
    )
    assert [r["format"] for r in found] == ["gif", "png"]
    assert "theme" not in found[0]
    cut = next(
        argv
        for argv, _, _ in tools.calls
        if "-vf" in argv and argv[-1].endswith(".gif")
    )
    assert Path(cut[cut.index("-i") + 1]).suffix == ".webm"
    crop = cut[cut.index("-vf") + 1].split(",")[0]
    width, height, left, top = (int(n) for n in crop.removeprefix("crop=").split(":"))
    assert (width, height, left) == (400, 100, 0) and top > 0
    assert float(cut[cut.index("-ss") + 1]) > 0


def test_a_web_clip_whose_anchor_isnt_on_the_page_says_so(tmp_path, tools):
    (tmp_path / "page.html").write_text(PAGE, encoding="utf-8")
    path = clip_file(
        tmp_path,
        {
            "kind": "web",
            "url": "page.html",
            "hold_ms": 0,
            "steps": [{"wait": 10}],
            "crop": {"anchor": "Nowhere", "height": 50},
        },
    )
    result = render([str(path), "--out", str(tmp_path / "o")])
    assert "Nowhere" in str(result.exception)


CONSOLE = """<!doctype html><title>console</title>
<label for="s">Severity</label><input id="s" readonly onclick="m.hidden = false">
<div id="m" hidden>
  <div title="Low" onclick="s.value = 'Low'; m.hidden = true">Low</div>
  <div title="High" onclick="s.value = 'High'; m.hidden = true">High</div>
</div>
<div class="ace_content" contenteditable="true" id="e"></div>
<label for="p">Password</label><input id="p" type="password">
"""


@pytest.fixture
def page(tmp_path, settings):
    from playwright.sync_api import sync_playwright

    from merrow import browser

    (tmp_path / "console.html").write_text(CONSOLE, encoding="utf-8")
    (tmp_path / "next.html").write_text("<p>next</p>", encoding="utf-8")
    with sync_playwright() as driver:
        shown, _ = browser.launch(driver, settings)
        try:
            opened = shown.new_page()
            opened.goto((tmp_path / "console.html").as_uri())
            yield opened
        finally:
            shown.close()


USE = {"typing_ms": 0, "step_ms": 0}


def test_a_web_step_picks_an_option_types_code_and_fills_from_the_environment(
    page, monkeypatch
):
    monkeypatch.setenv("CLIP_SECRET", "s3cret")
    url = page.url
    for step in [
        {"choose": {"label": "Severity", "option": "High"}},
        {"code": {"editor": ".ace_content", "text": "SELECT 1"}},
        {"fill": {"label": "Password", "env": "CLIP_SECRET"}},
    ]:
        web._step(page, model.WebStep.model_validate(step), USE, url)
    assert page.input_value("#s") == "High"
    assert page.text_content("#e") == "SELECT 1"
    assert page.input_value("#p") == "s3cret"
    web._step(page, model.WebStep(goto="next.html"), USE, url)
    assert page.url.endswith("/next.html")


def test_a_fill_whose_variable_is_unset_names_the_variable(page, monkeypatch):
    monkeypatch.delenv("CLIP_SECRET", raising=False)
    step = model.WebStep.model_validate(
        {"fill": {"label": "Password", "env": "CLIP_SECRET"}}
    )
    with pytest.raises(ClipError, match="fill 'Password': CLIP_SECRET is not set"):
        web._step(page, step, USE, page.url)
    assert page.input_value("#p") == ""


def test_setup_runs_before_the_clip_starts_so_the_clip_trims_it(tmp_path, settings):
    (tmp_path / "page.html").write_text(PAGE, encoding="utf-8")
    clip = model.parse(
        {
            "kind": "web",
            "url": "page.html",
            "hold_ms": 0,
            "setup": [{"type": {"label": "Name", "text": "ana"}, "wait": 600}],
            "steps": [{"press": "Save", "wait": 10}],
        },
        "clip",
    )
    assert isinstance(clip, model.Web)
    done = web.record(clip, tmp_path, tmp_path, settings)
    assert done.start >= 0.6
    assert done.video.exists()


SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><rect width="40" height="20" fill="#2DED88"/></svg>'


def test_each_scene_keeps_its_last_frame_when_shots_are_asked(settings):
    clip = parsed(
        terminal(
            id="t",
            scenes=[
                {"title": "A", "steps": [{"run": "a", "wait": 5}]},
                {"title": "B", "steps": [{"run": "b", "wait": 5}]},
            ],
        ),
        "t",
    )
    shown = tape.tape(settings, clip, "house", Path("v.mp4"), Path("/o")).splitlines()
    assert [line for line in shown if line.startswith("Screenshot")] == [
        'Screenshot "/o/t-1.png"',
        'Screenshot "/o/t-2.png"',
    ]
    assert shown.index('Screenshot "/o/t-1.png"') < shown.index("Ctrl+L")
    assert "Screenshot" not in tape.tape(settings, clip, "house", Path("v.mp4"))


@pytest.mark.parametrize(
    ("crop", "start", "seconds", "expect"),
    [
        ("", 0.0, 3, ["[0:v]fps=10,scale=1200:720,setsar=1,format=yuv420p[a]"]),
        ("crop=10:10:0:0", 2.5, 1.5, ["[0:v]crop=10:10:0:0,fps=10,scale=1200:720"]),
    ],
)
def test_the_end_frame_is_looped_for_its_seconds_and_joined_at_the_clips_size(
    settings, tmp_path, monkeypatch, crop, start, seconds, expect
):
    fake = Tools()
    monkeypatch.setattr(proc, "run", fake.run)
    encode.join(
        "ffmpeg", tmp_path / "r.mp4", tmp_path / "e.png", tmp_path / "j.mkv",
        (1200, 720), seconds, settings, crop, start,
    )  # fmt: skip
    argv, _, _ = fake.calls[-1]
    graph = argv[argv.index("-filter_complex") + 1]
    assert all(piece in graph for piece in expect)
    assert graph.endswith("[a][b]concat=n=2:v=1:a=0")
    assert "[1:v]fps=10,scale=1200:720,setsar=1,format=yuv420p[b]" in graph
    looped = argv[argv.index("-loop") :]
    assert looped[:7] == ["-loop", "1", "-framerate", "10", "-t", str(seconds), "-i"]
    assert ("-ss" in argv) == (start > 0)
    assert argv[-3:] == ["-c:v", "ffv1", str(tmp_path / "j.mkv")]


@pytest.mark.parametrize(
    ("theme", "colour"),
    [
        ("house", "#1B1B1D"),
        ("solarized-light", "#FDF6E3"),
        ("Dracula", "#FFFFFF"),
        ("", "#FFFFFF"),
    ],
)
def test_the_end_frame_sits_on_the_theme_background_else_the_configs(
    settings, theme, colour
):
    assert endframe.background(settings, theme) == colour


def png_size(path):
    head = path.read_bytes()
    return int.from_bytes(head[16:20]), int.from_bytes(head[20:24])


def test_an_svg_is_drawn_in_chrome_at_the_clips_size(settings, tmp_path, tools):
    svg = tmp_path / "end.svg"
    svg.write_text(SVG, encoding="utf-8")
    endframe.draw(svg, tmp_path / "end.png", (300, 200), "#112233", settings)
    assert png_size(tmp_path / "end.png") == (300, 200)


def test_an_end_frame_that_isnt_there_is_a_clear_error(settings, tmp_path):
    with pytest.raises(ClipError, match="end_frame .*nope.svg: No such file"):
        endframe.draw(
            tmp_path / "nope.svg", tmp_path / "e.png", (10, 10), "#fff", settings
        )


@pytest.fixture
def drawn(monkeypatch):
    """Records the end frames asked for, in place of drawing them."""
    calls = []

    def draw(svg, target, size, colour, _settings):
        calls.append((svg.name, size, colour))
        target.write_bytes(b"p")

    monkeypatch.setattr(endframe, "draw", draw)
    return calls


@pytest.mark.parametrize(
    ("fields", "theme", "seconds", "colour"),
    [
        ({"end_frame": "end.svg"}, "house", "3.0", "#1B1B1D"),
        (
            {"end_frame": "end.svg", "end_seconds": 1.5},
            "solarized-light",
            "1.5",
            "#FDF6E3",
        ),
        (
            {"end_frame": "end.svg", "look": {"width": 800, "height": 400}},
            "Dracula",
            "3.0",
            "#FFFFFF",
        ),
    ],
)
def test_a_terminal_clip_holds_its_end_frame_before_every_format_is_cut(
    tmp_path, tools, drawn, fields, theme, seconds, colour
):
    path = clip_file(tmp_path, terminal(**fields))
    found = reports(
        render(
            [
                str(path),
                "--out",
                str(tmp_path / "o"),
                "--theme",
                theme,
                "--format",
                "webp,gif",
            ]
        )
    )
    width, height = (fields.get("look") or {"width": 1200, "height": 720}).values()
    assert drawn == [("end.svg", (width, height), colour)]
    join = next(argv for argv, _, _ in tools.calls if "-filter_complex" in argv)
    assert join[join.index("-t") + 1] == seconds
    cuts = [
        argv
        for argv, _, _ in tools.calls
        if argv[-1].endswith((".webp", ".gif", "demo.png"))
    ]
    assert {Path(argv[argv.index("-i") + 1]).name for argv in cuts} == {"joined.mkv"}
    assert [r["format"] for r in found] == ["webp", "gif", "png"]


def test_a_clip_without_an_end_frame_is_cut_from_the_recording(tmp_path, tools, drawn):
    path = clip_file(tmp_path, terminal())
    reports(render([str(path), "--out", str(tmp_path / "o")]))
    assert drawn == []
    assert not [argv for argv, _, _ in tools.calls if "-filter_complex" in argv]


def test_a_relative_out_reaches_vhs_as_an_absolute_path(tmp_path, tools, monkeypatch):
    (tmp_path / "clips").mkdir()
    path = clip_file(tmp_path / "clips", terminal())
    monkeypatch.chdir(tmp_path)
    reports(render([str(path), "--out", "out", "--shots"]))
    shots = [
        line for line in tools.tapes[0].splitlines() if line.startswith("Screenshot ")
    ]
    assert shots
    assert all(
        Path(json.loads(line.removeprefix("Screenshot "))).is_absolute()
        for line in shots
    )
    assert (tmp_path / "out" / "demo-1.png").exists()


def test_shots_write_a_png_a_scene_beside_the_poster(tmp_path, tools):
    body = terminal(
        scenes=[{"title": n, "steps": [{"run": "ls", "wait": 1}]} for n in "ABC"]
    )
    path = clip_file(tmp_path, body, "tour.yaml")
    out = tmp_path / "o"
    found = reports(render([str(path), "--out", str(out), "--shots"]))
    assert [(r["format"], r.get("scene"), Path(r["path"]).name) for r in found] == [
        ("webp", None, "tour.webp"),
        ("png", None, "tour.png"),
        ("png", 1, "tour-1.png"),
        ("png", 2, "tour-2.png"),
        ("png", 3, "tour-3.png"),
    ]
    assert sorted(p.name for p in out.glob("tour-*.png")) == [
        "tour-1.png",
        "tour-2.png",
        "tour-3.png",
    ]
    plain = reports(render([str(path), "--out", str(tmp_path / "p")]))
    assert len(plain) == 2


def test_a_web_clip_saves_the_window_after_each_step_and_holds_its_end_frame(
    tmp_path, tools, drawn
):
    (tmp_path / "page.html").write_text(PAGE, encoding="utf-8")
    path = clip_file(
        tmp_path,
        {
            "kind": "web",
            "url": "page.html",
            "width": 400,
            "height": 300,
            "hold_ms": 50,
            "end_frame": "end.svg",
            "steps": [
                {"type": {"label": "Name", "text": "ana", "delay_ms": 1}, "wait": 50},
                {"press": "Save", "wait": 50},
            ],
            "crop": {"height": 101},
        },
        "form.yaml",
    )
    out = tmp_path / "o"
    found = reports(
        render([str(path), "--out", str(out), "--format", "gif", "--shots"])
    )
    assert [(r["format"], r.get("scene")) for r in found] == [
        ("gif", None),
        ("png", None),
        ("png", 1),
        ("png", 2),
    ]
    assert drawn == [("end.svg", (400, 100), "#FFFFFF")]
    first, second = out / "form-1.png", out / "form-2.png"
    assert png_size(first) == png_size(second) == (400, 100)
    assert first.read_bytes() != second.read_bytes()


@pytest.mark.parametrize("body", [{"end_seconds": 0}, {"end_seconds": -1}])
def test_an_end_frame_must_be_held_for_a_positive_time(tmp_path, body):
    with pytest.raises(ClipError, match="end_seconds"):
        model.read(clip_file(tmp_path, terminal(**body)))
