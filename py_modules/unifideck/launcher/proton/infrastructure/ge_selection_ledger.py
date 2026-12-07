"""infrastructure/ge_selection_ledger.py — when each Proton was last chosen for a game.

Steam keeps a game's Compatibility choice in ``config.vdf`` with no
timestamp, so nothing says a Proton was picked yesterday and switched away
from today. This file records it: each tool name Steam's
``CompatToolMapping`` named, or a launch ran with, and when that was last
seen. ``ge_prune`` keeps any GE-Proton seen here within its window.

Written by the plugin at startup and by the launcher on every launch, so it
is stdlib only (the launcher runs the system ``python3``) and every write is
a locked read-merge-write.
"""
from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .file_lock import flock_path

logger = logging.getLogger(__name__)

LEDGER = Path("~/.local/share/unifideck/ge_selection_seen.json").expanduser()
_LOCK_TIMEOUT_S = 5.0


def _lock_path() -> Path:
    return LEDGER.with_name(LEDGER.name + ".lock")


def _read() -> dict[str, Any]:
    """The ledger document, or ``{}`` if absent or unusable."""
    try:
        data = json.loads(LEDGER.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("tools"), dict):
        return {}
    if not isinstance(data.get("created_at"), (int, float)):
        return {}
    return data


def _write(data: dict[str, Any]) -> None:
    tmp = LEDGER.with_name(f"{LEDGER.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, sort_keys=True))
    os.replace(tmp, LEDGER)


def stamp(names: Iterable[str], now: float | None = None) -> None:
    """Record every name in ``names`` as chosen at ``now`` (best effort).

    The first stamp creates the ledger and sets ``created_at``. An unreadable
    ledger starts over, which restarts the window during which nothing is
    pruned.
    """
    now = time.time() if now is None else now
    wanted = {n for n in names if n}
    try:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with flock_path(_lock_path(), timeout_s=_LOCK_TIMEOUT_S) as held:
            if not held:
                logger.warning("[ge_ledger] lock busy; not recording %s", sorted(wanted))
                return
            data = _read() or {"created_at": now, "tools": {}}
            tools = data["tools"]
            for name in wanted:
                seen = tools.get(name)
                if not isinstance(seen, (int, float)) or seen < now:
                    tools[name] = now
            _write(data)
    except OSError as e:
        logger.warning("[ge_ledger] could not record %s: %s", sorted(wanted), e)


def age_seconds(now: float | None = None) -> float | None:
    """Seconds since the ledger was created, or None if there is none."""
    created = _read().get("created_at")
    if created is None:
        return None
    return (time.time() if now is None else now) - float(created)


def recent(window_s: float, now: float | None = None) -> set[str]:
    """Tool names last seen within ``window_s`` seconds of ``now``."""
    now = time.time() if now is None else now
    tools = _read().get("tools", {})
    return {
        name for name, seen in tools.items()
        if isinstance(seen, (int, float)) and now - seen <= window_s
    }
