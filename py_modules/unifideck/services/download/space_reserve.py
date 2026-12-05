"""services/download/space_reserve.py — hold the disk space an install needs.

Steam preallocates a game's files before it downloads them, so nothing else
can take the space halfway through. The store CLIs we bundle write files as
they go and preallocate nothing, so the space is held for them instead: one
reservation file per running install, next to the game, of the size still
missing.

* Made with ``fallocate(2)`` mode 0, called directly. That takes the blocks
  without writing anything. ``posix_fallocate`` is not used: where the
  filesystem cannot allocate (some SD card formats through FUSE), glibc would
  emulate it by writing zeros, minutes for a large game. There, nothing is
  reserved and the install runs as before.
* Shrunk as the game lands on disk (``disk_progress``), to what is still
  missing minus :data:`HEADROOM_BYTES`. The headroom is what the CLI writes
  into between two samples; without it the reservation itself would fill
  the disk under the install.
* Released when the install ends, fails, is cancelled or paused.
* Every reservation path is recorded in a small JSON file, and
  :func:`sweep_stale` deletes what a crash left behind.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import errno
import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

GIB = 1024 ** 3
#: Space left free for the CLI to write into between two shrinks.
HEADROOM_BYTES = 1 * GIB
#: Below this, a reservation is not worth a file.
MIN_RESERVE_BYTES = 256 * 1024 * 1024
#: Reservation files are named so a sweep can never match anything else.
PREFIX = ".unifideck-reserved-"


def _fallocate(fd: int, length: int) -> None:
    """``fallocate(fd, 0, 0, length)``; raises OSError, never writes zeros."""
    libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
    fn = libc.fallocate
    fn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_longlong, ctypes.c_longlong]
    fn.restype = ctypes.c_int
    if fn(fd, 0, 0, length) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def reservation_path(base_dir: str, key: str) -> str:
    """Where the reservation for install ``key`` ("store:game_id") lives."""
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in key)
    return str(Path(base_dir) / f"{PREFIX}{safe}")


class SpaceReservation:
    """The space held for one install."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.size = 0
        #: False once the filesystem said it cannot allocate: never retried.
        self.supported = True

    def hold(self, wanted: int) -> int:
        """Make the reservation ``wanted`` bytes (grow or shrink). Returns it.

        A grow that the disk cannot satisfy keeps what is already held: the
        install's own CLI then decides whether the game fits, as before.
        """
        wanted = max(0, int(wanted))
        if wanted < MIN_RESERVE_BYTES:
            self.release()
            return 0
        if not self.supported or wanted == self.size:
            return self.size
        try:
            if wanted < self.size:
                os.truncate(self.path, wanted)
            else:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600)
                try:
                    _fallocate(fd, wanted)
                finally:
                    os.close(fd)
            self.size = wanted
        except OSError as e:
            if e.errno in (errno.EOPNOTSUPP, errno.ENOSYS, errno.EINVAL):
                self.supported = False
                logger.info(
                    "[SpaceReserve] %s: filesystem cannot preallocate, "
                    "no space reserved", Path(self.path).parent,
                )
                self.release()
            elif e.errno == errno.ENOSPC:
                logger.warning(
                    "[SpaceReserve] not enough free space to reserve %d MiB "
                    "in %s; keeping %d MiB", wanted >> 20,
                    Path(self.path).parent, self.size >> 20,
                )
                # A failed fallocate may have extended the file partway.
                with contextlib.suppress(OSError):
                    os.truncate(self.path, self.size)
            else:
                logger.warning("[SpaceReserve] %s: %s", self.path, e)
        return self.size

    def release(self) -> None:
        """Give the space back."""
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)
        self.size = 0


class SpaceReserver:
    """All reservations of one download service, and their record on disk."""

    def __init__(self, record_file: str) -> None:
        self._record = record_file
        self._held: dict[str, SpaceReservation] = {}

    def update(self, key: str, base_dir: str, install_dir: str, total: int, on_disk: int) -> int:
        """Hold what install ``key`` still needs. Returns the bytes held.

        Nothing is held when ``base_dir`` is the install folder itself or
        inside it: the reservation would then count as the game's own
        progress. Before the folder is known, it is held in ``base_dir``.
        """
        if not base_dir or not Path(base_dir).is_dir():
            return 0
        if install_dir:
            base, inst = Path(base_dir).resolve(), Path(install_dir).resolve()
            if inst == base or base.is_relative_to(inst):
                self.release(key)
                return 0
        res = self._held.get(key)
        if res is None:
            res = SpaceReservation(reservation_path(base_dir, key))
            self._held[key] = res
            self._save()
        return res.hold(max(0, total - on_disk) - HEADROOM_BYTES)

    def release(self, key: str) -> None:
        res = self._held.pop(key, None)
        if res is not None:
            res.release()
            self._save()

    def release_all(self) -> None:
        for key in list(self._held):
            self.release(key)

    def held(self, key: str) -> int:
        res = self._held.get(key)
        return res.size if res else 0

    def _save(self) -> None:
        paths = sorted(r.path for r in self._held.values())
        try:
            Path(self._record).parent.mkdir(parents=True, exist_ok=True)
            Path(self._record).write_text(json.dumps(paths), encoding="utf-8")
        except OSError as e:
            logger.warning("[SpaceReserve] cannot record reservations: %s", e)

    def sweep_stale(self) -> int:
        """Delete reservations a crash left behind. Returns how many went.

        Only paths in our own record, and only files named with our prefix.
        """
        try:
            paths = json.loads(Path(self._record).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        gone = 0
        for p in paths if isinstance(paths, list) else []:
            if not isinstance(p, str) or not Path(p).name.startswith(PREFIX):
                continue
            with contextlib.suppress(FileNotFoundError):
                os.unlink(p)
                gone += 1
                logger.info("[SpaceReserve] removed a stale reservation: %s", p)
        self._save()
        return gone
