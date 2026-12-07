"""The sync queue and its worker, for :class:`SyncService`.

Every request becomes a :class:`~unifideck.core.sync_queue.SyncPlan` and
merges into the one plan waiting for the next run (per store, see
``core/sync_queue.py``). One background worker takes that plan whenever
the previous run has fully finished, post-sync chain included
(``core/sync_run_tracker.py``), and runs it.

Callers never wait for a run unless they ask to:

* :meth:`enqueue` returns at once. Every RPC and every background
  trigger (login, storefront close, refresh link, itch library-ready)
  uses it; none of them ever read a sync result.
* :meth:`submit` returns a future that resolves when the run serving
  the request has finalized. ``sync_all`` awaits it, which is what
  internal callers and tests use.

The queue this replaced made the first caller run every queued request
itself, so one RPC could block across several full runs, and Force Sync
bypassed it entirely, so nothing ever ran the requests that queued
behind a Force Sync.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import TYPE_CHECKING

from .sync_queue import SyncPlan
from .types import Events, SyncResult

if TYPE_CHECKING:
    from unifideck.core.sync_progress import SyncProgress
    from unifideck.core.sync_run_tracker import RunTracker
    from unifideck.event_bus import EventBus

logger = logging.getLogger(__name__)


class _SyncWorkerMixin:
    """Request queue + background worker for :class:`SyncService`."""

    # State provided by the host SyncService at runtime.
    _bus: EventBus
    _lock: asyncio.Lock
    _lock_acquired_at: float | None
    _cancel_event: asyncio.Event
    _progress: SyncProgress
    _tracker: RunTracker
    _current_store_task: asyncio.Task[object] | None

    if TYPE_CHECKING:
        async def _run_sync(self, plan: SyncPlan) -> SyncResult: ...

    def _init_queue(self) -> None:
        """Set up the empty queue; the worker starts on the first request."""
        # Guards ``_pending_plan`` / ``_pending_tickets`` only, never a
        # whole run, so a request never waits for the run in progress.
        self._request_lock = asyncio.Lock()
        self._pending_plan: SyncPlan | None = None
        self._pending_tickets: list[asyncio.Future[SyncResult]] = []
        self._work_ready = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        # True from the moment the worker takes a plan until its run
        # returns (fetch + finalize); the post-sync chain is the tracker's.
        self._running = False

    # ── Public entry points ─────────────────────────────────────────

    async def enqueue(self, plan: SyncPlan) -> SyncResult:
        """Queue ``plan`` and return at once.

        ``restart_pending`` is true when the request had to wait behind
        work already in progress. The result carries no games: the run
        has not happened yet.
        """
        busy = self.sync_busy()
        await self.submit(plan)
        if busy:
            held = (
                f"{time.monotonic() - self._lock_acquired_at:.1f}s"
                if self._lock_acquired_at is not None else "unknown"
            )
            logger.info(
                "[SyncService] sync request queued behind in-flight "
                "(source=%s, kind=%s, held=%s)",
                plan.source, plan.queued_view()["kind"], held,
            )
        return SyncResult(
            success=True, restart_pending=busy, source=plan.source,
        )

    async def submit(self, plan: SyncPlan) -> asyncio.Future[SyncResult]:
        """Queue ``plan``; the future resolves when its run has finalized.

        A plan merged into one already waiting shares that run's future.
        Cancel resolves it with ``error="cancelled"``. It never raises.
        """
        ticket: asyncio.Future[SyncResult] = (
            asyncio.get_running_loop().create_future()
        )
        async with self._request_lock:
            self._pending_plan = (
                plan if self._pending_plan is None
                else self._pending_plan.merge(plan)
            )
            self._pending_tickets.append(ticket)
        self._ensure_worker()
        self._work_ready.set()
        return ticket

    def sync_busy(self) -> bool:
        """Whether a run, its post-sync chain, or a queued plan is pending."""
        return (
            self._running
            or self._lock.locked()
            or not self._tracker.is_idle()
            or self._pending_plan is not None
        )

    def queued_scope(self) -> dict[str, object] | None:
        """The plan waiting for the next run, as the store rows read it."""
        plan = self._pending_plan
        return None if plan is None else plan.queued_view()

    async def cancel(self) -> bool:
        """Stop the run in progress and drop everything queued.

        Cooperative: the fetch loop checks ``_cancel_event`` between
        stores, and the post-sync services check ``progress.status``.
        The tracker ends the run's chain here rather than waiting for
        phase-done events that metadata and compat never send on cancel.

        Returns:
            ``False`` when nothing was running or queued.
        """
        if not self.sync_busy():
            return False
        async with self._request_lock:
            tickets = self._pending_tickets
            self._pending_plan = None
            self._pending_tickets = []
            self._work_ready.clear()
        _resolve(tickets, _cancelled())
        self._cancel_event.set()
        # Mark progress cancelled before the tracker ends the run, so the
        # post-sync loops see it and the end callback keeps the status.
        self._progress.mark_cancelled()
        self._tracker.cancel()
        # A cancel during the fetch has no tracked run yet; the progress
        # still has to leave the bus, or the reconcile service keeps
        # skipping its pass as if a sync were running.
        self._bus.set_sync_progress(None)
        current_task = self._current_store_task
        if current_task is not None and not current_task.done():
            current_task.cancel()
        await self._bus.emit(Events.SYNC_CANCELLED)
        logger.info("[SyncService] cancel requested")
        return True

    async def stop_worker(self) -> None:
        """Stop the background worker (plugin unload, tests)."""
        task = self._worker_task
        self._worker_task = None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    # ── Worker ──────────────────────────────────────────────────────

    def _ensure_worker(self) -> None:
        """Start the worker task if it is not running."""
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(
                self._worker_loop(), name="sync-worker",
            )

    async def _worker_loop(self) -> None:
        """Run queued plans one at a time, forever."""
        while True:
            await self._work_ready.wait()
            # The previous run's chain must finish first: starting the
            # next run early cancelled the chain half-way, so the first
            # store's metadata and artwork never finished. The tracker's
            # watchdog bounds this wait.
            await self._tracker.wait_idle()
            async with self._request_lock:
                plan, tickets = self._pending_plan, self._pending_tickets
                self._pending_plan, self._pending_tickets = None, []
                self._work_ready.clear()
            if plan is None:
                continue
            result = await self._execute(plan)
            _resolve(tickets, result)

    async def _execute(self, plan: SyncPlan) -> SyncResult:
        """Run one plan under the sync lock. Never raises."""
        logger.info(
            "[SyncService] starting sync (sources=%s, kind=%s)",
            ",".join(plan.sources), plan.queued_view()["kind"],
        )
        self._running = True
        try:
            async with self._lock:
                self._lock_acquired_at = time.monotonic()
                try:
                    result = await self._run_sync(plan)
                finally:
                    self._lock_acquired_at = None
        except Exception:
            logger.exception("[SyncService] sync run failed")
            self._end_failed_run("sync run failed")
            result = SyncResult(
                success=False, error="sync_failed", source=plan.source,
            )
        finally:
            self._running = False
        result.source = plan.source
        return result

    def _end_failed_run(self, reason: str) -> None:
        """Leave no trace of a run that raised: progress ends, queue moves on.

        If the run got as far as finalize, the tracker owns it and its
        end callback clears the progress. Otherwise the progress tracker
        is still mid-run, which kept ``syncing`` true forever.
        """
        if not self._tracker.is_idle():
            self._tracker.abort(reason)
            return
        self._progress.mark_error(reason)
        self._bus.set_sync_progress(None)


def _cancelled() -> SyncResult:
    """The result a cancelled request resolves with."""
    return SyncResult(success=False, error="cancelled")


def _resolve(
    tickets: list[asyncio.Future[SyncResult]], result: SyncResult,
) -> None:
    """Resolve every still-open ticket with ``result``."""
    for ticket in tickets:
        if not ticket.done():
            ticket.set_result(result)
