"""Delete every shortcut of one store, after the user signed out of it.

Not a reconcile: a reconcile decides from a library read, and a signed-out
store has none. The caller holds the only thing that makes this safe, the
user's own Sign out (``core/signed_out_stores.py``). Never call it for a
store that merely failed to answer.

``games.map`` is left alone on purpose. Its rows now belong only to games the
user kept on disk, and most stores cannot tell a sync which exe to launch:
without the row a kept game would come back installed but unable to start.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from unifideck.core.compat_bridge import to_unsigned

from .launch_options import get_full_id
from .protected import is_protected
from .registry import load_registry, save_registry
from .vdf_read import VdfStatus, read_vdf_checked
from .write_guard import is_ours

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .service import ShortcutService

logger = logging.getLogger(__name__)


def _store_rows(
    root: Any, store: str | None, launcher: str, *, include_helpers: bool,
) -> dict[str, int]:
    """``{vdf key: appid}`` of the rows we own, for ``store`` or for all."""
    if not isinstance(root, dict):
        return {}
    rows: dict[str, int] = {}
    for key, entry in root.items():
        # Launch options alone never decide: a user's own shortcut can carry
        # a store token. The Exe check is what proves the row is ours.
        if not is_ours(entry, launcher):
            continue
        full_id = get_full_id(entry.get("LaunchOptions"))
        if store is not None and not (full_id or "").startswith(f"{store}:"):
            continue
        if is_protected(full_id) and not include_helpers:
            continue
        appid = entry.get("appid")
        rows[key] = appid if isinstance(appid, int) else 0
    return rows


def _foreign_ids(root: Any, launcher: str) -> set[int]:
    """Unsigned appids of the shortcuts that are not ours."""
    if not isinstance(root, dict):
        return set()
    return {
        to_unsigned(entry["appid"]) for entry in root.values()
        if isinstance(entry, dict)
        and isinstance(entry.get("appid"), int)
        and not is_ours(entry, launcher)
    }


def _forget_registry(svc: ShortcutService, store: str | None) -> set[int]:
    """Drop the store's registry rows; return the appids they held."""
    registry = load_registry(svc._registry_path)
    keys = [k for k in registry if store is None or k.startswith(f"{store}:")]
    if not keys:
        return set()
    ids = {
        row["appid"] for row in (registry.pop(k) for k in keys)
        if isinstance(row, dict) and isinstance(row.get("appid"), int)
    }
    save_registry(registry, svc._registry_path)
    return ids


async def remove_store_shortcuts(
    svc: ShortcutService, store: str | None, *, include_helpers: bool,
    known_ids: Iterable[int] = (),
) -> list[int]:
    """Delete ``store``'s shortcuts; return every appid Steam may still show.

    Steam keeps its own copy of the shortcuts in memory and can write a
    deleted row back, so the file is read again here rather than trusting our
    cached copy, and the caller removes the returned (unsigned) appids from
    the running client too.

    Args:
        store: the store, or None for every shortcut Unifideck made.
        include_helpers: also delete the store's sign-in helper shortcut. Off
            for the clean-up after a sync, which may overlap a new sign-in.
        known_ids: appids the caller knows were the store's, for a shortcut
            that only the running client still has.
    """
    await svc._load_shortcuts()
    launcher = svc._launcher_path
    disk = await read_vdf_checked(svc._shortcuts_path)
    if disk.status is VdfStatus.UNREADABLE or not svc._shortcuts_loaded:
        raise RuntimeError(f"shortcuts.vdf is unreadable: {svc._shortcuts_path}")
    disk_root = disk.data.get("shortcuts")
    memory_root = svc._shortcuts.get("shortcuts")
    in_memory = _store_rows(
        memory_root, store, launcher, include_helpers=include_helpers,
    )
    on_disk = _store_rows(
        disk_root, store, launcher, include_helpers=include_helpers,
    )
    for key in in_memory:
        svc._shortcuts["shortcuts"].pop(key, None)
    if in_memory or on_disk:
        # Our rows are memory-authoritative on write, so saving also drops
        # the ones only the file still had.
        await svc._save_all()
    ids = {
        *known_ids, *in_memory.values(), *on_disk.values(),
        *_forget_registry(svc, store),
    }
    foreign = _foreign_ids(disk_root, launcher)
    removed = sorted({to_unsigned(i) for i in ids if i} - foreign)
    if in_memory or on_disk:
        logger.info(
            "[ShortcutService] removed %d shortcut(s) of signed-out store %s",
            # By appid: the same row can sit under another key in the file.
            len({*in_memory.values(), *on_disk.values()}), store or "(all)",
        )
    return removed
