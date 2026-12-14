"""DLC flags and the user's DLC choice for the stores that install DLC (Epic, GOG).

Both CLIs install every owned DLC with ``--with-dlcs``. The install modal's
DLC picker saves which DLC the user wants (:func:`save_dlc_choice`); every
install, repair and update of the game then reads that choice, so an update
never adds a DLC the user left out. A game the user was never asked about
keeps the old behaviour: every owned DLC.
"""
import logging

from unifideck.core.store_capabilities import DLC_PICKER_STORES

from .choices import read_choice, save_choice

logger = logging.getLogger(__name__)
#: ``{"store:game_id": [dlc ids]}``.
_DLC_CHOICES_FILE = "~/.local/share/unifideck/dlc_choices.json"


def get_dlc_flags(store: str, with_dlc: bool = True) -> list[str]:
    """Return the legendary/gogdl DLC flag for ``store``.

    ``with_dlc=True`` → ``--with-dlcs`` (install DLC alongside the base
    game); ``with_dlc=False`` → an explicit ``--skip-dlcs`` (needed
    because, with ``--yes``, merely omitting ``--with-dlcs`` still lets
    the tool auto-install DLC). Empty for stores without DLC support.
    """
    if store.lower() not in DLC_PICKER_STORES:
        return []
    return ["--with-dlcs"] if with_dlc else ["--skip-dlcs"]


def store_supports_dlc(store: str) -> bool:
    """Store supports dlc."""
    return store.lower() in DLC_PICKER_STORES


def read_dlc_choice(store: str, game_id: str) -> list[str] | None:
    """The DLC ids the user picked for a game, or None if never asked."""
    return read_choice(_DLC_CHOICES_FILE, f"{store}:{game_id}")


def save_dlc_choice(store: str, game_id: str, dlc_ids: list[str]) -> None:
    """Record the DLC the user picked for a game."""
    save_choice(_DLC_CHOICES_FILE, f"{store}:{game_id}", dlc_ids)


def gogdl_dlc_flags(game_id: str) -> list[str]:
    """gogdl's DLC flags for ``game_id`` from the saved choice.

    gogdl downloads only the listed DLC when ``--dlcs`` comes with
    ``--with-dlcs``; ``--dlcs`` alone downloads none. An update without
    any DLC flag builds the new manifest without DLC, and gogdl's diff
    against the installed manifest would then remove the DLC files (read
    from gogdl's ``dl/managers/v2.py``), which is why every gogdl install,
    repair and update call takes these.
    """
    chosen = read_dlc_choice("gog", game_id)
    if chosen is None:
        return ["--with-dlcs"]
    if not chosen:
        return ["--skip-dlcs"]
    return ["--with-dlcs", "--dlcs", ",".join(chosen)]
