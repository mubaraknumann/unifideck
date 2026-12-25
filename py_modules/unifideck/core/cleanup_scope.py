"""What "Remove all Unifideck data" keeps, for each choice in its dialog.

The one table both the cleanup (``rpc/mixins/sync_cleanup.py``) and the
read-only preview (``scripts/preview_cleanup.py``) read. The data folder is
swept by exclusion: whatever is not listed here is deleted, so a new state
file is cleaned up by default. A file that indexes a kept game, or that a kept
prefix needs, must be added here or keeping games loses track of them.
"""
from __future__ import annotations

from dataclasses import dataclass

#: Kept unless the user also deletes Proton files and saves.
_SAVES = frozenset({
    "prefixes",
    "saves",
    "save_backups",
    "native-staging",
    "cloud_sync_state.json",
    "cloud_sync_records.json",
    # itch.io web games save in their own browser profile. No store signs in
    # there (``auth/edge_browser/edge.WEB_GAME_PROFILE_DIR``).
    "edge-webgames",
    # Which prefix holds which Ubisoft game, and the wrapper-prefix index.
    "ubisoft_id_map.json",
    "wrapper_prefixes.json",
})

#: Kept only while the games are.
_GAMES = frozenset({
    "games.map",
    # Install records: the only link between a store and its game folders.
    # Resolvers never guess a path, so without them a kept game is an
    # unreachable multi-GB orphan. ``ea`` and ``butler`` also hold a sign-in,
    # which the auth sweep and the store's own sign-out remove.
    "ea",
    "butler",
    "gamevault_installed",
    "battlenet_id_map.json",
    "xbox_pc",
    # What the user chose for those games.
    "dlc_choices.json",
    "battlenet_launch_choice.json",
    "proton_settings.json",
    "playtime.db",
    "playtime.db-wal",
    "playtime.db-shm",
    # Downloaded, hold no user data, needed by the next sign-in.
    "browser",
})

#: Kept whatever the user chooses. They identify this device, not an account.
#: EA and Microsoft count a device that lost them as a new one, and refuse the
#: games once too many are registered (``launcher/ea/fingerprint.py``, I-045).
DEVICE_IDENTITY = frozenset({
    "ea/install_dates.json",
    "ea/maxima/fingerprints.json",
    "xbox_pc/credentials/dev_license",
    "xbox_pc/credentials/device-tokens",
})


@dataclass(frozen=True)
class CleanupScope:
    """The user's answer in the cleanup dialog."""

    delete_games: bool = False
    #: Proton prefixes, local saves and save backups. Only with the games: a
    #: kept game still needs its prefix.
    delete_saves: bool = False

    def __post_init__(self) -> None:
        """Refuse the one combination the dialog cannot produce."""
        if self.delete_saves and not self.delete_games:
            raise ValueError("saves can only be deleted together with the games")

    @property
    def kept_entries(self) -> frozenset[str]:
        """Names directly under the data folder that are left whole."""
        if not self.delete_games:
            return _SAVES | _GAMES
        return frozenset() if self.delete_saves else _SAVES
