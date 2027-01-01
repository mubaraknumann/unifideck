"""Asks Decky to reload its Unifideck, so it steps aside or comes back.

Goes through Decky's own page connection: no root, and Decky stops and starts
the plugin the way it always does.
"""
from __future__ import annotations

import asyncio
import json
import logging

from .cdp import CdpError, connect

logger = logging.getLogger(__name__)

#: The plugin's UI reads this before it touches Steam (``src/platform/host.ts``).
ASIDE_KEY = "unifideck:standalone-active"


async def is_running() -> bool:
    """Whether Decky's service is up, loaded in Steam or about to be."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "systemctl", "is-active", "--quiet", "plugin_loader",
        )
        return await asyncio.wait_for(proc.wait(), 5) == 0
    except (OSError, TimeoutError):
        return False


async def reload_plugin(*, step_aside: bool) -> bool:
    """False when Decky is not running or did not take the request."""
    flag = (
        f"localStorage.setItem({json.dumps(ASIDE_KEY)},'1')" if step_aside
        else f"localStorage.removeItem({json.dumps(ASIDE_KEY)})"
    )
    code = (
        f"(async()=>{{{flag};"
        "if(!window.DeckyBackend||!window.DeckyPluginLoader)return false;"
        # Decky would keep showing the open panel of the code it replaces.
        "window.DeckyPluginLoader.deckyState?.closeActivePlugin?.();"
        "await window.DeckyBackend.call('loader/reload_plugin','Unifideck');return true})()"
    )
    try:
        async with connect() as session:
            return bool(await session.evaluate(code, 20))
    except (CdpError, OSError, TimeoutError) as e:
        logger.warning("could not ask Decky to reload the plugin: %s", e)
        return False
