"""Removing old GE-Proton versions Unifideck installed (``ge_prune``).

Pins every keep rule: only trees carrying our manifest for their own tag,
never the newest two, never the managed latest, never anything a game is
set to (by directory or by the internal name Steam stores), never anything
chosen or launched within the last week, never a tree a process uses, and
nothing at all until the choice ledger is a week old.
"""
from __future__ import annotations

import json
import os
import threading

import pytest

from unifideck.launcher.proton.infrastructure import (
    ge_installer,
    ge_marker,
    ge_prune,
    ge_repair,
    ge_selection_ledger,
    proton_integrity,
    selector,
)

_DAY = 24 * 3600
_NOW = 1_800_000_000.0
_OLD_LEDGER = _NOW - 30 * _DAY


@pytest.fixture
def compat(tmp_path, monkeypatch):
    root = tmp_path / "compatibilitytools.d"
    root.mkdir()
    monkeypatch.setattr(ge_installer, "COMPAT_TOOLS_DIR", root)
    monkeypatch.setattr(ge_installer, "_SCAN_ROOTS", (str(root),))
    monkeypatch.setattr(ge_marker, "read_cached_latest_tag", lambda: None)
    monkeypatch.setattr(selector, "saved_proton_tools", set)
    monkeypatch.setattr(selector, "get_unifideck_proton_tool", lambda: None)
    monkeypatch.setattr(selector, "steam_mapped_tools", set)
    monkeypatch.setattr(ge_prune, "in_use_by_process", lambda _p: False)
    return root


def _ge(compat, tag, *, ours=True, manifest_tag=None):
    """A GE tree with GE's own ``compatibilitytool.vdf`` (internal name ``<tag>-x86_64``)."""
    root = compat / tag
    lib = root / "files/lib/wine/x86_64-windows"
    lib.mkdir(parents=True)
    (lib / "kernel32.dll").write_bytes(b"x")
    (root / "proton").write_text("#!/usr/bin/env python3\n")
    (root / "proton").chmod(0o755)
    internal = f"{tag}-x86_64"
    (root / "compatibilitytool.vdf").write_text(
        '"compatibilitytools"\n{\n  "compat_tools"\n  {\n'
        f'    "{internal}"\n    {{\n      "install_path" "."\n'
        f'      "display_name" "{internal}"\n'
        '      "from_oslist" "windows"\n      "to_oslist" "linux"\n    }\n  }\n}\n'
    )
    if ours:
        manifest = {"format": proton_integrity.MANIFEST_FORMAT, "tag": manifest_tag or tag,
                    "tarball_sha512": "0", "files": {}, "links": {}}
        (root / proton_integrity.MANIFEST_NAME).write_text(json.dumps(manifest))
    proton_integrity.protect_wine_libs(root)
    return root


def _ledger(created_at=_OLD_LEDGER, tools=None):
    ge_selection_ledger.LEDGER.write_text(
        json.dumps({"created_at": created_at, "tools": tools or {}}),
    )


def _remaining(compat):
    return sorted(p.name for p in compat.iterdir())


def test_removes_old_unused_versions_and_keeps_the_newest_two(compat):
    for tag in ("GE-Proton11-5", "GE-Proton11-7", "GE-Proton11-9", "GE-Proton11-16"):
        _ge(compat, tag)
    _ledger()

    removed = ge_prune.prune_old_ges(now=_NOW)

    # 11-16 and 11-9 are the newest two by version number (a string sort
    # would rank 11-9 above 11-16).
    assert removed == ["GE-Proton11-5", "GE-Proton11-7"]
    assert _remaining(compat) == ["GE-Proton11-16", "GE-Proton11-9"]


def test_never_touches_a_tree_without_our_manifest_for_its_own_tag(compat):
    for tag in ("GE-Proton11-15", "GE-Proton11-16"):
        _ge(compat, tag)
    _ge(compat, "GE-Proton11-1", ours=False)
    _ge(compat, "GE-Proton11-2", manifest_tag="GE-Proton11-16")
    _ledger()

    assert ge_prune.prune_old_ges(now=_NOW) == []
    assert "GE-Proton11-1" in _remaining(compat)
    assert "GE-Proton11-2" in _remaining(compat)


def test_a_games_steam_choice_keeps_its_version_by_internal_name(compat, monkeypatch):
    for tag in ("GE-Proton11-3", "GE-Proton11-11", "GE-Proton11-12", "GE-Proton11-16"):
        _ge(compat, tag)
    # Steam stores the tool's internal name, not its directory name.
    monkeypatch.setattr(
        selector, "steam_mapped_tools", lambda: {"GE-Proton11-11-x86_64", "GE-Proton11-3"},
    )
    _ledger()

    assert ge_prune.prune_old_ges(now=_NOW) == []


def test_keeps_the_managed_latest(compat, monkeypatch):
    for tag in ("GE-Proton11-1", "GE-Proton11-15", "GE-Proton11-16"):
        _ge(compat, tag)
    monkeypatch.setattr(ge_marker, "read_cached_latest_tag", lambda: "GE-Proton11-1")
    _ledger()

    assert ge_prune.prune_old_ges(now=_NOW) == []


def test_a_choice_within_seven_days_keeps_its_version(compat):
    for tag in ("GE-Proton11-1", "GE-Proton11-2", "GE-Proton11-15", "GE-Proton11-16"):
        _ge(compat, tag)
    _ledger(tools={
        "GE-Proton11-1-x86_64": _NOW - 6 * _DAY,
        "GE-Proton11-2-x86_64": _NOW - 8 * _DAY,
    })

    assert ge_prune.prune_old_ges(now=_NOW) == ["GE-Proton11-2"]


def test_nothing_is_removed_until_the_ledger_is_a_week_old(compat):
    for tag in ("GE-Proton11-1", "GE-Proton11-15", "GE-Proton11-16"):
        _ge(compat, tag)

    assert ge_prune.prune_old_ges(now=_NOW) == []  # no ledger at all
    _ledger(created_at=_NOW - 6 * _DAY)
    assert ge_prune.prune_old_ges(now=_NOW) == []
    assert "GE-Proton11-1" in _remaining(compat)


def test_a_tree_a_process_uses_is_kept(compat, monkeypatch):
    for tag in ("GE-Proton11-1", "GE-Proton11-15", "GE-Proton11-16"):
        _ge(compat, tag)
    monkeypatch.setattr(ge_prune, "in_use_by_process", lambda p: p.name == "GE-Proton11-1")
    _ledger()

    assert ge_prune.prune_old_ges(now=_NOW) == []


def test_read_only_wine_libs_are_removed_without_leftovers(compat):
    for tag in ("GE-Proton11-1", "GE-Proton11-15", "GE-Proton11-16"):
        _ge(compat, tag)
    _ledger()

    assert ge_prune.prune_old_ges(now=_NOW) == ["GE-Proton11-1"]
    assert not any(p.name.startswith(".") for p in compat.iterdir())


def test_the_process_scan_sees_a_mapped_file(tmp_path, monkeypatch):
    tree = tmp_path / "GE-Proton11-1"
    tree.mkdir()
    proc = tmp_path / "proc"
    (proc / "42").mkdir(parents=True)
    (proc / "42" / "maps").write_text(f"7f00-7f01 r-xp 0 00:00 1 {tree}/files/lib/libwine.so\n")
    (proc / "self").mkdir()
    monkeypatch.setattr(ge_prune, "_PROC", proc)

    assert ge_prune.in_use_by_process(tree)
    assert not ge_prune.in_use_by_process(tmp_path / "GE-Proton11-2")


def test_the_process_scan_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(ge_prune, "_PROC", tmp_path / "missing")

    assert ge_prune.in_use_by_process(tmp_path)


# ── the ledger ───────────────────────────────────────────────────────

def test_stamp_keeps_the_latest_time_and_created_at():
    ge_selection_ledger.stamp(["A"], now=100.0)
    ge_selection_ledger.stamp(["A", "B"], now=200.0)
    ge_selection_ledger.stamp(["A"], now=150.0)

    data = json.loads(ge_selection_ledger.LEDGER.read_text())
    assert data == {"created_at": 100.0, "tools": {"A": 200.0, "B": 200.0}}
    assert ge_selection_ledger.recent(60, now=250.0) == {"A", "B"}
    assert ge_selection_ledger.recent(60, now=300.0) == set()


def test_concurrent_stamps_lose_nothing():
    names = [f"tool-{i}" for i in range(8)]
    threads = [threading.Thread(target=ge_selection_ledger.stamp, args=([n],)) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert set(json.loads(ge_selection_ledger.LEDGER.read_text())["tools"]) == set(names)
    assert not [p for p in ge_selection_ledger.LEDGER.parent.iterdir() if p.suffix == ".tmp"]


def test_a_corrupt_ledger_restarts_the_wait():
    ge_selection_ledger.LEDGER.write_text("{not json")

    assert ge_selection_ledger.age_seconds() is None
    ge_selection_ledger.stamp(["A"], now=500.0)
    assert ge_selection_ledger.age_seconds(now=600.0) == 100.0


# ── wiring ───────────────────────────────────────────────────────────

async def test_startup_records_steam_choices_before_pruning(monkeypatch):
    from unittest.mock import MagicMock

    from unifideck.services.proton_service import ProtonService

    order = []
    monkeypatch.setattr(selector, "steam_mapped_tools", lambda: {"GE-Proton11-3"})
    monkeypatch.setattr(ge_selection_ledger, "stamp", lambda names: order.append(("stamp", names)))
    monkeypatch.setattr(ge_prune, "prune_old_ges", lambda: order.append("prune") or [])

    await ProtonService(MagicMock())._prune_old_ges()

    assert order == [("stamp", {"GE-Proton11-3"}), "prune"]


def test_a_launch_records_the_proton_it_ran_with():
    from unifideck.launcher.proton import prefix_setup

    prefix_setup._record_choice("GE-Proton11-11-x86_64")

    assert ge_selection_ledger.recent(60) == {"GE-Proton11-11-x86_64"}


def test_resolve_ge_tags_maps_internal_names_to_dirs(compat):
    _ge(compat, "GE-Proton11-11")
    os.makedirs(compat / "Proton-GE Latest")

    assert ge_repair.resolve_ge_tags({"GE-Proton11-11-x86_64", "Proton-GE Latest"}) == {
        "GE-Proton11-11",
    }
