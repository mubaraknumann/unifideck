"""Uninstalls the Unifideck app, and its data if the user wants that.

* **Keep**: only the app goes. The shortcuts stay in Steam and work again once
  the app is back in the same place. With the Unifideck Decky plugin installed
  they are handed to it.
* **Delete**: first the same cleanup as "Remove all Unifideck data", with the
  same choices for installed games and saves (``core/cleanup_scope.py``).
"""
from __future__ import annotations

import json
import logging
import shutil
import sys
from pathlib import Path
from typing import Any

from unifideck.core import active_host, cleanup_sweeps
from unifideck.core.cleanup_scope import CleanupScope

from . import cdp, decky, handover, paths, service

logger = logging.getLogger(__name__)

#: Deleting large games takes a while.
CLEANUP_SECONDS = 1800


async def clean_up(scope: CleanupScope) -> list[str]:
    """Delete the user's data. Returns the folders that could not be deleted.

    Through the UI when it is there: it also takes the shortcuts and
    collections out of the running Steam. Otherwise with the backend alone.
    """
    try:
        async with cdp.connect() as session:
            answer = await session.evaluate(
                "(async()=>{const c=window.__unifideckStandalone?.cleanUp;"
                f"return c?JSON.stringify(await c({json.dumps(_choice(scope))})):null}})()",
                CLEANUP_SECONDS,
            )
    except (cdp.CdpError, ConnectionError, TimeoutError, OSError) as e:
        logger.warning("cleaning up without Steam: %s", e)
        answer = None
    result = json.loads(answer) if answer else await _clean_up_alone(scope)
    if not result or "deleted_games" not in result:
        raise RuntimeError("the cleanup did not finish")
    return list(result.get("failed_folders") or [])


def _choice(scope: CleanupScope) -> dict[str, bool]:
    return {"deleteGames": scope.delete_games, "deleteSaves": scope.delete_saves}


async def _clean_up_alone(scope: CleanupScope) -> dict[str, Any]:
    service.stop_service()
    service.prepare_environment()
    plugin = service.load_plugin()
    await plugin._main()
    try:
        answer = await plugin.perform_full_cleanup(scope.delete_games, scope.delete_saves)
    finally:
        await plugin._unload()
    if not answer.get("success"):
        raise RuntimeError(str(answer.get("error")))
    data: dict[str, Any] = answer["data"]
    await _forget_in_steam(data.get("deleted_app_ids") or [])
    return data


async def _forget_in_steam(app_ids: list[int]) -> None:
    """A running Steam keeps deleted shortcuts, and can write them back."""
    ids = json.dumps([app_id & 0xFFFFFFFF for app_id in app_ids])
    try:
        async with cdp.connect() as session:
            await session.evaluate(
                f"for(const id of {ids})SteamClient.Apps.RemoveShortcut(id)", 60,
            )
    except (cdp.CdpError, ConnectionError, TimeoutError, OSError):
        logger.info("Steam is not running: the file alone is enough")


async def hand_shortcuts_back() -> int:
    """Give the shortcuts to the plugin. Best effort: nothing waits for it."""
    async with cdp.connect() as session:
        return await handover.move_shortcuts(
            session, handover.own_launcher(), handover.plugin_launcher(),
        )


async def remove_app(scope: CleanupScope | None) -> None:
    """Remove the app. ``scope`` is what was cleaned up, ``None`` to keep all."""
    service.stop_service(disable=True)
    if scope is None and paths.plugin_installed():
        try:
            count = await hand_shortcuts_back()
            print(f"{count} shortcuts launch through the Unifideck Decky plugin again.")
        except (OSError, RuntimeError, TimeoutError) as e:
            print("The shortcuts still point at the app. A library sync in the "
                  f"Unifideck Decky plugin fixes that. ({e})")
    active_host.choose_host(active_host.PLUGIN)
    await decky.reload_plugin(step_aside=False)
    paths.UNIT.unlink(missing_ok=True)
    service.systemctl("daemon-reload")
    if scope is None:
        # The next install decides anew about the shortcuts and the plugin.
        (paths.RUNTIME / "handover.json").unlink(missing_ok=True)
    else:
        _sweep_leftovers(scope)
    _delete(paths.INSTALLED_APP)


def _sweep_leftovers(scope: CleanupScope) -> None:
    """What the backend wrote while it was shutting down, and the logs."""
    cleanup_sweeps.sweep_data_dir(scope.kept_entries)
    _delete(paths.LOGS.parent)
    if scope.delete_games:
        # Settings of kept games (folders, chosen versions) are in there.
        _delete(Path.home() / ".config" / "unifideck")


def _delete(folder: Path) -> None:
    """Delete one folder of ours. A link is only unlinked, never followed."""
    if folder.is_symlink():
        folder.unlink()
    elif folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)


def start_from_service(scope: CleanupScope | None) -> list[str]:
    """The command that removes the app from outside its own service."""
    command = [
        "systemd-run", "--user", "--collect", "--quiet",
        sys.executable, "-I", str(paths.APP / "bin" / "unifideck-host"), "uninstall",
    ]
    if scope is None:
        return [*command, "--keep-data"]
    command += ["--delete-data", "--cleaned"]
    if scope.delete_games:
        command.append("--delete-games")
    if scope.delete_saves:
        command.append("--delete-saves")
    return command
