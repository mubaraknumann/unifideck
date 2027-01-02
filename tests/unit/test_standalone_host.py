"""The Unifideck app's host: server rules, scopes, reset guard, taking over."""
from __future__ import annotations

import asyncio
import json
import os

import aiohttp
import pytest
from unifideck_host import decky, paths, service
from unifideck_host.cdp import Session
from unifideck_host.injector import MAX_RESETS, RESET_WINDOW_SECONDS, Injector, ResetGuard
from unifideck_host.server import ORIGIN, Server

from unifideck.core import active_host
from unifideck.core.active_host import HostLock
from unifideck.core.paths import launcher_exe


@pytest.fixture(autouse=True)
def _own_runtime(monkeypatch, tmp_path_factory):
    """``paths`` is worked out at import, from the real home folder."""
    monkeypatch.setattr(paths, "RUNTIME", tmp_path_factory.mktemp("runtime"))


class _Plugin:
    async def get_games(self, store):
        return {"success": True, "data": store}

    async def _private(self):
        return "secret"

    def not_async(self):
        return "no"


@pytest.fixture
def call(tmp_path):
    (tmp_path / "boot.js").write_text("export {}")
    (tmp_path / "secret.txt").write_text("no")

    def run(method: str, path: str, *, token=None, origin=ORIGIN, host=None, body=None):
        async def go():
            async def ready():
                return True

            async def ask(args):
                return args or True

            async def share(key):
                return key == 7

            server = Server(_Plugin(), ready, share, tmp_path, {"ask": ask})
            await server.start()
            headers = {"X-Unifideck-Token": server.token if token is None else token}
            if origin:
                headers["Origin"] = origin
            if host:
                headers["Host"] = host
            url = f"http://127.0.0.1:{server.port}{path}"
            try:
                async with aiohttp.ClientSession() as http, http.request(
                    method, url, headers=headers, json=body,
                ) as reply:
                    return reply.status, await reply.text()
            finally:
                await server.stop()
        return asyncio.run(go())
    return run


def test_rpc_reaches_public_methods_only(call):
    status, text = call("POST", "/rpc", body={"method": "get_games", "args": ["gog"]})
    assert status == 200
    assert json.loads(text) == {"ok": True, "result": {"success": True, "data": "gog"}}
    for name in ("_private", "not_async", "__init__", "missing"):
        assert json.loads(call("POST", "/rpc", body={"method": name})[1])["ok"] is False


@pytest.mark.parametrize("bad", [
    {"token": "wrong"}, {"token": ""}, {"origin": "https://evil.example"},
    {"origin": None}, {"host": "evil.example"},
])
def test_everyone_else_is_refused(call, bad):
    assert call("POST", "/rpc", body={"method": "get_games", "args": ["x"]}, **bad)[0] == 403


def test_serves_scripts_and_nothing_else(call):
    assert call("GET", "/ui/boot.js")[0] == 200
    assert call("GET", "/ui/secret.txt")[0] == 404
    assert call("GET", "/ui/..%2Fboot.js")[0] == 404


def test_scope_is_handed_over(call):
    assert json.loads(call("POST", "/scope", body={"id": 7})[1])["result"] is True
    assert json.loads(call("POST", "/scope", body={"id": 8})[1])["result"] is False


class _Socket:
    """Steam's side of the DevTools socket, scripted by method."""

    def __init__(self, answers):
        self.answers, self.sent, self.queue = answers, [], asyncio.Queue()

    async def send_json(self, message):
        self.sent.append(message)
        await self.queue.put({"id": message["id"], "result": self.answers(message)})

    def __aiter__(self):
        return self

    async def __anext__(self):
        item = await self.queue.get()
        if item is None:
            raise StopAsyncIteration
        return aiohttp.WSMessage(aiohttp.WSMsgType.TEXT, json.dumps(item), None)


def test_module_scope_is_shared_and_global_scope_is_not():
    async def go(kind):
        def answer(message):
            params = message.get("params", {})
            if message["method"] == "Runtime.evaluate":
                return {"result": {"type": "function", "objectId": "fn"}}
            if params.get("objectId") == "fn":
                return {"result": [], "internalProperties": [
                    {"name": "[[Scopes]]", "value": {"objectId": "chain"}}]}
            return {"result": [{"value": {"description": kind, "objectId": "scope"}}]}

        socket = _Socket(answer)
        session = Session(socket)
        reader = asyncio.create_task(session.read())
        found = await session.share_module_scope(3)
        await socket.queue.put(None)
        await reader
        return found, [m["method"] for m in socket.sent]

    assert asyncio.run(go("Module")) == (True, [
        "Runtime.evaluate", "Runtime.getProperties",
        "Runtime.getProperties", "Runtime.callFunctionOn"])
    assert asyncio.run(go("Global"))[0] is False


def test_commands_fail_when_steam_goes_away():
    async def go():
        socket = _Socket(lambda _m: {})

        async def never(message):
            await socket.queue.put(None)
        socket.send_json = never
        session = Session(socket)
        reader = asyncio.create_task(session.read())
        with pytest.raises(ConnectionError):
            await session.send("Page.enable")
        await reader
    asyncio.run(go())


def test_reset_guard_trips_on_repeated_resets_only():
    guard = ResetGuard()
    assert all(guard.record(i * RESET_WINDOW_SECONDS) for i in range(20))
    guard = ResetGuard()
    assert [guard.record(i) for i in range(MAX_RESETS + 1)] == [True] * MAX_RESETS + [False]
    assert guard.record(10_000) is False


def test_take_over_asks_the_plugin_once_then_gets_the_lock(monkeypatch):
    plugin, mine, asked = HostLock(), HostLock(), []
    assert plugin.acquire()

    async def reload_plugin(*, step_aside):
        asked.append(step_aside)
        plugin.release()
        return True
    monkeypatch.setattr(decky, "reload_plugin", reload_plugin)
    assert asyncio.run(service.take_over(mine)) is True
    assert asked == [True]
    mine.release()


def test_take_over_gives_up_while_the_plugin_keeps_running(monkeypatch):
    plugin = HostLock()
    assert plugin.acquire()

    async def refused(*, step_aside):
        return False
    monkeypatch.setattr(decky, "reload_plugin", refused)
    monkeypatch.setattr(service, "LOCK_WAIT_SECONDS", 0)
    assert asyncio.run(service.take_over(HostLock())) is False
    plugin.release()


def test_refuses_next_to_a_plugin_that_cannot_step_aside(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "PLUGIN", tmp_path)
    (tmp_path / "main.py").write_text("")
    assert asyncio.run(service.run()) == service.EXIT_OLD_PLUGIN


def test_does_not_start_unless_chosen(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "PLUGIN", tmp_path)
    assert active_host.chosen_host() == active_host.PLUGIN
    assert asyncio.run(service.run()) == service.EXIT_NOT_CHOSEN


def test_shortcuts_keep_the_plugins_launcher_while_it_is_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "PLUGIN", tmp_path)
    assert paths.shortcut_launcher() == paths.APP / "bin" / "unifideck-launcher"
    (tmp_path / "main.py").write_text("")
    monkeypatch.setenv("UNIFIDECK_LAUNCHER", str(paths.shortcut_launcher()))
    assert launcher_exe("/anywhere") == str(tmp_path / "bin" / "unifideck-launcher")
    monkeypatch.delenv("UNIFIDECK_LAUNCHER")
    assert launcher_exe("/anywhere") == "/anywhere/bin/unifideck-launcher"


def test_environment_drops_a_stale_display(monkeypatch):
    for name in [n for n in os.environ if n.startswith("UNIFIDECK_")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(os, "environ", {**os.environ, "DISPLAY": ":9"})
    service.prepare_environment()
    assert "DISPLAY" not in os.environ
    assert os.environ["UNIFIDECK_HOST"] == active_host.STANDALONE


def test_ui_is_taken_out_of_steam_and_a_dead_steam_is_no_problem(tmp_path):
    async def go():
        injector = Injector(tmp_path)
        await injector.remove_ui()
        sent = []

        class Gone:
            async def evaluate(self, code, limit):
                sent.append(code)
                raise ConnectionError("gone")
        injector.session = Gone()
        await injector.remove_ui()
        return sent
    assert "dismount()" in asyncio.run(go())[0]


def test_host_calls_are_the_listed_ones(call):
    assert json.loads(call("POST", "/host", body={"method": "ask"})[1]) == {"ok": True, "result": True}
    assert json.loads(call("POST", "/host", body={"method": "ask", "args": {"a": 1}})[1])["result"] == {"a": 1}
    assert json.loads(call("POST", "/host", body={"method": "other"})[1])["ok"] is False
    assert call("POST", "/host", token="x", body={"method": "ask"})[0] == 403
