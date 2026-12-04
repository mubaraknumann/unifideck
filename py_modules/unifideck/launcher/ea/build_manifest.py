"""What an EA build's own manifest says about launching it.

Every EA build carries ``__Installer/installerdata.xml``. Its ``<runtime>``
lists ``<launcher>`` entries: the exe (``<filePath>``, an EA path template)
and the arguments the EA app starts it with (``<parameters>``). DOSBox games
need those arguments: without them DOSBox opens at an empty ``Z:\\>`` prompt.

Standard library only: the store reads it at install, the launcher (system
Python) at launch.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

#: The build's own manifest; its ``<runtime><launcher>`` entries name the game exe.
BUILD_MANIFEST = "__Installer/installerdata.xml"
_REGISTRY_PREFIX = re.compile(r"^\[[^\]]*\]")
_LAUNCHER = re.compile(r"<launcher\b[^>]*>(.*?)</launcher>", re.DOTALL | re.IGNORECASE)
_ESCAPES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'"}


def exe_relative_path(template: str | None) -> str | None:
    """The game exe relative to its folder, from an EA path template.

    ``[HKEY_LOCAL_MACHINE\\...\\Install Dir]bin_ship\\Game.exe`` → ``bin_ship/Game.exe``.
    """
    if not template or not template.lower().endswith(".exe"):
        return None
    relative = _REGISTRY_PREFIX.sub("", template).replace("\\", "/").strip("/")
    return relative or None


def resolve_case_insensitive(root: Path, relative: str) -> Path | None:
    """``root/relative`` matched one component at a time ignoring case, or None."""
    current = root
    for part in relative.split("/"):
        if not part:
            continue
        exact = current / part
        if exact.exists():
            current = exact
            continue
        try:
            match = next((c for c in current.iterdir() if c.name.lower() == part.lower()), None)
        except OSError:
            return None
        if match is None:
            return None
        current = match
    return current if current.is_file() else None


def _tag(block: str, name: str) -> str:
    match = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, re.DOTALL | re.IGNORECASE)
    if match is None:
        return ""
    return re.sub(r"&\w+;", lambda m: _ESCAPES.get(m.group(0), m.group(0)), match.group(1)).strip()


def _launchers(folder: Path) -> list[str]:
    """The manifest's ``<launcher>`` blocks, in order; none when it cannot be read."""
    manifest = resolve_case_insensitive(folder, BUILD_MANIFEST)
    if manifest is None:
        return []
    try:
        text = manifest.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return _LAUNCHER.findall(text)


def manifest_exe_template(folder: Path) -> str | None:
    """The game exe template the downloaded build's manifest names, or None.

    Some offers carry no path template in EA's catalogue; the build still
    names its launcher. Trial and hidden launchers are skipped.
    """
    for block in _launchers(folder):
        if _tag(block, "trial") == "1" or _tag(block, "hidden") == "1":
            continue
        path = _tag(block, "filePath")
        if exe_relative_path(path):
            return path
    return None


def split_parameters(text: str) -> list[str]:
    """A Windows command line as arguments: quotes group, backslashes stay."""
    try:
        tokens = shlex.split(text, posix=False)
    except ValueError:
        tokens = text.split()
    return [t[1:-1] if len(t) >= 2 and t[0] == t[-1] == '"' else t for t in tokens]


def launcher_parameters(folder: Path, exe: Path) -> list[str]:
    """The arguments the manifest gives ``exe``, or none.

    The first non-trial ``<launcher>`` whose ``<filePath>`` is ``exe`` wins.
    """
    for block in _launchers(folder):
        if _tag(block, "trial") == "1":
            continue
        relative = exe_relative_path(_tag(block, "filePath"))
        found = resolve_case_insensitive(folder, relative) if relative else None
        if found is not None and _same_file(found, exe):
            return split_parameters(_tag(block, "parameters"))
    return []


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False
