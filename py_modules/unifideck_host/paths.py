"""Where the Unifideck app keeps its things. All of it belongs to the user."""
from __future__ import annotations

import os
from pathlib import Path

from unifideck.core import active_host

HOME = Path.home()
#: This copy's code: ``app/`` once installed.
APP = Path(__file__).resolve().parents[2]
INSTALLED_APP = active_host.standalone_dir()
#: Python caches. The library, queue and settings are shared with the plugin.
RUNTIME = active_host.data_dir() / "standalone"
LOGS = HOME / ".local" / "state" / "unifideck" / "logs"
#: Port and token of the running host, for the command line.
STATE = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "unifideck-host.json"
UNIT_NAME = "unifideck.service"
UNIT = HOME / ".config" / "systemd" / "user" / UNIT_NAME

PLUGIN = HOME / "homebrew" / "plugins" / "Unifideck"
PLUGIN_CACHE = HOME / "homebrew" / "data" / "Unifideck" / "cache"


def plugin_installed() -> bool:
    return (PLUGIN / "main.py").is_file()


def plugin_can_step_aside() -> bool:
    """False for a plugin from before the Unifideck app: it would run as well."""
    return (PLUGIN / "py_modules/unifideck/core/active_host.py").is_file()


def shortcut_launcher() -> Path:
    """The plugin's launcher until the shortcuts have moved (``handover``)."""
    from .handover import read_state

    moved = bool(read_state().get("launcher_moved"))
    base = PLUGIN if plugin_installed() and not moved else APP
    return base / "bin" / "unifideck-launcher"
