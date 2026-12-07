"""Post-sync finalize mixin for :class:`SyncService`.

Extracted from ``core/sync_run_mixin.py`` (2026-07-12, UD-006) to keep
that file under the 550-LOC volumetry cap. Owns the tail of a sync run:
persisting state, handing the run to the run tracker
(``core/sync_run_tracker.py``), and emitting SYNC_COMPLETE /
LIBRARY_SYNC_COMPLETED.

The per-run fetch loop, setup, and cancellation handling stay in
``_SyncRunMixin``; construction and bus handlers stay in ``SyncService``.
All consumed state + sibling-mixin methods are declared as
``TYPE_CHECKING`` annotations — the host provides them at runtime.
"""
from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from .sync_queue import ResolvedRun
from .sync_scope import scoped_games
from .types import Events, Game, SyncResult

if TYPE_CHECKING:
    from collections.abc import Iterable

    from unifideck.core.sync_generation import SyncGeneration
    from unifideck.core.sync_progress import SyncProgress
    from unifideck.core.sync_run_tracker import RunEnd, RunTracker
    from unifideck.event_bus import EventBus
    from unifideck.stores import StoreRegistry

logger = logging.getLogger(__name__)

# How long a run's post-sync phases may take before the run tracker ends
# it. Real syncs of 1000+ games spend 15-30 minutes in the
# metadata-enrichment phase, so this is generous on purpose; it only
# catches pathological stuck states (a phase task killed before it could
# report done).
POST_SYNC_WATCHDOG_SECONDS = 1800


class _SyncFinalizeMixin:
    """Post-sync finalization for :class:`SyncService`."""

    # State provided by the host SyncService at runtime.
    _registry: StoreRegistry
    _bus: EventBus
    _all_games: dict[str, list[Game]]
    _last_sync_time: float | None
    _progress: SyncProgress
    _registered_phases: set[str]
    _generation: SyncGeneration
    _tracker: RunTracker
    _cache_snapshot: dict[str, dict[str, Any]] | None

    if TYPE_CHECKING:
        # Sibling-mixin methods composed onto the host SyncService.
        def _save_library_cache(self) -> None: ...
        def _populate_app_ids(
            self, libraries: dict[str, list[Game]],
        ) -> None: ...
        def _aggregate_results(
            self,
            libraries: dict[str, list[Game]],
            errors: dict[str, str],
            duration_ms: int,
            total: int,
        ) -> SyncResult: ...
        def _record_store_sync_times(
            self, fetched: Iterable[str], errors: dict[str, str],
        ) -> None: ...
        def _spawn_size_backfill(self) -> None: ...

    def _adopt_libraries(
        self, libraries: dict[str, list[Game]], errors: dict[str, str],
    ) -> None:
        """Give this run's games their app ids and make them the library."""
        self._populate_app_ids(libraries)
        self._all_games = self._with_unanswered_stores(libraries, errors)

    def _with_unanswered_stores(
        self, libraries: dict[str, list[Game]], errors: dict[str, str],
    ) -> dict[str, list[Game]]:
        """This run's libraries, plus the installed games of every registered
        store that gave no answer: unavailable so never fetched (signed out
        too), or failed with nothing. The rest of such a store's library is
        dropped; its installed games stay listed as installed, as their
        shortcuts already do (``shortcut/events._sweepable_stores``). A store
        that answered with an empty library is still taken at its word.
        """
        registered = {store.store_name for store in self._registry.all()}
        kept: dict[str, list[Game]] = {}
        for name, games in self._all_games.items():
            if name not in registered:
                continue
            if name in libraries and not (name in errors and not libraries[name]):
                continue
            installed = [game for game in games if game.installed]
            if installed:
                kept[name] = installed
        if kept:
            logger.info(
                "[SyncService] keeping the installed games of stores with no answer: %s",
                ", ".join(f"{name} ({len(games)})" for name, games in sorted(kept.items())),
            )
        return {**libraries, **kept}

    async def _finalize_sync(
        self,
        libraries: dict[str, list[Game]],
        errors: dict[str, str],
        total: int,
        started: float,
        *,
        run: ResolvedRun,
    ) -> SyncResult:
        """Compute duration, dedup, persist state, emit SYNC_COMPLETE.

        Args:
            libraries: always the whole library; ``run.fetched`` is the
                part this run fetched.
            run: what the run covered and asked for, per store
                (``core/sync_queue.py``).

        Side effects: updates ``self._all_games`` and
        ``self._last_sync_time``; hands the run to the run tracker.
        """
        duration_ms = int((time.monotonic() - started) * 1000)
        fetched = tuple(name for name in libraries if name in run.fetched)
        self._adopt_libraries(libraries, errors)
        total_games = sum(len(g) for g in libraries.values())
        self._progress.set_library_totals(total_games)
        skip_chain = self._chain_is_redundant(libraries, total_games, run)
        # _aggregate_results (via _maybe_annotate_duplicate_groups) mutates
        # the Game objects backing `libraries`/`self._all_games` in place
        # (dedupe_group_id, edition_label). The cache save in `_persist_run`
        # MUST come after it, not before — saving first persisted the
        # pre-annotation state, so a Decky/plugin restart reloaded stale
        # unannotated games from disk even though the just-finished sync's
        # in-memory RPC responses were correct until the next restart
        # silently lost the annotation.
        result = self._aggregate_results(libraries, errors, duration_ms, total)
        payload = _complete_payload(run, fetched, errors, skip_chain)
        self._start_artwork_progress(run, result.games, payload)
        self._persist_run(fetched, errors)
        # Tracked before the emit: a phase can report done during it.
        self._start_tracking(self._generation.run_id, partial=run.is_partial)
        await self._emit_complete(
            result, libraries, duration_ms, total_games, payload,
        )
        # Successful finalize — release the snapshot so the GC can
        # reclaim it before the post-sync phases fill caches afresh.
        self._cache_snapshot = None
        return result

    def _persist_run(self, fetched: tuple[str, ...], errors: dict[str, str]) -> None:
        """Stamp the run and save the library cache."""
        self._last_sync_time = time.time()
        self._record_store_sync_times(fetched, errors)
        self._save_library_cache()

    def _start_tracking(self, run_id: int, *, partial: bool) -> None:
        """Hand ``run_id``'s post-sync chain to the run tracker."""
        self._tracker.begin(run_id, self._registered_phases, partial=partial)

    def _on_run_end(self, end: RunEnd) -> None:
        """What happens once a run has really finished (tracker callback).

        Only a run whose every phase reported done counts as complete.
        Only a complete, full run is recorded as a completed chain:
        recording a cancelled one let the next identical sync skip the
        artwork it never fetched (thirteen Ubisoft games with none), and
        a partial run skipped the other stores' games entirely.
        """
        if end.outcome == "complete" and self._progress.status != "cancelled":
            self._progress.mark_complete()
            self._spawn_size_backfill()
            if not end.partial:
                self._generation.record_chain_complete(
                    frozenset(self._all_games.keys()),
                    sum(len(g) for g in self._all_games.values()),
                )
        elif end.outcome == "error":
            self._progress.mark_error(end.reason)
        self._bus.set_sync_progress(None)

    def _chain_is_redundant(
        self,
        libraries: dict[str, list[Game]],
        total_games: int,
        run: ResolvedRun,
    ) -> bool:
        """Whether the post-sync chain would repeat the last completed one.

        Logging into six stores back to back produced seven syncs, each
        re-running metadata → artwork → compat over the whole cumulative
        library. The seventh covered exactly the store set and game count
        of the sixth and reconciled ``added=0 removed=0``; its chain was
        pure waste. This is the gate that skips that case.

        A force fetch or an artwork replace never skips: both exist
        precisely to redo work the caches would otherwise short-circuit.
        """
        if run.fetch_force or run.art_replace:
            return False
        stores = frozenset(libraries.keys())
        redundant = self._generation.chain_is_redundant(stores, total_games)
        if redundant:
            logger.info(
                "[SyncService] post-sync chain skipped — %d games across "
                "%d store(s), unchanged since the last completed chain",
                total_games, len(stores),
            )
        return redundant

    def _start_artwork_progress(
        self, run: ResolvedRun, games: list[Game], payload: dict[str, Any],
    ) -> None:
        """Point the progress bar at the artwork phase when the run has one."""
        if run.artwork_stores:
            self._progress.start_artwork(
                len(scoped_games(games, payload, "artwork_stores")),
            )

    async def _emit_complete(
        self,
        result: SyncResult,
        libraries: dict[str, list[Game]],
        duration_ms: int,
        total_games: int,
        payload: dict[str, Any],
    ) -> None:
        """Emit SYNC_COMPLETE (UI + post-sync chain) and LIBRARY_SYNC_COMPLETED."""
        errors = payload["errors"]
        await self._bus.emit(
            Events.SYNC_COMPLETE,
            games=result.games,
            duration_ms=duration_ms,
            # Generation tag. Every post-sync module forwards the whole
            # SYNC_COMPLETE payload as ``sync_kwargs`` on its phase-done
            # event, so putting it here is what lets the run tracker tell
            # a live phase-done from a superseded run's.
            run_id=self._generation.run_id,
            **payload,
        )
        await self._bus.emit(
            Events.LIBRARY_SYNC_COMPLETED,
            duration_ms=duration_ms,
            game_count=total_games,
            store_count=len(libraries),
            errors=dict(errors),
        )


def _complete_payload(
    run: ResolvedRun,
    fetched: tuple[str, ...],
    errors: dict[str, str],
    skip_chain: bool,
) -> dict[str, Any]:
    """The per-store part of the SYNC_COMPLETE payload.

    ``core/sync_scope.py`` documents each scope key and which phase
    reads it.
    """
    return {
        # Every store this run actually fetched, errored or not.
        # ``ShortcutService`` subtracts ``errors`` from this to decide
        # whose stale shortcuts it may sweep, so the two must stay
        # consistent — see ``shortcut/events._sweepable_stores``.
        #
        # A ``registered_stores`` key used to ride along here so the
        # reconcile could sweep a store that never answered. It was
        # removed rather than left unread: keeping it would invite the
        # next reader to re-adopt a rule that deleted a signed-out
        # store's entire library (audit §3.5, finding B).
        #
        # ``games`` is always the whole library; only the fetched stores
        # are named here, so the other stores' shortcuts are kept.
        "stores_synced": list(fetched),
        "errors": errors,
        "fetch_artwork": bool(run.artwork_stores),
        # Metadata and compat refresh every entry only when every store
        # they work through was force-fetched.
        "is_force": run.is_force,
        # "Nothing changed since the last completed chain" — each of
        # metadata / artwork / compat then reports its phase done
        # without doing the work. Reconcile still runs regardless:
        # install-state flips change what belongs in shortcuts.vdf
        # without changing the store set or the game count.
        "skip_chain": skip_chain,
        "fetched_stores": run.scope(run.fetched),
        "artwork_stores": run.scope(run.artwork_stores),
        "replace_art_stores": sorted(run.art_replace),
        "force_stores": sorted(run.fetch_force),
    }
