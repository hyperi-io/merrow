"""The clip file: one terminal or web walkthrough, scene by scene."""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from merrow import MerrowError


class ClipError(MerrowError):
    """A clip file is wrong, or a recording or encode failed."""


class _Loader(yaml.SafeLoader):
    """YAML 1.2 booleans, so a bare `on:` key stays the string `on`."""


_BOOL = "tag:yaml.org,2002:bool"
_Loader.yaml_implicit_resolvers = {
    first: [(tag, regexp) for tag, regexp in resolvers if tag != _BOOL]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver(
    _BOOL, re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF")
)


class _Strict(BaseModel):
    # A field the model doesn't know is an error, so a misspelt key never vanishes.
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class Step(_Strict):
    """One command a terminal scene types.

    Attributes:
        run: The text typed at the prompt.
        wait: Milliseconds to pause, instead of waiting for the prompt.
        timeout: Seconds to wait for the prompt, over the configured wait.
        cut_after: Milliseconds of the step shown before the recording is hidden
            until the step ends, so a long run shows its start and its end.
    """

    run: str
    wait: int | None = Field(None, ge=0)
    timeout: int | None = Field(None, gt=0)
    cut_after: int | None = Field(None, ge=0)


class Scene(_Strict):
    """A titled run of steps.

    Attributes:
        title: Typed as a `#` comment when the scene starts.
        in_: `shell`, or `repl` to run in the clip's one interpreter session,
            which keeps its variables between scenes.
        steps: The commands, in order.
    """

    title: str
    in_: Literal["shell", "repl"] = Field("shell", alias="in")
    steps: list[Step] = Field(min_length=1)


class Session(_Strict):
    """A remote shell opened off screen, which every scene then runs in.

    Attributes:
        on: A name under the config's `clip.sessions`, whose fields this
            session's own set over.
        open: The command that starts it.
        prompt: A regex for its prompt.
        setup: Typed off screen once it is open.
        close: Typed off screen after the last scene.
    """

    on: str = ""
    open: str = ""
    prompt: str = ""
    setup: str = ""
    close: str = ""


class Look(_Strict):
    """A terminal clip's size and pacing, each over the config's `clip.terminal`.

    Attributes:
        width: Window width in px.
        height: Window height in px.
        padding: Space round the text in px.
        font_size: Font size in px.
        typing_ms: Milliseconds between typed characters.
        title_ms: Milliseconds a scene's title holds.
        step_ms: Milliseconds after each step.
        scene_ms: Milliseconds after each scene.
    """

    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    padding: int | None = Field(None, ge=0)
    font_size: int | None = Field(None, gt=0)
    typing_ms: int | None = Field(None, ge=0)
    title_ms: int | None = Field(None, ge=0)
    step_ms: int | None = Field(None, ge=0)
    scene_ms: int | None = Field(None, ge=0)


class _Clip(_Strict):
    """What every kind of clip has.

    Attributes:
        id: The output's name. Default: the file's name without its suffix.
        end_frame: An SVG, a path beside the clip file, held after the last
            frame at the clip's size.
        end_seconds: Seconds it holds, over the config's `clip.end_frame.seconds`.
    """

    id: str = ""
    end_frame: str = ""
    end_seconds: float | None = Field(None, gt=0)


class Terminal(_Clip):
    """A clip of a terminal, recorded with VHS.

    Attributes:
        kind: `terminal`.
        setup: Typed off screen first, for example `cd demo`.
        repl: The command a `repl` scene starts.
        session: A remote shell every scene runs in.
        theme: The theme, over the config's `clip.theme`. --theme beats both.
        look: Size and pacing.
        scenes: The scenes, in order.
    """

    kind: Literal["terminal"]
    setup: str = ""
    repl: str = "python3 -q"
    session: Session | None = None
    theme: str = ""
    look: Look = Field(default_factory=Look)
    scenes: list[Scene] = Field(min_length=1)


class TypeInto(_Strict):
    """Text typed into the field with a label.

    Attributes:
        label: The field's label.
        text: What is typed.
        delay_ms: Milliseconds between characters, over the config's `clip.web`.
    """

    label: str
    text: str
    delay_ms: int | None = Field(None, ge=0)


class Choose(_Strict):
    """An option picked from the dropdown with a label, such as an antd Select.

    Attributes:
        label: The dropdown's label.
        option: The option's title, as the dropdown shows it.
    """

    label: str
    option: str


class Code(_Strict):
    """Text typed into a code editor that has no label, such as Ace.

    Attributes:
        editor: A CSS selector for the editor's text area.
        text: What is typed.
        delay_ms: Milliseconds between characters, over the config's `clip.web`.
    """

    editor: str
    text: str
    delay_ms: int | None = Field(None, ge=0)


class Fill(_Strict):
    """A field filled at once from an environment variable, never printed.

    Attributes:
        label: The field's label.
        env: The variable holding the value.
    """

    label: str
    env: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")


class WebStep(_Strict):
    """One action on the page, then a pause.

    Attributes:
        goto: Open this page, a URL or a path against the clip's `url`.
        click: Click the first element whose text is exactly this.
        tap: Click the first element whose text contains this.
        type: Click a field by label and type into it.
        fill: Fill a field by label from an environment variable.
        choose: Open a dropdown by label and pick an option.
        code: Click a code editor and type into it.
        press: Click the button with this name.
        wait: Milliseconds to pause after, over the config's `clip.web.step_ms`.
    """

    goto: str = ""
    click: str = ""
    tap: str = ""
    type: TypeInto | None = None
    fill: Fill | None = None
    choose: Choose | None = None
    code: Code | None = None
    press: str = ""
    wait: int | None = Field(None, ge=0)


class Crop(_Strict):
    """The part of the window the clip keeps.

    Attributes:
        anchor: Text on the page whose box is the crop's top left. Unset, the
            crop starts at the window's top left.
        dx: Px right of that corner. Negative goes left.
        dy: Px below that corner.
        width: Px wide. Unset, to the window's right edge.
        height: Px tall. Unset, to the window's bottom edge.
    """

    anchor: str = ""
    dx: int = 0
    dy: int = 0
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)


class Web(_Clip):
    """A clip of a web page, recorded in merrow's own Chrome.

    Attributes:
        kind: `web`.
        url: The page. A path without a scheme is a file beside the clip file.
        width: Window width in px, over the config's `clip.web`.
        height: Window height in px.
        setup: Actions before the clip starts, such as signing in, which the
            clip trims off.
        steps: The actions, in order.
        hold_ms: Milliseconds the last frame holds, over the config's.
        crop: The part of the window kept. Unset keeps all of it.
    """

    kind: Literal["web"]
    url: str
    width: int | None = Field(None, gt=0)
    height: int | None = Field(None, gt=0)
    setup: list[WebStep] = Field(default_factory=list)
    steps: list[WebStep] = Field(min_length=1)
    hold_ms: int | None = Field(None, ge=0)
    crop: Crop | None = None


_ADAPTER: TypeAdapter[Terminal | Web] = TypeAdapter(
    Annotated[Terminal | Web, Field(discriminator="kind")]
)


def schema() -> dict[str, Any]:
    """Return the clip file's JSON Schema."""
    return _ADAPTER.json_schema(by_alias=True)


def parse(fields: Mapping[str, Any], where: str) -> Terminal | Web:
    """Return a clip from its fields, `where` naming it in an error.

    Raises:
        ClipError: A field is unknown, missing or the wrong type.
    """
    try:
        return _ADAPTER.validate_python(fields)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in found['loc']) or 'file'}: {found['msg']}"
            for found in error.errors()
        )
        raise ClipError(f"{where}: {problems}") from None


def read(path: Path) -> Terminal | Web:
    """Return a YAML or JSON clip file, named for the file when it sets no `id`.

    Raises:
        ClipError: It isn't a mapping, or a field is wrong.
        OSError: It can't be read.
    """
    text = path.read_text(encoding="utf-8")
    try:
        loaded = (
            json.loads(text)
            if path.suffix.lower() == ".json"
            else yaml.load(text, Loader=_Loader)  # noqa: S506 -- a SafeLoader subclass
        )
    except (json.JSONDecodeError, yaml.YAMLError) as error:
        raise ClipError(f"{path}: {error}") from None
    if not isinstance(loaded, Mapping):
        raise ClipError(f"{path}: a clip file is a mapping of fields")
    clip = parse(loaded, str(path))
    return clip if clip.id else clip.model_copy(update={"id": path.stem})
