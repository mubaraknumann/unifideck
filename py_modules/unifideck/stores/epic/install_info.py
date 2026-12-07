"""Read the game folder and the finished size from ``legendary install`` output.

legendary logs both before the first byte downloads::

    [Core] INFO: Install path: /home/deck/Games/Game
    [cli] INFO: Install size: 1234.56 MiB

The size is the full game, except in one case. With install tags (always set
for a Selective Downloads title) legendary sums only the files it still has
to fetch, so a resumed download reports what is left. That size is dropped.

``--with-dlcs`` installs each DLC in the same run and logs its own lines.
Only the first of each counts, which is the base game.
"""

from __future__ import annotations

import re
from typing import Any

from unifideck.stores.shared.install_target import install_target

_PATH_RE = re.compile(r"\bInstall path:\s*(\S.*?)\s*$")
_SIZE_RE = re.compile(r"\bInstall size:\s*([\d.]+)\s*([KMGT]i?B|B)\b", re.IGNORECASE)
_RESUME_MARK = "Found previously interrupted download"
_FILTER_MARK = "Remaining files after filtering"

_UNIT = {"b": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}


def parse_install_path(line: str) -> str | None:
    """The absolute folder on an ``Install path:`` line, else None."""
    match = _PATH_RE.search(line)
    if match is None:
        return None
    path = match.group(1)
    return path if path.startswith("/") else None


def parse_install_size(line: str) -> int | None:
    """Bytes on an ``Install size: N <unit>`` line, else None."""
    match = _SIZE_RE.search(line)
    if match is None:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    size = int(value * _UNIT[match.group(2)[0].lower()])
    return size if size > 0 else None


class LegendaryInstallInfo:
    """Collects one legendary run's folder and size. One instance per run."""

    def __init__(self) -> None:
        self.install_dir: str | None = None
        self.total_bytes: int | None = None
        self._resumed = False
        self._filtered = False
        self._size_seen = False

    def feed(self, line: str) -> dict[str, Any] | None:
        """The progress keys this line adds, or None when it adds none."""
        if _RESUME_MARK in line:
            self._resumed = True
        if _FILTER_MARK in line:
            self._filtered = True
        if self.install_dir is None:
            path = parse_install_path(line)
            if path is not None:
                self.install_dir = path
                return install_target(path)
        if not self._size_seen:
            size = parse_install_size(line)
            if size is not None:
                self._size_seen = True
                if self._resumed and self._filtered:
                    return None
                self.total_bytes = size
                return install_target(self.install_dir, size)
        return None
