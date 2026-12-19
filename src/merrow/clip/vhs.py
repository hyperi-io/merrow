"""The VHS release a terminal clip records with: pinned in the config, fetched once, checked by SHA-256."""

import hashlib
import io
import platform
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Any

from merrow import config, proc
from merrow.clip.model import ClipError

_MACHINES = {
    "x86_64": "x86_64",
    "amd64": "x86_64",
    "arm64": "arm64",
    "aarch64": "arm64",
}


def platform_key() -> str:
    """Return the config's name for this host's release asset, such as `linux-x86_64`."""
    system = "windows" if sys.platform == "win32" else sys.platform.rstrip("0123456789")
    machine = platform.machine().lower()
    return f"{system}-{_MACHINES.get(machine, machine)}"


def _member(data: bytes, url: str, exe: str) -> bytes:
    """Return the `exe` file inside a release archive.

    Raises:
        ClipError: The archive has no such file.
    """
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if Path(name).name == exe:
                    return archive.read(name)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for found in archive:
                if found.isfile() and Path(found.name).name == exe:
                    handle = archive.extractfile(found)
                    if handle is not None:
                        return handle.read()
    raise ClipError(f"{url} has no {exe}")


def ttyd_path() -> str:
    """Return the ttyd on PATH, which VHS records a terminal through by that name.

    Raises:
        ClipError: It isn't installed.
    """
    found = shutil.which("ttyd")
    if not found:
        raise ClipError(
            "ttyd isn't installed: VHS records terminal clips through the host's ttyd"
        )
    return found


def ensure(settings: Any) -> Path:
    """Return the cached VHS binary, downloading the pinned release when missing.

    Raises:
        ClipError: The release has no asset for this host, or the download isn't
            the pinned SHA-256.
        DownloadError: The download failed.
    """
    pin = settings.get("clip")["vhs"]
    key = platform_key()
    asset = (pin["assets"] or {}).get(key)
    if not asset:
        raise ClipError(f"vhs {pin['version']} has no pinned release for {key}")
    exe = "vhs.exe" if key.startswith("windows") else "vhs"
    target = config.cache_dir(settings) / "vhs" / f"{pin['version']}-{key}" / exe
    # The archive is pinned, so the binary's own digest is kept beside it at extract time.
    digest = target.with_name(exe + ".sha256")
    if target.is_file() and digest.is_file():
        if hashlib.sha256(target.read_bytes()).hexdigest() == digest.read_text(
            encoding="utf-8"
        ):
            return target
    from merrow.sources.fetch import download, write_atomic

    data = download(asset["url"], config.limits(settings))
    actual = hashlib.sha256(data).hexdigest()
    if actual != asset["sha256"]:
        raise ClipError(
            f"{asset['url']} has SHA-256 {actual}, the config pins {asset['sha256']}"
        )
    binary = _member(data, asset["url"], exe)
    write_atomic(target, binary)
    target.chmod(0o755)
    write_atomic(digest, hashlib.sha256(binary).hexdigest().encode("utf-8"))
    return target


def record(binary: Path, tape: Path, cwd: Path, settings: Any) -> None:
    """Run `tape` in `cwd`, so its commands see the files beside the clip file.

    Raises:
        ClipError: VHS failed or timed out.
    """
    seconds = float(settings.get("clip")["timeouts"]["vhs_seconds"])
    result = proc.run([str(binary), str(tape)], cwd=cwd, timeout=seconds)
    if result.returncode != 0:
        raise ClipError(f"vhs {tape.name}: {proc.tail(result)}")
