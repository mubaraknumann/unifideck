"""Writes or reads Unifideck's saved data with whichever version is on the path.

    PYTHONPATH=<that version's py_modules> HOME=<folder> python saved_data.py write|read

Run by ``tests/unit/test_saved_data_compat.py``, with the code of this checkout
or of a released version. So it may only use names every one of them has:
0.7.6, 0.8.0, 0.8.1 and later. ``read`` prints what that version understood.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from unifideck.config.config_manager import ConfigManager
from unifideck.core.sync_cache_mixin import _SyncCacheMixin
from unifideck.core.types import Game
from unifideck.services.download.models import DownloadItem
from unifideck.services.download.persistence import load_queue, save_queue
from unifideck.services.playtime.db import ActivityDatabase
from unifideck.services.shortcut import registry
from unifideck.services.shortcut.games_map import GameMapEntry, format_games_map, parse_games_map
from unifideck.services.size_cache import SizeCache

DATA = Path.home() / ".local/share/unifideck"
CONFIG = Path.home() / ".config/unifideck/config.json"
LAUNCHER = "/home/deck/homebrew/plugins/Unifideck/bin/unifideck-launcher"


class _Library(_SyncCacheMixin):
    def __init__(self) -> None:
        self._config = None
        self._all_games = {}
        self._last_sync_time = None
        self._store_sync_times = {}


def _config() -> ConfigManager:
    defaults = Path(sys.modules["unifideck"].__path__[0]).parents[1] / "defaults/config.json"
    return ConfigManager(defaults_path=str(defaults), user_path=str(CONFIG))


async def write() -> None:
    DATA.mkdir(parents=True)
    CONFIG.parent.mkdir(parents=True)
    CONFIG.write_text("{}")
    _config().set("ui.locale", "de-DE")

    library = _Library()
    library._last_sync_time = 1790000000.5
    library._store_sync_times = {"gog": 1790000000.5}
    library._all_games = {
        "gog": [Game(
            app_id=-1294967296, store="gog", store_game_id="1423058311", title="Bastion",
            installed=True, install_path="/games/Bastion", exe_path="/games/Bastion/start.sh",
            size_bytes=1234, tags=["rpg"], metadata={"slug": "bastion"},
        )],
        "epic": [Game(app_id=-5, store="epic", store_game_id="Calico", title="Calico – Ünicode")],
    }
    library._save_library_cache()

    rows: dict = {}
    registry.register(rows, "gog:1423058311", -1294967296, "Bastion")
    registry.save_registry(rows, DATA / "shortcuts_registry.json")
    (DATA / "games.map").write_text(format_games_map({
        "gog:1423058311": GameMapEntry("/games/Bastion/start.sh", "/games/Bastion", -1294967296),
        "microsoft:9NBLGGH4R315": GameMapEntry("xcloud", "https://www.xbox.com/play", -7),
    }))
    for name, status in (("download_queue.json", "paused"), ("download_history.json", "complete")):
        await save_queue(str(DATA / name), [DownloadItem(
            store="epic", game_id="Calico", install_path="/games", title="Calico",
            progress=42.5, status=status, language="de", total_bytes=99, is_update=True,
        )])
    sizes = SizeCache(str(DATA / "game_sizes.json"))
    await sizes.put("epic", "Calico", 987654321)
    db = ActivityDatabase(str(DATA / "playtime.db"))
    db.open()
    game = db.get_or_create_game("gog", "1423058311", "Bastion", 3000000000)
    db.upsert_store_playtime(game, 7200)
    db.close()


async def read() -> dict:
    library = _Library()
    library._load_library_cache()
    games_map = parse_games_map((DATA / "games.map").read_text())
    rows = registry.load_registry(DATA / "shortcuts_registry.json")
    queues = {}
    for name in ("download_queue.json", "download_history.json"):
        queues[name] = [
            [i.store, i.game_id, i.install_path, i.title, i.progress, i.status, i.language,
             i.total_bytes, i.is_update]
            for i in await load_queue(str(DATA / name))
        ]
    db = ActivityDatabase(str(DATA / "playtime.db"))
    db.open()
    game = db.query_one("SELECT * FROM games WHERE store_game_id = '1423058311'")
    found = db.get_or_create_game("gog", "1423058311", "Bastion", 3000000000)
    total = db.query_one("SELECT COUNT(*) AS n FROM games")
    db.close()
    return {
        "locale": _config().get("ui.locale"),
        "last_sync": library._last_sync_time,
        "store_sync": library._store_sync_times,
        "library": {
            store: [
                [g.app_id, g.store, g.store_game_id, g.title, g.installed, g.install_path,
                 g.exe_path, g.size_bytes, g.tags, g.metadata.get("slug")]
                for g in games
            ]
            for store, games in library._all_games.items()
        },
        "registry": registry.get_registered_appid(rows, "gog:1423058311"),
        "games_map": {key: list(entry) for key, entry in games_map.items()},
        "queues": queues,
        "size": await SizeCache(str(DATA / "game_sizes.json")).get("epic", "Calico"),
        "playtime": [game["title"], found == game["id"], total["n"]],
    }


if __name__ == "__main__":
    if sys.argv[1] == "write":
        asyncio.run(write())
    else:
        print(json.dumps(asyncio.run(read())))
