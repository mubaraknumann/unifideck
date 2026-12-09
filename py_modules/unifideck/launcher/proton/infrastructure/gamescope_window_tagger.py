"""Tag game windows with STEAM_GAME so gamescope brings them to the foreground.

umu's own ``monitor_windows`` does this, but only when ``is_steammode`` is
True — which requires ``container=flatpak``.  We run inside
``container=pressure-vessel`` so umu skips that path.

The fix: game windows (WM_CLASS = "steam_app_<appid>") appear on display ``:0``
(the gamescope compositor), not ``:1``.  Setting STEAM_GAME=<appid> on them
causes gamescope to add the app to FOCUSABLE_APPS and switch focus immediately.
"""
from __future__ import annotations

import contextlib
import logging
import os
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

#: Candidate names for the bundled umu zipapp, most-authoritative first.
#: ``umu-run`` is the real archive; ``umu_run.py`` is a symlink to it in the
#: source tree that does not survive packaging. See :func:`_find_umu_zipapp`.
_ZIPAPP_NAMES = ("umu-run", "umu_run.py")

#: The gamescope compositor's X display. Game windows appear here, not on
#: the nested ``:1`` the Steam client itself draws on. Overridable because
#: the number is not guaranteed — a second session, or a device that is not
#: a Deck, can land elsewhere.
_DISPLAY = os.environ.get("UNIFIDECK_GAMESCOPE_DISPLAY", ":0")
_POLL_INTERVAL = 0.3
_MAX_RUNTIME = 300

#: gamescope's per-session touch mode, on the compositor's X root. The default
#: for a shortcut (``1``, left click) turns a finger drag into a click at one
#: point, so a login or store page only scrolls by dragging its scrollbar.
#: ``4`` is passthrough: raw touch reaches the browser, which flick-scrolls and
#: taps as a touchscreen. gamescope rewrites this to the shortcut's own mode on
#: a focus change, so it is held while the window is up, not set once.
_TOUCH_ATOM = "STEAM_TOUCH_CLICK_MODE"
_TOUCH_PASSTHROUGH = 4
_TOUCH_POLL = 0.25


def _plugin_root() -> Path:
    """This plugin's install root, derived from our own location."""
    # infrastructure/ → proton/ → launcher/ → unifideck/ → py_modules/ → plugin_root/
    return Path(__file__).resolve().parent.parents[4]


def _find_umu_zipapp(plugin_root: Path | None = None) -> Path | None:
    """Return path to the umu zipapp bundled with this plugin.

    **Ask the file whether it is a zip; never trust the name.** In the source
    checkout ``umu_run.py`` is a *symlink* to ``umu-run``, and the plugin
    packager does not preserve symlinks — so every built plugin ships
    ``umu-run`` alone and this function, when it looked only for
    ``umu_run.py``, found nothing on every real install. That is not a
    cosmetic miss: with no zipapp there is no Xlib, with no Xlib nothing is
    tagged, and in Gaming Mode gamescope never focuses the game, so the
    launch sits behind Steam's loading screen with the audio playing. It
    logged one WARNING and carried on, and it passed in-tree because in a
    checkout the symlink resolves.

    Hence: try the real zipapp first, accept the symlink name as a fallback,
    and confirm with :func:`zipfile.is_zipfile` that the thing found is
    something ``sys.path`` can actually import from.
    """
    umu_dir = (plugin_root or _plugin_root()) / "bin" / "umu" / "umu"
    for name in _ZIPAPP_NAMES:
        candidate = umu_dir / name
        if candidate.is_file() and zipfile.is_zipfile(candidate):
            return candidate
    return None


def _import_xlib() -> tuple[Any, Any] | None:
    """``(X, Display)`` from the bundled umu zipapp, or ``None``.

    Xlib is not a dependency of this plugin; it rides along inside the umu
    zipapp. That path goes on ``sys.path`` only for the duration of the
    import — leaving it there for the life of the launcher process would let
    the zipapp shadow later imports of any name it also happens to contain.
    """
    umu_zip = _find_umu_zipapp()
    if umu_zip is None:
        logger.warning(
            "[gamescope_tagger] no umu zipapp among %s under %s — cannot tag, "
            "so in Gaming Mode the game will stay behind the loading screen",
            ", ".join(_ZIPAPP_NAMES), _plugin_root() / "bin" / "umu" / "umu",
        )
        return None
    zip_str = str(umu_zip)
    added = zip_str not in sys.path
    if added:
        sys.path.insert(0, zip_str)
    try:
        from Xlib import X
        from Xlib.display import Display
    except ImportError as e:
        logger.warning("[gamescope_tagger] Xlib import failed: %s", e)
        return None
    else:
        return X, Display
    finally:
        if added:
            with contextlib.suppress(ValueError):
                sys.path.remove(zip_str)


def _tag_windows(
    appid: int, stop_event: threading.Event, wm_class: str | None = None,
) -> None:
    imported = _import_xlib()
    if imported is None:
        return
    xlib_x, xlib_display = imported

    try:
        d = xlib_display(_DISPLAY)
    except Exception as e:
        logger.warning(
            "[gamescope_tagger] cannot open display %s: %s", _DISPLAY, e,
        )
        return

    root = d.screen().root
    root.change_attributes(event_mask=xlib_x.SubstructureNotifyMask)
    d.flush()

    atom_steam_game = d.intern_atom("STEAM_GAME", only_if_exists=False)
    wm_class_str = wm_class or f"steam_app_{appid}"
    tagged: set[int] = set()
    logger.info(
        "[gamescope_tagger] watching %s for WM_CLASS=%s", _DISPLAY, wm_class_str,
    )

    # Windows that already exist before the listener was attached.
    try:
        for child in root.query_tree().children:
            _try_tag(d, child, atom_steam_game, wm_class_str, appid, tagged)
    except Exception as e:
        logger.debug("[gamescope_tagger] initial scan error: %s", e)

    _watch_loop(
        d, xlib_x, stop_event, atom_steam_game, wm_class_str, appid, tagged,
    )

    d.close()
    logger.info("[gamescope_tagger] done, tagged %d window(s)", len(tagged))


def _watch_loop(
    d: Any,
    xlib_x: Any,
    stop_event: threading.Event,
    atom_steam_game: int,
    wm_class_str: str,
    appid: int,
    tagged: set[int],
) -> None:
    """Tag matching windows as they appear, until stopped or timed out."""
    deadline = time.monotonic() + _MAX_RUNTIME
    while not stop_event.is_set() and time.monotonic() < deadline:
        while d.pending_events():
            ev = d.next_event()
            if ev.type != xlib_x.CreateNotify:
                continue
            try:
                _try_tag(
                    d, ev.window, atom_steam_game, wm_class_str, appid, tagged,
                )
            except Exception as e:
                logger.debug("[gamescope_tagger] event error: %s", e)
        time.sleep(_POLL_INTERVAL)


def _try_tag(
    d: Any,
    window: Any,
    atom_steam_game: int,
    wm_class_str: str,
    appid: int,
    tagged: set[int],
) -> None:
    wid = window.id
    if wid in tagged:
        return
    cls = window.get_wm_class()
    if not cls:
        return
    # WM_CLASS is a tuple (instance, class); game windows have both set to steam_app_<appid>
    if wm_class_str not in cls:
        return
    window.change_property(atom_steam_game, d.get_atom("CARDINAL"), 32, [appid])
    d.flush()
    tagged.add(wid)
    logger.info("[gamescope_tagger] STEAM_GAME=%d set on wid=0x%x", appid, wid)


def start_window_tagger(appid: int, wm_class: str | None = None) -> threading.Event:
    """Start a daemon thread that tags windows on :0 with STEAM_GAME=appid.

    Game windows are matched by ``WM_CLASS=steam_app_<appid>``; pass
    ``wm_class`` to match another window, such as the plugin's browser.
    """
    stop = threading.Event()
    t = threading.Thread(
        target=_tag_windows,
        args=(appid, stop, wm_class),
        daemon=True,
        name=f"gamescope-tagger-{appid}",
    )
    t.start()
    logger.info("[gamescope_tagger] started for appid=%d", appid)
    return stop


def _read_cardinal(window: Any, atom: int) -> int | None:
    """The first value of a CARDINAL property, or None when unset."""
    prop = window.get_full_property(atom, 0)
    if prop is None or not prop.value:
        return None
    return int(prop.value[0])


def _hold_touch_passthrough(stop: threading.Event, log_tag: str) -> None:
    """Keep gamescope's touch mode at passthrough until ``stop`` is set.

    Saves the mode in force when it starts and restores it at the end, so a
    window that borrowed passthrough leaves the session as it found it. Polls
    rather than waits on PropertyNotify: the reset gamescope does on a focus
    change is a single property write this must undo within a frame or two,
    and a quarter-second poll of one root property costs nothing.
    """
    imported = _import_xlib()
    if imported is None:
        return
    _xlib_x, xlib_display = imported
    try:
        d = xlib_display(_DISPLAY)
    except Exception as e:
        logger.warning(
            "[%s] cannot open display %s for touch passthrough: %s",
            log_tag, _DISPLAY, e,
        )
        return
    root = d.screen().root
    atom = d.intern_atom(_TOUCH_ATOM, only_if_exists=False)
    cardinal = d.get_atom("CARDINAL")

    def apply(value: int) -> None:
        root.change_property(atom, cardinal, 32, [value])
        d.flush()

    try:
        original = _read_cardinal(root, atom)
        apply(_TOUCH_PASSTHROUGH)
        logger.info(
            "[%s] touch passthrough on (was %s)", log_tag, original,
        )
        while not stop.is_set():
            try:
                if _read_cardinal(root, atom) != _TOUCH_PASSTHROUGH:
                    apply(_TOUCH_PASSTHROUGH)
            except Exception as e:
                logger.debug("[%s] touch passthrough poll error: %s", log_tag, e)
            stop.wait(_TOUCH_POLL)
        # Restore the mode the session had; 1 (left click) is gamescope's
        # own default when nothing was set, so an absent original maps to it.
        with contextlib.suppress(Exception):
            apply(original if original is not None else 1)
        logger.info("[%s] touch passthrough off", log_tag)
    finally:
        with contextlib.suppress(Exception):
            d.close()


def start_touch_passthrough(*, log_tag: str) -> threading.Event:
    """Hold gamescope touch passthrough for a browser window.

    The caller checks for a gamescope session. Returns the thread's stop
    event.
    """
    stop = threading.Event()
    threading.Thread(
        target=_hold_touch_passthrough, args=(stop, log_tag),
        daemon=True, name="touch-passthrough",
    ).start()
    logger.info("[%s] touch passthrough requested", log_tag)
    return stop


def maybe_start_window_tagger(
    env: dict[str, str], *, log_tag: str,
) -> threading.Event | None:
    """Start the tagger for the game env's ``SteamGameId`` in Gaming Mode.

    Returns the thread's stop event, or None when nothing was started.
    Gaming Mode only: outside a gamescope session there is no compositor to
    tell, and the thread would poll an X display for five minutes for
    nothing. A missing, zero or malformed ``SteamGameId`` also starts
    nothing, because the tagger has no app id to write.
    """
    if not os.environ.get("GAMESCOPE_WAYLAND_DISPLAY"):
        return None
    try:
        appid_int = int(env.get("SteamGameId") or 0)
    except ValueError:
        appid_int = 0
    if appid_int <= 0:
        logger.info(
            "[%s] no usable SteamGameId in the game env; window tagger off",
            log_tag,
        )
        return None
    return start_window_tagger(appid_int)
