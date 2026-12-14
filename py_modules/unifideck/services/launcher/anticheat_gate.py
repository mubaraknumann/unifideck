"""Refuse an Easy Anti-Cheat Linux v2 game this machine cannot run, and say why.

A game in ``launcher/anticheat/games.EAC_V2_GAMES`` (Fortnite) runs under
Proton only on a host Epic's anti-cheat can attest: Secure Boot, kernel
lockdown, TPM 2.0, IOMMU, and not SteamOS. Starting it anywhere else only
ends in an anti-cheat error after a long wait, so the launch stops here with
a toast instead:

* SteamOS: "not on SteamOS" (Epic excludes it outright for now);
* another failed check: "PC unsupported", tapping opens Epic's setup guide;
* Steam's Proton EasyAntiCheat Runtime missing: "Needs EAC", tapping opens
  Steam's install dialog.

The log names every failed check and the path it read (CLAUDE.md rule 8).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from unifideck.core.types import Result

from .error_toasts import emit_launch_error_toast

if TYPE_CHECKING:
    from typing import Any

    from unifideck.launcher.types.context import LaunchContext

    from .service import LauncherService

logger = logging.getLogger(__name__)

_HEADER = "toasts.header.gameLaunch"


def _refusal(ctx: LaunchContext) -> tuple[str, str, dict[str, Any]] | None:
    """``(reason, toast key, action)`` when ``ctx`` must not launch here."""
    from unifideck.launcher.anticheat.games import SETUP_GUIDE_URL, needs_eac_v2_host
    from unifideck.launcher.anticheat.host import host_status
    from unifideck.launcher.anticheat.runtime import EAC_RUNTIME_APPID, installed_eac_runtime
    from unifideck.utils.vdf_compat import steam_library_dirs

    if not needs_eac_v2_host(ctx.store, ctx.game_id):
        return None
    status = host_status()
    if status.unknown:
        logger.info("[AntiCheatGate] host checks unreadable: %s", ", ".join(status.unknown))
    if not status.eligible:
        logger.warning(
            "[AntiCheatGate] %s needs an Easy Anti-Cheat Linux v2 host; failed: %s",
            ctx.game_key, status.describe_failures(),
        )
        guide = {
            "verb": "open-url",
            "args": [f"steam://openurl/{SETUP_GUIDE_URL}"],
            "i18n_label_key": "toasts.actions.openSetupGuide",
        }
        if status.is_steamos:
            return "anticheat_steamos", "toasts.launcher.antiCheatSteamOs", guide
        return "anticheat_host_unsupported", "toasts.launcher.antiCheatHostUnsupported", guide
    if installed_eac_runtime(steam_library_dirs()) is None and not ctx.env_overrides.get("PROTON_EAC_RUNTIME"):
        logger.warning("[AntiCheatGate] %s needs Steam's Proton EasyAntiCheat Runtime", ctx.game_key)
        return "eac_runtime_missing", "toasts.launcher.eacRuntimeMissing", {
            "verb": "open-url",
            "args": [f"steam://install/{EAC_RUNTIME_APPID}"],
            "i18n_label_key": "toasts.actions.installFromSteam",
        }
    return None


async def refuse_if_anticheat_blocked(svc: LauncherService, ctx: LaunchContext) -> Result | None:
    """A failure result (after its toast) when ``ctx`` cannot run here, else None."""
    refusal = _refusal(ctx)
    if refusal is None:
        return None
    reason, key, action = refusal
    await emit_launch_error_toast(
        svc, ctx, i18n_key=key, i18n_title_key=_HEADER, action=action, tag="AntiCheatGate",
    )
    return Result(success=False, error=reason, error_code=reason, store=ctx.store)
