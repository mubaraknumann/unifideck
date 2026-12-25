"""Find and delete every game folder, for "Remove all Unifideck data".

Two proofs that a folder is ours, and nothing is deleted without one: an
install record names it, or it carries our ownership marker
(``core/marker_sweep.py``). Records can be lost, so the usual game folders are
searched for markers as well.

Blocking; call from a thread.
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

from unifideck.core import marker_sweep
from unifideck.core.safe_delete import safe_rmtree
from unifideck.utils.paths import get_all_game_directories

if TYPE_CHECKING:
    from unifideck.config import ConfigManager

logger = logging.getLogger(__name__)

#: Folders Unifideck makes inside a game library, one level above the games.
_STORE_FOLDERS = ("EA", "Xbox")
#: Wrapper stores keep a game on another drive in ``<library>/prefixes/<store>/<id>``.
_WRAPPER_STORES = ("ubisoft", "battlenet")


def library_roots(config: ConfigManager | None) -> set[Path]:
    """Every folder that can hold games one level down."""
    roots = marker_sweep.collect_install_roots()
    for library in get_all_game_directories(config):
        base = Path(library)
        roots.add(base)
        roots.update(d for name in _STORE_FOLDERS if (d := base / name).is_dir())
    return roots


def _holds_a_library(folder: Path, roots: set[Path]) -> bool:
    """Whether deleting ``folder`` would take a whole game library with it."""
    target = folder.resolve()
    return any(root.resolve().is_relative_to(target) for root in roots)


def delete_game_folders(
    recorded: Iterable[str], roots: set[Path], protected: Iterable[Path] = (),
) -> list[str]:
    """Delete the ``recorded`` folders and every marked one under ``roots``.

    A folder that holds a library root or a ``protected`` folder (the user's
    GameVault archives) is kept, whatever a record says.

    Returns the folders that are still there.
    """
    failed: list[str] = []
    off_limits = {*roots, *protected}
    marked = (str(d) for d, _store, _gid in marker_sweep.iter_marked_dirs(roots))
    for raw in sorted({r for r in (*recorded, *marked) if r}):
        folder = Path(raw).expanduser()
        if not folder.is_absolute() or not folder.is_dir():
            continue
        if _holds_a_library(folder, off_limits):
            logger.warning("[cleanup] %s holds a game library or archives; kept", folder)
            continue
        if safe_rmtree(folder):
            logger.info("[cleanup] deleted game folder %s", folder)
        else:
            failed.append(str(folder))
    return failed


def marked_prefixes(roots: set[Path], store: str) -> Iterator[Path]:
    """A wrapper store's prefixes under ``roots`` that carry one of our markers."""
    for root in roots:
        for prefix in root.glob(f"prefixes/{store}/*"):
            if prefix.is_dir() and any(prefix.glob(".unifideck*")):
                yield prefix


def remove_empty_store_folders(roots: set[Path]) -> None:
    """Remove the folders Unifideck made for a store, when nothing is in them."""
    for root in roots:
        folders = [root] if root.name in _STORE_FOLDERS else []
        if (root / "prefixes").is_dir():
            folders += [root / "prefixes" / store for store in _WRAPPER_STORES]
            folders.append(root / "prefixes")
        for folder in folders:
            with contextlib.suppress(OSError):
                folder.rmdir()  # only succeeds when empty
