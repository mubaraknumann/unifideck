"""The parts of "Remove all Unifideck data" that need live services.

``rpc/mixins/sync_cleanup.py`` runs the steps in order; what stays and what
goes is ``core/cleanup_scope.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from unifideck.core import cleanup_sweeps, game_folders
from unifideck.core.cleanup_scope import CleanupScope
from unifideck.core.signed_out_stores import mark_signed_out
from unifideck.services.size_cache import get_size_cache

logger = logging.getLogger(__name__)

_DATA_DIR = "~/.local/share/unifideck"
_BATTLENET_ID_MAP = f"{_DATA_DIR}/battlenet_id_map.json"


@dataclass
class GameFolders:
    """What to delete, read while the install records still exist."""

    recorded: set[str] = field(default_factory=set)
    roots: set[Path] = field(default_factory=set)
    protected: set[Path] = field(default_factory=set)
    #: Libraries butler may have left an unfinished download in.
    itch_libraries: set[str] = field(default_factory=set)


async def stop_running_work(services: Any, sync_service: Any) -> None:
    """Cancel downloads and any sync: both write back what is being deleted."""
    if sync_service is not None:
        await sync_service.cancel()
    download = getattr(services, "download", None)
    if download is not None:
        await download.reset()


async def find_game_folders(
    registry: Any, games_map: dict[str, Any], config: Any,
) -> GameFolders:
    """Every folder an install record names, and where to look for markers."""
    found = GameFolders()
    found.recorded.update(
        entry.work_dir for entry in games_map.values()
        if entry.work_dir and entry.exe != "xcloud"
    )
    itch = registry.get_store("itch") if registry is not None else None
    if itch is not None:
        try:
            folders = await itch.installed_folders()
        except Exception:
            logger.exception("[cleanup] itch.io installs could not be listed")
        else:
            found.recorded.update(folders.values())
            found.itch_libraries.update(str(Path(f).parent) for f in folders.values())
    await asyncio.to_thread(_add_local_records, found, config)
    return found


def _add_local_records(found: GameFolders, config: Any) -> None:
    from unifideck.stores.gamevault.markers import load_all_install_info

    found.recorded.update(
        str(info.get("install_path") or "")
        for info in load_all_install_info().values()
    )
    found.roots = game_folders.library_roots(config)
    vault = _read_json(f"{_DATA_DIR}/gamevault_config.json").get("vault_dir")
    if vault:
        found.protected.add(Path(str(vault)))
    found.itch_libraries.update(str(root) for root in found.roots)


def _read_json(path: str) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def delete_games(found: GameFolders, scope: CleanupScope) -> list[str]:
    """Delete every game folder; return the ones still there. Blocking."""
    from unifideck.stores.itch.install import sweep_staging

    failed = game_folders.delete_game_folders(
        found.recorded, found.roots, found.protected,
    )
    failed += _delete_wrapper_prefixes(found.roots, scope)
    for library in found.itch_libraries:
        sweep_staging(library)
    game_folders.remove_empty_store_folders(found.roots)
    return failed


def _delete_wrapper_prefixes(roots: set[Path], scope: CleanupScope) -> list[str]:
    """Delete the prefixes that go with the games.

    A Battle.net game lives inside its prefix, so that prefix always goes.
    Ubisoft's holds the saves and goes only with them. Must run before the
    data folder is swept: the id maps say where the prefixes are.
    """
    from unifideck.core.safe_delete import safe_rmtree

    stores = ["battlenet"]
    if scope.delete_saves:
        stores.append("ubisoft")
        cleanup_sweeps.sweep_external_prefixes()
    else:
        cleanup_sweeps.sweep_external_prefixes((_BATTLENET_ID_MAP,))
    prefixes = [p for store in stores for p in game_folders.marked_prefixes(roots, store)]
    prefixes.append(Path(f"{_DATA_DIR}/prefixes/battlenet").expanduser())
    return [str(p) for p in prefixes if not safe_rmtree(p)]


async def quiet_databases(registry: Any, services: Any, scope: CleanupScope) -> None:
    """Close the databases that are about to be deleted or checked."""
    itch = registry.get_store("itch") if registry is not None else None
    if itch is not None:
        with contextlib.suppress(Exception):
            await itch.stop_daemon()
    await asyncio.to_thread(_drop_signed_in_butler)
    playtime = getattr(services, "playtime", None)
    if playtime is not None and scope.delete_games:
        await playtime.stop()


def _drop_signed_in_butler() -> None:
    """Delete butler's database if a sign-in is still in it.

    itch.io's key is stored beside its install records. Signing out removes
    it; when that failed, no login may survive, so the records go as well.
    """
    folder = Path(f"{_DATA_DIR}/butler").expanduser()
    database = folder / "butler.db"
    if not database.is_file():
        return
    try:
        with contextlib.closing(sqlite3.connect(database, timeout=5)) as conn:
            signed_in = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] > 0
    except sqlite3.Error as e:
        logger.warning("[cleanup] butler's database could not be checked: %s", e)
        signed_in = True
    if signed_in:
        logger.error(
            "[cleanup] itch.io did not sign out; deleting %s with its install "
            "records. Kept itch.io games show as not installed", folder,
        )
        cleanup_sweeps._delete_entry(folder)


async def after_wipe(
    registry: Any, services: Any, scope: CleanupScope,
    *, size_cache_path: str, foreign_shortcuts: set[int],
) -> int:
    """Reset memory, clear leftovers; return how many Protons were removed."""
    await get_size_cache(size_cache_path).clear()
    await asyncio.to_thread(_clear_leftovers, _store_ids(registry))
    playtime = getattr(services, "playtime", None)
    if playtime is not None and scope.delete_games:
        await playtime.start()
    if not scope.delete_games:
        return 0
    return await asyncio.to_thread(_prune_protons, foreign_shortcuts)


def _store_ids(registry: Any) -> list[str]:
    return [] if registry is None else list(registry.store_ids())


def _clear_leftovers(stores: list[str]) -> None:
    from unifideck.core.compat_bridge import prune_dead_bridges
    from unifideck.utils.vdf_compat import resolve_live_steam_root

    cleanup_sweeps.sweep_user_cache()
    prune_dead_bridges(resolve_live_steam_root())
    # Every later sync then deletes what Steam writes back from memory.
    for store in stores:
        mark_signed_out(store)


def _prune_protons(foreign_shortcuts: set[int]) -> int:
    from unifideck.launcher.proton.infrastructure.ge_prune import prune_all_unused

    try:
        return len(prune_all_unused(foreign_shortcuts))
    except Exception:
        logger.exception("[cleanup] GE-Proton versions could not be removed")
        return 0
