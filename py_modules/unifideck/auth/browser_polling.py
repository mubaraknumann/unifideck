"""Polling-loop state for ``auth/browser.py``: the state dict, the timeout
result and the offline fast-fail. Split out to keep ``browser.py`` under the
volumetry cap.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from .browser_types import AuthCaptureResult
from .browser_url_parsing import (
    build_network_unreachable_result,
    is_navigation_error_url,
    is_oauth_relevant_url,
)

logger = logging.getLogger("unifideck.auth.browser")

# How long the browser may sit on navigation-error page(s) with no
# OAuth-relevant target before we declare the network unreachable and
# fail fast. Long enough to ride out a transient blip / partial
# recovery, far shorter than the 300s timeout.
_OFFLINE_GRACE_SECONDS = 20.0


def _init_polling_state() -> dict[str, Any]:
    """Build the mutable state dict passed through the polling loop.

    Four entries:

    * ``monitored_urls`` — dedups URL inspection across loop
      iterations; non-Epic URLs are added here after first sight.
    * ``logged_urls`` — dedups the "OAuth page detected" INFO log
      so a long-lived auth tab doesn't spam the log.
    * ``content_extract_first_attempt`` — tracks URLs we've
      already content-extracted from at least once, so failure
      logging escalates from DEBUG to INFO only on the first
      attempt per URL.
    * ``last_heartbeat`` — monotonic timestamp of the last
      heartbeat emit; the heartbeat helper resets it every 30s.
    * ``error_since`` — monotonic timestamp when the browser first
      landed on a navigation-error page with no OAuth-relevant
      target in sight; ``None`` while things look healthy. Drives
      the offline fast-fail grace window.
    """
    return {
        "monitored_urls": set(),
        "logged_urls": set(),
        "content_extract_first_attempt": set(),
        "last_heartbeat": 0.0,
        "error_since": None,
    }


def _make_timeout_result(
    state: dict[str, Any], start: float,
) -> AuthCaptureResult:
    """Build the timeout-failure result + emit the summary warning.

    Called once when ``wait_for_redirect`` hits its deadline
    without capturing anything. Log includes the count of
    distinct URLs seen so ops can tell "user abandoned the
    login" (zero unique URLs) from "user logged in but
    redirect never fired" (many unique URLs).
    """
    elapsed = time.monotonic() - start
    monitored = len(state["monitored_urls"])
    logger.warning(
        "[auth/browser] timeout after %.1fs — "
        "no code found in %d unique URLs",
        elapsed, monitored,
    )
    return AuthCaptureResult(
        success=False,
        error="timeout",
        elapsed_seconds=elapsed,
    )


def _check_offline_fastfail(
    all_targets: list[dict[str, Any]],
    state: dict[str, Any],
    start: float,
) -> AuthCaptureResult | None:
    """Fail fast when the browser is stuck offline.

    Returns a ``network_unreachable`` result once navigation-error
    pages have persisted for ``_OFFLINE_GRACE_SECONDS`` with no
    OAuth-relevant target seen; ``None`` otherwise (keep polling).

    The grace window matters: the network may recover mid-flow (the
    tester's log showed partial recovery after a restart), so a
    single error page must not abort the flow. Any OAuth-relevant
    target resets the timer — real progress means the network works
    for the login domain.
    """
    urls = [t.get("url", "") for t in all_targets if t.get("url")]
    if any(is_oauth_relevant_url(u) for u in urls):
        state["error_since"] = None
        return None
    if not any(is_navigation_error_url(u) for u in urls):
        state["error_since"] = None
        return None
    now = time.monotonic()
    if state["error_since"] is None:
        state["error_since"] = now
        return None
    if now - state["error_since"] >= _OFFLINE_GRACE_SECONDS:
        return build_network_unreachable_result(start)
    return None
