"""HostRPCMixin: is this backend the active one, and how to change that.

Works when the plugin has stepped aside for the Unifideck app, so it uses no
service: none of them exist then.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from unifideck.core import active_host, app_installer
from unifideck.core.paths import resolve_plugin_dir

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
        code = await app_installer.user_command(
            "systemctl", "--user", "disable", "--now", _SERVICE,
        )
        if code != 0:
            logger.warning(
                "[Host] could not stop %s (exit %s); the plugin waits for it",
                _SERVICE, code,
            )
        return {"stopped": code == 0}

    async def get_app_offer(self) -> Any:
        """The version of the Unifideck app the plugin can switch to.

        ``None`` while there is nothing to switch to: no release has the app,
        or this plugin came without the script that installs it.
        """
        if (active_host.standalone_dir() / "main.py").is_file():
            return {"installed": True, "version": None, "size": 0}
        updater = getattr(self, "_updater_service", None)
        if updater is None or not _install_script().is_file():
            return None
        release = await updater.latest_app_release()
        if release is None:
            return None
        return {"installed": False, "version": release.version, "size": release.size_bytes}

    async def switch_to_app(self, version: str | None) -> Any:
        """Install the Unifideck app and let it take over.

        ``version`` is ``None`` for an app that is already installed: that one
        only has to start. It asks Decky to reload this plugin, which then
        steps aside, so nothing may be left to do here afterwards.
        """
        downloads = getattr(getattr(self, "services", None), "download", None)
        if downloads and downloads.get_queue().get("current"):
            return {"started": False, "reason": "downloading"}
        if version is None:
            command = app_installer.start_command()
        else:
            command = app_installer.install_command(_install_script(), version)
        return {"started": await app_installer.start(command, switch=True), "reason": ""}

    async def get_app_install_status(self, total_bytes: int) -> Any:
        """How far :meth:`switch_to_app` is (``core/app_installer.py``)."""
        return await app_installer.status(total_bytes)


def _install_script() -> Path:
    return resolve_plugin_dir() / "install.sh"
