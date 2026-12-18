"""ffmpeg cuts a recording into each format, and says which formats this ffmpeg can cut."""

import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from merrow import proc
from merrow.clip.model import ClipError


@dataclass(frozen=True, slots=True)
class Format:
    """One output format and what ffmpeg needs to write it.

    Attributes:
        suffix: The file extension.
        needs: Each `(kind, name)` ffmpeg must list, kind `encoder` or `filter`.
    """

    suffix: str
    needs: tuple[tuple[str, str], ...]


FORMATS = {
    "webp": Format("webp", (("encoder", "libwebp_anim"),)),
    "mp4": Format("mp4", (("encoder", "libx264"),)),
    "gif": Format(
        "gif", (("encoder", "gif"), ("filter", "palettegen"), ("filter", "paletteuse"))
    ),
    "apng": Format("apng", (("encoder", "apng"),)),
    "jxl": Format("jxl", (("encoder", "libjxl_anim"),)),
}

# The flags column ffmpeg prints before a name, such as " V....D " or " T.C ".
_LISTED = re.compile(r"^\s*[A-Z.]{2,}\s+(\S+)")


def ffmpeg_path(settings: Any) -> str:
    """Return the ffmpeg executable the config names, found on PATH.

    Raises:
        ClipError: It isn't installed.
    """
    name = str(settings.get("clip")["ffmpeg"])
    found = shutil.which(name)
    if not found:
        raise ClipError(
            f"{name} isn't installed: clips are encoded with the host's ffmpeg"
        )
    return found


def _listed(ffmpeg: str, flag: str, settings: Any) -> frozenset[str]:
    """Return the names ffmpeg lists for `-encoders` or `-filters`.

    Raises:
        ClipError: ffmpeg failed.
    """
    seconds = float(settings.get("clip")["timeouts"]["probe_seconds"])
    result = proc.run([ffmpeg, "-hide_banner", flag], timeout=seconds)
    if result.returncode != 0:
        raise ClipError(f"{ffmpeg} {flag}: {proc.tail(result)}")
    names = (_LISTED.match(line) for line in result.stdout.splitlines())
    return frozenset(found.group(1) for found in names if found)


def missing(ffmpeg: str, settings: Any, formats: Sequence[str]) -> dict[str, list[str]]:
    """Return each format ffmpeg can't write, with the encoders and filters it lacks."""
    have = {
        "encoder": _listed(ffmpeg, "-encoders", settings),
        "filter": _listed(ffmpeg, "-filters", settings),
    }
    lacking = {
        name: [
            f"{kind} {wanted}"
            for kind, wanted in FORMATS[name].needs
            if wanted not in have[kind]
        ]
        for name in formats
    }
    return {name: gone for name, gone in lacking.items() if gone}


def check(ffmpeg: str, settings: Any, formats: Sequence[str]) -> None:
    """Stop unless ffmpeg can write every format.

    Raises:
        ClipError: A format's encoder or filter is missing, naming the format.
    """
    gone = missing(ffmpeg, settings, formats)
    if gone:
        raise ClipError(
            "this ffmpeg can't write "
            + "; ".join(f"{name} (no {', '.join(each)})" for name, each in gone.items())
            + ". Install an ffmpeg build that has them, or leave the format out"
        )


def _filter(fmt: str, crop: str, settings: Any) -> str:
    """Return the `-vf` graph: the crop, the frame rate and width, and a palette for GIF."""
    use = settings.get("clip")["encode"]
    steps = [crop] if crop else []
    steps.append(f"fps={use['fps']}")
    if int(use["width"]) > 0:
        steps.append(f"scale='min({use['width']},iw)':-2:flags=lanczos")
    graph = ",".join(steps)
    if fmt == "gif":
        graph += (
            ",split[a][b];"
            f"[a]palettegen=max_colors={use['gif_colours']}:stats_mode=diff[p];"
            "[b][p]paletteuse=dither=none:diff_mode=rectangle"
        )
    return graph


def _codec(fmt: str, settings: Any) -> list[str]:
    use = settings.get("clip")["encode"]
    return {
        "webp": [
            *("-c:v", "libwebp_anim", "-lossless", "0"),
            *("-q:v", str(use["webp_quality"]), "-loop", "0"),
        ],
        "mp4": [
            *("-c:v", "libx264", "-pix_fmt", "yuv420p"),
            *("-crf", str(use["mp4_crf"]), "-movflags", "+faststart"),
        ],
        "gif": ["-loop", "0"],
        "apng": [*("-c:v", "apng"), *("-plays", "0")],
        # ffmpeg only demuxes jpegxl_anim, so image2pipe writes the encoder's packets in order.
        "jxl": [
            *("-c:v", "libjxl_anim"),
            *("-distance", str(use["jxl_distance"])),
            *("-f", "image2pipe"),
        ],
    }[fmt]


def _run(ffmpeg: str, argv: Sequence[str], settings: Any, target: Path) -> None:
    """Run ffmpeg to write `target`.

    Raises:
        ClipError: ffmpeg failed or timed out.
    """
    seconds = float(settings.get("clip")["timeouts"]["ffmpeg_seconds"])
    result = proc.run([ffmpeg, "-y", "-loglevel", "error", *argv], timeout=seconds)
    if result.returncode != 0:
        raise ClipError(f"ffmpeg writing {target.name}: {proc.tail(result)}")


def cut(
    ffmpeg: str,
    source: Path,
    fmt: str,
    target: Path,
    settings: Any,
    crop: str = "",
    start: float = 0.0,
) -> None:
    """Write `source` as `fmt` at `target`, cropped by the ffmpeg `crop` filter and from `start` seconds in.

    Raises:
        ClipError: ffmpeg failed or timed out.
    """
    argv = [
        *(("-ss", f"{start:.2f}") if start > 0 else ()),
        *("-i", str(source)),
        *("-vf", _filter(fmt, crop, settings)),
        "-an",
        *_codec(fmt, settings),
        str(target),
    ]
    _run(ffmpeg, argv, settings, target)


def poster(
    ffmpeg: str, source: Path, target: Path, settings: Any, crop: str = ""
) -> None:
    """Write the recording's last frame as a PNG at `target`.

    Raises:
        ClipError: ffmpeg failed or timed out.
    """
    back = settings.get("clip")["encode"]["poster_seconds"]
    argv = [
        *("-sseof", f"-{back}", "-i", str(source)),
        *(("-vf", crop) if crop else ()),
        *("-frames:v", "1", str(target)),
    ]
    _run(ffmpeg, argv, settings, target)


def join(
    ffmpeg: str,
    source: Path,
    still: Path,
    target: Path,
    size: tuple[int, int],
    seconds: float,
    settings: Any,
    crop: str = "",
    start: float = 0.0,
) -> None:
    """Write `source`, cropped and from `start`, then `still` held `seconds`, as one lossless MKV.

    Both are set to `size`, so the encoders then cut the joined file as they
    would a recording.

    Raises:
        ClipError: ffmpeg failed or timed out.
    """
    fps = settings.get("clip")["encode"]["fps"]
    frame = f"fps={fps},scale={size[0]}:{size[1]},setsar=1,format=yuv420p"
    first = f"{crop}," if crop else ""
    graph = f"[0:v]{first}{frame}[a];[1:v]{frame}[b];[a][b]concat=n=2:v=1:a=0"
    argv = [
        *(("-ss", f"{start:.2f}") if start > 0 else ()),
        *("-i", str(source)),
        *("-loop", "1", "-framerate", str(fps), "-t", str(seconds), "-i", str(still)),
        *("-filter_complex", graph),
        *("-an", "-c:v", "ffv1", str(target)),
    ]
    _run(ffmpeg, argv, settings, target)
