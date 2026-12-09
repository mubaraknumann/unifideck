"""The kiosk window the player page runs in: the plugin's own browser.

The browser is the pinned Chromium build ``auth/edge_browser/chrome_installer``
downloads, the same one every other plugin window uses. It is not sandboxed by
flatpak, so its Gamepad API reads ``/run/udev`` and identifies controllers
directly (the Chromium flatpak could not, which is why controllers only ever
worked in the Edge flatpak, to which the plugin had granted that access). The
window inherits Steam's game identity from the launcher through ``browser_env``,
so it comes to the front in Gaming Mode.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from unifideck.auth.edge_browser.display import auth_window_flags
from unifideck.auth.edge_browser.env import browser_env


def profile_dir() -> Path:
    """The player window's own browser profile (resolved at call time)."""
    return Path("~/.local/share/unifideck/xcloud-player").expanduser()


# --ozone-platform=x11: see ``edge._BASE_FLAGS`` (a native Wayland window
# stays hidden in Gaming Mode). --webrtc-ip-handling-policy=default: the
# browser is ungoogled-chromium, whose stricter WebRTC default kept the stream
# from ever connecting (no video frame, measured 2026-11-04); this window is
# the only one that uses WebRTC, so only it gets Chromium's normal policy back.
_FLAGS = ["--ozone-platform=x11", "--kiosk", "--class=unifideck-browser-game", "--no-first-run",
          "--no-default-browser-check", "--password-store=basic", "--webrtc-ip-handling-policy=default",
          "--autoplay-policy=no-user-gesture-required", "--disable-translate",
          "--disable-features=TranslateUI", "--disable-session-crashed-bubble"]


def browser_cmd(cmd: list[str] | None) -> tuple[list[str], str] | None:
    """``(command, name)`` for the plugin's browser, or None if not installed."""
    return (cmd, "chromium") if cmd else None


def launch(cmd: list[str], url: str) -> subprocess.Popen[bytes]:
    """Open ``url`` full screen in its own profile. Raises ``OSError``."""
    profile = profile_dir()
    profile.mkdir(parents=True, exist_ok=True)
    env = browser_env()
    args = [*cmd, f"--user-data-dir={profile}", *_FLAGS, *auth_window_flags(env),
            f"--app={url}"]
    # stderr goes to the browser log, not DEVNULL: a browser that aborted at
    # start (``No usable sandbox!`` under a Flatpak Steam, issue #531) left
    # only "window closed" one second later in the launch log.
    from unifideck.auth.edge_browser.edge import LOG_FILE
    try:
        stderr = Path(LOG_FILE).open("a")
    except OSError:
        stderr = None
    try:
        return subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                stderr=stderr or subprocess.DEVNULL,
                                env=env, start_new_session=True)
    finally:
        if stderr is not None:
            stderr.close()
