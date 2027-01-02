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
import subprocess
import sys
from typing import Any

from unifideck.core import active_host

from . import decky, handover, paths
from .injector import Injector
from .server import HostCall, Server

logger = logging.getLogger(__name__)

#: How long the plugin gets to unload after it was asked to step aside.
LOCK_WAIT_SECONDS = 45
UNLOAD_SECONDS = 20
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
        return await _serve()
    finally:
        lock.release()


async def _serve() -> int:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(number, stop.set)

    seed_cache()
    plugin = load_plugin()
    started = asyncio.Event()
    dist = paths.APP / "dist-standalone"
    injector = Injector(dist)
    server = Server(
        plugin, started.wait, injector.share_scope, dist, _host_calls(injector),
    )
    await server.start()
    injector.address = (server.port, server.token)
    _write_state(server.port)

    backend = asyncio.create_task(plugin._main())
    ui = asyncio.create_task(injector.run())
    moving = asyncio.create_task(_hand_over(plugin, started, injector))
    stopping = asyncio.create_task(stop.wait())
    code = 0
    try:
        await asyncio.wait({backend, stopping}, return_when=asyncio.FIRST_COMPLETED)
        if backend.done():
            backend.result()
            started.set()
            logger.info("backend ready, Python %s", sys.version.split()[0])
            await stopping
    except Exception:
        logger.exception("the backend did not start")
        code = 1
    finally:
        await injector.remove_ui()
        tasks = (ui, moving, stopping, backend)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        with contextlib.suppress(Exception):
            await asyncio.wait_for(plugin._unload(), UNLOAD_SECONDS)
        await server.stop()
        paths.STATE.unlink(missing_ok=True)
        logger.info("stopped")
    return code


def systemctl(*args: str) -> int:
    return subprocess.run(
        ["systemctl", "--user", *args], check=False, stderr=subprocess.DEVNULL,
    ).returncode


def stop_service(*, disable: bool = False) -> None:
    systemctl(*(("disable", "--now") if disable else ("stop",)), paths.UNIT_NAME)


def _host_calls(injector: Injector) -> dict[str, HostCall]:
    async def delete_plugin(_args: dict[str, Any]) -> bool:
        if injector.session is None:
            return False
        return await handover.delete_plugin(injector.session)

    async def can_delete_plugin(_args: dict[str, Any]) -> bool:
        return await asyncio.to_thread(handover.can_delete_plugin)

    async def uninstall(args: dict[str, Any]) -> bool:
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

    return {
        "delete_plugin": delete_plugin,
        "can_delete_plugin": can_delete_plugin,
        "uninstall": uninstall,
    }


async def _hand_over(plugin: Any, started: asyncio.Event, injector: Injector) -> None:
    await started.wait()

    def downloading() -> bool:
        downloads = getattr(plugin.services, "download", None)
        return bool(downloads and downloads.get_queue().get("current"))

    try:
        await handover.Handover(
            lambda: injector.session, downloading, _restart_service,
        ).run()
    except Exception:
        logger.exception("moving the shortcuts failed: keep the plugin installed")


async def _restart_service() -> None:
    """Start over with the new launcher path. systemd does it, not us."""
    proc = await asyncio.create_subprocess_exec(
        "systemctl", "--user", "restart", "--no-block", paths.UNIT_NAME,
    )
    await proc.wait()


def _write_state(port: int) -> None:
    with contextlib.suppress(OSError):
        paths.STATE.write_text(json.dumps({"pid": os.getpid(), "port": port}))


def main() -> int:
    prepare_environment()
    setup_logging()
    return asyncio.run(run())
