"""Regression: a queued sync request logs how long the lock has been held.

UD-013: after a store login, both auto-sync-on-login (``request_auth_sync``)
and a manual "Sync" click appeared to silently do nothing until a full Steam
restart. The suspected mechanism is ``SyncService._lock`` getting wedged
forever by a stuck handler inside an ``EventBus.emit`` fan-out (see
``tests/event_bus/test_event_bus.py`` for that fix) — every subsequent
request then queues behind a lock that never releases. ``enqueue`` logs
"queued behind in-flight" whenever a request finds work in progress, with
how long the lock has been held: the one fact that distinguishes a merely
slow legitimate sync from a permanently stuck one.
"""
from __future__ import annotations

import asyncio

import pytest

from unifideck.core.sync_progress import SyncProgress
from unifideck.core.sync_queue import StoreIntent, SyncPlan, sync_plan
from unifideck.core.sync_run_tracker import RunTracker
from unifideck.core.sync_service import SyncService
from unifideck.core.types import SyncResult


class _Bus:
    def set_sync_progress(self, _value: object) -> None:
        return None

    async def emit(self, *_a: object, **_k: object) -> None:
        return None


def _bare_service() -> SyncService:
    """A ``SyncService`` with only the state the queue touches.

    Bypasses ``__init__`` (which needs a real ``StoreRegistry``/``EventBus``)
    so this stays a focused unit test of the queue's lock bookkeeping.
    """
    svc = SyncService.__new__(SyncService)
    svc._bus = _Bus()  # type: ignore[assignment]
    svc._lock = asyncio.Lock()
    svc._lock_acquired_at = None
    svc._cancel_event = asyncio.Event()
    svc._current_store_task = None
    svc._progress = SyncProgress()
    svc._tracker = RunTracker(lambda _end: None, watchdog_seconds=60)
    svc._init_queue()
    return svc


@pytest.mark.asyncio
async def test_queued_request_logs_held_duration(caplog, monkeypatch):
    svc = _bare_service()
    release_hold = asyncio.Event()

    async def _fake_run_sync(_plan: SyncPlan) -> SyncResult:
        await release_hold.wait()
        return SyncResult(success=True, games=[], count=0, duration_ms=0)

    monkeypatch.setattr(svc, "_run_sync", _fake_run_sync)

    first = await svc.submit(sync_plan(source="manual"))
    # Let the worker actually take the lock before the second request
    # queues behind it.
    for _ in range(100):
        if svc._lock.locked():
            break
        await asyncio.sleep(0.01)
    assert svc._lock.locked()
    assert svc._lock_acquired_at is not None

    await asyncio.sleep(0.2)
    with caplog.at_level("INFO"):
        result = await svc.enqueue(sync_plan(source="auth:gog"))
    assert result.restart_pending is True

    release_hold.set()
    await first
    await svc.stop_worker()

    queued_logs = [
        r.message for r in caplog.records if "queued behind in-flight" in r.message
    ]
    assert len(queued_logs) == 1
    assert "held=" in queued_logs[0]
    assert "held=unknown" not in queued_logs[0]


@pytest.mark.asyncio
async def test_lock_acquired_at_clears_after_release():
    svc = _bare_service()

    async def _fast_run_sync(_plan: SyncPlan) -> SyncResult:
        assert svc._lock_acquired_at is not None
        return SyncResult(success=True, games=[], count=0, duration_ms=0)

    svc._run_sync = _fast_run_sync  # type: ignore[method-assign]
    await (await svc.submit(sync_plan()))
    await svc.stop_worker()
    assert svc._lock_acquired_at is None
    assert not svc._lock.locked()


async def test_request_auth_sync_covers_only_the_signed_in_store() -> None:
    """Signing into one store must not re-run every other store's sync."""
    svc = SyncService.__new__(SyncService)
    seen: list[SyncPlan] = []

    async def fake_enqueue(plan: SyncPlan) -> SyncResult:
        seen.append(plan)
        return SyncResult(success=True)

    svc.enqueue = fake_enqueue  # type: ignore[method-assign]
    await svc.request_auth_sync("gog")
    assert [p.source for p in seen] == ["auth:gog"]
    assert seen[0].everyone.is_empty
    assert dict(seen[0].stores) == {"gog": StoreIntent("cached", "missing")}
