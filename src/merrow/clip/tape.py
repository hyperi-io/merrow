"""A terminal clip written as a VHS tape."""

import json
from pathlib import Path
from typing import Any

from merrow.clip.model import ClipError, Terminal

# PROMPT gives bash a prompt ending in `$ ` that SHELL_PROMPT matches, and REPL_PROMPT matches the interpreter's `>>> `.
PROMPT = r"export PS1='\[\e[1;32m\]$\[\e[0m\] '"
SHELL_PROMPT = r"\$\s*$"
REPL_PROMPT = r">>>\s*$"


def typed(text: str) -> str:
    """Return the `Type` line for `text`, quoted with a delimiter the text lacks.

    Raises:
        ClipError: The text holds all three of VHS's quotes, and a VHS string has no escape.
    """
    for quote in ('"', "`", "'"):
        if quote not in text:
            return f"Type {quote}{text}{quote}"
    raise ClipError(f"no VHS quote fits (it has \", ` and '): {text}")


def _wait(regex: str, seconds: int) -> str:
    if "/" in regex:
        raise ClipError(f"a prompt pattern can't hold a '/': {regex}")
    return f"Wait+Line@{seconds}s /{regex}/"


def look(settings: Any, clip: Terminal) -> dict[str, int]:
    """Return the clip's size and pacing: the config's `clip.terminal`, then the file's `look`."""
    return {
        **dict(settings.get("clip")["terminal"]),
        **clip.look.model_dump(exclude_none=True),
    }


def theme_line(settings: Any, name: str) -> str:
    """Return VHS's `Set Theme` argument: the config's theme as JSON, else the name as a VHS built-in."""
    themes = settings.get("clip")["themes"]
    if name in themes:
        return json.dumps({"name": name, **dict(themes[name])})
    return json.dumps(name)


def _session(settings: Any, clip: Terminal) -> dict[str, str] | None:
    """Return the clip's session with its named config entry underneath.

    Raises:
        ClipError: It names no known session, or lacks `open` or `prompt`.
    """
    if clip.session is None:
        return None
    given = clip.session.model_dump(exclude={"on"}, exclude_defaults=True)
    shared = settings.get("clip")["sessions"]
    if clip.session.on and clip.session.on not in shared:
        raise ClipError(f"{clip.id}: no session {clip.session.on} under clip.sessions")
    found = {**dict(shared.get(clip.session.on) or {}), **given}
    for need in ("open", "prompt"):
        if not found.get(need):
            raise ClipError(f"{clip.id}: the session has no {need}")
    return found


def tape(
    settings: Any, clip: Terminal, theme: str, video: Path, shots: Path | None = None
) -> str:
    """Return the tape that records `clip` to the MP4 `video`.

    A scene types its title as a comment, runs its steps and waits on the
    prompt. Ctrl+L clears the screen between scenes. VHS records no frames
    while hidden, so setup, a session's open and a `cut_after` span stay off it.
    With `shots` each scene's last frame is kept as `<id>-<n>.png` in that directory.

    Raises:
        ClipError: A step can't be typed, a pattern holds a '/', or a session
            is incomplete or is combined with a `repl` scene.
    """
    use = look(settings, clip)
    seconds = int(use["wait_seconds"])
    session = _session(settings, clip)
    lines = [
        f"Output {json.dumps(str(video))}",
        "Set Shell bash",
        f"Set Width {use['width']}",
        f"Set Height {use['height']}",
        f"Set FontSize {use['font_size']}",
        f"Set Padding {use['padding']}",
        f"Set TypingSpeed {use['typing_ms']}ms",
        f"Set Theme {theme_line(settings, theme)}",
        "Hide",
        typed(f"{clip.setup + '; ' if clip.setup else ''}{PROMPT}; clear"),
        "Enter",
        _wait(SHELL_PROMPT, seconds),
    ]
    if session:
        lines += [typed(session["open"]), "Enter", _wait(session["prompt"], seconds)]
        if session.get("setup"):
            lines += [
                typed(session["setup"]),
                "Enter",
                _wait(session["prompt"], seconds),
            ]
    lines.append("Show")
    in_repl = False
    for index, scene in enumerate(clip.scenes):
        wants_repl = scene.in_ == "repl"
        if session and wants_repl:
            raise ClipError(f"{clip.id}: a clip with a session has no repl scenes")
        if in_repl and not wants_repl:
            lines += [
                "Hide",
                typed("exit()"),
                "Enter",
                _wait(SHELL_PROMPT, seconds),
                "Show",
            ]
            in_repl = False
        if index > 0:
            lines.append("Ctrl+L")
        if wants_repl and not in_repl:
            lines += [typed(clip.repl), "Enter", _wait(REPL_PROMPT, seconds)]
            in_repl = True
        lines += [
            f"Sleep {use['step_ms']}ms",
            typed(f"# {scene.title}"),
            "Enter",
            f"Sleep {use['title_ms']}ms",
        ]
        if session:
            prompt = session["prompt"]
        else:
            prompt = REPL_PROMPT if in_repl else SHELL_PROMPT
        for step in scene.steps:
            if step.wait is not None:
                done = f"Sleep {step.wait}ms"
            else:
                done = _wait(prompt, step.timeout or seconds)
            lines += [typed(step.run), "Enter"]
            if step.cut_after is not None:
                lines += [f"Sleep {step.cut_after}ms", "Hide", done, "Show"]
            else:
                lines.append(done)
            lines.append(f"Sleep {use['step_ms']}ms")
        lines.append(f"Sleep {use['scene_ms']}ms")
        if shots:
            lines.append(
                f"Screenshot {json.dumps(str(shots / f'{clip.id}-{index + 1}.png'))}"
            )
    if session and session.get("close"):
        lines += [
            "Hide",
            typed(session["close"]),
            "Enter",
            f"Sleep {use['scene_ms']}ms",
        ]
    return "\n".join(lines) + "\n"
