"""Readable class-name maps out of Steam's steamui JavaScript.

Webpack builds (prettified by SteamTracking) export every CSS module as
`<id>: (e) => { e.exports = { Readable: "hash", ... } }`.

Vite builds (minified, as installed) erased most readable names, but some
CSS modules survive as namespace objects `{Readable:()=>VAR,...}` or default
objects `{Readable:VAR,...}` with `VAR=\\`hash\\``. Those are exact ground
truth for the new build.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# A CSS-module class hash: no spaces, letters/digits/_/-, long enough to be
# a hash rather than a value such as `800ms` or `auto`.
_WEBPACK_HASH = re.compile(r"^[A-Za-z0-9_-]{16,32}$")
_VITE_HASH = re.compile(r"^[A-Za-z0-9_-]{6,16}-$")


@dataclass
class ClassMap:
    """One CSS module: readable key -> class (or raw value)."""

    source: str
    classes: dict[str, str]


_EXPORTS = re.compile(r"(\d+)\s*:\s*\(?\w+\)?\s*=>\s*\{\s*\w+\.exports\s*=\s*\{")
_ENTRY = re.compile(r'^\s*("?[\w$-]+"?)\s*:\s*"([^"\n]*)"\s*,?\s*$')


def webpack_maps(text: str, file: str) -> list[ClassMap]:
    """Every CSS-module export object in a prettified webpack bundle."""
    maps = []
    for m in _EXPORTS.finditer(text):
        entries: dict[str, str] = {}
        pos = m.end()
        for line in text[pos:].split("\n")[1:]:
            stripped = line.strip()
            if stripped.startswith("}"):
                break
            e = _ENTRY.match(line)
            if not e:
                entries = {}
                break
            entries[e.group(1).strip('"')] = e.group(2)
        if entries and any(_WEBPACK_HASH.match(v) for v in entries.values()):
            maps.append(ClassMap(f"{file}#{m.group(1)}", entries))
    return maps


_CONST = re.compile(r"(?:^|[,;{\s])([\w$]+)=`([^`$\\]*)`")
_NS_ENTRY = re.compile(r'(?:([\w$]+)|"([^"]+)"):\(\)=>([\w$]+)')
_OBJ_ENTRY = re.compile(r'(?:([\w$]+)|"([^"]+)"):([\w$]+)(?=[,}])')


def _objects(text: str, entry: re.Pattern[str]):
    """Runs of `entry` matches separated only by commas: one object each."""
    run: list[re.Match[str]] = []
    last_end = -1
    for m in entry.finditer(text):
        if run and text[last_end : m.start()] == ",":
            run.append(m)
        else:
            if len(run) >= 2:
                yield run
            run = [m]
        last_end = m.end()
    if len(run) >= 2:
        yield run


# React CSSTransition `classNames` objects: built in code from another
# module's classes, so they are not a CSS module of their own.
_TRANSITION_KEYS = {
    "appear",
    "appearActive",
    "appearDone",
    "enter",
    "enterActive",
    "enterDone",
    "exit",
    "exitActive",
    "exitDone",
}


def vite_truth(text: str, file: str) -> list[ClassMap]:
    """Readable class maps that survive verbatim in a minified Vite chunk."""
    consts = {m.group(1): m.group(2) for m in _CONST.finditer(text)}
    maps: list[ClassMap] = []
    seen: set[tuple[tuple[str, str], ...]] = set()
    for pattern in (_NS_ENTRY, _OBJ_ENTRY):
        for run in _objects(text, pattern):
            entries: dict[str, str] = {}
            for m in run:
                key = m.group(1) or m.group(2)
                value = consts.get(m.group(3))
                if value is not None:
                    entries[key] = value
            hashes = [v for v in entries.values() if _VITE_HASH.match(v)]
            if len(hashes) < 2 or len(hashes) < len(run) // 2:
                continue
            if set(entries) <= _TRANSITION_KEYS:
                continue
            frozen = tuple(sorted(entries.items()))
            if frozen in seen:
                continue
            seen.add(frozen)
            maps.append(ClassMap(f"{file}@{run[0].start()}", entries))
    return maps
