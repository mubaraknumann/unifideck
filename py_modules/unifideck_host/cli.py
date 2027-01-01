"""``unifideck-host``: start, stop, look at and remove the Unifideck app."""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from unifideck.core import active_host

from . import cdp, decky, handover, paths, service

_UNIT = """\
[Unit]
Description=Unifideck
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
ExecStart={python} -I {script} run
Restart=on-failure
RestartSec=10
RestartPreventExitStatus={not_chosen} {old_plugin}
TimeoutStopSec=30
KillMode=mixed

[Install]
WantedBy=default.target
"""


def _systemctl(*args: str) -> int:
    return subprocess.run(
        ["systemctl", "--user", *args], check=False, stderr=subprocess.DEVNULL,
    ).returncode


def install() -> int:
    """Register the service for the code that is already in ``app/``."""
    if paths.APP != paths.INSTALLED_APP:
        print(f"Run this from {paths.INSTALLED_APP}, not from {paths.APP}.")
        return 2
    if paths.plugin_installed() and not paths.plugin_can_step_aside():
        print("Update the Unifideck Decky plugin first: this version can't step aside.")
        return service.EXIT_OLD_PLUGIN
    paths.UNIT.parent.mkdir(parents=True, exist_ok=True)
    paths.UNIT.write_text(_UNIT.format(
        python=sys.executable, script=paths.APP / "bin" / "unifideck-host",
        not_chosen=service.EXIT_NOT_CHOSEN, old_plugin=service.EXIT_OLD_PLUGIN,
    ), encoding="utf-8")
    _enable_steam_debugging()
    return start()


def _enable_steam_debugging() -> None:
    """Steam opens its UI to us only when this file exists at its start."""
    root = Path.home() / ".steam" / "steam"
    flag = root / ".cef-enable-remote-debugging"
    if root.is_dir() and not flag.exists():
        flag.touch()
        print("Restart Steam once, so Unifideck can show up in it.")


def start() -> int:
    active_host.choose_host(active_host.STANDALONE)
    _systemctl("daemon-reload")
    _systemctl("reset-failed", paths.UNIT_NAME)
    _systemctl("enable", paths.UNIT_NAME)
    code = _systemctl("restart", paths.UNIT_NAME)
    print("Unifideck is starting." if code == 0 else "The service did not start.")
    return code


def switch_to_plugin() -> int:
    """Stop the Unifideck app and hand back to the Unifideck Decky plugin."""
    if not paths.plugin_installed():
        print("The Unifideck Decky plugin is not installed. Install it first.")
        return 5
    return _stop_standalone()


def _stop_standalone() -> int:
    active_host.choose_host(active_host.PLUGIN)
    _systemctl("disable", "--now", paths.UNIT_NAME)
    reloaded = asyncio.run(decky.reload_plugin(step_aside=False))
    print("The Unifideck Decky plugin is active again." if reloaded
          else "The Unifideck app is off. The plugin starts when Decky does.")
    return 0


def uninstall() -> int:
    """Remove the Unifideck app's code. Games, saves and settings stay."""
    _systemctl("stop", paths.UNIT_NAME)
    if not _free_shortcuts():
        _systemctl("start", paths.UNIT_NAME)
        return 6
    _stop_standalone()
    paths.UNIT.unlink(missing_ok=True)
    _systemctl("daemon-reload")
    shutil.rmtree(paths.RUNTIME, ignore_errors=True)
    if paths.APP == paths.INSTALLED_APP:
        shutil.rmtree(paths.INSTALLED_APP)
    print("The Unifideck app is removed. Your library, saves and settings are untouched.")
    return 0


def _free_shortcuts() -> bool:
    """Nothing may run the launcher that is about to go."""
    try:
        if not handover.uses_folder(paths.INSTALLED_APP):
            return True
        if not paths.plugin_installed():
            print("Your games launch through the Unifideck app. Install the "
                  "Unifideck Decky plugin first, or none of them will start.")
            return False
        count = asyncio.run(_move_back())
        print(f"{count} shortcuts launch through the Unifideck Decky plugin again.")
        return not handover.uses_folder(paths.INSTALLED_APP)
    except (OSError, RuntimeError, TimeoutError) as e:
        print(f"Your games still launch through the Unifideck app, so it stays: {e}")
        return False


async def _move_back() -> int:
    async with cdp.connect() as session:
        return await handover.move_shortcuts(
            session, handover.own_launcher(), handover.plugin_launcher(),
        )


def status() -> int:
    running = _systemctl("is-active", "--quiet", paths.UNIT_NAME) == 0
    build = {}
    if (paths.APP / "dev_build.json").is_file():
        build = json.loads((paths.APP / "dev_build.json").read_text())
    package = json.loads((paths.APP / "package.json").read_text())
    print(f"app          {'running' if running else 'not running'}")
    print(f"version      {build.get('build_id') or package['version']}")
    print(f"chosen       {active_host.chosen_host()}")
    print(f"active       {active_host.HostLock().holder() or 'none'}")
    print(f"plugin       {'installed' if paths.plugin_installed() else 'not installed'}")
    print(f"log          {paths.LOGS / 'unifideck.log'}")
    return 0 if running else 1


COMMANDS: dict[str, Callable[[], int]] = {
    "run": service.main,
    "install": install,
    "start": start,
    "status": status,
    "switch-to-plugin": switch_to_plugin,
    "uninstall": uninstall,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="unifideck-host", description=__doc__)
    parser.add_argument("command", choices=sorted(COMMANDS))
    return COMMANDS[parser.parse_args(argv).command]()
