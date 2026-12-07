"""The sync plan merges requests store by store.

Requests that arrive while a run is busy merge into one plan for the
next run. The queue this replaced OR-ed one ``resync_artwork`` flag
across the whole merged request, so "Replace all images" on one store,
merged with any other store's sync, replaced that other store's art too
(including images the user set by hand). These tests pin that each
store keeps exactly what was asked for it.
"""
from __future__ import annotations

import pytest

from unifideck.core.sync_queue import StoreIntent, SyncPlan, sync_plan


def test_intent_merge_takes_the_stronger_of_each_field():
    a = StoreIntent("cached", "replace")
    b = StoreIntent("force", "missing")
    assert a.merge(b) == StoreIntent("force", "replace")
    assert StoreIntent().is_empty
    assert not StoreIntent(art="missing").is_empty


def test_replacing_one_store_never_spreads_to_another():
    """The regression: artwork-replace{A} + force{B} replaced B's art too."""
    replace_a = SyncPlan.for_stores(["a"], art="replace")
    force_b = SyncPlan.for_stores(["b"], fetch="force", art="missing")

    run = replace_a.merge(force_b).resolve(["a", "b", "c"])

    assert run.stores == ("a", "b")
    assert run.art_replace == frozenset({"a"})
    assert run.art_missing == frozenset({"b"})
    assert run.fetch_force == frozenset({"b"})
    assert run.fetched == frozenset({"b"}), "a only wanted images"


def test_every_store_plan_applies_to_each_available_store():
    run = sync_plan(force=True).merge(
        SyncPlan.for_stores(["epic"], art="replace"),
    ).resolve(["epic", "gog"])

    assert run.everyone
    assert run.fetch_force == frozenset({"epic", "gog"})
    assert run.art_replace == frozenset({"epic"})
    assert run.art_missing == frozenset({"gog"})


def test_resolve_drops_unavailable_and_unasked_stores():
    run = SyncPlan.for_stores(["epic", "gone"], fetch="cached").resolve(
        ["epic", "gog"],
    )
    assert run.stores == ("epic",)
    assert not run.everyone


@pytest.mark.parametrize(
    ("plan", "replaces", "partial"),
    [
        (sync_plan(), True, False),
        (sync_plan(force=True), True, False),
        (SyncPlan.for_everyone(art="missing"), False, True),
        (SyncPlan.for_stores(["epic"], fetch="force"), False, True),
    ],
)
def test_only_a_full_fetch_of_every_store_replaces_the_library(
    plan, replaces, partial,
):
    run = plan.resolve(["epic", "gog"])
    assert run.replaces_library is replaces
    assert run.is_partial is partial


def test_only_force_sync_of_every_store_refreshes_cached_metadata():
    """A store row's Sync games re-fetched all 327 Epic games' metadata."""
    assert sync_plan(force=True).resolve(["epic", "gog"]).is_force
    assert not sync_plan().resolve(["epic", "gog"]).is_force
    one = SyncPlan.for_stores(["epic"], fetch="force").resolve(["epic"])
    assert not one.is_force, "Sync games fills in only what is missing"
    mixed = sync_plan(force=True).merge(
        SyncPlan.for_stores(["epic"], art="replace"),
    ).resolve(["epic", "gog"])
    assert mixed.is_force


def test_scope_is_none_only_for_everything_in_a_full_run():
    full = sync_plan().resolve(["epic", "gog"])
    assert full.scope(full.fetched) is None
    assert full.scope(frozenset({"epic"})) == ["epic"]
    one = SyncPlan.for_stores(["epic"], fetch="cached").resolve(["epic"])
    assert one.scope(one.fetched) == ["epic"]


def test_queued_view_names_the_waiting_stores():
    plan = SyncPlan.for_stores(["gog"], fetch="force").merge(
        SyncPlan.for_stores(["epic"], art="missing"),
    )
    assert plan.queued_view() == {"kind": "force", "stores": ["epic", "gog"]}
    assert sync_plan().queued_view() == {"kind": "sync", "stores": None}
    assert SyncPlan.for_stores(["epic"], art="replace").queued_view() == {
        "kind": "artwork", "stores": ["epic"],
    }


def test_sync_plan_maps_the_library_sync_flags():
    assert sync_plan().everyone == StoreIntent("cached", "missing")
    assert sync_plan(force=True, resync_artwork=True).everyone == StoreIntent(
        "force", "replace",
    )
    assert sync_plan(fetch_artwork=False).everyone == StoreIntent("cached", "none")
    one = sync_plan(stores=["itch"], source="auth:itch")
    assert dict(one.stores) == {"itch": StoreIntent("cached", "missing")}
    assert one.source == "auth:itch"
    # A bare string is never a list of stores.
    assert not sync_plan(stores="itch").everyone.is_empty


def test_merge_keeps_every_source_and_changes_neither_input():
    a = SyncPlan.for_stores(["epic"], fetch="cached", source="auth:epic")
    b = SyncPlan.for_stores(["epic"], art="replace", source="manual")
    merged = a.merge(b)
    assert merged.sources == ("auth:epic", "manual")
    assert merged.source == "manual"
    assert dict(a.stores) == {"epic": StoreIntent("cached", "none")}
    assert dict(merged.stores) == {"epic": StoreIntent("cached", "replace")}
