"""What each choice in the cleanup dialog deletes and keeps, end to end."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from unifideck.core import stale_installs
from unifideck.core.cache_manager import CacheManager
from unifideck.core.cleanup_scope import CleanupScope
from unifideck.core.signed_out_stores import signed_out_stores
from unifideck.launcher.proton.infrastructure import ge_installer, ge_prune, selector
from unifideck.rpc.mixins.sync import SyncRPCMixin
from unifideck.services.download.service import DownloadService
from unifideck.services.shortcut.games_map import GameMapEntry
from unifideck.services.shortcut.persistence import read_vdf, write_games_map, write_vdf
from unifideck.services.shortcut.service import ShortcutService
from unifideck.services.size_cache import get_size_cache
from unifideck.stores.gamevault import markers
from unifideck.stores.gamevault.install import GameVaultInstaller
from unifideck.utils import vdf_compat

_LAUNCHER = "/plugins/Unifideck/bin/unifideck-launcher"

KEEP = CleanupScope()
GAMES = CleanupScope(delete_games=True)
ALL = CleanupScope(delete_games=True, delete_saves=True)
_every = pytest.mark.parametrize("scope", [KEEP, GAMES, ALL], ids=["keep", "games", "all"])


def _touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _marked(folder: Path, store: str, game_id: str) -> Path:
    _touch(folder / ".unifideck_manifest.json", json.dumps({"store": store, "store_id": game_id}))
    return folder


def _butler(data: Path, *, signed_in: bool = False) -> None:
    (data / "butler").mkdir(parents=True)
    conn = sqlite3.connect(data / "butler/butler.db")
    conn.execute("CREATE TABLE profiles (id INTEGER, api_key TEXT)")
    if signed_in:
        conn.execute("INSERT INTO profiles VALUES (1, 'secret-key')")
    conn.commit()
    conn.close()


@pytest.fixture
async def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    home = tmp_path / "home"
    data = home / ".local/share/unifideck"
    games = home / "Games"
    data.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr("unifideck.utils.paths.DEFAULT_GAMES_ROOT", str(games))
    monkeypatch.setattr("unifideck.utils.paths._scan_external_mounts", list)
    monkeypatch.setattr(vdf_compat, "resolve_live_steam_root", lambda: None)
    monkeypatch.setattr(ge_installer, "COMPAT_TOOLS_DIR", home / "compat")
    monkeypatch.setattr(selector, "_read_steam_config_vdf", str)

    _touch(games / "Epic Game/game.exe")
    ea = _marked(games / "EA/me2", "ea", "me2")
    _touch(data / "ea/installed/me2.json", json.dumps({
        "game_id": "me2", "offer_id": "o", "content_id": "c", "build_id": "b",
        "version": "1", "install_path": str(ea), "exe": str(ea / "me2.exe"),
    }))
    _touch(data / "ea/install_dates.json")
    _touch(data / "ea/maxima/fingerprints.json")
    _touch(data / "ea/maxima/auth.toml", "token")
    _touch(games / "Vault Game/run.exe")
    markers.save_install_info(
        "gv1", title="V", install_path=str(games / "Vault Game"), exe_path="",
    )
    _marked(games / "Lost Game", "itch", "lost")
    _touch(games / "My Own Game/keep.exe")
    vault = games / "Archives"
    _touch(vault / "V.zip")
    _touch(data / "gamevault_config.json", json.dumps({"vault_dir": str(vault), "password": "p"}))
    _butler(data)
    for name in ("dev_license", "device-tokens", "user-session"):
        _touch(data / "xbox_pc/credentials" / name)
    _touch(data / "xbox_pc/license-cache/a.json")
    _touch(data / "prefixes/me2/save.dat")
    _touch(data / "prefixes/battlenet/w3/save.dat")
    _touch(data / "save_backups/ea/s")
    _touch(data / "edge-webgames/Default/x")
    _touch(data / "edge-auth/Default/Cookies")
    _touch(data / "playtime.db")
    _touch(data / "library_cache.json", "{}")
    _touch(home / ".cache/unifideck/old.exe")
    _touch(home / ".config/nile/user.json.corrupt-1", "token")
    _touch(home / ".config/unifideck/gogdl/gog_credentials.json", "token")
    _touch(home / ".config/unifideck/gogdl/gog-support/1/x")

    vdf = home / "config/shortcuts.vdf"
    vdf.parent.mkdir()
    row = {"AppName": "x", "tags": {}}
    await write_vdf(str(vdf), {"shortcuts": {
        "0": {**row, "appid": -100, "Exe": f'"{_LAUNCHER}"', "LaunchOptions": "epic:e1"},
        "1": {**row, "appid": -101, "Exe": f'"{_LAUNCHER}"', "LaunchOptions": "ubisoft:upc-auth"},
        # NonSteamLaunchers' own shortcut, with a store token of ours.
        "2": {**row, "appid": -102, "Exe": '"/nsl/bnet.sh"', "LaunchOptions": "battlenet:s1"},
    }}, str(data))
    await write_games_map(str(data / "games.map"), {
        "epic:e1": GameMapEntry(str(games / "Epic Game/game.exe"), str(games / "Epic Game"), -100),
    })
    bus = MagicMock()
    bus.emit = AsyncMock()
    itch = SimpleNamespace(
        installed_folders=AsyncMock(return_value={}), stop_daemon=AsyncMock(),
        _cached_available=True,
    )
    registry = MagicMock()
    registry.get_store = lambda name: itch if name == "itch" else None
    registry.store_ids = lambda: ["epic", "itch"]
    registry.logout_all = AsyncMock(return_value={"epic": {"success": True}})
    registry._stores = {"itch": itch}
    sync = MagicMock()
    sync.cancel = AsyncMock(return_value=True)
    sync.get_all_games.return_value = []
    playtime = SimpleNamespace(stop=AsyncMock(), start=AsyncMock())
    download = SimpleNamespace(reset=AsyncMock())
    plugin: Any = SyncRPCMixin()
    plugin.services = SimpleNamespace(
        shortcut=ShortcutService(bus, str(vdf), str(data / "games.map"), _LAUNCHER),
        artwork=None, playtime=playtime, download=download,
    )
    plugin.registry, plugin.sync_service, plugin.bus = registry, sync, bus
    plugin.cache, plugin.config = CacheManager(str(home / "cache")), None

    async def run(scope: CleanupScope) -> dict[str, Any]:
        return await plugin.perform_full_cleanup(scope.delete_games, scope.delete_saves)

    return SimpleNamespace(
        run=run, home=home, data=data, games=games, vdf=vdf, plugin=plugin,
        itch=itch, sync=sync, playtime=playtime, download=download,
    )


@_every
async def test_always_deleted(env: SimpleNamespace, scope: CleanupScope) -> None:
    out = await env.run(scope)
    rows = (await read_vdf(str(env.vdf)))["shortcuts"].values()
    assert [r["appid"] for r in rows] == [-102]
    assert {2**32 - 100, 2**32 - 101} <= set(out["deleted_app_ids"])
    assert 2**32 - 102 not in out["deleted_app_ids"]
    for gone in (
        "ea/maxima/auth.toml", "gamevault_config.json", "library_cache.json",
        "edge-auth", "xbox_pc/credentials/user-session", "xbox_pc/license-cache/a.json",
    ):
        assert not (env.data / gone).exists(), gone
    assert not (env.home / ".cache/unifideck").exists()
    assert not (env.home / ".config/nile/user.json.corrupt-1").exists()
    assert not (env.home / ".config/unifideck/gogdl/gog_credentials.json").exists()
    assert signed_out_stores() == {"epic", "itch"}


@_every
async def test_never_deleted(env: SimpleNamespace, scope: CleanupScope) -> None:
    await env.run(scope)
    for kept in (
        "ea/install_dates.json", "ea/maxima/fingerprints.json",
        "xbox_pc/credentials/dev_license", "xbox_pc/credentials/device-tokens",
    ):
        assert (env.data / kept).is_file(), kept
    assert (env.games / "My Own Game/keep.exe").is_file()
    assert (env.games / "Archives/V.zip").is_file()


async def test_keep_games_keeps_what_they_need(env: SimpleNamespace) -> None:
    out = await env.run(KEEP)
    for kept in (
        "ea/installed/me2.json", "gamevault_installed/gv1.json", "butler/butler.db",
        "prefixes/me2/save.dat", "save_backups/ea/s", "edge-webgames/Default/x",
        "playtime.db",
    ):
        assert (env.data / kept).is_file(), kept
    assert "epic:e1=" in (env.data / "games.map").read_text()
    assert (env.games / "EA/me2").is_dir()
    assert (env.games / "Vault Game").is_dir()
    assert (env.home / ".config/unifideck/gogdl/gog-support/1/x").is_file()
    assert out["failed_folders"] == []
    env.playtime.stop.assert_not_awaited()


async def test_delete_games_finds_all_and_keeps_saves(env: SimpleNamespace) -> None:
    await env.run(GAMES)
    for gone in ("Epic Game", "EA", "Vault Game", "Lost Game"):
        assert not (env.games / gone).exists(), gone
    for gone in ("ea/installed", "gamevault_installed", "butler", "playtime.db",
                 "prefixes/battlenet"):
        assert not (env.data / gone).exists(), gone
    for kept in ("prefixes/me2/save.dat", "save_backups/ea/s", "edge-webgames/Default/x"):
        assert (env.data / kept).is_file(), kept
    # Closed before its file goes, so nothing is written to a deleted database.
    env.playtime.stop.assert_awaited_once()
    env.playtime.start.assert_awaited_once()


async def test_delete_saves_too(env: SimpleNamespace) -> None:
    await env.run(ALL)
    for gone in ("prefixes", "save_backups", "edge-webgames"):
        assert not (env.data / gone).exists(), gone


async def test_running_work_is_stopped_first(env: SimpleNamespace) -> None:
    await env.run(KEEP)
    env.sync.cancel.assert_awaited_once()
    env.sync.enqueue.assert_not_called()
    env.download.reset.assert_awaited_once()


async def test_itch_key_never_survives_a_failed_sign_out(env: SimpleNamespace) -> None:
    (env.data / "butler/butler.db").unlink()
    (env.data / "butler").rmdir()
    _butler(env.data, signed_in=True)
    await env.run(KEEP)
    assert not (env.data / "butler").exists()
    env.itch.stop_daemon.assert_awaited_once()


async def test_a_record_naming_a_library_deletes_nothing(env: SimpleNamespace) -> None:
    markers.save_install_info("bad", title="B", install_path=str(env.games), exe_path="")
    await env.run(ALL)
    assert (env.games / "My Own Game/keep.exe").is_file()


async def test_folders_left_are_reported(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("unifideck.core.game_folders.safe_rmtree", lambda _p: False)
    assert str(env.games / "EA/me2") in (await env.run(GAMES))["failed_folders"]


def test_saves_cannot_go_without_the_games() -> None:
    with pytest.raises(ValueError, match="together"):
        CleanupScope(delete_saves=True)


async def test_download_reset_forgets_queue_and_history(tmp_path: Path) -> None:
    service: Any = DownloadService.__new__(DownloadService)
    item = SimpleNamespace(store="epic", game_id="1")
    service._queue, service._finished, service._running = [item], [item], {}
    service.cancel = AsyncMock()
    service._save_queue = AsyncMock()
    service._save_history = AsyncMock()
    await service.reset()
    service.cancel.assert_awaited_once_with("epic", "1")
    assert (service._queue, service._finished) == ([], [])
    service._save_history.assert_awaited_once()


async def test_size_cache_clear_is_not_undone_by_the_next_write(tmp_path: Path) -> None:
    path = tmp_path / "sizes.json"
    cache = get_size_cache(str(path))
    await cache.put("epic", "old", 5)
    await cache.clear()
    await cache.put("gog", "new", 7)
    assert json.loads(path.read_text())["sizes"] == {"gog:new": 7}


async def test_gamevault_keeps_its_record_when_files_remain(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("unifideck.stores.gamevault.install.safe_rmtree", lambda _p: False)
    installer: Any = GameVaultInstaller.__new__(GameVaultInstaller)
    result = await installer.uninstall_game("gv1")
    assert not result.success
    assert markers.load_install_info("gv1")


async def test_older_gamevault_installs_get_a_marker(env: SimpleNamespace) -> None:
    await markers.mark_older_installs(markers.load_all_install_info())
    marker = json.loads((env.games / "Vault Game/.unifideck_manifest.json").read_text())
    assert (marker["store"], marker["store_id"]) == ("gamevault", "gv1")


def test_stale_records_go_but_not_those_on_a_missing_drive(env: SimpleNamespace) -> None:
    markers.save_install_info("gone", title="G", install_path=str(env.games / "Gone"), exe_path="")
    markers.save_install_info("card", title="C", install_path="/run/media/x/Games/C", exe_path="")
    stale_installs.prune_dangling_records()
    assert set(markers.load_all_install_info()) == {"gv1", "card"}


def _mapping(rows: dict[str, str]) -> str:
    body = "".join(
        f'"{app}"\n{{\n"name"\t\t"{tool}"\n"config"\t\t""\n"priority"\t\t"250"\n}}\n'
        for app, tool in rows.items()
    )
    return f'"CompatToolMapping"\n{{\n{body}}}\n'


@pytest.fixture
def protons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    compat = tmp_path / "compat"
    for tag in ("GE-Proton11-1", "GE-Proton11-2", "GE-Proton11-3", "GE-Proton11-4"):
        _touch(compat / tag / "proton")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(ge_installer, "COMPAT_TOOLS_DIR", compat)
    monkeypatch.setattr(ge_prune, "in_use_by_process", lambda p: p.name.endswith("-3"))
    # -4 was put there by the user: it has no manifest of ours.
    monkeypatch.setattr(ge_prune, "_ours", lambda c: {
        p.name: p for p in c.iterdir() if p.name.startswith("GE") and not p.name.endswith("-4")
    })
    return compat


@pytest.mark.parametrize(("app", "kept"), [
    ("0", True), ("620", True), ("3000000000", True), ("3000000001", False),
], ids=["default", "steam game", "foreign shortcut", "deleted shortcut"])
def test_protons_used_outside_unifideck_stay(
    protons: Path, monkeypatch: pytest.MonkeyPatch, app: str, kept: bool,
) -> None:
    monkeypatch.setattr(
        selector, "_read_steam_config_vdf", lambda: _mapping({app: "GE-Proton11-1"}),
    )
    ge_prune.prune_all_unused({3000000000})
    left = {p.name for p in protons.iterdir() if not p.name.startswith(".")}
    assert left == {"GE-Proton11-3", "GE-Proton11-4"} | ({"GE-Proton11-1"} if kept else set())


def test_no_proton_goes_when_steams_choices_are_unreadable(
    protons: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(selector, "_read_steam_config_vdf", str)
    assert ge_prune.prune_all_unused(set()) == []
