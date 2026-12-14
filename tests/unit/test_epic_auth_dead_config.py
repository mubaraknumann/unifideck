"""Epic sign-in with a missing ``~/.config/legendary`` file/symlink.

legendary fails with ``FileExistsError`` at login when its config dir
is symlinked to non-existent dir, resulting in "no OAuth URL".
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import pytest

from unifideck.core.types import Events
from unifideck.stores.epic import auth as epic_auth
from unifideck.stores.epic.auth import (
    EpicAuthFlow,
    dead_config_link,
    legendary_config_dir,
)


class _Bus:
    def __init__(self) -> None:
        self.events: list[tuple[Any, dict[str, Any]]] = []

    async def emit(self, event: Any, **kw: Any) -> None:
        self.events.append((event, kw))


class _Orch:
    def __init__(self) -> None:
        self.ran = False

    async def run_flow(self, **_kw: Any) -> Any:
        self.ran = True
        raise AssertionError("should not reach the OAuth flow")


def test_config_dir_lookup_order() -> None:
    assert legendary_config_dir({"LEGENDARY_CONFIG_PATH": "/a", "XDG_CONFIG_HOME": "/b"}) == "/a"
    assert legendary_config_dir({"XDG_CONFIG_HOME": "/b"}) == "/b/legendary"
    assert legendary_config_dir({"HOME": "/h"}) == "/h/.config/legendary"


def test_dead_link_detected(tmp_path: Path) -> None:
    (tmp_path / ".config").mkdir()
    link = tmp_path / ".config" / "legendary"
    os.symlink(tmp_path / "gone" / "legendary", link)
    assert dead_config_link({"HOME": str(tmp_path)}) == str(link)


def test_live_link_and_real_dir_are_fine(tmp_path: Path) -> None:
    (tmp_path / ".config").mkdir()
    target = tmp_path / "real"
    target.mkdir()
    os.symlink(target, tmp_path / ".config" / "legendary")
    assert dead_config_link({"HOME": str(tmp_path)}) is None
    assert dead_config_link({"HOME": str(tmp_path / "nope")}) is None


async def test_start_auth_reports_dead_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / ".config").mkdir()
    os.symlink(tmp_path / "gone", tmp_path / ".config" / "legendary")
    monkeypatch.setattr(epic_auth, "clean_cli_env", lambda: {"HOME": str(tmp_path)})
    bus, orch = _Bus(), _Orch()
    flow = EpicAuthFlow(bus, orch, cli_path="/bin/legendary")  # type: ignore[arg-type]

    res = await flow.start_auth()

    assert not res.success
    assert res.error == "legendary_config_broken"
    assert not orch.ran
    assert (Events.STORE_AUTH_FAILED, {"store": "epic", "error": "legendary_config_broken"}) in bus.events


class _Stdout:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = list(lines)

    async def readline(self) -> bytes:
        return self._lines.pop(0) if self._lines else b""


class _Proc:
    def __init__(self, lines: list[bytes]) -> None:
        self.stdout = _Stdout(lines)


async def test_no_url_logs_redacted_tail(caplog: pytest.LogCaptureFixture) -> None:
    flow = EpicAuthFlow(_Bus(), _Orch(), cli_path="/bin/legendary")  # type: ignore[arg-type]
    proc = _Proc([
        b"Traceback (most recent call last):\n",
        b"FileExistsError: [Errno 17] File exists: '/x/.config/legendary/'\n",
        b"code abcdef0123456789abcdef0123456789\n",
    ])
    with caplog.at_level(logging.WARNING):
        assert await flow._scrape_url_from_proc(proc) is None
    text = caplog.text
    assert "FileExistsError" in text
    assert "abcdef0123456789abcdef0123456789" not in text
    assert "<redacted>" in text


async def test_url_still_found() -> None:
    flow = EpicAuthFlow(_Bus(), _Orch(), cli_path="/bin/legendary")  # type: ignore[arg-type]
    proc = _Proc([b"Please login via https://legendary.gl/epiclogin\n"])
    assert await flow._scrape_url_from_proc(proc) == "https://legendary.gl/epiclogin"
