"""Clip files in, animated images and videos out: the steps `merrow clip render` runs."""

import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from merrow.clip import encode, tape, vhs, web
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


def _report(clip: Terminal | Web, theme: str, fmt: str, path: Path) -> dict[str, Any]:
    report: dict[str, Any] = {"clip": clip.id, "kind": clip.kind}
    if clip.kind == "terminal":
        report["theme"] = theme
    return report | {"format": fmt, "path": str(path), "bytes": path.stat().st_size}


def render(
    clip: Terminal | Web,
    path: Path,
    out_dir: Path,
    settings: Any,
    theme: str = "",
    wanted: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Record `clip`, read from `path`, then write each format and a poster PNG, and return a report a file.

    `theme` beats the clip file's, which beats the config's, and a web clip has no theme.

    Raises:
        ClipError: The clip file is wrong, a tool is missing or failed, or ffmpeg can't write a format.
        BrowserError: A web clip's browser doesn't start.
        DownloadError: The VHS download failed.
    """
    names = list(wanted) or formats(settings)
    ffmpeg = encode.ffmpeg_path(settings)
    encode.check(ffmpeg, settings, names)
    chosen = ""
    if clip.kind == "terminal":
        chosen = theme or clip.theme or str(settings.get("clip")["theme"])
    out_dir.mkdir(parents=True, exist_ok=True)
    reports = []
    with tempfile.TemporaryDirectory(prefix="merrow-clip-") as scratch:
        work = Path(scratch)
        if clip.kind == "terminal":
            video = work / "recording.mp4"
            script = work / "recording.tape"
            script.write_text(
                tape.tape(settings, clip, chosen, video), encoding="utf-8", newline="\n"
            )
            vhs.record(vhs.ensure(settings), script, path.resolve().parent, settings)
            source, crop, start = video, "", 0.0
        else:
            recording = web.record(clip, path.resolve().parent, work, settings)
            source, crop, start = recording.video, recording.crop, recording.start
        if not source.is_file():
            raise ClipError(f"{clip.id}: the recording wrote no video")
        for fmt in names:
            target = out_dir / f"{clip.id}.{encode.FORMATS[fmt].suffix}"
            encode.cut(ffmpeg, source, fmt, target, settings, crop, start)
            reports.append(_report(clip, chosen, fmt, target))
        still = out_dir / f"{clip.id}.png"
        encode.poster(ffmpeg, source, still, settings, crop)
        reports.append(_report(clip, chosen, "png", still))
    return reports
