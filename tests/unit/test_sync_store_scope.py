"""Per-store sync: scoped runs, images-only runs, and per-store progress.

The Quick Access store rows sync one store at a time ("Sync games",
"Sync images", "Replace all images") and show each store's own status.
Four things are pinned here:

1. **A scoped run must not cost the other stores anything.** It fetches
   only the stores it names, but ``SYNC_COMPLETE`` still carries the
   whole library — the shortcut reconcile writes shortcuts for every game
   it is handed — and ``stores_synced`` names only the fetched stores, so
   the stale sweep can never reach the others. Getting either half wrong
   deletes a library the user did not touch.
2. **An images-only run fetches nothing and sweeps nothing.**
3. **A partial run is never recorded as a full completed chain**, or the
   next whole-library sync would skip work it never did.
4. **The queue** (``core/sync_worker_mixin.py``): a request returns at
   once, a queued run waits for the previous run's whole chain, a run
   that raises does not strand the queue, and cancel drops everything.

The plan merge rules themselves are pinned in ``test_sync_queue.py``.
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest

from unifideck.core import sync_service as ss
from unifideck.core.sync_progress import SyncProgress
from unifideck.core.sync_queue import SyncPlan, sync_plan
from unifideck.core.sync_scope import (
    merge_scoped_libraries,
    normalize_stores,
    scope_of,
    scoped_games,
)
from unifideck.core.types import Events, Game
from unifideck.event_bus import EventBus


def _games(store: str, count: int) -> list[Game]:
    return [
        Game(app_id=0, store=store, store_game_id=f"{store}-{i}", title=f"{store} {i}")
        for i in range(count)
    ]


# ── scope helpers ───────────────────────────────────────


def test_normalize_stores_keeps_only_store_names():
    assert normalize_stores(["epic", "", 3, "gog"]) == frozenset({"epic", "gog"})


@pytest.mark.parametrize("raw", [None, "epic", b"epic", 5])
def test_normalize_stores_reads_anything_else_as_every_store(raw):
    assert normalize_stores(raw) is None


def test_normalize_stores_keeps_an_empty_list_empty():
    """An empty list names no stores — not the same as naming all of them."""
    assert normalize_stores([]) == frozenset()


def test_scope_of_defaults_to_every_store():
    assert scope_of(None) is None
    assert scope_of({}) is None
    assert scope_of({"fetched_stores": None}) is None
    assert scope_of({"fetched_stores": "epic"}) is None
    assert scope_of({"fetched_stores": ["epic"]}) == frozenset({"epic"})
    assert scope_of({"artwork_stores": ["gog"]}, "artwork_stores") == frozenset({"gog"})


def test_scoped_games_filters_to_the_payload_scope():
    games = _games("epic", 2) + _games("gog", 3)
    assert scoped_games(games, {"fetched_stores": ["gog"]}) == games[2:]
    assert scoped_games(games, {"artwork_stores": ["epic"]}, "artwork_stores") == games[:2]
    assert scoped_games(games, {}) is games


def test_merge_keeps_unfetched_stores_and_order():
    cached = {"epic": _games("epic", 2), "gog": _games("gog", 1)}
    fetched = {"gog": _games("gog", 4), "amazon": _games("amazon", 1)}
    merged = merge_scoped_libraries(cached, fetched)
    assert list(merged) == ["epic", "gog", "amazon"]
    assert merged["epic"] is cached["epic"]
    assert merged["gog"] is fetched["gog"]
    assert cached["gog"] != fetched["gog"]  # inputs untouched


# ── per-store progress rows ─────────────────────────────


def test_rows_queue_then_fetch_then_wait():
    p = SyncProgress()
    p.begin_stores(["epic", "gog"])
    assert {r["state"] for r in p.stores.values()} == {"queued"}
    p.start_store_sync("epic", 0, 2)
    assert p.stores["epic"]["state"] == "active"
    assert p.stores["gog"]["state"] == "queued"
    p.finish_store_fetch("epic", 12, None)
    assert p.stores["epic"] == {
        "state": "waiting", "phase": "games", "done": 12, "total": 12, "error": None,
    }


def test_failed_fetch_stays_failed_through_completion():
    p = SyncProgress()
    p.begin_stores(["epic", "gog"])
    p.finish_store_fetch("epic", 0, "timeout")
    p.finish_store_fetch("gog", 3, None)
    p.begin_store_phase("metadata", _games("gog", 3))
    assert p.stores["epic"]["state"] == "error"
    p.mark_complete()
    assert p.stores["epic"]["state"] == "error"
    assert p.stores["epic"]["error"] == "timeout"
    assert p.stores["gog"]["state"] == "done"


def test_images_only_rows_start_waiting():
    p = SyncProgress()
    p.begin_stores(["epic"], fetching=False)
    assert p.stores["epic"]["state"] == "waiting"


def test_rows_queue_only_the_stores_being_fetched():
    p = SyncProgress()
    p.begin_stores(["epic", "gog"], fetching={"gog"})
    assert p.stores["epic"]["state"] == "waiting"
    assert p.stores["gog"]["state"] == "queued"


@pytest.mark.asyncio
async def test_phase_ticks_each_store_to_its_own_total():
    p = SyncProgress()
    p.begin_stores(["epic", "gog", "amazon"])
    p.begin_store_phase("artwork", _games("epic", 2) + _games("gog", 1))
    assert p.stores["epic"]["total"] == 2
    # A store with nothing in this phase sits it out.
    assert p.stores["amazon"]["state"] == "waiting"
    await p.increment_artwork("e0", "epic")
    assert p.stores["epic"] == {
        "state": "active", "phase": "artwork", "done": 1, "total": 2, "error": None,
    }
    await p.increment_artwork("e1", "epic")
    assert p.stores["epic"]["state"] == "waiting"
    # Ticks without a store, or past the total, change nothing.
    await p.increment_artwork("x")
    await p.increment_artwork("e2", "epic")
    assert p.stores["epic"]["done"] == 2


def test_cancel_marks_unfinished_rows():
    p = SyncProgress()
    p.begin_stores(["epic"])
    p.mark_cancelled()
    assert p.stores["epic"]["state"] == "cancelled"


def test_rows_are_in_the_snapshot_as_copies():
    p = SyncProgress()
    p.begin_stores(["epic"])
    snap = p.to_dict()["stores"]
    snap["epic"]["state"] = "mutated"
    assert p.stores["epic"]["state"] == "queued"


# ── SyncService integration ─────────────────────────────


class _Store:
    def __init__(self, name: str, games: list[Game], available: bool = True) -> None:
        self.store_name = name
        self._games = games
        self._available = available
        self._cached_available = available
        self.fetches: list[bool] = []

    async def is_available(self) -> bool:
        return self._available

    async def get_library(self, force: bool = False) -> list[Game]:
        self.fetches.append(force)
        return list(self._games)


class _Registry:
    def __init__(self, *stores: _Store) -> None:
        self._stores = {s.store_name: s for s in stores}

    def all(self) -> list[_Store]:
        return list(self._stores.values())

    def available(self) -> list[_Store]:
        return [s for s in self._stores.values() if s._cached_available]

    def get_store(self, name: str) -> _Store | None:
        return self._stores.get(name)


@pytest.fixture
async def harness(monkeypatch, tmp_path):
    """A real SyncService over fake stores, its cache file in ``tmp_path``."""
    monkeypatch.setattr(
        ss.SyncService, "_get_library_cache_path",
        lambda self: tmp_path / "library_cache.json",
    )
    # The size warm-up a finished chain starts would outlive each test.
    monkeypatch.setattr(ss.SyncService, "_spawn_size_backfill", lambda self: None)
    epic = _Store("epic", _games("epic", 3))
    gog = _Store("gog", _games("gog", 2))
    bus = EventBus()
    events: dict[str, list[dict[str, Any]]] = {"started": [], "complete": []}

    async def _started(**kw: Any) -> None:
        events["started"].append(kw)

    async def _complete(**kw: Any) -> None:
        events["complete"].append(kw)

    bus.on(Events.SYNC_STARTED, _started)
    bus.on(Events.SYNC_COMPLETE, _complete)
    svc = ss.SyncService(_Registry(epic, gog), bus)
    # No post-sync services here, so no phase would ever report done; with
    # no phases registered each run finishes at its fetch. The queue tests
    # register phases themselves and report them done by hand.
    svc._registered_phases.clear()
    yield svc, epic, gog, events
    await svc.stop_worker()
    svc._tracker.abort("test teardown")


async def _run(svc: ss.SyncService, plan: SyncPlan) -> Any:
    """Queue ``plan`` and wait until its run has finalized."""
    return await asyncio.wait_for(await svc.submit(plan), 5)


def _one(store: str, *, fetch: Any = "force", art: Any = "missing") -> SyncPlan:
    return SyncPlan.for_stores([store], fetch=fetch, art=art)


@pytest.mark.asyncio
async def test_scoped_sync_fetches_one_store_and_keeps_the_rest(harness):
    svc, epic, gog, events = harness
    await svc.sync_all()
    assert len(epic.fetches) == len(gog.fetches) == 1
    gog._games = _games("gog", 5)

    await _run(svc, _one("gog"))

    assert len(epic.fetches) == 1, "epic must not be re-fetched"
    assert gog.fetches[-1] is True, "a named store bypasses its cache"
    done = events["complete"][-1]
    assert done["stores_synced"] == ["gog"], "only gog may be swept"
    assert done["fetched_stores"] == ["gog"]
    assert done["force_stores"] == ["gog"], "only gog's shortcuts are rewritten"
    assert done["is_force"] is False, "metadata fills in only what is missing"
    assert sorted(g.store for g in done["games"]).count("epic") == 3
    assert len(done["games"]) == 8
    assert events["started"][-1]["scope"] == "stores"
    assert svc.store_summary()["gog"]["count"] == 5
    assert svc.store_summary()["epic"]["count"] == 3


@pytest.mark.asyncio
async def test_full_sync_payload_covers_everything(harness):
    svc, epic, _gog, events = harness
    await svc.sync_all()
    done = events["complete"][-1]
    assert done["stores_synced"] == ["epic", "gog"]
    assert done["fetched_stores"] is None
    assert done["artwork_stores"] is None
    assert done["force_stores"] == []
    assert done["replace_art_stores"] == []
    assert done["is_force"] is False
    assert epic.fetches == [False], "Library Sync answers from the store cache"
    assert events["started"][-1]["scope"] == "all"


@pytest.mark.asyncio
async def test_images_only_fetches_nothing_and_sweeps_nothing(harness):
    svc, epic, gog, events = harness
    await svc.sync_all()

    await _run(svc, _one("epic", fetch="none", art="missing"))

    assert len(epic.fetches) == len(gog.fetches) == 1
    done = events["complete"][-1]
    assert done["stores_synced"] == []
    assert done["fetched_stores"] == []
    assert done["artwork_stores"] == ["epic"]
    assert done["replace_art_stores"] == [], "Sync images keeps existing art"
    assert done["fetch_artwork"] is True
    assert len(done["games"]) == 5
    # Never queued for a fetch; with no post-sync phases here the run
    # completes as soon as it is finalized.
    assert svc._progress.stores["epic"] == {
        "state": "done", "phase": "", "done": 0, "total": 0, "error": None,
    }


@pytest.mark.asyncio
async def test_replace_all_images_replaces_only_that_store(harness):
    svc, _epic, _gog, events = harness
    await svc.sync_all()

    await _run(svc, _one("epic", fetch="none", art="replace"))

    done = events["complete"][-1]
    assert done["replace_art_stores"] == ["epic"]
    assert done["artwork_stores"] == ["epic"]


@pytest.mark.asyncio
async def test_scoped_sync_of_an_unavailable_store_announces_nothing(harness):
    svc, _epic, gog, events = harness
    gog._available = False

    result = await _run(svc, _one("gog"))

    assert result.error == "stores_unavailable"
    assert events["started"] == []
    assert events["complete"] == []


@pytest.mark.asyncio
async def test_store_sync_times_are_stamped_and_persisted(harness):
    svc, _epic, _gog, _events = harness
    await _run(svc, _one("epic"))
    summary = svc.store_summary()
    assert summary["epic"]["synced_at"] is not None

    reloaded = ss.SyncService(svc._registry, EventBus())
    assert reloaded._store_sync_times == svc._store_sync_times


def _chain_recorded(svc: ss.SyncService) -> bool:
    return svc._generation.chain_is_redundant(
        frozenset(svc._all_games), sum(len(g) for g in svc._all_games.values()),
    )


@pytest.mark.asyncio
async def test_partial_run_is_not_recorded_as_a_full_chain(harness):
    svc, _epic, _gog, _events = harness
    await _run(svc, _one("epic", fetch="cached"))
    assert not _chain_recorded(svc)

    await svc.sync_all()
    assert _chain_recorded(svc)


@pytest.mark.asyncio
async def test_status_carries_rows_summary_and_queue(harness):
    svc, _epic, _gog, _events = harness
    status = svc.get_status()
    assert status["stores"] == {}
    assert status["store_summary"] == {}
    assert status["queued"] is None
    assert status["syncing"] is False


def test_malformed_sync_times_are_dropped():
    from unifideck.core.sync_cache_mixin import _deserialize_sync_times

    assert _deserialize_sync_times(None) == {}
    assert _deserialize_sync_times({"epic": 1.5, "gog": "x", "amazon": True}) == {
        "epic": 1.5,
    }


# ── queue: one run after another ────────────────────────


async def _until(condition: Any, timeout: float = 5.0) -> None:
    """Yield to the loop until ``condition()`` holds (or fail after timeout)."""
    async def _poll() -> None:
        while not condition():
            await asyncio.sleep(0.005)

    await asyncio.wait_for(_poll(), timeout)


async def _finish_chain(svc: ss.SyncService) -> None:
    """Report every post-sync phase done for the current run."""
    for phase in sorted(svc._registered_phases):
        await svc._on_post_sync_phase(
            phase=phase, active=False, run_id=svc._generation.run_id,
        )


@pytest.mark.asyncio
async def test_a_request_returns_before_its_run(harness):
    """An RPC never waits for a sync: it queues and returns."""
    svc, epic, _gog, _events = harness
    result = await svc.sync_stores(["epic"])
    assert result.success is True
    assert result.games == []
    await _until(lambda: len(epic.fetches) == 1)


@pytest.mark.asyncio
async def test_a_queued_store_waits_for_the_previous_run_to_fully_finish(harness):
    """The second store's fetch must not start while the first's chain runs.

    Starting it at the end of the first fetch made the second run's chain
    cancel the first's part-way, leaving the first store half done.
    """
    svc, epic, gog, _events = harness
    svc._registered_phases.update({"metadata", "artwork"})

    first = await svc.sync_stores(["epic"])
    assert first.restart_pending is False, "nothing queued: no wait"
    await _until(lambda: not svc._tracker.is_idle())  # epic's chain runs

    second = await svc.sync_stores(["gog"])
    assert second.restart_pending is True
    await asyncio.sleep(0.02)
    assert gog.fetches == [], "gog must wait for epic's chain"
    assert svc.queued_scope() == {"kind": "force", "stores": ["gog"]}
    assert svc.get_status()["syncing"] is True, "the poll must keep going"

    await _finish_chain(svc)
    await _until(lambda: len(gog.fetches) == 1)  # gog runs once epic is done
    await _until(lambda: not svc._tracker.is_idle())
    await _finish_chain(svc)
    assert svc.queued_scope() is None
    assert len(epic.fetches) == 1


@pytest.mark.asyncio
async def test_force_sync_queues_instead_of_bypassing(harness):
    """Force Sync used to take the lock directly; nothing ran what queued behind it."""
    svc, epic, gog, _events = harness
    svc._registered_phases.update({"metadata"})
    await svc.enqueue(sync_plan(force=True))
    await _until(lambda: not svc._tracker.is_idle())
    await svc.sync_stores(["gog"])

    await _finish_chain(svc)
    await _until(lambda: len(gog.fetches) == 2)
    assert epic.fetches == [True]
    await _until(lambda: not svc._tracker.is_idle())
    await _finish_chain(svc)


@pytest.mark.asyncio
async def test_a_run_that_raises_does_not_strand_the_queue(harness, monkeypatch):
    svc, _epic, gog, _events = harness
    calls = {"n": 0}
    real = svc._aggregate_results

    def _boom(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("finalize failed")
        return real(*args, **kwargs)

    monkeypatch.setattr(svc, "_aggregate_results", _boom)

    failed = await _run(svc, _one("epic"))
    assert failed.error == "sync_failed"
    assert svc._progress.status == "error"
    assert svc.get_status()["syncing"] is False, "the poll may stop"

    ok = await _run(svc, _one("gog"))
    assert ok.success is True
    assert len(gog.fetches) == 1


@pytest.mark.asyncio
async def test_cancel_drops_the_queue_and_releases_it(harness):
    svc, _epic, gog, _events = harness
    svc._registered_phases.update({"metadata", "artwork"})
    await svc.sync_stores(["epic"])
    await _until(lambda: not svc._tracker.is_idle())
    waiting = await svc.submit(_one("gog"))

    assert await svc.cancel() is True, "cancel reaches the post-sync chain"
    result = await asyncio.wait_for(waiting, 1)
    assert result.error == "cancelled"
    await asyncio.sleep(0.02)
    assert gog.fetches == [], "a cancelled queue does not run on"
    assert svc.queued_scope() is None
    assert svc._tracker.is_idle()
    assert await svc.cancel() is False, "nothing left to cancel"


@pytest.mark.asyncio
async def test_the_store_fetching_at_cancel_reads_cancelled_not_failed(harness):
    """Cancel interrupts the store being fetched; that is not the store failing.

    Recording the interrupted fetch as an error left that one row on "Sync
    failed" while every other row read "Cancelled".
    """
    svc, epic, gog, _events = harness
    started = asyncio.Event()

    async def _slow_library(force: bool = False) -> list[Game]:
        gog.fetches.append(force)
        started.set()
        await asyncio.sleep(60)
        return []

    gog.get_library = _slow_library  # type: ignore[method-assign]
    run = await svc.submit(sync_plan())
    await asyncio.wait_for(started.wait(), 5)

    assert await svc.cancel() is True
    result = await asyncio.wait_for(run, 5)

    assert result.error == "cancelled"
    rows = svc._progress.stores
    assert rows["gog"]["state"] == "cancelled"
    assert rows["gog"]["error"] is None
    assert rows["epic"]["state"] == "cancelled"
