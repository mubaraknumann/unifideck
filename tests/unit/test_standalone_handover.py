"""Moving the shortcuts to the Unifideck app and deleting the plugin."""
from __future__ import annotations

import asyncio
import json
import re

import pytest
import vdf
from unifideck_host import cli, handover, paths
from unifideck_host.handover import Handover, HandoverError

ACCOUNT = "225630054"
STEAM_ID = str(76561197960265728 + int(ACCOUNT))


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(vdf.binary_dumps({"shortcuts": {str(i): r for i, r in enumerate(rows)}}))


@pytest.fixture
def device(tmp_path, monkeypatch):
    """A device with the plugin installed, and a Steam that saves its file."""
    plugin, app, root = tmp_path / "plugin", tmp_path / "app", tmp_path / "steam"
    for folder in (plugin, app):
        (folder / "bin").mkdir(parents=True)
        (folder / "main.py").write_text("")
        launcher = folder / "bin" / "unifideck-launcher"
        launcher.write_text("#!/bin/sh\n")
        launcher.chmod(0o755)
    monkeypatch.setattr(paths, "PLUGIN", plugin)
    monkeypatch.setattr(paths, "INSTALLED_APP", app)
    monkeypatch.setattr(paths, "RUNTIME", tmp_path / "runtime")
    monkeypatch.setattr(handover, "find_steam_root", lambda: root)
    monkeypatch.setattr(handover, "WRITE_WAIT_SECONDS", 1)
    monkeypatch.setattr(handover, "RETRY_SECONDS", 0)
    monkeypatch.setattr(handover, "UI_WAIT_SECONDS", 0)

    class Device:
        file = root / "userdata" / ACCOUNT / "config" / "shortcuts.vdf"
        games = 0
        #: IDs Steam has not loaded: it ignores changes to them.
        unknown: set[int] = set()
        loses_a_row = False
        decky = True
        asked = 0
        ui_loads_in = 0

        def rows(self, file=None):
            return list(vdf.binary_loads((file or self.file).read_bytes())["shortcuts"].values())

        async def evaluate(self, code, limit=0):
            if "strSteamID" in code:
                return STEAM_ID
            if "RunningApps" in code:
                return self.games
            if "askAboutPlugin" in code:
                if self.ui_loads_in:
                    self.ui_loads_in -= 1
                    return False
                self.asked += 1
                return True
            if "uninstall_plugin" in code:
                if self.decky:
                    import shutil
                    shutil.rmtree(plugin)
                return self.decky
            moves = json.loads(re.search(r"of (\[.*\])\)\{", code)[1])
            rows = self.rows()
            for app_id, exe, start in moves:
                for row in rows:
                    if row["appid"] == app_id and app_id not in self.unknown:
                        row["Exe"], row["StartDir"] = exe, start
            _write(self.file, rows[1:] if self.loses_a_row else rows)
            return None

    d = Device()
    old = f'"{plugin}/bin/unifideck-launcher"'
    _write(d.file, [
        {"appid": 11, "AppName": "A", "Exe": old, "StartDir": '""', "LaunchOptions": "gog:1"},
        {"appid": 12, "AppName": "B", "Exe": old, "StartDir": '"/games/b"', "LaunchOptions": "epic:2"},
        {"appid": 13, "AppName": "Sign in", "Exe": old, "StartDir": f'"{plugin}/bin"', "LaunchOptions": "x"},
        {"appid": 14, "AppName": "Mine", "Exe": '"/usr/bin/foo"', "StartDir": '"/home"', "LaunchOptions": ""},
    ])
    return d


def _run(device, *, busy=lambda: False):
    restarts = []

    async def restart():
        restarts.append(1)
    asyncio.run(asyncio.wait_for(Handover(lambda: device, busy, restart).run(), 20))
    return len(restarts)


def test_moves_everything_restarts_then_asks_once(device):
    before = device.rows()
    assert paths.shortcut_launcher() == handover.plugin_launcher()
    assert _run(device) == 1
    after = device.rows()
    new = f'"{handover.own_launcher()}"'
    assert [r["Exe"] for r in after] == [new, new, new, '"/usr/bin/foo"']
    assert after[1]["StartDir"] == '"/games/b"'
    assert after[2]["StartDir"] == f'"{handover.own_launcher().parent}"'
    for a, b in zip(before, after, strict=True):
        assert {k: a[k] for k in ("appid", "AppName", "LaunchOptions")} == {
            k: b[k] for k in ("appid", "AppName", "LaunchOptions")}
    assert device.asked == 0
    assert handover.read_state()["launcher_moved"] is True
    assert paths.shortcut_launcher() != handover.plugin_launcher()

    assert _run(device) == 0
    assert _run(device) == 0
    assert device.asked == 1


@pytest.mark.parametrize("trouble", ["unknown", "loses_a_row"])
def test_a_failed_move_goes_back_and_never_asks(device, trouble):
    setattr(device, trouble, {12} if trouble == "unknown" else True)
    assert _run(device) == 0
    assert device.asked == 0
    assert "launcher_moved" not in handover.read_state()
    assert not handover.can_delete_plugin()
    if trouble == "unknown":
        assert all(str(paths.PLUGIN) in r["Exe"] for r in device.rows()[:3])


def test_waits_for_a_running_game_and_a_download(device, monkeypatch):
    waits = []
    real = asyncio.sleep

    async def sleep(seconds):
        if seconds != 0.5:  # not the wait for Steam's file
            waits.append(device.rows()[0]["Exe"])
        await real(0)
    monkeypatch.setattr(handover.asyncio, "sleep", sleep)

    def downloading():
        # First a download, then a game, then nothing.
        device.games = 1 if len(waits) == 1 else 0
        return not waits
    _run(device, busy=downloading)
    assert len(waits) == 2
    assert all(str(paths.PLUGIN) in exe for exe in waits)
    assert handover.read_state()["launcher_moved"] is True


def test_asks_again_until_the_ui_has_shown_it(device):
    _run(device)
    device.ui_loads_in = 3
    _run(device)
    assert device.ui_loads_in == 0
    assert device.asked == 1
    assert handover.read_state()["asked"] is True


def test_a_lost_shortcut_stops_it_for_good(device, caplog):
    device.loses_a_row = True
    _run(device)
    assert "The list from before is" in caplog.text
    device.loses_a_row = False
    assert _run(device) == 0
    assert _run(device) == 0
    assert device.asked == 0
    assert "launcher_moved" not in handover.read_state()
    assert not handover.can_delete_plugin()


def test_other_accounts_shortcuts_keep_the_plugin(device):
    _run(device)
    assert handover.can_delete_plugin()
    other = device.file.parents[2] / "999" / "config" / "shortcuts.vdf"
    _write(other, [{
        "appid": 5, "AppName": "C", "Exe": f'"{handover.plugin_launcher()}"',
        "StartDir": '""', "LaunchOptions": "gog:9"}])
    assert not handover.can_delete_plugin()
    assert asyncio.run(handover.delete_plugin(device)) is False
    assert paths.PLUGIN.exists()


def test_deletes_only_after_the_move(device):
    assert asyncio.run(handover.delete_plugin(device)) is False
    assert paths.PLUGIN.exists()
    _run(device)
    assert asyncio.run(handover.delete_plugin(device)) is True
    assert not paths.PLUGIN.exists()
    assert len(device.rows()) == 4


def test_says_so_when_decky_does_not_delete(device):
    _run(device)
    device.decky = False
    assert asyncio.run(handover.delete_plugin(device)) is False
    assert paths.PLUGIN.exists()


def test_unreadable_file_is_never_taken_for_an_empty_one(device):
    device.file.write_bytes(device.file.read_bytes()[:-20])
    with pytest.raises(HandoverError):
        handover.launcher_rows(device.file)
    assert _run(device) == 0


def test_removing_the_standalone_moves_the_shortcuts_back(device, monkeypatch, capsys):
    _run(device)

    async def back():
        return await handover.move_shortcuts(
            device, handover.own_launcher(), handover.plugin_launcher())
    monkeypatch.setattr(cli, "_move_back", back)
    assert cli._free_shortcuts() is True
    assert handover.uses_folder(paths.INSTALLED_APP) == 0
    assert handover.uses_folder(paths.PLUGIN) == 3


def test_the_standalone_stays_when_it_is_all_the_games_have(device, capsys):
    _run(device)
    asyncio.run(handover.delete_plugin(device))
    assert cli._free_shortcuts() is False
    assert "Install the Unifideck Decky plugin first" in capsys.readouterr().out
    assert cli.switch_to_plugin() == 5
