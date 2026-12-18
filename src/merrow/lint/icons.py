"""Every icon a diagram names must exist in a built pack, as an icon or an alias."""

import re
from collections.abc import Iterable, Sequence
from pathlib import Path

from merrow import iconpack


def known_keys(packs: Iterable[Path]) -> set[str]:
    """Return every `prefix:name` the Iconify pack files define, aliases included."""
    return {key for pack in iconpack.read_all(packs) for key in pack.keys()}


def unresolved(
    source: str, patterns: Sequence[re.Pattern[str]], known: Iterable[str]
) -> list[str]:
    """Return each icon key the diagram names that no pack defines, in order, once."""
    available = set(known)
    missing: list[str] = []
    for pattern in patterns:
        for found in pattern.finditer(source):
            key = found.group(1)
            if key not in available and key not in missing:
                missing.append(key)
    return missing
