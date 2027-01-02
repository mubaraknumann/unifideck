"""The Unifideck Decky plugin gives no sign of the Unifideck app.

Until the app is released: nothing of it in the package, and no text about it
outside the panel that only shows when the app is installed.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_package_leaves_the_apps_host_out(tmp_path):
    source, dest = tmp_path / "source", tmp_path / "dest"
    for file in (
        "py_modules/unifideck/core/active_host.py", "py_modules/unifideck_host/cli.py",
        "bin/unifideck-launcher", "bin/unifideck-host", "main.py",
    ):
        (source / file).parent.mkdir(parents=True, exist_ok=True)
        (source / file).write_text("")
    script = (ROOT / "build-plugin.sh").read_text()
    stage = re.search(r"^_stage_plugin_files\(\) \{.*?^\}", script, re.M | re.S)[0]
    subprocess.run(
        ["bash", "-euc", f'{stage}\nSCRIPT_DIR="$1"; _stage_plugin_files "$2"', "-", source, dest],
        check=True,
    )
    packed = {str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()}
    assert packed == {
        "py_modules/unifideck/core/active_host.py", "bin/unifideck-launcher", "main.py",
    }


def test_the_plugins_screens_do_not_mention_it():
    allowed = ("standalone/", "platform/stepped-aside.tsx")
    found = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "src").rglob("*.ts*")
        if not str(path.relative_to(ROOT / "src")).startswith(allowed)
        and ".test." not in path.name
        and re.search(r"""t\(\s*["']standalone\.""", path.read_text())
    ]
    assert found == []
