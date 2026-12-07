"""Store scoping for a sync run: which stores each post-sync phase covers.

A run can cover some stores and not others, and different work for each
(``core/sync_queue.py``): "Sync images" on one store fetches no library
at all, while a login fetches one store's library and its missing art.

The ``SYNC_COMPLETE`` payload always carries the **whole** library in
``games``, because the shortcut reconcile writes shortcuts for every
game it is handed; a payload holding one store would read as "the other
stores are empty". What keeps the other stores untouched:

* ``stores_synced`` names only the stores fetched, so the reconcile
  sweeps nothing else;
* ``force_stores`` names the stores whose shortcuts a force run rewrites;
* each post-sync phase works through only its own stores, read with
  :func:`scoped_games`:

  ========================  ===============================
  payload key               phase
  ========================  ===============================
  ``fetched_stores``        metadata, compat
  ``artwork_stores``        artwork
  ``replace_art_stores``    artwork: download every kind again
  ========================  ===============================

A scope of ``None`` means "every game in the payload", which is what a
full sync sends and what a payload from before these keys existed reads
as. An empty list means "no store".
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Literal

from .types import Game

ScopeKey = Literal[
    "fetched_stores", "artwork_stores", "replace_art_stores", "force_stores",
]


def normalize_stores(stores: Iterable[Any] | None) -> frozenset[str] | None:
    """Coerce a caller-supplied store list into a set of store names.

    Args:
        stores: store names from an RPC or internal caller, or ``None``.

    Returns:
        ``None`` for "every store" (also for a non-iterable or a string,
        which is never a valid list of stores), otherwise the set of
        non-empty string names. An empty list stays an empty set: it
        names no stores, which is not the same as naming all of them.
    """
    if stores is None or isinstance(stores, (str, bytes)):
        return None
    try:
        return frozenset(s for s in stores if isinstance(s, str) and s)
    except TypeError:
        return None


def scope_of(
    payload: dict[str, Any] | None, key: ScopeKey = "fetched_stores",
) -> frozenset[str] | None:
    """Read one store scope off a ``SYNC_COMPLETE`` payload.

    A missing or malformed key reads as ``None`` (every store).
    """
    raw = (payload or {}).get(key)
    if not isinstance(raw, (list, tuple, set, frozenset)):
        return None
    return normalize_stores(raw)


def scoped_games(
    games: list[Game],
    payload: dict[str, Any] | None,
    key: ScopeKey = "fetched_stores",
) -> list[Game]:
    """Filter ``games`` to the stores the payload's ``key`` names."""
    scope = scope_of(payload, key)
    if scope is None:
        return games
    return [g for g in games if getattr(g, "store", None) in scope]


def merge_scoped_libraries(
    cached: dict[str, list[Game]],
    fetched: dict[str, list[Game]],
) -> dict[str, list[Game]]:
    """Overlay this run's fetched libraries onto the cached ones.

    Store order follows the cached library, with newly-seen stores
    appended, so the flattened game order stays stable between runs.

    Args:
        cached: the library as of the last run (``SyncService._all_games``).
        fetched: the libraries this run fetched, keyed by store.

    Returns:
        A new mapping; neither input is mutated.
    """
    merged = {name: fetched.get(name, games) for name, games in cached.items()}
    for name, games in fetched.items():
        merged.setdefault(name, games)
    return merged
