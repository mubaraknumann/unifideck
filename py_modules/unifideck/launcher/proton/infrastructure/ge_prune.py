"""infrastructure/ge_prune.py — remove old GE-Proton versions Unifideck installed.

The startup install adds every new GE-Proton release and nothing removed the
old ones, so they piled up at ~1.6 GB each. This removes a GE-Proton
directory only when every rule below holds:

* Unifideck installed it: it carries our integrity manifest, and the
  manifest names the same tag as the directory. A GE that another tool or
  the user put there never has one, and is never touched.
* it is not one of the :data:`KEEP_NEWEST` newest of those versions;
* nothing will launch with it (``ge_repair.ge_trees_in_use``: the managed
  latest, the Unifideck default, saved pins and every game's Steam
  Compatibility choice). A game's own choice always wins;
* no game was set to it, or launched with it, within
  :data:`RECENT_SELECTION_DAYS` (``ge_selection_ledger``). Until the ledger
  is that old, nothing is removed at all;
* no running process has a file inside it open or mapped.

Runs once per plugin start, after the install and the audit, under the
install lock. A directory is first renamed to ``.<tag>.old-<pid>``, so a
removal cut short is finished by ``ge_repair.sweep_stale_staging`` later.
"""
from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path

from unifideck.utils import vdf_compat

from . import ge_installer, ge_marker, ge_repair, ge_selection_ledger, proton_integrity, selector
from .external_ge import parse_ge_version
from .ge_install_lock import install_lock

logger = logging.getLogger(__name__)

KEEP_NEWEST = 2
RECENT_SELECTION_DAYS = 7
_WINDOW_S = RECENT_SELECTION_DAYS * 24 * 3600
_PROC = Path("/proc")


def _ours(compat: Path) -> dict[str, Path]:
    """GE-Proton dirs in ``compat`` that carry our manifest for their own tag."""
    found: dict[str, Path] = {}
    try:
        entries = list(compat.iterdir()) if compat.is_dir() else []
    except OSError as e:
        logger.warning("[ge_prune] could not scan %s: %s", compat, e)
        return found
    for entry in entries:
        if not ge_repair.GE_DIR_RE.match(entry.name) or entry.is_symlink():
            continue
        manifest = proton_integrity.load_manifest(entry)
        if manifest is not None and manifest.get("tag") == entry.name:
            found[entry.name] = entry
    return found


def _newest(tags: set[str]) -> set[str]:
    """The :data:`KEEP_NEWEST` highest versions among ``tags``."""
    versions: dict[str, tuple[int, int]] = {}
    for tag in tags:
        version = parse_ge_version(tag)
        if version is not None:
            versions[tag] = version
    ranked = sorted(versions, key=versions.__getitem__)
    return set(ranked[-KEEP_NEWEST:])


def _proc_uses(pid_dir: Path, root: str) -> bool:
    """Whether one process runs from, or has mapped, a file under ``root``."""
    try:
        if os.readlink(pid_dir / "exe").startswith(root):
            return True
    except OSError:
        pass
    try:
        with open(pid_dir / "maps", encoding="utf-8", errors="replace") as f:
            return any(root in line for line in f)
    except OSError:
        return False


def in_use_by_process(path: Path) -> bool:
    """Whether any process we can see uses a file inside ``path``.

    Fails closed: if ``/proc`` cannot be listed, the tree counts as in use.
    """
    root = str(path.resolve()) + "/"
    try:
        pids = [p for p in _PROC.iterdir() if p.name.isdigit()]
    except OSError:
        return True
    return any(_proc_uses(pid_dir, root) for pid_dir in pids)


def _keep_set(ours: set[str], now: float) -> set[str]:
    keep = _newest(ours)
    cached = ge_marker.read_cached_latest_tag()
    if cached:
        keep.add(cached)
    keep |= set(ge_repair.ge_trees_in_use())
    keep |= ge_repair.resolve_ge_tags(ge_selection_ledger.recent(_WINDOW_S, now))
    return keep


def _remove(tag: str, path: Path) -> bool:
    """Rename ``path`` aside, then delete it. True once it is gone."""
    size_mb = ge_repair._tree_bytes(path) // (1024 * 1024)
    aside = path.with_name(f".{tag}.old-{os.getpid()}")
    try:
        path.rename(aside)
    except OSError as e:
        logger.warning("[ge_prune] could not move %s aside: %s", path, e)
        return False
    shutil.rmtree(aside, ignore_errors=True)
    if aside.exists():
        logger.warning(
            "[ge_prune] %s only partly removed; %s is cleared on a later start", tag, aside,
        )
    logger.info("[ge_prune] removed old GE-Proton %s (%d MB)", tag, size_mb)
    return True


def prune_old_ges(now: float | None = None) -> list[str]:
    """Remove the GE-Proton versions the module rules allow; return their tags."""
    now = time.time() if now is None else now
    age = ge_selection_ledger.age_seconds(now)
    if age is None or age < _WINDOW_S:
        logger.info(
            "[ge_prune] not removing old GE-Proton versions yet: Proton choices "
            "are recorded for %d days first", RECENT_SELECTION_DAYS,
        )
        return []
    with install_lock():
        ours = _ours(ge_installer.COMPAT_TOOLS_DIR)
        return _remove_unkept(ours, _keep_set(set(ours), now))


def prune_all_unused(foreign_shortcuts: set[int]) -> list[str]:
    """Remove every GE-Proton we installed that nothing outside Unifideck uses.

    For "Remove all Unifideck data" with the games: no version is kept for
    being new or recently used. The ownership and running-process rules still
    hold, and so does a choice made in Steam for one of its own games, for
    ``foreign_shortcuts`` (unsigned appids) or as the default.
    """
    rows = vdf_compat.compat_tool_rows(selector._read_steam_config_vdf())
    if not rows:
        logger.warning(
            "[ge_prune] Steam's Proton choices could not be read from "
            "config/config.vdf; removing no GE-Proton version",
        )
        return []
    # Steam keeps the choice of a shortcut that is gone, so a non-Steam appid
    # (2**31 and up) counts only when its shortcut still exists.
    used = {
        tool for app_id, tool in rows.items()
        if app_id < 0x80000000 or app_id in foreign_shortcuts
    }
    with install_lock():
        ours = _ours(ge_installer.COMPAT_TOOLS_DIR)
        return _remove_unkept(ours, ge_repair.resolve_ge_tags(used))


def _remove_unkept(ours: dict[str, Path], keep: set[str]) -> list[str]:
    """Remove ``ours`` minus ``keep`` and whatever a process still uses."""
    removed: list[str] = []
    for tag in sorted(set(ours) - keep, key=lambda t: parse_ge_version(t) or (0, 0)):
        path = ours[tag]
        if in_use_by_process(path):
            logger.info("[ge_prune] keeping %s: a running process uses it", tag)
            continue
        if _remove(tag, path):
            removed.append(tag)
    return removed
