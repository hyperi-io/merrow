"""Build icon packs: by hand with `merrow pack build`, or the first time a diagram needs one."""

import importlib.util
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from merrow import MerrowError, config
from merrow.model import Limits, Source

# The modules each optional extra installs, checked before a command that needs it.
EXTRAS = {
    "render": ("playwright.sync_api", "scalo.http", "httpx2", "stamina"),
    "packs": ("nvchecker", "pypdfium2", "pydot", "scalo.http", "httpx2", "stamina"),
}

# `:::name` on a node, `class a,b name` lines and `icon: "prefix:name"`: the refs in Mermaid.
_REFS = re.compile(
    r":::([A-Za-z][\w-]*)|^\s*class\s+\S+\s+([A-Za-z][\w-]*)"
    r"|\bicon\s*:\s*[\"']?([\w-]+:[\w-]+)",
    re.M,
)


class UnlockedError(MerrowError):
    """A source has no lock entry, so there's no download to fetch."""


def installed(extra: str) -> bool:
    """Return whether every module of an optional extra is installed."""
    for module in EXTRAS[extra]:
        try:
            if importlib.util.find_spec(module) is None:
                return False
        except ModuleNotFoundError:
            return False
    return True


def build(
    settings: Any, source_id: str, download: Path | None = None
) -> dict[str, Any]:
    """Build one source into the packs dir and return its report.

    `download` is a file to build from, else the locked download, fetched.

    Raises:
        MerrowError: An unknown source or format, no lock entry, or a pack
            outside the packs dir.
        DownloadError: The download failed.
    """
    from merrow.convert import CONVERTERS
    from merrow.sources import fetch

    source = config.sources(settings).get(source_id)
    if source is None:
        raise MerrowError(f"no source {source_id!r} in the sources config")
    if source.format not in CONVERTERS:
        known = ", ".join(sorted(CONVERTERS))
        raise MerrowError(
            f"source {source_id!r} has format {source.format!r}, not one of {known}"
        )
    limits = config.limits(settings)
    if download is None:
        download = fetch_locked(settings, source_id, limits)
    built = CONVERTERS[source.format](download, source, limits)
    packs = config.packs_dir(settings)
    out = packs / built.name
    if out.parent.resolve() != packs.resolve():
        raise MerrowError(f"source {source_id!r} builds {built.name}, outside {packs}")
    data = json.dumps(built.data, separators=(",", ":")).encode("utf-8")
    fetch.write_atomic(out, data)
    return {"pack": str(out), "bytes": out.stat().st_size, **built.report}


def fetch_locked(settings: Any, source_id: str, limits: Limits) -> Path:
    """Return a source's locked download, fetched into the cache.

    Raises:
        UnlockedError: The source has no lock entry.
        DownloadError: The download failed.
    """
    from merrow.sources import fetch, lock

    pin = lock.pins(settings.get("lock")).get(source_id)
    if pin is None:
        raise UnlockedError(
            f"source {source_id!r} has no lock entry: run `merrow source update`"
        )
    return fetch.fetch(config.cache_dir(settings), source_id, pin, limits)


def _source(settings: Any, pack: str) -> Source | None:
    return next((s for s in config.sources(settings).values() if s.pack == pack), None)


def ensure(settings: Any, pack: str) -> bool:
    """Return whether a pack is there, building it first if a source makes it.

    The build needs the packs extra and the network. Without either, or when
    the build fails, the pack stays missing and the reason goes to stderr.
    """
    if pack in config.pack_files(settings):
        return True
    source = _source(settings, pack)
    if source is None or not installed("packs"):
        return False
    print(f"merrow: building the {pack} pack from {source.id}", file=sys.stderr)
    try:
        build(settings, source.id)
    except (MerrowError, OSError, LookupError, ValueError) as error:
        print(f"merrow: the {pack} pack didn't build: {error}", file=sys.stderr)
        return False
    return True


def ensure_for(settings: Any, refs: Iterable[str]) -> bool:
    """Build each unbuilt pack whose objects the refs name. Returns whether one was built.

    A ref is an object id (`carbon.cloud`), a Mermaid class name (`carbon-cloud`)
    or an icon (`carbon:cloud`).
    """
    built = config.pack_files(settings)
    refs = list(refs)
    wanted = {
        prefix
        for prefix, _, name in (ref.partition(":") for ref in refs)
        if name and prefix not in built
    }
    for entry in settings.get("generated_objects") or []:
        pack, prefix = str(entry["pack"]), str(entry["id_prefix"])
        if pack in built:
            continue
        hyphened = prefix.replace(".", "-")
        if any(ref.startswith((prefix, hyphened)) for ref in refs):
            wanted.add(pack)
    return any([ensure(settings, pack) for pack in sorted(wanted)])


def mermaid_refs(text: str) -> list[str]:
    """Return the class names and icons a Mermaid diagram gives its nodes."""
    return [a or b or c for a, b, c in _REFS.findall(text)]
