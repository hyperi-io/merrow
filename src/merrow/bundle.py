"""The pinned script bundles a browser page runs: Mermaid for diagrams, Vega and Vega-Lite for charts.

npm/package-lock.json pins each and Renovate keeps them current. merrow
downloads the tarball the lock names, checks it against the lock's sha512
integrity, and caches the bundle file from it, so no Node.js install is needed.
"""

import base64
import hashlib
import io
import json
import tarfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from merrow import MerrowError, config

LOCKFILE = Path(__file__).parent / "npm" / "package-lock.json"


class BundleError(MerrowError):
    """The pinned bundle could not be fetched, or didn't match the lock."""


def _pin(package: str) -> dict[str, str]:
    """Return the lock's `version`, `resolved` and `integrity` for a package."""
    lock = json.loads(LOCKFILE.read_text(encoding="utf-8"))
    return lock["packages"][f"node_modules/{package}"]


def version(settings: Any, package: str = "") -> str:
    """Return the version the lock pins for `package`, Mermaid's by default."""
    return _pin(package or settings.get("render")["bundle"]["package"])["version"]


def _integrity(data: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")


def path(settings: Any) -> Path:
    """Return the cached Mermaid bundle file, downloading the pinned tarball when missing.

    Raises:
        BundleError: The tarball doesn't match the lock, or lacks the bundle file.
    """
    return fetch(settings, settings.get("render")["bundle"])


def fetch(settings: Any, wanted: Mapping[str, Any]) -> Path:
    """Return one cached bundle file: `wanted` names the npm `package` and the `file` in its tarball.

    Raises:
        BundleError: The tarball doesn't match the lock, or lacks the bundle file.
    """
    pin = _pin(wanted["package"])
    member = str(wanted["file"])
    target = (
        config.cache_dir(settings)
        / "bundle"
        / f"{wanted['package']}-{pin['version']}"
        / Path(member).name
    )
    # The lock pins the tarball, so the file's own digest is kept beside it at extract time.
    digest = target.with_name(target.name + ".sha256")
    if target.is_file() and digest.is_file():
        if hashlib.sha256(target.read_bytes()).hexdigest() == digest.read_text(
            encoding="utf-8"
        ):
            return target
    # Only a download needs the HTTP client, which the render extra brings.
    from merrow.sources.fetch import download, write_atomic

    data = download(pin["resolved"], config.limits(settings))
    if _integrity(data) != pin["integrity"]:
        raise BundleError(f"{pin['resolved']} doesn't match the lock's integrity")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        try:
            handle = archive.extractfile(member)
        except KeyError as missing:
            raise BundleError(f"{pin['resolved']} has no {member}") from missing
        if handle is None:
            raise BundleError(f"{pin['resolved']}: {member} is not a file")
        body = handle.read()
        write_atomic(target, body)
        write_atomic(digest, hashlib.sha256(body).hexdigest().encode("utf-8"))
    return target
