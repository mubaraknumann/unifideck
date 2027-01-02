"""Waits for the network after a boot.

The app starts with the user's session, a few seconds before the Wi-Fi is up.
Without waiting, everything that asks a store at start fails once.
"""
from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)

#: 4 to 7 seconds on a Steam Deck. Offline, the app starts after this long.
WAIT_SECONDS = 15
#: Later than this the network had its chance: a restart is never held up.
BOOT_SECONDS = 120
#: Any name the app needs anyway.
_NAME = "github.com"


async def wait_after_boot() -> None:
    """Return once names resolve, or after ``WAIT_SECONDS``."""
    if _uptime() > BOOT_SECONDS:
        return
    started = time.monotonic()
    while not await _resolves():
        if time.monotonic() - started >= WAIT_SECONDS:
            logger.warning("no network after %d s, starting without it", WAIT_SECONDS)
            return
        await asyncio.sleep(0.5)
    logger.info("network ready after %.1f s", time.monotonic() - started)


def _uptime() -> float:
    return time.clock_gettime(time.CLOCK_BOOTTIME)


async def _resolves() -> bool:
    try:
        await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(_NAME, 443), 3)
    except (OSError, TimeoutError):
        return False
    return True
