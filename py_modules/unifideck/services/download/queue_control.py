"""services/download/queue_control.py — pause, resume, reorder, pause-all.

The controls Steam's own Downloads page offers, applied to our queue. The
frontend shows our downloads as rows on that page and routes the page's
actions here (see ``src/lib/steam-bridge/steam-downloads``).

Statuses this adds to the queue:

* ``"paused"``: a pending item the worker skips until it is resumed. Steam
  lists it under "Unscheduled".
* Pause-all (``_suspended``): the worker starts nothing. Steam's hero shows the
  head of the queue as paused. Persisted, like Steam's own pause.

Pausing a *running* install cancels its task, the same as a cancel, but the
item goes back into the queue instead of into the finished history. For the
stores in ``PAUSABLE_STORES`` the cancel keeps the partial data and the CLI
picks it up on the next run (legendary ``.resume``, gogdl ``.gogdl-resume``,
maxima ``.maxima-files``, Xodus's journal). nile re-verifies the files it
finds and skips the good ones; its percentage starts again from 0.

These cannot pause:

* itch and GameVault: their cancel path deletes the partial data;
* a vendor-client install (Ubisoft Connect, Battle.net: phase
  ``"manual"``): the vendor client owns the download;
* a game in its post-install prefix setup (phase ``"preparing"``): cancelling
  that abandons the setup, it does not pause it.

``DownloadItem.can_pause`` reports the same rule to the UI.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from unifideck.core.store_capabilities import RESUME_REPORTS_REMAINING_STORES
from unifideck.core.types import Result

from .persistence import _atomic_json_write

if TYPE_CHECKING:
    from unifideck.event_bus.event_bus import EventBus

    from .models import DownloadItem

logger = logging.getLogger(__name__)

STATUS_PAUSED = "paused"
STATUS_QUEUED = "queued"

# How long a pause waits for the running install to unwind. Same bound as a
# cancel: the CLI's process tree is signalled before any await, so the RPC can
# answer while the tree is still exiting.
_PAUSE_SETTLE_S = 3.0


def _key(item: DownloadItem) -> str:
    return f"{item.store}:{item.game_id}"


class _QueueControlMixin:
    """Pause / resume / reorder for :class:`DownloadService`."""

    _bus: EventBus
    _lock: asyncio.Lock
    _queue: list[DownloadItem]
    _running: dict[str, DownloadItem]
    _running_tasks: dict[str, asyncio.Task[Any]]
    _queue_file: str

    if TYPE_CHECKING:
        async def _save_queue(self) -> None: ...
        def _download_slots_used(self) -> int: ...
        def _can_start_now(self, item: DownloadItem) -> bool: ...

    # ── state ──────────────────────────────────────────────

    def _control_state(self) -> dict[str, Any]:
        """Per-host control state, created on first use (mixin-safe)."""
        state: dict[str, Any] | None = getattr(self, "_qc_state", None)
        if state is None:
            # ``pausing`` maps a running key to the status it goes back into
            # the queue with: "paused" (pause one) or "queued" (pause all).
            state = {"suspended": False, "pausing": {}}
            self._qc_state = state
        return state

    @property
    def suspended(self) -> bool:
        """True while pause-all is on."""
        return bool(self._control_state()["suspended"])

    def _state_file(self) -> str:
        return str(Path(self._queue_file).parent / "download_state.json")

    _held: bool = False

    async def _load_control_state(self) -> None:
        """Restore pause-all from disk. A bad file means "not paused"."""
        import json

        def _read() -> bool:
            try:
                data = json.loads(Path(self._state_file()).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return False
            return isinstance(data, dict) and data.get("suspended") is True

        self._control_state()["suspended"] = await asyncio.to_thread(_read)

    async def _save_control_state(self) -> None:
        data = {"suspended": self.suspended}
        try:
            await asyncio.to_thread(_atomic_json_write, self._state_file(), data)
        except Exception as e:
            logger.warning("[DownloadQueue] failed to save pause state: %s", e)

    # ── worker hooks ───────────────────────────────────────

    def _next_startable_index(self) -> int | None:
        """Index of the queue item the worker should start now, or None.

        Paused items are skipped. The first unpaused item is the only
        candidate (head-of-line, as before): if it may not start yet, nothing
        starts.
        """
        if self.suspended or self._held:
            return None
        for idx, item in enumerate(self._queue):
            if item.status == STATUS_PAUSED:
                continue
            return idx if self._can_start_now(item) else None
        return None

    def _pause_target(self, key: str) -> str | None:
        """The status a cancelled running install is re-queued with, if paused."""
        target: str | None = self._control_state()["pausing"].get(key)
        return target

    async def _requeue_paused(self, item: DownloadItem, key: str) -> None:
        """Put a paused running install back at the head of the queue.

        Called by the worker from its cancel handler, in place of marking the
        item cancelled. Progress is kept: the row shows how far it got.
        """
        target = self._control_state()["pausing"].pop(key, STATUS_PAUSED)
        item.status = target
        item.speed_mbps = 0.0
        item.disk_mbps = 0.0
        if item.store in RESUME_REPORTS_REMAINING_STORES:
            # The CLI will report over the remaining work only; remember
            # where this run stood so ``progress_apply`` can re-base it.
            item.resume_base_percent = item.progress
            item.resume_base_bytes = item.downloaded_bytes
        async with self._lock:
            self._running.pop(key, None)
            if all(_key(q) != key for q in self._queue):
                self._queue.insert(0, item)
        await self._save_queue()
        logger.info("[DownloadQueue] %s paused (%s)", key, target)
        await self._emit_queue_changed(item)

    async def _emit_queue_changed(self, item: DownloadItem) -> None:
        """Tell the frontend to re-read the queue.

        DOWNLOAD_QUEUED makes the frontend refetch without reading the payload,
        so a status change needs no event of its own.
        """
        if not self._bus:
            return
        from unifideck.core.types.events import Events

        await self._bus.emit(Events.DOWNLOAD_QUEUED, item=item.to_dict())

    # ── controls ───────────────────────────────────────────

    async def pause(self, store: str, game_id: str) -> Result:
        """Pause one download, running or pending."""
        key = f"{store}:{game_id}"
        running = self._running.get(key)
        if running is not None:
            if not running.can_pause(warming=self._is_warming(key)):
                return Result(success=False, error="not_pausable")
            await self._pause_running(key, STATUS_PAUSED)
            return Result(success=True)
        item = self._find_queued(key)
        if item is None:
            return Result(success=False, error="not_found")
        if not item.can_pause(warming=False):
            return Result(success=False, error="not_pausable")
        item.status = STATUS_PAUSED
        await self._save_queue()
        await self._emit_queue_changed(item)
        return Result(success=True)

    async def resume(self, store: str, game_id: str, start_now: bool = False) -> Result:
        """Resume a paused download. ``start_now`` also moves it to the front.

        Starting one now is what Steam does when its download button is
        pressed on a queued row: the running download steps back to the head
        of the queue (it is paused, not lost) and this one takes its place.
        Starting now also lifts pause-all, since the user asked for a download.
        """
        key = f"{store}:{game_id}"
        if key in self._running:
            if start_now and self.suspended:
                await self.resume_all()
            return Result(success=True)
        item = self._find_queued(key)
        if item is None:
            return Result(success=False, error="not_found")
        was_paused = item.status == STATUS_PAUSED
        item.status = STATUS_QUEUED
        if not start_now and was_paused:
            # Steam queues an Unscheduled item at the end of Up Next.
            async with self._lock:
                self._queue.remove(item)
                self._queue.append(item)
        if start_now:
            async with self._lock:
                self._queue.remove(item)
                self._queue.insert(0, item)
            await self._yield_slots_to(item)
            if self.suspended:
                self._control_state()["suspended"] = False
                await self._save_control_state()
        await self._save_queue()
        await self._emit_queue_changed(item)
        return Result(success=True)

    async def pause_all(self) -> Result:
        """Pause the whole queue. Running installs go back to its head."""
        self._control_state()["suspended"] = True
        await self._save_control_state()
        for key in list(self._running):
            item = self._running[key]
            if item.can_pause(warming=self._is_warming(key)):
                await self._pause_running(key, STATUS_QUEUED)
        await self._emit_any_change()
        return Result(success=True)

    def hold(self, held: bool) -> None:
        """Start nothing new while Unifideck is being replaced. Not saved: what
        was queued meanwhile starts with the next Unifideck."""
        self._held = held

    async def resume_all(self) -> Result:
        """Lift pause-all. Individually paused items stay paused."""
        self._control_state()["suspended"] = False
        await self._save_control_state()
        await self._emit_any_change()
        return Result(success=True)

    async def move(self, store: str, game_id: str, index: int) -> Result:
        """Move a pending item to ``index`` among the pending items."""
        key = f"{store}:{game_id}"
        async with self._lock:
            item = self._find_queued(key)
            if item is None:
                return Result(success=False, error="not_found")
            self._queue.remove(item)
            index = max(0, min(int(index), len(self._queue)))
            self._queue.insert(index, item)
        await self._save_queue()
        await self._emit_queue_changed(item)
        return Result(success=True)

    # ── helpers ────────────────────────────────────────────

    def _find_queued(self, key: str) -> DownloadItem | None:
        return next((q for q in self._queue if _key(q) == key), None)

    def _is_warming(self, key: str) -> bool:
        return key in (getattr(self, "_warming", None) or set())

    async def _pause_running(self, key: str, target: str) -> None:
        """Cancel a running install so the worker re-queues it as ``target``."""
        task = self._running_tasks.get(key)
        if task is None or task.done():
            return
        self._control_state()["pausing"][key] = target
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError, Exception):
            await asyncio.wait_for(asyncio.shield(task), _PAUSE_SETTLE_S)

    async def _yield_slots_to(self, item: DownloadItem) -> None:
        """Pause running downloads until ``item`` has a slot to start in."""
        max_concurrent = int(getattr(self, "_max_concurrent", 1))
        for key in list(self._running):
            if self._download_slots_used() < max_concurrent:
                return
            running = self._running.get(key)
            if running is None or running is item:
                continue
            if running.can_pause(warming=self._is_warming(key)):
                await self._pause_running(key, STATUS_QUEUED)
                # It went back to the head; keep ``item`` in front of it.
                async with self._lock:
                    if item in self._queue:
                        self._queue.remove(item)
                        self._queue.insert(0, item)

    async def _emit_any_change(self) -> None:
        """Refresh the frontend after a queue-wide change."""
        anchor = next(iter(self._running.values()), None) or (self._queue[0] if self._queue else None)
        if anchor is not None:
            await self._emit_queue_changed(anchor)
        elif self._bus:
            from unifideck.core.types.events import Events

            # Nothing queued: a bare refresh still has to reach the UI so the
            # pause button flips. DOWNLOAD_QUEUED with no item is ignored by
            # every consumer except the refetch.
            await self._bus.emit(Events.DOWNLOAD_QUEUED, item={})
