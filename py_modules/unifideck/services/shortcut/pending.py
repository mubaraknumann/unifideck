"""Changes to ``shortcuts.vdf`` that the running Steam client has not loaded.

Steam reads the file once, when it starts. After that it works from memory,
and any shortcut change or game launch makes it write that memory over the
whole file (measured 2027-01-01: within 0.5 s for a change, 1 to 9 s for a
launch). Whatever a sync added since Steam started is erased.

So every write of ours is also recorded here, and :mod:`vdf_guard` applies the
record again whenever Steam has rewritten the file. :mod:`live_check` clears
it once Steam shows the shortcuts.

Three kinds of change, because they are repaired differently:

* ``added``: rows Steam does not have. Missing from the file means erased.
  A row Steam *had* loaded is never in here, so a tile the user deletes
  stays deleted.
* ``removed``: appids Steam still has. Back in the file means written back.
* ``changed``: fields as ``[old, new]``. The new value is applied only over
  the old one, so a rename or launch option set in Steam is kept.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .vdf_read import entries_of
from .write_guard import is_ours

logger = logging.getLogger(__name__)

RECORD_NAME = "pending_shortcuts.json"

Row = dict[str, Any]

#: Steam clients differ in how they spell these two keys (``AppName`` on one
#: device, ``appname`` on another) and read either. Our code writes this form.
_CANONICAL_KEYS = {"appname": "AppName", "exe": "Exe"}


@dataclass
class PendingChanges:
    """What one ``shortcuts.vdf`` still owes the running client."""

    added: dict[int, Row] = field(default_factory=dict)
    removed: set[int] = field(default_factory=set)
    changed: dict[int, dict[str, list[Any]]] = field(default_factory=dict)
    #: The Steam process these changes are waiting on (:func:`steam_session`).
    session: str = ""
    #: Steam starts that did not pick up ``added``.
    missed_starts: int = 0

    def __bool__(self) -> bool:
        return bool(self.added or self.removed or self.changed)


@dataclass
class PendingRecord:
    """Every file's pending changes, keyed by its path (one per account)."""

    files: dict[str, PendingChanges] = field(default_factory=dict)
    #: Files whose missing shortcuts were restored once (:mod:`live_check`).
    restored: set[str] = field(default_factory=set)

    def for_path(self, path: str) -> PendingChanges:
        """The changes for *path*, created empty when there are none."""
        return self.files.setdefault(path, PendingChanges())


def canonical_row(row: Row) -> Row:
    """*row* with the key spelling our code reads and writes, order kept."""
    return {_CANONICAL_KEYS.get(key, key): value for key, value in row.items()}


def _our_rows(data: dict[str, Any], launcher: str) -> dict[int, Row]:
    return {
        row["appid"]: canonical_row(row) for row in entries_of(data).values()
        if is_ours(row, launcher) and isinstance(row.get("appid"), int)
    }


# ── recording ──────────────────────────────────────────────────────


def note_write(
    pending: PendingChanges, before: dict[str, Any], after: dict[str, Any],
    launcher: str,
) -> None:
    """Record the difference a write of ours makes to the file."""
    old_rows = _our_rows(before, launcher)
    new_rows = _our_rows(after, launcher)
    pending.added = {k: v for k, v in pending.added.items() if k in new_rows}
    pending.changed = {k: v for k, v in pending.changed.items() if k in new_rows}
    pending.removed |= old_rows.keys() - new_rows.keys()
    pending.removed -= new_rows.keys()
    for appid, row in new_rows.items():
        if appid in pending.added or appid not in old_rows:
            pending.added[appid] = row
            pending.changed.pop(appid, None)
        else:
            _note_fields(pending, appid, old_rows[appid], row)


def _same(old: Any, new: Any) -> bool:
    """Equal as Steam stores them: it drops empty tags when it writes."""
    if isinstance(old, dict) and isinstance(new, dict):
        return [v for v in old.values() if v] == [v for v in new.values() if v]
    return bool(old == new)


def _note_fields(
    pending: PendingChanges, appid: int, old: Row, new: Row,
) -> None:
    fields = pending.changed.get(appid, {})
    for name, value in new.items():
        was = old.get(name)
        if not _same(was, value):
            # Two writes in a row: Steam still has the first one's old value.
            first = fields[name][0] if name in fields else was
            fields[name] = [first, value]
        elif name in fields and fields[name][1] != value:
            del fields[name]
    if fields:
        pending.changed[appid] = fields
    else:
        pending.changed.pop(appid, None)


# ── applying ───────────────────────────────────────────────────────


def apply_pending(
    data: dict[str, Any], pending: PendingChanges, launcher: str,
) -> int:
    """Apply *pending* to a file Steam wrote; return how many rows changed."""
    if not pending:
        return 0
    rows = data.get("shortcuts")
    if not isinstance(rows, dict):
        rows = data["shortcuts"] = {}
    back = [
        key for key, row in rows.items()
        if is_ours(row, launcher) and row.get("appid") in pending.removed
    ]
    for key in back:
        del rows[key]
    present = {
        row["appid"]: row for row in rows.values()
        if isinstance(row, dict) and isinstance(row.get("appid"), int)
    }
    count = len(back)
    for appid, fields in pending.changed.items():
        row = present.get(appid)
        if row is not None and is_ours(row, launcher):
            count += _apply_fields(row, fields)
    next_key = max((int(k) for k in rows if k.isdigit()), default=-1) + 1
    for appid, row in pending.added.items():
        if appid not in present:
            rows[str(next_key)] = dict(row)
            next_key += 1
            count += 1
    return count


def _apply_fields(row: Row, fields: dict[str, list[Any]]) -> bool:
    spelled = {_CANONICAL_KEYS.get(key, key): key for key in row}
    applied = False
    for name, (old, new) in fields.items():
        key = spelled.get(name, name)
        if row.get(key) == old and old != new:
            row[key] = new
            applied = True
    return applied


# ── storage ────────────────────────────────────────────────────────


def record_path(data_dir: str) -> Path:
    """Where the record lives."""
    return Path(data_dir) / RECORD_NAME


def load_record(data_dir: str) -> PendingRecord:
    """Read the record. A missing or damaged one is empty."""
    path = record_path(data_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return PendingRecord(
            files={
                name: PendingChanges(
                    added={int(k): v for k, v in item["added"].items()},
                    removed={int(k) for k in item["removed"]},
                    changed={int(k): v for k, v in item["changed"].items()},
                    session=str(item["session"]),
                    missed_starts=int(item["missed_starts"]),
                )
                for name, item in raw["files"].items()
            },
            restored=set(raw["restored"]),
        )
    except FileNotFoundError:
        return PendingRecord()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        logger.exception(
            "[PendingShortcuts] %s is unreadable: games added by the "
            "last sync may be missing in Steam until the next sync", path,
        )
        return PendingRecord()


def save_record(data_dir: str, record: PendingRecord) -> None:
    """Write the record atomically."""
    path = record_path(data_dir)
    payload = {
        "files": {
            name: {
                "added": item.added, "removed": sorted(item.removed),
                "changed": item.changed, "session": item.session,
                "missed_starts": item.missed_starts,
            }
            for name, item in record.files.items() if item
        },
        "restored": sorted(record.restored),
    }
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)
    except (OSError, TypeError, ValueError):
        logger.exception(
            "[PendingShortcuts] could not save %s: Steam may drop the "
            "games this sync added", path,
        )
        tmp.unlink(missing_ok=True)


def record_write(
    data_dir: str, shortcuts_path: str, before: dict[str, Any],
    after: dict[str, Any], launcher: str,
) -> None:
    """Record a write that is about to happen. Blocking."""
    record = load_record(data_dir)
    pending = record.for_path(shortcuts_path)
    note_write(pending, before, after, launcher)
    pending.session = steam_session()
    pending.missed_starts = 0
    save_record(data_dir, record)


# ── which Steam ────────────────────────────────────────────────────


def _started(pid: str) -> int | None:
    """Start time of *pid* if it is a Steam process, in clock ticks."""
    try:
        # ``pid (comm) state ppid …``: starttime is the 22nd field.
        head, _, tail = Path(f"/proc/{pid}/stat").read_text().rpartition(")")
        if head.partition("(")[2] == "steam":
            return int(tail.split()[19])
    except (OSError, ValueError, IndexError):
        pass
    return None


def steam_session() -> str:
    """Identify the running Steam client, or ``""``.

    From the pid file the client writes at start. Not from the process list:
    an outer ``steam`` process stays alive when the client inside restarts.
    """
    try:
        pid = (Path.home() / ".steam/steam.pid").read_text().strip()
    except OSError:
        return ""
    started = _started(pid) if pid.isdigit() else None
    return f"{pid}:{started}" if started is not None else ""
