#!/usr/bin/env python3
"""Show what "Remove all Unifideck data" would delete here. Deletes nothing.

    python3 scripts/preview_cleanup.py            # all three choices
    python3 scripts/preview_cleanup.py games      # keep | games | all

Uses the cleanup's own tables (``core/cleanup_scope.py``) and folder search
(``core/game_folders.py``), so the lists match what a real run finds.
"""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "py_modules"))

from unifideck.core import game_folders, marker_sweep
from unifideck.core.cleanup_scope import DEVICE_IDENTITY, CleanupScope
from unifideck.launcher.proton.infrastructure import (
    ge_installer,
    ge_prune,
    ge_repair,
    selector,
)
from unifideck.services.shortcut.games_map import parse_games_map
from unifideck.stores.gamevault.markers import load_all_install_info
from unifideck.utils import vdf_compat

DATA = Path("~/.local/share/unifideck").expanduser()
SCOPES = {
    "keep": CleanupScope(),
    "games": CleanupScope(delete_games=True),
    "all": CleanupScope(delete_games=True, delete_saves=True),
}


def size(path: Path) -> int:
    if not path.is_dir() or path.is_symlink():
        return path.lstat().st_size
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(root, name)).st_size
    return total


def show(title: str, paths: list[Path], sizes: dict[Path, int]) -> None:
    for path in paths:
        if path not in sizes:
            sizes[path] = size(path)
    print(f"\n  {title}: {sum(sizes[p] for p in paths) / 1e9:.1f} GB")
    large = [p for p in paths if sizes[p] >= 1e6]
    for path in sorted(large, key=lambda p: -sizes[p]):
        print(f"    {sizes[path] / 1e6:10.1f} MB  {path}")
    small = sorted(p.name for p in paths if sizes[p] < 1e6)
    if small:
        print(f"    under 1 MB: {', '.join(small)}")


def recorded_folders() -> set[str]:
    rows = parse_games_map((DATA / "games.map").read_text(encoding="utf-8"))
    found = {e.work_dir for e in rows.values() if e.work_dir and e.exe != "xcloud"}
    found |= {str(i.get("install_path") or "") for i in load_all_install_info().values()}
    with contextlib.suppress(sqlite3.Error, OSError):
        uri = f"file:{DATA}/butler/butler.db?mode=ro"
        with contextlib.closing(sqlite3.connect(uri, uri=True)) as conn:
            caves = conn.execute("SELECT COUNT(*) FROM caves").fetchone()[0]
            print(f"\n  itch.io installs, not listed below: {caves}")
    return found


def game_paths(scope: CleanupScope) -> list[Path]:
    roots = game_folders.library_roots(None)
    folders = {Path(f) for f in recorded_folders() if f}
    folders |= {d for d, _s, _g in marker_sweep.iter_marked_dirs(roots)}
    for store in ("battlenet", "ubisoft") if scope.delete_saves else ("battlenet",):
        folders |= set(game_folders.marked_prefixes(roots, store))
        with contextlib.suppress(OSError, ValueError):
            rows = json.loads((DATA / f"{store}_id_map.json").read_text())
            folders |= {Path(r["prefix_path"]) for r in rows.values() if r.get("prefix_path")}
    live = {f for f in folders if f.is_dir()}
    return [f for f in live if not any(o != f and f.is_relative_to(o) for o in live)]


def protons() -> list[Path]:
    rows = vdf_compat.compat_tool_rows(selector._read_steam_config_vdf())
    used = {t for app, t in rows.items() if app < 0x80000000}
    ours = ge_prune._ours(ge_installer.COMPAT_TOOLS_DIR)
    return [ours[tag] for tag in set(ours) - ge_repair.resolve_ge_tags(used)]


def main() -> int:
    names = sys.argv[1:] or list(SCOPES)
    sizes: dict[Path, int] = {}
    for name in names:
        scope = SCOPES[name]
        print(f"\n===== {name}: {scope} =====")
        kept = scope.kept_entries
        entries = sorted(DATA.iterdir())
        show("Unifideck data deleted", [e for e in entries if e.name not in kept], sizes)
        show("Unifideck data kept", [e for e in entries if e.name in kept], sizes)
        if scope.delete_games:
            show("Game folders deleted", game_paths(scope), sizes)
            if not scope.delete_saves:
                print("    also prefixes/battlenet, inside the kept prefixes folder")
            show("GE-Proton deleted (unless another app's shortcut uses it)", protons(), sizes)
    print("\nAlways kept (device identity):", ", ".join(sorted(DEVICE_IDENTITY)))
    print("Logins inside kept folders are deleted in every mode.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
