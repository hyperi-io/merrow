import dataclasses
import hashlib
import http.server
import json
import threading
from pathlib import Path

import pytest
from scalo.logger import logger
from typer.testing import CliRunner

from merrow import cli, config
from merrow.cli import app
from merrow.model import Limits, Source
from merrow.sources import detect, fetch, lock
from merrow.sources.lock import Pin

LIMITS = Limits(
    member_bytes=10**6,
    deck_bytes=10**6,
    download_bytes=10**6,
    group_name_chars=40,
    download_timeout_seconds=10,
    install_timeout_seconds=10,
    detect_timeout_seconds=60,
)
# The test site is plain HTTP on the loopback, which a real download refuses.
LOCAL = dataclasses.replace(LIMITS, download_schemes=frozenset({"http", "https"}))


def publish(root: Path, name: str, data: bytes) -> str:
    (root / name).write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def test_fetch_downloads_once_then_reuses_the_cache(site, tmp_path):
    root, base = site
    digest = publish(root, "pkg_1.zip", b"one")
    pin = Pin("1", f"{base}/pkg_1.zip", digest, 3)
    first = fetch.fetch(tmp_path / "cache", "demo", pin, LOCAL)
    (root / "pkg_1.zip").unlink()
    assert fetch.fetch(tmp_path / "cache", "demo", pin, LOCAL) == first
    assert first.read_bytes() == b"one"


@pytest.mark.parametrize(
    ("body", "limits", "message"),
    [
        (b"tampered", LOCAL, "the lock pins"),
        (b"x" * 50, dataclasses.replace(LOCAL, download_bytes=10), "over 10"),
        (b"x", LIMITS, "http is not a download scheme"),
    ],
    ids=["sha-mismatch", "too-large", "plain-http"],
)
def test_fetch_refuses_a_download_that_breaks_its_pin(
    site, tmp_path, body, limits, message
):
    root, base = site
    publish(root, "pkg.zip", body)
    pin = Pin("1", f"{base}/pkg.zip", hashlib.sha256(b"original").hexdigest(), 8)
    with pytest.raises(fetch.DownloadError, match=message):
        fetch.fetch(tmp_path / "cache", "demo", pin, limits)
    assert not list((tmp_path / "cache").rglob("pkg.zip"))


def regex_source(base: str, source_id: str = "demo", url: str = "{version}") -> Source:
    check = {
        "source": "regex",
        "url": f"{base}/index.html",
        "regex": r"href=\"([^\"]*pkg_\d+\.zip)\"",
    }
    return Source(source_id, "svg", "demo", url=f"{base}/{url}", check=check)


def test_update_repins_a_moved_source_and_reports_a_broken_one(site):
    root, base = site
    publish(root, "pkg_1.zip", b"one")
    new_digest = publish(root, "pkg_2.zip", b"two!")
    (root / "index.html").write_text('<a href="pkg_2.zip">latest</a>', encoding="utf-8")
    good = regex_source(base)
    broken = regex_source(base, "needs-revision", "{revision}")
    old = {"demo": Pin("pkg_1.zip", f"{base}/pkg_1.zip", "0" * 64, 3)}

    found = detect.detect([good, broken], {}, LIMITS.detect_timeout_seconds)
    pins, changes = detect.update([good, broken], old, found, LOCAL)

    assert pins["demo"] == Pin("pkg_2.zip", f"{base}/pkg_2.zip", new_digest, 4)
    by_source = {change.source: change for change in changes}
    assert by_source["demo"].old == "pkg_1.zip"
    assert by_source["demo"].error is None
    assert "needs 'revision'" in str(by_source["needs-revision"].error)
    assert "needs-revision" not in pins


def test_update_leaves_an_unmoved_source_alone(site):
    root, base = site
    digest = publish(root, "pkg_1.zip", b"one")
    (root / "index.html").write_text('<a href="pkg_1.zip">x</a>', encoding="utf-8")
    source = regex_source(base)
    old = {"demo": Pin("pkg_1.zip", f"{base}/pkg_1.zip", digest, 3)}
    found = detect.detect([source], {}, LIMITS.detect_timeout_seconds)
    pins, changes = detect.update([source], old, found, LOCAL)
    assert pins == old
    assert changes == []


def test_a_check_that_runs_a_command_is_refused():
    source = Source(
        "demo", "svg", "demo", url="x", check={"source": "cmd", "cmd": "touch pwned"}
    )
    with pytest.raises(detect.DetectError, match="check source 'cmd'"):
        detect.detect([source], {}, LIMITS.detect_timeout_seconds)


def test_lock_round_trips_sorted(tmp_path):
    path = tmp_path / "merrow.lock.yaml"
    pins = {
        "zeta": Pin("2", "https://z/2", "b" * 64, 2),
        "alpha": Pin("1", "https://a/1", "a" * 64, 1),
    }
    lock.write(path, pins)
    assert lock.read(path) == pins
    assert path.read_text(encoding="utf-8").index("alpha") < path.read_text(
        encoding="utf-8"
    ).index("zeta")


def test_source_update_cli_pins_sources_a_reference_repo_adds(
    site, tmp_path, monkeypatch
):
    root, base = site
    digest = publish(root, "pkg_7.zip", b"seven")
    (root / "index.html").write_text('<a href="pkg_7.zip">x</a>', encoding="utf-8")
    repo = tmp_path / "acme-diagrams"
    repo.mkdir()
    check = {
        "source": "regex",
        "url": f"{base}/index.html",
        "regex": r"href=\"([^\"]*pkg_\d+\.zip)\"",
    }
    layer = {
        "limits": {"download_schemes": ["http", "https"]},
        "sources": {
            "acme-icons": {
                "format": "svg",
                "prefix": "acme",
                "check": check,
                "url": f"{base}/{{version}}",
                "names": [],
            }
        },
    }
    (repo / "merrow.yaml").write_text(json.dumps(layer), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MERROW_REFERENCES", json.dumps([str(repo)]))
    lock_path = tmp_path / "acme.lock.yaml"

    sources = {
        s.id: s for s in config.sources(config.load()).values() if s.id == "acme-icons"
    }
    result = CliRunner().invoke(app, ["source", "update", "--lock", str(lock_path)])

    assert sources["acme-icons"].options["files"] == r"\.svg$"
    assert lock.read(lock_path)["acme-icons"].sha256 == digest
    assert '"source": "acme-icons"' in result.output

    # A reference repo carries its pins in its own data file, under `lock`.
    locked = {
        name: dataclasses.asdict(pin) for name, pin in lock.read(lock_path).items()
    }
    layer["lock"] = locked
    (repo / "merrow.yaml").write_text(json.dumps(layer), encoding="utf-8")
    monkeypatch.setenv("MERROW_CACHE_DIR", str(tmp_path / "cache"))
    listed = CliRunner().invoke(app, ["source", "list"])
    rows = {row["id"]: row for row in map(json.loads, listed.output.splitlines())}
    assert rows["acme-icons"]["locked"] == "pkg_7.zip"
    fetched = CliRunner().invoke(app, ["source", "fetch", "acme-icons"])
    assert fetched.exit_code == 0, fetched.output
    report = json.loads(fetched.output.splitlines()[0])
    assert Path(report["path"]).read_bytes() == b"seven"
    unlocked = CliRunner().invoke(app, ["source", "fetch", "nope"])
    assert unlocked.exit_code == 2
    assert "has no lock entry" in unlocked.output


def test_a_content_check_repins_only_when_the_bytes_change(site):
    root, base = site
    publish(root, "fixed.zip", b"first")
    source = Source(
        "stable", "svg", "s", url=f"{base}/fixed.zip", check={"source": "content"}
    )
    assert detect.detect([source], {}, LIMITS.detect_timeout_seconds) == {}

    pins, changes = detect.update([source], {}, {}, LOCAL)
    first = pins["stable"]
    assert first.version == first.sha256[:12]
    assert [c.source for c in changes] == ["stable"]

    same, unchanged = detect.update([source], pins, {}, LOCAL)
    assert same == pins
    assert unchanged == []

    digest = publish(root, "fixed.zip", b"second release")
    moved, _ = detect.update([source], pins, {}, LOCAL)
    assert moved["stable"].sha256 == digest
    assert moved["stable"].url == first.url


@pytest.mark.parametrize(
    ("source", "url", "sha256"),
    [
        ("../escape", "https://x/pkg.zip", "a" * 64),
        ("demo", "https://x/a/..", "a" * 64),
        ("demo", "https://x/pkg.zip", "../../../../etc"),
    ],
    ids=["source_id", "file_name", "digest"],
)
def test_a_cache_path_outside_the_cache_is_refused(tmp_path, source, url, sha256):
    with pytest.raises(fetch.DownloadError):
        fetch.cache_path(tmp_path, source, Pin("1", url, sha256, 1))


def test_a_failed_write_leaves_no_partial_file(tmp_path):
    taken = tmp_path / "out"
    (taken / "inside").mkdir(parents=True)
    with pytest.raises(OSError):
        fetch.write_atomic(taken, b"data")
    assert [p.name for p in tmp_path.iterdir()] == ["out"]


@pytest.mark.parametrize(
    ("replies", "ends"),
    [
        ([(503, {}), (429, {"Retry-After": "0"}), (200, {})], b"body"),
        ([(503, {})] * 4, "HTTP 503"),
        ([(404, {})], "HTTP 404"),
        ([(302, {"Location": "ftp://x/y"})], "ftp is not a download scheme"),
        ([(200, {"Content-Length": "many"})] * 4, "Content-Length"),
    ],
    ids=["busy-then-served", "always-busy", "missing", "redirect", "bad-length"],
)
def test_a_download_retries_a_busy_server_alone(replies, ends):
    left = list(replies)

    class Scripted(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            status, headers = left.pop(0)
            self.send_response(status)
            for name, value in ({"Content-Length": "4"} | headers).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(b"body")

        def log_message(self, format, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Scripted)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/x"
    try:
        if isinstance(ends, bytes):
            assert fetch.download(url, LOCAL) == ends
        else:
            with pytest.raises(fetch.DownloadError, match=ends):
                fetch.download(url, LOCAL)
    finally:
        server.shutdown()
    assert left == [], "every reply was asked for, and none after the last"


def test_a_malformed_url_is_a_download_error():
    with pytest.raises(fetch.DownloadError, match="Invalid port"):
        fetch.download("https://example.com:bad/x", LOCAL)


def test_a_download_from_the_cli_logs_nothing_of_its_client(site, monkeypatch):
    root, base = site
    publish(root, "pkg.zip", b"one")
    lines = []
    sink = logger.add(lines.append, level="DEBUG")
    logger.enable("scalo.http")
    try:
        fetch.download(f"{base}/pkg.zip", LOCAL)
        assert lines, "the client logs at DEBUG"
        lines.clear()
        monkeypatch.setattr(
            cli, "app", lambda: fetch.download(f"{base}/pkg.zip", LOCAL)
        )
        cli.run()
        assert lines == []
    finally:
        logger.remove(sink)


def test_a_fixed_url_repins_when_its_detected_version_moves(site):
    root, base = site
    old_digest = publish(root, "fixed.zip", b"first")
    source = Source(
        "oci", "svg", "o", url=f"{base}/fixed.zip", check={"source": "httpheader"}
    )
    old = {"oci": Pin("v1", f"{base}/fixed.zip", old_digest, 5)}
    same, unchanged = detect.update([source], old, {"oci": {"version": "v1"}}, LOCAL)
    assert (same, unchanged) == (old, [])
    digest = publish(root, "fixed.zip", b"second")
    moved, changes = detect.update([source], old, {"oci": {"version": "v2"}}, LOCAL)
    assert moved["oci"] == Pin("v2", f"{base}/fixed.zip", digest, 6)
    assert [(c.old, c.new) for c in changes] == [("v1", "v2")]
