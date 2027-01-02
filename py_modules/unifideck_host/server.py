"""The local server the UI inside Steam talks to.

Bound to 127.0.0.1. Every request must name this address (so a website cannot
reach it through DNS), and every call needs Steam's origin and the token of
this run. The token is handed to the page through the DevTools session only.
"""
from __future__ import annotations

import inspect
import json
import logging
import re
import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aiohttp import web

logger = logging.getLogger(__name__)

ORIGIN = "https://steamloopback.host"
_SCRIPT = re.compile(r"[\w.-]+\.js")
_CORS = {
    "Access-Control-Allow-Methods": "POST",
    "Access-Control-Allow-Headers": "content-type, x-unifideck-token",
    "Access-Control-Allow-Private-Network": "true",
    "Access-Control-Max-Age": "600",
}
Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]
#: Gets the arguments the UI sent.
HostCall = Callable[[dict[str, Any]], Awaitable[Any]]


class Server:
    def __init__(
        self, plugin: Any, ready: Callable[[], Awaitable[Any]],
        share_scope: Callable[[int], Awaitable[bool]], dist: Path,
        host_calls: dict[str, HostCall],
    ) -> None:
        self.token = secrets.token_urlsafe(32)
        self.port = 0
        self._plugin = plugin
        self._ready = ready
        self._share_scope = share_scope
        self._dist = dist
        self._host_calls = host_calls
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application(middlewares=[self._guard], client_max_size=32 * 2**20)
        app.router.add_get("/ui/{name}", self._script)
        app.router.add_route("OPTIONS", "/{path:.*}", self._preflight)
        app.router.add_post("/rpc", self._rpc)
        app.router.add_post("/scope", self._scope)
        app.router.add_post("/host", self._host)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", 0).start()
        self.port = self._runner.addresses[0][1]

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()

    @web.middleware
    async def _guard(self, request: web.Request, handler: Handler) -> web.StreamResponse:
        if request.headers.get("Host") != f"127.0.0.1:{self.port}":
            return web.Response(status=403)
        if request.method == "POST" and not self._allowed(request):
            return web.Response(status=403)
        reply = await handler(request)
        if request.headers.get("Origin") == ORIGIN:
            reply.headers["Access-Control-Allow-Origin"] = ORIGIN
        reply.headers["Cache-Control"] = "no-store"
        return reply

    def _allowed(self, request: web.Request) -> bool:
        given = request.headers.get("X-Unifideck-Token", "")
        return request.headers.get("Origin") == ORIGIN and secrets.compare_digest(
            given.encode(), self.token.encode(),
        )

    async def _script(self, request: web.Request) -> web.StreamResponse:
        name = request.match_info["name"]
        path = self._dist / name
        if not _SCRIPT.fullmatch(name) or not path.is_file():
            return web.Response(status=404)
        return web.Response(body=path.read_bytes(), content_type="text/javascript")

    async def _preflight(self, _request: web.Request) -> web.StreamResponse:
        return web.Response(status=204, headers=_CORS)

    async def _scope(self, request: web.Request) -> web.StreamResponse:
        found = await self._share_scope(int((await request.json())["id"]))
        return web.json_response({"ok": True, "result": found})

    async def _host(self, request: web.Request) -> web.StreamResponse:
        """What only the Unifideck app has: its own host, not the backend."""
        body = await request.json()
        action = self._host_calls.get(str(body.get("method")))
        if action is None:
            return web.json_response({"ok": False, "error": "unknown method"})
        try:
            return web.json_response({"ok": True, "result": await action(body.get("args") or {})})
        except Exception as e:
            logger.exception("host call failed")
            return web.json_response({"ok": False, "error": str(e)})

    async def _rpc(self, request: web.Request) -> web.StreamResponse:
        body = await request.json()
        name = str(body.get("method"))
        if not is_rpc(self._plugin, name):
            logger.warning("the UI called an unknown method: %s", name)
            return web.json_response({"ok": False, "error": f"unknown method {name}"})
        await self._ready()
        try:
            result = await getattr(self._plugin, name)(*(body.get("args") or []))
        except Exception as e:
            # The plugin's own wrapper answers errors; this is the wrapper's.
            logger.exception("call to %s failed", name)
            return web.json_response({"ok": False, "error": str(e)})
        return web.json_response({"ok": True, "result": result}, dumps=_dumps)


def is_rpc(plugin: Any, name: str) -> bool:
    """Public coroutine methods only: what Decky would let the UI call."""
    return not name.startswith("_") and inspect.iscoroutinefunction(
        getattr(type(plugin), name, None),
    )


def _dumps(value: Any) -> str:
    return json.dumps(value, default=str)
