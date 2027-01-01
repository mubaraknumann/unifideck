"""Whether GOG offers cloud saves for a game, remembered on disk.

GOG's remote-config has an explicit ``cloudStorage.enabled`` flag per game. It
is the authority: the store page's "cloud saves" label is missing for some
games that do sync. Reading it costs three requests, so the answer is kept in
``gog_cloud_support.json`` and shared by the plugin and the launcher.

Only an explicit ``false`` means "no". A game GOG says nothing about, or a
request that failed, is unknown, and the sync is still tried. A "no" is asked
again after a week, because a developer can turn cloud saves on later.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SUPPORT_FILE = "gog_cloud_support.json"
_RECHECK_NO_AFTER_S = 7 * 24 * 3600


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def known_support(path: Path, game_id: str) -> bool | None:
    """The remembered answer, or ``None``. Reads one small file, no network."""
    entry = _load(path).get(game_id)
    enabled = entry.get("enabled") if isinstance(entry, dict) else None
    return enabled if isinstance(enabled, bool) else None


def check_support(path: Path, game_id: str) -> bool | None:
    """The remembered answer, asking GOG when there is none or a "no" is old.

    Blocking: call it from a worker thread.
    """
    known = known_support(path, game_id)
    if known is True or (known is False and not _is_old(path, game_id)):
        return known
    answer = _ask_gog(game_id)
    if answer is None:
        return known
    _remember(path, game_id, answer)
    return answer


def _is_old(path: Path, game_id: str) -> bool:
    checked = _load(path)[game_id].get("checked")
    if not isinstance(checked, (int, float)):
        return True
    return abs(time.time() - checked) > _RECHECK_NO_AFTER_S


def _ask_gog(game_id: str) -> bool | None:
    """GOG's own flag, or ``None`` when it gave no clear answer."""
    from unifideck.services.cloud_save.gog_cloud_api import (
        fetch_gog_client_id,
        fetch_gog_cloud_enabled,
    )
    try:
        client_id = fetch_gog_client_id(game_id)
        return fetch_gog_cloud_enabled(client_id) if client_id else None
    except Exception as e:
        logger.info("[GOGSync] cloud support check for %s failed: %s", game_id, e)
        return None


def _remember(path: Path, game_id: str, enabled: bool) -> None:
    from unifideck.config.config_persistence import atomic_write_json
    data = _load(path)
    data[game_id] = {"enabled": enabled, "checked": time.time()}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(path, data)
    except OSError as e:
        logger.warning("[GOGSync] could not save %s: %s", path, e)
