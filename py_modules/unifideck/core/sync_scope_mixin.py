"""Per-store sync entry points and scope helpers for :class:`SyncService`.

The Quick Access store rows sync one store at a time ("Sync games",
"Sync images", "Replace all images") and show each store's own status.
This mixin owns that surface:

* the entry points that turn a request into a
  :class:`~unifideck.core.sync_queue.SyncPlan` and queue it without
  waiting (:meth:`sync_stores`, :meth:`resync_artwork`,
  :meth:`request_auth_sync`, the ``STORE_LIBRARY_READY`` handler);
* the scope helpers the run loop calls: which available stores a run
  covers, and which library it hands to finalize;
* the per-store summary ``get_status`` reports while nothing is running
  (game count + when the store last synced).

Scoping rules live in ``core/sync_scope.py`` and ``core/sync_queue.py``;
the queue itself in ``core/sync_worker_mixin.py``. Split out of
``sync_service.py`` / ``sync_run_mixin.py`` for the 550-LOC cap; all
consumed state is declared as ``TYPE_CHECKING`` annotations, provided by
the host at runtime.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from .sync_availability import refresh_store_availability
from .sync_queue import Art, Fetch, ResolvedRun, SyncPlan
from .sync_scope import merge_scoped_libraries, normalize_stores
from .types import Events, Game, SyncResult

if TYPE_CHECKING:
    from unifideck.event_bus import EventBus
    from unifideck.stores import StoreRegistry
    from unifideck.stores.shared.store_base import StoreBase

logger = logging.getLogger(__name__)


class _SyncScopeMixin:
    """Per-store sync entry points and status for :class:`SyncService`."""

    # State provided by the host SyncService at runtime.
    _registry: StoreRegistry
    _all_games: dict[str, list[Game]]
    _last_sync_time: float | None
    _store_sync_times: dict[str, float]
    _bus: EventBus

    if TYPE_CHECKING:
        async def enqueue(self, plan: SyncPlan) -> SyncResult: ...

    def _subscribe_store_library_ready(self) -> None:
        """Sync again when a store finishes a read a sync stopped waiting for."""
        self._bus.on(Events.STORE_LIBRARY_READY, self._on_store_library_ready)

    async def _on_store_library_ready(self, **kwargs: Any) -> None:
        """Queue that store's sync and return; the queue never blocks."""
        store = str(kwargs.get("store") or "")
        logger.info("[SyncService] %s library ready — queueing a sync", store)
        # That store only: the others had nothing new to fetch.
        await self.enqueue(_one_store_or_all(store, f"library_ready:{store}"))

    async def sync_stores(
        self, stores: Iterable[Any] | None = None, *, source: str = "manual",
    ) -> SyncResult:
        """Queue a fresh library fetch for ``stores`` (``None`` = every store).

        A force fetch (each store bypasses its own library cache) since
        the user asked for it by name, plus the games' missing artwork.
        """
        return await self.enqueue(_plan(
            stores, fetch="force", art="missing", source=source,
        ))

    async def resync_artwork(
        self,
        stores: Iterable[Any] | None = None,
        *,
        replace: bool = False,
        source: str = "manual",
    ) -> SyncResult:
        """Queue an artwork pass for ``stores``' games (``None`` = every store).

        Fetches no library: the games come from the last sync. Without
        ``replace`` only the kinds a game lacks are downloaded; with it
        every kind is downloaded again, overwriting what is on disk,
        including images the user set by hand.
        """
        return await self.enqueue(_plan(
            stores, fetch="none",
            art="replace" if replace else "missing", source=source,
        ))

    async def request_auth_sync(self, store: str) -> SyncResult:
        """Queue the sync that follows a store sign-in.

        Covers the signed-in store only; a full sync flipped every other
        row to queued. Never dropped: it waits behind any run in progress.
        """
        return await self.enqueue(_one_store_or_all(store, f"auth:{store}"))

    async def _available_in_scope(
        self, stores: frozenset[str] | None,
    ) -> list[StoreBase]:
        """Refresh availability and return the available stores in scope."""
        await refresh_store_availability(self._registry)
        available_stores = [
            s for s in self._registry.available()
            if stores is None or s.store_name in stores
        ]
        store_names = {s.store_name for s in available_stores}
        # Surface stores excluded from this sync. A dropped store never
        # reaches its per-store "fetched N games" log, so without this a
        # silently-skipped store (e.g. GOG after a transient availability
        # probe blip) looks identical to "0 games" in an all-green log
        # (UD-005).
        dropped = [
            s.store_name
            for s in self._registry.all()
            if s.store_name not in store_names
            and (stores is None or s.store_name in stores)
        ]
        if dropped:
            logger.warning(
                "[SyncService] stores excluded from sync "
                "(not available): %s",
                dropped,
            )
        return available_stores

    def _library_for_run(
        self, fetched: dict[str, list[Game]], run: ResolvedRun,
    ) -> dict[str, list[Game]]:
        """The whole library this run hands to finalize.

        A full sync replaces the library with what it fetched, exactly
        as before scoping existed. Any narrower run keeps every store it
        did not fetch at its last-known library.
        """
        if run.replaces_library:
            return fetched
        return merge_scoped_libraries(self._all_games, fetched)

    def _record_store_sync_times(
        self, fetched: Iterable[str], errors: dict[str, str],
    ) -> None:
        """Stamp every store that this run fetched cleanly."""
        now = time.time()
        for name in fetched:
            if name not in errors:
                self._store_sync_times[name] = now

    def store_summary(self) -> dict[str, dict[str, Any]]:
        """Per-store ``{count, synced_at}`` for the store rows.

        ``synced_at`` falls back to the last whole-library sync for a
        store that has no stamp of its own (a cache written before
        per-store stamps existed).
        """
        return {
            name: {
                "count": len(games),
                "synced_at": self._store_sync_times.get(
                    name, self._last_sync_time,
                ),
            }
            for name, games in self._all_games.items()
        }



def _plan(
    stores: Iterable[Any] | None, *, fetch: Fetch, art: Art, source: str,
) -> SyncPlan:
    """A plan for ``stores``, or for every store when ``stores`` is ``None``."""
    names = normalize_stores(stores)
    if names is None:
        return SyncPlan.for_everyone(fetch=fetch, art=art, source=source)
    return SyncPlan.for_stores(names, fetch=fetch, art=art, source=source)


def _one_store_or_all(store: str, source: str) -> SyncPlan:
    """A cached fetch + missing art for ``store`` (every store if blank)."""
    return _plan(
        [store] if store else None, fetch="cached", art="missing",
        source=source,
    )
