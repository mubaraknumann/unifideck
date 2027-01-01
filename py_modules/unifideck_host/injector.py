"""Keeps Unifideck's UI in Steam: puts it in, and again after Steam reloads."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

import aiohttp

from . import decky, paths
from .cdp import CdpError, Session, describe_exception, find_target

logger = logging.getLogger(__name__)
page_log = logging.getLogger("steam.page")

#: More UI resets than this within the window means we may be the cause.
MAX_RESETS = 3
RESET_WINDOW_SECONDS = 180


class ResetGuard:
    """Stops injecting when Steam's UI keeps going down."""

    def __init__(self) -> None:
        self._times: list[float] = []
        self.tripped = False

    def record(self, now: float) -> bool:
        """Count one reset. True while it is still fine to inject."""
        self._times = [t for t in self._times if now - t < RESET_WINDOW_SECONDS] + [now]
        if len(self._times) > MAX_RESETS:
            self.tripped = True
        return not self.tripped


class Injector:
    def __init__(self, dist: Path) -> None:
        self._dist = dist
        self._build = _build_id(dist)
        self.session: Session | None = None
        self.address: tuple[int, str] = (0, "")
        self._guard = ResetGuard()
        self._tasks: set[asyncio.Task[None]] = set()
        self.status = "waiting for Steam"

    async def share_scope(self, key: int) -> bool:
        return self.session is not None and await self.session.share_module_scope(key)

    async def run(self) -> None:
        """Stay attached to Steam for as long as the host runs."""
        delay = 1.0
        async with aiohttp.ClientSession() as http:
            while True:
                with contextlib.suppress(
                    aiohttp.ClientError, ConnectionError, TimeoutError, OSError, ValueError,
                ):
                    url = await find_target(http)
                    if url:
                        async with http.ws_connect(url, max_msg_size=0) as socket:
                            delay = 1.0
                            await self._attached(Session(socket))
                        self.status = "waiting for Steam"
                        logger.info("Steam's UI went away, waiting for it")
                await asyncio.sleep(delay)
                delay = min(delay * 1.5, 5.0)

    async def remove_ui(self) -> None:
        """Take Unifideck out of Steam: nothing would answer it any more."""
        if self.session is None:
            return
        try:
            await self.session.evaluate("window.__unifideckStandalone?.dismount()", 5)
        except (CdpError, ConnectionError, TimeoutError) as e:
            logger.warning(
                "could not take Unifideck out of Steam, it stays on screen "
                "until Steam restarts: %s", e,
            )

    async def _attached(self, session: Session) -> None:
        self.session = session
        reader = asyncio.create_task(session.read())
        try:
            since = time.time() * 1000
            await session.send("Page.enable")
            await session.send("Runtime.enable")
            await self._inject("attached")
            while not reader.done():
                try:
                    event = await asyncio.wait_for(session.events.get(), 2)
                except TimeoutError:
                    continue
                self._handle(event, since)
        finally:
            self.session = None
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, ConnectionError):
                await reader

    def _handle(self, event: dict[str, Any], since: float) -> None:
        method, params = event["method"], event["params"]
        if method == "Page.domContentEventFired":
            task = asyncio.create_task(self._reinject())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        elif params.get("timestamp", since) < since - 500:
            return  # history that Runtime.enable replays
        elif method == "Runtime.exceptionThrown":
            page_log.error("%s", describe_exception(params["exceptionDetails"])[:2000])
        elif method == "Runtime.consoleAPICalled":
            _log_console(params)

    async def _reinject(self) -> None:
        if not self._guard.record(time.monotonic()):
            self.status = "off: Steam's UI kept restarting"
            logger.error(
                "Steam's UI restarted more than %d times in %d s. Unifideck's "
                "UI stays out of Steam until the service restarts",
                MAX_RESETS, RESET_WINDOW_SECONDS,
            )
            return
        with contextlib.suppress(ConnectionError, TimeoutError):
            await self._inject("Steam's UI reloaded")

    async def _inject(self, why: str) -> None:
        if self.session is None or self._guard.tripped:
            return
        port, token = self.address
        config = json.dumps({
            "port": port, "token": token, "build": self._build,
            "decky": await decky.is_running(),
            "plugin": paths.plugin_installed(),
        })
        started = time.monotonic()
        try:
            answer = await self.session.evaluate(
                f"(async()=>{{const c={config};"
                "const m=await import(`http://127.0.0.1:${c.port}/ui/boot.js?b=${c.build}`);"
                "return JSON.stringify(await m.start(c))})()",
            )
        except CdpError:
            self.status = "failed, see the log"
            logger.exception("Unifideck's UI did not start in Steam")
            return
        self.status = "running"
        logger.info("UI in Steam (%s) after %.1fs: %s", why, time.monotonic() - started, answer)


def _build_id(dist: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(dist.glob("*.js")):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def _log_console(params: dict[str, Any]) -> None:
    words = [str(a.get("value", a.get("description", ""))) for a in params.get("args", [])]
    text = " ".join(words)[:2000]
    if params.get("type") in ("error", "warning") and "nifideck" in text:
        page_log.warning("%s", text)
    elif words and words[0].startswith("[Unifideck]"):
        page_log.info("%s", text)
