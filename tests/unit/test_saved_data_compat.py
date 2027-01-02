"""Updating and going back keep the user's data.

``tests/fixtures/saved_data`` was written by the released versions themselves,
with ``tests/compat/saved_data.py``. This version has to read all of it, and
0.8.1 has to read what this version writes.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SAVED = ROOT / "tests" / "fixtures" / "saved_data"
OLDER = "Release-0.8.1"

EXPECTED = {
    "locale": "de-DE",
    "last_sync": 1790000000.5,
    "library": {
        "gog": [[
            -1294967296, "gog", "1423058311", "Bastion", True, "/games/Bastion",
            "/games/Bastion/start.sh", 1234, ["rpg"], "bastion",
        ]],
        "epic": [[
            -5, "epic", "Calico", "Calico – Ünicode", False, None, None, 0, [], None,
        ]],
    },
    "registry": -1294967296,
    "games_map": {
        "gog:1423058311": ["/games/Bastion/start.sh", "/games/Bastion", -1294967296],
        "microsoft:9NBLGGH4R315": ["xcloud", "https://www.xbox.com/play", -7],
    },
    "queues": {
        name: [["epic", "Calico", "/games", "Calico", 42.5, status, "de", 99, True]]
        for name, status in (
            ("download_queue.json", "paused"), ("download_history.json", "complete"),
        )
    },
    "size": 987654321,
    "playtime": ["Bastion", True, 1],
}


def _run(code: Path, home: Path, action: str) -> str:
    """Run the script with one version's code, away from everything else."""
    result = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "compat" / "saved_data.py"), action],
        env={
            "PATH": os.environ["PATH"], "HOME": str(home),
            "PYTHONPATH": str(code / "py_modules"), "PYTHONDONTWRITEBYTECODE": "1",
        },
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _read(code: Path, home: Path) -> dict:
    found = json.loads(_run(code, home, "read"))
    # Newer than the oldest version here, and not in its files.
    found.pop("store_sync")
    return found


@pytest.mark.parametrize("version", ["0.7.6", "0.8.0", "0.8.1"])
def test_this_version_reads_what_older_ones_saved(tmp_path, version):
    shutil.copytree(SAVED / version / "data", tmp_path / ".local/share/unifideck")
    shutil.copytree(SAVED / version / "config", tmp_path / ".config/unifideck")
    assert _read(ROOT, tmp_path) == EXPECTED


def test_an_older_version_reads_what_this_one_saves(tmp_path):
    packed = subprocess.run(
        ["git", "-C", str(ROOT), "archive", OLDER, "py_modules", "defaults"],
        capture_output=True, check=False,
    )
    assert packed.returncode == 0, (
        f"{packed.stderr.decode()}\nFetch it with: git fetch --depth=1 origin tag {OLDER}"
    )
    code, home = tmp_path / "code", tmp_path / "home"
    home.mkdir()
    with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as tar:
        tar.extractall(code, filter="data")
    _run(ROOT, home, "write")
    assert _read(code, home) == EXPECTED
