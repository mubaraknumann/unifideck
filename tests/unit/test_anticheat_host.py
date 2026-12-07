"""Easy Anti-Cheat Linux v2: the host checks and the EAC runtime lookup.

``probe_host`` reads a fake root, so every check is pinned without touching
the real ``/sys``: a passing desktop, SteamOS, each failing check, and an
unreadable file counting as unknown (never as failed).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from unifideck.launcher.anticheat import host
from unifideck.launcher.anticheat.games import needs_eac_v2_host
from unifideck.launcher.anticheat.runtime import (
    EAC_ENV,
    EAC_RUNTIME_DIR,
    apply_eac_runtime,
    game_uses_eac,
    installed_eac_runtime,
)


def _write(root: Path, rel: str, data: str | bytes) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data)


def _eligible_desktop(root: Path) -> Path:
    _write(root, host.CHECK_PATHS[host.STEAMOS], 'NAME="Bazzite"\nID=bazzite\nID_LIKE="fedora"\n')
    _write(root, host.CHECK_PATHS[host.SECURE_BOOT], b"\x06\x00\x00\x00\x01")
    _write(root, host.CHECK_PATHS[host.LOCKDOWN], "none [integrity] confidentiality\n")
    _write(root, host.CHECK_PATHS[host.TPM2], "2\n")
    (root / host.CHECK_PATHS[host.IOMMU] / "dmar0").mkdir(parents=True)
    _write(root, host.CHECK_PATHS[host.IOMMU_KARGS], "BOOT_IMAGE=/vmlinuz rw amd_iommu=on intel_iommu=on quiet\n")
    return root


def test_a_qualifying_desktop_is_eligible(tmp_path: Path) -> None:
    status = host.probe_host(_eligible_desktop(tmp_path))
    assert status.eligible and status.failed == () and status.unknown == ()
    assert not status.is_steamos


def test_a_steam_deck_fails_everything_but_tpm(tmp_path: Path) -> None:
    """The dev Deck's measured state (2026-12-05)."""
    _write(tmp_path, host.CHECK_PATHS[host.STEAMOS], "ID=steamos\nVARIANT_ID=steamdeck\n")
    _write(tmp_path, host.CHECK_PATHS[host.SECURE_BOOT], b"\x06\x00\x00\x00\x00")
    _write(tmp_path, host.CHECK_PATHS[host.LOCKDOWN], "[none] integrity confidentiality\n")
    _write(tmp_path, host.CHECK_PATHS[host.TPM2], "2\n")
    (tmp_path / host.CHECK_PATHS[host.IOMMU]).mkdir(parents=True)
    _write(tmp_path, host.CHECK_PATHS[host.IOMMU_KARGS], "BOOT_IMAGE=/boot/vmlinuz-linux rw quiet\n")
    status = host.probe_host(tmp_path)
    assert status.failed == (
        host.STEAMOS, host.SECURE_BOOT, host.LOCKDOWN, host.IOMMU, host.IOMMU_KARGS,
    )
    assert status.is_steamos and not status.eligible
    assert status.to_dict()["steamos"] is True


@pytest.mark.parametrize("check", [host.SECURE_BOOT, host.LOCKDOWN, host.TPM2, host.IOMMU])
def test_each_failed_check_makes_the_host_ineligible(tmp_path: Path, check: str) -> None:
    root = _eligible_desktop(tmp_path)
    if check == host.SECURE_BOOT:
        _write(root, host.CHECK_PATHS[check], b"\x06\x00\x00\x00\x00")
    elif check == host.LOCKDOWN:
        _write(root, host.CHECK_PATHS[check], "[none] integrity\n")
    elif check == host.TPM2:
        _write(root, host.CHECK_PATHS[check], "1\n")
    else:
        (root / host.CHECK_PATHS[check] / "dmar0").rmdir()
    status = host.probe_host(root)
    assert status.failed == (check,)
    assert str(root / host.CHECK_PATHS[check]) in status.describe_failures(root)


def test_missing_devices_count_as_failed(tmp_path: Path) -> None:
    """No TPM, no IOMMU class, a legacy BIOS boot: clear "no" answers."""
    _write(tmp_path, host.CHECK_PATHS[host.STEAMOS], "ID=cachyos\n")
    _write(tmp_path, host.CHECK_PATHS[host.LOCKDOWN], "[integrity]\n")
    _write(tmp_path, host.CHECK_PATHS[host.IOMMU_KARGS], "intel_iommu=on amd_iommu=on\n")
    status = host.probe_host(tmp_path)
    assert status.failed == (host.SECURE_BOOT, host.TPM2, host.IOMMU)
    assert status.unknown == ()


def test_unreadable_files_are_unknown_not_failed(tmp_path: Path) -> None:
    root = _eligible_desktop(tmp_path)
    (root / host.CHECK_PATHS[host.LOCKDOWN]).unlink()
    (root / host.CHECK_PATHS[host.STEAMOS]).unlink()
    (root / host.CHECK_PATHS[host.SECURE_BOOT]).unlink()
    (root / host.CHECK_PATHS[host.IOMMU_KARGS]).unlink()
    status = host.probe_host(root)
    assert status.eligible
    assert set(status.unknown) == {host.STEAMOS, host.SECURE_BOOT, host.LOCKDOWN, host.IOMMU_KARGS}


@pytest.mark.parametrize(("cmdline", "missing"), [
    # An AMD machine with IOMMU working through amd_iommu=on alone: Epic still
    # refuses it until intel_iommu=on is added too, and the reverse.
    ("rw amd_iommu=on quiet", ("intel_iommu=on",)),
    ("rw intel_iommu=on quiet", ("amd_iommu=on",)),
    ("rw quiet", ("intel_iommu=on", "amd_iommu=on")),
    ("rw intel_iommu=on,sm_on amd_iommu=off", ("amd_iommu=on",)),
    ("rw amd_iommu=on intel_iommu=on amd_iommu=off", ("amd_iommu=on",)),
])
def test_both_iommu_kernel_arguments_are_required(
    tmp_path: Path, cmdline: str, missing: tuple[str, ...],
) -> None:
    root = _eligible_desktop(tmp_path)
    _write(root, host.CHECK_PATHS[host.IOMMU_KARGS], cmdline + "\n")
    status = host.probe_host(root)
    assert status.failed == (host.IOMMU_KARGS,)
    assert status.missing_kargs == missing
    assert status.to_dict()["missing_kargs"] == list(missing)
    assert "lacks " + " ".join(missing) in status.describe_failures(root)


def test_only_listed_games_need_the_host_checks() -> None:
    assert needs_eac_v2_host("epic", "Fortnite")
    assert not needs_eac_v2_host("epic", "Salt")
    assert not needs_eac_v2_host("gog", "Fortnite")


# ── runtime ─────────────────────────────────────────────────────────

def test_eac_folder_is_found_beside_or_above_the_exe(tmp_path: Path) -> None:
    exe = tmp_path / "FortniteGame/Binaries/Win64/FortniteLauncher.exe"
    exe.parent.mkdir(parents=True)
    assert not game_uses_eac(exe)
    (exe.parent / "EasyAntiCheat").mkdir()
    assert game_uses_eac(exe)
    other = tmp_path / "other/Game.exe"
    (tmp_path / "other/EasyAntiCheat").mkdir(parents=True)
    assert game_uses_eac(other)


def test_installed_runtime_needs_both_libraries(tmp_path: Path) -> None:
    lib64 = tmp_path / "lib" / EAC_RUNTIME_DIR / "v2" / "lib64"
    lib64.mkdir(parents=True)
    (lib64 / "easyanticheat_x64.dll").touch()
    assert installed_eac_runtime([tmp_path / "lib"]) is None
    (lib64 / "easyanticheat_x64.so").touch()
    assert installed_eac_runtime([tmp_path / "lib"]) == lib64.parent.parent


def test_a_user_set_runtime_wins() -> None:
    env = {EAC_ENV: "/mine"}
    assert apply_eac_runtime(env, Path("/steam/eac"))
    assert env[EAC_ENV] == "/mine"
    env = {}
    assert apply_eac_runtime(env, Path("/steam/eac")) and env[EAC_ENV] == "/steam/eac"
    env = {}
    assert not apply_eac_runtime(env, None) and EAC_ENV not in env
