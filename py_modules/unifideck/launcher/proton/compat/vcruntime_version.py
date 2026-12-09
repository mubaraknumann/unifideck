"""compat/vcruntime_version.py — read the VC++ 14 runtime version from registry text.

Unreal Engine bootstrap stubs read
``HKLM\\SOFTWARE\\Microsoft\\VisualStudio\\14.0\\VC\\Runtimes\\x64`` and refuse
to start below a minimum ``Major.Minor.Bld`` (UE 5.2 needs 14.34.31938). The
real vcredist installer writes that key. :mod:`compat.vcruntime` imports a
bundled ``.reg`` for prefixes where it did not, and must never import a LOWER
version over a real install: that turns a working runtime into the
"Microsoft Visual C++ Runtime is required" dialog.

Parses both the bundled ``.reg`` (``[HKEY_LOCAL_MACHINE\\SOFTWARE\\...]``) and
Wine's ``system.reg`` (``[Software\\\\Microsoft\\\\...] <timestamp>``, keys
relative to HKLM, backslashes doubled). The ``Wow6432Node`` copy is ignored.
"""
from __future__ import annotations

import re

VcVersion = tuple[int, int, int]

_HEADER_RE = re.compile(r"^\[([^\]]*)\]", re.MULTILINE)
_DWORD_RE = re.compile(r'^"(\w+)"=dword:([0-9a-fA-F]{1,8})\s*$', re.MULTILINE)
_KEY_SUFFIX = "software\\microsoft\\visualstudio\\14.0\\vc\\runtimes\\x64"


def _is_x64_runtime_key(header: str) -> bool:
    """Whether a section header names the native x64 VC++ 14 runtime key."""
    key = header.replace("\\\\", "\\").lower()
    key = key.removeprefix("hkey_local_machine\\")
    return key == _KEY_SUFFIX


def reg_runtime_version(text: str) -> VcVersion | None:
    """``(Major, Minor, Bld)`` of the x64 runtime key, or ``None``.

    ``None`` when the key is absent, lacks a field, or is not marked
    ``Installed=1``. The caller then treats the runtime as unknown.
    """
    headers = list(_HEADER_RE.finditer(text))
    for i, match in enumerate(headers):
        if not _is_x64_runtime_key(match.group(1)):
            continue
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        values = {
            name.lower(): int(raw, 16)
            for name, raw in _DWORD_RE.findall(text[match.end():end])
        }
        if values.get("installed") != 1:
            return None
        try:
            return values["major"], values["minor"], values["bld"]
        except KeyError:
            return None
    return None


def format_version(version: VcVersion | None) -> str:
    """Dotted version for logs, ``none`` when unknown."""
    return ".".join(map(str, version)) if version else "none"
