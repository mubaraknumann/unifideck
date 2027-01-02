"""Installing the Unifideck app from inside Unifideck, and its updates."""
from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from unifideck.core import active_host, app_installer
from unifideck.rpc.mixins import host as host_rpc
from unifideck.rpc.mixins.host import HostRPCMixin
from unifideck.services.updater.service import UpdaterService


@pytest.fixture
def units(monkeypatch):
    """A fake systemd: what was started, and whether the unit still runs."""
    state = SimpleNamespace(started=[], alive=True, accepts=True)

    async def user_command(*command):
        if command[0] == "systemd-run":
            state.started.append(list(command))
            return 0 if state.accepts else 1
        return 0 if state.alive else 3

    monkeypatch.setattr(app_installer, "user_command", user_command)
    return state


def _say(*lines: str) -> None:
    app_installer.status_file().write_text("\n".join(lines) + "\n")


async def test_runs_the_script_in_its_own_unit_once(units):
    command = app_installer.install_command(Path("/app/install.sh"), "0.8.3")
    assert await app_installer.start(command)
    assert units.started[0][-4:] == ["sh", "/app/install.sh", "--version", "0.8.3"]
    assert f"--setenv=UNIFIDECK_STATUS={app_installer.status_file()}" in units.started[0]
    assert not await app_installer.start(command), "one is running"
    assert len(units.started) == 1
    for bad in ("", "1.0; rm x", "../1", "--file"):
        with pytest.raises(ValueError, match=".*"):
            app_installer.install_command(Path("/app/install.sh"), bad)


async def test_reports_progress_and_the_reason_of_a_failure(units):
    assert (await app_installer.status())["state"] == "none"
    await app_installer.start(["true"])
    _say("downloading", "")
    work = active_host.standalone_dir().parent / ".install.abc"
    work.mkdir(parents=True)
    (work / "package.tar.xz").write_bytes(b"x" * 25)
    assert await app_installer.status(100) == {"state": "downloading", "reason": "", "percent": 25, "switch": False}
    _say("failed", "the download failed. Try again.")
    found = await app_installer.status(100)
    assert (found["state"], found["reason"]) == ("failed", "the download failed. Try again.")
    await app_installer.forget()
    assert (await app_installer.status())["state"] == "none"


async def test_a_script_that_was_killed_counts_as_failed(units):
    await app_installer.start(["true"])
    _say("installing", "")
    units.alive = False
    assert (await app_installer.status())["state"] == "failed"
    units.accepts = False
    assert not await app_installer.start(["true"])
    assert (await app_installer.status())["state"] == "failed"


def test_an_installed_app_only_starts_and_says_how_it_went(tmp_path):
    status = tmp_path / "status"
    command = app_installer.start_command()
    assert command[4] == "/usr/bin/python3", "Decky's own program is not a Python"
    for program, word in (("true", "done"), ("false", "failed")):
        subprocess.run(
            [*command[:4], program], env={"UNIFIDECK_STATUS": str(status), "PATH": "/usr/bin:/bin"},
            check=False,
        )
        assert status.read_text() == f"{word}\n"


# ── the plugin's switch ──────────────────────────────────────────
def _plugin(release=None, download=None):
    plugin = HostRPCMixin()

    async def latest_app_release():
        return release

    plugin._updater_service = SimpleNamespace(latest_app_release=latest_app_release)
    plugin.services = SimpleNamespace(
        download=SimpleNamespace(get_queue=lambda: {"current": download}),
    )
    return plugin


async def test_offers_the_app_only_when_it_can_install_it(monkeypatch, tmp_path, units):
    script = tmp_path / "install.sh"
    monkeypatch.setattr(host_rpc, "_install_script", lambda: script)
    release = SimpleNamespace(version="0.8.3", size_bytes=7)
    assert await _plugin(release).get_app_offer() is None, "no script came with the plugin"
    script.write_text("")
    assert await _plugin(None).get_app_offer() is None, "no release has the app"
    assert await _plugin(release).get_app_offer() == {
        "installed": False, "version": "0.8.3", "size": 7,
    }
    app = active_host.standalone_dir()
    app.mkdir(parents=True)
    (app / "main.py").write_text("")
    assert (await _plugin(None).get_app_offer())["installed"]


async def test_switching_waits_for_downloads_and_starts_an_installed_app(units):
    busy = await _plugin(download={"id": "gog:1"}).switch_to_app("0.8.3")
    assert busy == {"started": False, "reason": "downloading"}
    assert units.started == []
    assert (await _plugin().switch_to_app(None))["started"]
    assert units.started[0][-1] == "start"
    assert (await app_installer.status())["switch"], "the app has no update to report"
    await app_installer.forget()
    assert not (await app_installer.status())["switch"]


# ── which releases each product sees ─────────────────────────────
def _release(tag, *names, prerelease=False, digest="sha256:" + "a" * 64):
    return {
        "tag_name": tag, "name": tag, "prerelease": prerelease, "body": "", "published_at": "",
        "assets": [
            {"name": n, "browser_download_url": f"https://x/{n}", "size": 5, "digest": digest}
            for n in names
        ],
    }


_DATA = [
    _release("Preview-1", "unifideck.app.v0.9.0.dev.gabc.tar.xz", prerelease=True),
    _release("Release-0.8.3", "unifideck.prod.v0.8.3.zip", "unifideck.app.v0.8.3.tar.xz"),
    _release("Release-0.8.2", "unifideck.prod.v0.8.2.zip"),
    _release("Release-0.8.4", "unifideck.app.v0.8.4.tar.xz", digest=None),
]


class _Reply:
    status = 200

    async def json(self):
        return _DATA

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    def get(self, *_args, **_kwargs):
        return self


@pytest.mark.parametrize(("host", "versions"), [
    ("decky", ["0.8.3", "0.8.2"]), ("standalone", ["0.8.3", "0.9.0.dev.gabc"]),
])
async def test_each_product_sees_what_it_can_install(monkeypatch, tmp_path, host, versions):
    monkeypatch.setenv("UNIFIDECK_HOST", host)
    monkeypatch.setattr("unifideck.services.updater.service.aiohttp.ClientSession", _Reply)
    (tmp_path / "package.json").write_text('{"version": "0.8.2"}')
    updater = UpdaterService(None, str(tmp_path / "package.json"))
    assert [r.version for r in await updater.fetch_releases()] == versions
    found = await updater.check_for_update()
    assert found["available"]
    assert found["latest"]["version"] == "0.8.3"
    assert (await updater.latest_app_release()).version == "0.8.3"
