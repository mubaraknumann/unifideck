"""Compare what Steam shows with what we wrote, once per Steam UI start.

Two jobs:

* Steam now shows our pending shortcuts: clear them from the record, so a
  tile the user deletes later is not put back.
* Shortcuts lost before the record existed: put them back, once per account.
  Only once, because afterwards a missing tile is one the user deleted.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .appid_anchor import shortcut_app_id
from .events import _find_icon_for_appid
from .pending import PendingChanges, load_record, save_record, steam_session
from .persistence import vdf_write_lock
from .reconcile_helpers import build_launch_index
from .registry import get_registered_appid, load_registry, register, save_registry

if TYPE_CHECKING:
    from collections.abc import Iterable

    from unifideck.core.types import Game

    from .service import ShortcutService

logger = logging.getLogger(__name__)

#: Restart prompts for shortcuts Steam keeps starting without.
MAX_PROMPTS = 2


def _signed(app_id: int) -> int:
    return app_id - 2**32 if app_id >= 2**31 else app_id


def settle(pending: PendingChanges, live: set[int], session: str) -> bool:
    """Drop what Steam has loaded. True when a start missed some shortcuts."""
    pending.added = {k: v for k, v in pending.added.items() if k not in live}
    pending.removed &= live
    restarted = session != pending.session
    if restarted:
        # Steam has read the file since these were written.
        pending.changed = {}
    pending.session = session
    if not pending.added:
        pending.missed_starts = 0
        return False
    if restarted:
        pending.missed_starts += 1
    return restarted


async def confirm_live(
    svc: ShortcutService, games: Iterable[Game] | None, live_app_ids: list[int],
) -> dict[str, Any]:
    """Update the record from Steam's own list and restore lost shortcuts.

    Args:
        svc: the shortcut service.
        games: the synced library, or None while it cannot be trusted (a sync
            is running).
        live_app_ids: appids of every non-Steam shortcut Steam shows.
    """
    missed = False
    async with vdf_write_lock():
        record = await asyncio.to_thread(load_record, svc._data_dir)
        pending = record.for_path(svc._shortcuts_path)
        if live_app_ids:
            missed = settle(
                pending, {_signed(i) for i in live_app_ids},
                await asyncio.to_thread(steam_session),
            )
            await asyncio.to_thread(save_record, svc._data_dir, record)
        waiting, starts = len(pending.added), pending.missed_starts
        first_check = svc._shortcuts_path not in record.restored
    if missed:
        logger.warning(
            "[ShortcutCheck] Steam started without %d shortcut(s) that are in "
            "%s (start %d)", waiting, svc._shortcuts_path, starts,
        )
    if missed and starts > MAX_PROMPTS:
        logger.error(
            "[ShortcutCheck] %d game(s) stay missing in Steam after %d "
            "restarts, not asking again", waiting, MAX_PROMPTS,
        )
    restored = 0
    library = list(games or [])
    if first_check and library:
        restored = await _restore_missing(svc, library)
    return {
        "waiting": waiting, "restored": restored,
        "prompt_restart": restored > 0 or (missed and starts <= MAX_PROMPTS),
    }


async def _restore_missing(svc: ShortcutService, games: list[Game]) -> int:
    await svc._load_shortcuts()
    await svc._load_games_map()
    if not svc._shortcuts_loaded:
        return 0
    registry = await asyncio.to_thread(load_registry, svc._registry_path)
    added = add_missing_rows(svc, games, registry)
    if added:
        await svc._save_all()
        if svc._has_unsaved_shortcuts():
            return 0  # refused, and the service has told the user
        await asyncio.to_thread(save_registry, registry, svc._registry_path)
        logger.warning(
            "[ShortcutCheck] restored %d game(s) that had no shortcut in %s",
            added, svc._shortcuts_path,
        )
    async with vdf_write_lock():
        record = await asyncio.to_thread(load_record, svc._data_dir)
        record.restored.add(svc._shortcuts_path)
        await asyncio.to_thread(save_record, svc._data_dir, record)
    return added


def add_missing_rows(
    svc: ShortcutService, games: list[Game], registry: dict[str, Any],
) -> int:
    """Add a row for each game without one; return how many.

    Not a reconcile: that also rewrites ``games.map`` from the library, and a
    cached library must not overrule the launch row of an installed game.
    """
    rows = svc._shortcuts.setdefault("shortcuts", {})
    by_launch = build_launch_index(rows, svc._launcher_path)
    app_ids = {row.get("appid") for row in rows.values() if isinstance(row, dict)}
    grid_dir = str(Path(svc._shortcuts_path).parent / "grid")
    added = 0
    for game in games:
        key = f"{game.store}:{game.store_game_id}"
        app_id = (
            get_registered_appid(registry, key) or game.app_id
            or shortcut_app_id(svc._launcher_path, key)
        )
        if key in by_launch or app_id in app_ids:
            continue
        row = svc._build_shortcut_entry(game, app_id)
        row["icon"] = _find_icon_for_appid(grid_dir, app_id) or row["icon"]
        installed = svc._games_map.get(key)
        if installed is not None:
            row["StartDir"] = f'"{installed.work_dir}"'
            row["tags"]["2"] = ""
        rows[svc._allocate_new_shortcut_key(rows)] = row
        register(registry, key, app_id, game.title)
        app_ids.add(app_id)
        added += 1
    return added
