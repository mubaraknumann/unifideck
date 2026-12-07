"""services/proton_service.py — Proton provisioning for non-Steam games.

One responsibility: on plugin load (``start``), keep a usable GE-Proton
on disk without blocking any launch. Normally that means background-
installing the *latest* release (``ge_installer.ensure_latest_ge``).
When an external manager (ProtonPlus and friends) already keeps a
sufficiently fresh GE-Proton, the download is skipped and the user is
told once if theirs has fallen behind. Best-effort — offline/failure
leaves the launcher to fall back to Proton Experimental at launch time.

Two rules govern that, and they answer different questions: what we
*launch* with is ``external_ge.choose_ge`` (prefer the newer), while
whether we still keep our own copy as ``ge_fallback``'s recovery floor
is ``external_ge.is_ge_sufficiently_fresh`` (a tolerance).

After that, the same task audits every GE-Proton tree something uses
against the official release (``ge_repair``) and replaces a damaged one.
A tree can pass every structural check with its Windows DLLs replaced,
and then every game on it fails within seconds.

This service used to have a second job: forcing a per-store compat tool
into Steam's ``config.vdf`` on ``GAME_INSTALLED``. That path was removed
because it could never run, for four independent reasons — the event had
no live emitter, its payload key (``game_id``) did not match what the
handler read (``app_id``), the per-store tool table was empty for every
store by design, and in the plugin the path was pointed at
``localconfig.vdf`` while ``CompatToolMapping`` lives in
``config/config.vdf``. Proton selection belongs to the launcher
(``launcher/proton/``), which picks the latest GE-Proton and clears
Force-Compat before ``RunGame``; forcing a tool here would pin every
game to it and defeat that policy. ``ProtonToolsManager`` in
``compatibility/proton_helpers.py`` remains the one live
``CompatToolMapping`` writer.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from unifideck.event_bus.event_bus import EventBus
    from unifideck.launcher.proton.infrastructure import ge_repair

logger = logging.getLogger(__name__)


class ProtonService:
    """Keeps the latest GE-Proton installed for the launcher to pick up."""

    def __init__(self, bus: EventBus) -> None:
        """Store refs. No bus subscriptions — this service only emits."""
        self._bus = bus
        self._ge_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Background-install the latest GE-Proton on plugin load.

        Non-blocking: the (potentially large) GitHub fetch + extract
        runs off the event loop via ``ge_installer.ensure_latest_ge``
        so booting and game launches are never gated on it. Failures
        (offline / GitHub down) are swallowed — the launcher falls
        back to Proton Experimental at launch time. The task reference
        is retained so it isn't garbage-collected mid-flight.
        """
        self._ge_task = asyncio.create_task(self._maintain_ge())

    async def _maintain_ge(self) -> None:
        """Install the latest GE, audit the GE trees in use, then prune old ones."""
        await self._ensure_latest_ge()
        await self._audit_in_use_ges()
        await self._prune_old_ges()

    async def _prune_old_ges(self) -> None:
        """Record every game's Proton choice, then remove old GE versions we installed.

        The rules live in ``ge_prune``; a game's own Compatibility choice
        always keeps its Proton.
        """
        try:
            from unifideck.core import compat_tool_bridge
            from unifideck.launcher.proton.infrastructure import (
                ge_prune,
                ge_selection_ledger,
                selector,
            )

            mapped = await asyncio.to_thread(selector.steam_mapped_tools)
            await asyncio.to_thread(ge_selection_ledger.stamp, mapped)
            removed = await asyncio.to_thread(ge_prune.prune_old_ges)
            if removed:
                await asyncio.to_thread(compat_tool_bridge.prune_dead_links)
        except Exception:
            logger.exception("[ProtonService] removing old GE-Proton versions failed")

    async def _audit_in_use_ges(self) -> None:
        """Re-download any in-use GE-Proton whose files no longer match GE's release.

        Sequential and off the event loop: each audit hashes a ~1.6 GB tree
        (~4-8 s) and a repair downloads ~600 MB. A tree with no manifest yet
        gets one download to build it. Never deletes a Proton; only our own
        download leftovers are swept afterwards. Old versions are
        ``_prune_old_ges``'s job.
        """
        try:
            from unifideck.launcher.proton.infrastructure import ge_repair

            loop = asyncio.get_running_loop()

            def _announce(tag: str, _problem: str) -> None:
                # Wait for the toast so the "ready" toast can never overtake it.
                sent = asyncio.run_coroutine_threadsafe(
                    self._emit_proton_toast(
                        "toasts.header.proton",
                        "toasts.launcher.attemptingInstall",
                        tag,
                    ),
                    loop,
                )
                with contextlib.suppress(Exception):
                    sent.result(timeout=10)

            for tag in await asyncio.to_thread(ge_repair.ge_trees_in_use):
                result = await asyncio.to_thread(ge_repair.audit_ge, tag, on_repair=_announce)
                await self._report_audit(result)
            await asyncio.to_thread(ge_repair.sweep_stale_staging)
        except Exception:
            logger.exception("[ProtonService] GE-Proton audit failed")

    async def _report_audit(self, result: ge_repair.AuditResult) -> None:
        """Log one audit outcome; toast when a damaged tree was replaced."""
        if result.status == "repaired":
            logger.warning(
                "[ProtonService] repaired %s (was: %s)", result.tag, result.problem,
            )
            await self._emit_proton_toast(
                "toasts.header.proton",
                "toasts.launcher.protonReadyBody",
                result.tag,
            )
        elif result.status == "held":
            # Already re-downloaded once in this plugin version and damaged
            # again: say so instead of downloading on every start.
            logger.error(
                "[ProtonService] %s damaged again after its repair (%s); "
                "not re-downloading, see ge_repairs.json",
                result.tag, result.problem,
            )
            await self._emit_proton_toast(
                "toasts.header.proton",
                "toasts.launcher.protonRepairHeld",
                result.tag,
            )
        elif result.status == "failed":
            logger.error(
                "[ProtonService] %s could not be verified or repaired (%s); "
                "launches route around it if it is damaged",
                result.tag, result.problem,
            )
        else:
            logger.info("[ProtonService] %s audit: %s", result.tag, result.status)

    async def _ensure_latest_ge(self) -> None:
        """Background-install the latest GE-Proton, toasting a new install.

        Stays silent when the latest is already present (the common
        case): the install/ready toasts fire only when a download
        actually happens, so a normal boot is quiet.
        """
        try:
            from unifideck.launcher.proton.infrastructure import (
                external_ge,
                ge_installer,
            )

            tag = await asyncio.to_thread(ge_installer.get_latest_ge_tag)
            external = await asyncio.to_thread(external_ge.find_external_ge_proton)
            if external and await self._external_ge_covers_us(external, tag):
                return

            if not tag:
                logger.info(
                    "[ProtonService] latest GE-Proton unavailable "
                    "(offline?); launcher will use Proton Experimental",
                )
                return
            if await asyncio.to_thread(ge_installer.is_valid_ge_install, tag):
                logger.info("[ProtonService] latest GE-Proton already installed: %s", tag)
                return
            # A download is needed → tell the user it's happening.
            await self._emit_proton_toast(
                "toasts.header.proton",
                "toasts.launcher.attemptingInstall",
                tag,
            )
            result = await asyncio.to_thread(ge_installer.ensure_latest_ge)
        except Exception:
            logger.exception("[ProtonService] background GE-Proton install failed")
            return
        if result:
            _path, installed_tag = result
            logger.info("[ProtonService] latest GE-Proton ready: %s", installed_tag)
            await self._emit_proton_toast(
                "toasts.header.proton",
                "toasts.launcher.protonReadyBody",
                installed_tag,
            )
        else:
            logger.warning(
                "[ProtonService] GE-Proton install failed; "
                "launcher will fall back to Proton Experimental",
            )

    async def _external_ge_covers_us(
        self, external: tuple[Path, str, str], tag: str | None,
    ) -> bool:
        """Handle an externally managed GE. True means skip our download.

        Two separate judgements, deliberately not merged:

        * *Do we warn?* Only when ``choose_ge`` says that tool is the one
          games will actually launch with. Warning about a build we have
          already routed around told the user to go update a manager whose
          Proton we had stopped using.
        * *Do we skip our own download?* Only while the external copy is
          fresh enough to serve as ``ge_fallback``'s recovery floor.
        """
        from unifideck.launcher.proton.infrastructure import (
            external_ge,
            ge_installer,
            ge_marker,
        )

        _path, tool_id, current_ver = external
        logger.info(
            "[ProtonService] Externally managed GE-Proton detected (%s, ver: %s).",
            tool_id, current_ver or "unknown",
        )
        cached = await asyncio.to_thread(ge_marker.read_cached_latest_tag)
        cached_path = (
            await asyncio.to_thread(ge_installer.installed_ge_proton_path, cached)
            if cached else None
        )
        choice = external_ge.choose_ge(external, cached, cached_path)
        in_use = choice is not None and choice.is_external

        if in_use and tag and current_ver and external_ge.is_ge_outdated(current_ver, tag):
            await self._warn_external_outdated(current_ver, tag)

        if tag and current_ver and external_ge.is_ge_sufficiently_fresh(current_ver, tag):
            logger.info(
                "[ProtonService] Externally managed GE-Proton is sufficiently fresh "
                "(%s, latest: %s). Skipping background download.",
                current_ver, tag,
            )
            return True
        return False

    async def _warn_external_outdated(self, current_ver: str, tag: str) -> None:
        """Toast that the external GE has fallen behind — once per release.

        Gated on a marker because ``start()`` runs on every plugin load and
        this branch is reached whenever the external build trails the newest
        release. Without it a user whose tool is a couple of minors behind
        was told so on every single boot, about a version this same function
        had just decided was acceptable to keep. Every other toast in this
        service fires only on a state *change*; this one now does too.

        The marker also records which external build we warned about, so a
        user who updates their manager and later falls behind again is told
        once more rather than silenced forever.
        """
        from unifideck.launcher.proton.infrastructure import ge_marker

        marker = await asyncio.to_thread(ge_marker.read_marker)
        if (
            marker.get("external_warned_tag") == tag
            and marker.get("external_warned_from") == current_ver
        ):
            logger.debug(
                "[ProtonService] external GE outdated (%s < %s); already warned",
                current_ver, tag,
            )
            return
        logger.info(
            "[ProtonService] Externally managed GE-Proton is outdated (%s < %s). Notifying user.",
            current_ver, tag,
        )
        await self._emit_proton_toast(
            "toasts.header.proton",
            "toasts.launcher.externalProtonOutdatedBody",
            tag,
        )
        await asyncio.to_thread(
            ge_marker.update_marker,
            external_warned_tag=tag,
            external_warned_from=current_ver,
        )

    async def _emit_proton_toast(
        self, title_key: str, body_key: str, version: str,
    ) -> None:
        """Best-effort LAUNCHER_STAGE toast for GE-Proton install progress."""
        try:
            from unifideck.launcher.rpc import emit_stage

            await emit_stage(
                self._bus,
                i18n_title_key=title_key,
                i18n_key=body_key,
                game_title="",
                i18n_params={"version": version},
                priority="normal",
            )
        except Exception:
            logger.warning("[ProtonService] proton toast emit failed", exc_info=True)

    async def stop(self) -> None:
        """Cancel the background GE-Proton install if still running."""
        if self._ge_task is not None and not self._ge_task.done():
            self._ge_task.cancel()
