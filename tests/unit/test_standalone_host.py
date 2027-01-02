"""The Unifideck app's host: server rules, scopes, reset guard, taking over."""
from __future__ import annotations

import asyncio
import json
import os
import signal

import aiohttp
import pytest
from unifideck_host import cli, decky, network, paths, service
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


@pytest.fixture
def network_up_after(monkeypatch):
    """Fake clocks: names resolve ``seconds`` after the start."""
    def make(seconds: float, *, uptime: float = 20) -> list[float]:
        slept: list[float] = []

        async def resolves():
            return sum(slept) >= seconds

        async def sleep(delay):
            slept.append(delay)

        monkeypatch.setattr(network, "_uptime", lambda: uptime)
        monkeypatch.setattr(network, "_resolves", resolves)
        monkeypatch.setattr(network.time, "monotonic", lambda: sum(slept))
        monkeypatch.setattr(network.asyncio, "sleep", sleep)
        asyncio.run(network.wait_after_boot())
        return slept
    return make


def test_waits_for_the_network_after_a_boot_only(network_up_after):
    assert sum(network_up_after(6)) == 6
    assert sum(network_up_after(float("inf"))) == network.WAIT_SECONDS
    assert network_up_after(float("inf"), uptime=network.BOOT_SECONDS + 1) == []


class _Parts:
    """Stands in for the plugin, the server and the UI, and notes the order."""

    def __init__(self, error: Exception | None = None):
        self.calls: list[str] = []
        self.error, self.services = error, None
        self.port, self.token, self.address, self.session = 1, "t", None, None

    async def _main(self):
        self.calls.append("main")
        if self.error:
            raise self.error
        os.kill(os.getpid(), signal.SIGTERM)

    async def _unload(self):
        self.calls.append("unload")

    async def start(self):
        self.calls.append("server on")

    async def stop(self):
        self.calls.append("server off")

    async def run(self):
        await asyncio.Event().wait()

    async def remove_ui(self):
        self.calls.append("ui off")

    async def share_scope(self, key):
        return False


@pytest.mark.parametrize(("error", "code"), [(None, 0), (RuntimeError("no"), 1)])
def test_starts_and_stops_in_order(monkeypatch, tmp_path, error, code):
    parts = _Parts(error)
    monkeypatch.setattr(paths, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(service, "load_plugin", lambda: parts)
    monkeypatch.setattr(service, "Injector", lambda _dist: parts)
    monkeypatch.setattr(service, "Server", lambda *_args: parts)
    monkeypatch.setattr(network, "_uptime", lambda: 9999)

    async def serve():
        return await service._Host().serve()

    assert asyncio.run(asyncio.wait_for(serve(), 10)) == code
    assert parts.calls == ["server on", "main", "ui off", "unload", "server off"]
    assert not (tmp_path / "state.json").exists()


@pytest.fixture
def systemd(monkeypatch, tmp_path):
    """Answers of ``systemctl show``, one per question; the last one stays."""
    answers: list[dict[str, str]] = []
    clock = [0.0]
    monkeypatch.setattr(paths, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(service, "show", lambda *_: answers.pop(0) if len(answers) > 1 else answers[0])
    monkeypatch.setattr(service.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(service.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    return answers


def _unit(pid="7", restarts="0", active="active"):
    return {"MainPID": pid, "NRestarts": restarts, "ActiveState": active}


def test_a_start_counts_once_the_backend_is_up(systemd):
    systemd.append(_unit())
    for state, ready in (
        ({"pid": 7, "ready": True}, True),
        ({"pid": 6, "ready": True}, False),  # left by the process before
        ({"pid": 7, "ready": False}, False),
    ):
        paths.STATE.write_text(json.dumps(state))
        assert service.wait_until_ready() is ready


def test_a_crash_right_after_the_start_is_a_failure(systemd):
    systemd[:] = [_unit(), _unit("0", active="activating"), _unit("8", restarts="1")]
    assert service.wait_until_ready() is False
    assert service.time.monotonic() < 5


def test_waiting_for_the_plugin_is_no_failure(systemd, monkeypatch):
    systemd.append(_unit("0", restarts="1", active="activating"))
    monkeypatch.setenv("UNIFIDECK_HOST", "")
    lock = HostLock()
    assert lock.acquire()
    assert service.wait_until_ready() is True
    lock.release()


@pytest.mark.parametrize(("before", "after"), [
    (active_host.PLUGIN, active_host.PLUGIN), (active_host.STANDALONE, active_host.STANDALONE),
])
def test_an_app_that_does_not_start_leaves_the_plugin_working(monkeypatch, tmp_path, before, after):
    (active_host.standalone_dir()).mkdir(parents=True)
    (active_host.standalone_dir() / "main.py").write_text("")
    active_host.choose_host(before)
    monkeypatch.setattr(paths, "APP", paths.INSTALLED_APP)
    monkeypatch.setattr(paths, "UNIT", tmp_path / "unit" / "unifideck.service")
    calls = []
    monkeypatch.setattr(service, "systemctl", lambda *a: calls.append(a) or 0)
    monkeypatch.setattr(service, "wait_until_ready", lambda: False)
    monkeypatch.setattr(paths, "plugin_installed", lambda: False)
    assert cli.install() == 1
    assert active_host.chosen_host() == after
    assert (("disable", "--now", paths.UNIT_NAME) in calls) is (before == active_host.PLUGIN)


async def test_no_download_starts_during_an_update(monkeypatch):
    held, running = [], [True, True, False]

    async def is_running():
        return running.pop(0)

    async def sleep(_seconds):
        held.append("waits")

    monkeypatch.setattr(service.app_installer, "is_running", is_running)
    monkeypatch.setattr(service.asyncio, "sleep", sleep)
    downloads = type("D", (), {"hold": lambda _self, on: held.append(on)})()
    plugin = type("P", (), {"services": type("S", (), {"download": downloads})()})()
    await service._hold_downloads(plugin)
    assert held == [True, "waits", "waits", False]
