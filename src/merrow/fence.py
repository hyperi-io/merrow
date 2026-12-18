"""Fenced code blocks on a Markdown page, read the way a Markdown renderer reads them.

Render, apply and lint all take a page's diagrams from here, so a fence one of
them sees is a fence they all see.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

# A fence opener and the first word of its info string: ```mermaid, ~~~c++, ```{mermaid} title="x".
_OPENER = re.compile(r"^(\s*)(`{3,}|~{3,})[ \t]*([^\s`]*)")


@dataclass(frozen=True, slots=True)
class Fence:
    """One fenced block.

    Attributes:
        kind: The info string's first word, lower case, `{}` and `.` stripped.
        opener: The opening line's index.
        closer: The closing line's index, or the line count where the page ends first.
        indent: The opener's indent, taken off each body line as Markdown does.
        lines: The body lines, that indent removed.
    """

    kind: str
    opener: int
    closer: int
    indent: str
    lines: list[str]

    @property
    def body(self) -> str:
        """Return the body lines joined by newlines."""
        return "\n".join(self.lines)


def _dedent(line: str, width: int) -> str:
    """Return `line` with up to `width` leading whitespace characters removed."""
    cut = len(line) - len(line.lstrip())
    return line[min(cut, width) :]


def fences(lines: Sequence[str]) -> list[Fence]:
    """Return every top-level fence in `lines`, in order.

    A fence closes on a line of its own character alone, at least as long as
    its opener, or at the end of the page. A fence inside another is body text.
    """
    found: list[Fence] = []
    index = 0
    while index < len(lines):
        opened = _OPENER.match(lines[index])
        if not opened:
            index += 1
            continue
        indent, marker = opened.group(1), opened.group(2)
        closer = index + 1
        while closer < len(lines):
            text = lines[closer].strip()
            if set(text) == {marker[0]} and len(text) >= len(marker):
                break
            closer += 1
        body = [_dedent(line, len(indent)) for line in lines[index + 1 : closer]]
        kind = opened.group(3).strip("{}.").lower()
        found.append(Fence(kind, index, closer, indent, body))
        index = closer + 1
    return found


def inside(found: Sequence[Fence]) -> set[int]:
    """Return the index of every line a fence takes, its opener and closer included."""
    return {line for fence in found for line in range(fence.opener, fence.closer + 1)}
