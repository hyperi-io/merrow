"""Hand-written Mermaid in a profile's look: its two managed regions.

An author writes the body, naming an object as `id:::aws-msk` (the object id
with dots as hyphens). apply sets the frontmatter, expands a bare object node
into the profile's label form, and rewrites the class block between the
markers. Each `:::` stays, so re-running is a no-op and picks up an object's
class. A label once written stays: delete it to take the object's new one.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from merrow.fence import fences
from merrow.graph import Node
from merrow.lint.diagram_check import diagram_type, split_front
from merrow.objects import L1Object
from merrow.paint import Paint
from merrow.profile import Profile, load, owner
from merrow.render import is_markdown
from merrow.write import misfits, profile_label

BEGIN = "%% merrow:begin"
END = "%% merrow:end"
_REF = re.compile(r"^(?P<id>[A-Za-z_]\w*)(?P<label>[\[({].*[\])}])?:::(?P<ref>[\w-]+)$")
_SUBGRAPH = re.compile(r"^subgraph\s+([A-Za-z_]\w*)")
_STYLE = re.compile(r"^style\s+(\S+)\s+(.*)$")
# Mermaid kinds that take the frontmatter alone: they can name no object.
_FRONT_ONLY = ("sequenceDiagram", "erDiagram", "classDiagram")


def _indent(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def _class_of(line: str) -> str:
    """Return the class a `classDef` line defines, or "" for any other line."""
    words = line.split()
    return words[1] if len(words) > 1 and words[0] == "classDef" else ""


def apply(source: str, profile: Profile, by_ref: Mapping[str, L1Object]) -> str:
    """Return one diagram with the profile's frontmatter and class block.

    `by_ref` is `objects.by_class_name` of the object library. A flowchart with
    class lines pasted in, no object and no class block keeps its shape: each
    class line is set in place.

    Raises:
        ValueError: An object styles as a class the profile doesn't define, a
            class block marker has no partner, or the frontmatter never closes.
    """
    front, body = split_front(source)
    if front == source:
        raise ValueError(
            "the frontmatter has no closing `---`, or no diagram under it: "
            "every line of the diagram would go"
        )
    flow = diagram_type(body)[0] in ("flowchart", "graph")
    kept, managed = [], False
    for line in body.splitlines():
        mark = line.strip()
        if mark == BEGIN and managed:
            raise ValueError(f"a second `{BEGIN}` before `{END}`")
        if mark == END and not managed:
            raise ValueError(f"`{END}` with no `{BEGIN}` above it")
        if mark in (BEGIN, END):
            managed = mark == BEGIN
        elif not managed:
            kept.append(line)
    if managed:
        raise ValueError(f"`{BEGIN}` has no `{END}`: every line under it would go")
    while kept and not kept[-1].strip():
        kept.pop()

    styles: dict[str, list[str]] = {}
    subgraphs, out = [], []
    for line in kept:
        match = _REF.match(line.strip())
        known = by_ref.get(match["ref"]) if match else None
        if match and known is not None:
            if problems := misfits(profile, known):
                raise ValueError("; ".join(problems))
            node = Node(match["id"], known.label, known.subtitle)
            label = match["label"] or profile_label(profile, node, known.shape)
            line = f"{_indent(line)}{match['id']}{label}:::{match['ref']}"
            style = known.style or profile.default_class
            styles.setdefault(style, []).append(match["id"])
        if found := _SUBGRAPH.match(line.strip()):
            subgraphs.append(found.group(1))
        out.append(line)

    pasted = BEGIN not in body and not styles and any(_class_of(ln) for ln in out)
    if flow and pasted:
        out = _refreshed(out, profile, subgraphs)
    elif flow:
        indent = next((_indent(ln) for ln in out[1:] if ln.strip()), "    ")
        order = [ln.split()[1] for ln in profile.class_lines]
        block = [
            f"class {','.join(styles[name])} {name}"
            for name in sorted(styles, key=order.index)
        ]
        block += [*profile.class_lines]
        block += [f"style {name} {profile.boundary}" for name in subgraphs]
        out += [f"{indent}{BEGIN}", *(indent + ln for ln in block), f"{indent}{END}"]
    front = profile.fronts["flowchart" if flow else "other"]
    return f"{front}\n" + "\n".join(out) + "\n"


def _refreshed(lines: list[str], profile: Profile, subgraphs: list[str]) -> list[str]:
    """Return a pasted class block brought up to the profile, each line in place.

    Each class line takes the profile's, and a missing one goes after the last.
    Each subgraph's boundary line takes the profile's unless it is one of the
    profile's group styles, and a missing one goes after the last boundary line.
    """
    lines_by_class = {ln.split()[1]: ln for ln in profile.class_lines}
    out: list[str] = []
    styled: set[str] = set()
    last_class = last_style = 0
    for line in lines:
        name = _class_of(line)
        style = _STYLE.match(line.strip())
        if name:
            line = _indent(line) + lines_by_class.get(name, line.strip())
            last_class = len(out) + 1
        elif style and style[1] in subgraphs:
            styled.add(style[1])
            if style[2] not in profile.boundaries:
                line = f"{_indent(line)}style {style[1]} {profile.boundary}"
            last_style = len(out) + 1
        out.append(line)
    indent = _indent(out[last_class - 1])
    have = {_class_of(ln) for ln in out}
    classes = [indent + ln for name, ln in lines_by_class.items() if name not in have]
    boundaries = [
        f"{indent}style {name} {profile.boundary}"
        for name in subgraphs
        if name not in styled
    ]
    # The boundary lines follow the class lines, so a new one lands after both.
    at = max(last_style, last_class)
    out[at:at] = boundaries
    out[last_class:last_class] = classes
    return out


def managed(source: str, by_ref: Mapping[str, L1Object]) -> bool:
    """Return whether a diagram takes the profile.

    It does when it names an object, carries the class block or a frontmatter,
    or is a sequence, ER or class diagram, which can name no object.
    """
    names = {m["ref"] for ln in source.splitlines() if (m := _REF.match(ln.strip()))}
    front, body = split_front(source)
    front_only = diagram_type(body)[0] in _FRONT_ONLY
    fronted = front is not None
    return BEGIN in source or bool(names & set(by_ref)) or front_only or fronted


def applied(
    path: Path, profile: Profile, by_ref: Mapping[str, L1Object]
) -> tuple[str, str]:
    """Return a file's text and its text with the profile applied, writing nothing.

    The profile goes on a `.mmd` file, or on each managed fence in Markdown.
    A fence is managed once it names an object or carries the class block or
    a frontmatter. A sequence, ER or class diagram is always managed: it can
    name no object.

    Raises:
        ValueError: An object styles as a class the profile doesn't define, a
            class block marker has no partner, or a frontmatter never closes.
    """
    text = path.read_text(encoding="utf-8")
    if not is_markdown(path):
        return text, apply(text, profile, by_ref)
    lines = text.split("\n")
    out, start = [], 0
    for fence in fences(lines):
        if fence.kind != "mermaid" or not managed(fence.body, by_ref):
            continue
        new = apply(fence.body, profile, by_ref).rstrip("\n").split("\n")
        out += lines[start : fence.opener + 1]
        out += [fence.indent + line if line else line for line in new]
        start = fence.closer
    # A fence the page ends inside takes the page's last newline as a body line.
    tail = lines[start:] or [""] * text.endswith("\n")
    return text, "\n".join(out + tail)


@dataclass(slots=True)
class Looks:
    """The look a managed diagram takes in each theme of a destination, profiles loaded once a run.

    Attributes:
        settings: merrow's settings.
        pages: The destination's themes.
        by_ref: `objects.by_class_name` of the object library.
        default: The profile a diagram takes when its frontmatter names none.
    """

    settings: Any
    pages: Mapping[str, Mapping[str, Any]]
    by_ref: Mapping[str, L1Object]
    default: Profile
    _owners: dict[str, Profile | None] = field(default_factory=dict)
    _loaded: dict[tuple[str, str], Profile] = field(default_factory=dict)

    def themed(self, source: str) -> dict[str, str]:
        """Return the diagram each theme draws: in its profile's look when managed, else as written.

        The profile is the one whose frontmatter the diagram carries, else `default`.

        Raises:
            ValueError: The diagram can't take its profile, as `apply` says.
        """
        profiles = self._profiles(source)
        if profiles is None:
            return dict.fromkeys(self.pages, source)
        return {
            theme: apply(source, shown, self.by_ref)
            for theme, shown in profiles.items()
        }

    def paints(self, source: str) -> dict[str, Paint]:
        """Return the paint each theme's profile gives a managed diagram, none for one drawn as written."""
        profiles = self._profiles(source) or {}
        return {theme: shown.paint for theme, shown in profiles.items() if shown.paint}

    def _profiles(self, source: str) -> dict[str, Profile] | None:
        """Return the profile each theme draws a managed diagram in, None for one drawn as written."""
        if not managed(source, self.by_ref):
            return None
        front = split_front(source)[0]
        name = owner(self.settings, front, self.default, self._owners).name
        for theme in self.pages:
            if (name, theme) not in self._loaded:
                self._loaded[name, theme] = load(self.settings, name, theme, self.pages)
        return {theme: self._loaded[name, theme] for theme in self.pages}
