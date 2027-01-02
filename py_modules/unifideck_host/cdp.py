"""One DevTools session with Steam's UI.

Only evaluates code and reads objects. It never reloads, closes or restarts
anything in Steam.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)

TARGETS = "http://127.0.0.1:8080/json"
SHARED_CONTEXT = "SharedJSContext"


class CdpError(RuntimeError):
    """Steam's UI refused a command, or the code it ran threw."""


async def find_target(http: aiohttp.ClientSession) -> str | None:
    """The address of Steam's shared UI context, or ``None`` while it loads."""
    async with http.get(TARGETS, timeout=aiohttp.ClientTimeout(total=3)) as reply:
        pages = await reply.json(content_type=None)
    for page in pages:
        if page.get("title") == SHARED_CONTEXT:
            return str(page["webSocketDebuggerUrl"])
    return None


class Session:
    """Commands may overlap: each reply is matched by its id."""

    def __init__(self, socket: aiohttp.ClientWebSocketResponse) -> None:
        self._socket = socket
        self._next = 0
        self._waiting: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    async def read(self) -> None:
        """Deliver replies and events until Steam closes the socket."""
        try:
            async for message in self._socket:
                if message.type == aiohttp.WSMsgType.TEXT:
                    self._deliver(json.loads(message.data))
        finally:
            for future in self._waiting.values():
                if not future.done():
                    future.set_exception(ConnectionError("Steam's UI went away"))

    def _deliver(self, data: dict[str, Any]) -> None:
        future = self._waiting.pop(data.get("id", -1), None)
        if future is not None:
            if not future.done():
                future.set_result(data)
        elif "method" in data:
            self.events.put_nowait(data)

    async def send(
        self, method: str, params: dict[str, Any] | None = None, limit: float = 60,
    ) -> dict[str, Any]:
        self._next += 1
        key = self._next
        future = self._waiting[key] = asyncio.get_running_loop().create_future()
        await self._socket.send_json({"id": key, "method": method, "params": params or {}})
        try:
            reply = await asyncio.wait_for(future, limit)
        finally:
            self._waiting.pop(key, None)
        if "error" in reply:
            raise CdpError(f"{method}: {reply['error'].get('message')}")
        result: dict[str, Any] = reply["result"]
        return result

    async def evaluate(self, code: str, limit: float = 150) -> Any:
        result = await self.send(
            "Runtime.evaluate",
            {"expression": code, "awaitPromise": True, "returnByValue": True},
            limit,
        )
        if "exceptionDetails" in result:
            raise CdpError(describe_exception(result["exceptionDetails"]))
        return result["result"].get("value")

    async def share_module_scope(self, key: int) -> bool:
        """Give the page the top-level scope of the module behind ``held[key]``.

        Steam's components are private to their modules. Only a debugger can
        read a function's scope, so the page parks a function, and gets the
        scope of the module that made it in return.
        """
        function = (await self.send("Runtime.evaluate", {
            "expression": f"window.__unifideckScopes.held.get({int(key)})",
        }))["result"]
        if function.get("type") != "function":
            return False
        details = await self._properties(function["objectId"])
        chain = next(
            (p for p in details.get("internalProperties", []) if p["name"] == "[[Scopes]]"),
            None,
        )
        if chain is None:
            return False
        scopes = (await self._properties(chain["value"]["objectId"]))["result"]
        for scope in scopes:
            if str(scope["value"].get("description")).startswith("Module"):
                await self.send("Runtime.callFunctionOn", {
                    "objectId": scope["value"]["objectId"],
                    "arguments": [{"value": int(key)}],
                    "functionDeclaration":
                        "function(k){window.__unifideckScopes.got.set(k,this.object)}",
                })
                return True
        return False

    async def _properties(self, object_id: str) -> dict[str, Any]:
        return await self.send(
            "Runtime.getProperties", {"objectId": object_id, "ownProperties": True},
        )


@contextlib.asynccontextmanager
async def reading(session: Session) -> AsyncIterator[asyncio.Task[None]]:
    """Take in Steam's answers and events for as long as the block runs."""
    reader = asyncio.create_task(session.read())
    try:
        yield reader
    finally:
        reader.cancel()
        with contextlib.suppress(asyncio.CancelledError, ConnectionError):
            await reader


@contextlib.asynccontextmanager
async def connect() -> AsyncIterator[Session]:
    """A session for one errand. Raises ``ConnectionError`` without Steam."""
    try:
        async with aiohttp.ClientSession() as http:
            url = await find_target(http)
            if not url:
                raise ConnectionError("Steam's UI is not ready")
            async with http.ws_connect(url, max_msg_size=0) as socket:
                session = Session(socket)
                async with reading(session):
                    yield session
    except aiohttp.ClientError as e:
        raise ConnectionError("Steam is not running") from e


def describe_exception(details: dict[str, Any]) -> str:
    exception = details.get("exception") or {}
    return str(exception.get("description") or details.get("text") or details)
