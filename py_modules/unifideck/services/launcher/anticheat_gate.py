"""Warn when an Easy Anti-Cheat Linux v2 game may not pass Epic's checks here.

A game in ``launcher/anticheat/games.EAC_V2_GAMES`` runs under
Proton only on a host Epic's anti-cheat accepts: Secure Boot, kernel
lockdown, TPM 2.0, IOMMU, not SteamOS. ``launcher/anticheat/host.py`` reads
those from ``/sys`` and ``/proc``, but its checks are only a guess at Epic's
rules, and Epic runs its own check with its own error. A guess that is
stricter than Epic's refused games that ran (#550: CachyOS players who
launched the game on 0.8.0 got "PC unsupported" on 0.8.1). So this never
stops a launch: it shows a warning toast and the game starts anyway.

* SteamOS: "No SteamOS support" (Epic excludes it for now);
* another failed check: "Anti-cheat may fail", tapping opens Epic's guide.

The log names every failed check and the path it read (CLAUDE.md rule 8). A
missing Proton EasyAntiCheat Runtime is warned about by the Epic launch
itself (``compat/epic.apply_eac_runtime_env``), not here.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from unifideck.launcher.types.context import LaunchContext

    from .service import LauncherService

logger = logging.getLogger(__name__)

_HEADER = "toasts.header.gameLaunch"


def _warning_key(ctx: LaunchContext) -> str | None:
    """The toast key when ``ctx`` may not pass Epic's checks here, else None."""
    from unifideck.launcher.anticheat.games import needs_eac_v2_host
    from unifideck.launcher.anticheat.host import host_status

    if not needs_eac_v2_host(ctx.store, ctx.game_id):
        return None
    status = host_status()
    if status.unknown:
        logger.info("[AntiCheatGate] host checks unreadable: %s", ", ".join(status.unknown))
    if status.eligible:
        return None
    logger.warning(
        "[AntiCheatGate] %s may fail Easy Anti-Cheat Linux v2; launching anyway. Failed: %s",
        ctx.game_key, status.describe_failures(),
    )
    if status.is_steamos:
        return "toasts.launcher.antiCheatSteamOs"
    return "toasts.launcher.antiCheatHostUnsupported"


async def warn_if_anticheat_host_unready(svc: LauncherService, ctx: LaunchContext) -> None:
    """Toast a warning when ``ctx`` may fail Epic's checks; never stops the launch."""
    from unifideck.launcher.anticheat.games import SETUP_GUIDE_URL
    from unifideck.launcher.game_title import resolve_title
    from unifideck.launcher.rpc import emit_stage

    key = _warning_key(ctx)
    if key is None:
        return
    title = resolve_title(ctx.game_key)
    try:
        await emit_stage(
            svc._bus, i18n_key=key, i18n_title_key=_HEADER, game_title=title,
            priority="normal", severity="warning", i18n_params={"game_key": title},
            action={
                "verb": "open-url",
                "args": [f"steam://openurl/{SETUP_GUIDE_URL}"],
                "i18n_label_key": "toasts.actions.openSetupGuide",
            },
        )
    except Exception as err:
        logger.warning("[AntiCheatGate] warning toast failed: %s", err)
