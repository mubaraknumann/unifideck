"""Disk progress of an install (Steam's "Installing files" + "Disk usage"),
and progress re-basing after a resume."""
import os

import pytest

from unifideck.services.download.disk_progress import DiskProgressSampler
from unifideck.services.download.models import DownloadItem
from unifideck.services.download.progress_apply import apply_progress

MIB = 1024 * 1024


def _item(**kw):
    base = {"store": "epic", "game_id": "g", "install_path": "/base"}
    base.update(kw)
    return DownloadItem(**base)


def _write(path, size):
    with open(path, "wb") as f:
        f.write(os.urandom(1024) * (size // 1024))
        f.flush()
        os.fsync(f.fileno())


# ── sampler, against a real directory ─────────────────────


@pytest.mark.asyncio
async def test_samples_allocated_size_and_rate(tmp_path):
    item = _item(install_dir=str(tmp_path), install_total_bytes=8 * MIB)
    s = DiskProgressSampler(interval_s=1.0)

    _write(tmp_path / "a.bin", 2 * MIB)
    assert await s.sample(item, now=10.0)
    assert item.disk_bytes >= 2 * MIB
    first = item.disk_bytes

    _write(tmp_path / "b.bin", 4 * MIB)
    assert not await s.sample(item, now=10.5), "sampled inside the interval"
    assert await s.sample(item, now=12.0)
    assert item.disk_bytes - first >= 4 * MIB
    assert 1.9 <= item.disk_mbps <= 2.2  # ~4 MiB over 2 s
    assert 70 <= item.to_dict()["disk_percent"] <= 80


@pytest.mark.asyncio
async def test_sparse_holes_are_not_progress(tmp_path):
    with open(tmp_path / "sparse.bin", "wb") as f:
        f.truncate(64 * MIB)
    item = _item(install_dir=str(tmp_path), install_total_bytes=64 * MIB)
    await DiskProgressSampler().sample(item, now=1.0)
    assert item.disk_bytes < MIB


@pytest.mark.asyncio
async def test_no_dir_or_update_means_no_sample(tmp_path):
    s = DiskProgressSampler()
    assert not await s.sample(_item(), now=1.0)
    upd = _item(install_dir=str(tmp_path), is_update=True, install_total_bytes=1)
    assert not await s.sample(upd, now=1.0)
    assert upd.to_dict()["disk_percent"] is None


@pytest.mark.asyncio
async def test_missing_dir_reads_zero(tmp_path):
    item = _item(install_dir=str(tmp_path / "not-yet"), install_total_bytes=MIB)
    assert await DiskProgressSampler().sample(item, now=1.0)
    assert item.disk_bytes == 0


def test_disk_percent_rules():
    item = _item(install_dir="/x", install_total_bytes=1000, disk_bytes=250)
    assert item.disk_percent() == 25.0
    item.disk_bytes = 5000
    assert item.disk_percent() == 100.0, "never above 100"
    assert _item(install_dir="/x").disk_percent() is None, "unknown size"
    assert _item(install_total_bytes=5).disk_percent() is None, "unknown folder"
    done = _item(install_dir="/x", install_total_bytes=10, disk_bytes=1, status="complete")
    assert done.disk_percent() == 100.0


# ── progress reports ──────────────────────────────────────


def test_install_fields_are_kept_from_a_report():
    item = _item()
    apply_progress(item, {"install_dir": "/games/x", "install_total_bytes": 123})
    assert (item.install_dir, item.install_total_bytes) == ("/games/x", 123)
    apply_progress(item, {"percentage": 10})
    assert item.install_dir == "/games/x", "a later report without it cleared it"
    assert item.progress == 10


def test_bare_percentage():
    item = _item()
    apply_progress(item, 42.5)
    assert item.progress == 42.5
    assert item.download_phase == "downloading"


def test_resume_rebases_a_remaining_work_percentage():
    item = _item(resume_base_percent=40.0)
    apply_progress(item, 50.0)  # half of the remaining 60 %
    assert item.progress == pytest.approx(70.0)
    apply_progress(item, 100.0)
    assert item.progress == pytest.approx(100.0)


def test_resume_rebases_bytes_and_keeps_the_real_total():
    item = _item(store="gog", resume_base_percent=25.0, resume_base_bytes=250, total_bytes=1000)
    apply_progress(item, {"percentage": 0, "downloaded_bytes": 0, "total_bytes": 750})
    assert item.total_bytes == 1000, "the remaining-work total replaced the real one"
    assert item.downloaded_bytes == 250
    apply_progress(item, {"percentage": 100, "downloaded_bytes": 750, "total_bytes": 750})
    assert item.downloaded_bytes == 1000
    assert item.progress == pytest.approx(100.0)


def test_a_report_without_percentage_does_not_rebase_twice():
    item = _item(resume_base_percent=50.0)
    apply_progress(item, 20.0)
    assert item.progress == pytest.approx(60.0)
    apply_progress(item, {"install_dir": "/x"})
    assert item.progress == pytest.approx(60.0)


def test_progress_is_clamped():
    item = _item(resume_base_percent=90.0)
    apply_progress(item, 150.0)
    assert item.progress == 100.0
