"""Reading and logging the result of an artwork batch.

An artwork batch is one ``asyncio.gather(..., return_exceptions=True)``
over every game's artwork pass. Split out of ``event_handlers.py`` for the
550-LOC volumetry cap.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)


def batch_results(future: asyncio.Future[list[Any]]) -> list[Any] | None:
    """The gather's results, or ``None`` when the batch was cancelled.

    A cancelled batch shows up in two states and only one answers ``True``
    to ``future.cancelled()``: cancelling a ``gather(...,
    return_exceptions=True)`` usually leaves the gathering future *finished*
    carrying a ``CancelledError``. The old ``if future.cancelled(): return``
    guard therefore fell through and ``future.result()`` raised inside the
    done-callback, killing it before it could emit the artwork phase-done,
    which left the run open until the 1800s watchdog. That is why
    cancelling a sync mid-artwork stuck the bar.
    """
    if future.cancelled():
        return None
    try:
        return future.result()
    except asyncio.CancelledError:
        return None


def log_batch_result(
    future: asyncio.Future[list[Any]], label: str,
) -> None:
    """Log a completion summary for a batch artwork / metadata gather."""
    results = batch_results(future)
    if results is None:
        logger.info("%s batch was cancelled", label)
        return
    downloaded = sum(1 for r in results if r == "cover-saved")
    existing = sum(1 for r in results if r == "cover-exists")
    no_match = sum(1 for r in results if r == "no-cover-found")
    skipped = sum(1 for r in results if r == "skipped")
    # Cancelled children are counted apart from real errors. ``gather``
    # runs with ``return_exceptions=True``, so cancelling the batch does
    # not cancel the gathering future — each child's CancelledError comes
    # back as a *result*. Lumping those in with errors meant one
    # superseded 1242-game batch logged 1242 "artwork fetch error:
    # CancelledError" warnings describing nothing wrong.
    cancelled = sum(1 for r in results if isinstance(r, asyncio.CancelledError))
    errors = [
        r for r in results
        if isinstance(r, BaseException)
        and not isinstance(r, asyncio.CancelledError)
    ]
    logger.info(
        "%s artwork batch finished: %d covers saved, %d already on disk, "
        "%d no match, %d skipped, %d cancelled, %d errors — %d total",
        label, downloaded, existing, no_match, skipped, cancelled,
        len(errors), len(results),
    )
    for r in errors:
        logger.warning(
            "%s artwork fetch error: %s: %s", label, type(r).__name__, r,
        )
