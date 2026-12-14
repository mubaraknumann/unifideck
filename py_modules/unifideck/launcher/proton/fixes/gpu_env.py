"""Environment a game needs only on one GPU driver.

Opt-in per game and per driver: a variable here changes how vkd3d-proton or
DXVK runs, so it goes only to the games that were seen to need it, on the
driver they needed it on. A value the user already set wins.

* ``VKD3D_CONFIG=no_descriptor_heap`` on NVIDIA's own driver: a D3D12 game
  whose high-end lighting path hung or crashed, with the kernel logging
  ``Xid 13 SKEDCHECK23_CONSTANT_BUFFER_SIZE``. vkd3d-proton's descriptor
  heap path trips it; the store's own launcher sets this variable for the
  game too (#550).

Stdlib only, Python 3.10 safe.
"""
from __future__ import annotations

from collections.abc import MutableMapping
from pathlib import Path

#: ``store:game_id -> env`` applied on NVIDIA's own (proprietary) driver.
NVIDIA_GAME_ENV: dict[str, dict[str, str]] = {
    "epic:Fortnite": {"VKD3D_CONFIG": "no_descriptor_heap"},
}

#: Present only while NVIDIA's own kernel driver is loaded (not nouveau/nova).
_NVIDIA_VERSION_FILE = Path("/proc/driver/nvidia/version")


def nvidia_proprietary_driver(version_file: Path = _NVIDIA_VERSION_FILE) -> bool:
    """Whether NVIDIA's own kernel driver is loaded."""
    return version_file.is_file()


def apply_gpu_env(
    game_key: str, env: MutableMapping[str, str], *, nvidia: bool | None = None,
) -> dict[str, str]:
    """Add ``game_key``'s driver-specific env to ``env``; returns what was added.

    ``nvidia`` None reads the host. A variable already in ``env`` (the
    user's launch option) is left alone.
    """
    wanted = NVIDIA_GAME_ENV.get(game_key)
    if not wanted:
        return {}
    if nvidia is None:
        nvidia = nvidia_proprietary_driver()
    if not nvidia:
        return {}
    added = {name: value for name, value in wanted.items() if not env.get(name)}
    env.update(added)
    return added
