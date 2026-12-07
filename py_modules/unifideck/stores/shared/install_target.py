"""Tell the download queue where a game installs and how big it ends up.

Two optional keys ride in the store's progress dict:

* ``install_dir``: the game's own folder, not the storage root above it.
* ``install_total_bytes``: the finished install's size on disk.

The download worker samples that folder's size against that total to show
the install bar and the disk rate. A store sends each key once it is known,
and leaves a key out when its value would be a guess. A dict without
``percentage`` leaves the queue's progress as it was.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger(__name__)

INSTALL_DIR = "install_dir"
INSTALL_TOTAL_BYTES = "install_total_bytes"

TargetCallback = Callable[[Any], Awaitable[None]] | None


def install_target(
    install_dir: str | os.PathLike[str] | None,
    total_bytes: int | None = None,
) -> dict[str, Any]:
    """The progress keys for a known folder and size. Unknown values are left out."""
    keys: dict[str, Any] = {}
    if install_dir:
        keys[INSTALL_DIR] = os.fspath(install_dir)
    if isinstance(total_bytes, int) and not isinstance(total_bytes, bool) and total_bytes > 0:
        keys[INSTALL_TOTAL_BYTES] = total_bytes
    return keys


async def announce_install_target(
    progress_cb: TargetCallback,
    install_dir: str | os.PathLike[str] | None,
    total_bytes: int | None = None,
) -> None:
    """Send the known keys through ``progress_cb``. Never raises."""
    keys = install_target(install_dir, total_bytes)
    if progress_cb is None or not keys:
        return
    try:
        await progress_cb(keys)
    except Exception as e:
        logger.debug("[install_target] progress callback raised: %s", e)
