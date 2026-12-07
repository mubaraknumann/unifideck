"""One game itch.io will not list uploads for must not fail the whole library.

GitHub #491: a ~1,700-key library held one game whose uploads call answered
``400 /games/950401/uploads: invalid game``. The per-game lookups ran under
one ``gather``, so that single answer made every sync report the library as
unreadable, and the user never got a single itch.io game.
"""
from __future__ import annotations

from typing import Any

import pytest

from unifideck.stores.itch.butlerd import ButlerdError
from unifideck.stores.itch.library import ItchLibraryReader

_PROFILE = {"profiles": [{"id": 42}]}
_BAD = 950401
_WIN_UPLOAD = {"uploads": [{"id": 1, "type": "default", "storage": "hosted",
                            "platforms": {}, "filename": "game-win.zip"}]}


def _game(gid: int, *, tagged: bool = False) -> dict[str, Any]:
    return {"id": gid, "title": f"Game {gid}", "classification": "game", "type": "default",
            "platforms": {"windows": "all"} if tagged else {},
            "coverUrl": "", "url": f"https://dev.itch.io/{gid}"}


class _Daemon:
    """butlerd stand-in: owned keys in pages, uploads failing for one game."""

    def __init__(self, keys: list[dict[str, Any]], bad_error: Exception | None,
                 page: int = 100) -> None:
        self.pages = [keys[i:i + page] for i in range(0, len(keys), page)] or [[]]
        self.bad_error = bad_error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, method: str, params: dict[str, Any] | None = None,
                   **_: Any) -> dict[str, Any]:
        params = params or {}
        self.calls.append((method, params))
        if method == "Profile.List":
            return _PROFILE
        if method == "Fetch.ProfileOwnedKeys":
            index = int(params["cursor"]) if "cursor" in params else 0
            answer: dict[str, Any] = {"items": [{"game": g} for g in self.pages[index]]}
            if index + 1 < len(self.pages):
                answer["nextCursor"] = str(index + 1)
            return answer
        if method == "Fetch.GameUploads":
            if params["gameId"] == _BAD and self.bad_error is not None:
                raise self.bad_error
            return _WIN_UPLOAD
        if method == "Fetch.ProfileBundleOwnerships":
            return {"syncedBundles": 0, "totalBundles": 0}
        return {"items": []}  # collections, bundles, caves

    def upload_lookups(self, game_id: int) -> int:
        return sum(1 for m, p in self.calls
                   if m == "Fetch.GameUploads" and p["gameId"] == game_id)


def _invalid_game() -> ButlerdError:
    return ButlerdError("itch.io API error (400): /games/950401/uploads: invalid game",
                        code=12000, api_status=400)


@pytest.mark.parametrize("status", [400, 404])
async def test_one_invalid_game_leaves_the_rest_of_the_library(status: int) -> None:
    error = ButlerdError(f"itch.io API error ({status})", code=12000, api_status=status)
    daemon = _Daemon([_game(1), _game(_BAD), _game(3), _game(4, tagged=True)], error)
    reader = ItchLibraryReader(daemon)

    games = await reader.get_library()

    assert games is not None
    assert sorted(g.store_game_id for g in games) == ["1", "3", "4"]
    assert reader.key_rejected is False


async def test_an_invalid_game_is_not_asked_again_in_the_same_run() -> None:
    daemon = _Daemon([_game(1), _game(_BAD)], _invalid_game())
    reader = ItchLibraryReader(daemon)

    await reader.get_library()
    await reader.get_library()

    assert daemon.upload_lookups(_BAD) == 1


@pytest.mark.parametrize("error", [
    ButlerdError("itch.io API error (500)", code=12000, api_status=500),
    ButlerdError("butlerd connection lost"),
    TimeoutError("slow"),
])
async def test_a_transient_failure_skips_the_game_and_asks_again_next_read(
    error: Exception,
) -> None:
    daemon = _Daemon([_game(1), _game(_BAD)], error)
    reader = ItchLibraryReader(daemon)

    first = await reader.get_library()
    daemon.bad_error = None
    second = await reader.get_library()

    assert [g.store_game_id for g in first or []] == ["1"]
    assert sorted(g.store_game_id for g in second or []) == ["1", str(_BAD)]
    assert daemon.upload_lookups(_BAD) == 2


async def test_a_403_on_uploads_still_rejects_the_key() -> None:
    error = ButlerdError("api key does not permit this", code=12000, api_status=403)
    daemon = _Daemon([_game(1), _game(_BAD)], error)
    reader = ItchLibraryReader(daemon)

    assert await reader.get_library() is None
    assert reader.key_rejected is True


async def test_a_large_library_with_one_invalid_game_reads_in_full() -> None:
    # The #491 shape: 1,700 keys, about one in eight with no platform tag.
    keys = [_game(gid, tagged=gid % 8 != 0) for gid in range(1, 1701)]
    keys.append(_game(_BAD))
    daemon = _Daemon(keys, _invalid_game())

    games = await ItchLibraryReader(daemon).get_library()

    assert games is not None and len(games) == 1700
    owned_pages = [p for m, p in daemon.calls if m == "Fetch.ProfileOwnedKeys"]
    assert len(owned_pages) == 18
    assert owned_pages[0]["fresh"] is True
    assert all("fresh" not in p for p in owned_pages[1:])
