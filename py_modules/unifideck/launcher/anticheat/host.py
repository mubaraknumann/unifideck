"""Whether this machine can run an Easy Anti-Cheat Linux v2 game.

Epic's EAC Linux v2 (December 2026, Fortnite first) runs a game under Proton
only on a host it can attest:

* Secure Boot on, with the distro's keys;
* kernel lockdown on (``integrity`` or ``confidentiality``);
* TPM 2.0;
* IOMMU on (Intel VT-d or AMD-Vi);
* ``intel_iommu=on`` on the kernel command line, on every CPU;
* ``amd_iommu=on`` as well on an AMD CPU: a Bazzite tester on AMD was refused
  with either one alone (2026-12-07). CachyOS's own EAC boot entry sets only
  ``intel_iommu=on``, so an AMD PC there can get a warning it does not need;
* not SteamOS. Epic excludes Steam Deck, SteamOS and Steam Machine for now.

Every check reads one file or folder under ``/sys``, ``/proc`` or ``/etc``. A file that
cannot be read is **unknown**, not failed: it is reported, but it never makes
the host ineligible on its own. Whether the Secure Boot keys are the distro's
or self-signed cannot be read from here; Epic's service checks that itself.

The answer cannot change without a reboot, so :func:`host_status` reads it
once per process.
"""
from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path

#: Check names, in the order the notice lists them.
STEAMOS = "steamos"
SECURE_BOOT = "secure_boot"
LOCKDOWN = "lockdown"
TPM2 = "tpm2"
IOMMU = "iommu"
IOMMU_KARGS = "iommu_kargs"

#: ``check -> path it reads``, relative to the filesystem root. Logged with
#: every failed check so a report says where we looked (CLAUDE.md rule 8).
CHECK_PATHS: dict[str, str] = {
    STEAMOS: "etc/os-release",
    SECURE_BOOT: "sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c",
    LOCKDOWN: "sys/kernel/security/lockdown",
    TPM2: "sys/class/tpm/tpm0/tpm_version_major",
    IOMMU: "sys/class/iommu",
    IOMMU_KARGS: "proc/cmdline",
}

#: Kernel arguments Epic's check requires, in the order the notice lists them.
REQUIRED_KARGS = ("intel_iommu=on",)
#: The same for an AMD CPU.
REQUIRED_KARGS_AMD = ("intel_iommu=on", "amd_iommu=on")

_CPUINFO = "proc/cpuinfo"

_LOCKDOWN_ON = ("[integrity]", "[confidentiality]")


@dataclass(frozen=True)
class AntiCheatHostStatus:
    """What the host checks found.

    ``failed`` and ``unknown`` hold check names (:data:`CHECK_PATHS` keys).
    ``eligible`` is True when nothing failed; an unknown check does not count.
    """

    failed: tuple[str, ...]
    unknown: tuple[str, ...]
    #: Which of :func:`required_kargs` the kernel command line lacks.
    missing_kargs: tuple[str, ...] = ()

    @property
    def eligible(self) -> bool:
        """Whether no check failed."""
        return not self.failed

    @property
    def is_steamos(self) -> bool:
        """Whether this is SteamOS, which Epic excludes outright."""
        return STEAMOS in self.failed

    def to_dict(self) -> dict[str, object]:
        """The RPC shape."""
        return {
            "eligible": self.eligible,
            "steamos": self.is_steamos,
            "failed": list(self.failed),
            "unknown": list(self.unknown),
            "missing_kargs": list(self.missing_kargs),
        }

    def describe_failures(self, root: Path = Path("/")) -> str:
        """``check (path), ...`` for the log; the kargs check names what is missing."""
        parts = []
        for name in self.failed:
            detail = str(root / CHECK_PATHS[name])
            if name == IOMMU_KARGS and self.missing_kargs:
                detail += " lacks " + " ".join(self.missing_kargs)
            parts.append(f"{name} ({detail})")
        return ", ".join(parts)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return None


def _steamos(root: Path) -> bool | None:
    """True when the OS is NOT SteamOS (the check passes)."""
    text = _read_text(root / CHECK_PATHS[STEAMOS])
    if text is None:
        return None
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "ID":
            return value.strip().strip("\"'").lower() != "steamos"
    return True


def _secure_boot(root: Path) -> bool | None:
    """The efivar is 4 attribute bytes then one value byte: 1 means on."""
    try:
        data = (root / CHECK_PATHS[SECURE_BOOT]).read_bytes()
    except FileNotFoundError:
        # No EFI variables folder at all: a legacy-BIOS boot has no Secure Boot.
        if not (root / "sys/firmware/efi").exists():
            return False
        return None
    except OSError:
        return None
    if not data:
        return None
    return data[-1] == 1


def _lockdown(root: Path) -> bool | None:
    text = _read_text(root / CHECK_PATHS[LOCKDOWN])
    if text is None:
        return None
    return any(mode in text for mode in _LOCKDOWN_ON)


def _tpm2(root: Path) -> bool | None:
    path = root / CHECK_PATHS[TPM2]
    text = _read_text(path)
    if text is None:
        # No TPM device registered at all is a clear "no".
        return None if path.parent.exists() else False
    return text.strip() == "2"


def _iommu(root: Path) -> bool | None:
    try:
        return any((root / CHECK_PATHS[IOMMU]).iterdir())
    except FileNotFoundError:
        return False
    except OSError:
        return None


def required_kargs(root: Path) -> tuple[str, ...]:
    """The kernel arguments this CPU needs; an unreadable CPU counts as not AMD."""
    is_amd = "AuthenticAMD" in (_read_text(root / _CPUINFO) or "")
    return REQUIRED_KARGS_AMD if is_amd else REQUIRED_KARGS


def missing_kargs(root: Path) -> tuple[str, ...] | None:
    """The :func:`required_kargs` absent from the kernel command line, or None if unreadable."""
    text = _read_text(root / CHECK_PATHS[IOMMU_KARGS])
    if text is None:
        return None
    # The last value of a repeated argument wins, as in the kernel; a
    # comma list ("on,sm_on") counts when it starts with "on".
    values: dict[str, str] = {}
    for token in text.split():
        name, sep, value = token.partition("=")
        if sep:
            values[name] = value
    return tuple(
        arg for arg in required_kargs(root)
        if values.get(arg.split("=")[0], "").split(",")[0] != "on"
    )


_CHECKS = (
    (STEAMOS, _steamos),
    (SECURE_BOOT, _secure_boot),
    (LOCKDOWN, _lockdown),
    (TPM2, _tpm2),
    (IOMMU, _iommu),
)


def probe_host(root: Path = Path("/")) -> AntiCheatHostStatus:
    """Run every check against ``root`` (a fake tree in tests)."""
    failed: list[str] = []
    unknown: list[str] = []
    for name, check in _CHECKS:
        result = check(root)
        if result is None:
            unknown.append(name)
        elif not result:
            failed.append(name)
    missing = missing_kargs(root)
    if missing is None:
        unknown.append(IOMMU_KARGS)
    elif missing:
        failed.append(IOMMU_KARGS)
    return AntiCheatHostStatus(
        failed=tuple(failed), unknown=tuple(unknown), missing_kargs=missing or (),
    )


@functools.lru_cache(maxsize=1)
def host_status() -> AntiCheatHostStatus:
    """:func:`probe_host` on the real root, read once per process."""
    return probe_host()
