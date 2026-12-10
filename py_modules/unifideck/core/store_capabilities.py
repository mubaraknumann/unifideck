"""Per-store capability sets — the single source of truth.

Before this module, every per-store capability was a hand-written list in
two languages with nothing linking them. The 2026-08 audit found **sixteen**
such lists in ``src/`` alone, of which exactly one pair was machine-checked
(``CLIENT_STOREFRONTS`` ↔ ``WRAPPER_STORES``, check 9). The failure mode is
quiet in both directions: a store added to the backend only shows no button,
and one added to the frontend only shows a button that raises.

Two of those lists were duplicated inside TypeScript as well —
``CLOUD_SAVE_STORES`` existed in both ``useCloudSaveStatus.ts`` and
``PlayMeta.tsx``, the second with a comment admitting it mirrored the first.

**Why this lives in ``core/``.** The consumers are spread across layers that
cannot import each other. ``rpc/`` is a leaf (``.importlinter``: nothing
inside ``unifideck.*`` may import it), so a set defined in an RPC mixin was
unreachable from ``stores/``; and ``stores/`` sits *below* ``services/``, so
``store_registry`` cannot read ``CloudSaveService``. ``core/`` is the one
place all three can reach. No imports here on purpose — pure data.

**Why not on ``StoreInfo``.** The same reason ``uses_wine`` was removed from
it in audit §3.1: a per-store literal is a second copy that drifts, and the
gate that checks it becomes the only thing keeping it alive. These sets are
injected into the ``get_store_infos`` payload instead, alongside ``available``
and ``client_runs_in_prefix``, so a store cannot declare an answer that
disagrees with the code that implements it.

``supports_cloud_saves`` proved that concretely. It *was* a ``StoreInfo``
field, and only Battle.net ever declared it — as ``False``. Every other store
took the dataclass default, also ``False``, so **the two stores that actually
have cloud saves both advertised that they did not**. Nothing read it, which
is the only reason it never broke anything: wiring the frontend to it would
have hidden cloud saves for GOG and Epic.
"""
from __future__ import annotations

#: Stores with a ``get_game_achievements`` implementation. Display only —
#: unlocking is each store's own concern (GOG via Comet, Epic via the EOS
#: overlay, Xbox via the runtime's Xbox Live session). Consumed by
#: ``rpc/mixins/achievements.py``, the achievement watcher (unlock toasts)
#: and, through the payload, by the game page's achievements section.
ACHIEVEMENT_STORES = frozenset({"gog", "epic", "microsoft", "ea"})

#: Stores with a ``CloudSaveStrategy``. Must equal the keys of
#: ``CloudSaveService._strategies`` — pinned by
#: ``tests/unit/test_store_capabilities.py``, because this set describing a
#: strategy that does not exist is worse than no set at all.
CLOUD_SAVE_STORES = frozenset({"gog", "epic", "ea"})

#: Stores that expose a per-game language list at install time: GOG through
#: ``get_gog_game_languages``, the others through ``get_install_languages``
#: (their store's ``get_install_language_options``). The download worker
#: passes the picked language only to these.
LANGUAGE_PICKER_STORES = frozenset({"gog", "epic", "ea"})

#: Stores whose CLI installs DLC with the base game (``--with-dlcs``), and
#: whose owned DLC the install modal and the game page's DLC button list
#: (``rpc/mixins/install_options.py``). Xbox PC DLC has its own picker.
DLC_PICKER_STORES = frozenset({"epic", "gog"})

#: Stores whose storefront opens in the embedded browser rather than in a
#: vendor client running inside a Wine prefix. The complement of
#: ``WRAPPER_STORES`` among the stores that have a storefront at all; kept as
#: its own set because "has a browser storefront" and "is not a wrapper
#: store" are not the same claim and a future store could be neither.
BROWSER_STOREFRONT_STORES = frozenset({"epic", "gog", "amazon", "microsoft", "itch", "ea"})

#: Stores whose launcher runs the games.map ``exe`` itself (through umu), so an
#: exe override is that column (``rpc/mixins/executable.py``).
EXE_OVERRIDE_DIRECT_STORES = frozenset({"gog", "amazon", "gamevault", "itch", "ea", "romm"})

#: Stores where the user can pick another launch exe ("Change executable…" on
#: the game's menu): the direct-launch stores, plus Epic, whose override is the
#: ``games.<id>.executable`` config key that legendary's ``--override-exe`` reads.
EXE_OVERRIDE_STORES = EXE_OVERRIDE_DIRECT_STORES | {"epic"}

#: Stores whose library lists titles the user can *play* rather than titles
#: the user *bought*. Microsoft's catalog returns every entitled title, Game
#: Pass and owned Play Anywhere alike (``MicrosoftStore.get_library``), and
#: the two cannot be told apart from the payload, so a row from one of
#: these stores must never be described as "owned". Read by the Steam Store
#: ownership ribbon (``core/cross_store_ownership``), which words these rows
#: as "playable" instead. Not a ``capability_flags`` key: no frontend reads it.
SUBSCRIPTION_LIBRARY_STORES = frozenset({"microsoft"})

#: Stores whose install can be paused: the download is killed and re-run
#: later, and the store CLI picks up from the data already on disk (legendary
#: ``.resume``, gogdl ``.gogdl-resume``, maxima ``.maxima-files``, Xodus's
#: journal; nile skips files that verify). itch and GameVault are absent:
#: their cancel path deletes the partial data, so a "pause" would restart
#: from zero. Vendor-client stores are absent: the client owns the download.
PAUSABLE_STORES = frozenset({"epic", "gog", "amazon", "ea", "microsoft"})

#: Stores whose CLI, after a resume, reports progress over the REMAINING work
#: only (legendary's percentage, gogdl's written/total). The download worker
#: re-bases those reports onto where the pause left off.
RESUME_REPORTS_REMAINING_STORES = frozenset({"epic", "gog"})
# Neither set is a ``capability_flags`` key: the backend decides
# (``DownloadItem.can_pause``) and the UI reads the per-item answer.


def capability_flags(store: str) -> dict[str, bool]:
    """The capability booleans for *store*, for the store-info payload.

    Keys are stable wire names the frontend reads; adding one here is the
    whole change on the backend side. Returns ``False`` for every capability
    of an unknown store rather than raising — this feeds a UI payload, and a
    store the sets have not heard of should render without buttons, not fail
    the whole request.
    """
    return {
        "supports_achievements": store in ACHIEVEMENT_STORES,
        "supports_cloud_saves": store in CLOUD_SAVE_STORES,
        "has_language_picker": store in LANGUAGE_PICKER_STORES,
        "has_dlc_picker": store in DLC_PICKER_STORES,
        "has_browser_storefront": store in BROWSER_STOREFRONT_STORES,
        "supports_exe_override": store in EXE_OVERRIDE_STORES,
    }
