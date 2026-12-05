"""The sync plan: what each store needs from the next run.

Every way of starting a sync (Library Sync, Force Sync, a store row's
Sync games / Sync images / Replace all images, a login, closing a
storefront, a refresh link, itch's library-ready signal) asks for one
of two things per store:

* **fetch** its library: ``none``, ``cached`` (the store may answer from
  its own cache) or ``force`` (bypass it);
* **art**: ``none``, ``missing`` (download only the kinds a game lacks)
  or ``replace`` (download every kind again, overwriting what is there,
  including images the user set by hand).

Requests that arrive while a run is busy merge into one
:class:`SyncPlan`, and they merge **per store**: each field takes the
stronger of the two values for that store alone. The queue this
replaced OR-ed one ``resync_artwork`` flag across the whole request, so
"replace store A's images" merged with "sync store B" replaced B's
images too.

Pure data, no I/O. The worker that runs plans is
``core/sync_worker_mixin.py``; the run lifecycle is
``core/sync_run_tracker.py``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from .sync_scope import normalize_stores

Fetch = Literal["none", "cached", "force"]
Art = Literal["none", "missing", "replace"]

_FETCH_ORDER: tuple[Fetch, ...] = ("none", "cached", "force")
_ART_ORDER: tuple[Art, ...] = ("none", "missing", "replace")


def _stronger(order: tuple[Any, ...], a: Any, b: Any) -> Any:
    """The later of ``a`` and ``b`` in ``order``."""
    return a if order.index(a) >= order.index(b) else b


@dataclass(frozen=True)
class StoreIntent:
    """What one store needs: a library fetch level and an art level."""

    fetch: Fetch = "none"
    art: Art = "none"

    def merge(self, other: StoreIntent) -> StoreIntent:
        """Each field takes the stronger of the two."""
        return StoreIntent(
            fetch=_stronger(_FETCH_ORDER, self.fetch, other.fetch),
            art=_stronger(_ART_ORDER, self.art, other.art),
        )

    @property
    def is_empty(self) -> bool:
        """Whether this asks for nothing at all."""
        return self.fetch == "none" and self.art == "none"


_NOTHING = StoreIntent()


@dataclass(frozen=True)
class ResolvedRun:
    """A plan pinned to the stores that are available right now.

    Attributes:
        stores: every store the run covers, in registry order.
        everyone: the plan asked for every store, not a named few.
        fetch_cached / fetch_force: stores whose library is fetched,
            from the store's cache or bypassing it.
        art_missing / art_replace: stores whose artwork is downloaded,
            only the missing kinds or every kind.
    """

    stores: tuple[str, ...] = ()
    everyone: bool = False
    fetch_cached: frozenset[str] = frozenset()
    fetch_force: frozenset[str] = frozenset()
    art_missing: frozenset[str] = frozenset()
    art_replace: frozenset[str] = frozenset()

    @property
    def fetched(self) -> frozenset[str]:
        """Stores whose library this run fetches."""
        return self.fetch_cached | self.fetch_force

    @property
    def artwork_stores(self) -> frozenset[str]:
        """Stores whose artwork this run downloads."""
        return self.art_missing | self.art_replace

    @property
    def replaces_library(self) -> bool:
        """Whether the fetched libraries become the whole library.

        Only a run that asked for every store and fetched every one of
        them may drop stores it did not hear from; any narrower run keeps
        the other stores at their last-known library.
        """
        return self.everyone and self.fetched == frozenset(self.stores)

    @property
    def is_partial(self) -> bool:
        """Whether the run skipped part of the library's post-sync work.

        A partial run must not be recorded as a completed chain over the
        whole library: the next full sync would then skip work this run
        never did for the stores outside it.
        """
        return not self.replaces_library

    @property
    def is_force(self) -> bool:
        """Whether metadata and compat refresh every entry, cached or not.

        Only a Force Sync of every store does (Library Sync → Force Sync).
        A store row's "Sync games" also bypasses that store's library
        cache, but only to get its current game list: it used to re-fetch
        the metadata of every game in the store (327 Epic games on each
        press) when only the new ones needed it. Every other run fills in
        just what is missing.
        """
        return (
            self.everyone
            and bool(self.fetch_force)
            and self.fetch_force == self.fetched
        )

    def scope(self, stores: frozenset[str]) -> list[str] | None:
        """``stores`` as a payload scope: ``None`` when it means "all of them".

        ``None`` keeps games outside :attr:`stores` (the installed games
        of a store that gave no answer) inside a full run's post-sync
        work, exactly as before stores could be scoped.
        """
        if self.everyone and stores == frozenset(self.stores):
            return None
        return sorted(stores)


@dataclass(frozen=True)
class SyncPlan:
    """Everything queued for the next run.

    Attributes:
        everyone: what every available store needs (empty when only
            named stores were asked for).
        stores: what each named store needs on top of ``everyone``.
        sources: where the merged requests came from, for logs.
    """

    everyone: StoreIntent = _NOTHING
    stores: Mapping[str, StoreIntent] = field(default_factory=dict)
    sources: tuple[str, ...] = ()

    @classmethod
    def for_everyone(
        cls, *, fetch: Fetch = "none", art: Art = "none", source: str = "manual",
    ) -> SyncPlan:
        """A plan for every available store."""
        return cls(everyone=StoreIntent(fetch, art), sources=(source,))

    @classmethod
    def for_stores(
        cls,
        stores: Iterable[str],
        *,
        fetch: Fetch = "none",
        art: Art = "none",
        source: str = "manual",
    ) -> SyncPlan:
        """A plan for the named stores only."""
        intent = StoreIntent(fetch, art)
        return cls(
            stores={name: intent for name in stores if name},
            sources=(source,),
        )

    @property
    def source(self) -> str:
        """The most recent request's source."""
        return self.sources[-1] if self.sources else "manual"

    @property
    def is_empty(self) -> bool:
        """Whether the plan asks for nothing."""
        return self.everyone.is_empty and all(
            intent.is_empty for intent in self.stores.values()
        )

    def merge(self, other: SyncPlan) -> SyncPlan:
        """Combine two plans store by store; neither input is changed."""
        stores = dict(self.stores)
        for name, intent in other.stores.items():
            stores[name] = stores.get(name, _NOTHING).merge(intent)
        return SyncPlan(
            everyone=self.everyone.merge(other.everyone),
            stores=stores,
            sources=self.sources + other.sources,
        )

    def store_filter(self) -> frozenset[str] | None:
        """The stores to check for availability (``None`` = every store)."""
        if not self.everyone.is_empty:
            return None
        return frozenset(
            name for name, intent in self.stores.items() if not intent.is_empty
        )

    def resolve(self, available: Iterable[str]) -> ResolvedRun:
        """Pin the plan to the available stores, in their given order."""
        intents = {
            name: self.everyone.merge(self.stores.get(name, _NOTHING))
            for name in available
        }
        intents = {n: i for n, i in intents.items() if not i.is_empty}
        return ResolvedRun(
            stores=tuple(intents),
            everyone=not self.everyone.is_empty,
            fetch_cached=_names(intents, fetch="cached"),
            fetch_force=_names(intents, fetch="force"),
            art_missing=_names(intents, art="missing"),
            art_replace=_names(intents, art="replace"),
        )

    def queued_view(self) -> dict[str, Any]:
        """The plan as the store rows read it from ``get_sync_progress``.

        ``stores`` is ``None`` when the plan covers every store, so every
        row shows as queued. ``kind`` is the strongest fetch asked for,
        or ``artwork`` when nothing is fetched.
        """
        intents = [self.everyone, *self.stores.values()]
        fetches = {i.fetch for i in intents}
        kind = (
            "force" if "force" in fetches
            else "sync" if "cached" in fetches
            else "artwork"
        )
        stores = None if not self.everyone.is_empty else sorted(
            name for name, intent in self.stores.items() if not intent.is_empty
        )
        return {"kind": kind, "stores": stores}


def _names(
    intents: Mapping[str, StoreIntent],
    *,
    fetch: Fetch | None = None,
    art: Art | None = None,
) -> frozenset[str]:
    """The stores whose intent has the given fetch or art level."""
    return frozenset(
        name for name, intent in intents.items()
        if (fetch is None or intent.fetch == fetch)
        and (art is None or intent.art == art)
    )


def sync_plan(
    *,
    force: bool = False,
    fetch_artwork: bool = True,
    resync_artwork: bool = False,
    source: str = "manual",
    stores: Iterable[str] | None = None,
) -> SyncPlan:
    """The plan for a Library Sync-style request.

    Args:
        force: bypass each store's own library cache.
        fetch_artwork: download the games' missing artwork.
        resync_artwork: download every artwork kind again instead.
        source: provenance, for logs.
        stores: the stores to cover (``None`` = every store).
    """
    fetch: Fetch = "force" if force else "cached"
    art: Art = (
        "replace" if resync_artwork
        else "missing" if fetch_artwork
        else "none"
    )
    names = normalize_stores(stores)
    if names is None:
        return SyncPlan.for_everyone(fetch=fetch, art=art, source=source)
    return SyncPlan.for_stores(names, fetch=fetch, art=art, source=source)
