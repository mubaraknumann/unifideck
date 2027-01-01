"""HostRPCMixin: is this backend the active one, and how to change that.

Works when the plugin has stepped aside for the Unifideck app, so it uses no
service: none of them exist then.
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from unifideck.core import active_host

logger = logging.getLogger(__name__)

_SERVICE = "unifideck.service"


class HostRPCMixin:
    """Plugin or Unifideck app."""

    #: Set by ``Plugin._main`` when the Unifideck app runs instead.
    _stepped_aside: bool = False

    async def get_host_state(self) -> Any:
        """Whether this backend does the work, for the UI that loads it."""
        return {"active": not self._stepped_aside, "host": active_host.this_host()}

    async def switch_to_plugin(self) -> Any:
        """Make the plugin the active one and stop the Unifideck app.

        The caller then reloads the plugin through Decky, which starts it
        normally.
        """
        await asyncio.to_thread(active_host.choose_host, active_host.PLUGIN)
        code = await _systemctl("disable", "--now", _SERVICE)
        if code != 0:
            logger.warning(
                "[Host] could not stop %s (exit %s); the plugin waits for it",
                _SERVICE, code,
            )
        return {"stopped": code == 0}


async def _systemctl(*args: str) -> int:
    """``systemctl --user``. Decky's environment lacks the user bus address."""
    env = {**os.environ, "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
    env.pop("LD_LIBRARY_PATH", None)
    try:
        proc = await asyncio.create_subprocess_exec(
            "systemctl", "--user", *args, env=env,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        return await asyncio.wait_for(proc.wait(), 40)
    except (OSError, TimeoutError) as e:
        logger.warning("[Host] systemctl %s failed: %s", args[0], e)
        return -1
