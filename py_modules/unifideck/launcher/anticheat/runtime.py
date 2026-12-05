"""Steam's Proton EasyAntiCheat Runtime, and pointing a game's Proton at it.

A game that ships Easy Anti-Cheat loads ``easyanticheat_x64.dll``. Under
Proton, that DLL works only when ``PROTON_EAC_RUNTIME`` names Steam's
"Proton EasyAntiCheat Runtime" (app 1826330): the runtime's Linux library
does the anti-cheat work. Steam sets the variable for a Steam game; a
non-Steam launch through umu has to set it itself.

The runtime is used when installed and never downloaded here. A refusal
toast opens Steam's install dialog for it (``steam://install/1826330``).

Stdlib only, Python 3.10 safe.
"""
from __future__ import annotations

from collections.abc import Iterable, MutableMapping
from pathlib import Path

EAC_RUNTIME_DIR = "steamapps/common/Proton EasyAntiCheat Runtime"
_EAC_FILES = ("easyanticheat_x64.dll", "easyanticheat_x64.so")

#: Steam app id of the runtime, for ``steam://install/<id>``.
EAC_RUNTIME_APPID = 1826330

#: The variable Proton reads.
EAC_ENV = "PROTON_EAC_RUNTIME"

#: How many folders above the game's exe to look for ``EasyAntiCheat/``.
#: Most games keep it beside the exe; Unreal titles keep it beside the
#: ``Binaries/Win64`` exe, a few levels under the install root.
_EAC_SEARCH_DEPTH = 4


def installed_eac_runtime(libraries: Iterable[Path]) -> Path | None:
    """Steam's Proton EasyAntiCheat Runtime in any library, or None.

    ``libraries`` are the Steam library roots
    (``utils.vdf_compat.steam_library_dirs``, resolved by the caller).
    """
    for library in sorted(set(libraries)):
        root = library / EAC_RUNTIME_DIR
        if all((root / "v2" / "lib64" / name).is_file() for name in _EAC_FILES):
            return root
    return None


def game_uses_eac(exe_path: Path) -> bool:
    """Whether an ``EasyAntiCheat`` folder sits beside the exe or above it."""
    folder = exe_path.parent
    for _ in range(_EAC_SEARCH_DEPTH):
        if (folder / "EasyAntiCheat").is_dir():
            return True
        if folder.parent == folder:
            break
        folder = folder.parent
    return False


def apply_eac_runtime(env: MutableMapping[str, str], runtime: Path | None) -> bool:
    """Set :data:`EAC_ENV` to ``runtime`` unless the user already set it.

    Returns whether the env now names a runtime (the user's or ours).
    """
    if env.get(EAC_ENV):
        return True
    if runtime is None:
        return False
    env[EAC_ENV] = str(runtime)
    return True
