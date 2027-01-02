"""``install.sh`` against a small fake package, a fake home and a fake systemd."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "install.sh"

_HOST = """\
import pathlib, sys
home = pathlib.Path.home()
app = pathlib.Path(__file__).resolve().parents[1]
with (home / "calls").open("a") as f:
    f.write(f"{' '.join(sys.argv[1:])} {(app / 'version').read_text()}\\n")
if sys.argv[1] == "uninstall" and (home / "stuck").exists():
    sys.exit(1)
if sys.argv[1] == "install" and (app / "broken").exists():
    sys.exit(1)
"""


@pytest.fixture
def home(tmp_path):
    folder = tmp_path / "home"
    ui = folder / ".steam" / "steam" / "steamui"
    ui.mkdir(parents=True)
    for i in range(25):
        (ui / f"chunk~{i:04}.js").write_text("")
    tools = tmp_path / "tools"
    tools.mkdir()
    fake = tools / "systemctl"
    fake.write_text('#!/bin/sh\necho "systemctl $*" >> "$HOME/calls"\n')
    fake.chmod(0o755)
    (folder / "saves").write_text("precious")
    return folder


@pytest.fixture
def package(tmp_path):
    """An extracted package, as the build makes it."""
    def make(version: str, *, broken: bool = False) -> Path:
        top = tmp_path / f"package-{version}" / "unifideck-app"
        app = top / "app"
        modules = app / "py_modules"
        for name in ("aiohttp", "jsonschema", "multidict", "rpds"):
            (modules / name).mkdir(parents=True)
            (modules / name / "__init__.py").write_text("")
        (modules / "multidict" / "_multidict.py").write_text("")
        (app / "bin").mkdir()
        (app / "dist-standalone").mkdir()
        (app / "bin" / "unifideck-host").write_text(_HOST)
        (app / "bin" / "unifideck-launcher").write_text("")
        (app / "dist-standalone" / "boot.js").write_text("")
        (app / "main.py").write_text("")
        (app / "version").write_text(version)
        if broken:
            (app / "broken").write_text("")
        shutil.copy(SCRIPT, top / "install.sh")
        return top
    return make


def _pack(top: Path, name: str) -> Path:
    path = top.parent / name
    with tarfile.open(path, "w:xz") as tar:
        tar.add(top, arcname="unifideck-app")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n")
    return path


def _run(home: Path, *args, script: Path = SCRIPT, stdin: str | None = None, **env):
    command = ["sh", "-s", "--", *args] if stdin is not None else ["sh", str(script), *args]
    tools = home.parent / "tools"
    return subprocess.run(
        [str(a) for a in command], input=stdin, text=True, capture_output=True,
        timeout=60, check=False, cwd=home, start_new_session=True,  # no terminal
        env={"HOME": str(home), "PATH": f"{tools}:{os.environ['PATH']}", **env},
    )


def _installed(home: Path) -> str | None:
    version = home / ".local/lib/unifideck/app/version"
    return version.read_text() if version.exists() else None


def _nothing_left(home: Path) -> bool:
    return [p.name for p in (home / ".local/lib/unifideck").iterdir()] == ["app"]


def _releases(tmp_path: Path, *releases) -> str:
    path = tmp_path / "releases.json"
    path.write_text(json.dumps(releases))
    return path.as_uri()


def _asset(path: Path, name: str | None = None, digest: str | None = None) -> dict:
    return {
        "name": name or path.name, "browser_download_url": path.as_uri(),
        "digest": digest or "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def test_installs_by_hand_from_an_extracted_package(home, package):
    result = _run(home, script=package("1.0") / "install.sh")
    assert result.returncode == 0, result.stderr
    assert _installed(home) == "1.0"
    assert (home / "calls").read_text().splitlines()[-1] == "install 1.0"
    assert _nothing_left(home)


def test_piped_from_the_web_gets_the_newest_release_with_the_app(home, package, tmp_path):
    new = _pack(package("2.0"), "unifideck.app.v2.0.tar.xz")
    old = _pack(package("1.0"), "unifideck.app.v1.0.tar.xz")
    plugin = tmp_path / "unifideck.prod.v3.0.zip"
    plugin.write_text("zip")
    url = _releases(
        tmp_path,
        {"prerelease": True, "assets": [_asset(old, "unifideck.app.v9.9.tar.xz")]},
        {"assets": [_asset(plugin)]},
        {"assets": [_asset(plugin), _asset(new)]},
        {"assets": [_asset(old)]},
    )
    result = _run(home, stdin=SCRIPT.read_text(), UNIFIDECK_RELEASES_URL=url)
    assert result.returncode == 0, result.stderr
    assert "Downloading Unifideck 2.0" in result.stdout
    assert _installed(home) == "2.0"
    assert _nothing_left(home)


def test_previews_and_chosen_versions(home, package, tmp_path):
    packed = {v: _pack(package(v), f"unifideck.app.v{v}.tar.xz") for v in ("1.0", "2.0", "3.0rc1")}
    url = _releases(
        tmp_path,
        {"prerelease": True, "assets": [_asset(packed["3.0rc1"])]},
        {"assets": [_asset(packed["2.0"])]},
        {"assets": [_asset(packed["1.0"])]},
    )
    for options, version, shown in (
        ([], "2.0", "2.0..."), (["--preview"], "3.0rc1", "3.0rc1 (preview)..."),
        (["--version", "1.0"], "1.0", "1.0..."), (["--version", "3.0rc1"], "3.0rc1", "(preview)"),
    ):
        result = _run(home, *options, stdin=SCRIPT.read_text(), UNIFIDECK_RELEASES_URL=url)
        assert result.returncode == 0, result.stderr
        assert shown in result.stdout
        assert _installed(home) == version
    result = _run(home, "--version", "9.9", stdin=SCRIPT.read_text(), UNIFIDECK_RELEASES_URL=url)
    assert "there is no Unifideck app 9.9" in result.stderr
    assert _installed(home) == "3.0rc1"


def test_tells_unifideck_how_far_it_is(home, package, tmp_path):
    status = tmp_path / "status"
    good = _run(home, script=package("1.0") / "install.sh", UNIFIDECK_STATUS=status)
    assert good.returncode == 0, good.stderr
    assert status.read_text() == "done\n\n"
    _run(home, script=package("2.0", broken=True) / "install.sh", UNIFIDECK_STATUS=status)
    assert status.read_text() == "failed\nit did not start.\n"
    url = _releases(tmp_path, {"assets": []})
    _run(home, "--version", "3.0", stdin=SCRIPT.read_text(), UNIFIDECK_RELEASES_URL=url,
         UNIFIDECK_STATUS=status)
    assert status.read_text() == "failed\nthere is no Unifideck app 3.0.\n"


def test_preview_takes_a_newer_full_release(home, package, tmp_path):
    packed = {v: _pack(package(v), f"unifideck.app.v{v}.tar.xz") for v in ("2.0", "3.0")}
    url = _releases(
        tmp_path, {"assets": [_asset(packed["3.0"])]},
        {"prerelease": True, "assets": [_asset(packed["2.0"])]},
    )
    result = _run(home, "--preview", stdin=SCRIPT.read_text(), UNIFIDECK_RELEASES_URL=url)
    assert _installed(home) == "3.0", result.stderr


def test_the_apps_own_python_comes_first(home, package):
    top = package("1.0")
    own = top / "app/python/bin/python3.14"
    own.parent.mkdir(parents=True)
    own.write_text(f'#!/bin/sh\necho own >> "$HOME/python"\nexec {sys.executable} "$@"\n')
    own.chmod(0o755)
    result = _run(home, script=top / "install.sh")
    assert result.returncode == 0, result.stderr
    assert (home / "python").read_text().split() == ["own"] * 3  # try it, try it in place, start


def test_updating_replaces_the_app_and_nothing_else(home, package):
    _run(home, script=package("1.0") / "install.sh")
    stray = home / ".local/lib/unifideck/app/removed-in-2.0"
    stray.write_text("")
    result = _run(home, script=package("2.0") / "install.sh")
    assert result.returncode == 0, result.stderr
    assert _installed(home) == "2.0"
    assert not stray.exists()
    assert (home / "saves").read_text() == "precious"
    assert _nothing_left(home)


def test_a_version_that_does_not_start_gives_the_old_one_back(home, package):
    _run(home, script=package("1.0") / "install.sh")
    result = _run(home, script=package("2.0", broken=True) / "install.sh")
    assert result.returncode == 1
    assert "The version you had is back." in result.stdout
    assert "it did not start" in result.stderr
    assert _installed(home) == "1.0"
    assert (home / "calls").read_text().splitlines()[-1] == "install 1.0", "registered again"
    assert _nothing_left(home)


def test_a_first_install_that_does_not_start_leaves_nothing(home, package):
    result = _run(home, script=package("1.0", broken=True) / "install.sh")
    assert result.returncode == 1
    assert list((home / ".local/lib/unifideck").iterdir()) == []


def test_an_install_cut_short_keeps_the_old_version_usable(home, package):
    _run(home, script=package("1.0") / "install.sh")
    lib = home / ".local/lib/unifideck"
    (lib / "app").rename(lib / "app.old")  # power lost between the two moves
    result = _run(home, script=package("2.0", broken=True) / "install.sh")
    assert result.returncode == 1
    assert _installed(home) == "1.0"


def test_a_damaged_or_foreign_package_changes_nothing(home, package, tmp_path):
    _run(home, script=package("1.0") / "install.sh")
    good = _pack(package("2.0"), "unifideck.app.v2.0.tar.xz")
    bad_sum = _releases(tmp_path, {"assets": [_asset(good, digest="sha256:" + "0" * 64)]})
    result = _run(home, stdin=SCRIPT.read_text(), UNIFIDECK_RELEASES_URL=bad_sum)
    assert result.returncode == 1
    assert "damaged" in result.stderr

    evil = tmp_path / "evil.tar.xz"
    with tarfile.open(evil, "w:xz") as tar:
        tar.add(home / "saves", arcname="unifideck-app/../../escaped")
    digest = hashlib.sha256(evil.read_bytes()).hexdigest()
    evil.with_name("evil.tar.xz.sha256").write_text(f"{digest}  evil.tar.xz\n")
    result = _run(home, "--file", evil)
    assert result.returncode == 1
    assert "not a Unifideck package" in result.stderr
    assert _installed(home) == "1.0"
    assert _nothing_left(home)


def test_no_release_with_the_app_says_so(home, tmp_path):
    url = _releases(tmp_path, {"assets": []})
    result = _run(home, stdin=SCRIPT.read_text(), UNIFIDECK_RELEASES_URL=url)
    assert result.returncode == 1
    assert "no release has the Unifideck app yet" in result.stderr


def test_refuses_what_it_cannot_run_on(home, package):
    script = package("1.0") / "install.sh"
    plugin = home / "homebrew/plugins/Unifideck"
    plugin.mkdir(parents=True)
    (plugin / "main.py").write_text("")
    assert "plugin is too old" in _run(home, script=script).stderr
    marker = plugin / "py_modules/unifideck/core/active_host.py"
    marker.parent.mkdir(parents=True)
    marker.write_text("")
    assert _run(home, script=script).returncode == 0

    ui = home / ".steam/steam/steamui"
    for chunk in ui.glob("chunk~*.js"):
        chunk.unlink()
    assert "Steam is out of date" in _run(home, script=script).stderr
    shutil.rmtree(home / ".steam")
    assert "Steam was not found" in _run(home, script=script).stderr


def test_a_download_cut_short_runs_nothing(home):
    text = SCRIPT.read_text()
    for part in (0.3, 0.6, 0.9):
        _run(home, stdin=text[: int(len(text) * part)])
    assert not (home / ".local").exists()
    assert not (home / "calls").exists()


def _last_call(home: Path) -> str:
    return (home / "calls").read_text().splitlines()[-1]


@pytest.mark.parametrize("options", [
    ["--keep-data"], ["--delete-data"],
    ["--delete-data", "--delete-games", "--delete-saves"],
])
def test_uninstall_passes_the_choice_to_the_app(home, package, options):
    _run(home, script=package("1.0") / "install.sh")
    assert _run(home, "--uninstall", *options).returncode == 0
    assert _last_call(home) == f"uninstall {' '.join(options)} 1.0"


def test_uninstall_without_a_choice_or_a_terminal_keeps_the_data(home, package):
    assert "not installed" in _run(home, "--uninstall").stdout
    _run(home, script=package("1.0") / "install.sh")
    _run(home, "--uninstall")
    assert _last_call(home) == "uninstall --keep-data 1.0"


@pytest.mark.parametrize("damage", ["stuck", "half deleted"])
def test_uninstall_works_on_a_broken_app(home, package, damage):
    _run(home, script=package("1.0") / "install.sh")
    unit = home / ".config/systemd/user/unifideck.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("")
    if damage == "stuck":
        (home / "stuck").write_text("")
    else:
        shutil.rmtree(home / ".local/lib/unifideck/app/bin")
    result = _run(home, "--uninstall", "--keep-data")
    assert result.returncode == 0, result.stderr
    assert not (home / ".local/lib/unifideck/app").exists()
    assert not unit.exists()
    assert (home / "saves").read_text() == "precious"


#: Gives the command in argv[1] a terminal and types argv[2] into it. In a
#: process of its own: pytest has threads, and forking those is not safe.
_TERMINAL = """
import os, pty, sys
pid, terminal = pty.fork()
if pid == 0:
    os.execvp("sh", ["sh", "-c", sys.argv[1]])
os.write(terminal, sys.argv[2].encode())
while True:
    try:
        chunk = os.read(terminal, 4096)
    except OSError:
        break
    if not chunk:
        break
    sys.stdout.buffer.write(chunk)
os.waitpid(pid, 0)
"""


def _in_terminal(home: Path, answers: str) -> str:
    """Run the piped script with a terminal to ask on, as ``curl | sh`` has."""
    tools = home.parent / "tools"
    return subprocess.run(
        [sys.executable, "-c", _TERMINAL, f"cat '{SCRIPT}' | sh", answers],
        capture_output=True, text=True, timeout=60, check=True, cwd=home,
        env={"HOME": str(home), "PATH": f"{tools}:{os.environ['PATH']}"},
    ).stdout


@pytest.mark.parametrize(("answers", "call"), [
    ("2\n", "uninstall --keep-data 1.0"),
    ("3\nn\ny\n", "uninstall --delete-data 1.0"),
    ("3\ny\nn\ny\n", "uninstall --delete-data --delete-games 1.0"),
    ("3\ny\ny\ny\n", "uninstall --delete-data --delete-games --delete-saves 1.0"),
    ("3\ny\ny\nn\n", "install 1.0"),
    ("4\n", "install 1.0"),
    ("\n", "install 1.0"),
])
def test_asks_what_to_do_when_the_app_is_there(home, package, answers, call):
    _run(home, script=package("1.0") / "install.sh")
    output = _in_terminal(home, answers)
    assert "Update or repair" in output
    assert _last_call(home) == call, output


def test_unknown_options_are_refused(home):
    assert "unknown option" in _run(home, "--purge").stderr


def test_waits_for_a_running_game(home, package):
    _run(home, script=package("1.0") / "install.sh")
    launcher = home / ".local/lib/unifideck/app/bin/unifideck-launcher"
    launcher.write_text("import time; time.sleep(60)")
    game = subprocess.Popen(["python3", str(launcher), "gog:1"])
    try:
        result = _run(home, script=package("2.0") / "install.sh")
    finally:
        game.kill()
        game.wait()
    assert result.returncode == 1
    assert "a game is running" in result.stderr
    assert _installed(home) == "1.0"
