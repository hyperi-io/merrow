"""Clip files in, animated images and videos out: the steps `merrow clip render` runs."""

import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from merrow.clip import encode, endframe, tape, vhs, web
from merrow.clip.model import ClipError, Terminal, Web


def formats(settings: Any, asked: str = "") -> list[str]:
    """Return the formats to write: the comma-separated `asked`, else the config's.

    Raises:
        ClipError: A name isn't a format.
    """
    names = [n.strip() for n in asked.split(",") if n.strip()] or [
        str(n) for n in settings.get("clip")["formats"]
    ]
    unknown = [name for name in names if name not in encode.FORMATS]
    if unknown:
        raise ClipError(
            f"{', '.join(unknown)}: not a format, one of {', '.join(encode.FORMATS)}"
        )
    return list(dict.fromkeys(names))


def _report(
    clip: Terminal | Web, theme: str, fmt: str, path: Path, scene: int = 0
) -> dict[str, Any]:
    report: dict[str, Any] = {"clip": clip.id, "kind": clip.kind}
    if clip.kind == "terminal":
        report["theme"] = theme
    if scene:
        report["scene"] = scene
    return report | {"format": fmt, "path": str(path), "bytes": path.stat().st_size}


def render(
    clip: Terminal | Web,
    path: Path,
    out_dir: Path,
    settings: Any,
    theme: str = "",
    wanted: Sequence[str] = (),
    shots: bool = False,
) -> list[dict[str, Any]]:
    """Record `clip`, read from `path`, then write each format and a poster PNG, and return a report a file.

    With `shots` each scene's last frame is written too as `<id>-<n>.png`, and a
    web clip's scenes are its steps. With an `end_frame` the SVG is held after
    the recording, and the poster is the frame it ends on.

    `theme` beats the clip file's, which beats the config's, and a web clip has no theme.

    Raises:
        ClipError: The clip file is wrong, a tool is missing or failed, or ffmpeg can't write a format.
        BrowserError: A web clip's browser doesn't start.
        DownloadError: The VHS download failed.
    """
    # VHS runs in the clip file's directory, so a relative screenshot path would land there.
    out_dir = out_dir.resolve()
    names = list(wanted) or formats(settings)
    ffmpeg = encode.ffmpeg_path(settings)
    encode.check(ffmpeg, settings, names)
    chosen = ""
    if clip.kind == "terminal":
        vhs.ttyd_path()
        chosen = theme or clip.theme or str(settings.get("clip")["theme"])
    out_dir.mkdir(parents=True, exist_ok=True)
    reports = []
    with tempfile.TemporaryDirectory(prefix="merrow-clip-") as scratch:
        work = Path(scratch)
        if clip.kind == "terminal":
            video = work / "recording.mp4"
            script = work / "recording.tape"
            text = tape.tape(settings, clip, chosen, video, out_dir if shots else None)
            script.write_text(text, encoding="utf-8", newline="\n")
            vhs.record(vhs.ensure(settings), script, path.resolve().parent, settings)
            look = tape.look(settings, clip)
            source, crop, start = video, "", 0.0
            size = (int(look["width"]), int(look["height"]))
            scenes = len(clip.scenes)
        else:
            recording = web.record(
                clip, path.resolve().parent, work, settings, out_dir if shots else None
            )
            source, crop, start = recording.video, recording.crop, recording.start
            size = recording.size
            scenes = len(clip.steps)
        if not source.is_file():
            raise ClipError(f"{clip.id}: the recording wrote no video")
        if clip.end_frame:
            held = work / "end.png"
            endframe.draw(
                path.resolve().parent / clip.end_frame,
                held,
                size,
                endframe.background(settings, chosen),
                settings,
            )
            seconds = clip.end_seconds or float(
                settings.get("clip")["end_frame"]["seconds"]
            )
            joined = work / "joined.mkv"
            encode.join(
                ffmpeg, source, held, joined, size, seconds, settings, crop, start
            )
            source, crop, start = joined, "", 0.0
        for fmt in names:
            target = out_dir / f"{clip.id}.{encode.FORMATS[fmt].suffix}"
            encode.cut(ffmpeg, source, fmt, target, settings, crop, start)
            reports.append(_report(clip, chosen, fmt, target))
        still = out_dir / f"{clip.id}.png"
        encode.poster(ffmpeg, source, still, settings, crop)
        reports.append(_report(clip, chosen, "png", still))
        if shots:
            reports += [
                _report(
                    clip, chosen, "png", out_dir / f"{clip.id}-{number}.png", number
                )
                for number in range(1, scenes + 1)
            ]
    return reports
