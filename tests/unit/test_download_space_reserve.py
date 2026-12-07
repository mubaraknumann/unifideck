"""Disk space held for a running install, like Steam's preallocation.

Sizes are kept tiny (KiB, with the module's thresholds patched down): the
test directory may be RAM-backed.
"""
import asyncio
import errno
import json
import os
from unittest.mock import AsyncMock, MagicMock

import pytest

from unifideck.core.types import InstallResult
from unifideck.services.download import DownloadService, space_reserve
from unifideck.services.download.disk_progress import DiskProgressSampler
from unifideck.services.download.models import DownloadItem
from unifideck.services.download.space_reserve import (
    PREFIX,
    SpaceReservation,
    SpaceReserver,
    reservation_path,
)

KIB = 1024


@pytest.fixture(autouse=True)
def _small(monkeypatch):
    monkeypatch.setattr(space_reserve, "MIN_RESERVE_BYTES", 16 * KIB)
    monkeypatch.setattr(space_reserve, "HEADROOM_BYTES", 8 * KIB)


def _allocated(path):
    return os.stat(path).st_blocks * 512


def _size(path):
    return os.path.getsize(path)


def _exists(path):
    return os.path.exists(path)


# ── one reservation ───────────────────────────────────────


def test_hold_allocates_without_writing_and_shrinks(tmp_path):
    res = SpaceReservation(str(tmp_path / f"{PREFIX}x"))
    assert res.hold(256 * KIB) == 256 * KIB
    assert _allocated(res.path) >= 256 * KIB
    assert res.hold(64 * KIB) == 64 * KIB
    assert os.path.getsize(res.path) == 64 * KIB
    res.release()
    assert not os.path.exists(res.path)


def test_too_small_to_be_worth_a_file(tmp_path):
    res = SpaceReservation(str(tmp_path / f"{PREFIX}x"))
    res.hold(256 * KIB)
    assert res.hold(4 * KIB) == 0
    assert not os.path.exists(res.path)


def test_unsupported_filesystem_reserves_nothing_and_never_retries(tmp_path, monkeypatch):
    calls = []

    def _no(fd, length):
        calls.append(length)
        raise OSError(errno.EOPNOTSUPP, "nope")

    monkeypatch.setattr(space_reserve, "_fallocate", _no)
    res = SpaceReservation(str(tmp_path / f"{PREFIX}x"))
    assert res.hold(256 * KIB) == 0
    assert not os.path.exists(res.path)
    assert res.hold(512 * KIB) == 0
    assert len(calls) == 1, "retried on a filesystem that cannot allocate"


def test_disk_full_keeps_what_is_held(tmp_path, monkeypatch):
    res = SpaceReservation(str(tmp_path / f"{PREFIX}x"))
    res.hold(64 * KIB)

    def _full(fd, length):
        os.ftruncate(fd, length)  # a partial extension before the failure
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(space_reserve, "_fallocate", _full)
    assert res.hold(1024 * KIB) == 64 * KIB
    assert os.path.getsize(res.path) == 64 * KIB


# ── the reserver ──────────────────────────────────────────


def test_holds_what_is_missing_minus_headroom(tmp_path):
    base = tmp_path / "games"
    (base / "game").mkdir(parents=True)
    r = SpaceReserver(str(tmp_path / "rec.json"))
    held = r.update("epic:g", str(base), str(base / "game"), total=200 * KIB, on_disk=50 * KIB)
    assert held == 142 * KIB
    path = reservation_path(str(base), "epic:g")
    assert os.path.getsize(path) == 142 * KIB
    assert json.loads((tmp_path / "rec.json").read_text()) == [path]

    assert r.update("epic:g", str(base), str(base / "game"), 200 * KIB, 190 * KIB) == 0
    assert not os.path.exists(path), "kept a reservation once the game was nearly on disk"


def test_never_inside_the_install_folder(tmp_path):
    r = SpaceReserver(str(tmp_path / "rec.json"))
    assert r.update("k", str(tmp_path), str(tmp_path), 500 * KIB, 0) == 0
    assert not any(p.name.startswith(PREFIX) for p in tmp_path.iterdir())


def test_held_in_the_base_before_the_folder_is_known(tmp_path):
    r = SpaceReserver(str(tmp_path / "rec.json"))
    assert r.update("amazon:g", str(tmp_path), "", 500 * KIB, 0) == 492 * KIB


def test_release_all_and_missing_base(tmp_path):
    r = SpaceReserver(str(tmp_path / "rec.json"))
    assert r.update("k", str(tmp_path / "nope"), "", 500 * KIB, 0) == 0
    r.update("a", str(tmp_path), "", 500 * KIB, 0)
    r.update("b", str(tmp_path), "", 500 * KIB, 0)
    r.release_all()
    assert not any(p.name.startswith(PREFIX) for p in tmp_path.iterdir())
    assert json.loads((tmp_path / "rec.json").read_text()) == []


def test_sweep_removes_only_our_recorded_files(tmp_path):
    ours = tmp_path / f"{PREFIX}epic_g"
    ours.write_bytes(b"x")
    theirs = tmp_path / "savegame.dat"
    theirs.write_bytes(b"keep")
    (tmp_path / "rec.json").write_text(json.dumps([str(ours), str(theirs), 42]))
    assert SpaceReserver(str(tmp_path / "rec.json")).sweep_stale() == 1
    assert not ours.exists()
    assert theirs.exists(), "a sweep deleted a file that was not a reservation"


def test_sweep_with_no_record(tmp_path):
    assert SpaceReserver(str(tmp_path / "rec.json")).sweep_stale() == 0


# ── the sampler decides when ──────────────────────────────


@pytest.mark.asyncio
async def test_no_reservation_before_the_cli_starts_writing(tmp_path):
    """The CLIs check free space themselves at start; a reservation made
    before that would make them refuse a game that fits."""
    (tmp_path / "game").mkdir()
    r = SpaceReserver(str(tmp_path / "rec.json"))
    s = DiskProgressSampler(interval_s=0, reserver=r)
    item = DownloadItem(
        store="gog", game_id="g", install_path=str(tmp_path), status="running",
        install_dir=str(tmp_path / "game"), install_total_bytes=500 * KIB,
    )
    await s.sample(item, now=1.0)
    assert r.held("gog:g") == 0
    item.progress = 1.0
    await s.sample(item, now=2.0)
    assert r.held("gog:g") > 0
    s.forget("gog:g")
    assert r.held("gog:g") == 0


@pytest.mark.asyncio
async def test_updates_and_unknown_sizes_reserve_nothing(tmp_path):
    r = SpaceReserver(str(tmp_path / "rec.json"))
    s = DiskProgressSampler(interval_s=0, reserver=r)
    upd = DownloadItem(store="gog", game_id="u", install_path=str(tmp_path), status="running",
                       is_update=True, total_bytes=500 * KIB, progress=5)
    await s.sample(upd, now=1.0)
    unknown = DownloadItem(store="gog", game_id="n", install_path=str(tmp_path), status="running", progress=5)
    await s.sample(unknown, now=1.0)
    assert r.held("gog:u") == 0 and r.held("gog:n") == 0


# ── through the download service ──────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["complete", "cancel", "pause"])
async def test_space_is_held_while_running_and_given_back(tmp_path, monkeypatch, ending):
    base = tmp_path / "games"
    base.mkdir()
    gate = asyncio.Event()
    reserved = asyncio.Event()

    async def _install(game_id, *_a, progress_cb=None, **_k):
        await progress_cb({"install_dir": str(base / game_id), "install_total_bytes": 500 * KIB})
        await progress_cb({"percentage": 5.0})
        reserved.set()
        await gate.wait()
        return InstallResult(success=True, install_path=str(base / game_id), game_id=game_id)

    bus = MagicMock()
    bus.emit = AsyncMock()
    store = MagicMock()
    store.install_game = AsyncMock(side_effect=_install)
    registry = MagicMock()
    registry.get_store.return_value = store
    svc = DownloadService(bus, registry, str(tmp_path / "queue.json"), launcher_path="")
    for name in ("build_installed_game", "pick_new_install_proton"):
        monkeypatch.setattr(f"unifideck.services.download.worker.{name}", AsyncMock(return_value={"id": "x"}))
    monkeypatch.setattr("unifideck.services.download.worker.stale_installs.reconcile_for_install", lambda *_a: None)
    svc._disk_sampler()._interval = 0

    svc._queue.append(DownloadItem(store="gog", game_id="g", install_path=str(base)))
    await svc._dispatch_items(await svc._pop_ready_items())
    await asyncio.wait_for(reserved.wait(), 5)
    path = reservation_path(str(base), "gog:g")
    assert _size(path) == 492 * KIB

    if ending == "complete":
        gate.set()
        await asyncio.wait_for(asyncio.gather(*list(svc._running_tasks.values())), 5)
    elif ending == "cancel":
        await svc.cancel("gog", "g")
    else:
        await svc.pause("gog", "g")
    assert not _exists(path), f"space still held after {ending}"


@pytest.mark.asyncio
async def test_service_start_sweeps_a_crash_leftover(tmp_path):
    left = tmp_path / f"{PREFIX}gog_g"
    left.write_bytes(b"x" * KIB)
    (tmp_path / "download_reservations.json").write_text(json.dumps([str(left)]))
    bus = MagicMock()
    bus.emit = AsyncMock()
    svc = DownloadService(bus, MagicMock(), str(tmp_path / "queue.json"), launcher_path="")
    await svc.start()
    await svc.stop()
    assert not left.exists()
