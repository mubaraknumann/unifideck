"""``STORE_LIBRARY_READY`` queues a sync and returns at once.

A store whose library read outlived the per-store cap (itch.io with a large
library) answers ``None`` so the sync keeps its shortcuts, then emits this
event when the read finishes. The handler must not await the sync itself:
the bus awaits async handlers, so a full sync inside one would hold the
emit for minutes. It queues a plan for that store only.
"""
from __future__ import annotations

import asyncio
from typing import Any

from unifideck.core.sync_queue import StoreIntent, SyncPlan
from unifideck.core.sync_service import SyncService
from unifideck.core.types import Events, SyncResult


class _Bus:
    def __init__(self) -> None:
        self.handlers: dict[str, Any] = {}

    def on(self, event: Events, handler: Any) -> None:
        self.handlers[str(event)] = handler


async def test_library_ready_queues_a_sync_without_awaiting_it() -> None:
    svc = SyncService.__new__(SyncService)
    svc._bus = _Bus()  # type: ignore[assignment]
    plans: list[SyncPlan] = []

    async def fake_enqueue(plan: SyncPlan) -> SyncResult:
        plans.append(plan)
        return SyncResult(success=True, restart_pending=True)

    svc.enqueue = fake_enqueue  # type: ignore[method-assign]
    svc._subscribe_store_library_ready()
    handler = svc._bus.handlers[str(Events.STORE_LIBRARY_READY)]  # type: ignore[attr-defined]

    await asyncio.wait_for(handler(store="itch"), 1)

    assert [p.source for p in plans] == ["library_ready:itch"]
    # That store only, not a sync of every store.
    assert plans[0].everyone.is_empty
    assert dict(plans[0].stores) == {"itch": StoreIntent("cached", "missing")}
