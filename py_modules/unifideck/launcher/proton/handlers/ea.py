"""EA launch: licence and LSX from a ``maxima-cli`` sidecar, the game under umu.

The game runs exactly like a ``generic.py`` raw-exe launch, so Steam tracks the
real game process (window focus in Gaming Mode, Stop, playtime, cloud sync).
Before it, two EA-only steps:

1. Touchup, when this prefix has not had it for the installed build
   (``launcher/ea/touchup.py``; normally done at the install warmup).
2. ``maxima-cli launch-prepare`` (``launcher/ea/sidecar.py``): requests the
   licence and serves LSX for the whole session; its environment is merged into
   the game's. It is stopped when the game exits, the launch fails, or Steam
   stops the game.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path

from unifideck.launcher.ea import maxima
from unifideck.launcher.ea.build_manifest import launcher_parameters
from unifideck.launcher.ea.fingerprint import (
    confirm_install_date,
    confirmed_date,
    forget_fingerprint,
    pin_install_date,
)
from unifideck.launcher.ea.records import InstallRecord, read_record
from unifideck.launcher.ea.sidecar import DEBUG_MARKER, Sidecar, SidecarError, start_sidecar
from unifideck.launcher.ea.standin import reap_standin, run_standin, wants_standin
from unifideck.launcher.ea.touchup import prepare_prefix
from unifideck.launcher.proton.compat.app_local_crt import ensure_crt_activation_manifest
from unifideck.launcher.proton.infrastructure.core import ProtonLaunchPlan
from unifideck.launcher.proton.infrastructure.game_exit import finish_game_run
from unifideck.launcher.proton.infrastructure.umu_runtime import run_umu_with_retry
from unifideck.launcher.types.errors import (
    DependencyMissingError,
    GameFailedError,
    GameNotFoundError,
    LicenceRefusedError,
    PrefixCorruptedError,
)
from unifideck.utils.config_helpers import read_config_str_cold_start

logger = logging.getLogger(__name__)

#: Maxima refused to send a fingerprint other than the game's first.
_FINGERPRINT_CHANGED = "FINGERPRINT_CHANGED"


async def ea_launch(plan: ProtonLaunchPlan) -> int:
    """Prepare the prefix, start the sidecar, run the game, stop the sidecar."""
    record, cli = await _resolve(plan)
    # Games that bundle a VC++ 2005/2008 runtime but declare no manifest die with R6034.
    await asyncio.to_thread(ensure_crt_activation_manifest, plan.context.exe_path)
    sidecar = await _start_sidecar(plan, record, cli)
    try:
        rc = await _run_game(plan, sidecar, await _manifest_args(plan, record))
    finally:
        await sidecar.stop()
    if rc != 0:
        await _raise_if_licence_refused(plan, sidecar, rc)
    return finish_game_run(plan, rc)


async def _raise_if_licence_refused(plan: ProtonLaunchPlan, sidecar: Sidecar, rc: int) -> None:
    """Name EA's refusal when the game failed after EA refused its licence."""
    refusal = await sidecar.licence_refusal()
    if refusal is None:
        return
    # CG_LIMIT_EXCEEDED: too many activations of this game lately; EA lifts it with time.
    logger.warning("[EA] EA's licence service refused %s while it ran: %s", plan.context.game_id, refusal)
    raise LicenceRefusedError(
        f"EA refused the game licence ({refusal})", refusal=refusal, subprocess_rc=rc,
        context={"store": "ea", "game_id": plan.context.game_id},
    )


async def _resolve(plan: ProtonLaunchPlan) -> tuple[InstallRecord, Path]:
    """The install record and the ``maxima-cli`` to use, or the reason there are none."""
    ctx = plan.context
    record = await asyncio.to_thread(read_record, ctx.game_id)
    if record is None:
        raise GameNotFoundError("no EA install record", context={"store": "ea", "game_id": ctx.game_id})
    cli = maxima.find_cli(ctx.plugin_dir, read_config_str_cold_start(maxima.CLI_OVERRIDE_KEY))
    if cli is None:
        raise DependencyMissingError("maxima-cli not found", context={"store": "ea"})
    return record, cli


async def _start_sidecar(plan: ProtonLaunchPlan, record: InstallRecord, cli: Path) -> Sidecar:
    """Touchup when stale, then ``launch-prepare`` with the game's prefix."""
    ctx, state = plan.context, plan.state
    if not await prepare_prefix(ctx, state):
        raise PrefixCorruptedError("EA Touchup failed", context={"store": "ea", "game_id": ctx.game_id})
    assert state.prefix_path and state.proton_path and state.umu_wrapper  # prepare_prefix checked them
    await asyncio.to_thread(pin_install_date, ctx.game_id, state.prefix_path)
    env = {**plan.env, **maxima.base_env(), **maxima.prefix_env(state.prefix_path, state.proton_path, state.umu_wrapper)}
    try:
        sidecar = await _sidecar_resetting_lost_fingerprint(cli, record, ctx.exe_path, env)
    except SidecarError as e:
        refusal = e.licence_refusal
        if refusal:
            # CG_LIMIT_EXCEEDED: too many activations of this game lately; EA lifts it with time.
            logger.warning("[EA] EA's licence service refused %s: %s", record.offer_id, refusal)
        if refusal:
            raise LicenceRefusedError(
                f"EA refused the game licence ({refusal})", refusal=refusal, subprocess_rc=e.returncode or -1,
                context={"store": "ea", "game_id": ctx.game_id},
            ) from e
        raise GameFailedError(
            "EA licence or LSX unavailable", subprocess_rc=e.returncode or -1,
            context={"store": "ea", "game_id": ctx.game_id, "detail": e.detail[-300:]},
        ) from e
    await asyncio.to_thread(confirm_install_date, ctx.game_id, state.prefix_path)
    return sidecar


async def _sidecar_resetting_lost_fingerprint(
    cli: Path, record: InstallRecord, exe: Path, env: dict[str, str],
) -> Sidecar:
    """``start_sidecar``, once more after a reset when the first fingerprint is lost.

    No install date was ever confirmed for the game (a reinstall by an older
    build, or a prefix recreated before the date was kept), so its first
    fingerprint cannot be rebuilt and Maxima would refuse it forever. Its pin
    is dropped and the current fingerprint sent: EA counts one more PC, once.
    """
    try:
        return await start_sidecar(cli, record.offer_id, exe, env, record.locale)
    except SidecarError as e:
        if e.licence_refusal != _FINGERPRINT_CHANGED:
            raise
        if await asyncio.to_thread(confirmed_date, record):
            raise
        if not await asyncio.to_thread(forget_fingerprint, record, maxima.data_dir()):
            raise
    logger.warning(
        "[EA] %s: its first machine fingerprint was lost with an older install, so the current one is sent; "
        "EA counts one more PC for it", record.game_id,
    )
    return await start_sidecar(cli, record.offer_id, exe, env, record.locale)


async def _manifest_args(plan: ProtonLaunchPlan, record: InstallRecord) -> list[str]:
    """The arguments the build's manifest gives the exe (a DOSBox game's ``-conf``)."""
    exe = plan.context.exe_path
    args = await asyncio.to_thread(launcher_parameters, Path(record.install_path), exe)
    if args:
        logger.info("[EA] %s: starting %s with the build's arguments %s", plan.context.game_id, exe.name, args)
    return args


async def _run_game(plan: ProtonLaunchPlan, sidecar: Sidecar, manifest_args: list[str]) -> int:
    """The game under umu, with the Origin client stand-in beside it when there is one."""
    exe = plan.context.exe_path
    argv = [str(plan.python_bin), str(plan.umu_wrapper), str(exe), *manifest_args, *plan.state.game_args]
    cwd = exe.parent if exe.parent.is_dir() else None
    env = {**plan.env, **sidecar.env}
    if plan.state.prefix_path:
        # Again after the sidecar's own Wine step, so the game sees the same date too.
        await asyncio.to_thread(pin_install_date, plan.context.game_id, plan.state.prefix_path)
    standin_env = dict(env)
    if await asyncio.to_thread((maxima.data_dir() / DEBUG_MARKER).exists):
        # The same switch as the sidecar's debug log: Proton's log of the game, beside it.
        # Never add a web-request trace here: it records sign-in forms in plain text.
        env.update(PROTON_LOG="1", PROTON_LOG_DIR=str(maxima.data_dir()))
    game_done = asyncio.Event()
    standin = None
    wanted = bool(sidecar.origin_standin and plan.state.prefix_path)
    if wanted:
        wanted = await asyncio.to_thread(wants_standin, plan.context.game_id, exe)
    if wanted and sidecar.origin_standin and plan.state.prefix_path:
        standin = asyncio.create_task(run_standin(
            [str(plan.python_bin), str(plan.umu_wrapper), sidecar.origin_standin],
            standin_env, exe.name, plan.state.prefix_path, game_done,
        ))
    elif plan.state.prefix_path:
        # The game may start the client at ClientPath itself and leave it behind.
        standin = asyncio.create_task(reap_standin(exe.name, plan.state.prefix_path, game_done))
    try:
        return await run_umu_with_retry(argv, env=env, cwd=cwd, on_start=plan.on_process_start)
    finally:
        game_done.set()
        if standin is not None:
            standin.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await standin
