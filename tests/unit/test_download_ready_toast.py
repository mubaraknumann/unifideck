"""A finished install or update says so with a toast, once, when the game is
really ready: after the post-install prefix setup when there is one."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from unifideck.core.types import InstallResult
from unifideck.core.types.events import Events
from unifideck.services.download import DownloadService
from unifideck.services.download.models import DownloadItem


def _service(tmp_path, monkeypatch, *, success=True):
    bus = MagicMock()
    bus.emit = AsyncMock()
    result = InstallResult(success=success, install_path=str(tmp_path / "g"), game_id="g", error="" if success else "boom")
    store = MagicMock()
    store.install_game = AsyncMock(return_value=result)
    store.update_game = AsyncMock(return_value=result)
    registry = MagicMock()
    registry.get_store.return_value = store
    svc = DownloadService(bus, registry, str(tmp_path / "queue.json"), launcher_path="")
    monkeypatch.setattr("unifideck.services.download.worker.build_installed_game", AsyncMock(return_value={"id": "x"}))
    monkeypatch.setattr("unifideck.services.download.worker.pick_new_install_proton", AsyncMock())
    monkeypatch.setattr("unifideck.services.download.worker.stale_installs.reconcile_for_install", lambda *_a: None)
    return svc, bus


def _toasts(bus):
    return [
        c.kwargs for c in bus.emit.call_args_list
        if c.args and c.args[0] == Events.LAUNCHER_STAGE
    ]


async def _run(svc, item):
    svc._queue.append(item)
    items = await svc._pop_ready_items()
    await svc._dispatch_items(items)
    await asyncio.wait_for(asyncio.gather(*list(svc._running_tasks.values())), 5)


@pytest.mark.asyncio
async def test_install_toasts_ready_to_play(tmp_path, monkeypatch):
    svc, bus = _service(tmp_path, monkeypatch)
    await _run(svc, DownloadItem(store="gog", game_id="g", install_path=str(tmp_path), title="Among Us"))
    toasts = _toasts(bus)
    assert len(toasts) == 1
    assert toasts[0]["i18n_title_key"] == "toasts.header.game"
    assert toasts[0]["i18n_key"] == "toasts.installReady"
    assert toasts[0]["game_title"] == "Among Us"


@pytest.mark.asyncio
async def test_update_toasts_updated(tmp_path, monkeypatch):
    svc, bus = _service(tmp_path, monkeypatch)
    await _run(svc, DownloadItem(store="gog", game_id="g", install_path=str(tmp_path), title="G", is_update=True))
    assert [t["i18n_key"] for t in _toasts(bus)] == ["toasts.updateReady"]


@pytest.mark.asyncio
async def test_failed_install_does_not_toast_ready(tmp_path, monkeypatch):
    svc, bus = _service(tmp_path, monkeypatch, success=False)
    await _run(svc, DownloadItem(store="gog", game_id="g", install_path=str(tmp_path), title="G"))
    assert _toasts(bus) == []


@pytest.mark.asyncio
async def test_toast_waits_for_the_prefix_setup(tmp_path, monkeypatch):
    svc, bus = _service(tmp_path, monkeypatch)
    gate = asyncio.Event()
    started = asyncio.Event()

    async def _warmup(_item):
        started.set()
        await gate.wait()

    svc.set_prefix_warmup(_warmup)
    svc._queue.append(DownloadItem(store="gog", game_id="g", install_path=str(tmp_path), title="G"))
    await svc._dispatch_items(await svc._pop_ready_items())
    await asyncio.wait_for(started.wait(), 5)

    assert _toasts(bus) == [], "toasted while the game was still being set up"
    gate.set()
    await asyncio.wait_for(asyncio.gather(*list(svc._running_tasks.values())), 5)
    assert [t["i18n_key"] for t in _toasts(bus)] == ["toasts.installReady"]


@pytest.mark.asyncio
async def test_a_failing_bus_never_fails_the_install(tmp_path, monkeypatch):
    svc, bus = _service(tmp_path, monkeypatch)

    async def _emit(event, **_kw):
        if event == Events.LAUNCHER_STAGE:
            raise RuntimeError("bus down")

    bus.emit = AsyncMock(side_effect=_emit)
    await _run(svc, DownloadItem(store="gog", game_id="g", install_path=str(tmp_path), title="G"))
    assert [i.status for i in svc._finished] == ["complete"]
