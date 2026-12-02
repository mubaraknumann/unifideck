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
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from unifideck.stores.shared.installed_size import dir_allocated_bytes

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

    def __init__(self, interval_s: float = SAMPLE_INTERVAL_S) -> None:
        self._interval = interval_s
        self._tracks: dict[str, _Track] = {}

    async def sample(self, item: DownloadItem, now: float | None = None) -> bool:
        """Update ``item.disk_bytes`` / ``item.disk_mbps``. True when sampled.

        Skipped (returns False) without an install directory, for an update
        (the folder already holds the whole game), and when the last sample
        of this item is younger than the interval.
        """
        if not item.install_dir or item.is_update:
            return False
        now = time.monotonic() if now is None else now
        key = f"{item.store}:{item.game_id}"
        track = self._tracks.get(key)
        if track and track.path == item.install_dir and now - track.at < self._interval:
            return False
        size = await asyncio.to_thread(dir_allocated_bytes, item.install_dir)
        if track and track.path == item.install_dir and now > track.at:
            rate = max(0, size - track.bytes) / _MIB / (now - track.at)
            item.disk_mbps = round(rate, 2)
        self._tracks[key] = _Track(item.install_dir, now, size)
        item.disk_bytes = size
        return True

    def forget(self, key: str) -> None:
        """Drop an item's history (finished, cancelled or paused)."""
        self._tracks.pop(key, None)
