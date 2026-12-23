"""install.sh fetches uv only as the pinned build and refuses anything else."""

import subprocess
from pathlib import Path

import pytest

INSTALL = Path(__file__).resolve().parent.parent / "install.sh"


@pytest.mark.parametrize(
    ("override", "says"),
    [
        ('fetch() { echo tampered > "$2"; }', "failed its SHA256 check"),
        ("uv_target() { echo riscv64-unknown-linux-gnu; }", "no uv build for riscv64"),
    ],
    ids=["tampered-download", "unpinned-platform"],
)
def test_install_uv_refuses(tmp_path, override, says):
    bin_dir = tmp_path / "bin"
    script = f'source "{INSTALL}"; {override}; install_uv "{bin_dir}"'
    result = subprocess.run(  # noqa: S603
        ["bash", "-c", script],  # noqa: S607
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 1
    assert says in result.stderr
    assert not (bin_dir / "uv").exists()


@pytest.mark.parametrize("page", ["docs/install.md", "src/merrow/cli.py"])
def test_install_lines_ask_for_our_python(page):
    """Without --python, uv fails on an older Python or installs an old merrow."""
    root = INSTALL.parent
    python = (root / ".python-version").read_text(encoding="utf-8").strip()
    text = (root / page).read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if "uv tool install" in line]
    assert lines
    assert [line for line in lines if f"--python {python} " not in line] == []
