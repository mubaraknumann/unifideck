"""Easy Anti-Cheat at launch: the EAC v2 host warning and the Epic EAC env.

* A game in ``EAC_V2_GAMES`` on a host that may not qualify gets a warning
  toast and still launches (#550). Every other game passes straight through.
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
async def test_steamos_warns_and_still_launches(monkeypatch: pytest.MonkeyPatch) -> None:
    _host(monkeypatch, host.STEAMOS, host.SECURE_BOOT)
    result, reached, bus = await _dispatch(monkeypatch, _ctx())
    assert reached == ["windows"] and result.success is True
    (stage,) = bus.stages()
    assert stage["i18n_key"] == "toasts.launcher.antiCheatSteamOs"
    assert stage["severity"] == "warning"
    assert stage["action"]["args"][0].startswith("steam://openurl/https://www.easy.ac/")


@pytest.mark.asyncio
async def test_a_failed_host_check_warns_and_still_launches(monkeypatch: pytest.MonkeyPatch) -> None:
    """#550: a check stricter than Epic's must never block a game that runs."""
    _host(monkeypatch, host.IOMMU_KARGS, host.LOCKDOWN)
    result, reached, bus = await _dispatch(monkeypatch, _ctx())
    assert reached == ["windows"] and result.success is True
    assert [s["i18n_key"] for s in bus.stages()] == ["toasts.launcher.antiCheatHostUnsupported"]


@pytest.mark.asyncio
async def test_an_eligible_host_launches_without_a_toast(monkeypatch: pytest.MonkeyPatch) -> None:
    _host(monkeypatch)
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
