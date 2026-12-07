"""The run tracker ends every run exactly once, whatever path it takes.

It replaced three pieces of state on ``SyncService`` that each path
updated by hand. Measured failures it closes:

* cancel never cancelled the watchdog, so a cancelled run's watchdog
  fired thirty minutes later and completed the *next* run;
* a finalize error left the run open, so the queue never moved again;
* untagged phase-done events counted against whichever run was live.
"""
from __future__ import annotations

import asyncio

import pytest

from unifideck.core.sync_run_tracker import RunEnd, RunTracker


def _tracker(watchdog: float = 60) -> tuple[RunTracker, list[RunEnd]]:
    ends: list[RunEnd] = []
    return RunTracker(ends.append, watchdog_seconds=watchdog), ends


@pytest.mark.asyncio
async def test_a_run_completes_when_every_phase_reports():
    tracker, ends = _tracker()
    tracker.begin(1, {"metadata", "artwork"}, partial=False)
    assert not tracker.is_idle()

    tracker.phase_done(1, "metadata")
    assert ends == []
    tracker.phase_done(1, "artwork")

    assert tracker.is_idle()
    assert ends == [RunEnd(1, "complete", partial=False)]
    await asyncio.wait_for(tracker.wait_idle(), 1)


@pytest.mark.asyncio
async def test_untagged_and_stale_phase_dones_are_ignored():
    tracker, ends = _tracker()
    tracker.begin(2, {"artwork"}, partial=False)

    tracker.phase_done(-1, "artwork")  # untagged
    tracker.phase_done(1, "artwork")   # a superseded run's
    assert ends == []
    assert tracker.pending == {"artwork"}
    tracker.abort("teardown")


@pytest.mark.asyncio
async def test_no_phases_completes_at_once():
    tracker, ends = _tracker()
    tracker.begin(1, set(), partial=True)
    assert tracker.is_idle()
    assert ends == [RunEnd(1, "complete", partial=True)]


@pytest.mark.asyncio
async def test_cancel_ends_the_run_and_its_watchdog():
    tracker, ends = _tracker(watchdog=0.05)
    tracker.begin(1, {"metadata"}, partial=False)

    tracker.cancel()
    await asyncio.sleep(0.1)  # the watchdog would have fired by now

    assert ends == [RunEnd(1, "cancelled", partial=False)]
    assert tracker.is_idle()


@pytest.mark.asyncio
async def test_a_stale_watchdog_cannot_end_the_next_run():
    tracker, ends = _tracker(watchdog=0.05)
    tracker.begin(1, {"metadata"}, partial=False)
    tracker.cancel()
    tracker.begin(2, {"metadata"}, partial=False)

    await asyncio.sleep(0.03)
    assert tracker.run_id == 2, "run 1's watchdog was cancelled with it"
    tracker.phase_done(2, "metadata")
    assert [e.outcome for e in ends] == ["cancelled", "complete"]


@pytest.mark.asyncio
async def test_the_watchdog_ends_a_run_whose_phases_never_report():
    tracker, ends = _tracker(watchdog=0.02)
    tracker.begin(1, {"metadata"}, partial=False)

    await asyncio.wait_for(tracker.wait_idle(), 1)

    assert ends[0].run_id == 1
    assert ends[0].outcome == "error"
    assert "timed out" in ends[0].reason


@pytest.mark.asyncio
async def test_abort_ends_a_failed_run_once():
    tracker, ends = _tracker()
    tracker.begin(1, {"metadata"}, partial=False)

    tracker.abort("finalize failed")
    tracker.abort("again")
    tracker.cancel()
    tracker.phase_done(1, "metadata")

    assert ends == [RunEnd(1, "error", partial=False, reason="finalize failed")]


@pytest.mark.asyncio
async def test_a_run_left_open_is_ended_before_the_next_begins():
    tracker, ends = _tracker()
    tracker.begin(1, {"metadata"}, partial=False)
    tracker.begin(2, {"metadata"}, partial=False)

    assert ends[0].run_id == 1
    assert ends[0].outcome == "error"
    assert tracker.run_id == 2
    tracker.abort("teardown")


@pytest.mark.asyncio
async def test_an_on_end_that_raises_still_leaves_the_tracker_idle():
    def _boom(_end: RunEnd) -> None:
        raise RuntimeError("callback failed")

    tracker = RunTracker(_boom, watchdog_seconds=60)
    tracker.begin(1, {"metadata"}, partial=False)
    tracker.phase_done(1, "metadata")
    assert tracker.is_idle()
