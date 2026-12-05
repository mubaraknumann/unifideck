"""The run lifecycle: when a sync run is really finished.

A run does not end when its fetch ends. After ``SYNC_COMPLETE`` the
post-sync chain (metadata → artwork → compat) works in the background
for minutes, and each registered phase reports done with a
``POST_SYNC_PHASE_CHANGED(active=False)`` carrying the run's ``run_id``.
The run is finished when every phase has reported, when the user
cancels, when the run fails, or when the watchdog gives up on it.

The tracker owns that decision for one run at a time, so every path
ends the same way: the watchdog is cancelled, the pending set is
cleared, and the run's ``on_end`` callback runs exactly once. The queue
worker waits on :meth:`RunTracker.wait_idle` before it starts the next
run, so a queued run never cancels the previous run's chain half-way.

This replaced three pieces of state on ``SyncService``
(``_post_sync_pending``, ``_chain_idle``, ``_watchdog_task``) that each
path updated by hand. Cancel forgot the watchdog, so a cancelled run's
watchdog later completed the *next* run; a finalize error left the run
open forever; and untagged phase-dones counted against whichever run
was current.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from .sync_generation import UNTAGGED_RUN_ID

logger = logging.getLogger(__name__)

Outcome = Literal["complete", "cancelled", "error"]


@dataclass(frozen=True)
class RunEnd:
    """How a run ended, handed to the ``on_end`` callback.

    Attributes:
        run_id: the run that ended.
        outcome: ``complete`` (every phase reported), ``cancelled`` (the
            user cancelled) or ``error`` (the run failed or stalled).
        partial: the run covered only part of the library's work.
        reason: why an ``error`` run ended, for the log.
    """

    run_id: int
    outcome: Outcome
    partial: bool = False
    reason: str = ""


class RunTracker:
    """Tracks the post-sync phases of the current run.

    Every method runs on the plugin's event loop. The phase-done handler
    that feeds :meth:`phase_done` must be ``async def`` for that reason:
    the event bus runs plain ``def`` handlers on a worker thread.
    """

    def __init__(
        self,
        on_end: Callable[[RunEnd], None],
        *,
        watchdog_seconds: float,
    ) -> None:
        """Create an idle tracker.

        Args:
            on_end: called once per run, on the loop, when it ends.
            watchdog_seconds: how long a run's phases may take before the
                tracker ends the run as ``error``.
        """
        self._on_end = on_end
        self._watchdog_seconds = watchdog_seconds
        self._run_id: int | None = None
        self._pending: set[str] = set()
        self._partial = False
        self._watchdog: asyncio.Task[None] | None = None
        self._idle = asyncio.Event()
        self._idle.set()

    @property
    def run_id(self) -> int | None:
        """The run being tracked, or ``None`` when idle."""
        return self._run_id

    @property
    def pending(self) -> frozenset[str]:
        """The phases that have not reported done yet."""
        return frozenset(self._pending)

    def is_idle(self) -> bool:
        """Whether no run's post-sync chain is in progress."""
        return self._run_id is None

    async def wait_idle(self) -> None:
        """Wait until the current run has ended (returns at once if idle)."""
        await self._idle.wait()

    def begin(
        self, run_id: int, phases: Iterable[str], *, partial: bool,
    ) -> None:
        """Start tracking ``run_id``'s post-sync chain.

        Called in finalize, before ``SYNC_COMPLETE`` is emitted, since a
        phase can report done during the emit. A run still open from
        before is ended as ``error`` first. With no phases the run ends
        as ``complete`` straight away.

        The watchdog is armed before the tracker is marked busy, so a
        failure after this point can never leave the queue waiting for
        a run that nothing will end.
        """
        if self._run_id is not None:
            self._end("error", reason="superseded by a newer run")
        self._run_id = run_id
        self._pending = set(phases)
        self._partial = partial
        if not self._pending:
            self._end("complete")
            return
        self._watchdog = asyncio.ensure_future(self._watch(run_id))
        self._idle.clear()

    def phase_done(self, run_id: int, phase: str) -> None:
        """Record that ``phase`` of ``run_id`` reported done.

        Only events tagged with the current run count. An untagged event
        (``run_id`` missing) or one from an older run is ignored: it
        cannot tell which run it belongs to, and counting it against the
        current one is how a stale batch used to complete a live run.
        """
        if run_id == UNTAGGED_RUN_ID or run_id != self._run_id:
            logger.debug(
                "[RunTracker] ignoring %s phase-done for run %s (current %s)",
                phase, run_id, self._run_id,
            )
            return
        self._pending.discard(phase)
        if not self._pending:
            self._end("complete")

    def cancel(self) -> None:
        """End the current run as cancelled (no-op when idle).

        Metadata and compat report nothing when the user cancels them, so
        the tracker cannot wait for their phase-done; it ends the run here.
        """
        if self._run_id is not None:
            self._end("cancelled")

    def abort(self, reason: str) -> None:
        """End the current run as failed (no-op when idle)."""
        if self._run_id is not None:
            self._end("error", reason=reason)

    async def _watch(self, run_id: int) -> None:
        """End ``run_id`` as failed if its phases never all report."""
        await asyncio.sleep(self._watchdog_seconds)
        if self._run_id != run_id:
            return
        logger.warning(
            "[RunTracker] run %s: phases %s never reported done after %ss "
            "— ending the run",
            run_id, sorted(self._pending), self._watchdog_seconds,
        )
        self._watchdog = None  # this task; do not cancel it in _end
        self._end("error", reason="post-sync phases timed out")

    def _end(self, outcome: Outcome, *, reason: str = "") -> None:
        """Close the current run and hand its outcome to ``on_end``."""
        run_id = self._run_id
        if run_id is None:
            return
        if self._watchdog is not None and not self._watchdog.done():
            self._watchdog.cancel()
        self._watchdog = None
        end = RunEnd(run_id, outcome, partial=self._partial, reason=reason)
        self._run_id = None
        self._pending = set()
        self._partial = False
        self._idle.set()
        if outcome == "error":
            logger.warning("[RunTracker] run %s ended: %s", run_id, reason)
        try:
            self._on_end(end)
        except Exception:
            logger.exception("[RunTracker] on_end for run %s raised", run_id)
