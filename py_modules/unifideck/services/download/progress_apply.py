"""services/download/progress_apply.py — one store progress report onto an item.

Stores report progress in two shapes: a bare percentage (float) or a dict
(``percentage``, ``downloaded_bytes``, ``total_bytes``, ``speed_bps``,
``eta_seconds``, ``phase``, and, once known, ``install_dir`` and
``install_total_bytes``). This applies either onto a ``DownloadItem``.

After a resume, some CLIs report over the REMAINING work only
(``RESUME_REPORTS_REMAINING_STORES``). Shown as-is, the bar would jump back
from where the pause left it. Those reports are re-based here: the remaining
share maps onto what was left at the pause, and bytes add to what was done.
"""

from __future__ import annotations

from typing import Any

from .models import DownloadItem
from .worker_helpers import apply_dict_progress

#: Keys whose value is a path or a size the item keeps, set when reported.
_INSTALL_FIELDS: tuple[tuple[str, str, Any], ...] = (
    ("install_dir", "install_dir", str),
    ("install_total_bytes", "install_total_bytes", int),
)


def _reported_percent(progress: Any) -> float | None:
    if isinstance(progress, (int, float)) and not isinstance(progress, bool):
        return float(progress)
    if isinstance(progress, dict):
        pct = progress.get("percentage") or progress.get("progress_percent")
        if isinstance(pct, (int, float)):
            return float(pct)
    return None


def _rebase(item: DownloadItem, progress: Any, total_before: int) -> None:
    """Map a remaining-work report onto the whole install."""
    base = item.resume_base_percent
    if base <= 0:
        return
    if _reported_percent(progress) is not None:
        item.progress = base + item.progress * (100.0 - base) / 100.0
    if isinstance(progress, dict):
        if "downloaded_bytes" in progress:
            item.downloaded_bytes = item.resume_base_bytes + item.downloaded_bytes
        if "total_bytes" in progress and item.total_bytes < total_before:
            # A remaining-work total is smaller than the real one.
            item.total_bytes = total_before


def apply_progress(item: DownloadItem, progress: Any) -> None:
    """Apply one store progress report onto ``item``."""
    total_before = item.total_bytes
    if isinstance(progress, (int, float)) and not isinstance(progress, bool):
        item.progress = float(progress)
        if item.progress > 0:
            item.download_phase = "downloading"
    elif isinstance(progress, dict):
        apply_dict_progress(item, progress)
        for key, attr, conv in _INSTALL_FIELDS:
            value = progress.get(key)
            if value:
                setattr(item, attr, conv(value))
    _rebase(item, progress, total_before)
    item.progress = min(100.0, max(0.0, item.progress))
