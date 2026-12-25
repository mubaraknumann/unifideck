"""Uninstall one game: the store's own uninstall, then what it leaves behind.

Shared by the per-game uninstall RPC and by signing out of a store, so the
folder sweep and the prefix deletion cannot differ between the two.
"""
from __future__ import annotations

import asyncio
from typing import Any

from unifideck.core import marker_sweep
from unifideck.core.safe_delete import delete_game_prefix
from unifideck.launcher.wrapper_stores import is_wrapper_store
from unifideck.launcher.xbox_pc.layout import is_xodus_store


async def uninstall_game(
    adapter: Any, store: str, game_id: str, *, delete_prefix: bool,
) -> Any:
    """Uninstall ``store:game_id`` through ``adapter``; return its result."""
    result = await adapter.uninstall_game(game_id, delete_prefix=delete_prefix)
    success = getattr(result, "success", False)
    # Guarantee the install dir is gone even if the store no-op'd. GOG
    # resolves install dirs by scanning its default download_dir, so a
    # game installed elsewhere (SD/custom) can't be found and its
    # uninstall returns success without deleting anything; nile likewise
    # leaves our manifest marker (a stub dir) behind. The marker proves
    # the folder is ours, so this only ever removes a dir we created.
    # Never after an Xbox PC refusal: it refuses a running game's folder.
    if success or not is_xodus_store(store):
        await asyncio.to_thread(marker_sweep.sweep_game, store, game_id)
    # One prefix deletion for every store, so a new store cannot forget
    # it (GameVault did). Only after a successful uninstall: a game whose
    # files are still there still launches and keeps its saves in the
    # prefix. Wrapper stores delete their own, the game being inside it.
    if delete_prefix and success and not is_wrapper_store(store):
        await asyncio.to_thread(delete_game_prefix, game_id)
    return result
