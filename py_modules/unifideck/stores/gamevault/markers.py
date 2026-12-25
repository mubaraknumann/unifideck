"""GameVault install markers — the record that a game is installed here.

One JSON file per game id. Split out of ``install.py`` to keep it under the
550-LOC volumetry cap; the marker is also the file that outlives an install,
so it reads better as its own small module than as a tail section of the
download pipeline.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any

from unifideck.core.manifest import DEFAULT_MANIFEST_FILENAME, write_manifest

logger = logging.getLogger(__name__)


def _marker_dir() -> Path:
    """Where the install markers live, resolved on every call.

    Not a module-level constant. One would be captured at import, before
    pytest's autouse fixture redirects ``HOME``, and the suite would then
    write marker files into the real user's data directory — the leak
    ``tests/conftest.py`` exists to catch and the trap
    ``launcher.wrapper_session.prefix_index_path`` documents. Reading the
    environment at call time is both correct and cheap.
    """
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "unifideck" / "gamevault_installed"


def _marker_path(game_id: str) -> Path:
    return _marker_dir() / f"{game_id}.json"


def save_install_info(
    game_id: str,
    *,
    title: str,
    install_path: str,
    exe_path: str,
    archive_path: str = "",
) -> None:
    """Record that *game_id* is installed at *install_path*.

    ``archive_path`` is the file the install came from, recorded for
    diagnostics: it is how you tell from the marker alone which of two
    same-named archives in a vault actually produced this install. Nothing
    branches on it — uninstall removes ``install_path`` and never consults it.
    """
    try:
        _marker_dir().mkdir(parents=True, exist_ok=True)
        _marker_path(game_id).write_text(
            json.dumps(
                {
                    "game_id": game_id,
                    "title": title,
                    "install_path": install_path,
                    "exe_path": exe_path,
                    "archive_path": archive_path,
                },
                indent=2,
            )
        )
    except Exception:
        logger.exception("[GameVaultInstaller] Could not save marker")


def load_install_info(game_id: str) -> dict[str, Any] | None:
    p = _marker_path(game_id)
    try:
        if p.exists():
            loaded = json.loads(p.read_text())
            if isinstance(loaded, dict):
                return loaded
    except Exception as exc:
        logger.debug("[GameVaultInstaller] Could not read marker: %s", exc)
    return None


async def mark_install_dir(
    game_id: str, title: str, install_path: str, exe_path: str,
) -> None:
    """Drop the ownership marker every other store leaves in a game folder.

    ``core.marker_sweep`` finds a folder by it when the record here is lost.
    """
    relative = ""
    if exe_path and Path(exe_path).is_relative_to(install_path):
        relative = str(Path(exe_path).relative_to(install_path))
    await write_manifest(
        install_dir=install_path, store="gamevault", store_id=game_id,
        title=title, executable_relative=relative,
    )


async def record_install(
    game_id: str, *, title: str, install_path: str, exe_path: str,
    archive_path: str,
) -> None:
    """Record a finished install, here and in the game folder itself."""
    save_install_info(
        game_id, title=title, install_path=install_path, exe_path=exe_path,
        archive_path=archive_path,
    )
    await mark_install_dir(game_id, title, install_path, exe_path)


async def mark_older_installs(installed: dict[str, dict[str, Any]]) -> None:
    """Mark the folders of games installed before the marker existed."""
    for game_id, info in installed.items():
        folder = str(info.get("install_path") or "")
        if not folder or not await asyncio.to_thread(_needs_marker, folder):
            continue
        await mark_install_dir(
            game_id, str(info.get("title") or game_id), folder,
            str(info.get("exe_path") or ""),
        )


def _needs_marker(folder: str) -> bool:
    path = Path(folder)
    return path.is_dir() and not (path / DEFAULT_MANIFEST_FILENAME).exists()


def remove_install_info(game_id: str) -> None:
    p = _marker_path(game_id)
    try:
        if p.exists():
            p.unlink()
    except Exception as exc:
        logger.warning("[GameVaultInstaller] Could not remove marker: %s", exc)


def load_all_install_info() -> dict[str, dict[str, Any]]:
    """``{game_id: marker}`` for every readable marker on disk.

    Lives here rather than in ``install.py`` so that every read of the
    marker directory goes through this module. When the caller resolved
    ``_marker_dir`` itself, a test (or anything else) patching it here had
    no effect on that caller — one binding per fact is the point of the
    split.
    """
    result: dict[str, dict[str, Any]] = {}
    marker_dir = _marker_dir()
    if not marker_dir.exists():
        return result
    for f in marker_dir.glob("*.json"):
        try:
            loaded = json.loads(f.read_text())
        except (OSError, ValueError) as exc:
            # One unreadable marker must not hide every other installed
            # game, but it should be visible: this is how a game silently
            # reads as not-installed.
            logger.warning(
                "[GameVault markers] skipping unreadable marker %s: %s",
                f.name, exc,
            )
            continue
        if isinstance(loaded, dict):
            result[f.stem] = loaded
    return result
