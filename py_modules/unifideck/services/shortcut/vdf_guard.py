"""Put our changes back after Steam rewrites ``shortcuts.vdf``.

See :mod:`pending` for why. The file is only watched while something is
pending, and every repair starts from the file Steam just wrote, so Steam's
own changes are kept.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .pending import PendingChanges, apply_pending, load_record, record_path
from .persistence import file_signature, replace_if_unchanged, vdf_write_lock
from .vdf_read import VdfStatus, read_vdf_sync

logger = logging.getLogger(__name__)

POLL_SECONDS = 0.5
IDLE_POLL_SECONDS = 2.0

#: Steam can write again while a repair is being prepared. Each attempt
#: starts over from the newer file; the next poll picks up the rest.
_ATTEMPTS = 3


def repair_file(
    shortcuts_path: str, pending: PendingChanges, launcher: str = "",
) -> int:
    """Apply *pending* to the file; return the rows repaired. Blocking.

    No backup is taken: repairs can come several a second, and would push
    every useful copy out of the rotation.
    """
    for _ in range(_ATTEMPTS):
        seen = file_signature(shortcuts_path)
        read = read_vdf_sync(shortcuts_path)
        if read.status is not VdfStatus.PARSED:
            return 0
        count = apply_pending(read.data, pending, launcher)
        if count == 0:
            return 0
        if replace_if_unchanged(shortcuts_path, read.data, seen):
            logger.info(
                "[ShortcutGuard] Steam rewrote %s without our last changes, "
                "repaired %d shortcut(s)", shortcuts_path, count,
            )
            return count
    return 0


def repair_all(data_dir: str, launcher: str = "") -> int:
    """Repair every file that has pending changes. Blocking."""
    record = load_record(data_dir)
    return sum(
        repair_file(path, pending, launcher)
        for path, pending in record.files.items() if pending
    )


class ShortcutGuard:
    """Watches the files with pending changes for the plugin's lifetime."""

    def __init__(self, data_dir: str, launcher: str = "") -> None:
        """Store the paths; :meth:`start` begins watching."""
        self._data_dir = data_dir
        self._launcher = launcher
        self._task: asyncio.Task[None] | None = None
        self._watched: list[str] = []
        self._seen: Any = None

    def start(self) -> None:
        """Start watching. Needs a running event loop."""
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        """Stop watching."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            try:
                await self.check()
            except Exception:
                logger.exception(
                    "[ShortcutGuard] check failed: games added by the last "
                    "sync may be missing after Steam restarts",
                )
            await asyncio.sleep(
                POLL_SECONDS if self._watched else IDLE_POLL_SECONDS,
            )

    def _signatures(self) -> tuple[Any, ...]:
        return (
            file_signature(str(record_path(self._data_dir))),
            *(file_signature(path) for path in self._watched),
        )

    async def check(self) -> int:
        """Repair once if the record or a watched file moved."""
        if self._signatures() == self._seen:
            return 0
        async with vdf_write_lock():
            return await asyncio.to_thread(self._repair)

    def _repair(self) -> int:
        record = load_record(self._data_dir)
        self._watched = [path for path, item in record.files.items() if item]
        # Taken before the repair: a Steam write during it must be seen as
        # new on the next poll. The repair's own write costs one extra read.
        self._seen = self._signatures()
        return sum(
            repair_file(path, record.files[path], self._launcher)
            for path in self._watched
        )
