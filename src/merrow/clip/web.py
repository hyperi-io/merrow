"""A web clip recorded with Playwright in merrow's own Chrome."""

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from merrow import browser
from merrow.clip.model import ClipError, Crop, Web, WebStep


@dataclass(frozen=True, slots=True)
class Recording:
    """A finished web recording.

    Attributes:
        video: The recording, a WebM.
        start: Seconds of it before the first step, which the clip trims.
        crop: The ffmpeg `crop` filter for the clip's crop, or "" to keep all.
        size: The kept frame's width and height in px.
        shots: The frame after each step, when asked for.
    """

    video: Path
    start: float
    crop: str
    size: tuple[int, int]
    shots: tuple[Path, ...]


def address(url: str, base: Path) -> str:
    """Return `url`, or a path beside the clip file as a `file://` URL."""
    if urlparse(url).scheme in ("http", "https", "file"):
        return url
    return (base / url).resolve().as_uri()


def _step(page: Any, step: WebStep, use: Any, url: str) -> None:
    """Do one action, then pause. `url` is the clip's page, which `goto` resolves against.

    Raises:
        ClipError: A `fill` names a variable that isn't set.
    """
    if step.goto:
        page.goto(urljoin(url, step.goto), wait_until="networkidle")
    if step.click:
        page.get_by_text(step.click, exact=True).first.click()
    if step.tap:
        page.get_by_text(step.tap).first.click()
    if step.type:
        page.get_by_label(step.type.label, exact=True).first.click()
        delay = use["typing_ms"] if step.type.delay_ms is None else step.type.delay_ms
        page.keyboard.type(step.type.text, delay=delay)
    if step.fill:
        value = os.environ.get(step.fill.env)
        if not value:
            raise ClipError(f"fill {step.fill.label!r}: {step.fill.env} is not set")
        page.get_by_label(step.fill.label, exact=True).first.fill(value)
    if step.choose:
        page.get_by_label(step.choose.label, exact=True).first.click()
        page.get_by_title(step.choose.option, exact=True).first.click()
    if step.code:
        page.locator(step.code.editor).first.click()
        delay = use["typing_ms"] if step.code.delay_ms is None else step.code.delay_ms
        page.keyboard.type(step.code.text, delay=delay)
    if step.press:
        page.get_by_role("button", name=step.press).first.click()
    page.wait_for_timeout(use["step_ms"] if step.wait is None else step.wait)


def _box(page: Any, wanted: Crop, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Return the `(width, height, left, top)` of `wanted` in a window of `size`.

    Raises:
        ClipError: The anchor text isn't visible on the page.
    """
    x = y = 0.0
    if wanted.anchor:
        found = page.get_by_text(wanted.anchor, exact=True).locator("visible=true")
        if found.count() == 0:
            raise ClipError(f"crop anchor {wanted.anchor!r} isn't on the page")
        box = found.first.bounding_box()
        x, y = box["x"], box["y"]
    left = max(0, round(x + wanted.dx))
    top = max(0, round(y + wanted.dy))
    # An H.264 and WebP frame needs even sides.
    width = (wanted.width or size[0] - left) & ~1
    height = (wanted.height or size[1] - top) & ~1
    return width, height, left, top


def record(
    clip: Web, base: Path, work: Path, settings: Any, shots: Path | None = None
) -> Recording:
    """Play the clip's steps in a page recorded to a WebM in `work`.

    With `shots`, a directory, the cropped window is saved as `<id>-<n>.png`
    after each step's pause.

    Raises:
        ClipError: A step or the crop anchor can't be found on the page, or a
            `fill` variable isn't set.
        BrowserError: No browser starts.
    """
    from playwright.sync_api import Error, sync_playwright

    use = dict(settings.get("clip")["web"])
    size = (clip.width or use["width"], clip.height or use["height"])
    wait_ms = float(settings.get("clip")["timeouts"]["step_seconds"]) * 1000
    hold = use["hold_ms"] if clip.hold_ms is None else clip.hold_ms
    with sync_playwright() as driver:
        shown, _ = browser.launch(driver, settings)
        try:
            context = shown.new_context(
                viewport={"width": size[0], "height": size[1]},
                record_video_dir=str(work),
                record_video_size={"width": size[0], "height": size[1]},
            )
            context.set_default_timeout(wait_ms)
            taken: list[Path] = []
            box = (*size, 0, 0)
            page = context.new_page()
            # The recording starts when the page opens.
            opened = begun = time.monotonic()
            url = address(clip.url, base)
            try:
                page.goto(url, wait_until="networkidle")
                for step in clip.setup:
                    _step(page, step, use, url)
                begun = time.monotonic()
                for number, step in enumerate(clip.steps, 1):
                    _step(page, step, use, url)
                    if shots:
                        box = _box(page, clip.crop, size) if clip.crop else box
                        taken.append(shots / f"{clip.id}-{number}.png")
                        left, top = box[2:]
                        page.screenshot(
                            path=str(taken[-1]),
                            clip={
                                "x": left,
                                "y": top,
                                "width": box[0],
                                "height": box[1],
                            },
                        )
                page.wait_for_timeout(hold)
                box = _box(page, clip.crop, size) if clip.crop else box
            except Error as failed:
                raise ClipError(f"{clip.id}: {failed}") from failed
            finally:
                context.close()
            video = Path(page.video.path())
        finally:
            shown.close()
    width, height, left, top = box
    crop = f"crop={width}:{height}:{left}:{top}" if clip.crop else ""
    return Recording(video, begun - opened, crop, (width, height), tuple(taken))
