"""The finished size of a GOG install, from ``gogdl info`` output.

For a Windows or macOS build gogdl reports ``size`` per language::

    {"size": {"*": {"disk_size": 900}, "en-US": {"disk_size": 100}}, ...}

``*`` holds the files every language shares. A language key holds only that
language's own files. The install is therefore ``*`` plus the chosen
language. A Linux build reports no per-language ``size`` (its installer is
unpacked after download), so it gets no size.

gogdl's download progress cannot stand in for this: after a resume its total
is only what is left to fetch.
"""

from __future__ import annotations

import json
from typing import Any

_SHARED = "*"


def parse_size_info(stdout: str) -> dict[str, Any]:
    """The ``size`` dict of a ``gogdl info`` run, or empty when there is none."""
    for raw_line in reversed(stdout.splitlines()):
        line = raw_line.strip()
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        size = data.get("size") if isinstance(data, dict) else None
        if isinstance(size, dict) and size:
            return size
    return {}


def _disk_size(size_info: dict[str, Any], key: str) -> int | None:
    entry = size_info.get(key)
    if not isinstance(entry, dict):
        return None
    value = entry.get("disk_size")
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def disk_size_for(size_info: dict[str, Any], languages: list[str]) -> int | None:
    """Bytes on disk for an install in ``languages[0]``, or None when unsure.

    A game with only shared files needs no language key. A game with
    language files must list the chosen language, or the size is a guess.
    """
    if not size_info:
        return None
    shared = _disk_size(size_info, _SHARED) or 0
    if set(size_info) == {_SHARED}:
        return shared or None
    own = _disk_size(size_info, languages[0]) if languages else None
    if own is None:
        return None
    total = shared + own
    return total or None
