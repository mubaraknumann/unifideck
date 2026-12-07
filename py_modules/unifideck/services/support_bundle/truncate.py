"""Reading a log within a byte cap: its tail, or its head and its tail.

Split out of ``collect.py``, which owns everything else about a bundle.
"""
from __future__ import annotations

from pathlib import Path

from .spec import HEAD_TAIL_BANNER, HEAD_TAIL_MARKER, TRUNCATION_BANNER


def _read_capped(path: Path, cap: int, tail: bool) -> tuple[bytes, int, bool]:
    """Read at most ``cap`` bytes, from the end when ``tail``.

    Tailing is the right default for append-only logs: the failure
    being reported is at the end. A head truncation of a session log
    yields the boot banner and nothing about the crash. Logs whose
    start matters too use ``_read_head_tail`` instead.

    The first partial line of a tail is dropped so JSONL stays parseable
    and text stays readable — but only when there *is* a line break to
    align to. A window with no newline at all (one very long line, or a
    single-line file) used to partition down to zero bytes and collect a
    banner reading "kept 0" instead of the content. Some game logs are
    exactly that shape, so the alignment is now best-effort.
    """
    size = path.stat().st_size
    if size <= cap:
        return path.read_bytes(), size, False
    with path.open("rb") as handle:
        if tail:
            handle.seek(size - cap)
            data = handle.read()
            head, newline, rest = data.partition(b"\n")
            data = rest if newline else head
        else:
            data = handle.read(cap)
    banner = TRUNCATION_BANNER.format(kept=len(data), total=size).encode("utf-8")
    return banner + data, size, True


def _read_head_tail(path: Path, cap: int) -> tuple[bytes, int, bool]:
    """Read at most ``cap`` bytes: the first half and the last half.

    For logs whose start matters as much as their end. A traced game
    log runs to tens of MB, and a tail alone dropped the startup, where
    a title looks up its DLC and signs in. The head is cut back to its
    last line break and the tail starts after its first one, each only
    when there is a line break to align to (as in ``_read_capped``).
    """
    size = path.stat().st_size
    if size <= cap:
        return path.read_bytes(), size, False
    with path.open("rb") as handle:
        head = handle.read(cap // 2)
        handle.seek(size - (cap - cap // 2))
        tail = handle.read()
    cut_at = head.rfind(b"\n")
    if cut_at >= 0:
        head = head[:cut_at + 1]
    first, newline, rest = tail.partition(b"\n")
    tail = rest if newline else first
    banner = HEAD_TAIL_BANNER.format(head=len(head), tail=len(tail), total=size)
    marker = HEAD_TAIL_MARKER.format(cut=size - len(head) - len(tail))
    return banner.encode("utf-8") + head + marker.encode("utf-8") + tail, size, True
