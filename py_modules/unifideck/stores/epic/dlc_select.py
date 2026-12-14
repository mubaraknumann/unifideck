"""Epic DLC the user picked: list a game's owned DLC, install a chosen subset.

``legendary install --with-dlcs`` takes every owned DLC and has no way to
name some of them. So when the user picked DLC in the install modal
(``shared/dlc.read_dlc_choice``), the base game installs with
``--skip-dlcs`` and each picked DLC installs on its own run
(``legendary install <dlc app>``), which legendary puts in the base game's
folder. An update goes through the same path, so it updates exactly the
picked DLC and never adds the others. A game the user was never asked
about keeps ``--with-dlcs``.

The owned DLC come from legendary's own cache, no subprocess: a DLC's
``metadata/<app>.json`` names its base game in ``mainGameItem.id``, and
``assets.json`` lists what the account owns.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .legendary import legendary_config_dir

if TYPE_CHECKING:
    from .install import EpicInstaller, _RunOutcome

logger = logging.getLogger(__name__)


def _read_json(path: Path) -> Any:
    try:
        with path.open() as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _owned_app_names(config_dir: Path) -> set[str]:
    assets = _read_json(config_dir / "assets.json")
    if not isinstance(assets, dict):
        return set()
    return {
        item["app_name"] for items in assets.values() if isinstance(items, list)
        for item in items if isinstance(item, dict) and isinstance(item.get("app_name"), str)
    }


def owned_dlc(app_name: str, config_dir: Path | None = None) -> list[dict[str, Any]]:
    """``[{id, title, size_bytes}]`` owned DLC of ``app_name``, by title.

    ``id`` is the DLC's own legendary app name; ``size_bytes`` is None
    (legendary's cache has no size without fetching each manifest).
    """
    root = config_dir or legendary_config_dir()
    base = _read_json(root / "metadata" / f"{app_name}.json")
    catalog_id = base.get("metadata", {}).get("id") if isinstance(base, dict) else None
    if not catalog_id:
        return []
    owned = _owned_app_names(root)
    found = []
    for path in (root / "metadata").glob("*.json"):
        meta = _read_json(path)
        if not isinstance(meta, dict) or meta.get("app_name") not in owned:
            continue
        main = (meta.get("metadata") or {}).get("mainGameItem") or {}
        if main.get("id") == catalog_id and meta["app_name"] != app_name:
            found.append({
                "id": meta["app_name"],
                "title": meta.get("app_title") or meta["app_name"],
                "size_bytes": None,
            })
    return sorted(found, key=lambda d: str(d["title"]).lower())


async def install_with_chosen_dlc(
    installer: EpicInstaller, base: str, game_id: str,
    progress_cb: Callable[..., Awaitable[Any]] | None, tags: list[str] | None,
    chosen: list[str],
) -> _RunOutcome:
    """Install the base game without DLC, then each DLC in ``chosen``.

    The result is the base game's: a DLC that fails is logged by name and
    the rest still install, so one withheld DLC never costs the game.
    """
    outcome = await installer._run_install(base, game_id, False, progress_cb, tags)
    if outcome.rc != 0:
        return outcome
    for dlc_id in chosen:
        dlc_outcome = await installer._run_install(base, dlc_id, False, progress_cb, None)
        if dlc_outcome.rc != 0:
            logger.warning(
                "[EpicDlc] DLC %s of %s failed to install (exit %d): %s",
                dlc_id, game_id, dlc_outcome.rc, dlc_outcome.tail or "(no output)",
            )
    return outcome
