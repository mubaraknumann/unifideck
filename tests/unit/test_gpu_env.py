"""Driver-specific game env (#550): opt-in per game, NVIDIA's own driver only."""
from __future__ import annotations

from pathlib import Path

from unifideck.launcher.proton.fixes.gpu_env import (
    NVIDIA_GAME_ENV,
    apply_gpu_env,
    nvidia_proprietary_driver,
)

GAME = next(iter(NVIDIA_GAME_ENV))


def test_a_listed_game_gets_its_env_on_nvidia() -> None:
    env: dict[str, str] = {}
    added = apply_gpu_env(GAME, env, nvidia=True)
    assert added == NVIDIA_GAME_ENV[GAME] and env == NVIDIA_GAME_ENV[GAME]


def test_nothing_on_another_driver() -> None:
    env: dict[str, str] = {}
    assert apply_gpu_env(GAME, env, nvidia=False) == {} and env == {}


def test_nothing_for_an_unlisted_game() -> None:
    env: dict[str, str] = {}
    assert apply_gpu_env("epic:Salt", env, nvidia=True) == {} and env == {}


def test_a_user_value_wins() -> None:
    name = next(iter(NVIDIA_GAME_ENV[GAME]))
    env = {name: "mine"}
    apply_gpu_env(GAME, env, nvidia=True)
    assert env[name] == "mine"


def test_the_proprietary_driver_is_read_from_its_proc_file(tmp_path: Path) -> None:
    version = tmp_path / "version"
    assert not nvidia_proprietary_driver(version)
    version.write_text("NVRM version: NVIDIA UNIX x86_64 Kernel Module\n")
    assert nvidia_proprietary_driver(version)
