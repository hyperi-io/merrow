"""Iconify icon packs: the one reader render, post-render, lint and profiles share."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from merrow import MerrowError


@dataclass(frozen=True, slots=True)
class IconPack:
    """One Iconify pack file.

    Attributes:
        prefix: The pack's prefix, as in `aws:s3`.
        data: The whole pack, as Mermaid registers it.
    """

    prefix: str
    data: Mapping[str, Any]

    @property
    def icons(self) -> Mapping[str, Mapping[str, Any]]:
        """Return the pack's icons by name."""
        return self.data["icons"]

    def resolve(self, name: str) -> str | None:
        """Return the icon `name` draws, following aliases, or None when the pack lacks it."""
        aliases = self.data.get("aliases") or {}
        for _ in range(len(aliases) + 1):
            if name in self.icons:
                return name
            parent = aliases.get(name)
            if not isinstance(parent, Mapping) or "parent" not in parent:
                return None
            name = str(parent["parent"])
        return None

    def keys(self) -> set[str]:
        """Return every `prefix:name` the pack draws, aliases included."""
        names = [*self.icons, *(self.data.get("aliases") or {})]
        return {f"{self.prefix}:{name}" for name in names if self.resolve(name)}

    def box(self, name: str) -> dict[str, Any]:
        """Return an icon's body and its box, the pack's defaults filling what it lacks."""
        icon = self.icons[name]
        found = {"body": icon["body"]}
        for key, default in (("left", 0), ("top", 0), ("width", 16), ("height", 16)):
            found[key] = icon.get(key, self.data.get(key, default))
        return found


def read(path: Path) -> IconPack | None:
    """Return the Iconify pack in a file, or None for other JSON, such as group styles.

    Raises:
        MerrowError: The file isn't JSON.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise MerrowError(f"{path} is not a JSON icon pack: {error}") from error
    if not isinstance(data, Mapping):
        return None
    icons, prefix = data.get("icons"), data.get("prefix")
    if not isinstance(icons, Mapping) or not isinstance(prefix, str):
        return None
    return IconPack(prefix, data)


def read_all(paths: Iterable[Path]) -> list[IconPack]:
    """Return every Iconify pack among the files, in order.

    Raises:
        MerrowError: A file isn't JSON.
    """
    return [pack for path in paths if (pack := read(path)) is not None]
