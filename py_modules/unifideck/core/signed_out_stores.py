"""Which stores the user signed out of on purpose.

A sync cannot tell a signed-out store from one that failed to answer, so it
never deletes the shortcuts of a store it could not read. This file records
the one case that is certain: the user pressed Sign out. A sync may then
delete what is left of that store (``services/store_sign_out.py``).

A store is removed from the record when it is signed in again. An expired or
revoked session never adds one: only the Sign out button does.

Blocking file I/O; call from a thread.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from unifideck.config.config_persistence import atomic_write_json, load_json_layer
from unifideck.utils.paths import get_games_map_path

logger = logging.getLogger(__name__)

_FILE_NAME = "signed_out_stores.json"
_LOCK = threading.Lock()


def _path() -> Path:
    return Path(get_games_map_path()).parent / _FILE_NAME


def _read() -> set[str]:
    stores = load_json_layer(_path()).get("stores")
    if not isinstance(stores, list):
        return set()
    return {s for s in stores if isinstance(s, str) and s}


def signed_out_stores() -> frozenset[str]:
    """The stores the user signed out of and has not signed in to since."""
    with _LOCK:
        return frozenset(_read())


def mark_signed_out(store: str) -> None:
    """Record that the user signed out of ``store``."""
    _update(store, signed_out=True)


def mark_signed_in(store: str) -> None:
    """Forget the sign-out of ``store``: its shortcuts are protected again."""
    _update(store, signed_out=False)


def _update(store: str, *, signed_out: bool) -> None:
    with _LOCK:
        stores = _read()
        if (store in stores) == signed_out:
            return
        stores.symmetric_difference_update({store})
        atomic_write_json(_path(), {"stores": sorted(stores)})
    logger.info("[signed_out_stores] %s signed_out=%s", store, signed_out)
