"""Uninstalling the Unifideck app (``unifideck_host/removal``)."""
from __future__ import annotations

import asyncio
import contextlib
import json

import pytest
from unifideck_host import cdp, cli, decky, handover, paths, removal, service

from unifideck.core import active_host
from unifideck.core.cleanup_scope import CleanupScope


@pytest.fixture
def app(monkeypatch, tmp_path):
    """An installed app with data, and no Steam running."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    for name, path in {
        "INSTALLED_APP": home / ".local/lib/unifideck/app",
        "APP": home / ".local/lib/unifideck/app",
        "RUNTIME": home / ".local/share/unifideck/standalone",
        "LOGS": home / ".local/state/unifideck/logs",
        "UNIT": home / ".config/systemd/user/unifideck.service",
        "PLUGIN": home / "homebrew/plugins/Unifideck",
    }.items():
        monkeypatch.setattr(paths, name, path)
    data = home / ".local/share/unifideck"
    for file in (
        paths.INSTALLED_APP / "main.py", paths.RUNTIME / "cache/a.json",
        paths.RUNTIME / "handover.json",
        paths.LOGS / "unifideck.log", paths.UNIT, data / "library_cache.json",
        data / "prefixes/game/save.dat", data / "games.map",
        data / "ea/install_dates.json", home / ".config/unifideck/config.json",
        home / "Games/Some Game/game.exe",
    ):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    active_host.choose_host(active_host.STANDALONE)
    monkeypatch.setattr(service, "systemctl", lambda *_a: 0)

    async def no_steam(*, step_aside):
        return False
    monkeypatch.setattr(decky, "reload_plugin", no_steam)

    @contextlib.asynccontextmanager
    async def connect():
        raise ConnectionError("Steam is not running")
        yield
    monkeypatch.setattr(cdp, "connect", connect)
    return home


def _left(home) -> set[str]:
    return {str(p.relative_to(home)) for p in home.rglob("*") if p.is_file()}


DATA = ".local/share/unifideck/"


def test_keeping_the_data_removes_the_app_and_nothing_else(app, capsys):
    before = _left(app)
    assert cli.main(["uninstall"]) == 0
    gone = before - _left(app)
    assert gone == {
        ".local/lib/unifideck/app/main.py", DATA + "standalone/handover.json",
        ".config/systemd/user/unifideck.service",
    }
    assert active_host.chosen_host() == active_host.PLUGIN
    assert "Your data and shortcuts are kept" in capsys.readouterr().out


@pytest.mark.parametrize(("options", "kept"), [
    ([], {
        DATA + "prefixes/game/save.dat", DATA + "games.map", DATA + "ea/install_dates.json",
        ".config/unifideck/config.json", "Games/Some Game/game.exe",
    }),
    (["--delete-games"], {
        DATA + "prefixes/game/save.dat", DATA + "ea/install_dates.json", "Games/Some Game/game.exe",
    }),
    (["--delete-games", "--delete-saves"], {
        # EA counts a device that lost this file as a new one.
        DATA + "ea/install_dates.json", "Games/Some Game/game.exe",
    }),
])
def test_deleting_leaves_only_what_was_chosen(app, options, kept):
    """The game folder is the cleanup's own job, which ``--cleaned`` says is done."""
    assert cli.main(["uninstall", "--delete-data", "--cleaned", *options]) == 0
    assert _left(app) == kept


def test_a_game_cannot_lose_its_saves_alone(app, monkeypatch):
    scopes = []

    async def remove(scope):
        scopes.append(scope)
    monkeypatch.setattr(removal, "remove_app", remove)
    cli.main(["uninstall", "--delete-data", "--cleaned", "--delete-saves"])
    assert scopes == [CleanupScope(delete_games=False, delete_saves=False)]


@pytest.mark.parametrize("steam_answers", [True, False])
def test_shortcuts_go_back_to_the_plugin_if_they_can(app, monkeypatch, capsys, steam_answers):
    paths.PLUGIN.mkdir(parents=True)
    (paths.PLUGIN / "main.py").write_text("")

    async def back():
        if not steam_answers:
            raise handover.HandoverError("nobody is signed in to Steam")
        return 7
    monkeypatch.setattr(removal, "hand_shortcuts_back", back)
    assert cli.main(["uninstall", "--keep-data"]) == 0
    assert not paths.INSTALLED_APP.exists()
    said = capsys.readouterr().out
    assert ("7 shortcuts" if steam_answers else "A library sync") in said


def test_a_linked_app_folder_is_unlinked_not_emptied(app, tmp_path):
    real = tmp_path / "checkout"
    paths.INSTALLED_APP.rename(real)
    paths.INSTALLED_APP.symlink_to(real)
    assert cli.main(["uninstall", "--keep-data"]) == 0
    assert (real / "main.py").exists()
    assert not paths.INSTALLED_APP.is_symlink()


def test_cleans_up_through_the_ui_when_it_is_there(monkeypatch):
    seen = []

    class Steam:
        async def evaluate(self, code, limit):
            seen.append(code)
            return json.dumps({"deleted_games": 3, "failed_folders": ["/games/x"]})

    @contextlib.asynccontextmanager
    async def connect():
        yield Steam()
    monkeypatch.setattr(cdp, "connect", connect)
    left = asyncio.run(removal.clean_up(CleanupScope(True, False)))
    assert left == ["/games/x"]
    assert '{"deleteGames": true, "deleteSaves": false}' in seen[0]


@pytest.mark.parametrize("works", [True, False])
def test_cleans_up_alone_without_steam(app, monkeypatch, works):
    calls = []

    class Plugin:
        async def _main(self):
            calls.append("main")

        async def perform_full_cleanup(self, games, saves):
            calls.append((games, saves))
            return {"success": works, "error": "no", "data": {"deleted_games": 1}}

        async def _unload(self):
            calls.append("unload")
    monkeypatch.setattr(service, "load_plugin", Plugin)
    monkeypatch.setattr(service, "prepare_environment", lambda: None)
    if works:
        assert asyncio.run(removal.clean_up(CleanupScope(True, True))) == []
    else:
        with pytest.raises(RuntimeError, match="no"):
            asyncio.run(removal.clean_up(CleanupScope(True, True)))
    assert calls == ["main", (True, True), "unload"]


def test_the_settings_button_starts_the_same_uninstall():
    assert removal.start_from_service(None)[-2:] == ["uninstall", "--keep-data"]
    assert removal.start_from_service(CleanupScope(True, True))[-5:] == [
        "uninstall", "--delete-data", "--cleaned", "--delete-games", "--delete-saves"]
    assert removal.start_from_service(None)[0] == "systemd-run"
