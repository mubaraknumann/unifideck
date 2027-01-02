"""``unifideck-host``: start, stop, look at and remove the Unifideck app."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path

from unifideck.core import active_host
from unifideck.core.cleanup_scope import CleanupScope

from . import decky, paths, removal, service

_UNIT = """\
[Unit]
Description=Unifideck
# Quietly off when somebody deleted the folder by hand.
ConditionPathExists={script}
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
    before = active_host.chosen_host()
    code = start()
    if code == 0 and not service.wait_until_ready():
        print(f"It stopped right after starting. The log is {paths.LOGS / 'unifideck.log'}")
        code = 1
    if code != 0 and before == active_host.PLUGIN:
        _give_back()
    return code


def _give_back() -> None:
    """Nothing may be left that makes the plugin step aside for no app."""
    active_host.choose_host(active_host.PLUGIN)
    service.stop_service(disable=True)
    if paths.plugin_installed():
        asyncio.run(decky.reload_plugin(step_aside=False))


def _enable_steam_debugging() -> None:
    """Steam opens its UI to us only when this file exists at its start."""
    root = Path.home() / ".steam" / "steam"
    flag = root / ".cef-enable-remote-debugging"
    if root.is_dir() and not flag.exists():
        flag.touch()
        print("Restart Steam once, so Unifideck can show up in it.")


def start() -> int:
    active_host.choose_host(active_host.STANDALONE)
    service.systemctl("daemon-reload")
    service.systemctl("reset-failed", paths.UNIT_NAME)
    service.systemctl("enable", paths.UNIT_NAME)
    code = service.systemctl("restart", paths.UNIT_NAME)
    print("Unifideck is starting." if code == 0 else "The service did not start.")
    return code


def switch_to_plugin() -> int:
    """Stop the Unifideck app and hand back to the Unifideck Decky plugin."""
    if not paths.plugin_installed():
        print("The Unifideck Decky plugin is not installed. Install it first.")
        return 5
    active_host.choose_host(active_host.PLUGIN)
    service.stop_service(disable=True)
    reloaded = asyncio.run(decky.reload_plugin(step_aside=False))
    print("The Unifideck Decky plugin is active again." if reloaded
          else "The Unifideck app is off. The plugin starts when Decky does.")
    return 0




def uninstall(args: argparse.Namespace) -> int:
    """Remove the app. Asks about the data unless an option says."""
    scope = None
    if args.delete_data:
        scope = CleanupScope(args.delete_games, args.delete_games and args.delete_saves)
        if not args.cleaned:
            print("Deleting Unifideck's data. This can take a few minutes...")
            left = asyncio.run(removal.clean_up(scope))
            for folder in left:
                print(f"Could not delete {folder}")
    asyncio.run(removal.remove_app(scope))
    print("The Unifideck app is removed.")
    if scope is None and not paths.plugin_installed():
        print("Your data and shortcuts are kept. Games start again once the app is back.")
    return 0


def status() -> int:
    running = service.systemctl("is-active", "--quiet", paths.UNIT_NAME) == 0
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
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="unifideck-host", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        commands.add_parser(name)
    remove = commands.add_parser("uninstall", help="remove the app")
    data = remove.add_mutually_exclusive_group()
    data.add_argument("--keep-data", action="store_true", help="the default")
    data.add_argument("--delete-data", action="store_true",
                      help="also shortcuts, artwork, sign-ins and caches")
    remove.add_argument("--delete-games", action="store_true", help="also installed games")
    remove.add_argument("--delete-saves", action="store_true",
                        help="also Proton files and saves, only with --delete-games")
    remove.add_argument("--cleaned", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    return uninstall(args) if args.command == "uninstall" else COMMANDS[args.command]()
