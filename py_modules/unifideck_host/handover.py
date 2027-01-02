"""Makes the Unifideck Decky plugin's folder unnecessary, so it can be deleted.

Every Unifideck shortcut runs the launcher in the plugin's folder. This moves
them to the Unifideck app's own launcher, through Steam, which keeps a shortcut's
ID and with it the playtime, artwork, collections and Proton choice. Then it
reads Steam's file back. Only when every shortcut is right does the user get
asked about the plugin; otherwise all of them are moved back.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from unifideck.config.config_persistence import atomic_write_json
from unifideck.core import active_host
from unifideck.services.shortcut.orphan_scan import _is_launcher_exe
from unifideck.services.shortcut.vdf_backup import newest_backup, rotate_and_snapshot
from unifideck.services.shortcut.vdf_read import entries_of, read_vdf_sync
from unifideck.utils.vdf_compat import find_steam_root

from . import paths
from .cdp import CdpError, Session

logger = logging.getLogger(__name__)

#: Steam writes its file within a second; this is for a busy device.
WRITE_WAIT_SECONDS = 20
RETRY_SECONDS = 60
UI_WAIT_SECONDS = 3
MAX_TRIES = 3
#: SteamID64 to the account number that names the userdata folder.
_ACCOUNT_MASK = 0xFFFFFFFF


class HandoverError(RuntimeError):
    """The shortcuts are not all where they should be."""


class ShortcutsLostError(HandoverError):
    """Steam's list is not the one we started from. Never try again: a retry
    would take the shorter list for the right one."""


@dataclass(frozen=True)
class Row:
    app_id: int
    exe: str
    start_dir: str


def _state_file() -> Path:
    return paths.RUNTIME / "handover.json"


def read_state() -> dict[str, Any]:
    try:
        state = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def save_state(**changes: Any) -> None:
    atomic_write_json(_state_file(), {**read_state(), **changes})


def own_launcher() -> Path:
    return paths.INSTALLED_APP / "bin" / "unifideck-launcher"


def plugin_launcher() -> Path:
    return paths.PLUGIN / "bin" / "unifideck-launcher"


def launcher_rows(vdf_path: Path) -> dict[int, Row]:
    """Unifideck's shortcuts in one file, by unsigned ID."""
    read = read_vdf_sync(str(vdf_path))
    if not read.trustworthy:
        raise HandoverError(f"{vdf_path} could not be read: {read.reason}")
    rows = {}
    for entry in entries_of(read.data).values():
        fields = {str(k).lower(): v for k, v in entry.items()}
        exe, app_id = str(fields.get("exe") or "").strip('"'), fields.get("appid")
        if isinstance(app_id, int) and _is_launcher_exe(exe, ""):
            row = Row(app_id & 0xFFFFFFFF, exe, str(fields.get("startdir") or ""))
            rows[row.app_id] = row
    return rows


def shortcut_files() -> list[Path]:
    root = find_steam_root()
    return sorted(root.glob("userdata/*/config/shortcuts.vdf")) if root else []


def uses_folder(folder: Path) -> int:
    """How many shortcuts, of any account here, run a launcher in ``folder``."""
    prefix = str(folder) + os.sep
    return sum(
        row.exe.startswith(prefix) or row.start_dir.strip('"').startswith(prefix)
        for path in shortcut_files()
        for row in launcher_rows(path).values()
    )


async def active_file(session: Session) -> Path:
    """The shortcuts of the account that is signed in to Steam now."""
    steam_id = await session.evaluate("String(App.m_CurrentUser?.strSteamID ?? '')", 10)
    if not str(steam_id).isdigit():
        raise HandoverError("nobody is signed in to Steam")
    account = str(int(steam_id) & _ACCOUNT_MASK)
    for path in shortcut_files():
        if path.parts[-3] == account:
            return path
    raise HandoverError(f"account {account} has no shortcuts file")


def plan_moves(rows: dict[int, Row], source: Path, target: Path) -> list[list[Any]]:
    """``[id, exe, start folder]`` for each shortcut that runs ``source``."""
    old_bin, new_bin = str(source.parent), str(target.parent)
    return [
        [row.app_id, f'"{target}"', row.start_dir.replace(old_bin, new_bin)]
        for row in rows.values()
        if row.exe == str(source) or old_bin in row.start_dir
    ]


async def move_shortcuts(session: Session, source: Path, target: Path) -> int:
    """Point every shortcut from ``source`` at ``target``. Returns how many.

    Raises :class:`HandoverError` unless Steam's file shows all of them moved
    and no shortcut added, lost or renumbered.
    """
    if not os.access(target, os.X_OK):
        raise HandoverError(f"{target} cannot be run")
    path = await active_file(session)
    before = await asyncio.to_thread(launcher_rows, path)
    moves = plan_moves(before, source, target)
    if not moves:
        return 0
    await session.evaluate(
        f"(()=>{{for(const [id,exe,dir] of {json.dumps(moves)}){{"
        "SteamClient.Apps.SetShortcutExe(id,exe);"
        "SteamClient.Apps.SetShortcutStartDir(id,dir)}})()", 60,
    )
    problem = HandoverError("Steam did not save the change")
    for _ in range(WRITE_WAIT_SECONDS * 2):
        await asyncio.sleep(0.5)
        try:
            await asyncio.to_thread(_check_moved, path, before, source)
        except HandoverError as e:
            problem = e  # Steam may be in the middle of writing the file
        else:
            return len(moves)
    raise problem


def _check_moved(path: Path, before: dict[int, Row], source: Path) -> None:
    now = launcher_rows(path)
    if now.keys() != before.keys():
        raise ShortcutsLostError(
            f"{len(before.keys() - now.keys())} shortcut(s) missing, "
            f"{len(now.keys() - before.keys())} unexpected"
        )
    left = len(plan_moves(now, source, source))
    if left:
        raise HandoverError(f"{left} shortcut(s) still run {source}")


class Handover:
    """Moves the shortcuts once it is safe, then lets the UI ask."""

    def __init__(
        self, session: Callable[[], Session | None], busy: Callable[[], bool],
        restart: Callable[[], Any],
    ) -> None:
        self._session = session
        self._busy = busy
        self._restart = restart

    async def run(self) -> None:
        """Runs while the host does. Ends when there is nothing left to do."""
        tries = 0
        if read_state().get("blocked"):
            logger.warning("an earlier move lost shortcuts: the plugin stays")
            return
        while paths.plugin_installed() and tries < MAX_TRIES:
            session = self._session()
            if session is None or self._busy() or await _game_running(session):
                await asyncio.sleep(
                    UI_WAIT_SECONDS if session is None else RETRY_SECONDS,
                )
                continue
            try:
                if await self._step(session):
                    return
                await asyncio.sleep(UI_WAIT_SECONDS)
                continue
            except ShortcutsLostError as e:
                save_state(blocked=str(e))
                logger.exception(
                    "moving the shortcuts stopped and the plugin must stay. "
                    "The list from before is %s",
                    newest_backup(str(active_host.data_dir())),
                )
                return
            except (HandoverError, CdpError, ConnectionError, TimeoutError, OSError) as e:
                tries += 1
                logger.warning(
                    "the shortcuts stay with the Unifideck Decky plugin for now, so it "
                    "must stay installed: %s", e,
                )
            await asyncio.sleep(RETRY_SECONDS)

    async def _step(self, session: Session) -> bool:
        await _take_shortcuts(session)
        if not read_state().get("launcher_moved"):
            # New shortcuts must use it as well: that is set at start.
            save_state(launcher_moved=True)
            await self._restart()
            return True
        if not read_state().get("asked") and await asyncio.to_thread(can_delete_plugin):
            # The session exists before the UI does: nobody may be there yet.
            shown = await session.evaluate(
                "window.__unifideckStandalone?.askAboutPlugin() ?? false", 10,
            )
            if not shown:
                return False
            save_state(asked=True)
        return True


async def _take_shortcuts(session: Session) -> None:
    """Move what still runs the plugin's launcher, or leave all of it there."""
    source, target = plugin_launcher(), own_launcher()
    path = await active_file(session)
    if not plan_moves(await asyncio.to_thread(launcher_rows, path), source, target):
        return
    await asyncio.to_thread(rotate_and_snapshot, str(path), str(active_host.data_dir()))
    try:
        count = await move_shortcuts(session, source, target)
    except HandoverError:
        with contextlib.suppress(HandoverError):
            await move_shortcuts(session, target, source)
        raise
    logger.info("%d shortcuts now run the Unifideck app's launcher", count)


async def _game_running(session: Session) -> bool:
    return bool(await session.evaluate("(SteamUIStore.RunningApps ?? []).length", 10))


def can_delete_plugin() -> bool:
    """True when nothing needs the plugin's folder any more."""
    return (
        paths.plugin_installed()
        and bool(read_state().get("launcher_moved"))
        and not read_state().get("blocked")
        and os.access(own_launcher(), os.X_OK)
        and uses_folder(paths.PLUGIN) == 0
    )


async def delete_plugin(session: Session) -> bool:
    """Remove the plugin through Decky, which owns the folder.

    Only the plugin's code goes. Decky has no part in the library, saves,
    settings or sign-ins, which live elsewhere.
    """
    if not await asyncio.to_thread(can_delete_plugin):
        logger.error("not deleting the plugin: something still uses its folder")
        return False
    asked = await session.evaluate(
        "(async()=>{if(!window.DeckyBackend)return false;"
        "window.DeckyPluginLoader?.deckyState?.closeActivePlugin?.();"
        "await window.DeckyBackend.call('utilities/uninstall_plugin','Unifideck');"
        "return true})()", 40,
    )
    for _ in range(30):
        if not asked or not paths.PLUGIN.exists():
            break
        await asyncio.sleep(0.5)
    gone = not paths.PLUGIN.exists()
    if gone:
        logger.info("the Unifideck Decky plugin is deleted")
    else:
        logger.error(
            "the Unifideck Decky plugin is still in %s: %s", paths.PLUGIN,
            "Decky did not remove it" if asked else "Decky is not running",
        )
    return gone
