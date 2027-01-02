"""Runs the backend and keeps its UI in Steam, until told to stop."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import logging.handlers
import os
import shutil
import signal
import ssl
import subprocess
import sys
import time
from typing import Any

import certifi

from unifideck.core import active_host, app_installer

from . import decky, handover, network, paths
from .injector import Injector
from .server import HostCall, Server

logger = logging.getLogger(__name__)

#: How long the plugin gets to unload after it was asked to step aside.
LOCK_WAIT_SECONDS = 45
UNLOAD_SECONDS = 20
#: Taking over from the plugin, the network after a boot, then the backend.
READY_SECONDS = 90
#: Exit codes systemd must not retry: nothing changes by itself.
EXIT_NOT_CHOSEN = 3
EXIT_OLD_PLUGIN = 4


def prepare_environment() -> None:
    """Tell the backend where it lives, before it is imported."""
    os.environ.update({
        "UNIFIDECK_HOST": active_host.STANDALONE,
        "UNIFIDECK_PLUGIN_DIR": str(paths.APP),
        "UNIFIDECK_RUNTIME_DIR": str(paths.RUNTIME),
        "UNIFIDECK_LOG_DIR": str(paths.LOGS),
        "UNIFIDECK_LAUNCHER": str(paths.shortcut_launcher()),
    })
    if not ssl.create_default_context().get_ca_certs():
        # The app's own Python does not know where this system keeps them.
        os.environ["SSL_CERT_FILE"] = certifi.where()
    # A user service can hold the display of an earlier desktop session.
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        os.environ.pop(name, None)


def setup_logging() -> None:
    paths.LOGS.mkdir(parents=True, exist_ok=True)
    file = logging.handlers.RotatingFileHandler(
        paths.LOGS / "unifideck.log", maxBytes=8 * 2**20, backupCount=4, encoding="utf-8",
    )
    file.setFormatter(logging.Formatter("[%(asctime)s][%(levelname)s]: %(name)s: %(message)s"))
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers = [file, console]


def seed_cache() -> None:
    """Start from the plugin's cache, so the first start is not a cold one."""
    target = paths.RUNTIME / "cache"
    if target.exists() or not paths.PLUGIN_CACHE.is_dir():
        return
    partial = target.with_name("cache.partial")
    shutil.rmtree(partial, ignore_errors=True)
    try:
        shutil.copytree(paths.PLUGIN_CACHE, partial)
        partial.rename(target)
    except OSError as e:
        logger.warning("could not copy the plugin's cache: %s", e)


async def take_over(lock: active_host.HostLock) -> bool:
    """Become the only running backend. Asks the plugin to step aside once."""
    if lock.acquire():
        return True
    logger.info("the Unifideck Decky plugin is active, asking it to step aside")
    await decky.reload_plugin(step_aside=True)
    for _ in range(LOCK_WAIT_SECONDS * 2):
        if lock.acquire():
            return True
        await asyncio.sleep(0.5)
    return False


def load_plugin() -> Any:
    sys.path.insert(0, str(paths.APP))
    import main  # the backend's entry module, from APP

    return main.Plugin()


async def run() -> int:
    if paths.plugin_installed() and not paths.plugin_can_step_aside():
        logger.error(
            "the installed Unifideck Decky plugin is too old to step aside. Update it "
            "first: two backends would damage the shared library",
        )
        return EXIT_OLD_PLUGIN
    if active_host.chosen_host() != active_host.STANDALONE:
        logger.error("the Unifideck Decky plugin is the chosen one, not starting")
        return EXIT_NOT_CHOSEN
    lock = active_host.HostLock()
    if not await take_over(lock):
        logger.error("the Unifideck Decky plugin did not step aside, trying again later")
        return 1
    try:
        seed_cache()
        return await _Host().serve()
    finally:
        lock.release()


class _Host:
    """The backend, its local server and its UI, from start to stop."""

    def __init__(self) -> None:
        self._stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for number in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(number, self._stop.set)
        self._started = asyncio.Event()
        self._plugin = load_plugin()
        dist = paths.APP / "dist-standalone"
        self._injector = Injector(dist)
        self._server = Server(
            self._plugin, self._started.wait, self._injector.share_scope, dist,
            _host_calls(self._plugin, self._injector),
        )
        self._tasks: list[asyncio.Task[Any]] = []

    async def serve(self) -> int:
        await self._server.start()
        self._injector.address = (self._server.port, self._server.token)
        _write_state(self._server.port)
        try:
            await self._run()
        except Exception:
            logger.exception("the backend did not start")
            return 1
        finally:
            await self._shut_down()
        return 0

    async def _run(self) -> None:
        """Until told to stop. Raises what the backend raised while starting."""
        backend, _ui, _moving, stopping = self._tasks = [
            asyncio.create_task(work) for work in (
                self._start_backend(), self._injector.run(),
                _hand_over(self._plugin, self._started, self._injector),
                self._stop.wait(),
            )
        ]
        await asyncio.wait({backend, stopping}, return_when=asyncio.FIRST_COMPLETED)
        if backend.done():
            backend.result()
            self._started.set()
            _write_state(self._server.port, ready=True)
            logger.info("backend ready, Python %s", sys.version.split()[0])
            await stopping

    async def _start_backend(self) -> None:
        # The UI is on its way meanwhile, and waits for ``_started``.
        await network.wait_after_boot()
        await self._plugin._main()

    async def _shut_down(self) -> None:
        await self._injector.remove_ui()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self._plugin._unload(), UNLOAD_SECONDS)
        await self._server.stop()
        paths.STATE.unlink(missing_ok=True)
        logger.info("stopped")


def systemctl(*args: str) -> int:
    return subprocess.run(
        ["systemctl", "--user", *args], check=False, stderr=subprocess.DEVNULL,
    ).returncode


def show(*properties: str) -> dict[str, str]:
    """What systemd knows about the service."""
    names = [f"--property={name}" for name in properties]
    answer = subprocess.run(
        ["systemctl", "--user", "show", *names, paths.UNIT_NAME],
        check=False, capture_output=True, text=True,
    ).stdout
    return dict(line.split("=", 1) for line in answer.splitlines() if "=" in line)


def wait_until_ready() -> bool:
    """After a start: whether the backend really came up.

    A crash counts at once. While the plugin still holds the lock the app
    keeps trying, and that is no failure.
    """
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline:
        now = show("MainPID", "NRestarts", "ActiveState")
        state = _read_state()
        if state.get("ready") and str(state.get("pid")) == now.get("MainPID"):
            return True
        if now.get("ActiveState") == "failed" or now.get("NRestarts", "0") != "0":
            break
        time.sleep(0.5)
    return active_host.HostLock().holder() == active_host.PLUGIN


def _read_state() -> dict[str, Any]:
    try:
        state = json.loads(paths.STATE.read_text())
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def stop_service(*, disable: bool = False) -> None:
    systemctl(*(("disable", "--now") if disable else ("stop",)), paths.UNIT_NAME)


def _host_calls(plugin: Any, injector: Injector) -> dict[str, HostCall]:
    async def delete_plugin(_args: dict[str, Any]) -> bool:
        if injector.session is None:
            return False
        return await handover.delete_plugin(injector.session)

    async def can_delete_plugin(_args: dict[str, Any]) -> bool:
        return await asyncio.to_thread(handover.can_delete_plugin)

    keep: set[asyncio.Task[None]] = set()

    async def update(args: dict[str, Any]) -> str:
        """Install the version the user picked, over this one.

        Returns what is in the way, or nothing when it started.
        """
        if _downloading(plugin):
            return "downloading"
        started = await app_installer.start(app_installer.install_command(
            paths.APP / "install.sh", str(args.get("version")),
        ))
        if not started:
            return "unavailable"
        keep.add(asyncio.create_task(_hold_downloads(plugin)))
        return ""

    async def update_status(args: dict[str, Any]) -> dict[str, Any]:
        return await app_installer.status(int(args.get("size") or 0))

    async def update_seen(_args: dict[str, Any]) -> None:
        await app_installer.forget()

    return {
        "delete_plugin": delete_plugin,
        "can_delete_plugin": can_delete_plugin,
        "uninstall": _uninstall,
        "update": update,
        "update_status": update_status,
        "update_seen": update_seen,
    }


async def _uninstall(args: dict[str, Any]) -> bool:
    """The UI has cleaned up already if the user wanted that."""
    from unifideck.core.cleanup_scope import CleanupScope

    from .removal import start_from_service

    scope = None
    if args.get("deleteData"):
        scope = CleanupScope(
            bool(args.get("deleteGames")), bool(args.get("deleteSaves")),
        )
    proc = await asyncio.create_subprocess_exec(*start_from_service(scope))
    return await proc.wait() == 0


async def _hold_downloads(plugin: Any) -> None:
    """Start no download that the restart would cut off."""
    downloads = getattr(plugin.services, "download", None)
    if downloads is None:
        return
    downloads.hold(True)
    try:
        while await app_installer.is_running():  # noqa: ASYNC110 - another process ends it
            await asyncio.sleep(2)
    finally:
        downloads.hold(False)


def _downloading(plugin: Any) -> bool:
    downloads = getattr(plugin.services, "download", None)
    return bool(downloads and downloads.get_queue().get("current"))


async def _hand_over(plugin: Any, started: asyncio.Event, injector: Injector) -> None:
    await started.wait()

    try:
        await handover.Handover(
            lambda: injector.session, lambda: _downloading(plugin), _restart_service,
        ).run()
    except Exception:
        logger.exception("moving the shortcuts failed: keep the plugin installed")


async def _restart_service() -> None:
    """Start over with the new launcher path. systemd does it, not us."""
    proc = await asyncio.create_subprocess_exec(
        "systemctl", "--user", "restart", "--no-block", paths.UNIT_NAME,
    )
    await proc.wait()


def _write_state(port: int, *, ready: bool = False) -> None:
    with contextlib.suppress(OSError):
        paths.STATE.write_text(json.dumps({"pid": os.getpid(), "port": port, "ready": ready}))


def main() -> int:
    prepare_environment()
    setup_logging()
    return asyncio.run(run())
