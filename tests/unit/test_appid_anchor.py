"""Shortcut IDs survive the launcher moving (``appid_anchor``)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import vdf

from unifideck.services.shortcut import appid_anchor
from unifideck.services.shortcut.appid_anchor import (
    establish_anchor,
    shortcut_app_id,
)
from unifideck.services.shortcut.games_map import generate_app_id

OLD = "/home/deck/homebrew/plugins/Unifideck/bin/unifideck-launcher"
NEW = "/home/deck/.local/lib/unifideck/bin/unifideck-launcher"
VAR = "/var/home/deck/homebrew/plugins/Unifideck/bin/unifideck-launcher"


def _row(identity: str, *, exe: str = OLD, keyed_on: str = OLD, **extra):
    return {
        "appid": generate_app_id(keyed_on, identity), "AppName": "A game",
        "Exe": f'"{exe}"', "LaunchOptions": identity, **extra,
    }


@pytest.fixture
def steam_file(tmp_path):
    def write(rows: list[dict], name: str = "shortcuts.vdf") -> Path:
        path = tmp_path / name
        path.write_bytes(
            vdf.binary_dumps({"shortcuts": {str(i): r for i, r in enumerate(rows)}}),
        )
        return path
    return write


def _saved() -> dict | None:
    path = appid_anchor._anchor_file()
    return json.loads(path.read_text()) if path.exists() else None


def _restart() -> None:
    """A new process: only what is on disk is known."""
    appid_anchor._loaded.clear()


def test_without_a_saved_anchor_ids_are_what_they_always_were():
    assert shortcut_app_id(OLD, "epic:a") == generate_app_id(OLD, "epic:a")
    assert shortcut_app_id("/x", "epic:a") == generate_app_id("/x", "epic:a")


def test_new_user_gets_no_file(steam_file, tmp_path):
    assert establish_anchor([], OLD) == OLD
    assert establish_anchor([tmp_path / "missing.vdf", steam_file([])], OLD) == OLD
    assert _saved() is None


def test_ids_stay_when_the_launcher_moves(steam_file):
    ids = [f"epic:{i}" for i in range(20)]
    before = [shortcut_app_id(OLD, i) for i in ids]
    establish_anchor([steam_file([_row(i) for i in ids])], OLD)
    _restart()

    # The shortcuts now launch from the new place, with their old IDs.
    moved = steam_file([_row(i, exe=NEW) for i in ids])
    assert establish_anchor([moved], NEW) == OLD
    assert [shortcut_app_id(NEW, i) for i in ids] == before
    _restart()
    assert [shortcut_app_id(NEW, i) for i in ids] == before


def test_the_path_steam_stored_wins_over_the_resolved_one(steam_file):
    rows = [_row(f"gog:{i}", exe=VAR, keyed_on=VAR) for i in range(3)]
    assert establish_anchor([steam_file(rows)], OLD) == VAR
    assert shortcut_app_id(OLD, "gog:1") == rows[1]["appid"]


def test_majority_wins_across_accounts(steam_file):
    one = steam_file([_row("gog:1", exe=NEW, keyed_on=NEW)], "a.vdf")
    two = steam_file([_row(f"gog:{i}") for i in range(2, 6)], "b.vdf")
    assert establish_anchor([one, two], NEW) == OLD
    assert _saved()["verified"] == 4


def test_wrong_saved_anchor_is_corrected_by_steams_file(steam_file, caplog):
    appid_anchor._anchor_file().parent.mkdir(parents=True, exist_ok=True)
    appid_anchor._anchor_file().write_text('{"v": 1, "appid_anchor": "/wrong"}')
    assert establish_anchor([steam_file([_row("epic:a")])], OLD) == OLD
    assert _saved()["appid_anchor"] == OLD
    assert "does not match" in caplog.text


def test_saved_anchor_is_kept_when_nothing_proves_another(steam_file):
    establish_anchor([steam_file([_row("epic:a")])], OLD)
    _restart()
    assert establish_anchor([steam_file([])], NEW) == OLD


@pytest.mark.parametrize("content", ["", "not json", "[]", '{"appid_anchor": 5}'])
def test_damaged_file_falls_back_to_the_launcher(content):
    appid_anchor._anchor_file().parent.mkdir(parents=True, exist_ok=True)
    appid_anchor._anchor_file().write_text(content)
    assert shortcut_app_id(OLD, "epic:a") == generate_app_id(OLD, "epic:a")


def test_other_peoples_and_broken_shortcuts_do_not_count(steam_file):
    rows = [
        {"appid": 5, "AppName": "Mine", "Exe": '"/usr/bin/foo"', "LaunchOptions": "epic:a"},
        {"appid": 6, "AppName": "No id", "Exe": f'"{OLD}"', "LaunchOptions": ""},
        {"AppName": "No appid", "Exe": f'"{OLD}"', "LaunchOptions": "epic:b"},
    ]
    assert establish_anchor([steam_file(rows)], NEW) == NEW
    assert _saved() is None


def test_sign_in_shortcuts_match_on_their_name_in_either_spelling(steam_file):
    row = {
        "appid": generate_app_id(OLD, "Battle.net"), "appname": "Battle.net",
        "exe": f'"{OLD}"',
        "LaunchOptions": "battlenet:bnet-auth UNIFIDECK_BATTLENET_ACTION=auth",
    }
    assert establish_anchor([steam_file([row])], NEW) == OLD


def test_unwritable_folder_still_gives_the_right_ids(steam_file, monkeypatch, caplog):
    def refuse(*_a, **_k):
        raise OSError("read-only")
    monkeypatch.setattr("unifideck.config.config_persistence.atomic_write_json", refuse)
    assert establish_anchor([steam_file([_row("epic:a")])], NEW) == OLD
    assert shortcut_app_id(NEW, "epic:a") == generate_app_id(OLD, "epic:a")
    assert "could not save" in caplog.text


def test_the_app_alone_gives_the_ids_the_plugin_would(steam_file, monkeypatch):
    """Somebody who never had the plugin, and anyone after deleting all data."""
    monkeypatch.setenv("UNIFIDECK_HOST", "standalone")
    plugin = str(Path.home() / "homebrew/plugins/Unifideck/bin/unifideck-launcher")
    assert establish_anchor([], NEW) == plugin
    assert shortcut_app_id(NEW, "gog:1") == generate_app_id(plugin, "gog:1")
    rows = [_row("gog:1", exe=NEW, keyed_on=plugin)]
    assert establish_anchor([steam_file(rows)], NEW) == plugin
    _restart()
    monkeypatch.delenv("UNIFIDECK_HOST")
    assert shortcut_app_id(NEW, "gog:1") == rows[0]["appid"]
