"""Easy Anti-Cheat at launch: the Fortnite gate and the Epic EAC env.

* A game in ``EAC_V2_GAMES`` on an ineligible host toasts why and never
  reaches the Proton path. Every other game passes straight through.
* An Epic game that ships Easy Anti-Cheat gets ``PROTON_EAC_RUNTIME``; a
  missing runtime still launches, with a toast (CLAUDE.md rule 8).
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from unifideck.core.types import Result
from unifideck.core.types.events import Events
from unifideck.launcher.anticheat import host
from unifideck.launcher.anticheat.runtime import EAC_ENV, EAC_RUNTIME_DIR
from unifideck.launcher.types.context import LaunchContext, RuntimeState
from unifideck.services.launcher.service import LauncherService


class _Bus:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def emit(self, event: Any, **kwargs: Any) -> None:
        self.events.append((str(getattr(event, "value", event)), kwargs))

    def stages(self) -> list[dict[str, Any]]:
        return [kw for ev, kw in self.events if ev == Events.LAUNCHER_STAGE.value]


def _svc() -> LauncherService:
    return LauncherService(bus=_Bus(), shortcut_svc=None, proton_svc=None,  # type: ignore[arg-type]
                           cloud_svc=None, edge_browser=SimpleNamespace())  # type: ignore[arg-type]


def _ctx(game_id: str = "Fortnite", **kw: Any) -> LaunchContext:
    return LaunchContext(store="epic", game_id=game_id, exe_path=Path("/g/Game.exe"),
                         work_dir=Path("/g"), plugin_dir=Path("/p"), **kw)


def _runtime_lib(tmp_path: Path) -> Path:
    lib64 = tmp_path / EAC_RUNTIME_DIR / "v2" / "lib64"
    lib64.mkdir(parents=True)
    for name in ("easyanticheat_x64.dll", "easyanticheat_x64.so"):
        (lib64 / name).touch()
    return tmp_path


def _host(monkeypatch: pytest.MonkeyPatch, *failed: str) -> None:
    status = host.AntiCheatHostStatus(failed=tuple(failed), unknown=())
    monkeypatch.setattr(host, "host_status", lambda: status)


def _libraries(monkeypatch: pytest.MonkeyPatch, *libs: Path) -> None:
    from unifideck.utils import vdf_compat

    monkeypatch.setattr(vdf_compat, "steam_library_dirs", lambda: list(libs))


async def _dispatch(monkeypatch: pytest.MonkeyPatch, ctx: LaunchContext) -> tuple[Result, list[str], _Bus]:
    svc = _svc()
    reached: list[str] = []

    async def windows(*_a: Any) -> Result:
        reached.append("windows")
        return Result(success=True)

    monkeypatch.setattr(svc, "_launch_windows", windows)
    result = await svc._dispatch_launch_kind(ctx, RuntimeState())
    bus = svc._bus
    assert isinstance(bus, _Bus)
    return result, reached, bus


@pytest.mark.asyncio
async def test_steamos_refuses_fortnite_with_its_own_toast(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _host(monkeypatch, host.STEAMOS, host.SECURE_BOOT)
    _libraries(monkeypatch, _runtime_lib(tmp_path))
    result, reached, bus = await _dispatch(monkeypatch, _ctx())
    assert reached == []
    assert result.success is False and result.error_code == "anticheat_steamos"
    (stage,) = bus.stages()
    assert stage["i18n_key"] == "toasts.launcher.antiCheatSteamOs"
    assert stage["action"]["args"][0].startswith("steam://openurl/https://www.easy.ac/")


@pytest.mark.asyncio
async def test_an_unqualified_desktop_refuses_with_the_host_toast(monkeypatch: pytest.MonkeyPatch) -> None:
    _host(monkeypatch, host.IOMMU)
    result, reached, bus = await _dispatch(monkeypatch, _ctx())
    assert reached == [] and result.error_code == "anticheat_host_unsupported"
    assert [s["i18n_key"] for s in bus.stages()] == ["toasts.launcher.antiCheatHostUnsupported"]


@pytest.mark.asyncio
async def test_a_missing_runtime_refuses_on_an_eligible_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _host(monkeypatch)
    _libraries(monkeypatch)
    result, reached, bus = await _dispatch(monkeypatch, _ctx())
    assert reached == [] and result.error_code == "eac_runtime_missing"
    (stage,) = bus.stages()
    assert stage["action"]["args"] == ["steam://install/1826330"]


@pytest.mark.asyncio
async def test_a_user_runtime_override_lets_it_through(monkeypatch: pytest.MonkeyPatch) -> None:
    _host(monkeypatch)
    _libraries(monkeypatch)
    _, reached, bus = await _dispatch(monkeypatch, _ctx(env_overrides={EAC_ENV: "/mine"}))
    assert reached == ["windows"] and bus.stages() == []


@pytest.mark.asyncio
async def test_an_eligible_host_with_the_runtime_launches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _host(monkeypatch)
    _libraries(monkeypatch, _runtime_lib(tmp_path))
    _, reached, bus = await _dispatch(monkeypatch, _ctx())
    assert reached == ["windows"] and bus.stages() == []


@pytest.mark.asyncio
async def test_other_games_never_run_the_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom() -> Any:
        raise AssertionError("host checks must not run for an unlisted game")

    monkeypatch.setattr(host, "host_status", boom)
    _, reached, _ = await _dispatch(monkeypatch, _ctx("Salt"))
    assert reached == ["windows"]


# ── Epic env ────────────────────────────────────────────────────────

def _plan(exe: Path) -> Any:
    return SimpleNamespace(context=SimpleNamespace(exe_path=exe, game_key="epic:Test"))


@pytest.fixture
def toasts(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    from unifideck.launcher import frontend_bridge

    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(frontend_bridge, "launcher_toast",
                        lambda key, **kw: sent.append({"key": key, **kw}))
    return sent


def _eac_game(tmp_path: Path) -> Path:
    exe = tmp_path / "game/Binaries/Win64/Game.exe"
    (exe.parent / "EasyAntiCheat").mkdir(parents=True)
    return exe


def test_epic_eac_game_gets_the_runtime(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, toasts: list[dict[str, Any]],
) -> None:
    from unifideck.launcher.proton.compat.epic import apply_eac_runtime_env

    lib = _runtime_lib(tmp_path / "lib")
    _libraries(monkeypatch, lib)
    env: dict[str, str] = {}
    apply_eac_runtime_env(_plan(_eac_game(tmp_path)), env)
    assert env[EAC_ENV] == str(lib / EAC_RUNTIME_DIR)
    assert toasts == []


def test_epic_eac_game_without_runtime_toasts_and_continues(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, toasts: list[dict[str, Any]],
) -> None:
    from unifideck.launcher.proton.compat.epic import apply_eac_runtime_env

    _libraries(monkeypatch)
    env: dict[str, str] = {}
    apply_eac_runtime_env(_plan(_eac_game(tmp_path)), env)
    assert EAC_ENV not in env
    assert [t["key"] for t in toasts] == ["toasts.launcher.eacRuntimeMissing"]
    assert toasts[0]["i18n_title_key"] == "toasts.header.gameLaunch"


def test_epic_game_without_eac_is_untouched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, toasts: list[dict[str, Any]],
) -> None:
    from unifideck.launcher.proton.compat.epic import apply_eac_runtime_env

    def boom() -> Any:
        raise AssertionError("no library lookup for a game without EAC")

    from unifideck.utils import vdf_compat

    monkeypatch.setattr(vdf_compat, "steam_library_dirs", boom)
    exe = tmp_path / "Game.exe"
    env: dict[str, str] = {}
    apply_eac_runtime_env(_plan(exe), env)
    assert env == {} and toasts == []
