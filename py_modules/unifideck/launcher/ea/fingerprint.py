"""Keep an EA game's machine fingerprint the same on every launch.

EA counts every new machine fingerprint as another PC and refuses the game
after a few ("Too many computers", ``CG_LIMIT_EXCEEDED``). ``maxima-cli`` never
sends a fingerprint other than a game's first (``unifideck-licence-stability``),
but the game computes its own as well, from what Wine reports. Every input is
fixed hardware except one: Wine reports the Windows install date as the
modification time of the prefix's ``drive_c``. Anything written at the top of
``drive_c``, or a recreated prefix, moves it, and older activation versions
hash it. So the date is put back before each launch.

Two places keep it:

* ``install_dates.json``, by EA content id: the date EA last accepted the
  game's fingerprint with (:func:`confirm_install_date`). It outlives an
  uninstall, so a reinstall into a new prefix gets the same date back.
* the install record's ``drive_c_mtime_ns``: the first date seen in this
  install, used until a date is confirmed. Builds before the store kept only
  this, and it was deleted with the record on uninstall.

When Maxima refuses a changed fingerprint and no date was ever confirmed, the
first fingerprint cannot be rebuilt: :func:`forget_fingerprint` drops Maxima's
pin so the current one is sent (EA counts one more PC, once).

Standard library only: the launcher runs on the system Python.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import os
import tempfile
from pathlib import Path

from .records import InstallRecord, read_record, records_dir, write_record

logger = logging.getLogger(__name__)

#: Maxima's own pin file in its data folder: ``{content_id: fingerprint}``.
MAXIMA_FINGERPRINTS = "fingerprints.json"


def drive_c(prefix: Path) -> Path:
    """The prefix's ``drive_c``: under ``pfx`` for a Proton prefix."""
    nested = prefix / "pfx" / "drive_c"
    return nested if nested.is_dir() else prefix / "drive_c"


def dates_path() -> Path:
    """``~/.local/share/unifideck/ea/install_dates.json``, resolved at call time."""
    return records_dir().parent / "install_dates.json"


def _key(record: InstallRecord) -> str:
    # Maxima pins by content id; the game id only when a record lacks one.
    return record.content_id or record.game_id


def _read_json(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(data, handle, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def confirmed_date(record: InstallRecord) -> str:
    """The date EA last accepted this game's fingerprint with, or ``""``."""
    return _read_json(dates_path()).get(_key(record), "")


def pin_install_date(game_id: str, prefix: Path) -> None:
    """Put the game's known install date back on ``drive_c``; note the first one seen."""
    folder = drive_c(prefix)
    record = read_record(game_id)
    if record is None or not folder.is_dir():
        return
    try:
        stat = folder.stat()
    except OSError:
        return
    if not record.drive_c_mtime_ns:
        with contextlib.suppress(OSError):
            write_record(dataclasses.replace(record, drive_c_mtime_ns=str(stat.st_mtime_ns)))
    known = confirmed_date(record) or record.drive_c_mtime_ns
    if not known or stat.st_mtime_ns == int(known):
        return
    try:
        os.utime(folder, ns=(stat.st_atime_ns, int(known)))
        logger.info("[EA] restored %s's install date so its machine fingerprint stays the same", game_id)
    except OSError as e:
        logger.warning(
            "[EA] could not restore %s's install date at %s (%s): the game may see a new machine fingerprint "
            "and EA may count another PC", game_id, folder, e,
        )


def confirm_install_date(game_id: str, prefix: Path) -> None:
    """EA accepted the fingerprint: keep the date it was computed with, past any uninstall."""
    record = read_record(game_id)
    folder = drive_c(prefix)
    if record is None or not folder.is_dir() or confirmed_date(record):
        return
    try:
        mtime = folder.stat().st_mtime_ns
        dates = _read_json(dates_path())
        dates[_key(record)] = str(mtime)
        _write_json(dates_path(), dates)
    except OSError as e:
        logger.warning(
            "[EA] could not keep %s's install date (%s): a reinstall may show EA a new PC", game_id, e,
        )


def forget_fingerprint(record: InstallRecord, maxima_data: Path) -> bool:
    """Drop Maxima's pinned fingerprint for this game; True when one was dropped."""
    path = maxima_data / MAXIMA_FINGERPRINTS
    pins = _read_json(path)
    if pins.pop(record.content_id, None) is None:
        return False
    try:
        _write_json(path, pins)
    except OSError as e:
        logger.warning("[EA] could not reset %s's machine fingerprint at %s (%s)", record.game_id, path, e)
        return False
    return True
