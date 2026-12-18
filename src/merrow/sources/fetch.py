"""Verified downloads into the cache, keyed by the lock's SHA-256."""

import hashlib
import ipaddress
import os
import re
import socket
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import httpx
import stamina
from scalo.crypto import CryptoProfile, ssl_context
from scalo.logger import logger

from merrow import MerrowError
from merrow.config import contained
from merrow.model import Limits
from merrow.sources.lock import Pin


class DownloadError(MerrowError):
    """A download failed, was too large, or didn't match its pin."""


def download(url: str, limits: Limits) -> bytes:
    """Return the body at `url`, read in chunks and stopped past `limits.download_bytes`.

    A network failure is retried, then reported as a DownloadError.

    Raises:
        DownloadError: The server refused it, the network failed, the URL or a
            redirect isn't allowed, or the body is over `limits.download_bytes`.
    """
    try:
        return _download(url, limits)
    except httpx.TransportError as error:
        raise DownloadError(f"{url}: {error}") from error


@stamina.retry(on=httpx.TransportError, attempts=3)
def _download(url: str, limits: Limits) -> bytes:
    """Return the body at `url`, read in chunks and stopped past `limits.download_bytes`.

    Raises:
        DownloadError: The server refused it, the URL or a redirect isn't
            allowed, or the body is over `limits.download_bytes`.
    """
    cap = limits.download_bytes
    # Publisher downloads redirect routinely (GitHub archives to codeload). No
    # credentials are sent, and each hop is held to the same schemes and hosts.
    # Identity encoding and raw chunks, so no decoder inflates a chunk past the cap.
    with (
        httpx.Client(
            verify=ssl_context(CryptoProfile.PUBLIC_WEB),
            timeout=limits.download_timeout_seconds,
            follow_redirects=True,
            headers={"Accept-Encoding": "identity"},
            event_hooks={"request": [lambda request: _allowed(request.url, limits)]},
        ) as client,
        client.stream("GET", url) as response,
    ):
        if response.is_error:
            raise DownloadError(f"{url}: HTTP {response.status_code}")
        encoding = response.headers.get("content-encoding", "identity").lower()
        if encoding != "identity":
            raise DownloadError(
                f"{url} came {encoding}-encoded after asking for identity"
            )
        # httpcore refuses a Content-Length that is no number before this reads it.
        declared = int(response.headers.get("content-length") or 0)
        if declared > cap:
            raise DownloadError(f"{url} is {declared} bytes, over {cap}")
        body = bytearray()
        for chunk in response.iter_raw(chunk_size=65536):
            if len(body) + len(chunk) > cap:
                raise DownloadError(f"{url} is over {cap} bytes")
            body += chunk
    return bytes(body)


def _allowed(url: httpx.URL, limits: Limits) -> None:
    """Refuse a request, first or redirected, to a scheme or host the limits don't allow.

    Raises:
        DownloadError: The scheme isn't listed, or the host is private and that's off.
    """
    if url.scheme not in limits.download_schemes:
        allowed = ", ".join(sorted(limits.download_schemes))
        raise DownloadError(f"{url}: {url.scheme} is not a download scheme ({allowed})")
    if not limits.private_hosts and _private(url.host):
        raise DownloadError(f"{url}: {url.host} is a private address")


def _private(host: str) -> bool:
    """Return whether `host` names or resolves to an address that isn't on the internet."""
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        # An unknown host fails in the request with its own error.
        return False
    return any(not ipaddress.ip_address(str(a).split("%")[0]).is_global for a in found)


_SHA256 = re.compile(r"[0-9a-f]{64}")


def cache_path(cache_dir: Path, source: str, pin: Pin) -> Path:
    """Return where a pinned download lives in the cache.

    Raises:
        DownloadError: The source id, pin or file name would land outside the cache.
    """
    name = PurePosixPath(urlparse(pin.url).path).name or "download"
    if not _SHA256.fullmatch(pin.sha256):
        raise DownloadError(f"{source}: the lock's sha256 is not a SHA-256 digest")
    root = cache_dir / "sources"
    target = root / source / pin.sha256[:16] / name
    if name in (".", "..") or not contained(root, target):
        raise DownloadError(f"{source}: {target} is outside {root}")
    return target


def fetch(cache_dir: Path, source: str, pin: Pin, limits: Limits) -> Path:
    """Return the cached download for a pin, downloading it when missing.

    Raises:
        DownloadError: The download failed or its SHA-256 isn't the pinned one.
    """
    target = cache_path(cache_dir, source, pin)
    if target.is_file() and _sha256(target.read_bytes()) == pin.sha256:
        return target
    logger.info("downloading source", source=source, url=pin.url)
    data = download(pin.url, limits)
    digest = _sha256(data)
    if digest != pin.sha256:
        raise DownloadError(
            f"{source}: {pin.url} has SHA-256 {digest}, the lock pins {pin.sha256}"
        )
    write_atomic(target, data)
    return target


def write_atomic(target: Path, data: bytes) -> None:
    """Write `data` to `target` through a rename, so a reader never sees a partial file.

    A write that fails leaves no partial file behind.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, staging = tempfile.mkstemp(dir=target.parent, prefix=".partial-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        Path(staging).replace(target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
