"""Chart data files: TSV, YAML or JSON, one row per result, values kept as written."""

import csv
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

# `Time [ms]`: a column name with its unit in brackets.
_UNIT = re.compile(r"^(.*?)\s*\[([^\]]+)\]$")
# A number as a table writes it: thousands commas, and `about` before an estimate.
_NUMBER = re.compile(r"(?:about )?(-?[\d,]*\.?\d+)")


class DataError(ValueError):
    """A data file can't be read as rows."""


@dataclass(frozen=True, slots=True)
class Table:
    """A data file's rows.

    Attributes:
        path: The file read.
        columns: Column names in file order, units stripped.
        units: The unit a column's header names in brackets, by column.
        rows: One mapping a row, every value the text the file holds.
    """

    path: Path
    columns: tuple[str, ...]
    units: Mapping[str, str]
    rows: tuple[Mapping[str, str], ...]


def number(text: str) -> float | None:
    """Return a cell as a number, commas dropped and `about N` read as N, else None."""
    found = _NUMBER.fullmatch(text.strip())
    return float(found[1].replace(",", "")) if found else None


def _split_units(names: list[str]) -> tuple[tuple[str, ...], dict[str, str]]:
    columns, units = [], {}
    for name in names:
        found = _UNIT.match(name.strip())
        column = found[1] if found else name.strip()
        if found:
            units[column] = found[2]
        columns.append(column)
    return tuple(columns), units


def _tsv(path: Path) -> Table:
    lines = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if not lines:
        raise DataError(f"{path}: no header row")
    reader = csv.reader(lines, delimiter="\t")
    columns, units = _split_units(next(reader))
    rows = []
    for row_number, cells in enumerate(reader, 2):
        if len(cells) > len(columns):
            raise DataError(
                f"{path}: data row {row_number} has {len(cells)} cells, the header {len(columns)}"
            )
        rows.append(dict(zip(columns, [*cells, *[""] * len(columns)], strict=False)))
    return Table(path, columns, units, tuple(rows))


def _records(path: Path) -> Table:
    text = path.read_text(encoding="utf-8")
    loaded = (
        json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
    )
    found = loaded.get("rows") if isinstance(loaded, Mapping) else loaded
    if not isinstance(found, list) or not all(isinstance(r, Mapping) for r in found):
        raise DataError(f"{path}: a list of rows, or a mapping with `rows`")
    names: list[str] = []
    for row in found:
        names += [str(key) for key in row if str(key) not in names]
    columns, units = _split_units(names)
    renamed = dict(zip(names, columns, strict=True))
    rows = tuple(
        {
            renamed[str(key)]: "" if value is None else str(value)
            for key, value in row.items()
        }
        for row in found
    )
    return Table(path, columns, units, rows)


def read(path: Path) -> Table:
    """Return a data file's rows: TSV with an optional `#` comment block, or YAML or JSON rows.

    Raises:
        DataError: The file has no header, a row with more cells than the
            header, or YAML or JSON that isn't a list of rows.
        OSError: It can't be read.
    """
    if path.suffix.lower() == ".tsv":
        return _tsv(path)
    return _records(path)
