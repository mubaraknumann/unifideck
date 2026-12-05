"""Games that need Easy Anti-Cheat Linux v2's host checks.

Keyed by ``store:game_id``. Each game here runs under Proton only on a host
:mod:`.host` finds eligible, so the launcher refuses with a notice elsewhere
and the install flow warns first. Add a game when its developer turns on
EAC Linux v2 for it.

Stdlib only, Python 3.10 safe.
"""
from __future__ import annotations

EAC_V2_GAMES: frozenset[str] = frozenset({
    "epic:Fortnite",
})

#: Epic's setup guide for EAC Linux v2 (Secure Boot, TPM, IOMMU, distros).
SETUP_GUIDE_URL = "https://www.easy.ac/support/articles#linux-setup"


def needs_eac_v2_host(store: str, game_id: str) -> bool:
    """Whether ``store:game_id`` needs an EAC Linux v2 eligible host."""
    return f"{store}:{game_id}" in EAC_V2_GAMES
