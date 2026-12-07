"""services/download/disk_progress.py — how much of an install is on disk.

Steam's Downloads page shows two things the store CLIs do not report:
"Installing files" (how much of the game is written) and "Disk usage" (how
fast). Both come from the game's own install directory: its allocated size,
sampled every few seconds while the install runs.

The directory is the real game folder each store reports
(``DownloadItem.install_dir``), never the base directory, so nothing else on
the disk counts: not a prefix being set up for another game, not a second
install. Allocated size, not apparent size: an in-flight file can be sparse,
and holes are not progress (see ``installed_size.dir_allocated_bytes``).

Because it counts what is already on disk, it stays right when a paused
install resumes, where a CLI's own counter starts again from zero.

The same sample keeps the install's disk space reserved (``space_reserve``):
what is still missing, held so nothing else can take it mid-install.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from unifideck.stores.shared.installed_size import dir_allocated_bytes

from .space_reserve import SpaceReserver

if TYPE_CHECKING:
    from .models import DownloadItem

_MIB = 1024 * 1024
#: Seconds between two walks of one install directory.
SAMPLE_INTERVAL_S = 2.0


@dataclass
class _Track:
    path: str = ""
    at: float = 0.0
    bytes: int = 0


class DiskProgressSampler:
    """Per-item sampler of the install directory's size and growth rate."""

    def __init__(
        self,
        interval_s: float = SAMPLE_INTERVAL_S,
        reserver: SpaceReserver | None = None,
    ) -> None:
        self._interval = interval_s
        self._tracks: dict[str, _Track] = {}
        self.reserver = reserver

    async def sample(self, item: DownloadItem, now: float | None = None) -> bool:
        """Update ``item.disk_bytes`` / ``item.disk_mbps``. True when measured.

        Not measured without an install directory or for an update (the
        folder already holds the whole game), and not again before the
        interval has passed. The space reservation is refreshed on the same
        beat, from the size known so far.
        """
        if item.is_update:
            return False
        now = time.monotonic() if now is None else now
        key = f"{item.store}:{item.game_id}"
        track = self._tracks.get(key)
        if track and track.path == item.install_dir and now - track.at < self._interval:
            return False
        measured = False
        if item.install_dir:
            size = await asyncio.to_thread(dir_allocated_bytes, item.install_dir)
            if track and track.path == item.install_dir and now > track.at:
                rate = max(0, size - track.bytes) / _MIB / (now - track.at)
                item.disk_mbps = round(rate, 2)
            item.disk_bytes = size
            measured = True
        self._tracks[key] = _Track(item.install_dir, now, item.disk_bytes)
        await self._reserve(item, key)
        return measured

    async def _reserve(self, item: DownloadItem, key: str) -> None:
        """Hold the space the install still needs, if a size is known.

        Only once the CLI has started writing. legendary, gogdl and maxima
        each compare free space with the game's size before they start; a
        reservation made earlier would read to them as used space and make
        them refuse a game that fits. They do not check again afterwards.
        """
        total = item.install_total_bytes or item.total_bytes
        if self.reserver is None or total <= 0 or item.status != "running":
            return
        if item.disk_bytes <= 0 and item.progress <= 0:
            return
        await asyncio.to_thread(
            self.reserver.update,
            key, item.install_path, item.install_dir, total, item.disk_bytes,
        )

    def forget(self, key: str) -> None:
        """Drop an item's history and its reservation (it stopped running)."""
        self._tracks.pop(key, None)
        if self.reserver is not None:
            self.reserver.release(key)
