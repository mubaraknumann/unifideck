"""Install-options RPC mixin: what the install modal asks before a download.

Every route here answers one question of ``useInstallFlow`` before
``install_game`` queues the download:

* ``get_anticheat_status`` — can this machine run a game that needs an Easy
  Anti-Cheat Linux v2 host (``launcher/anticheat/``)? Informs, never blocks;
* ``get_install_components`` / ``set_install_components`` — the optional
  components of an Epic Selective Downloads title (``stores/epic/sdl.py``);
* ``get_install_dlc`` / ``set_install_dlc`` — which owned DLC of an Epic or
  GOG game to install (``stores/shared/dlc.py``).

A pick is saved per game; the install reads it, and so does every later
install, repair and update. A lookup failure answers "nothing to choose",
so the install goes ahead as it did before the picker existed.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from unifideck.core.types.identifiers import (
    InvalidIdentifierError,
    validate_game_id,
    validate_store_id,
)
from unifideck.rpc.errors import RpcError

logger = logging.getLogger(__name__)


def _validate_pair(store: str, game_id: str) -> tuple[str, str]:
    """Validate ``(store, game_id)`` at the RPC boundary, or raise ``invalid_identifier``."""
    try:
        return validate_store_id(store), validate_game_id(game_id)
    except InvalidIdentifierError as e:
        raise RpcError("invalid_identifier", reason=str(e)) from e


def _clean_ids(ids: Any) -> list[str]:
    return [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []


class InstallOptionsRPCMixin:
    """Anti-cheat status, optional components and DLC, asked before an install."""

    registry: Any

    def _store_with(self, store: str, method: str) -> Any:
        """The store adapter when it has ``method``, else None."""
        target = self.registry.get_store(store)
        return target if target is not None and hasattr(target, method) else None

    async def get_anticheat_status(self, store: str, game_id: str) -> Any:
        """Whether this machine can run a game that needs EAC Linux v2.

        ``applies`` is False for every game outside
        ``anticheat/games.EAC_V2_GAMES``; for those, the host checks
        (``anticheat/host.py``) and Epic's setup guide.
        """
        from unifideck.launcher.anticheat.games import SETUP_GUIDE_URL, needs_eac_v2_host
        from unifideck.launcher.anticheat.host import host_status

        store, game_id = _validate_pair(store, game_id)
        if not needs_eac_v2_host(store, game_id):
            return {"success": True, "applies": False}
        status = await asyncio.to_thread(host_status)
        return {"success": True, "applies": True, "guide_url": SETUP_GUIDE_URL, **status.to_dict()}

    async def get_install_components(self, store: str, game_id: str) -> Any:
        """``{options: {key: name}, selected}`` optional components, and the last pick."""
        store, game_id = _validate_pair(store, game_id)
        target = self._store_with(store, "get_install_component_options")
        if target is None:
            return {"success": True, "options": {}, "selected": None}
        try:
            found = await target.get_install_component_options(game_id)
        except Exception:
            logger.exception("[install_options] components of %s/%s failed", store, game_id)
            return {"success": True, "options": {}, "selected": None}
        return {"success": True, **found}

    async def set_install_components(self, store: str, game_id: str, keys: list[str]) -> Any:
        """Save the optional components every later install of a game takes."""
        store, game_id = _validate_pair(store, game_id)
        target = self._store_with(store, "set_install_components")
        if target is None:
            return {"success": False, "error": "no_install_components"}
        await asyncio.to_thread(target.set_install_components, game_id, _clean_ids(keys))
        return {"success": True}

    async def get_install_dlc(self, store: str, game_id: str) -> Any:
        """``{dlc: [{id, title, size_bytes}], selected}`` owned DLC, and the last pick."""
        from unifideck.stores.shared.dlc import read_dlc_choice

        store, game_id = _validate_pair(store, game_id)
        target = self._store_with(store, "get_install_dlc_options")
        if target is None:
            return {"success": True, "dlc": [], "selected": None}
        try:
            dlc = await target.get_install_dlc_options(game_id)
        except Exception:
            logger.exception("[install_options] DLC of %s/%s failed", store, game_id)
            return {"success": True, "dlc": [], "selected": None}
        return {"success": True, "dlc": dlc, "selected": read_dlc_choice(store, game_id)}

    async def set_install_dlc(self, store: str, game_id: str, dlc_ids: list[str]) -> Any:
        """Save the DLC every later install, repair and update of a game takes."""
        store, game_id = _validate_pair(store, game_id)
        target = self._store_with(store, "set_install_dlc")
        if target is None:
            return {"success": False, "error": "no_install_dlc"}
        await asyncio.to_thread(target.set_install_dlc, game_id, _clean_ids(dlc_ids))
        return {"success": True}
