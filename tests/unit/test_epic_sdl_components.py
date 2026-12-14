"""Optional components of an Epic Selective Downloads title (#550).

A title's non-language extras can outweigh the base game several times over,
so the install modal asks which to take. The choice is saved per title and
read by every install; an update reuses the exact tags legendary recorded,
so it never adds a component the user left out or swaps the language pack.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from unifideck.stores.epic import sdl

_DATA: dict[str, Any] = {
    "__required": {"tags": ["chunk0"], "name": "Core"},
    "high_assets": {"tags": ["chunk_high"], "name": "High Resolution Assets"},
    "mode_b": {"tags": ["chunk_mode"], "name": "Extra Mode"},
    "lang_de": {"tags": ["chunk_de"], "name": "(Language Pack) Deutsch"},
}


@pytest.fixture(autouse=True)
def _choices_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    path = tmp_path / "choices.json"
    monkeypatch.setattr(sdl, "_CHOICES_FILE", str(path))
    return path


def test_component_options_are_the_non_language_extras() -> None:
    assert sdl.component_options(_DATA) == {
        "high_assets": "High Resolution Assets", "mode_b": "Extra Mode",
    }


@pytest.mark.parametrize(("components", "expected"), [
    (None, {"", "chunk0", "chunk_high", "chunk_mode"}),
    ([], {"", "chunk0"}),
    (["mode_b"], {"", "chunk0", "chunk_mode"}),
    (["unknown"], {"", "chunk0"}),
])
def test_only_the_chosen_extras_are_installed(
    components: list[str] | None, expected: set[str],
) -> None:
    assert set(sdl.select_install_tags(_DATA, "en-US", components)) == expected


def test_the_language_pack_is_independent_of_the_components() -> None:
    tags = sdl.select_install_tags(_DATA, "de-DE", [])
    assert "chunk_de" in tags and "chunk_high" not in tags


def test_a_choice_round_trips_and_never_asked_is_none() -> None:
    assert sdl.read_component_choice("App") is None
    sdl.save_component_choice("App", ["high_assets", "high_assets"])
    sdl.save_component_choice("Other", [])
    assert sdl.read_component_choice("App") == ["high_assets"]
    assert sdl.read_component_choice("Other") == []


def test_a_corrupt_choices_file_reads_as_never_asked(_choices_file: Path) -> None:
    _choices_file.write_text("{not json")
    assert sdl.read_component_choice("App") is None
    sdl.save_component_choice("App", ["mode_b"])
    assert sdl.read_component_choice("App") == ["mode_b"]


@pytest.mark.asyncio
async def test_resolution_uses_the_saved_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sdl, "fetch_sdl_data", AsyncMock(return_value=_DATA))
    sdl.save_component_choice("App", [])
    assert set(await sdl.resolve_install_tags("App", "en-US")) == {"", "chunk0"}


@pytest.mark.parametrize(("entry", "expected"), [
    ({"install_tags": ["", "chunk0", "chunk_de"]}, ["", "chunk0", "chunk_de"]),
    ({"install_tags": []}, None),
    ({}, None),
    ({"install_tags": "chunk0"}, None),
])
def test_recorded_install_tags(entry: dict[str, Any], expected: list[str] | None) -> None:
    assert sdl.recorded_install_tags(entry) == expected


@pytest.mark.asyncio
async def test_an_update_reuses_the_recorded_tags() -> None:
    from unifideck.stores.epic.updates import EpicUpdateChecker

    updates = EpicUpdateChecker.__new__(EpicUpdateChecker)
    updates._cli_path = "/legendary"
    updates._size_cache = {}
    updates._library = AsyncMock()
    updates._library.read_installed_map = AsyncMock(return_value={
        "App": {"install_path": "/games/App", "install_tags": ["", "chunk0"]},
    })
    updates._library.invalidate_installed_cache = lambda: None
    installer = AsyncMock()
    installer.install_game = AsyncMock(return_value=AsyncMock(success=True))

    await updates.update_game("App", installer)

    kwargs = installer.install_game.call_args.kwargs
    assert kwargs["install_tags"] == ["", "chunk0"]
    assert kwargs["base_path"] == "/games"
