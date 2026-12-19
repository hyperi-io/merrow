"""Profiles: DTCG tokens and templates in, the blocks a diagram carries out."""

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from merrow import config, iconpack, paint
from merrow.lint import findings
from merrow.packs import ensure as ensure_pack
from merrow.paint import Paint

# A DTCG alias: a dotted token path in braces. A CSS rule's braces never hold one.
_ALIAS = re.compile(r"\{([A-Za-z][\w-]*(?:\.[\w-]+)+)\}")
_MAX_DEPTH = 8
# An icon's first fill colour: an AWS service icon's category colour.
_FILL = re.compile(r'fill="(#[0-9A-Fa-f]{6})"')


class ProfileError(ValueError):
    """A profile or destination names something that isn't defined, or a key it can't take."""


@dataclass(frozen=True, slots=True)
class Profile:
    """What a profile generates.

    Attributes:
        name: The profile's key under `profiles`.
        fronts: Frontmatter by diagram family, `flowchart` or `other`.
        class_lines: One `classDef` line a class, in the configured order.
        boundary: The style a subgraph boundary line carries.
        node_label: A node's label, `subtitle` and `plain`, its `{node.*}` and
            `{shape.*}` fields left for the writer.
        shapes: Each shape's opening and closing brackets.
        default_shape: The shape of a node whose object names none.
        default_class: The class of a node with no object.
        max_ranks: The longest chain drawn left to right before pattern B, 0 for never.
        stage_title: A pattern B stage's title, `{n}` its number.
        limits: Every `lint.limits` entry, the profile's own `limits` over
            them. The page's limits are the destination's.
        label_styling: Styling lint fails inside a quoted label.
        caption_styling: Styling lint fails when a caption names it.
        waive: The ids of the lint findings dropped for this profile.
        icon_node: How a node whose object has an icon is drawn, its `{node.*}`
            fields left for the writer. None draws every node as a box.
        group_boundaries: A group's style by the `group_style` its object names.
        group_icons: Put each group's icon in its corner after render.
        icon_sizes: Each built icon's artwork height by `prefix:name`, from the
            packs the profile names.
        icon_fills: Each built icon's first fill colour by `prefix:name`.
        service_group: The `group_style` that takes its icon's colour, if any.
        row_groups: Lay a group with no arrow between its members left to right.
        stack_after: Stack a boundary diagram whose inside runs past this many
            columns, 0 for never.
        warn: The ids of the lint findings this profile prints but never fails.
        older_fronts: Earlier frontmatter by family, which lint still passes
            and apply replaces.
        limits_set: The limits the profile sets itself, which a finding names.
        paint: Gradient fills and a glow for its classes, from its `paint` entry.
    """

    name: str
    fronts: Mapping[str, str]
    class_lines: tuple[str, ...]
    boundary: str
    node_label: Mapping[str, str]
    shapes: Mapping[str, tuple[str, str]]
    default_shape: str
    default_class: str
    max_ranks: int
    stage_title: str
    limits: Mapping[str, float]
    label_styling: re.Pattern[str]
    caption_styling: re.Pattern[str]
    icon_node: str | None = None
    waive: frozenset[str] = frozenset()
    group_boundaries: Mapping[str, str] = field(default_factory=dict)
    group_icons: bool = False
    icon_sizes: Mapping[str, int] = field(default_factory=dict)
    icon_fills: Mapping[str, str] = field(default_factory=dict)
    service_group: str = ""
    row_groups: bool = False
    stack_after: int = 0
    warn: frozenset[str] = frozenset()
    older_fronts: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    limits_set: frozenset[str] = frozenset()
    paint: Paint | None = None

    def takes(self, front: str | None) -> bool:
        """Return whether `front` is one of this profile's frontmatters, current or older."""
        older = (text for texts in self.older_fronts.values() for text in texts)
        return front in self.fronts.values() or front in older

    def front_passes(self, front: str, family: str) -> bool:
        """Return whether `front` is the profile's `family` frontmatter, current or older."""
        return front == self.fronts[family] or front in self.older_fronts.get(
            family, ()
        )

    @property
    def classes(self) -> frozenset[str]:
        """Return the class names the profile defines."""
        return frozenset(line.split()[1] for line in self.class_lines)

    @property
    def boundaries(self) -> frozenset[str]:
        """Return every style a subgraph boundary line may carry."""
        return frozenset({self.boundary, *self.group_boundaries.values()})


def tokens(
    tree: Mapping[str, Any], prefix: str = "", kind: str | None = None
) -> Iterator[tuple[str, str]]:
    """Yield each DTCG token as its dotted path and value, aliases unresolved.

    A list value, such as a font family, is joined with commas. A `kind`
    yields only the tokens of that `$type`.
    """
    for key, value in tree.items():
        if key.startswith("$") or not isinstance(value, Mapping):
            continue
        if "$value" in value:
            if kind is not None and value.get("$type") != kind:
                continue
            raw = value["$value"]
            yield prefix + key, ", ".join(raw) if isinstance(raw, list) else str(raw)
        else:
            yield from tokens(value, f"{prefix}{key}.", kind)


def _font(settings: Any) -> str:
    """Return the forced font stack, commas between faces, or "" for none."""
    forced = settings.get("font") or ""
    return ", ".join(forced) if isinstance(forced, list) else str(forced)


def fill(text: str, scope: Mapping[str, str]) -> str:
    """Replace each alias in `text` once, leaving what the values hold alone.

    Raises:
        ProfileError: An alias names nothing in `scope`.
    """

    def value(match: re.Match[str]) -> str:
        if match.group(1) not in scope:
            raise ProfileError(f"no token {match.group(1)}")
        return scope[match.group(1)]

    return _ALIAS.sub(value, text)


def resolve(text: str, scope: Mapping[str, str]) -> str:
    """Replace every alias in `text`, following aliases to aliases.

    Raises:
        ProfileError: An alias names nothing, or aliases loop.
    """
    for _ in range(_MAX_DEPTH):
        if not _ALIAS.search(text):
            return text
        text = fill(text, scope)
    raise ProfileError(f"aliases nest deeper than {_MAX_DEPTH}: {text}")


def _expand(template: str, scope: Mapping[str, str]) -> str:
    """Resolve a template, a multi-line value taking its placeholder's indent."""
    out = []
    for line in template.splitlines():
        whole = _ALIAS.fullmatch(line.strip())
        lines = scope.get(whole.group(1), "") if whole else ""
        if "\n" in lines:
            indent = line[: len(line) - len(line.lstrip())]
            out += [indent + part for part in lines.splitlines()]
        else:
            out.append(resolve(line, scope))
    return "\n".join(out)


def _partial(text: str, scope: Mapping[str, str]) -> str:
    """Resolve the tokens `scope` holds, leaving other aliases for the writer."""
    for _ in range(_MAX_DEPTH):
        done = _ALIAS.sub(lambda m: scope.get(m.group(1), m.group(0)), text)
        if done == text:
            return text
        text = done
    raise ProfileError(f"aliases nest deeper than {_MAX_DEPTH}: {text}")


def _icon_facts(settings: Any, packs: Sequence[str]) -> dict[str, tuple[int, str]]:
    """Return each icon's height and first fill colour in the named packs, every pack for `all`.

    Aliases are included. An icon with no fill colour has an empty one.

    Raises:
        FileNotFoundError: A pack isn't built and no source could build it.
    """
    if packs != "all":
        for name in packs:
            ensure_pack(settings, name)
    files = config.pack_files(settings)
    found = {}
    for name in files if packs == "all" else packs:
        path = files.get(name)
        if path is None:
            missing = config.packs_dir(settings) / f"{name}.json"
            raise FileNotFoundError(
                f"{missing} is missing: run `merrow pack build` for it"
            )
        pack = iconpack.read(path)
        if pack is None:
            continue
        for key in pack.keys():
            box = pack.box(str(pack.resolve(key.partition(":")[2])))
            colour = _FILL.search(box["body"])
            found[key] = (int(box["height"]), colour[1] if colour else "")
    return found


def _group_boundaries(
    settings: Any,
    styles: Mapping[str, Any],
    order: Sequence[str],
    scope: Mapping[str, str],
    fills: frozenset[str],
) -> dict[str, str]:
    """Return each group style in a built pack by its key, as boundary properties.

    A `service` style adds one style a service colour, keyed `<service>:<colour>`:
    AWS's custom group for one service takes that service's category colour.

    Raises:
        FileNotFoundError: The pack isn't built and no source could build it.
    """
    ensure_pack(settings, styles["pack"])
    path = config.pack_files(settings).get(styles["pack"])
    if path is None:
        missing = config.packs_dir(settings) / f"{styles['pack']}.json"
        raise FileNotFoundError(
            f"{missing} is missing: run `merrow pack build {styles['pack']}`"
        )
    found = {}
    for group in json.loads(path.read_text(encoding="utf-8"))[styles["theme"]]:
        fields = {
            "fill": "none",
            "stroke": group["stroke"],
            "stroke-width": styles["stroke_width"],
            "color": group["label_colour"],
        }
        if dash := styles["dash"].get(group["dash"]):
            fields["stroke-dasharray"] = dash
        found[group["key"]] = _properties(fields, order, scope)
    if service := styles.get("service"):
        for colour in sorted(fills - {""}):
            fields = {"fill": "none", "stroke": colour}
            fields |= {
                "stroke-width": styles["stroke_width"],
                "color": styles["service_label"],
            }
            found[f"{service}:{colour}"] = _properties(fields, order, scope)
    return found


def _older(
    fronts: Mapping[str, str], entry: Mapping[str, Any]
) -> dict[str, tuple[str, ...]]:
    """Return each earlier frontmatter: the current one less the lines `older_fronts` lists."""
    found = {}
    for family, dropped in (entry.get("older_fronts") or {}).items():
        current = fronts[family].splitlines()
        found[family] = tuple(
            "\n".join(line for line in current if line.strip() not in set(lines))
            for lines in dropped
        )
    return found


def _properties(
    fields: Mapping[str, Any], order: Sequence[str], scope: Mapping[str, str]
) -> str:
    return ",".join(
        f"{p}:{resolve(str(fields[p]), scope)}" for p in order if p in fields
    )


def _merge(base: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    """Return `base` with `over`'s entries on top, a mapping entry key by key."""
    merged = {key: value for key, value in base.items() if key not in over}
    for key, value in over.items():
        below = base.get(key)
        both = isinstance(value, Mapping) and isinstance(below, Mapping)
        merged[key] = {**below, **value} if both else value
    return merged


def extended(
    entries: Mapping[str, Any],
    name: str,
    kind: str = "profile",
    seen: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Return a named entry over the one it `extends`, if any.

    `kind` is what the entries are, for the error: a profile or a destination.

    Raises:
        ProfileError: The entry, or one it extends, isn't defined, or they loop.
    """
    found = entries.get(name)
    if not found:
        raise ProfileError(f"no {kind} {name}")
    parent = found.get("extends")
    if not parent:
        return dict(found)
    if parent in (*seen, name):
        chain = " -> ".join((*seen, name, parent))
        raise ProfileError(f"{kind}s extend in a loop: {chain}")
    return _merge(extended(entries, parent, kind, (*seen, name)), found)


def _limits(
    name: str, standard: Mapping[str, Any], limits: Mapping[str, Any]
) -> dict[str, float]:
    """Return the diagram limits: the standard's under `lint.limits`, the profile's over them.

    Raises:
        ProfileError: It sets a limit the standard doesn't, such as a page's.
    """
    for key in limits:
        if key not in standard:
            raise ProfileError(
                f"profile {name} sets limits.{key}: a profile's limits are "
                f"{', '.join(standard)}, and a page's go in "
                f"destinations.<name>.limits.{key}"
            )
    return {key: float(value) for key, value in {**standard, **limits}.items()}


def _finding_ids(name: str, lint: Mapping[str, Any], key: str) -> frozenset[str]:
    """Return the finding ids a profile lists under `lint.<key>`: `waive` or `warn`.

    Raises:
        ProfileError: It names an id that is no lint finding or is a page's
            finding, or waives by the
            `layout_waive` pattern, which reads the findings' text.
    """
    if "layout_waive" in lint:
        raise ProfileError(
            f"profile {name} sets lint.layout_waive: list the findings' ids "
            "under lint.waive, such as [skip-arrow, back-arrow]"
        )
    verb = {"waive": "waives", "warn": "warns on"}[key]
    ids = frozenset(str(found) for found in lint.get(key) or ())
    unknown = sorted(ids - findings.IDS)
    if unknown:
        raise ProfileError(
            f"profile {name} {verb} {unknown[0]}, which is no lint finding"
        )
    page = sorted(ids & findings.PAGE_IDS)
    if page:
        raise ProfileError(
            f"profile {name} {verb} {page[0]}, a finding on the page: a profile "
            f"{verb} only its diagrams' findings"
        )
    return ids


# The keys a profile needs, its own or from the profile it extends.
_REQUIRED = (
    "tokens",
    "class_properties",
    "classes",
    "front",
    "boundary",
    "node_label",
    "shapes",
    "default_shape",
    "default_class",
    "layout.max_ranks",
    "layout.stage_title",
    "lint.label_styling",
    "lint.caption_styling",
)


def _required(name: str, entry: Mapping[str, Any]) -> None:
    """Check a profile has every key in `_REQUIRED`.

    Raises:
        ProfileError: It lacks one.
    """
    for path in _REQUIRED:
        found: Any = entry
        for key in path.split("."):
            if not isinstance(found, Mapping) or key not in found:
                raise ProfileError(
                    f"profile {name} has no {path}: set it, or extend a profile that does"
                )
            found = found[key]


def _check_layout(name: str, entry: Mapping[str, Any]) -> None:
    """Check the layout numbers are usable and `default_class` is one of `classes`.

    Raises:
        ProfileError: `max_ranks` or `stack_after` is negative, or the default class is unknown.
    """
    layout = entry["layout"]
    if int(layout["max_ranks"]) < 0:
        raise ProfileError(f"profile {name}: layout.max_ranks can't be negative")
    if int(layout.get("stack_after", 0)) < 0:
        raise ProfileError(f"profile {name}: layout.stack_after can't be negative")
    if str(entry["default_class"]) not in entry["classes"]:
        raise ProfileError(
            f"profile {name}: default_class {entry['default_class']} isn't one of its classes"
        )


def _themed(settings: Any, name: str, theme: str | None) -> dict[str, Any]:
    """Return a profile's entry, the one it extends under it and its `theme` entry over it.

    Raises:
        ProfileError: The profile, or one it extends, isn't defined.
    """
    entry = extended(settings.get("profiles") or {}, name)
    return _merge(entry, (entry.get("themes") or {}).get(theme) or {})


def _scope(
    settings: Any,
    entry: Mapping[str, Any],
    theme: str | None,
    pages: Mapping[str, Mapping[str, Any]] | None,
) -> dict[str, str]:
    """Return every token a profile entry's files define, aliases unresolved, by dotted path.

    Raises:
        FileNotFoundError: A token file is in no reference repo and not in merrow.
    """
    pages = pages or settings.get("render")["themes"]
    page = pages.get(theme) or next(iter(pages.values()))
    scope: dict[str, str] = {"page.background": str(page["background"])}
    font = _font(settings)
    for relative in entry.get("tokens") or ():
        path = config.data_file(settings, relative)
        tree = json.loads(path.read_text(encoding="utf-8"))
        scope.update(tokens(tree))
        if font:
            scope.update({key: font for key, _ in tokens(tree, kind="fontFamily")})
    return scope


def token_scope(
    settings: Any,
    name: str | None = None,
    theme: str | None = None,
    pages: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, str]:
    """Return a profile's tokens in a theme, by dotted path, every alias resolved.

    It needs only the profile's `tokens`, so a profile made for charts alone loads.

    Raises:
        ProfileError: The profile isn't defined, or a token names one that isn't.
        FileNotFoundError: A token file is in no reference repo and not in merrow.
    """
    entry = _themed(settings, name or str(settings.get("profile")), theme)
    scope = _scope(settings, entry, theme, pages)
    return {key: resolve(value, scope) for key, value in scope.items()}


def load(
    settings: Any,
    name: str | None = None,
    theme: str | None = None,
    pages: Mapping[str, Mapping[str, Any]] | None = None,
) -> Profile:
    """Return the named profile, else the configured one, generated from its tokens.

    A profile that `extends` another overrides that one's entries, and a
    `theme` the profile lists under `themes` overrides its own, a mapping entry
    key by key. A `font` setting replaces every fontFamily token. `{page.background}`
    is the render theme's page colour, the first theme's with no `theme`.
    `pages` is a destination's themes, in place of `render.themes`.

    Raises:
        ProfileError: The profile, or a token it names, isn't defined, it lacks
            a key it needs, it sets a page limit, or it waives an id that is no
            lint finding.
        FileNotFoundError: A token file is in no reference repo and not in merrow.
    """
    name = name or str(settings.get("profile"))
    entry = _themed(settings, name, theme)
    _required(name, entry)
    scope = _scope(settings, entry, theme, pages)
    order = list(entry["class_properties"])
    defaults = entry.get("class_defaults") or {}
    class_lines, icon_lines = [], []
    for class_name, own in entry["classes"].items():
        fields = {**defaults, **own}
        class_lines.append(f"classDef {class_name} {_properties(fields, order, scope)}")
        if "icon" in fields and entry.get("icon_css"):
            icon = resolve(str(fields["icon"]), scope)
            each = {**scope, "class.name": class_name, "class.icon": icon}
            icon_lines.append(resolve(entry["icon_css"], each))
    scope["profile.icon_css"] = "\n".join(icon_lines)
    _check_layout(name, entry)
    packs = entry.get("icon_packs") or []
    facts = _icon_facts(
        settings, [packs] if isinstance(packs, str) and packs != "all" else packs
    )
    fills = frozenset(fill for _, fill in facts.values())
    fronts = {family: _expand(text, scope) for family, text in entry["front"].items()}
    painted = _paint(name, entry, scope)
    return Profile(
        name,
        fronts,
        tuple(class_lines),
        _properties(entry["boundary"], order, scope),
        dict(entry["node_label"]),
        {
            shape: (str(pair[0]), str(pair[1]))
            for shape, pair in entry["shapes"].items()
        },
        str(entry["default_shape"]),
        str(entry["default_class"]),
        int(entry["layout"]["max_ranks"]),
        str(entry["layout"]["stage_title"]),
        _limits(name, settings.get("lint")["limits"], entry.get("limits") or {}),
        re.compile(str(entry["lint"]["label_styling"])),
        re.compile(str(entry["lint"]["caption_styling"])),
        _partial(str(entry["icon_node"]), scope) if entry.get("icon_node") else None,
        _finding_ids(name, entry["lint"], "waive"),
        _group_boundaries(settings, entry["group_styles"], order, scope, fills)
        if entry.get("group_styles")
        else {},
        bool(entry.get("group_icons")),
        {key: size for key, (size, _) in facts.items()},
        {key: fill for key, (_, fill) in facts.items()},
        str((entry.get("group_styles") or {}).get("service", "")),
        bool(entry["layout"].get("row_groups")),
        int(entry["layout"].get("stack_after", 0)),
        warn=_finding_ids(name, entry["lint"], "warn"),
        older_fronts=_older(fronts, entry),
        limits_set=frozenset(entry.get("limits") or ()),
        paint=painted,
    )


def _paint(
    name: str, entry: Mapping[str, Any], scope: Mapping[str, str]
) -> Paint | None:
    """Return the profile's paint, or None without a `paint` entry.

    Raises:
        ProfileError: The entry is wrong, or its text falls under the contrast floor on a fill.
    """
    if not entry.get("paint"):
        return None
    try:
        painted = paint.from_entry(
            entry["paint"], lambda text: resolve(text, scope), list(entry["classes"])
        )
    except paint.PaintError as error:
        raise ProfileError(f"profile {name}: {error}") from None
    if problems := painted.problems():
        raise ProfileError(f"profile {name}: " + "; ".join(problems))
    return painted


def owner(
    settings: Any,
    front: str | None,
    default: Profile,
    loaded: dict[str, Profile | None],
) -> Profile:
    """Return the profile whose frontmatter `front` is, current or older, else `default`.

    A profile that can't load here, such as one whose pack isn't built, is
    skipped. `loaded` caches each profile by name across a run.
    """
    if front is None or default.takes(front):
        return default
    for name in settings.get("profiles") or {}:
        if name not in loaded:
            try:
                loaded[name] = load(settings, name)
            except ProfileError, FileNotFoundError:
                loaded[name] = None
        candidate = loaded[name]
        if candidate and candidate.takes(front):
            return candidate
    return default
