"""Sign out of a store and remove what Unifideck added for it.

Runs only when the user presses Sign out, never on ``STORE_LOGOUT``: that
event also fires when a session expires (``stores/microsoft/session_health``),
which must not cost anyone their library.

Playtime history and save backups are always kept, and so is everything a
kept game needs to launch again after the next sign-in: its folder, install
record, ``games.map`` row and wrapper-store id map.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from unifideck.core.signed_out_stores import (
    mark_signed_in,
    mark_signed_out,
    signed_out_stores,
)
from unifideck.core.sync_queue import sync_plan
from unifideck.services.game_uninstall import uninstall_game
from unifideck.services.shortcut.store_removal import remove_store_shortcuts
from unifideck.services.size_cache import get_size_cache

logger = logging.getLogger(__name__)

#: Caches keyed ``store:game_id``. Caches keyed by a real Steam appid are
#: shared between stores and stay.
_GAME_KEY_CACHES = ("metadata", "pcgw_saves", "artwork_attempts", "sgdb_fetch")
#: Caches keyed by the shortcut's appid.
_APP_ID_CACHES = ("steam_real_appid", "steam_appid_miss")

#: Stores whose game cannot be removed without its Proton prefix.
_PREFIX_IS_THE_GAME = frozenset({"battlenet"})

#: One sign-out or clean-up at a time.
_LOCK = asyncio.Lock()


class SignOutError(Exception):
    """The store refused to sign out; nothing of its shortcuts was touched."""


@dataclass
class SignOutOutcome:
    """What a sign-out did."""

    removed_app_ids: list[int] = field(default_factory=list)
    uninstalled: int = 0
    failed: list[str] = field(default_factory=list)


def _delete_artwork(grid_dir: str, app_ids: set[int]) -> int:
    """Delete the grid images of ``app_ids`` (unsigned) in one directory pass."""
    base = Path(grid_dir)
    if not app_ids or not base.is_dir():
        return 0
    count = 0
    for image in base.iterdir():
        digits = image.name[: len(image.name) - len(image.name.lstrip("0123456789"))]
        if not digits or int(digits) not in app_ids or not image.is_file():
            continue
        try:
            image.unlink(missing_ok=True)
            count += 1
        except OSError:
            logger.exception("[StoreSignOut] could not delete %s", image)
    return count


class StoreSignOut:
    """Signs out of a store and clears its shortcuts and cached data."""

    def __init__(
        self, *, registry: Any, services: Any, sync_service: Any,
        cache: Any, size_cache_path: str,
    ) -> None:
        """Keep the collaborators."""
        self._registry = registry
        self._shortcut = services.shortcut
        self._download = getattr(services, "download", None)
        self._artwork = getattr(services, "artwork", None)
        self._sync = sync_service
        self._cache = cache
        self._size_cache_path = size_cache_path

    # ── What the dialog shows ───────────────────────────────────────

    async def info(self, store: str) -> dict[str, Any]:
        """Installed titles, prefix rule and saves not uploaded yet."""
        installed = self._installed(store)
        count_saves = getattr(
            self._registry.get_store(store), "count_unuploaded_saves", None,
        )
        unuploaded = 0
        if count_saves is not None:
            for game_id in installed:
                unuploaded += await count_saves(game_id)
        return {
            "installed_titles": sorted(installed.values(), key=str.casefold),
            "prefix_always_deleted": store in _PREFIX_IS_THE_GAME,
            "unuploaded_saves": unuploaded,
        }

    def _installed(self, store: str) -> dict[str, str]:
        """``{game_id: title}`` of the store's installed games."""
        return {
            g.store_game_id: g.title
            for g in self._sync.get_games_by_store(store) if g.installed
        }

    # ── Sign out ────────────────────────────────────────────────────

    async def sign_out(
        self, store: str, *, uninstall: bool, delete_prefixes: bool,
    ) -> SignOutOutcome:
        """Sign out of ``store``; raises :class:`SignOutError` if refused."""
        async with _LOCK:
            await self._cancel_downloads(store)
            # A sync in progress may be reading this store. Cancelling ends
            # the whole run, so the other stores are queued again below.
            resync = await self._sync.cancel()
            try:
                return await self._sign_out_locked(
                    store, uninstall=uninstall, delete_prefixes=delete_prefixes,
                )
            finally:
                if resync:
                    await self._sync.enqueue(sync_plan(source="sign_out"))

    async def _sign_out_locked(
        self, store: str, *, uninstall: bool, delete_prefixes: bool,
    ) -> SignOutOutcome:
        outcome = SignOutOutcome()
        if uninstall:
            # Before the sign-out: the wrapper stores save their session while
            # uninstalling, which would sign the user back in afterwards.
            await self._uninstall_all(store, outcome, delete_prefixes)
        result = await self._registry.auth_action(store, "logout")
        if not result.success:
            raise SignOutError(result.error or "logout_failed")
        await asyncio.to_thread(mark_signed_out, store)
        outcome.removed_app_ids = await self._remove_store(
            store, include_helpers=True,
        )
        logger.info(
            "[StoreSignOut] %s: %d shortcut id(s) removed, %d game(s) "
            "uninstalled, %d failed", store, len(outcome.removed_app_ids),
            outcome.uninstalled, len(outcome.failed),
        )
        return outcome

    async def _cancel_downloads(self, store: str) -> None:
        """Cancel everything the store has queued or running."""
        if self._download is None:
            return
        queue = self._download.get_queue()
        for item in [*queue["queued"], *queue["running"]]:
            if item.get("store") == store:
                await self._download.cancel(store, item["game_id"])

    async def _uninstall_all(
        self, store: str, outcome: SignOutOutcome, delete_prefixes: bool,
    ) -> None:
        """Uninstall every game; a failure is recorded, not fatal."""
        adapter = self._registry.get(store)
        delete_prefix = delete_prefixes or store in _PREFIX_IS_THE_GAME
        for game_id, title in self._installed(store).items():
            try:
                result = await uninstall_game(
                    adapter, store, game_id, delete_prefix=delete_prefix,
                )
                error = None if result.success else result.error
            except Exception as e:
                logger.exception("[StoreSignOut] uninstall raised")
                result, error = None, str(e)
            if result is not None and result.success:
                outcome.uninstalled += 1
                continue
            logger.warning(
                "[StoreSignOut] %s:%s was not uninstalled, its files stay: %s",
                store, game_id, error,
            )
            outcome.failed.append(title)

    async def _remove_store(
        self, store: str, *, include_helpers: bool,
    ) -> list[int]:
        """Forget the store's library, shortcuts and cached data."""
        known = [g.app_id for g in self._sync.get_games_by_store(store) if g.app_id]
        await self._sync.forget_store(store)
        removed = set(await remove_store_shortcuts(
            self._shortcut, store, include_helpers=include_helpers,
            known_ids=known,
        ))
        await self._drop_cached_data(store, removed)
        return sorted(removed)

    async def _drop_cached_data(
        self, store: str, app_ids: set[int],
    ) -> None:
        """Delete artwork, metadata and sizes. A failure is only logged."""
        # These caches hold the signed id; the grid files the unsigned one.
        id_keys = {str(i) for u in app_ids for i in (u, u - 0x100000000)}
        try:
            for name in _GAME_KEY_CACHES:
                self._cache.delete_matching(
                    name, lambda key: key.startswith(f"{store}:"),
                )
            for name in _APP_ID_CACHES:
                self._cache.delete_matching(name, id_keys.__contains__)
            await get_size_cache(self._size_cache_path).forget_store(store)
            if self._artwork is not None:
                await asyncio.to_thread(
                    _delete_artwork, self._artwork.grid_dir, app_ids,
                )
        except Exception:
            logger.exception("[StoreSignOut] cached data of %s not cleared", store)

    # ── After a sync ────────────────────────────────────────────────

    async def clean_up(self) -> list[int]:
        """Delete what is left of the stores the user signed out of.

        Steam can write a deleted shortcut back from memory, so every sync
        checks again. Only stores in the sign-out record are looked at: one
        that is signed in, or merely unreachable, keeps everything.
        """
        removed: list[int] = []
        async with _LOCK:
            for store in sorted(await asyncio.to_thread(signed_out_stores)):
                adapter = self._registry.get_store(store)
                if adapter is None:
                    continue
                try:
                    if await adapter.is_available():
                        await asyncio.to_thread(mark_signed_in, store)
                        continue
                    removed += await self._remove_store(
                        store, include_helpers=False,
                    )
                except Exception:
                    logger.exception("[StoreSignOut] clean-up of %s failed", store)
        return removed


__all__ = ["SignOutError", "SignOutOutcome", "StoreSignOut"]
