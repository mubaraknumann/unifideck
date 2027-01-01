"""GOG's ``cloudStorage.enabled`` flag decides whether a game is synced."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from unifideck.services.cloud_save import gog_cloud_api, gog_support, support
from unifideck.services.cloud_save.gog_strategy import GOGCloudSaveStrategy


class _Gog:
    """Stands in for GOG: a fixed answer and a count of how often it is asked."""

    def __init__(self, answer: bool | None) -> None:
        self.answer, self.asked = answer, 0

    def __call__(self, game_id: str) -> bool | None:
        self.asked += 1
        return self.answer


def _gog(monkeypatch: pytest.MonkeyPatch, answer: bool | None) -> _Gog:
    gog = _Gog(answer)
    monkeypatch.setattr(gog_support, "_ask_gog", gog)
    return gog


@pytest.mark.parametrize(("config", "expected"), [
    ({"content": {"Windows": {"cloudStorage": {"enabled": False}}}}, False),
    ({"content": {"Windows": {"cloudStorage": {"enabled": True}}}}, True),
    ({"content": {"Windows": {"cloudStorage": {}}}}, None),
    ({"content": {}}, None),
    ([], None),
])
def test_only_an_explicit_flag_is_an_answer(monkeypatch, config, expected) -> None:
    monkeypatch.setattr(gog_cloud_api, "http_json", lambda url: config)
    assert gog_cloud_api.fetch_gog_cloud_enabled("cid") is expected


@pytest.mark.parametrize("answer", [True, False])
def test_the_answer_is_asked_once(tmp_path: Path, monkeypatch, answer: bool) -> None:
    gog, path = _gog(monkeypatch, answer), tmp_path / "s.json"
    assert gog_support.check_support(path, "1") is answer
    assert gog_support.check_support(path, "1") is answer
    assert gog.asked == 1
    assert gog_support.known_support(path, "1") is answer


def test_no_answer_is_not_remembered(tmp_path: Path, monkeypatch) -> None:
    gog, path = _gog(monkeypatch, None), tmp_path / "s.json"
    assert gog_support.check_support(path, "1") is None
    assert gog_support.check_support(path, "1") is None
    assert gog.asked == 2
    assert not path.exists()


def test_an_old_no_is_asked_again_and_survives_being_offline(
    tmp_path: Path, monkeypatch,
) -> None:
    path = tmp_path / "s.json"
    old = time.time() - 8 * 24 * 3600
    path.write_text(json.dumps({"1": {"enabled": False, "checked": old}}))
    _gog(monkeypatch, None)
    assert gog_support.check_support(path, "1") is False
    _gog(monkeypatch, True)
    assert gog_support.check_support(path, "1") is True


@pytest.mark.asyncio
async def test_a_game_without_cloud_saves_is_not_synced(tmp_path: Path, monkeypatch) -> None:
    _gog(monkeypatch, False)
    strategy = GOGCloudSaveStrategy(str(tmp_path / "saves"))
    monkeypatch.setattr(strategy, "get_local_save_dir", lambda game_id: str(tmp_path / "s"))

    async def _never(*args: object, **kw: object) -> bool:
        raise AssertionError("synced")

    for name in ("_do_sync_down", "_do_sync_up", "_fetch_cloud_info"):
        monkeypatch.setattr(strategy, name, _never)
    assert await strategy.sync_down("1") is True
    assert await strategy.sync_up("1", auto=True) is True
    assert await strategy.get_cloud_save_info("1") == {"has_saves": False, "timestamp": 0.0}


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [True, None])
async def test_a_supported_or_unknown_game_is_still_synced(
    tmp_path: Path, monkeypatch, answer: bool | None,
) -> None:
    _gog(monkeypatch, answer)
    strategy = GOGCloudSaveStrategy(str(tmp_path / "saves"))
    assert await strategy._nothing_to_sync("1") is False


@pytest.mark.asyncio
async def test_a_known_save_location_needs_no_request(tmp_path: Path, monkeypatch) -> None:
    gog = _gog(monkeypatch, False)
    strategy = GOGCloudSaveStrategy(str(tmp_path / "saves"))
    strategy._write_cached_save_dir("1", "/s", "saves", [("/s", "saves"), ("/t", "__default")])
    assert await strategy._nothing_to_sync("1") is False
    assert gog.asked == 0


def test_the_game_page_uses_the_remembered_answer(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(support, "_DATA_DIR", str(tmp_path))
    catalog = {"cloud": {"gog": True}}
    assert support.resolve_cloud_support("gog", "1", catalog) is True
    _gog(monkeypatch, False)
    gog_support.check_support(tmp_path / gog_support.SUPPORT_FILE, "1")
    assert support.resolve_cloud_support("gog", "1", catalog) is False
