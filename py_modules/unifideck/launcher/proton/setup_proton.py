"""launcher/proton/setup_proton.py — which Proton a game's prefix is set up and run on.

One prefix, one Proton. A prefix set up by one Proton and then run by another
keeps symlinks into the first one's shared install for every file the second
does not ship, and the second Proton's Wine writes through them into the
first one's tree (measured: Proton Experimental rewrote a DLL inside the
shared GE-Proton, which every GE game then flagged as damaged).

So the Proton is decided once, here, before any setup step runs, and the
setup steps and the launch all use it:

* a choice wins: the game's Steam Compatibility setting, an older per-game
  pin, the Unifideck-wide default, or Steam's global Steam Play setting. It
  is never replaced; if it fails, the launch stops (``proton_choice``);
* a fresh install uses the GE it was installed with (``ctx.proton_tool``),
  which happens only when nobody chose;
* otherwise nobody chose (the game and the global setting both "Default").
  A game whose prefix another Proton already set up keeps that Proton. A
  game with no prefix yet, or one GE set up, runs on GE, and the launcher
  writes that GE into the game's Steam Compatibility setting so it shows
  there and the next launch reads it.

Ubisoft and Battle.net never switch: their client and games share a prefix.
Stdlib-only at import: this runs under the system python out-of-process.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from unifideck.launcher.wrapper_stores import is_wrapper_store

if TYPE_CHECKING:
    from unifideck.launcher.types.context import LaunchContext

logger = logging.getLogger(__name__)

_CONFIG_INFO = "config_info"


def is_ge_tool(name: str | None) -> bool:
    """Whether a tool id or directory name is a GE-Proton build.

    Same test as the fresh-install pick: ``GE-Proton11-12`` and an external
    manager's ``Proton-GE Latest`` both match, Proton Experimental does not.
    """
    flat = "".join(ch for ch in (name or "").lower() if ch.isalnum())
    return "geproton" in flat or "protonge" in flat


def prefix_set_up_by(prefix_root: Path) -> Path | None:
    """The Proton directory that last set up this prefix, or None if never.

    Proton writes ``config_info`` when it upgrades the prefix; its lines after
    the version are paths inside the Proton that wrote it
    (``<tool>/files/share/fonts/``, ``<tool>/files/lib/``). It can be stale:
    Proton only upgrades when its version string changes, and GE 11 and
    Valve's Proton 11.0 share ``11.0-100`` (measured 2026-12-06). So the
    decision reads ``prefix_init``'s marker first (``_last_ran``).
    """
    try:
        lines = (prefix_root / _CONFIG_INFO).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines[1:]:
        path = Path(line.strip())
        parts = path.parts
        if "files" in parts:
            return Path(*parts[: parts.index("files")])
    return None


def _created_by(prefix_root: Path) -> str | None:
    """The tool ``prefix_init``'s marker names, or None.

    Written when the prefix is created and rewritten on every launch, so it
    is the Proton the last launch ran.
    """
    from unifideck.launcher.proton.compat.prefix_init import _MARKER_NAME

    try:
        return (prefix_root / _MARKER_NAME).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def choose(
    ctx: LaunchContext,
    prefix_root: Path,
    selected: tuple[Path, str, str],
) -> tuple[Path, str, bool]:
    """``(path, tool, write_to_steam)`` for this game's setup and launch.

    ``selected`` is ``select_proton_with_source``'s answer. ``write_to_steam``
    is True when the launcher picked GE for a game nobody chose for, so the
    caller records it in Steam's setting.
    """
    from unifideck.launcher.proton.infrastructure.selector import CHOSEN_SOURCES

    path, tool, source = selected
    chosen = getattr(ctx, "proton_tool", None)
    if chosen:
        fresh = _resolve(chosen)
        if fresh is not None:
            return fresh, chosen, False  # the install path sets it in Steam
        logger.warning("[setup_proton] %s not found for %s; using the selected Proton", chosen, ctx.game_key)
    if source in CHOSEN_SOURCES or is_wrapper_store(ctx.store):
        return path, tool, False
    kept = _non_ge_owner(prefix_root)
    if kept is not None:
        # The prefix runs on another Proton family. GE would be a family
        # change, which ``prefix_init`` answers by resetting the prefix, so
        # the game keeps exactly that Proton.
        logger.info("[setup_proton] %s keeps %s: its prefix runs on it", ctx.game_key, kept[1])
        return kept[0], kept[1], False
    if _owned_by_missing_non_ge(prefix_root):
        logger.warning(
            "[setup_proton] %s: the Proton its prefix ran on is not installed; using %s", ctx.game_key, tool,
        )
        return path, tool, False
    ge = _ge_for(prefix_root)
    if ge is None:
        return path, tool, False
    logger.info("[setup_proton] %s has no Proton set; using %s", ctx.game_key, ge[1])
    return ge[0], ge[1], True


def _last_ran(prefix_root: Path) -> str | None:
    """The Proton the prefix last ran on: ``prefix_init``'s marker, else ``config_info``.

    The marker is rewritten on every launch and is what ``prefix_init``
    judges a family change (a reset) against, so it wins. ``config_info``
    can be stale: Proton rewrites it only when its version string changes,
    and GE 11 and Valve's Proton 11.0 both report ``11.0-100`` (measured).
    """
    created = _created_by(prefix_root)
    if created:
        return created
    set_up_by = prefix_set_up_by(prefix_root)
    return set_up_by.name if set_up_by is not None else None


def _non_ge_owner(prefix_root: Path) -> tuple[Path, str] | None:
    """The installed non-GE Proton the prefix last ran on, or None."""
    name = _last_ran(prefix_root)
    if not name or is_ge_tool(name):
        return None
    script = _resolve(name)
    if script is None and _created_by(prefix_root) is None:
        set_up_by = prefix_set_up_by(prefix_root)
        candidate = set_up_by / "proton" if set_up_by is not None else None
        script = candidate if candidate is not None and candidate.is_file() else None
    return (script, name) if script is not None else None


def _owned_by_missing_non_ge(prefix_root: Path) -> bool:
    """Whether the prefix last ran on a non-GE Proton that is no longer installed."""
    name = _last_ran(prefix_root)
    return bool(name) and not is_ge_tool(name)


def _resolve(tool: str) -> Path | None:
    """The ``proton`` script for ``tool``, or None when it is not installed."""
    from unifideck.launcher.proton.infrastructure.selector import resolve_proton_path

    return resolve_proton_path(tool)


def _ge_for(prefix_root: Path) -> tuple[Path, str] | None:
    """The GE this game runs on: the one its prefix last ran on, else the latest.

    A prefix GE already set up stays on that same build while it is
    installed, so a game never changes GE behind the user's back. None when
    no GE is available (offline, none installed): the caller then keeps the
    selected Proton.
    """
    name = _last_ran(prefix_root)
    if name and is_ge_tool(name):
        script = _resolve(name)
        if script is not None:
            return script, name
    from unifideck.launcher.proton.infrastructure.selector import select_managed_ge_proton

    try:
        path, tool = select_managed_ge_proton()
    except Exception:
        logger.warning("[setup_proton] no GE-Proton available", exc_info=True)
        return None
    return (path, tool) if is_ge_tool(tool) else None
