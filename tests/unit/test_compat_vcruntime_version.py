"""The VC++ runtime registry fix must never lower the runtime version.

Unreal Engine bootstrap stubs read ``...\\14.0\\VC\\Runtimes\\x64`` and refuse
to start below a floor (UE 5.2: 14.34.31938). The bundled ``.reg`` once
stamped 14.29 over the real vcrun2022 14.44 keys, so games with the runtime
fully installed still showed "Microsoft Visual C++ Runtime is required".
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from unifideck.launcher.proton.compat import vcruntime
from unifideck.launcher.proton.compat.vcruntime_version import (
    reg_runtime_version,
)

_REPO_REG = Path(__file__).resolve().parents[2] / "bin" / "vcruntime_fix.reg"
_UE52_FLOOR = (14, 34, 31938)


def _wine_system_reg(minor: int, bld: int, *, installed: int = 1) -> str:
    """Wine ``system.reg`` text with an x64 key and a Wow6432Node decoy."""
    return (
        "WINE REGISTRY Version 2\n\n"
        "[Software\\\\Wow6432Node\\\\Microsoft\\\\VisualStudio\\\\14.0"
        "\\\\VC\\\\Runtimes\\\\x64] 1796840165\n"
        '"Installed"=dword:00000001\n"Major"=dword:0000000e\n'
        '"Minor"=dword:00000063\n"Bld"=dword:0000ffff\n\n'
        "[Software\\\\Microsoft\\\\VisualStudio\\\\14.0\\\\VC\\\\Runtimes\\\\x64]"
        " 1796840190\n#time=1dd88096a2c9b1c\n"
        f'"Bld"=dword:{bld:08x}\n"Installed"=dword:{installed:08x}\n'
        f'"Major"=dword:0000000e\n"Minor"=dword:{minor:08x}\n'
        '"Rbld"=dword:00000000\n\n'
        "[Software\\\\Other] 1\n"
    )


def test_bundled_reg_meets_unreal_floor():
    assert reg_runtime_version(_REPO_REG.read_text(encoding="utf-8")) >= _UE52_FLOOR


def test_parses_wine_system_reg_and_ignores_wow6432node():
    assert reg_runtime_version(_wine_system_reg(0x2C, 0x898B)) == (14, 44, 35211)


def test_not_installed_or_missing_key_is_unknown():
    assert reg_runtime_version(_wine_system_reg(0x2C, 0x898B, installed=0)) is None
    assert reg_runtime_version("WINE REGISTRY Version 2\n") is None


def _plan(tmp_path: Path, system_reg: str | None) -> SimpleNamespace:
    prefix = tmp_path / "prefix"
    prefix.mkdir()
    (prefix / "user.reg").write_text("")
    (prefix / "version").write_text("11.0-100")
    if system_reg is not None:
        (prefix / "system.reg").write_text(system_reg)
    plugin_dir = tmp_path / "plugin"
    (plugin_dir / "bin").mkdir(parents=True)
    (plugin_dir / "bin" / "vcruntime_fix.reg").write_text(
        _REPO_REG.read_text(encoding="utf-8"), encoding="utf-8",
    )
    return SimpleNamespace(
        prefix_path=prefix,
        python_bin=Path("/usr/bin/python3"),
        umu_wrapper=Path("/umu/umu-run"),
        env={"PROTONPATH": "/p"},
        state=SimpleNamespace(proton_tool_id="proton_experimental"),
        context=SimpleNamespace(
            game_id="123", game_key="amazon:123", plugin_dir=plugin_dir,
        ),
    )


@pytest.fixture
def umu_calls(monkeypatch):
    calls: list[list[str]] = []

    async def _fake(argv, **_kw):
        calls.append(list(argv))
        return 0

    monkeypatch.setattr(vcruntime, "run_umu_with_retry", _fake)
    return calls


async def test_newer_prefix_runtime_is_not_downgraded(tmp_path, umu_calls):
    plan = _plan(tmp_path, _wine_system_reg(0x2C, 0x898B))

    await vcruntime.apply_vcruntime_fix(plan)

    assert umu_calls == []
    assert not vcruntime.vcruntime_fix_pending(plan)


@pytest.mark.parametrize(
    "system_reg", [_wine_system_reg(0x1D, 0x7595), "WINE REGISTRY Version 2\n"],
    ids=["older-stamp", "no-key"],
)
async def test_older_or_missing_runtime_is_imported(tmp_path, umu_calls, system_reg):
    plan = _plan(tmp_path, system_reg)

    await vcruntime.apply_vcruntime_fix(plan)

    assert len(umu_calls) == 1 and "regedit" in umu_calls[0]
    assert not vcruntime.vcruntime_fix_pending(plan)


async def test_v3_marker_is_replaced(tmp_path, umu_calls):
    plan = _plan(tmp_path, _wine_system_reg(0x1D, 0x7595))
    (plan.prefix_path / ".unifideck_vcreg_v3.done").write_text("11.0-100")

    assert vcruntime.vcruntime_fix_pending(plan)
    await vcruntime.apply_vcruntime_fix(plan)

    assert not (plan.prefix_path / ".unifideck_vcreg_v3.done").exists()
    assert len(umu_calls) == 1
