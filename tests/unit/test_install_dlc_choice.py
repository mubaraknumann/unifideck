"""The install DLC picker for Epic and GOG.

The user's pick is saved per game; every install, repair and update reads
it, so an update never adds a DLC the user left out. A game never asked
about keeps the old behaviour: every owned DLC.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from unifideck.stores.epic import dlc_select
from unifideck.stores.shared import dlc as shared_dlc


@pytest.fixture(autouse=True)
def _choices_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(shared_dlc, "_DLC_CHOICES_FILE", str(tmp_path / "dlc.json"))


# ── shared choice + gogdl flags ─────────────────────────────────────

def test_gogdl_flags_follow_the_choice() -> None:
    assert shared_dlc.gogdl_dlc_flags("1") == ["--with-dlcs"]
    shared_dlc.save_dlc_choice("gog", "1", [])
    assert shared_dlc.gogdl_dlc_flags("1") == ["--skip-dlcs"]
    shared_dlc.save_dlc_choice("gog", "1", ["10", "11", "10"])
    assert shared_dlc.gogdl_dlc_flags("1") == ["--with-dlcs", "--dlcs", "10,11"]


def test_choices_are_per_store_and_game() -> None:
    shared_dlc.save_dlc_choice("gog", "1", ["10"])
    assert shared_dlc.read_dlc_choice("epic", "1") is None
    assert shared_dlc.read_dlc_choice("gog", "2") is None


def test_the_gog_install_command_takes_the_choice() -> None:
    from unifideck.stores.gog.install.progress import _GogdlProgressMonitor

    monitor = _GogdlProgressMonitor.__new__(_GogdlProgressMonitor)
    monitor._parent = SimpleNamespace(_gogdl_bin="/gogdl")
    shared_dlc.save_dlc_choice("gog", "1", ["10"])
    cmd = monitor._build_gogdl_cmd("/creds", "download", "1", "windows", "/p", "/s", ["en-US"])
    i = cmd.index("--dlcs")
    assert cmd[i - 1] == "--with-dlcs" and cmd[i + 1] == "10"


# ── GOG owned DLC ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_gog_lists_only_owned_dlc_with_windows_size() -> None:
    from unifideck.stores.gog.dlc import GOGDlcManager

    mgr = GOGDlcManager.__new__(GOGDlcManager)
    mgr._tokens = SimpleNamespace(access_token="t")
    mgr.get_game_dlcs = AsyncMock(return_value=[  # type: ignore[method-assign]
        {"id": 10, "title": "Owned", "downloads": {"installers": [
            {"os": "linux", "total_size": 5}, {"os": "windows", "total_size": 7},
        ]}},
        {"id": 11, "title": "Not owned"},
        {"id": 12, "title": "No size"},
    ])
    mgr._http_get_json = AsyncMock(return_value={"owned": [10, 12, 99]})  # type: ignore[method-assign]
    assert await mgr.get_owned_dlcs("1") == [
        {"id": "10", "title": "Owned", "size_bytes": 7},
        {"id": "12", "title": "No size", "size_bytes": None},
    ]


@pytest.mark.asyncio
async def test_gog_without_an_owned_list_offers_no_picker() -> None:
    from unifideck.stores.gog.dlc import GOGDlcManager

    mgr = GOGDlcManager.__new__(GOGDlcManager)
    mgr._tokens = SimpleNamespace(access_token="t")
    mgr.get_game_dlcs = AsyncMock(return_value=[{"id": 10, "title": "A"}])  # type: ignore[method-assign]
    mgr._http_get_json = AsyncMock(return_value=None)  # type: ignore[method-assign]
    assert await mgr.get_owned_dlcs("1") == []


# ── Epic owned DLC ──────────────────────────────────────────────────

def _legendary(tmp_path: Path) -> Path:
    root = tmp_path / "legendary"
    (root / "metadata").mkdir(parents=True)

    def meta(app: str, title: str, catalog: str, main: str | None = None) -> None:
        body: dict[str, Any] = {"id": catalog}
        if main:
            body["mainGameItem"] = {"id": main}
        (root / "metadata" / f"{app}.json").write_text(
            json.dumps({"app_name": app, "app_title": title, "metadata": body}),
        )

    meta("Base", "Base Game", "cat-base")
    meta("DlcB", "B Pack", "cat-b", main="cat-base")
    meta("DlcA", "a Pack", "cat-a", main="cat-base")
    meta("DlcUnowned", "Gone", "cat-u", main="cat-base")
    meta("OtherDlc", "Other", "cat-o", main="cat-other")
    (root / "assets.json").write_text(json.dumps({"Windows": [
        {"app_name": n} for n in ("Base", "DlcA", "DlcB", "OtherDlc")
    ]}))
    return root


def test_epic_lists_the_owned_dlc_of_the_game(tmp_path: Path) -> None:
    assert dlc_select.owned_dlc("Base", _legendary(tmp_path)) == [
        {"id": "DlcA", "title": "a Pack", "size_bytes": None},
        {"id": "DlcB", "title": "B Pack", "size_bytes": None},
    ]


def test_epic_unknown_game_has_no_dlc(tmp_path: Path) -> None:
    assert dlc_select.owned_dlc("Missing", _legendary(tmp_path)) == []


@pytest.mark.asyncio
async def test_epic_installs_the_base_without_dlc_then_each_pick() -> None:
    runs: list[tuple[str, bool, Any]] = []

    async def run(base: str, app: str, with_dlc: bool, cb: Any, tags: Any) -> Any:
        runs.append((app, with_dlc, tags))
        return SimpleNamespace(rc=1 if app == "Bad" else 0, tail="")

    installer = SimpleNamespace(_run_install=run)
    out = await dlc_select.install_with_chosen_dlc(
        installer, "/g", "Base", None, ["", "t"], ["Bad", "DlcA"],  # type: ignore[arg-type]
    )
    assert out.rc == 0, "a failed DLC never fails the game"
    assert runs == [("Base", False, ["", "t"]), ("Bad", False, None), ("DlcA", False, None)]


@pytest.mark.asyncio
async def test_epic_failed_base_installs_no_dlc() -> None:
    runs: list[str] = []

    async def run(base: str, app: str, *_a: Any) -> Any:
        runs.append(app)
        return SimpleNamespace(rc=3, tail="boom")

    out = await dlc_select.install_with_chosen_dlc(
        SimpleNamespace(_run_install=run), "/g", "Base", None, None, ["DlcA"],  # type: ignore[arg-type]
    )
    assert out.rc == 3 and runs == ["Base"]


# ── RPC ─────────────────────────────────────────────────────────────

class _Plugin:
    def __init__(self, store: Any) -> None:
        from unifideck.rpc.mixins.install_options import InstallOptionsRPCMixin

        self.registry = SimpleNamespace(get_store=lambda name: store)
        self.rpc = InstallOptionsRPCMixin()
        self.rpc.registry = self.registry


@pytest.mark.asyncio
async def test_rpc_returns_the_dlc_and_the_last_pick() -> None:
    store = SimpleNamespace(
        get_install_dlc_options=AsyncMock(return_value=[{"id": "10", "title": "A", "size_bytes": None}]),
        set_install_dlc=lambda game_id, ids: shared_dlc.save_dlc_choice("gog", game_id, ids),
    )
    rpc = _Plugin(store).rpc
    assert (await rpc.get_install_dlc("gog", "1"))["selected"] is None
    assert (await rpc.set_install_dlc("gog", "1", ["10", 5]))["success"] is True  # type: ignore[list-item]
    answer = await rpc.get_install_dlc("gog", "1")
    assert answer["dlc"][0]["id"] == "10" and answer["selected"] == ["10"]


@pytest.mark.asyncio
async def test_rpc_for_a_store_without_dlc_offers_nothing() -> None:
    rpc = _Plugin(SimpleNamespace()).rpc
    assert await rpc.get_install_dlc("amazon", "1") == {"success": True, "dlc": [], "selected": None}
    assert (await rpc.set_install_dlc("amazon", "1", []))["success"] is False
