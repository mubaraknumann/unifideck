"""Per-game install choices the user made in a picker, saved as JSON.

One small file per kind of choice, ``{key: [ids]}``: the optional
components of an Epic Selective Downloads title (``epic/sdl.py``) and the
DLC of an Epic or GOG game (``shared/dlc.py``). An install reads the
choice, and so does every later install and update of the game, so an
update never adds what the user left out.

``None`` means the user was never asked: the caller then keeps its old
behaviour (install everything), so games installed before the picker
existed are unchanged.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def read_choice(file: str, key: str) -> list[str] | None:
    """The ids saved for ``key`` in ``file``, or None if never asked."""
    try:
        with Path(file).expanduser().open() as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    chosen = data.get(key) if isinstance(data, dict) else None
    if not isinstance(chosen, list):
        return None
    return [item for item in chosen if isinstance(item, str)]


def save_choice(file: str, key: str, ids: list[str]) -> bool:
    """Save ``ids`` for ``key`` in ``file`` atomically; False (logged) on failure."""
    path = Path(file).expanduser()
    data: dict[str, Any] = {}
    try:
        with path.open() as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, json.JSONDecodeError):
        pass
    data[key] = list(dict.fromkeys(ids))
    tmp = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data))
        tmp.replace(path)
    except OSError as e:
        logger.warning(
            "[choices] could not save the choice for %s to %s (%s); "
            "the install takes everything", key, path, e,
        )
        return False
    return True
