"""infrastructure/proton_choice.py — a Proton the user chose is never replaced.

The user chooses a game's Proton in Steam: the game's own Compatibility
setting, or the global Steam Play setting for every game left on "Default".
The launcher uses that choice or stops. It never falls back to another
Proton and never rewrites the choice. Only when the game and the global
setting are both on "Default" does a game get the managed GE.

Each failure here tells the user which Proton failed, through a toast, and
returns the error that stops the launch. The error carries ``toasted`` so
the launch-error handler does not add its generic toast on top. Stdlib only: this runs in the
out-of-process launcher.
"""
from __future__ import annotations

import logging

from unifideck.launcher.types.errors import ProtonUnavailableError

logger = logging.getLogger(__name__)

MISSING_KEY = "toasts.launcher.chosenProtonMissing"
FAILED_KEY = "toasts.launcher.chosenProtonFailed"


def _toast(key: str, tool: str, game_title: str) -> None:
    try:
        from unifideck.launcher.frontend_bridge import launcher_toast

        launcher_toast(
            key,
            i18n_title_key="toasts.header.proton",
            i18n_params={"version": tool},
            game_title=game_title,
            severity="error",
        )
    except Exception:
        logger.debug("[proton_choice] toast for %s failed", tool, exc_info=True)


def unusable(tool: str, source: str, *, missing: bool, game_title: str = "") -> ProtonUnavailableError:
    """The chosen ``tool`` is not installed (``missing``) or is incomplete."""
    state = "not installed" if missing else "incomplete"
    logger.error(
        "[proton_choice] chosen Proton %s (%s setting) is %s; not falling back to "
        "another Proton", tool, source, state,
    )
    _toast(MISSING_KEY if missing else FAILED_KEY, tool, game_title)
    return ProtonUnavailableError(
        f"chosen Proton {tool} is {state}",
        context={"tool": tool, "source": source, "reason": state, "toasted": True},
    )


def setup_failed(tool: str, step: str, game_title: str = "") -> ProtonUnavailableError:
    """The chosen ``tool`` could not set up the game's prefix (``step`` failed)."""
    logger.error(
        "[proton_choice] chosen Proton %s failed %s; not switching to another "
        "Proton and not changing the game's setting", tool, step,
    )
    _toast(FAILED_KEY, tool, game_title)
    return ProtonUnavailableError(
        f"chosen Proton {tool} failed {step}",
        context={"tool": tool, "reason": step, "toasted": True},
    )
