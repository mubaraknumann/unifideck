"""Steam rewrites shortcuts.vdf from memory; what we added must survive it.

Measured 2027-01-01: Steam reads the file once at start, and any shortcut
change or game launch then writes its memory over the whole file. A tester
lost 108 tiles that way, in files that every other check called healthy.

``_steam_rewrites`` plays Steam: it writes a fixed set of rows, whatever the
file holds.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
import vdf

from unifideck.core.types import Game
from unifideck.event_bus.event_bus import EventBus
from unifideck.services.shortcut import pending as pending_mod
from unifideck.services.shortcut import vdf_guard
from unifideck.services.shortcut.live_check import MAX_PROMPTS, confirm_live
from unifideck.services.shortcut.pending import load_record, record_path
from unifideck.services.shortcut.stale_predicate import SweepableStores
from unifideck.services.shortcut.service import ShortcutService
from unifideck.services.shortcut.store_removal import remove_store_shortcuts
from unifideck.services.shortcut.vdf_guard import ShortcutGuard, repair_all

_LAUNCHER = "/plugins/Unifideck/bin/unifideck-launcher"
_FOREIGN = {"appid": -5, "AppName": "Mine", "Exe": "/usr/bin/mine", "LaunchOptions": ""}


@pytest.fixture(autouse=True)
def steam(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The running Steam; change ``id`` to restart it."""
    state = {"id": "1:100"}
    for module in (
        "unifideck.services.shortcut.pending",
        "unifideck.services.shortcut.live_check",
    ):
        monkeypatch.setattr(f"{module}.steam_session", lambda: state["id"])
    return state


@pytest.fixture
def svc(tmp_path: Path) -> ShortcutService:
    _steam_rewrites(tmp_path, [_FOREIGN])
    return _service(tmp_path)


def _service(tmp_path: Path) -> ShortcutService:
    return ShortcutService(
        EventBus(), str(tmp_path / "shortcuts.vdf"), str(tmp_path / "games.map"),
        launcher_path=_LAUNCHER,
    )


def _steam_rewrites(tmp_path: Path, rows: list[dict[str, Any]]) -> None:
    tmp = tmp_path / "steam.tmp"
    tmp.write_bytes(vdf.binary_dumps({"shortcuts": {str(i): r for i, r in enumerate(rows)}}))
    tmp.chmod(0o755)
    tmp.replace(tmp_path / "shortcuts.vdf")


def _rows(tmp_path: Path) -> list[dict[str, Any]]:
    data = vdf.binary_loads((tmp_path / "shortcuts.vdf").read_bytes())
    return list(data["shortcuts"].values())


def _names(tmp_path: Path) -> set[str]:
    return {r.get("AppName") or r.get("appname") for r in _rows(tmp_path)}


def _game(n: int, store: str = "epic") -> Game:
    return Game(app_id=-1000 - n, store=store, store_game_id=f"g{n}", title=f"G{n}")


def _sync(svc: ShortcutService, *games: Game, sweep: tuple[str, ...] = ()) -> None:
    asyncio.run(svc.reconcile(
        list(games), valid_stores=SweepableStores(frozenset(sweep)),
    ))


def _confirm(svc: ShortcutService, games: Any, *live: int) -> dict[str, Any]:
    return asyncio.run(confirm_live(svc, games, [i % 2**32 for i in live]))


def test_added_games_come_back(svc: ShortcutService, tmp_path: Path) -> None:
    _sync(svc, _game(1), _game(2))
    _steam_rewrites(tmp_path, [_FOREIGN])
    assert repair_all(str(tmp_path)) == 2
    assert _names(tmp_path) == {"Mine", "G1", "G2"}


def test_repair_keeps_what_steam_wrote(svc: ShortcutService, tmp_path: Path) -> None:
    _sync(svc, _game(1))
    _steam_rewrites(tmp_path, [
        {**_FOREIGN, "AppName": "Renamed"}, {**_FOREIGN, "appid": -6, "AppName": "New"},
    ])
    repair_all(str(tmp_path))
    assert _names(tmp_path) == {"Renamed", "New", "G1"}
    assert (tmp_path / "shortcuts.vdf").stat().st_mode & 0o100


def test_a_loaded_tile_the_user_deletes_stays_deleted(
    svc: ShortcutService, tmp_path: Path, steam: dict[str, str],
) -> None:
    _sync(svc, _game(1), _game(2))
    steam["id"] = "2:200"
    _confirm(svc, None, -1001, -1002)
    kept = [r for r in _rows(tmp_path) if r["AppName"] != "G1"]
    _steam_rewrites(tmp_path, kept)
    assert repair_all(str(tmp_path)) == 0
    asyncio.run(svc.stop())
    assert _names(tmp_path) == {"Mine", "G2"}


def test_signed_out_store_stays_removed(
    svc: ShortcutService, tmp_path: Path, steam: dict[str, str],
) -> None:
    _sync(svc, _game(1))
    steam["id"] = "2:200"
    _confirm(svc, None, -1001)
    loaded = _rows(tmp_path)
    _sync(svc, _game(1), _game(2))
    _steam_rewrites(tmp_path, loaded)  # G2 erased before the guard sees it
    asyncio.run(remove_store_shortcuts(svc, "epic", include_helpers=False))
    _steam_rewrites(tmp_path, loaded)
    repair_all(str(tmp_path))
    assert _names(tmp_path) == {"Mine"}


@pytest.mark.parametrize("spelling", [("AppName", "Exe"), ("appname", "exe")])
def test_field_changes_yield_to_the_user(
    svc: ShortcutService, tmp_path: Path, steam: dict[str, str],
    spelling: tuple[str, str],
) -> None:
    """Steam's spelling of two keys differs between devices."""
    name, exe = spelling
    _sync(svc, _game(1), _game(2))
    steam["id"] = "2:200"
    _confirm(svc, None, -1001, -1002)
    loaded = [
        {{"AppName": name, "Exe": exe}.get(k, k): v for k, v in r.items()}
        for r in _rows(tmp_path)
    ]
    _steam_rewrites(tmp_path, loaded)
    renamed = [_game(1), _game(2)]
    for game in renamed:
        game.title += " Deluxe"
    asyncio.run(svc.reconcile(renamed, force=True))
    user = [{**r, name: "My name"} if r[name] == "G2" else r for r in loaded]
    _steam_rewrites(tmp_path, user)
    repair_all(str(tmp_path))
    rows = {r["appid"]: r for r in _rows(tmp_path)}
    assert rows[-1001][name] == "G1 Deluxe"
    assert rows[-1002][name] == "My name"
    assert not any({"AppName", "appname"} <= r.keys() for r in rows.values())


def test_sync_right_after_a_rewrite_keeps_pending_rows(
    svc: ShortcutService, tmp_path: Path,
) -> None:
    _sync(svc, _game(1))
    _steam_rewrites(tmp_path, [_FOREIGN])
    _sync(svc, _game(1), _game(2))
    assert _names(tmp_path) == {"Mine", "G1", "G2"}


def test_unsaved_edit_survives_a_reload(svc: ShortcutService, tmp_path: Path) -> None:
    async def run() -> None:
        await svc._load_shortcuts()
        svc._shortcuts["shortcuts"]["9"] = {"appid": -9, "AppName": "Edit", "Exe": _LAUNCHER}
        _steam_rewrites(tmp_path, [_FOREIGN])
        await svc._load_shortcuts()
        await svc._save_all()

    asyncio.run(run())
    assert _names(tmp_path) == {"Mine", "Edit"}


def test_write_during_a_repair_is_not_lost(
    svc: ShortcutService, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _sync(svc, _game(1))
    _steam_rewrites(tmp_path, [_FOREIGN])
    real, late = vdf_guard.apply_pending, [True]

    def racing(*args: Any) -> int:
        if late.pop() if late else False:
            _steam_rewrites(tmp_path, [{**_FOREIGN, "AppName": "Later"}])
        return real(*args)

    monkeypatch.setattr(vdf_guard, "apply_pending", racing)
    repair_all(str(tmp_path))
    assert _names(tmp_path) == {"Later", "G1"}


def test_guard_repairs_a_burst_without_touching_backups(
    svc: ShortcutService, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _sync(svc, _game(1))
    backups = sorted((p.name, p.stat().st_mtime_ns) for p in (tmp_path / "shortcuts_backups").iterdir())

    async def run() -> None:
        guard = ShortcutGuard(str(tmp_path), _LAUNCHER)
        await guard.check()
        for n in range(5):
            _steam_rewrites(tmp_path, [{**_FOREIGN, "AppName": f"Mine {n}"}])
            assert await guard.check() == 1
        assert await guard.check() == 0

    asyncio.run(run())
    assert _names(tmp_path) == {"Mine 4", "G1"}
    after = sorted((p.name, p.stat().st_mtime_ns) for p in (tmp_path / "shortcuts_backups").iterdir())
    assert after == backups


def test_guard_runs_and_stops(svc: ShortcutService, tmp_path: Path) -> None:
    async def run() -> None:
        _steam_rewrites(tmp_path, [_FOREIGN])
        guard = ShortcutGuard(str(tmp_path), _LAUNCHER)
        guard.start()
        for _ in range(200):
            await asyncio.sleep(0.01)
            if "G1" in _names(tmp_path):
                break
        await guard.stop()

    _sync(svc, _game(1))
    asyncio.run(run())
    assert "G1" in _names(tmp_path)


def test_other_accounts_file_is_left_alone(svc: ShortcutService, tmp_path: Path) -> None:
    _sync(svc, _game(1))
    other = tmp_path / "other"
    other.mkdir()
    _steam_rewrites(other, [_FOREIGN])
    repair_all(str(tmp_path))
    assert _names(other) == {"Mine"}


def test_unreadable_file_and_record(svc: ShortcutService, tmp_path: Path) -> None:
    _sync(svc, _game(1))
    (tmp_path / "shortcuts.vdf").write_bytes(b"\x00broken")
    assert repair_all(str(tmp_path)) == 0
    assert (tmp_path / "shortcuts.vdf").read_bytes() == b"\x00broken"
    record_path(str(tmp_path)).write_text("{not json")
    assert not load_record(str(tmp_path)).files


# ── the check at Steam start ───────────────────────────────────────


def test_same_steam_keeps_waiting(svc: ShortcutService, tmp_path: Path) -> None:
    """A plugin reload is not a Steam restart."""
    _sync(svc, _game(1))
    result = _confirm(svc, None, -5)
    assert result == {"waiting": 1, "restored": 0, "prompt_restart": False}


def test_missed_start_asks_again_then_gives_up(
    svc: ShortcutService, steam: dict[str, str],
) -> None:
    _sync(svc, _game(1))
    prompts = []
    for n in range(MAX_PROMPTS + 2):
        steam["id"] = f"{n}:restart"
        prompts.append(_confirm(svc, None, -5)["prompt_restart"])
    assert prompts == [True] * MAX_PROMPTS + [False] * 2


def test_empty_live_list_clears_nothing(
    svc: ShortcutService, tmp_path: Path, steam: dict[str, str],
) -> None:
    _sync(svc, _game(1))
    steam["id"] = "2:200"
    _confirm(svc, None)
    assert load_record(str(tmp_path)).files[svc._shortcuts_path].added


def test_lost_games_are_restored_once(svc: ShortcutService, tmp_path: Path) -> None:
    """The tester's case: in the library, no tile, and no record of it."""
    library = [_game(n) for n in range(5)]
    (tmp_path / "games.map").write_text("epic:g1=/games/g1/g1.exe\t/games/g1\t-1001\n")
    first = _confirm(svc, library, -5)
    assert (first["restored"], first["prompt_restart"]) == (5, True)
    rows = {r["appid"]: r for r in _rows(tmp_path)}
    assert rows[-1001]["StartDir"] == '"/games/g1"'
    assert rows[-1001]["tags"]["2"] == ""
    assert "epic:g1=" in (tmp_path / "games.map").read_text()
    _steam_rewrites(tmp_path, [_FOREIGN])
    assert repair_all(str(tmp_path)) == 5

    again = _confirm(_service(tmp_path), [*library, _game(9)], -5)
    assert again["restored"] == 0


def test_nothing_is_restored_during_a_sync_or_from_an_empty_library(
    svc: ShortcutService, tmp_path: Path,
) -> None:
    assert _confirm(svc, None, -5)["restored"] == 0
    assert _confirm(svc, [], -5)["restored"] == 0
    assert not load_record(str(tmp_path)).restored


def test_session_changes_when_only_the_inner_client_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On the dev Deck the outer process kept its pid through two restarts."""
    monkeypatch.undo()
    monkeypatch.setenv("HOME", str(tmp_path))
    started = {"10": 500, "20": 900, "30": 1500}
    monkeypatch.setattr(pending_mod, "_started", started.get)
    assert pending_mod.steam_session() == ""
    pid_file = tmp_path / ".steam/steam.pid"
    pid_file.parent.mkdir()
    pid_file.write_text("20\n")
    assert pending_mod.steam_session() == "20:900"
    pid_file.write_text("30\n")
    assert pending_mod.steam_session() == "30:1500"
    pid_file.write_text("99\n")  # left behind by a Steam that has exited
    assert pending_mod.steam_session() == ""


def test_empty_tag_steam_drops_is_not_a_change(
    svc: ShortcutService, tmp_path: Path, steam: dict[str, str],
) -> None:
    """Otherwise every Steam write triggers a pointless repair."""
    game = _game(1)
    game.installed = True
    _sync(svc, game)
    steam["id"] = "2:200"
    _confirm(svc, None, -1001)
    loaded = _rows(tmp_path)
    del loaded[1]["tags"]["2"]
    _steam_rewrites(tmp_path, loaded)
    _sync(svc, game)
    _steam_rewrites(tmp_path, loaded)
    assert repair_all(str(tmp_path)) == 0


def test_bundle_reports_synced_games_without_a_shortcut(
    svc: ShortcutService, tmp_path: Path,
) -> None:
    from types import SimpleNamespace

    from unifideck.services.support_bundle.checks_shortcuts import (
        check_library_shortcuts,
    )
    from unifideck.services.support_bundle.probe_conflicts import (
        shortcuts_census_block,
    )

    def check() -> Any:
        block = shortcuts_census_block(
            str(tmp_path / "shortcuts.vdf"), str(tmp_path), _LAUNCHER,
        )
        return check_library_shortcuts(SimpleNamespace(block=lambda _name: block))

    assert check().status == "na"
    (tmp_path / "library_cache.json").write_text(
        '{"libraries": {"epic": [{"store_game_id": "g1"}, {"store_game_id": "g2"}]}}',
    )
    _sync(svc, _game(1))
    result = check()
    assert result.status == "warn"
    assert "{'epic': 1}" in result.detail
    _sync(svc, _game(1), _game(2))
    assert check().status == "pass"
