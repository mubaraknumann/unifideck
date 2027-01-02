"""The launcher path that shortcut IDs are computed from.

A shortcut ID is ``crc32("<launcher path>|<game>")``. Steam keys playtime,
artwork, collections and the Proton choice on that ID, so computing it from
wherever the launcher is installed today means moving the launcher gives
every shortcut a new ID and loses all of that.

This module separates the two. The path used for IDs, the *anchor*, is read
off the shortcuts Steam already has and kept in ``shortcut_identity.json``.
The path written into a shortcut's ``Exe`` is still the real launcher.

The anchor is only ever saved when existing shortcuts prove it. Without one,
the launcher's own path is used, which is what every release before this did.
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from unifideck.core import active_host

from .games_map import generate_app_id
from .launch_options import get_full_id
from .orphan_scan import _is_launcher_exe
from .vdf_read import entries_of, read_vdf_sync

logger = logging.getLogger(__name__)

_FILE_NAME = "shortcut_identity.json"
_KEY = "appid_anchor"
_PLUGIN_LAUNCHER = "homebrew/plugins/Unifideck/bin/unifideck-launcher"
#: Anchor per file, so a sync of a whole library reads the file once.
_loaded: dict[Path, str | None] = {}


def _anchor_file() -> Path:
    return Path.home() / ".local" / "share" / "unifideck" / _FILE_NAME


def _default_anchor(launcher_path: str) -> str:
    """For a user without shortcuts yet.

    The Unifideck app takes the path the Unifideck Decky plugin would have,
    installed or not. So a game has the same ID in both, and gets it back
    after everything was deleted and installed again.
    """
    if active_host.this_host() == active_host.STANDALONE:
        return str(Path.home() / _PLUGIN_LAUNCHER)
    return launcher_path


def _stored_anchor() -> str | None:
    path = _anchor_file()
    if path not in _loaded:
        _loaded[path] = _read(path)
    return _loaded[path]


def _read(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        logger.warning("[AppIdAnchor] cannot read %s: %s", path, e)
        return None
    anchor = data.get(_KEY) if isinstance(data, dict) else None
    return anchor if isinstance(anchor, str) and anchor else None


def shortcut_app_id(launcher_path: str, identity: str) -> int:
    """The ID of the shortcut for ``identity``, wherever the launcher is.

    Every shortcut ID comes from here. ``generate_app_id`` is the bare
    formula; calling it with the current launcher path would re-key the
    library once the launcher moves.
    """
    return generate_app_id(
        _stored_anchor() or _default_anchor(launcher_path), identity,
    )


def count_matches(
    rows: Iterable[Any], extra: Iterable[str] = (),
) -> Counter[str]:
    """How many of our shortcuts each candidate launcher path explains.

    Candidates are the ``Exe`` paths of the shortcuts plus ``extra``: a
    shortcut whose launcher has moved no longer names the path its ID came
    from.
    """
    ours: list[tuple[int, str]] = []
    candidates = {path for path in extra if path}
    for row in rows:
        parsed = _our_row(row)
        if parsed is None:
            continue
        exe, app_id, identity = parsed
        candidates.add(exe)
        ours.append((app_id, identity))
    return Counter({
        path: sum(
            generate_app_id(path, identity) & 0xFFFFFFFF == app_id
            for app_id, identity in ours
        )
        for path in candidates
    })


def _our_row(row: Any) -> tuple[str, int, str] | None:
    """``(exe, unsigned id, identity)`` of a shortcut of ours, else ``None``."""
    if not isinstance(row, dict):
        return None
    # Steam has written these keys in either case across versions.
    fields = {str(key).lower(): value for key, value in row.items()}
    exe, app_id = str(fields.get("exe") or "").strip('"'), fields.get("appid")
    if not isinstance(app_id, int) or not _is_launcher_exe(exe, ""):
        return None
    options = str(fields.get("launchoptions") or "")
    # Sign-in shortcuts are keyed on their name, not on a game.
    identity = (
        str(fields.get("appname") or "")
        if "_ACTION=auth" in options
        else get_full_id(options)
    )
    return (exe, app_id & 0xFFFFFFFF, identity) if identity else None


def establish_anchor(shortcut_files: Iterable[Path], launcher_path: str) -> str:
    """Work out the anchor from Steam's shortcuts and save it.

    Returns the path IDs are computed from after this call. Blocking: run it
    in a thread, before anything computes an ID.
    """
    stored = _stored_anchor()
    rows = [
        row
        for path in shortcut_files
        for row in entries_of(read_vdf_sync(str(path)).data).values()
    ]
    default = _default_anchor(launcher_path)
    matches = count_matches(rows, [stored or "", launcher_path, default])
    best = max(
        matches,
        # On a tie the saved anchor wins, then the default.
        key=lambda path: (matches[path], path == stored, path == default),
        default="",
    )
    if not best or not matches[best]:
        return stored or default
    if best != stored:
        _replace_anchor(stored, best, matches[best])
    return best


def _replace_anchor(stored: str | None, anchor: str, verified: int) -> None:
    from unifideck.config.config_persistence import atomic_write_json

    if stored:
        logger.warning(
            "[AppIdAnchor] the saved path %s does not match Steam's "
            "shortcuts; using %s, which explains %d of them",
            stored, anchor, verified,
        )
    path = _anchor_file()
    # Used even when saving fails: the shortcuts on disk prove it.
    _loaded[path] = anchor
    try:
        atomic_write_json(path, {"v": 1, _KEY: anchor, "verified": verified})
    except OSError as e:
        logger.warning(
            "[AppIdAnchor] could not save %s: %s. Shortcut IDs are right "
            "for now, and are worked out again at the next start", path, e,
        )
        return
    logger.info("[AppIdAnchor] %s matches %d shortcut(s)", anchor, verified)
