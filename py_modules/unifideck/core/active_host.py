"""Which Unifideck runs on this device: the Unifideck Decky plugin or the Unifideck app.

Both use the same library, queue and shortcuts, so only one backend may run.
Two things settle it:

* ``active_host``: the user's choice, one word. No file means the plugin, so
  nothing changes for anyone who never installed the Unifideck app.
* ``.active_host.lock``: held by the running backend for as long as it lives.
  The kernel drops it when the process ends, however it ends.

The plugin steps aside when the Unifideck app is chosen and installed, or holds
the lock. It never steps aside for an older copy of itself: Decky starts the
new one before the old one has finished, and it has always been that way.
"""
from __future__ import annotations

import asyncio
import fcntl
import logging
import os
from pathlib import Path
from typing import IO

logger = logging.getLogger(__name__)

PLUGIN = "decky"
STANDALONE = "standalone"


def data_dir() -> Path:
    return Path.home() / ".local" / "share" / "unifideck"


def standalone_dir() -> Path:
    """Where the Unifideck app keeps its code. Never user data."""
    return Path.home() / ".local" / "lib" / "unifideck" / "app"


def this_host() -> str:
    """Which of the two this process is."""
    return STANDALONE if os.environ.get("UNIFIDECK_HOST") == STANDALONE else PLUGIN


def product_name() -> str:
    """The name of the running product, for logs and reports."""
    return "Unifideck app" if this_host() == STANDALONE else "Unifideck Decky plugin"


def chosen_host() -> str:
    """The user's choice. A Unifideck app that is gone cannot be the choice."""
    try:
        chosen = (data_dir() / "active_host").read_text(encoding="utf-8").strip()
    except OSError:
        return PLUGIN
    installed = (standalone_dir() / "main.py").is_file()
    return STANDALONE if chosen == STANDALONE and installed else PLUGIN


def choose_host(host: str) -> None:
    """Save the user's choice. It applies when the backends next start."""
    if host not in (PLUGIN, STANDALONE):
        raise ValueError(host)
    path = data_dir() / "active_host"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(host + "\n", encoding="utf-8")
    tmp.replace(path)


class HostLock:
    """The lock file, and who holds it."""

    def __init__(self) -> None:
        self._path = data_dir() / ".active_host.lock"
        self._file: IO[str] | None = None

    @property
    def held(self) -> bool:
        return self._file is not None

    def acquire(self) -> bool:
        """Take the lock if it is free. Never waits."""
        if self._file is not None:
            return True
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Append mode: opening must not wipe the name of the current holder.
        file = self._path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            file.close()
            return False
        file.seek(0)
        file.truncate()
        file.write(this_host())
        file.flush()
        self._file = file
        return True

    def holder(self) -> str | None:
        """The host that holds the lock, or ``None`` when it is free."""
        if self._file is not None:
            return this_host()
        try:
            with self._path.open("r", encoding="utf-8") as file:
                try:
                    fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except OSError:
                    return file.read().strip() or PLUGIN
        except OSError:
            return None
        return None

    def release(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None


def plugin_must_step_aside(lock: HostLock) -> bool:
    """Whether the plugin should start without doing anything."""
    if chosen_host() == STANDALONE:
        return True
    try:
        return not lock.acquire() and lock.holder() == STANDALONE
    except OSError as e:
        # An unusable lock file must not stop the plugin for everyone.
        logger.warning("[ActiveHost] cannot use the lock file: %s", e)
        return False


async def acquire_when_free(lock: HostLock) -> None:
    """Take the lock once an older copy of this host has let go of it."""
    while True:
        try:
            if lock.acquire():
                return
        except OSError:
            return
        await asyncio.sleep(2)
