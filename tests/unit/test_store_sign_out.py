"""Signing out removes a store from Steam; failing to answer never does."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from unifideck.core import marker_sweep
from unifideck.core.cache_manager import CacheManager
from unifideck.core.signed_out_stores import mark_signed_out, signed_out_stores
from unifideck.core.sync_cache_mixin import _SyncCacheMixin
from unifideck.core.types import Game, Result
from unifideck.services.shortcut.games_map import GameMapEntry
from unifideck.services.shortcut.persistence import read_vdf, write_vdf
from unifideck.services.shortcut.service import ShortcutService
from unifideck.services.store_sign_out import SignOutError, StoreSignOut
from unifideck.stores.shared.store_registry import StoreRegistry

_LAUNCHER = "/plugins/Unifideck/bin/unifideck-launcher"


def _row(launch: str, appid: int, exe: str = _LAUNCHER) -> dict[str, Any]:
    return {
        "appid": appid, "AppName": launch, "Exe": f'"{exe}"',
        "LaunchOptions": launch, "tags": {},
    }


class _Sync(_SyncCacheMixin):
    """The real ``forget_store`` over a small library."""

    def __init__(self, tmp_path: Path, games: list[Game]) -> None:
        self._path = tmp_path / "library_cache.json"
        self._lock = asyncio.Lock()
        self._config = None
        self._last_sync_time = None
        self._store_sync_times = {"epic": 1.0, "gog": 1.0}
        self._all_games = {}
        for game in games:
            self._all_games.setdefault(game.store, []).append(game)
        self.cancel = AsyncMock(return_value=False)
        self.enqueue = AsyncMock()

    def _get_library_cache_path(self) -> Path:
        return self._path

    def get_games_by_store(self, store: str) -> list[Game]:
        return list(self._all_games.get(store, []))


class _Store:
    """A store adapter that records the order of what is asked of it."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.prefix: list[bool] = []
        self.logout_ok = True
        self.available = False
        self.refuses: set[str] = set()

    async def uninstall_game(self, game_id: str, *, delete_prefix: bool) -> Result:
        self.calls.append(f"uninstall:{game_id}")
        self.prefix.append(delete_prefix)
        if game_id == "raises":
            raise OSError("disk")
        return Result(success=game_id not in self.refuses, error="busy")

    async def logout(self) -> Result:
        self.calls.append("logout")
        return Result(success=self.logout_ok, error=None if self.logout_ok else "no")

    async def start_auth(self) -> Result:
        return Result(success=True)

    async def is_available(self) -> bool:
        return self.available


def _game(store: str, gid: str, app_id: int, *, installed: bool = False) -> Game:
    return Game(
        app_id=app_id, store=store, store_game_id=gid, title=gid.upper(),
        installed=installed,
    )


@pytest.fixture
async def env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> SimpleNamespace:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(marker_sweep, "sweep_game", lambda *_a: True)
    vdf = tmp_path / "config" / "shortcuts.vdf"
    vdf.parent.mkdir()
    rows = {
        "0": _row("epic:kept", -100),
        "1": _row("epic:owned", -101),
        "2": _row("epic:epic-auth", -102),
        "3": _row("gog:other", -103),
        # The user's own shortcut, copied with our launch options.
        "4": _row("epic:owned", -104, exe="/usr/bin/heroic"),
    }
    await write_vdf(str(vdf), {"shortcuts": rows}, str(tmp_path))
    bus = MagicMock()
    bus.emit = AsyncMock()
    shortcut = ShortcutService(
        bus, str(vdf), str(tmp_path / "games.map"), _LAUNCHER,
    )
    await shortcut._load_games_map()
    shortcut._games_map["epic:kept"] = GameMapEntry("/g/k.exe", "/g", -100)
    grid = tmp_path / "grid"
    grid.mkdir()
    for app_id in (-100, -103):
        (grid / f"{app_id + 2**32}p.png").write_text("x")
    cache = CacheManager(str(tmp_path / "cache"))
    for name in (
        "metadata", "pcgw_saves", "artwork_attempts", "sgdb_fetch",
        "steam_real_appid", "steam_appid_miss",
    ):
        cache.register(name)
    cache.set("metadata", "epic:kept", {"a": 1})
    cache.set("metadata", "gog:other", {"a": 1})
    cache.set("steam_real_appid", "-100", 7)
    store = _Store()
    registry = StoreRegistry(bus)
    registry._stores = {"epic": store, "gog": _Store()}  # type: ignore[dict-item]
    sync = _Sync(tmp_path, [
        _game("epic", "kept", -100, installed=True),
        _game("epic", "owned", -101), _game("gog", "other", -103),
    ])
    download = MagicMock()
    download.get_queue.return_value = {
        "queued": [{"store": "gog", "game_id": "x"}],
        "running": [{"store": "epic", "game_id": "y"}],
    }
    download.cancel = AsyncMock()
    service = StoreSignOut(
        registry=registry, sync_service=sync, cache=cache,
        services=SimpleNamespace(
            shortcut=shortcut, download=download,
            artwork=SimpleNamespace(grid_dir=str(grid)),
        ),
        size_cache_path=str(tmp_path / "game_sizes.json"),
    )

    async def on_disk() -> set[int]:
        data = await read_vdf(str(vdf))
        return {row["appid"] for row in data["shortcuts"].values()}

    return SimpleNamespace(
        service=service, store=store, registry=registry, sync=sync, bus=bus,
        shortcut=shortcut, cache=cache, grid=grid, download=download,
        on_disk=on_disk, vdf=vdf, tmp=tmp_path,
    )


async def test_keep_removes_every_shortcut_and_keeps_the_launch_row(
    env: SimpleNamespace,
) -> None:
    out = await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)

    # The helper shortcut goes too; GOG's and the user's own stay.
    assert await env.on_disk() == {-103, -104}
    assert {i + 2**32 for i in (-100, -101, -102)} <= set(out.removed_app_ids)
    assert -104 + 2**32 not in out.removed_app_ids
    assert env.store.calls == ["logout"]
    assert "epic:kept" in env.shortcut._games_map
    assert set(env.sync._all_games) == {"gog"}
    assert signed_out_stores() == {"epic"}


async def test_cached_data_is_deleted_for_that_store_only(
    env: SimpleNamespace,
) -> None:
    await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)

    assert env.cache.get("metadata", "epic:kept") is None
    assert env.cache.get("steam_real_appid", "-100") is None
    assert env.cache.get("metadata", "gog:other") == {"a": 1}
    assert [p.name for p in env.grid.iterdir()] == [f"{-103 + 2**32}p.png"]


@pytest.mark.parametrize("delete_prefixes", [False, True])
async def test_uninstall_runs_before_logout(
    env: SimpleNamespace, delete_prefixes: bool,
) -> None:
    out = await env.service.sign_out(
        "epic", uninstall=True, delete_prefixes=delete_prefixes,
    )
    assert env.store.calls == ["uninstall:kept", "logout"]
    assert env.store.prefix == [delete_prefixes]
    assert (out.uninstalled, out.failed) == (1, [])


async def test_one_failed_uninstall_does_not_stop_the_rest(
    env: SimpleNamespace,
) -> None:
    env.sync._all_games["epic"] += [
        _game("epic", "raises", -110, installed=True),
        _game("epic", "refused", -111, installed=True),
        _game("epic", "last", -112, installed=True),
    ]
    env.store.refuses = {"refused"}

    out = await env.service.sign_out("epic", uninstall=True, delete_prefixes=False)

    assert out.failed == ["RAISES", "REFUSED"]
    assert out.uninstalled == 2
    assert await env.on_disk() == {-103, -104}


async def test_info_names_the_installed_games(env: SimpleNamespace) -> None:
    env.sync._all_games["epic"].append(_game("epic", "also", -140, installed=True))
    info = await env.service.info("epic")
    assert info["installed_titles"] == ["ALSO", "KEPT"]


async def test_battlenet_always_deletes_the_prefix(env: SimpleNamespace) -> None:
    env.registry._stores["battlenet"] = env.store
    env.sync._all_games["battlenet"] = [_game("battlenet", "w3", -120, installed=True)]

    assert (await env.service.info("battlenet"))["prefix_always_deleted"]
    await env.service.sign_out("battlenet", uninstall=True, delete_prefixes=False)
    assert env.store.prefix == [True]


async def test_refused_logout_keeps_everything(env: SimpleNamespace) -> None:
    env.store.logout_ok = False
    before = await env.on_disk()

    with pytest.raises(SignOutError):
        await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)

    assert await env.on_disk() == before
    assert "epic" in env.sync._all_games
    assert signed_out_stores() == frozenset()


async def test_only_this_stores_downloads_are_cancelled(
    env: SimpleNamespace,
) -> None:
    await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)
    env.download.cancel.assert_awaited_once_with("epic", "y")
    env.sync.enqueue.assert_not_awaited()


async def test_a_cancelled_sync_is_queued_again(env: SimpleNamespace) -> None:
    env.sync.cancel.return_value = True
    await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)
    env.sync.enqueue.assert_awaited_once()


async def test_a_sync_still_finishing_cannot_bring_the_games_back(
    env: SimpleNamespace,
) -> None:
    """The library is forgotten only after the run holding the lock ends."""
    await env.sync._lock.acquire()
    task = asyncio.create_task(
        env.service.sign_out("epic", uninstall=False, delete_prefixes=False),
    )
    while "logout" not in env.store.calls:
        await asyncio.sleep(0)
    env.sync._all_games = {"epic": [_game("epic", "late", -130)]}
    env.sync._lock.release()
    out = await task
    assert env.sync._all_games == {}
    assert -130 + 2**32 in out.removed_app_ids


async def test_sync_never_touches_a_store_not_signed_out(
    env: SimpleNamespace,
) -> None:
    """Expired session, outage: unavailable, but the user never signed out."""
    before = await env.on_disk()
    assert await env.service.clean_up() == []
    assert await env.on_disk() == before
    assert "epic" in env.sync._all_games


async def test_sync_removes_what_steam_wrote_back(env: SimpleNamespace) -> None:
    await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)
    # Steam rewrites the file behind our cached copy.
    data = await read_vdf(str(env.vdf))
    data["shortcuts"]["9"] = _row("epic:owned", -101)
    data["shortcuts"]["10"] = _row("epic:epic-auth", -102)
    await write_vdf(str(env.vdf), data, str(env.tmp))

    assert await env.service.clean_up() == [-101 + 2**32]
    assert -101 not in await env.on_disk()


async def test_removed_count_ignores_steam_renumbering_the_rows(
    env: SimpleNamespace, caplog: pytest.LogCaptureFixture,
) -> None:
    await env.shortcut._load_shortcuts()
    data = await read_vdf(str(env.vdf))
    data["shortcuts"] = {
        str(int(key) + 50): row for key, row in data["shortcuts"].items()
    }
    await write_vdf(str(env.vdf), data, str(env.tmp))
    with caplog.at_level("INFO"):
        await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)
    assert "removed 3 shortcut(s) of signed-out store epic" in caplog.text
    assert await env.on_disk() == {-103, -104}


async def test_signing_in_protects_the_store_again(env: SimpleNamespace) -> None:
    mark_signed_out("epic")
    await env.registry.auth_action("epic", "start")
    assert signed_out_stores() == frozenset()


async def test_an_available_store_is_cleared_not_swept(
    env: SimpleNamespace,
) -> None:
    mark_signed_out("epic")
    env.store.available = True
    before = await env.on_disk()
    assert await env.service.clean_up() == []
    assert await env.on_disk() == before
    assert signed_out_stores() == frozenset()


async def test_unreadable_shortcuts_file_is_not_overwritten(
    env: SimpleNamespace,
) -> None:
    env.vdf.write_bytes(b"\x00shortcuts\x00garbage")
    with pytest.raises(RuntimeError, match="unreadable"):
        await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)
    assert env.vdf.read_bytes() == b"\x00shortcuts\x00garbage"


async def test_kept_game_gets_its_launch_row_back_after_sign_in(
    env: SimpleNamespace,
) -> None:
    await env.service.sign_out("epic", uninstall=False, delete_prefixes=False)
    # The next library read: installed, with no exe path, as Epic reports it.
    await env.shortcut.reconcile([_game("epic", "kept", -100, installed=True)])
    assert env.shortcut._games_map["epic:kept"].exe == "/g/k.exe"
    assert -100 in await env.on_disk()
