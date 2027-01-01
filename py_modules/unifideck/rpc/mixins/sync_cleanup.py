"""Full-cleanup RPC machinery for :class:`SyncRPCMixin`.

Extracted from ``rpc/mixins/sync.py`` to keep that file under the
550-LOC volumetry cap. Holds the "Delete all Unifideck data" flow —
shortcut removal, grid-artwork wipe, store sign-out, credential
deletion, and cache clearing — plus the small static helpers that
collect the Unifideck-owned app_id set from the persisted shortcut
state. ``SyncRPCMixin`` mixes this in, so the public RPC surface
(``perform_full_cleanup``) is unchanged.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from unifideck.core import cleanup_sweeps
from unifideck.core.cleanup_scope import CleanupScope
from unifideck.core.compat_bridge import to_unsigned
from unifideck.rpc.mixins.cleanup_finalize import _CleanupFinalizeMixin
from unifideck.services import full_cleanup
from unifideck.services.shortcut.store_removal import remove_store_shortcuts

from ._storage_paths import _size_cache_file

logger = logging.getLogger(__name__)

class CleanupRPCMixin(_CleanupFinalizeMixin):
    """"Delete all Unifideck data" flow + its app_id collectors."""

    services: Any
    cache: Any
    registry: Any
    # Consumed by ``_CleanupFinalizeMixin``; the concrete Plugin provides
    # both (``SyncRPCMixin`` declares ``sync_service``, ``self.bus.emit`` is
    # the established RPC-layer emit path).
    sync_service: Any
    bus: Any

    async def scan_orphaned_shortcuts(self) -> dict[str, Any]:
        """Detect orphaned Unifideck shortcuts for the frontend to sweep.

        Reads ``shortcuts.vdf`` (read-only — never rewrites it) and
        classifies each entry via
        :func:`unifideck.services.shortcut.orphan_scan.scan_orphans`:

        * ``delete`` — ``Exe`` is our launcher but ``LaunchOptions`` has no
          resolvable ``"<store>:<game_id>"`` (Type A, unrecoverable). The
          frontend removes these live via ``SteamClient.Apps.RemoveShortcut``
          (no Steam restart needed).
        * ``recover`` — valid id but a missing/foreign ``Exe`` (Type B). Not
          fixable here (the frontend has no ``SetShortcutExe``); reported for
          logging. The next library sync's reconcile restores the target
          (in-library) or sweeps it (out-of-library).

        The backend deliberately does NOT write ``shortcuts.vdf`` — a disk
        write would clobber Steam's in-memory shortcut set and reintroduce a
        restart requirement. Returns the raw data dict; the RPC wrapper adds
        the envelope.
        """
        from unifideck.services.shortcut.orphan_scan import scan_orphans

        shortcut_svc = getattr(self.services, "shortcut", None)
        if shortcut_svc is None:
            raise RuntimeError("shortcut service unavailable")

        await shortcut_svc._load_shortcuts()
        shortcuts = getattr(shortcut_svc, "_shortcuts", None) or {}
        root = (
            shortcuts.get("shortcuts") if isinstance(shortcuts, dict) else {}
        )
        launcher_path = getattr(shortcut_svc, "_launcher_path", "") or ""

        result = scan_orphans(root, launcher_path)
        logger.info(
            "[orphan-scan] %d to delete, %d to recover",
            len(result["delete"]), len(result["recover"]),
        )
        # ``scan_orphans`` is typed ``dict[str, list[dict[str, Any]]]``; the RPC
        # response also carries the launcher path (a ``str``), so widen into a
        # fresh ``dict[str, Any]`` rather than mutating the narrow scan result.
        payload: dict[str, Any] = dict(result)
        payload["launcher_path"] = launcher_path
        return payload

    async def confirm_live_shortcuts(self, app_ids: list[int]) -> dict[str, Any]:
        """Take Steam's own list of shortcuts, once per Steam UI start.

        See :mod:`unifideck.services.shortcut.live_check`. The library is
        left out while a sync runs, since it is being replaced.
        """
        from unifideck.services.shortcut.live_check import confirm_live

        shortcut_svc = getattr(self.services, "shortcut", None)
        if shortcut_svc is None:
            raise RuntimeError("shortcut service unavailable")
        sync = self.sync_service
        games = None
        if sync is not None and not sync.get_status()["syncing"]:
            games = [g for rows in sync._all_games.values() for g in rows]
        return await confirm_live(
            shortcut_svc, games, [i for i in app_ids if isinstance(i, int)],
        )

    @staticmethod
    def _nonunifideck_unsigned_appids(shortcut_svc: Any) -> set[int]:
        """Unsigned appids of currently-present *non-Unifideck* shortcuts.

        These back other launchers' shortcuts (Heroic, manually-added
        apps, …) that happen to live in the same ``grid/`` dir. They are
        the wipe's protected set — everything else with a non-Steam
        (≥ 2³¹) appid is fair game.
        """
        from unifideck.services.shortcut.games_map import UNIFIDECK_TAG
        from unifideck.services.shortcut.launch_options import (
            is_unifideck_shortcut,
        )

        keep: set[int] = set()
        shortcuts = getattr(shortcut_svc, "_shortcuts", None) or {}
        root = shortcuts.get("shortcuts") if isinstance(shortcuts, dict) else None
        if not isinstance(root, dict):
            return keep
        launcher = getattr(shortcut_svc, "_launcher_path", "") or ""
        for entry in root.values():
            if not isinstance(entry, dict):
                continue
            if cleanup_sweeps.is_unifideck_owned(
                entry, UNIFIDECK_TAG, is_unifideck_shortcut, launcher,
            ):
                continue
            app_id = entry.get("appid")
            if isinstance(app_id, int):
                keep.add(to_unsigned(app_id))
        return keep

    async def _delete_nonsteam_artwork(self, keep_appids: set[int]) -> int:
        """Wipe every non-Steam grid artwork file, except ``keep_appids``.

        "Delete all Unifideck data" should clear artwork outright —
        including art orphaned by past removals that no longer maps to
        any shortcut — so other launchers' live art (``keep_appids``)
        survives but everything else non-Steam is removed.
        """
        artwork = getattr(self.services, "artwork", None)
        grid_dir = getattr(artwork, "grid_dir", None) if artwork else None
        if not grid_dir:
            logger.warning(
                "[cleanup] artwork service unavailable; skipping grid wipe",
            )
            return 0
        return await asyncio.to_thread(
            cleanup_sweeps.sweep_nonsteam_grid, grid_dir, keep_appids,
        )

    async def _logout_all_stores(self) -> int:
        """Sign out of every store via the registry's logout flow.

        Reuses :meth:`StoreRegistry.logout_all` — the same code path
        the per-store "Sign out" buttons use. Returns the count of
        stores that reported a successful logout.
        """
        registry = getattr(self, "registry", None)
        if registry is None:
            return 0
        try:
            results = await registry.logout_all()
        except Exception:
            logger.exception("[cleanup] registry.logout_all failed")
            return 0
        if not isinstance(results, dict):
            return 0
        # ``logout_all`` maps each store to ``{"success", "error"}`` —
        # count only the entries that actually reported success (a
        # non-empty dict is always truthy, so ``if v`` would over-count).
        return sum(
            1
            for v in results.values()
            if isinstance(v, dict) and v.get("success")
        )

    def _reset_store_availability(self) -> None:
        """Clear the in-memory ``_cached_available`` flag on every store.

        ``check_store_status`` re-probes live, but ``get_store_infos``
        and other surfaces read the cached flag — resetting it makes the
        settings badges reflect signed-out immediately after a wipe,
        without waiting for the next availability probe.
        """
        registry = getattr(self, "registry", None)
        stores = getattr(registry, "_stores", None)
        if not isinstance(stores, dict):
            return
        for store in stores.values():
            try:
                store._cached_available = False
            except Exception:
                logger.exception(
                    "[cleanup] reset _cached_available failed for %s",
                    getattr(store, "store_name", "?"),
                )

    async def _delete_auth_data(self) -> int:
        """Delete every store's persisted auth data + stray temp files.

        Belt-and-suspenders on top of ``registry.logout_all`` — each
        store's ``logout`` *should* clear its own credentials, but it
        no-ops when the auth submodule isn't wired yet and its CLI
        logout swallows timeout/OS errors. Deleting the credential
        files the ``is_available`` probes read guarantees the stores
        report signed-out afterward.
        """
        return await asyncio.to_thread(cleanup_sweeps.sweep_auth_data)

    async def perform_full_cleanup(
        self, delete_files: bool = False, delete_saves: bool = False,
    ) -> dict[str, Any]:
        """Remove what the user chose; ``core/cleanup_scope.py`` has the table.

        Always removes every shortcut, the artwork, each store's sign-in and
        the caches. ``delete_files`` adds the installed games and their
        records, playtime and the GE-Proton versions nothing else uses.
        ``delete_saves``, only with it, adds Proton prefixes, local saves and
        save backups.

        Returns the result data only (no ``success``/``error`` keys);
        the RPC wrapper adds the envelope. On failure, raises
        ``RuntimeError`` and the wrapper converts it to a typed
        ``internal_error`` envelope.
        """
        scope = CleanupScope(bool(delete_files), bool(delete_saves))
        logger.info("[cleanup] starting (%s)", scope)
        shortcut_svc = getattr(self.services, "shortcut", None)
        if shortcut_svc is None:
            raise RuntimeError("shortcut service unavailable")
        found = await self._prepare_cleanup(shortcut_svc, scope)
        removed_ids = await self._remove_all_shortcuts(shortcut_svc, scope)
        foreign = self._nonunifideck_unsigned_appids(shortcut_svc)
        wiped = await self._wipe_residual_data(foreign)
        failed, protons = await self._purge_local_state(scope, found, foreign)
        # Only now is the live process told: drop the in-memory library and
        # size memo, prune the CLI install records the sweep above needed
        # intact, and announce each cleared game so the UI stops showing
        # games whose files are gone. Best-effort: never raises.
        pruned = await self._finalize_wipe(scope.delete_games)
        logger.info(
            "[cleanup] complete: %d shortcut(s), %d GE-Proton version(s), "
            "folders left: %s", len(removed_ids), protons, failed or "none",
        )
        return {
            "deleted_games": len(removed_ids),
            "deleted_artwork_count": wiped["artwork"],
            "logged_out_count": wiped["logged_out"],
            "deleted_stray_files_count": wiped["stray"],
            "deleted_residual_count": pruned + protons,
            "deleted_app_ids": removed_ids,
            "failed_folders": failed,
        }

    def _cleanup_config(self) -> Any:
        return getattr(self, "config", None)

    async def _prepare_cleanup(
        self, shortcut_svc: Any, scope: CleanupScope,
    ) -> full_cleanup.GameFolders | None:
        """Stop running work; find the games while their records exist."""
        await full_cleanup.stop_running_work(self.services, self.sync_service)
        await shortcut_svc._load_games_map()
        if not scope.delete_games:
            return None
        return await full_cleanup.find_game_folders(
            self.registry, shortcut_svc._games_map, self._cleanup_config(),
        )

    async def _purge_local_state(
        self, scope: CleanupScope, found: full_cleanup.GameFolders | None,
        foreign: set[int],
    ) -> tuple[list[str], int]:
        """Delete game folders, state, logins and caches.

        Returns the folders that are left and how many Protons were removed.
        """
        await full_cleanup.quiet_databases(self.registry, self.services, scope)
        failed: list[str] = []
        if found is not None:
            failed = await asyncio.to_thread(full_cleanup.delete_games, found, scope)
        await self._wipe_data_dir(scope)
        await self._wipe_config_auth(keep_gog_support=not scope.delete_games)
        self._clear_all_caches()
        protons = await full_cleanup.after_wipe(
            self.registry, self.services, scope,
            size_cache_path=_size_cache_file(self._cleanup_config()),
            foreign_shortcuts=foreign,
        )
        return failed, protons

    async def _remove_all_shortcuts(
        self, shortcut_svc: Any, scope: CleanupScope,
    ) -> list[int]:
        """Remove every shortcut we made, in one write; return their appids.

        No per-game ``SHORTCUT_REMOVED``: the artwork goes in one sweep after.
        The launch rows of kept games stay (``store_removal`` says why).
        """
        known = [e.app_id for e in shortcut_svc._games_map.values() if e.app_id]
        if scope.delete_games:
            shortcut_svc._games_map.clear()
        removed: list[int] = await remove_store_shortcuts(
            shortcut_svc, None, include_helpers=True, known_ids=known,
        )
        await shortcut_svc._save_all()
        return removed

    async def _wipe_residual_data(self, keep_appids: set[int]) -> dict[str, int]:
        """Wipe orphaned artwork, sign out stores, delete auth, reset flags.

        Shortcut removal already dropped our entries from ``_shortcuts``,
        so the artwork keep-set is exactly the foreign shortcuts that
        remain (other launchers' live art).
        """
        artwork = await self._delete_nonsteam_artwork(keep_appids)
        logged_out = await self._logout_all_stores()
        stray = await self._delete_auth_data()
        self._reset_store_availability()
        logger.info(
            "[cleanup] artwork=%d logged_out=%d stray=%d",
            artwork, logged_out, stray,
        )
        return {"artwork": artwork, "logged_out": logged_out, "stray": stray}

    def _clear_all_caches(self) -> None:
        """Clear every registered cache namespace."""
        for name in list(getattr(self.cache, "_stores", {}).keys()):
            try:
                self.cache.clear(name)
            except Exception:
                logger.exception("[cleanup] cache.clear(%s) failed", name)

    async def _wipe_data_dir(self, scope: CleanupScope) -> int:
        """Delete everything under ``~/.local/share/unifideck`` but the kept.

        By exclusion, so new state files are swept automatically and the
        modal's "cached data" promise holds without a list to maintain.
        """
        wiped = await asyncio.to_thread(
            cleanup_sweeps.sweep_data_dir, scope.kept_entries,
        )
        logger.info("[cleanup] data-dir wipe removed %d entries", wiped)
        return wiped

    async def _wipe_config_auth(self, keep_gog_support: bool = False) -> int:
        """Delete Unifideck-owned store creds under ``~/.config/unifideck``.

        The old auth sweep targeted ``gogdl/gog_credentials.json``, but the
        live GOG refresh token sits at ``gog_credentials.json`` /
        ``gogdl_auth.json`` (top level), so a GOG login survived "Delete all
        data". Remove those (and the Unifideck gogdl config dir). Leaves the
        user's ``config.json`` and Heroic's ``heroic_gogdl`` untouched.
        """
        return await asyncio.to_thread(
            cleanup_sweeps.sweep_config_auth, keep_gog_support,
        )
