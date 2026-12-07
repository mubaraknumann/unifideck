"""EA launches: the build's own launch arguments, a lost fingerprint, the exe a row lacks.

* DOSBox games need the ``<parameters>`` their build manifest gives the exe;
  without them DOSBox waits at an empty prompt.
* A reinstall used to recreate the prefix with a new install date, so Maxima
  refused the game's changed fingerprint forever (``FINGERPRINT_CHANGED``).
* A games.map row without an exe was filled by a folder guess, which picked
  ``__Installer/Cleanup.exe``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from unifideck.core.exe_finder import exe_finder
from unifideck.launcher import dispatcher
from unifideck.launcher.ea import maxima
from unifideck.launcher.ea.build_manifest import launcher_parameters, split_parameters
from unifideck.launcher.ea.fingerprint import (
    confirm_install_date,
    dates_path,
    drive_c,
    forget_fingerprint,
    pin_install_date,
)
from unifideck.launcher.ea.records import InstallRecord, delete_record, read_record, write_record
from unifideck.launcher.ea.sidecar import SidecarError
from unifideck.launcher.proton.handlers import ea as handler
from unifideck.launcher.types.errors import LicenceRefusedError

_GAME_ID = "Origin.OFR.50.BEPNAKD"

_MANIFEST = """<DiPManifest version="4.0">
  <runtime>
    <launcher uid="1-0">
      <filePath>[HKEY_LOCAL_MACHINE\\SOFTWARE\\Origin\\UW2\\Install Dir]DATA\\DOSBOX\\DOSBox.exe</filePath>
      <parameters>-conf "..\\dosbox UW2.conf" -noconsole -c &quot;exit&quot;</parameters>
      <trial>1</trial>
    </launcher>
    <launcher uid="1-1">
      <filePath>[HKEY_LOCAL_MACHINE\\SOFTWARE\\Origin\\UW2\\Install Dir]DATA\\DOSBOX\\DOSBox.exe</filePath>
      <parameters>-conf "..\\dosbox UW2.conf" -noconsole</parameters>
      <trial>0</trial>
    </launcher>
    <launcher uid="1-2">
      <filePath>[HKEY_LOCAL_MACHINE\\SOFTWARE\\Origin\\UW2\\Install Dir]Setup.exe</filePath>
      <parameters />
      <trial>0</trial>
    </launcher>
  </runtime>
</DiPManifest>
"""


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


def _game(home: Path) -> Path:
    folder = home / "Games" / "EA" / "uw2"
    (folder / "__Installer").mkdir(parents=True, exist_ok=True)
    (folder / "__Installer" / "installerdata.xml").write_text(_MANIFEST)
    (folder / "data" / "dosbox").mkdir(parents=True, exist_ok=True)
    exe = folder / "data" / "dosbox" / "DOSBox.exe"
    exe.write_text("")
    (folder / "Setup.exe").write_text("")
    write_record(InstallRecord(
        game_id=_GAME_ID, offer_id=_GAME_ID, content_id="1207518", install_path=str(folder),
        exe=str(exe), build_id="/b.zip", version="4",
    ))
    return exe


# -- launch arguments ---------------------------------------------------------


def test_the_exe_gets_its_manifest_parameters(home: Path) -> None:
    exe = _game(home)
    folder = exe.parents[2]
    # The trial launcher is skipped; quotes group words; backslashes stay.
    assert launcher_parameters(folder, exe) == ["-conf", "..\\dosbox UW2.conf", "-noconsole"]
    # An empty <parameters /> and an exe the manifest does not name give nothing.
    assert launcher_parameters(folder, folder / "Setup.exe") == []
    assert launcher_parameters(folder, folder / "Other.exe") == []
    assert launcher_parameters(home / "nowhere", exe) == []


def test_an_unbalanced_quote_still_splits() -> None:
    assert split_parameters('-conf "a b') == ["-conf", '"a', "b"]


def _plan(exe: Path, home: Path) -> MagicMock:
    plan = MagicMock()
    plan.context.game_id = _GAME_ID
    plan.context.plugin_dir = None
    plan.context.exe_path = exe
    plan.state.prefix_path = home / "pfx"
    plan.state.proton_path = home / "GE" / "proton"
    plan.state.umu_wrapper = home / "umu-run"
    plan.state.game_args = ["-user"]
    plan.env = {}
    return plan


def _patch_launch(monkeypatch: pytest.MonkeyPatch, home: Path, start: Any, seen: dict[str, Any]) -> None:
    async def fake_umu(argv: list[str], **kw: Any) -> int:
        seen["argv"] = argv
        return 0

    monkeypatch.setattr(handler.maxima, "find_cli", lambda *_: home / "maxima-cli")
    monkeypatch.setattr(handler, "prepare_prefix", AsyncMock(return_value=True))
    monkeypatch.setattr(handler, "start_sidecar", start)
    monkeypatch.setattr(handler, "run_umu_with_retry", fake_umu)


def _running() -> MagicMock:
    return MagicMock(env={}, stop=AsyncMock(), origin_standin=None, licence_refusal=AsyncMock(return_value=None))


async def test_the_game_starts_with_the_manifest_arguments_then_the_users(
    home: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    exe = _game(home)
    seen: dict[str, Any] = {}
    _patch_launch(monkeypatch, home, AsyncMock(return_value=_running()), seen)
    assert await handler.ea_launch(_plan(exe, home)) == 0
    assert seen["argv"][2:] == [str(exe), "-conf", "..\\dosbox UW2.conf", "-noconsole", "-user"]


# -- install date and fingerprint ---------------------------------------------


def _prefix(home: Path, name: str = "pfx") -> Path:
    prefix = home / name
    (prefix / "pfx" / "drive_c").mkdir(parents=True)
    return prefix


def test_a_confirmed_date_outlives_the_uninstall_and_comes_back_in_a_new_prefix(home: Path) -> None:
    _game(home)
    first = _prefix(home)
    os.utime(drive_c(first), ns=(1, 1_794_835_392_000_000_000))
    pin_install_date(_GAME_ID, first)
    confirm_install_date(_GAME_ID, first)
    assert json.loads(dates_path().read_text()) == {"1207518": "1794835392000000000"}

    delete_record(_GAME_ID)  # uninstall
    _game(home)  # reinstall: a fresh record ...
    second = _prefix(home, "pfx2")  # ... and a fresh prefix
    os.utime(drive_c(second), ns=(1, 1_799_000_000_000_000_000))
    pin_install_date(_GAME_ID, second)
    assert drive_c(second).stat().st_mtime_ns == 1_794_835_392_000_000_000


def test_a_confirmed_date_wins_over_the_records_and_is_never_moved(home: Path) -> None:
    _game(home)
    prefix = _prefix(home)
    dates_path().write_text(json.dumps({"1207518": "1794835392000000000"}))
    os.utime(drive_c(prefix), ns=(1, 1_799_000_000_000_000_000))
    pin_install_date(_GAME_ID, prefix)
    record = read_record(_GAME_ID)
    assert record is not None and record.drive_c_mtime_ns == "1799000000000000000"
    assert drive_c(prefix).stat().st_mtime_ns == 1_794_835_392_000_000_000
    os.utime(drive_c(prefix), ns=(1, 1_800_000_000_000_000_000))
    confirm_install_date(_GAME_ID, prefix)
    assert json.loads(dates_path().read_text()) == {"1207518": "1794835392000000000"}


def test_forgetting_drops_only_that_games_pin(home: Path) -> None:
    _game(home)
    record = read_record(_GAME_ID)
    assert record is not None
    pins = maxima.data_dir() / "fingerprints.json"
    assert forget_fingerprint(record, maxima.data_dir()) is False
    pins.parent.mkdir(parents=True)
    pins.write_text(json.dumps({"1207518": "33b4", "71592": "aaa"}))
    assert forget_fingerprint(record, maxima.data_dir()) is True
    assert json.loads(pins.read_text()) == {"71592": "aaa"}


def _refused() -> SidecarError:
    return SidecarError(1, "ERROR - license request refused: FINGERPRINT_CHANGED (content 1207518: first a, now b)")


async def test_a_lost_first_fingerprint_is_reset_once_and_the_date_kept(
    home: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    exe = _game(home)
    _prefix(home)
    pins = maxima.data_dir() / "fingerprints.json"
    pins.parent.mkdir(parents=True)
    pins.write_text(json.dumps({"1207518": "a"}))
    start = AsyncMock(side_effect=[_refused(), _running()])
    _patch_launch(monkeypatch, home, start, {})

    assert await handler.ea_launch(_plan(exe, home)) == 0
    assert start.await_count == 2
    assert json.loads(pins.read_text()) == {}
    assert "1207518" in json.loads(dates_path().read_text())


async def test_a_changed_fingerprint_with_a_kept_date_is_refused_not_reset(
    home: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    exe = _game(home)
    _prefix(home)
    dates_path().write_text(json.dumps({"1207518": "1794835392000000000"}))
    pins = maxima.data_dir() / "fingerprints.json"
    pins.parent.mkdir(parents=True)
    pins.write_text(json.dumps({"1207518": "a"}))
    start = AsyncMock(side_effect=[_refused(), _running()])
    _patch_launch(monkeypatch, home, start, {})

    with pytest.raises(LicenceRefusedError) as err:
        await handler.ea_launch(_plan(exe, home))
    assert err.value.refusal == "FINGERPRINT_CHANGED"
    assert start.await_count == 1
    assert json.loads(pins.read_text()) == {"1207518": "a"}


# -- the exe a games.map row lacks --------------------------------------------


def test_installer_folders_are_never_guessed(tmp_path: Path) -> None:
    (tmp_path / "__Installer").mkdir()
    (tmp_path / "__Installer" / "Cleanup.exe").write_bytes(b"x" * 4_000_000)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "Game.exe").write_bytes(b"x" * 1000)
    assert exe_finder.find(str(tmp_path)) == str(tmp_path / "data" / "Game.exe")


async def test_an_ea_row_without_an_exe_uses_the_install_record(home: Path) -> None:
    exe = _game(home)
    entry = MagicMock(exe="", work_dir=str(exe.parents[2]), app_id=-5)
    svc = MagicMock(get_entry_for_game_key=AsyncMock(return_value=entry))
    resolved, _, has_entry, _ = await dispatcher._resolve_game_exe(svc, "ea", _GAME_ID, f"ea:{_GAME_ID}")
    assert resolved == str(exe) and has_entry
