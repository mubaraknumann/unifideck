from __future__ import annotations

import logging
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from unifideck.core.compat_bridge import to_unsigned
from unifideck.launcher.types.errors import (
    DependencyMissingError,
    ProtonUnavailableError,
)
from unifideck.utils import vdf_compat

from . import external_ge, ge_installer, ge_marker, proton_choice, proton_config

logger = logging.getLogger(__name__)
# Interpreters tried (in order) to run the umu zipapp. umu needs Python
# >=3.10 and uses its OWN bundled deps, so it does NOT depend on our vendored
# ``_cffi_backend`` — unlike the launcher process itself, which Steam starts
# via ``bin/unifideck-launcher``'s ``#!/usr/bin/env python3`` shebang and whose
# cryptography import DOES need a matching backend. That coverage is handled at
# build time: keep ACCEPTED_VERSIONS in sync with LAUNCHER_PYTHON_VERSIONS in
# build-plugin.sh so a backend is shipped for every host Python we accept.
PYTHON_CANDIDATES: list[str] = [
    "/usr/bin/python3.15",
    "/usr/bin/python3.14",
    "/usr/bin/python3.13",
    "/usr/bin/python3.12",
    "/usr/bin/python3.11",
    "/usr/bin/python3.10",
    "/usr/bin/python3",
]
ACCEPTED_VERSIONS = {"3.10", "3.11", "3.12", "3.13", "3.14", "3.15"}
#: umu-run needs at least this; newer is fine (it ships its own deps).
_MIN_UMU_PYTHON = (3, 10)


def _accepted(version: str) -> bool:
    """3.10 or newer. A closed list here once broke every Proton launch on a
    host that moved to 3.15 (Bazzite 45) while umu ran fine on it."""
    if version in ACCEPTED_VERSIONS:
        return True
    major, _, minor = version.partition(".")
    return major.isdigit() and minor.isdigit() and (int(major), int(minor)) >= _MIN_UMU_PYTHON


def _running_interpreter() -> Path | None:
    """The interpreter running this launcher, when it is a system one.

    ``bin/unifideck-launcher`` already chose and vetted it, so it is the
    best answer on any host, whatever its version is called.
    """
    exe = sys.executable
    if not exe or not exe.startswith("/usr/") or sys.version_info < _MIN_UMU_PYTHON:
        return None
    path = Path(exe)
    return path if path.is_file() else None


def find_python_3_10_plus() -> Path:
    """The system Python that runs the umu zipapp (3.10 or newer)."""
    running = _running_interpreter()
    if running is not None:
        logger.info(
            "[launcher.proton] python selected: %s (%d.%d, running interpreter)",
            running, sys.version_info.major, sys.version_info.minor,
        )
        return running
    for candidate in PYTHON_CANDIDATES:
        path = Path(candidate)
        if not path.is_file():
            continue
        try:
            out = subprocess.check_output(
                [
                    candidate,
                    "-c",
                    'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")',
                ],
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        except (subprocess.SubprocessError, OSError):
            continue
        ver = out.decode().strip()
        if _accepted(ver):
            logger.info("[launcher.proton] python selected: %s (%s)", candidate, ver)
            return path
    raise DependencyMissingError(
        "No Python 3.10+ interpreter found on system",
        context={"tried": PYTHON_CANDIDATES},
    )

# Compat-tool roots live in ``vdf_compat`` — see ``compat_tool_roots()``.
# Deliberately not re-exported here: a module attribute that mirrors the
# real one reads as patchable but no longer feeds anything, which is a
# worse trap than not having it.
STEAM_LIBRARY_ROOTS: list[str] = [
    "~/.steam/root/steamapps/common",
    "~/.steam/steam/steamapps/common",
    "~/.local/share/Steam/steamapps/common",
]
def _compat_tool_roots() -> list[Path]:
    """Every ``compatibilitytools.d`` root to search, in priority order.

    Thin alias for ``vdf_compat.compat_tool_roots()``, which owns the list
    and deduplicates it by real path. Resolution by *name* searches
    everything, including Unifideck's own compat dir; external *discovery*
    excludes that dir (see ``external_ge.get_external_compat_roots``).
    """
    return vdf_compat.compat_tool_roots()


def _discovered_library_commons() -> list[Path]:
    """``steamapps/common`` for every library named in ``libraryfolders.vdf``.

    Split out from :func:`_steam_library_commons` so it is independently
    stubbable: it touches the real filesystem, which would otherwise leak the
    host's Steam install into any test that points the selector at a tmp dir.
    """
    return [
        lib / "steamapps" / "common" for lib in vdf_compat.steam_library_dirs()
    ]


def _steam_library_commons() -> list[Path]:
    """Every ``steamapps/common`` to search, across ALL Steam libraries.

    The well-known paths in :data:`STEAM_LIBRARY_ROOTS` come first (the main
    install wins), then every additional library Steam records. Steam puts
    Proton in whichever library it chose — routinely an SD card or second
    drive on a Deck — so searching only the well-known paths silently loses a
    perfectly valid Proton the user selected. Deduplicated, order-preserving.
    """
    commons: list[Path] = [Path(r).expanduser() for r in STEAM_LIBRARY_ROOTS]
    commons += _discovered_library_commons()
    seen: set[str] = set()
    unique: list[Path] = []
    for path in commons:
        key = str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def _official_proton_in_library(lib_dir: Path, tool_id: str) -> Path | None:
    """Find ``tool_id``'s ``proton`` script inside one ``steamapps/common``.

    Official Proton tools live under a display-name dir that differs from
    Steam's internal tool id ("proton_experimental" -> "Proton - Experimental",
    "proton_9" -> "Proton 9.0 (Beta)"), and they carry no
    ``compatibilitytool.vdf`` to declare that id, so the compat-tool roots can
    never match them.

    This used to be a hardcoded id->dirname table, which silently rotted: it
    stopped at proton_10, so once Proton 11 shipped, a user selecting it in
    Steam's own Properties > Compatibility got no match here, fell through to
    the remaining tiers, and launched under GE-Proton instead — their choice
    ignored with nothing in the log to say so. Deriving the id from each
    installed dir name instead (see ``vdf_compat.official_proton_alias``)
    covers every past and future Proton release with no table to maintain.
    """
    verbatim = lib_dir / tool_id / "proton"
    if verbatim.is_file():
        return verbatim
    if not lib_dir.is_dir():
        return None
    try:
        entries = sorted(lib_dir.iterdir())
    except OSError:
        return None
    for entry in entries:
        if vdf_compat.official_proton_alias(entry.name) != tool_id:
            continue
        candidate = entry / "proton"
        if candidate.is_file():
            return candidate
    return None


def resolve_proton_path(tool_id: str) -> Path | None:
    """Resolve PROTON path."""
    if not tool_id:
        return None
    # Compat tools (compatibilitytools.d) across user + system-wide roots,
    # manifest-aware: follows a ``compatibilitytool.vdf`` / loose ``.vdf``
    # ``install_path`` (how proton-cachyos is registered) and matches the
    # internal name, display name, or directory name however Steam wrote it.
    resolved = vdf_compat.resolve_compat_tool(tool_id, _compat_tool_roots())
    if resolved is not None:
        return resolved
    for lib_dir in _steam_library_commons():
        official = _official_proton_in_library(lib_dir, tool_id)
        if official is not None:
            return official
    return None
def get_unifideck_proton_tool() -> str | None:
    """Return ``config.json``'s ``compat.proton_tool``, or ``None``.

    Reads through ``proton_config``, the one owner of that block — this
    used to keep its own copy of the path and error handling alongside
    ``external_ge``'s.
    """
    return proton_config.compat_setting("proton_tool") or None
def get_saved_proton_tool(store_game_id: str) -> str | None:
    """Return the per-game Proton tool saved by the frontend.

    When the user sets "Force Compatibility" on a Unifideck
    shortcut, the game-details page saves that tool into
    ``proton_settings.json`` (keyed by ``store:game_id``) and
    clears Force Compatibility from Steam so ``RunGame`` runs
    this launcher natively instead of wrapping it in Proton.
    The launcher then applies the saved tool itself — this is
    the lookup that makes the user's choice authoritative.
    """
    if not store_game_id:
        return None
    entry = _saved_games().get(store_game_id, "")
    # Pre-0.7.0 wrote each entry as {"proton_tool": "<id>"}; nothing
    # writes that shape anymore, so its presence means this entry
    # hasn't been refreshed since before the rewrite — likely a
    # long-forgotten pin (useLaunchPrep only refreshes it when the
    # game-details page is opened, not on every launch). Extracting
    # and honoring it resurrects a stale, possibly-incompatible
    # Proton choice the user no longer wants (and can't see is even
    # in effect, since Steam's own Force-Compat UI shows whatever
    # was last restored there, not this file). Treat it as no saved
    # override instead and fall through to the normal priority
    # chain — this also fixes the original TypeError crash.
    if isinstance(entry, dict):
        return None
    return entry or None


def _saved_games() -> dict[str, Any]:
    """``proton_settings.json``'s per-game map, or ``{}`` on any failure."""
    settings_path = Path(
        "~/.local/share/unifideck/proton_settings.json",
    ).expanduser()
    if not settings_path.is_file():
        return {}
    try:
        import json
        with settings_path.open() as f:
            games = json.load(f).get("games", {})
    except (OSError, ValueError, AttributeError):
        return {}
    return games if isinstance(games, dict) else {}


def saved_proton_tools() -> set[str]:
    """Every per-game tool :func:`get_saved_proton_tool` would honour."""
    return {tool for tool in _saved_games().values() if isinstance(tool, str) and tool}


def _read_steam_config_vdf() -> str:
    """Text of the global ``<steam>/config/config.vdf`` (cross-distro), or ""."""
    config_vdf = vdf_compat.find_steam_config_vdf()
    if config_vdf is None:
        return ""
    try:
        return config_vdf.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def steam_mapped_tools() -> set[str]:
    """Every tool Steam's ``CompatToolMapping`` names, per-app and default."""
    return vdf_compat.compat_tool_names(_read_steam_config_vdf())


def get_steam_compat_tool_override(app_id: str) -> str | None:
    """Return the per-app Force-Compat tool Steam recorded for *app_id*.

    ``CompatToolMapping`` lives in the GLOBAL ``config/config.vdf`` — the
    pre-0.7.1 code scanned the per-user ``localconfig.vdf``, which does not
    carry these entries, so this tier generally matched nothing. Root is
    resolved by probing the cross-distro candidates.

    Accepts the AppID in EITHER form and normalises to unsigned.
    ``games.map`` / ``shortcuts.vdf`` store the *signed* 32-bit value
    (``-110954320``) while ``CompatToolMapping`` is keyed by the *unsigned*
    one (``4184012976``), so passing the signed form straight through
    matched nothing and silently dropped the user's choice.
    """
    if not app_id:
        return None
    try:
        appid_int = to_unsigned(app_id)
    except (TypeError, ValueError):
        return None
    content = _read_steam_config_vdf()
    tool = vdf_compat.parse_compat_tool(content, appid_int) or None
    logger.info(
        "[launcher.proton] steam force-compat lookup: appid=%s -> %r",
        appid_int, tool,
    )
    return tool


def get_global_default_tool() -> str | None:
    """Steam's global Steam Play choice (``CompatToolMapping["0"]``), or None.

    None when the global setting is "Default": Steam removes the entry then
    (measured on the Dec 2026 client). Older clients wrote
    ``proton_experimental`` there on a Deck; that still counts as a choice.
    """
    return vdf_compat.parse_global_default_compat_tool(_read_steam_config_vdf()) or None
def select_proton_version(
    steam_app_id: str | None = None,
    store_game_id: str | None = None,
) -> tuple[Path, str]:

    """Select PROTON version.

    Priority order:
      1. A live per-app Steam compat override for ``steam_app_id``
         (``config.vdf`` ``CompatToolMapping[appid]``) — the user's
         CURRENT choice, straight from Steam's own
         Properties > Compatibility dialog.
      2. Per-game tool the frontend saved into ``proton_settings.json``
         (the same choice, captured just before the frontend cleared
         Steam's side on the game-details page).
      3. The Unifideck default from ``config.json``.
      4. Steam's GLOBAL Steam Play choice (``CompatToolMapping["0"]``),
         absent when the global setting is "Default".
      5. Only when tiers 1-4 are all empty (game and global both on
         "Default"): the managed latest GE-Proton (downloaded on demand),
         falling back to Proton Experimental when offline.

    The first non-empty tier 1-4 is used or the launch stops with an error
    naming it (``proton_choice``); it never falls through to a later tier.

    **Tiers 1 and 2 were the other way round** and it silently defeated the
    picker. ``proton_settings.json`` is only ever a *shadow* of the live
    value: the frontend writes it at the moment it clears Steam's per-app
    entry, precisely so the choice survives that clear. So whenever a live
    per-app entry DOES exist, it is necessarily at least as fresh as the
    shadow — the user just set it in Steam — while the shadow may be
    arbitrarily old. Preferring the shadow meant a stale entry overrode the
    user's live pick with nothing in the log to explain it. Field-observed
    on Limbo: shadow ``GE-Proton11-3`` beat live ``GE-Proton9-26``, so
    switching Proton in Steam's dialog appeared to do nothing at all no
    matter which build was chosen. Reading the live value first makes the
    picker authoritative and removes any dependence on frontend timing.
    """
    path, tool, _source = select_proton_with_source(steam_app_id, store_game_id)
    return path, tool


#: Tiers that are a choice the user made. Steam's global Steam Play setting
#: counts: choosing "Default" there removes it from ``config.vdf``, so a value
#: present is a pick. Only ``default`` (every tier empty) is "nobody chose".
CHOSEN_SOURCES = frozenset({"steam", "saved", "unifideck", "global-default"})


def chosen_proton(
    steam_app_id: str | int | None = None,
    store_game_id: str | None = None,
) -> tuple[str, str] | None:
    """The first Proton chosen for this game as ``(tool, tier)``, unresolved."""

    def _steam() -> str | None:
        return get_steam_compat_tool_override(str(steam_app_id)) if steam_app_id else None

    def _saved() -> str | None:
        return get_saved_proton_tool(store_game_id) if store_game_id else None

    candidates: tuple[tuple[str, Callable[[], str | None]], ...] = (
        ("steam", _steam),
        ("saved", _saved),
        ("unifideck", get_unifideck_proton_tool),
        ("global-default", get_global_default_tool),
    )
    for source, lookup in candidates:
        tool = lookup()
        if tool:
            return tool, source
    return None


def select_proton_with_source(
    steam_app_id: str | None = None,
    store_game_id: str | None = None,
) -> tuple[Path, str, str]:
    """:func:`select_proton_version` plus the tier that picked it.

    The tier is ``steam``, ``saved``, ``unifideck``, ``global-default`` or
    ``default``. A chosen Proton that is missing or incomplete stops the
    launch (``proton_choice.unusable``); it never falls through to another.
    """
    tried: list[str] = []
    choice = chosen_proton(steam_app_id, store_game_id)
    if choice is None:
        path, tool = _default_latest_ge(tried)
        return path, tool, "default"
    tool, source = choice
    chosen_path = _resolve_logged(source, tool, tried)
    if chosen_path is None:
        missing = resolve_proton_path(tool) is None
        raise proton_choice.unusable(tool, source, missing=missing, game_title=store_game_id or "")
    return chosen_path, tool, source


def select_managed_ge_proton() -> tuple[Path, str]:
    """The plugin-managed latest GE-Proton (the tier-5 default in isolation).

    Bypasses the saved / per-app / distro-default tiers to return the
    known-good GE-Proton the plugin installs and validates. Used as the
    recovery Proton when the normally-selected one hangs at runtime —
    e.g. a broken auto-updated Proton-Experimental that wedged install
    warmup (see ``prefix_warmup``). Falls back to Proton Experimental
    only if GE is genuinely unavailable (offline + none installed), same
    as the default tier.
    """
    return _default_latest_ge([])


def _resolve_logged(source: str, tool: str, tried: list[str]) -> Path | None:
    """Record the attempt, resolve + validate the tool, log on success.

    Returns ``None`` when the tool is not installed or resolves to a
    *structurally incomplete* Proton (a truncated or half-extracted install
    whose ``umu-run`` operations would hang); the caller then stops the
    launch rather than hand umu that Proton.
    """
    tried.append(f"{source}:{tool}")
    path = resolve_proton_path(tool)
    if not path:
        return None
    problem = ge_installer.proton_install_problem(path)
    if problem:
        logger.warning(
            "[launcher.proton] %s tool %s resolved to an incomplete "
            "install (%s: %s)",
            source, tool, path.parent, problem,
        )
        return None
    logger.info("[launcher.proton] selected via %s tool: %s", source, tool)
    return path


class _GeDownloadAnnouncer:
    """A ``progress_cb`` that toasts once when a real download starts.

    ``ge_installer`` invokes this per byte chunk, but only when an
    actual download happens (it returns early when GE is already
    installed). We fire a single "downloading Proton" toast on the
    first chunk and record ``fired`` so the caller knows whether to
    also toast "ready". Best-effort — a toast failure never breaks
    Proton selection.
    """

    def __init__(self) -> None:
        self.fired = False

    def __call__(self, _done: int, _total: int) -> None:
        if self.fired:
            return
        self.fired = True
        try:
            from unifideck.launcher.frontend_bridge import launcher_toast
            launcher_toast(
                "toasts.launcher.downloadingProton",
                i18n_title_key="toasts.header.proton",
            )
        except Exception:
            logger.debug("[launcher.proton] GE download toast failed", exc_info=True)


def _announce_ge_ready(tag: str) -> None:
    """Toast that the just-downloaded GE-Proton is ready (best-effort)."""
    try:
        from unifideck.launcher.frontend_bridge import launcher_toast
        launcher_toast(
            "toasts.launcher.protonReadyBody",
            i18n_title_key="toasts.header.proton",
            i18n_params={"version": tag},
        )
    except Exception:
        logger.debug("[launcher.proton] GE ready toast failed", exc_info=True)


def _default_latest_ge(tried: list[str]) -> tuple[Path, str]:
    """Default tier: external GE-Proton, latest GE-Proton online, else Experimental.

    1. External manager — if an externally managed tool (e.g. ProtonPlus
       'Proton-GE Latest') exists, is complete, and is not older than our
       cached GE build, use it as default.
    2. Fast path — if the background installer recorded a latest tag
       (``proton_ge_latest.json``) and it is validly installed, use it
       without touching the network.
    3. Safety net — fetch the newest GE-Proton tag and download/install
       it on demand (bounded; offline returns ``None`` quickly).
    4. Fallback — Proton Experimental (the only fallback by design;
       older local GE versions stay user-selectable via Force Compat).
    """
    external = external_ge.find_external_ge_proton()
    cached = ge_marker.read_cached_latest_tag()
    cached_path = ge_installer.installed_ge_proton_path(cached) if cached else None

    choice = external_ge.choose_ge(external, cached, cached_path)
    if choice is not None:
        if choice.is_external:
            tried.append(f"external-ge:{choice.tool_id}")
            logger.info(
                "[launcher.proton] selected externally managed GE-Proton: %s (%s)",
                choice.tool_id, choice.version or "unknown",
            )
        else:
            tried.append(f"latest-ge-cached:{choice.tool_id}")
            logger.info(
                "[launcher.proton] selected cached latest GE-Proton: %s", choice.tool_id,
            )
        return choice.path, choice.tool_id

    # On-demand download at launch time — the background installer
    # hasn't finished (or never ran). This is otherwise silent, leaving
    # the user staring at a frozen-looking launch while a ~hundreds-of-MB
    # Proton downloads, so toast when a real download starts/finishes.
    # ``progress_cb`` fires only during the actual byte stream, so the
    # toast never appears when GE is already installed (no download).
    announcer = _GeDownloadAnnouncer()
    result = ge_installer.ensure_latest_ge(progress_cb=announcer)
    if result:
        path, tag = result
        tried.append(f"latest-ge:{tag}")
        logger.info("[launcher.proton] selected latest GE-Proton: %s", tag)
        if announcer.fired:  # only when a download actually happened
            _announce_ge_ready(tag)
        return path, tag

    tried.append("fallback:proton_experimental")
    experimental = resolve_proton_path("proton_experimental")
    if experimental:
        logger.info(
            "[launcher.proton] GE-Proton unavailable; "
            "falling back to Proton Experimental",
        )
        return experimental, "proton_experimental"

    raise ProtonUnavailableError(
        "No usable Proton compat tool found",
        context={"tried": tried},
    )
