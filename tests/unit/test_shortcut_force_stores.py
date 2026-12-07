"""A force sync rewrites only the force-fetched stores' shortcuts.

``SYNC_COMPLETE`` always carries the whole library, and the reconcile
used to read one library-wide ``is_force``. So "Sync games" on one store
(a force fetch) rewrote AppName, exe, launch options and tags for every
shortcut in the library. ``force_stores`` narrows the rewrite to the
stores that were actually force-fetched.
"""
from __future__ import annotations

from typing import Any

import pytest

from unifideck.core.types import Game
from unifideck.event_bus.event_bus import EventBus
from unifideck.services.shortcut.service import ShortcutService

_LAUNCHER = "/home/deck/homebrew/plugins/Unifideck/bin/unifideck-launcher"


def _service(tmp_path: Any) -> ShortcutService:
    return ShortcutService(
        EventBus(),
        str(tmp_path / "shortcuts.vdf"),
        str(tmp_path / "games.map"),
        launcher_path=_LAUNCHER,
    )


def _game(store: str) -> Game:
    return Game(app_id=0, store=store, store_game_id="1", title=store)


def _forced_per_game(
    svc: ShortcutService, force: bool | frozenset[str],
) -> dict[str, bool]:
    seen: dict[str, bool] = {}

    def _record(game: Game, *_a: Any, force: bool, **_k: Any) -> str:
        seen[game.store] = force
        return "kept"

    svc._sync_one_game = _record  # type: ignore[method-assign]
    svc._reconcile_phase_sync_games(
        [_game("epic"), _game("gog")], {}, {}, force=force,
    )
    return seen


def test_a_store_set_forces_only_its_games(tmp_path) -> None:
    svc = _service(tmp_path)
    assert _forced_per_game(svc, frozenset({"gog"})) == {
        "epic": False, "gog": True,
    }


def test_a_bool_still_applies_to_every_game(tmp_path) -> None:
    svc = _service(tmp_path)
    assert _forced_per_game(svc, True) == {"epic": True, "gog": True}
    assert _forced_per_game(svc, False) == {"epic": False, "gog": False}


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"force_stores": ["gog"], "is_force": True}, frozenset({"gog"})),
        ({"force_stores": [], "is_force": False}, frozenset()),
        ({"is_force": True}, True),  # a payload from before the key existed
    ],
)
async def test_sync_complete_hands_the_force_stores_to_reconcile(
    tmp_path, payload, expected,
) -> None:
    svc = _service(tmp_path)
    seen: list[Any] = []

    async def _reconcile(_games: Any, *, force: Any, valid_stores: Any) -> dict[str, int]:
        seen.append(force)
        return {"added": 0, "removed": 0, "kept": 0, "reclaimed": 0}

    svc.reconcile = _reconcile  # type: ignore[method-assign]
    await svc._on_sync_complete(
        games=[_game("epic")], stores_synced=["gog"], errors={}, **payload,
    )
    assert seen == [expected]
