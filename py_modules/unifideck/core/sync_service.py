"""Multi-store library sync orchestrator.

``SyncService`` walks every registered store, calls its
``get_library`` method, deduplicates the combined output, and
emits bus events at every stage so the frontend can render a
progress bar + per-store status.

This module holds construction, ``sync_all`` and the bus event
handlers. The request queue, its background worker and ``cancel`` live
in ``_SyncWorkerMixin`` (``sync_worker_mixin.py``); the plan each run
executes in ``core/sync_queue.py``; when a run has really finished in
``core/sync_run_tracker.py``. The per-run execution lives in
``_SyncRunMixin`` (``sync_run_mixin.py``), library-cache persistence in
``_SyncCacheMixin`` (``sync_cache_mixin.py``), read-only queries in
``_SyncQueriesMixin``, result aggregation in ``_SyncResultsMixin``,
and the per-store entry points in ``_SyncScopeMixin``, split for the
550-LOC volumetry cap.

State retained across sync passes:

* ``_all_games``       — per-store deduplicated library;
* ``_last_sync_time``  — wall-clock timestamp;
* ``_current_store``   — for progress display;
* ``_lock``            — one run's fetch + finalize at a time;
* ``_cancel_event``    — cooperative cancel signal.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from unifideck.event_bus import EventBus
from unifideck.stores import StoreRegistry

from .sync_cache_mixin import _SyncCacheMixin
from .sync_finalize_mixin import POST_SYNC_WATCHDOG_SECONDS, _SyncFinalizeMixin
from .sync_generation import run_id_of
from .sync_queries_mixin import _SyncQueriesMixin
from .sync_queue import sync_plan
from .sync_results_mixin import _SyncResultsMixin
from .sync_run_mixin import _SyncRunMixin
from .sync_run_tracker import RunTracker
from .sync_scope_mixin import _SyncScopeMixin
from .sync_worker_mixin import _SyncWorkerMixin
from .types import Events, Game, SyncResult

if TYPE_CHECKING:
    from unifideck.config import ConfigManager
    from unifideck.core.cache_manager import CacheManager

logger = logging.getLogger(__name__)

# Cooldown defaults — 5 seconds matches staging. Users can override
# via ``sync.cooldown_seconds`` in config.
DEFAULT_COOLDOWN_SECONDS = 5
DEFAULT_COOLDOWN_MS = DEFAULT_COOLDOWN_SECONDS * 1000

class SyncService(
    _SyncCacheMixin, _SyncRunMixin, _SyncFinalizeMixin,
    _SyncQueriesMixin, _SyncResultsMixin, _SyncScopeMixin, _SyncWorkerMixin,
):
    """Multi-store library sync orchestrator: one run at a time.

    Composes the queue and worker (``_SyncWorkerMixin``), the run loop
    (``_SyncRunMixin``), post-sync finalize (``_SyncFinalizeMixin``),
    cache persistence (``_SyncCacheMixin``), read-only queries
    (``_SyncQueriesMixin``), result aggregation (``_SyncResultsMixin``)
    and the per-store entry points (``_SyncScopeMixin``). The split is
    purely about file size.
    """

    def __init__(
        self,
        registry: StoreRegistry,
        bus: EventBus,
        config: ConfigManager | None = None,
        launcher_path: str = "",
        cache: CacheManager | None = None,
    ) -> None:
        """Initialise with the store registry + event bus + optional config.

        Lock + cancel event are constructed eagerly so ``sync_all``
        can be called immediately after construction without an init
        pass.

        Args:
            registry: ``StoreRegistry`` to enumerate available stores.
            bus: event bus for status / progress events.
            config: optional ``ConfigManager`` (tracked-stores list).
            launcher_path: absolute path to ``bin/unifideck-launcher``;
                combined with the game title to produce a stable
                Steam-shortcut AppID via ``generate_app_id``. Invariant
                across install / uninstall, which ShortcutService and
                ArtworkService both rely on.
            cache: optional ``CacheManager``. When provided, a snapshot
                is taken at sync start and restored on cancel —
                protects caches from partial writes on mid-sync abort.
        """
        self._registry = registry
        self._bus = bus
        self._config = config
        self._cache = cache
        # Read once at construction — the value is small enough that a
        # re-read at every sync is overkill; restart to pick up changes.
        self._cooldown_ms = self._resolve_cooldown_ms()
        self._launcher_path = launcher_path
        self._lock = asyncio.Lock()
        # ``time.monotonic()`` timestamp of the last ``self._lock``
        # acquisition, ``None`` while free. Lets ``enqueue`` report how
        # long an in-flight sync has been running when a new request
        # queues behind it — the single fact that distinguishes a merely
        # slow sync from a permanently wedged lock (UD-013).
        self._lock_acquired_at: float | None = None
        self._init_queue()
        self._cancel_event = asyncio.Event()
        self._all_games: dict[str, list[Game]] = {}
        self._last_sync_time: float | None = None
        # Per-store "last fetched cleanly" stamps for the store rows.
        self._store_sync_times: dict[str, float] = {}
        self._load_library_cache()
        self._current_store: str | None = None
        self._init_progress_tracking()
        self._subscribe_events()

    def _init_progress_tracking(self) -> None:
        """Set up the per-run progress tracker + post-sync phase state."""
        # Per-sync-run progress tracker, consumed by the frontend's
        # 500ms polling loop via ``get_sync_progress → to_dict()``.
        from unifideck.core.sync_progress import SyncProgress
        self._progress = SyncProgress()
        # Run ids + last-completed-chain bookkeeping. Kept in its own
        # module because both facts need real explanation; see
        # ``core/sync_generation.py`` for the measured race they fix.
        from unifideck.core.sync_generation import SyncGeneration
        self._generation = SyncGeneration()
        # Phases that post-sync services register; each run is complete
        # only once every one of them reports done. Always-on phases are
        # pre-listed; others register at bootstrap.
        self._registered_phases: set[str] = {"artwork", "metadata"}
        # When a run has really finished (post-sync chain included); the
        # queue worker waits on it before starting the next run.
        self._tracker = RunTracker(
            self._on_run_end, watchdog_seconds=POST_SYNC_WATCHDOG_SECONDS,
        )
        # In-flight per-store fetch task, held so :meth:`cancel` can
        # interrupt a slow ``store.get_library()`` mid-await.
        self._current_store_task: (
            asyncio.Task[tuple[list[Game], str | None]] | None
        ) = None
        # Snapshot of every CacheManager store, captured at
        # ``_setup_sync`` time and consumed on cancel.
        self._cache_snapshot: dict[str, dict[str, Any]] | None = None

    def _subscribe_events(self) -> None:
        """Wire the bus handlers that keep ``_all_games`` live."""
        self._bus.on(
            Events.POST_SYNC_PHASE_CHANGED, self._on_post_sync_phase,
        )
        # Keep ``_all_games`` in sync with shortcut install-state flips
        # so the GOG tab + detail-page UI work immediately after
        # install/uninstall (without waiting for the next full sync).
        # ``mark_installed``/``mark_uninstalled`` preserve the appid, so
        # we only touch ``installed`` / ``exe_path`` / ``install_path``.
        self._bus.on(
            Events.SHORTCUT_INSTALL_STATE_CHANGED,
            self._on_shortcut_install_state_changed,
        )
        self._subscribe_grouping_refresh()
        self._subscribe_store_library_ready()

    async def sync_all(
        self,
        *,
        force: bool = False,
        fetch_artwork: bool = True,
        resync_artwork: bool = False,
        source: str = "manual",
        stores: Iterable[str] | None = None,
    ) -> SyncResult:
        """Queue a sync and wait until the run serving it has finalized.

        For internal callers and tests that want the result. Every RPC
        and background trigger uses :meth:`enqueue` instead, which
        returns at once.

        Args:
            force: bypass each store's own library cache.
            fetch_artwork: when ``False``, download no artwork.
            resync_artwork: download every artwork kind again,
                overwriting what is on disk.
            source: provenance — ``"manual"`` (default), ``"auth:<store>"``,
                ``"refresh:<store>"``, ``"library_ready:<store>"``.
            stores: limit the run to these stores (``None`` = every
                store); see ``core/sync_queue.py``.

        Returns:
            The ``SyncResult`` of the run that served this request
            (``error="cancelled"`` when it was cancelled first).
        """
        ticket = await self.submit(sync_plan(
            force=force, fetch_artwork=fetch_artwork,
            resync_artwork=resync_artwork, source=source, stores=stores,
        ))
        return await ticket

    def _resolve_cooldown_ms(self) -> int:
        """Read ``sync.cooldown_seconds`` from config, default 5s.

        Called once at init — small enough that re-reading at every
        sync is overhead without benefit. Users who change the config
        must restart the plugin to pick up the new value.
        """
        if self._config is None:
            return DEFAULT_COOLDOWN_MS
        try:
            seconds = self._config.get(
                "sync.cooldown_seconds", DEFAULT_COOLDOWN_SECONDS,
            )
            ms = int(float(seconds) * 1000)
        except (TypeError, ValueError):
            return DEFAULT_COOLDOWN_MS
        return max(ms, 0)

    def register_post_sync_phase(self, phase: str) -> None:
        """Declare that a post-sync service will emit ``phase``-done events.

        Called by services at bootstrap (e.g. ``CompatibilityService``
        registering ``"proton_meta"``). The run tracker waits for every
        registered phase, so a run only completes once every registered
        service has reported done. Without this, a service whose phase hadn't been
        pre-declared would be ignored and the bar would race to
        "complete" before it finished.
        """
        self._registered_phases.add(phase)

    async def _on_post_sync_phase(self, **kwargs: Any) -> None:
        """Hand a phase-done event to the run tracker.

        ``async`` on purpose: the event bus runs plain ``def`` handlers on
        a worker thread, where ending a run (an ``asyncio.Event`` set, the
        size warm-up's ``create_task``) is unsafe or fails outright. That
        is why the post-sync size warm-up never started before.
        """
        if bool(kwargs.get("active", True)):
            return
        phase = str(kwargs.get("phase") or "")
        if phase == "artwork":
            self._progress.artwork_synced = int(kwargs.get("total", 0) or 0)
        self._tracker.phase_done(run_id_of(kwargs), phase)

    def resume_size_backfill(self) -> None:
        """Restart an interrupted size warm-up at plugin boot.

        The walk is an asyncio task inside the plugin's own process, and that
        process is restarted independently of Steam and of ``plugin_loader``
        — including in the most likely moment of all: right after a sync,
        when the user restarts Steam so new shortcuts and artwork load.

        Nothing is lost when that happens (every resolved size is flushed to
        ``game_sizes.json`` as it lands, so at most the two in-flight lookups
        are discarded), but without this the *remaining* games would sit
        un-warmed until the next sync. Re-running here makes the warm-up
        eventually-complete across any number of restarts.

        Safe to call unconditionally: the walk skips games that already have
        a cached size, so once the library is warm this costs one pass over
        the in-memory list and zero network calls.
        """
        if not self._all_games:
            return
        self._spawn_size_backfill()

    def _spawn_size_backfill(self) -> None:
        """Warm the download-size cache once every post-sync phase is done.

        "Space Required" is looked up lazily per game and each lookup is a
        live store call, so an un-warmed cache means a multi-second gap on
        the App-Details page — every game, the first time it is opened.

        Deliberately started HERE rather than at SYNC_COMPLETE: the metadata
        / artwork / compat phases are all network-bound and already serialise
        against each other, so starting a fourth walk alongside them would
        just contend for the same bandwidth and store rate limits. By this
        point the progress bar has hit 100% and the pipeline is idle.

        Fire-and-forget and fully guarded — this is an optimisation, and it
        must never be able to fail a sync that has already succeeded.
        """
        try:
            from unifideck.services import size_backfill
            games = [g for games in self._all_games.values() for g in games]
            size_backfill.spawn(
                self._registry, games, self._size_cache_path(),
            )
        except Exception as e:  # pragma: no cover - defensive
            logger.debug("[SyncService] size backfill not started: %s", e)

    def _size_cache_path(self) -> str:
        """Path to the persistent download-size cache (in the data dir).

        Mirrors ``SyncRPCMixin._size_cache_path`` — both must resolve to the
        same file or the warm-up would fill a cache nothing reads.
        """
        data_dir = "~/.local/share/unifideck"
        cfg = self._config
        if cfg is not None:
            with contextlib.suppress(Exception):
                data_dir = (
                    cfg.get("paths.data_dir", None)
                    or cfg.get("data_dir", data_dir)
                    or data_dir
                )
        return str(Path(data_dir).expanduser() / "game_sizes.json")

    async def _on_shortcut_install_state_changed(self, **kwargs: Any) -> None:
        """Flip the in-memory Game record's installed state.

        Emitted by ShortcutService.mark_installed / mark_uninstalled
        whenever a shortcut's install state flips. We mirror the change
        into ``_all_games`` (preserving ``app_id`` — the launcher-
        anchored id stays valid) and persist so a Decky reload doesn't
        drop it. Lookup is strict ``(store, store_game_id)``.
        """
        store = kwargs.get("store")
        store_game_id = kwargs.get("store_game_id")
        installed = kwargs.get("installed")
        if (
            not isinstance(store, str)
            or not isinstance(store_game_id, str)
            or not isinstance(installed, bool)
        ):
            return
        exe_path = kwargs.get("exe_path", "") or ""
        install_path = kwargs.get("install_path", "") or ""

        async with self._lock:
            target: Game | None = None
            for game in self._all_games.get(store, []):
                if game.store_game_id == store_game_id:
                    target = game
                    break
            if target is None:
                logger.warning(
                    "[SyncService] %s:%s state-change ignored — no "
                    "matching record in _all_games",
                    store, store_game_id,
                )
                return
            target.installed = installed
            target.exe_path = exe_path if installed else ""
            target.install_path = install_path if installed else ""
            self._save_library_cache()
        logger.info(
            "[SyncService] flipped installed=%s for %s:%s (app_id=%s)",
            installed, store, store_game_id, target.app_id,
        )
