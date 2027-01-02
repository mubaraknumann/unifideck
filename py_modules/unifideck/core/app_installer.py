"""Installs or updates the Unifideck app from inside Unifideck.

``install.sh`` does the work, and it stops the service on the way. So it runs
in a unit of its own (``systemd-run``), and says how far it is in a small file
that whichever Unifideck runs next can read: one word on the first line, and
after a failure the reason on the second.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path
from typing import Any

from . import active_host

logger = logging.getLogger(__name__)

#: One name, so a second install cannot start while one runs.
_UNIT = "unifideck-install.service"
_RUNNING = ("starting", "downloading", "installing")
_VERSION = re.compile(r"[\w.]+")
#: For a command that does not report by itself.
_REPORT_RESULT = (
    'if "$@"; then echo done; else echo failed; fi > "$UNIFIDECK_STATUS"'
)


def status_file() -> Path:
    return active_host.data_dir() / "standalone" / "install_status"


def install_command(script: Path, version: str) -> list[str]:
    """Install one released version with ``script``, an ``install.sh``."""
    if not _VERSION.fullmatch(version):
        raise ValueError(version)
    return ["sh", str(script), "--version", version]


def start_command() -> list[str]:
    """Make the app that is already installed the active one."""
    app = active_host.standalone_dir()
    own = app / "python" / "bin" / "python3.14"
    # Never ``sys.executable``: in the plugin that is Decky itself.
    python = str(own) if own.is_file() else "/usr/bin/python3"
    return [
        "sh", "-c", _REPORT_RESULT, "sh",
        python, "-I", str(app / "bin" / "unifideck-host"), "start",
    ]


async def start(command: list[str], *, switch: bool = False) -> bool:
    """Run ``command`` on its own. False when it, or another one, cannot.

    ``switch``: the plugin hands over to the app. The app then has no update
    to report.
    """
    if await is_running():
        return False
    path = status_file()
    await asyncio.to_thread(_mark_switch, switch)
    await asyncio.to_thread(_write, path, "starting")
    code = await user_command(
        "systemd-run", "--user", "--collect", "--quiet", f"--unit={_UNIT}",
        f"--setenv=UNIFIDECK_STATUS={path}", *command,
    )
    if code != 0:
        await asyncio.to_thread(_write, path, "failed")
    return code == 0


async def is_running() -> bool:
    return (await status())["state"] in _RUNNING


async def status(total_bytes: int = 0) -> dict[str, Any]:
    """``state``, ``percent`` of the download, ``reason`` after a failure, and
    whether it was a ``switch`` from the plugin."""
    state, reason = await asyncio.to_thread(_read)
    if state in _RUNNING and await user_command(
        "systemctl", "--user", "is-active", "--quiet", _UNIT,
    ) != 0:
        # It may have finished between the two questions.
        state, reason = await asyncio.to_thread(_read)
        if state in _RUNNING:
            state, reason = "failed", "it was interrupted."
    percent = 0
    if state == "downloading" and total_bytes > 0:
        percent = min(100, await asyncio.to_thread(_downloaded) * 100 // total_bytes)
    return {"state": state, "reason": reason, "percent": percent, "switch": _switch_file().is_file()}


async def forget() -> None:
    """The user has seen the result."""
    await asyncio.to_thread(status_file().unlink, True)
    await asyncio.to_thread(_mark_switch, False)


def _switch_file() -> Path:
    return status_file().with_name("install_is_switch")


def _mark_switch(on: bool) -> None:
    if on:
        _switch_file().parent.mkdir(parents=True, exist_ok=True)
        _switch_file().touch()
    else:
        _switch_file().unlink(missing_ok=True)


def _write(path: Path, state: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state + "\n", encoding="utf-8")


def _read() -> tuple[str, str]:
    try:
        lines = status_file().read_text(encoding="utf-8").splitlines()
    except OSError:
        return "none", ""
    return (lines[0] if lines else "none"), (lines[1] if len(lines) > 1 else "")


def _downloaded() -> int:
    """Bytes so far, in the folder ``install.sh`` works in."""
    packages = active_host.standalone_dir().parent.glob(".install.*/package.tar.xz")
    return max((p.stat().st_size for p in packages), default=0)


async def user_command(*command: str) -> int:
    """Run a ``systemctl --user`` kind of command. Decky's environment lacks
    the address of the user's bus, and its libraries break other programs."""
    env = {**os.environ, "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
    env.pop("LD_LIBRARY_PATH", None)
    try:
        proc = await asyncio.create_subprocess_exec(
            *command, env=env,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        return await asyncio.wait_for(proc.wait(), 40)
    except (OSError, TimeoutError) as e:
        logger.warning("[AppInstaller] %s failed: %s", command[0], e)
        return -1
