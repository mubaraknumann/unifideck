"""A browser window opened from a Steam shortcut that Steam ran through Proton.

A Steam client update (beta, 2026-11-04) applied the global Steam Play tool
to Unifideck's temporary sign-in and store shortcuts, so the launcher started
inside the Steam Linux Runtime container and escaped it. Two things broke:

- the escape dropped the Steam app identity, so the sign-in window was never
  brought to the front in Gaming Mode;
- Steam's Stop no longer ended the browser (the escaped launcher is outside
  Steam's reaper), so the hidden window kept the shared profile and every
  later sign-in or store window was refused.
"""
from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import os
from pathlib import Path
from typing import Any

import pytest

from unifideck.launcher.flows import browser_window

LAUNCHER = Path(__file__).resolve().parents[2] / "bin" / "unifideck-launcher"


def _load_launcher(monkeypatch: pytest.MonkeyPatch) -> Any:
    # Importing the script runs its escape check; keep it a no-op here.
    monkeypatch.delenv("container", raising=False)
    loader = importlib.machinery.SourceFileLoader("unifideck_launcher_script", str(LAUNCHER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_the_container_escape_carries_the_app_identity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    launcher = _load_launcher(monkeypatch)
    calls: list[list[str]] = []
    monkeypatch.setattr(launcher, "_in_pressure_vessel", lambda: True)
    monkeypatch.delenv(launcher._REEXEC_GUARD_ENV, raising=False)
    monkeypatch.setattr(launcher, "_find_on_path", lambda name: "/fake/launch-client")
    monkeypatch.setattr(os, "execve", lambda path, argv, env: calls.append(argv))

    launcher._escape_pressure_vessel()

    argv = calls[0]
    options = argv[: argv.index("--")]
    for name in ("SteamAppId", "SteamGameId", "SteamOverlayGameId",
                 "STEAM_COMPAT_APP_ID", launcher._REEXEC_GUARD_ENV):
        assert f"--pass-env={name}" in options
    assert "--pass-env-matching=UNIFIDECK_*" in options
    assert "--alongside-steam" in options


class _Browser:
    def __init__(self, proc: Any) -> None:
        self.process = proc
        self.killed = 0

    def kill(self) -> None:
        self.killed += 1


class _NeverExits:
    def wait(self) -> None:
        import time
        time.sleep(0.3)


def test_stop_closes_the_browser() -> None:
    browser = _Browser(_NeverExits())

    async def run() -> None:
        task = asyncio.create_task(
            browser_window.wait_for_browser_exit(browser, 60, log_tag="t"))  # type: ignore[arg-type]
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert browser.killed == 1


def test_the_timeout_closes_the_browser() -> None:
    browser = _Browser(_NeverExits())
    asyncio.run(browser_window.wait_for_browser_exit(browser, 0, log_tag="t"))  # type: ignore[arg-type]
    assert browser.killed == 1


class _Exits:
    def wait(self) -> int:
        return 0


def test_a_window_the_user_closed_is_left_alone() -> None:
    browser = _Browser(_Exits())
    asyncio.run(browser_window.wait_for_browser_exit(browser, 60, log_tag="t"))  # type: ignore[arg-type]
    assert browser.killed == 0


@pytest.fixture
def gaming_mode(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str | None]]:
    """A Gaming Mode session env for app 4285670493; records tagger starts."""
    import threading

    from unifideck.auth.edge_browser import env as env_mod
    from unifideck.launcher.proton.infrastructure import gamescope_window_tagger as tagger_mod

    session = {"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0", "SteamGameId": "4285670493"}
    monkeypatch.setattr(env_mod, "clean_env", lambda: dict(session))
    started: list[tuple[int, str | None]] = []

    def start(appid: int, wm_class: str | None = None) -> threading.Event:
        started.append((appid, wm_class))
        return threading.Event()

    monkeypatch.setattr(tagger_mod, "start_window_tagger", start)
    return started


def test_gaming_mode_tags_the_browser_window_with_the_app(
    gaming_mode: list[tuple[int, str | None]],
) -> None:
    args = ["chrome", "--app=x", "--class=unifideck-auth", "--remote-debugging-port=9222"]
    assert browser_window.tag_browser_window(args, log_tag="t") is not None
    assert gaming_mode == [(4285670493, "unifideck-auth")]


def test_desktop_mode_tags_nothing(
    monkeypatch: pytest.MonkeyPatch, gaming_mode: list[tuple[int, str | None]],
) -> None:
    from unifideck.auth.edge_browser import env as env_mod
    monkeypatch.setattr(env_mod, "clean_env", lambda: {"SteamGameId": "4285670493"})
    assert browser_window.tag_browser_window(["chrome", "--class=unifideck-auth"],
                                             log_tag="t") is None
    assert gaming_mode == []


def test_no_app_id_tags_nothing(
    monkeypatch: pytest.MonkeyPatch, gaming_mode: list[tuple[int, str | None]],
) -> None:
    from unifideck.auth.edge_browser import env as env_mod
    monkeypatch.setattr(env_mod, "clean_env",
                        lambda: {"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0", "SteamGameId": "0"})
    assert browser_window.tag_browser_window(["chrome", "--class=unifideck-auth"],
                                             log_tag="t") is None
    assert gaming_mode == []


@pytest.mark.parametrize("session", [
    # Real values from a Gaming Mode sign-in launch (2026-11-04).
    {"SteamAppId": "2625890577", "SteamGameId": "11278114151123124224"},
    {"SteamGameId": "11278114151123124224"},
    {"SteamAppId": "2625890577"},
])
def test_the_tag_is_the_32_bit_app_id(
    monkeypatch: pytest.MonkeyPatch, gaming_mode: list[tuple[int, str | None]],
    session: dict[str, str],
) -> None:
    from unifideck.auth.edge_browser import env as env_mod
    monkeypatch.setattr(env_mod, "clean_env",
                        lambda: {"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0", **session})
    browser_window.tag_browser_window(["chrome", "--class=unifideck-auth"], log_tag="t")
    assert gaming_mode == [(2625890577, "unifideck-auth")]


# ── Steam as a Flatpak (issue #531) ──────────────────────────────────────
# Anatase runs ``org.anatase.Steam``: the launcher starts in the Flatpak
# sandbox, where the browser aborts with "No usable sandbox!".

_SANDBOX_ENV = {
    # Values seen in the Steam Flatpak on Anatase (2026-12-08).
    "SteamAppId": "2625890577", "SteamGameId": "11278114151123124224",
    "UNIFIDECK_EPIC_ACTION": "auth", "LC_NUMERIC": "C",
    "DISPLAY": ":0", "GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0",
    "XDG_RUNTIME_DIR": "/run/user/1000", "HOME": "/var/home/leo",
    "PATH": "/app/bin:/usr/bin", "LD_LIBRARY_PATH": "/app/lib",
    "LD_AUDIT": "/var/home/leo/.local/share/SLSsteam/SLSsteam.so",
    "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/flatpak/bus",
    "XAUTHORITY": "/run/flatpak/Xauthority", "container": "flatpak",
}


def test_the_flatpak_escape_runs_the_launcher_on_the_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launcher = _load_launcher(monkeypatch)
    argv = launcher._flatpak_escape_argv(dict(_SANDBOX_ENV), "/p/bin/unifideck-launcher",
                                         ["launcher", "epic:auth-temp"])

    assert argv[:5] == ["/usr/bin/flatpak-spawn", "--host", "--watch-bus", "--clear-env",
                        argv[4]]
    env = dict(a.removeprefix("--env=").split("=", 1) for a in argv if a.startswith("--env="))
    tail = [a for a in argv[4:] if not a.startswith("--env=")]
    assert tail == ["/usr/bin/env", "python3", "/p/bin/unifideck-launcher",
                    "launcher", "epic:auth-temp"]
    for name in ("SteamAppId", "SteamGameId", "UNIFIDECK_EPIC_ACTION", "LC_NUMERIC",
                 "DISPLAY", "GAMESCOPE_WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "HOME"):
        assert env[name] == _SANDBOX_ENV[name]
    # The sandbox's own plumbing must not reach host processes.
    for name in ("LD_LIBRARY_PATH", "LD_AUDIT", "DBUS_SESSION_BUS_ADDRESS",
                 "XAUTHORITY", "container"):
        assert name not in env
    assert "/app" not in env["PATH"]
    assert env[launcher._FLATPAK_GUARD_ENV] == "1"


def test_the_flatpak_escape_happens_once(monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = _load_launcher(monkeypatch)
    calls: list[list[str]] = []
    monkeypatch.setattr(launcher, "_in_flatpak", lambda: True)
    monkeypatch.setattr(os, "access", lambda path, mode: True)
    monkeypatch.setattr(os, "execv", lambda path, argv: calls.append(argv))

    monkeypatch.delenv(launcher._FLATPAK_GUARD_ENV, raising=False)
    launcher._escape_flatpak()
    assert len(calls) == 1 and calls[0][0] == "/usr/bin/flatpak-spawn"

    monkeypatch.setenv(launcher._FLATPAK_GUARD_ENV, "1")
    launcher._escape_flatpak()
    assert len(calls) == 1


def test_a_native_steam_stays_put(monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = _load_launcher(monkeypatch)
    calls: list[list[str]] = []
    monkeypatch.setattr(launcher, "_in_flatpak", lambda: False)
    monkeypatch.setattr(os, "execv", lambda path, argv: calls.append(argv))
    launcher._escape_flatpak()
    assert calls == []


def test_without_flatpak_spawn_the_launcher_stays_in_the_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launcher = _load_launcher(monkeypatch)
    calls: list[list[str]] = []
    monkeypatch.delenv(launcher._FLATPAK_GUARD_ENV, raising=False)
    monkeypatch.setattr(launcher, "_in_flatpak", lambda: True)
    monkeypatch.setattr(os, "access", lambda path, mode: False)
    monkeypatch.setattr(os, "execv", lambda path, argv: calls.append(argv))
    launcher._escape_flatpak()
    assert calls == []


@pytest.mark.parametrize(("session", "display"), [
    ({"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0", "DISPLAY": ":1"}, ":0"),
    ({"DISPLAY": ":1"}, ":1"),  # Desktop Mode: no tagger, keep the session's
])
def test_the_browser_opens_on_the_display_the_tagger_watches(
    monkeypatch: pytest.MonkeyPatch, session: dict[str, str], display: str,
) -> None:
    from unifideck.auth.edge_browser import env as env_mod
    monkeypatch.delenv("UNIFIDECK_GAMESCOPE_DISPLAY", raising=False)
    monkeypatch.setattr(env_mod, "clean_env", lambda: dict(session))
    assert env_mod.browser_env()["DISPLAY"] == display


class _Aborts:
    """A browser that died at start, as Chromium does on "No usable sandbox!"."""
    returncode = -5

    def wait(self) -> int:
        return self.returncode


def test_a_browser_that_dies_at_start_fails_the_wait(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture,
) -> None:
    from unifideck.auth.edge_browser import edge
    log = tmp_path / "edge-auth.log"
    log.write_text("[1:1:FATAL:zygote_host_impl_linux.cc(130)] No usable sandbox!\n")
    monkeypatch.setattr(edge, "LOG_FILE", str(log))
    browser = _Browser(_Aborts())

    ok = asyncio.run(browser_window.wait_for_browser_exit(browser, 60, log_tag="t"))  # type: ignore[arg-type]

    assert ok is False
    assert browser.killed == 0
    assert "No usable sandbox!" in caplog.text


def test_a_window_closed_normally_is_not_an_abort() -> None:
    browser = _Browser(_Exits())
    assert asyncio.run(browser_window.wait_for_browser_exit(browser, 60, log_tag="t")) is True  # type: ignore[arg-type]


# ── Touch in Gaming Mode ─────────────────────────────────────────────────
# gamescope turns a finger into a left click by default (STEAM_TOUCH_CLICK_MODE
# 1), so a drag only scrolled a sign-in page from its scrollbar. Passthrough
# (4) hands the browser the raw touch. gamescope rewrites the mode on focus
# changes (seen on an ROG Ally, 2026-12-08), so it is held, not set once.

class _Prop:
    def __init__(self, value: int) -> None:
        self.value = [value]


class _Root:
    def __init__(self, mode: int | None) -> None:
        self.mode = mode

    def get_full_property(self, _atom: int, _type: int) -> _Prop | None:
        return None if self.mode is None else _Prop(self.mode)

    def change_property(self, _atom: int, _type: int, _fmt: int, data: list[int]) -> None:
        self.mode = data[0]


class _Display:
    def __init__(self, root: _Root) -> None:
        self.root = root
        self.closed = False

    def screen(self) -> Any:
        return type("S", (), {"root": self.root})()

    def intern_atom(self, _name: str, only_if_exists: bool = False) -> int:
        return 1

    def get_atom(self, _name: str) -> int:
        return 6

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def _until(cond: Any, timeout: float = 2.0) -> bool:
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.mark.parametrize(("before", "after"), [(2, 2), (None, 1)])
def test_touch_passthrough_is_held_then_restored(
    monkeypatch: pytest.MonkeyPatch, before: int | None, after: int,
) -> None:
    import threading

    from unifideck.launcher.proton.infrastructure import gamescope_window_tagger as tagger_mod

    root = _Root(before)
    display = _Display(root)
    monkeypatch.setattr(tagger_mod, "_import_xlib", lambda: (None, lambda _d: display))
    monkeypatch.setattr(tagger_mod, "_TOUCH_POLL", 0.01)
    stop = threading.Event()
    thread = threading.Thread(target=tagger_mod._hold_touch_passthrough, args=(stop, "t"))
    thread.start()
    try:
        assert _until(lambda: root.mode == 4)
        root.mode = 1  # gamescope's reset on a focus change
        assert _until(lambda: root.mode == 4)
    finally:
        stop.set()
        thread.join(2)
    assert not thread.is_alive()
    assert root.mode == after
    assert display.closed


def test_the_browser_wait_holds_touch_passthrough_in_gaming_mode(
    monkeypatch: pytest.MonkeyPatch, gaming_mode: list[tuple[int, str | None]],
) -> None:
    import threading

    from unifideck.launcher.proton.infrastructure import gamescope_window_tagger as tagger_mod

    holders: list[threading.Event] = []

    def start(*, log_tag: str) -> threading.Event:
        holders.append(threading.Event())
        return holders[-1]

    monkeypatch.setattr(tagger_mod, "start_touch_passthrough", start)
    browser = _Browser(_Exits())
    asyncio.run(browser_window.wait_for_browser_exit(browser, 60, log_tag="t"))  # type: ignore[arg-type]
    assert len(holders) == 1
    assert holders[0].is_set()


def test_desktop_mode_leaves_touch_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    from unifideck.auth.edge_browser import env as env_mod
    from unifideck.launcher.proton.infrastructure import gamescope_window_tagger as tagger_mod

    monkeypatch.setattr(env_mod, "clean_env", lambda: {"DISPLAY": ":0"})
    monkeypatch.setattr(tagger_mod, "start_touch_passthrough",
                        lambda **_: pytest.fail("touch mode changed outside Gaming Mode"))
    assert browser_window._start_touch_passthrough(log_tag="t") is None
