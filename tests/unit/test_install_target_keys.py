"""Stores tell the download queue the game folder and the finished size.

Two optional progress keys, ``install_dir`` and ``install_total_bytes``, let
the download worker sample the game folder for the install bar. Each store
sends them as soon as it knows them and leaves out a value it would have to
guess. EA, Xbox PC, itch.io and GameVault are covered in their own install
test files; this file covers the shared helper, Epic, GOG and Amazon.
"""
from __future__ import annotations

import asyncio
import json
import types
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from unifideck.stores.amazon.amazon_install import AmazonInstaller, _RunOutcome
from unifideck.stores.epic.install import EpicInstaller
from unifideck.stores.epic.install_info import (
    LegendaryInstallInfo,
    parse_install_path,
    parse_install_size,
)
from unifideck.stores.gog.install.helpers import _InstallHelpers
from unifideck.stores.gog.install.install_size import disk_size_for, parse_size_info
from unifideck.stores.gog.install.installer import GOGInstaller, _InstallContext
from unifideck.stores.shared.install_target import announce_install_target, install_target

_MIB = 1024 * 1024


class _Recorder:
    """A progress callback that keeps every dict it is given."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def __call__(self, update: Any) -> None:
        self.sent.append(update)

    def targets(self) -> list[dict[str, Any]]:
        keys = ("install_dir", "install_total_bytes")
        return [{k: v for k, v in u.items() if k in keys} for u in self.sent
                if isinstance(u, dict) and any(k in u for k in keys)]


# ── shared helper ────────────────────────────────────────────────────
def test_install_target_leaves_out_unknown_values(tmp_path: Path) -> None:
    assert install_target(None) == {}
    assert install_target("", 0) == {}
    assert install_target(tmp_path, -5) == {"install_dir": str(tmp_path)}
    assert install_target(None, 10) == {"install_total_bytes": 10}
    assert install_target(str(tmp_path), 10) == {
        "install_dir": str(tmp_path), "install_total_bytes": 10,
    }
    assert install_target(None, True) == {}  # a bool is not a size


async def test_announce_sends_nothing_without_keys_and_never_raises() -> None:
    rec = _Recorder()
    await announce_install_target(rec, None, None)
    await announce_install_target(None, "/games/x", 1)
    assert rec.sent == []

    async def broken(_update: Any) -> None:
        raise RuntimeError("queue item gone")

    await announce_install_target(broken, "/games/x", 1)


# ── Epic: legendary's log lines ──────────────────────────────────────
@pytest.mark.parametrize(("line", "expected"), [
    ("[cli] INFO: Install size: 1234.50 MiB", int(1234.5 * _MIB)),
    ("[cli] INFO: Install size: 2.00 GiB", 2 * 1024 * _MIB),
    ("[cli] INFO: Install size: 512 KiB", 512 * 1024),
    ("[cli] INFO: Install size: 900 B", 900),
    ("[cli] INFO: Install size: 0.00 MiB", None),
    ("[cli] INFO: Download size: 99.00 MiB (Compression savings: 10.0%)", None),
    ("Downloaded: 512.00 MiB, Written: 500.00 MiB", None),
    ("[cli] INFO: Install size: lots", None),
])
def test_parse_install_size_handles_units(line: str, expected: int | None) -> None:
    assert parse_install_size(line) == expected


@pytest.mark.parametrize(("line", "expected"), [
    ("[Core] INFO: Install path: /home/deck/Games/My Game", "/home/deck/Games/My Game"),
    ("[Core] INFO: Install path: /run/media/sd/Games/Game  ", "/run/media/sd/Games/Game"),
    ("[Core] INFO: Install path: relative/dir", None),
    ('[cli] ERROR: Install path "/games" does not exist', None),
    ("Progress: 50.5% (1234/2444), Running for 00:01:30, ETA: 00:01:28", None),
])
def test_parse_install_path(line: str, expected: str | None) -> None:
    assert parse_install_path(line) == expected


def test_only_the_base_game_lines_count() -> None:
    """``--with-dlcs`` logs a second path and size per DLC in the same run."""
    info = LegendaryInstallInfo()
    assert info.feed("[Core] INFO: Install path: /games/Base") == {"install_dir": "/games/Base"}
    assert info.feed("[cli] INFO: Install size: 10.00 MiB") == {
        "install_dir": "/games/Base", "install_total_bytes": 10 * _MIB,
    }
    assert info.feed("[Core] INFO: Install path: /games/Base") is None
    assert info.feed("[cli] INFO: Install size: 1.00 MiB") is None
    assert (info.install_dir, info.total_bytes) == ("/games/Base", 10 * _MIB)


def test_a_resumed_tagged_download_sends_no_size() -> None:
    """With install tags legendary sums only the files still to fetch."""
    info = LegendaryInstallInfo()
    info.feed("[DLManager] INFO: Found previously interrupted download. Download will be resumed if possible.")
    info.feed("[Core] INFO: Install path: /games/Base")
    info.feed("[DLManager] INFO: Remaining files after filtering: 12")
    assert info.feed("[cli] INFO: Install size: 1.00 MiB") is None
    assert info.total_bytes is None


@pytest.mark.parametrize("marks", [
    ["[DLManager] INFO: Found previously interrupted download."],
    ["[DLManager] INFO: Remaining files after filtering: 12"],
])
def test_a_resume_or_a_filter_alone_keeps_the_full_size(marks: list[str]) -> None:
    info = LegendaryInstallInfo()
    for line in marks:
        info.feed(line)
    assert info.feed("[cli] INFO: Install size: 3.00 MiB") == {"install_total_bytes": 3 * _MIB}


class _FakeStdout:
    def __init__(self, lines: list[str]) -> None:
        self._lines = [f"{ln}\n".encode() for ln in lines]

    async def readline(self) -> bytes:
        return self._lines.pop(0) if self._lines else b""


class _FakeProc:
    def __init__(self, lines: list[str], returncode: int = 0) -> None:
        self.stdout = _FakeStdout(lines)
        self.returncode = returncode

    async def wait(self) -> int:
        return self.returncode


def _epic_installer() -> EpicInstaller:
    inst = EpicInstaller.__new__(EpicInstaller)
    inst._cli_path = "/opt/plugin/bin/legendary"
    inst._install_timeout = 7200
    return inst


async def test_epic_run_sends_folder_then_size_before_progress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [
        '[cli] INFO: Preparing download for "Game" (abc)...',
        "[Core] INFO: Install path: /games/Game",
        "[cli] INFO: Install size: 2.50 GiB",
        "[cli] INFO: Download size: 1.00 GiB (Compression savings: 60.0%)",
        "Progress: 50.0% (1/2), Running for 00:00:10, ETA: 00:00:10",
    ]

    async def fake_exec(*_cmd: str, **_kw: Any) -> _FakeProc:
        return _FakeProc(lines)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    rec = _Recorder()

    outcome = await _epic_installer()._run_install("/games", "abc", False, rec)

    assert outcome.rc == 0
    assert rec.targets() == [
        {"install_dir": "/games/Game"},
        {"install_dir": "/games/Game", "install_total_bytes": int(2.5 * 1024 * _MIB)},
    ]
    first_pct = next(i for i, u in enumerate(rec.sent) if "percentage" in u)
    assert first_pct > 1
    # The path and size lines still reach the error tail.
    assert "Install path" in outcome.tail


async def test_each_epic_run_reads_its_own_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    """The DLC fallback starts a second legendary; its lines count again."""
    procs = [
        _FakeProc(["[Core] INFO: Install path: /games/A", "[cli] INFO: Install size: 1 MiB"]),
        _FakeProc(["[Core] INFO: Install path: /games/A", "[cli] INFO: Install size: 1 MiB"]),
    ]

    async def fake_exec(*_cmd: str, **_kw: Any) -> _FakeProc:
        return procs.pop(0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    rec = _Recorder()
    inst = _epic_installer()
    await inst._run_install("/games", "abc", True, rec)
    await inst._run_install("/games", "abc", False, rec)
    assert len([t for t in rec.targets() if "install_total_bytes" in t]) == 2


# ── GOG: gogdl info sizes ────────────────────────────────────────────
_V2_SIZE = {
    "*": {"download_size": 500, "disk_size": 900},
    "en-US": {"download_size": 50, "disk_size": 100},
    "de-DE": {"download_size": 60, "disk_size": 120},
}


def test_gog_size_is_shared_files_plus_the_chosen_language() -> None:
    assert disk_size_for(_V2_SIZE, ["de-DE"]) == 1020
    assert disk_size_for(_V2_SIZE, ["en-US"]) == 1000


def test_gog_size_is_left_out_when_unsure() -> None:
    assert disk_size_for(_V2_SIZE, ["fr-FR"]) is None
    assert disk_size_for(_V2_SIZE, []) is None
    assert disk_size_for({}, ["en-US"]) is None
    assert disk_size_for({"en-US": {"disk_size": "big"}}, ["en-US"]) is None


def test_gog_language_neutral_game_uses_the_shared_size() -> None:
    assert disk_size_for({"*": {"disk_size": 700}}, ["en-US"]) == 700
    assert disk_size_for({"*": {"disk_size": 0}}, ["en-US"]) is None


def test_gog_size_info_comes_from_the_json_line() -> None:
    stdout = "\n".join([
        "[INFO] fetching",
        json.dumps({"size": _V2_SIZE, "folder_name": "Game", "languages": ["en-US"]}),
        "",
    ])
    assert parse_size_info(stdout) == _V2_SIZE
    # A Linux build reports flat sizes, which give no per-language size.
    linux = json.dumps({"download_size": 5, "disk_size": 5, "folder_name": "Game"})
    assert parse_size_info(linux) == {}
    assert parse_size_info("not json") == {}


async def test_gog_probe_returns_the_size_info(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = json.dumps({"size": _V2_SIZE, "folder_name": "Game", "languages": ["en-US"]})

    class _Proc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return payload.encode(), b""

    async def fake_exec(*_cmd: str, **_kw: Any) -> _Proc:
        return _Proc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    tokens = types.SimpleNamespace(
        acquire_gogdl_creds=AsyncMock(return_value=({}, "/creds/gogdl_auth.json", AsyncMock())),
    )
    parent = types.SimpleNamespace(_tokens=tokens, _gogdl_bin="/plugin/bin/gogdl")
    probe = await _InstallHelpers(parent).probe_game_info("1207658924")  # type: ignore[arg-type]
    assert probe == ("linux", "Game", ["en-US"], _V2_SIZE)


async def _gog_phase(ctx: _InstallContext) -> None:
    inst = GOGInstaller.__new__(GOGInstaller)
    inst._helpers = _InstallHelpers(inst)
    inst._progress_monitor = types.SimpleNamespace(
        run_gogdl_with_progress=AsyncMock(return_value=types.SimpleNamespace(ok=True)),
    )
    assert await inst._install_run_gogdl_phase(ctx) is None


async def test_gog_sends_folder_and_size_before_gogdl_runs(tmp_path: Path) -> None:
    rec = _Recorder()
    ctx = _InstallContext(
        game_id="1", base_path=str(tmp_path), preferred_lang="de-DE",
        explicit_lang=True, progress_cb=rec, folder_name="Game",
        install_mode="download", size_info=_V2_SIZE,
    )
    await _gog_phase(ctx)
    assert rec.sent == [{"install_dir": str(tmp_path / "Game"), "install_total_bytes": 1020}]


async def test_gog_without_a_size_sends_only_the_folder(tmp_path: Path) -> None:
    rec = _Recorder()
    ctx = _InstallContext(
        game_id="1", base_path=str(tmp_path), preferred_lang="en-US",
        explicit_lang=True, progress_cb=rec, folder_name="Game",
        install_mode="download",
    )
    await _gog_phase(ctx)
    assert rec.sent == [{"install_dir": str(tmp_path / "Game")}]


# ── Amazon: only an update knows its folder up front ────────────────
def _amazon(tmp_path: Path) -> AmazonInstaller:
    inst = AmazonInstaller(
        bus=types.SimpleNamespace(emit=AsyncMock()),
        cli_path="/plugin/bin/nile",
        library=types.SimpleNamespace(),
        find_exe=lambda _p, _h: None,
        default_install_root=str(tmp_path),
    )
    inst._run_install = AsyncMock(return_value=_RunOutcome(rc=1, tail="stop"))  # type: ignore[method-assign]
    inst._resolve_install_path = AsyncMock(return_value=str(tmp_path / "Game"))  # type: ignore[method-assign]
    return inst


async def test_amazon_update_sends_the_existing_folder(tmp_path: Path) -> None:
    rec = _Recorder()
    await _amazon(tmp_path).install_game("amzn1.x", str(tmp_path), rec, verb="update")
    assert rec.sent == [{"install_dir": str(tmp_path / "Game")}]


async def test_amazon_fresh_install_sends_no_folder(tmp_path: Path) -> None:
    rec = _Recorder()
    inst = _amazon(tmp_path)
    await inst.install_game("amzn1.x", str(tmp_path), rec)
    assert rec.sent == []
    inst._resolve_install_path.assert_not_awaited()
