"""Pause / resume / reorder / pause-all on the download queue.

These back the controls of Steam's own Downloads page, where our downloads are
shown as Steam rows (``src/lib/steam-bridge/steam-downloads``).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from unifideck.core.types import InstallResult
from unifideck.core.types.events import Events
from unifideck.services.download import DownloadService
from unifideck.services.download.models import DownloadItem


def _service(tmp_path, monkeypatch):
    """A service whose installs block until their game's gate is set."""
    bus = MagicMock()
    bus.emit = AsyncMock()
    started: dict[str, asyncio.Event] = {}
    gates: dict[str, asyncio.Event] = {}

    async def _install(game_id, *_args, progress_cb=None, **_kwargs):
        started.setdefault(game_id, asyncio.Event()).set()
        if progress_cb is not None:
            await progress_cb({"percentage": 40.0, "downloaded_bytes": 400, "total_bytes": 1000})
        await gates.setdefault(game_id, asyncio.Event()).wait()
        return InstallResult(success=True, install_path=str(tmp_path / game_id), game_id=game_id)

    store = MagicMock()
    store.install_game = AsyncMock(side_effect=_install)
    registry = MagicMock()
    registry.get_store.return_value = store
    svc = DownloadService(bus, registry, str(tmp_path / "queue.json"), launcher_path="")
    monkeypatch.setattr(
        "unifideck.services.download.worker.build_installed_game",
        AsyncMock(return_value={"id": "x"}),
    )
    monkeypatch.setattr("unifideck.services.download.worker.pick_new_install_proton", AsyncMock())
    monkeypatch.setattr(
        "unifideck.services.download.worker.stale_installs.reconcile_for_install",
        lambda *_a: None,
    )
    svc.started = started
    svc.gates = gates
    svc.store = store
    return svc, bus


def _queue(svc, tmp_path, game_id, store="gog"):
    svc._queue.append(DownloadItem(store=store, game_id=game_id, install_path=str(tmp_path / game_id)))


async def _tick(svc):
    items = await svc._pop_ready_items()
    if items:
        await svc._dispatch_items(items)
    return [i.game_id for i in items]


async def _started(svc, game_id):
    await asyncio.wait_for(svc.started.setdefault(game_id, asyncio.Event()).wait(), 5)


def _emitted(bus, event):
    return [c for c in bus.emit.call_args_list if c.args and c.args[0] == event]


async def _finish_all(svc):
    for key in list(svc._running_tasks):
        svc.gates.setdefault(key.split(":", 1)[1], asyncio.Event()).set()
    for gate in svc.gates.values():
        gate.set()
    await asyncio.wait_for(asyncio.gather(*list(svc._running_tasks.values()), return_exceptions=True), 5)


# ── pending items ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_paused_pending_item_is_skipped(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    _queue(svc, tmp_path, "b")

    assert (await svc.pause("gog", "a")).success
    assert await _tick(svc) == ["b"], "a paused item still started"
    assert svc._queue[0].game_id == "a"
    assert svc._queue[0].status == "paused"
    await _finish_all(svc)


@pytest.mark.asyncio
async def test_resume_lets_paused_item_start(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    await svc.pause("gog", "a")
    assert await _tick(svc) == []

    assert (await svc.resume("gog", "a")).success
    assert await _tick(svc) == ["a"]
    await _finish_all(svc)


@pytest.mark.asyncio
async def test_move_reorders_pending(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    for g in "abc":
        _queue(svc, tmp_path, g)

    assert (await svc.move("gog", "c", 0)).success
    assert [i.game_id for i in svc._queue] == ["c", "a", "b"]
    assert (await svc.move("gog", "c", 99)).success, "index is clamped"
    assert [i.game_id for i in svc._queue] == ["a", "b", "c"]
    assert (await svc.move("gog", "zzz", 0)).error == "not_found"


@pytest.mark.asyncio
async def test_unknown_item_is_not_found(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    assert (await svc.pause("gog", "nope")).error == "not_found"
    assert (await svc.resume("gog", "nope")).error == "not_found"


# ── running items ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_pause_running_requeues_without_cancel(tmp_path, monkeypatch):
    svc, bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    _queue(svc, tmp_path, "b")
    await _tick(svc)
    await _started(svc, "a")

    result = await svc.pause("gog", "a")

    assert result.success
    assert "gog:a" not in svc._running
    head = svc._queue[0]
    assert (head.game_id, head.status) == ("a", "paused")
    assert head.progress == 40.0, "progress was thrown away on pause"
    assert head.speed_mbps == 0.0
    assert svc._finished == [], "a paused install landed in the finished history"
    assert _emitted(bus, Events.DOWNLOAD_CANCELLED) == [], "pause looked like a cancel"
    assert await _tick(svc) == ["b"], "the next game did not take the freed slot"
    await _finish_all(svc)


@pytest.mark.asyncio
async def test_paused_install_resumes_by_reinstalling(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    await _tick(svc)
    await _started(svc, "a")
    await svc.pause("gog", "a")
    svc.started["a"] = asyncio.Event()

    await svc.resume("gog", "a")
    assert await _tick(svc) == ["a"]
    await _started(svc, "a")
    assert svc.store.install_game.await_count == 2, "resume must re-run the store CLI"
    svc.gates.setdefault("a", asyncio.Event()).set()
    await asyncio.wait_for(asyncio.gather(*list(svc._running_tasks.values())), 5)
    assert [i.status for i in svc._finished] == ["complete"]


@pytest.mark.asyncio
async def test_start_now_takes_the_slot_from_the_running_one(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    _queue(svc, tmp_path, "b")
    await _tick(svc)
    await _started(svc, "a")

    assert (await svc.resume("gog", "b", start_now=True)).success

    assert [(i.game_id, i.status) for i in svc._queue] == [("b", "queued"), ("a", "queued")]
    assert await _tick(svc) == ["b"]
    await _finish_all(svc)


@pytest.mark.asyncio
async def test_cancel_still_cancels(tmp_path, monkeypatch):
    """Pausing reuses the cancel path; a real cancel must stay a cancel."""
    svc, bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    await _tick(svc)
    await _started(svc, "a")

    await svc.cancel("gog", "a")

    assert svc._queue == []
    assert [i.status for i in svc._finished] == ["cancelled"]
    assert len(_emitted(bus, Events.DOWNLOAD_CANCELLED)) == 1


# ── pause all ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_pause_all_stops_everything_and_resume_all_restarts(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    _queue(svc, tmp_path, "b")
    await _tick(svc)
    await _started(svc, "a")

    await svc.pause_all()

    assert svc.suspended
    assert svc.get_queue()["suspended"] is True
    assert [(i.game_id, i.status) for i in svc._queue] == [("a", "queued"), ("b", "queued")]
    assert await _tick(svc) == [], "a download started while paused"

    await svc.resume_all()
    assert await _tick(svc) == ["a"], "pause-all must not leave items individually paused"
    await _finish_all(svc)


@pytest.mark.asyncio
async def test_pause_all_survives_restart(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    await svc.pause_all()
    await svc._save_queue()

    again, _bus2 = _service(tmp_path, monkeypatch)
    await again._load_queue()
    await again._load_control_state()

    assert again.suspended
    assert await _tick(again) == []
    await again.resume_all()
    third, _bus3 = _service(tmp_path, monkeypatch)
    await third._load_control_state()
    assert not third.suspended


@pytest.mark.asyncio
async def test_start_now_lifts_pause_all(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    _queue(svc, tmp_path, "b")
    await svc.pause_all()

    await svc.resume("gog", "b", start_now=True)

    assert not svc.suspended
    assert await _tick(svc) == ["b"]
    await _finish_all(svc)


@pytest.mark.asyncio
async def test_pause_all_with_empty_queue_still_refreshes_ui(tmp_path, monkeypatch):
    svc, bus = _service(tmp_path, monkeypatch)
    await svc.pause_all()
    assert _emitted(bus, Events.DOWNLOAD_QUEUED), "the UI was never told the queue paused"


@pytest.mark.asyncio
async def test_corrupt_state_file_means_not_paused(tmp_path, monkeypatch):
    (tmp_path / "download_state.json").write_text("{not json")
    svc, _bus = _service(tmp_path, monkeypatch)
    await svc._load_control_state()
    assert not svc.suspended


# ── what cannot pause ─────────────────────────────────────


@pytest.mark.asyncio
async def test_vendor_client_install_cannot_pause(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    await svc.add("ubisoft", "u1", str(tmp_path))
    item = svc._queue[0]
    assert item.to_dict()["can_pause"] is False
    assert (await svc.pause("ubisoft", "u1")).error == "not_pausable"


@pytest.mark.asyncio
async def test_prefix_setup_cannot_pause(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    await _tick(svc)
    await _started(svc, "a")
    svc._warming.add("gog:a")

    assert (await svc.pause("gog", "a")).error == "not_pausable"
    svc._warming.discard("gog:a")
    await _finish_all(svc)


def test_can_pause_in_payload():
    item = DownloadItem(store="epic", game_id="g", install_path="/x")
    assert item.to_dict()["can_pause"] is True
    item.download_phase = "preparing"
    assert item.to_dict()["can_pause"] is False
    assert DownloadItem.from_dict(item.to_dict()).game_id == "g", "can_pause broke from_dict"


# ── persistence ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_paused_status_survives_restart(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a")
    await svc.pause("gog", "a")

    again, _bus2 = _service(tmp_path, monkeypatch)
    await again._load_queue()
    assert [(i.game_id, i.status) for i in again._queue] == [("a", "paused")]
    assert await _tick(again) == []


@pytest.mark.asyncio
async def test_queued_item_carries_its_known_size(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "unifideck.services.download.service.validate_path",
        lambda *_a: __import__("unifideck.core.types", fromlist=["Result"]).Result(success=True),
    )
    await svc.add("gog", "sized", str(tmp_path), required_bytes=123_456)
    await svc.add("gog", "unsized", str(tmp_path))
    queued = {i["game_id"]: i for i in svc.get_queue()["queued"]}
    assert queued["sized"]["total_bytes"] == 123_456
    assert queued["unsized"]["total_bytes"] == 0


@pytest.mark.asyncio
async def test_queueing_a_paused_item_puts_it_last(tmp_path, monkeypatch):
    """Steam's "queue" on an Unscheduled row adds it to the end of Up Next."""
    svc, _bus = _service(tmp_path, monkeypatch)
    for g in "abc":
        _queue(svc, tmp_path, g)
    await svc.pause("gog", "a")

    await svc.resume("gog", "a")

    assert [(i.game_id, i.status) for i in svc._queue] == [
        ("b", "queued"), ("c", "queued"), ("a", "queued"),
    ]


@pytest.mark.asyncio
async def test_resuming_a_queued_item_keeps_its_place(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    for g in "abc":
        _queue(svc, tmp_path, g)
    await svc.resume("gog", "b")
    assert [i.game_id for i in svc._queue] == ["a", "b", "c"]


@pytest.mark.asyncio
async def test_pause_records_the_resume_base_for_remaining_work_stores(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    _queue(svc, tmp_path, "a", store="gog")
    await _tick(svc)
    await _started(svc, "a")

    await svc.pause("gog", "a")

    item = svc._queue[0]
    assert item.resume_base_percent == 40.0
    assert item.resume_base_bytes == 400


@pytest.mark.asyncio
async def test_itch_and_gamevault_cannot_pause(tmp_path, monkeypatch):
    svc, _bus = _service(tmp_path, monkeypatch)
    for store in ("itch", "gamevault"):
        _queue(svc, tmp_path, f"{store}1", store=store)
        assert (await svc.pause(store, f"{store}1")).error == "not_pausable"
        assert svc._queue[-1].to_dict()["can_pause"] is False
