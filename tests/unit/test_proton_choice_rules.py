"""A Proton the user chose in Steam is the only one a game runs on.

Measured on the Dec 2026 Steam client: choosing "Default" in a game's
Compatibility dropdown removes its ``CompatToolMapping`` row, and choosing
"Default" in the global Steam Play setting removes row ``"0"``. So a row that
exists is a choice. The rules pinned here: the first chosen tier is used or
the launch stops with an error naming it; only when the game and the global
setting are both "Default" does a game get the managed GE; a failure under a
chosen Proton never switches to GE; and the user sees one toast, not two.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from unifideck.launcher.proton.compat import ge_fallback
from unifideck.launcher.proton.infrastructure import proton_choice, selector
from unifideck.launcher.types.errors import ProtonUnavailableError

_GE = (Path("/compat/GE-Proton11-16/proton"), "GE-Proton11-16")
_EXP = Path("/steam/common/Proton - Experimental/proton")


@pytest.fixture
def toasts(monkeypatch):
    sent = []
    monkeypatch.setattr(
        "unifideck.launcher.frontend_bridge.launcher_toast",
        lambda key, **kw: sent.append((key, kw["i18n_params"]["version"])),
    )
    return sent


@pytest.fixture
def tiers(monkeypatch):
    """Every tier empty ("Default" everywhere) until a test sets one."""
    values = {"steam": None, "saved": None, "unifideck": None, "global": None}
    monkeypatch.setattr(selector, "get_steam_compat_tool_override", lambda _a: values["steam"])
    monkeypatch.setattr(selector, "get_saved_proton_tool", lambda _g: values["saved"])
    monkeypatch.setattr(selector, "get_unifideck_proton_tool", lambda: values["unifideck"])
    monkeypatch.setattr(selector, "get_global_default_tool", lambda: values["global"])
    monkeypatch.setattr(selector, "_default_latest_ge", lambda _tried: _GE)
    installed = {"proton_experimental": _EXP, "GE-Proton11-11-x86_64": Path("/compat/GE-Proton11-11/proton")}
    monkeypatch.setattr(selector, "resolve_proton_path", installed.get)
    monkeypatch.setattr(selector.ge_installer, "proton_install_problem", lambda _p: None)
    return values


def test_default_everywhere_runs_the_managed_ge(tiers):
    assert selector.select_proton_with_source("123", "epic:x") == (*_GE, "default")


def test_the_global_steam_play_choice_is_used_for_a_default_game(tiers):
    tiers["global"] = "proton_experimental"

    assert selector.select_proton_with_source("123", "epic:x") == (_EXP, "proton_experimental", "global-default")
    assert "global-default" in selector.CHOSEN_SOURCES


def test_the_games_own_choice_beats_the_global_one(tiers):
    tiers["steam"] = "GE-Proton11-11-x86_64"
    tiers["global"] = "proton_experimental"

    assert selector.select_proton_with_source("123", "epic:x")[1:] == ("GE-Proton11-11-x86_64", "steam")


def test_an_incomplete_choice_stops_and_says_failed(tiers, toasts, monkeypatch):
    tiers["global"] = "proton_experimental"
    monkeypatch.setattr(selector.ge_installer, "proton_install_problem", lambda _p: "missing toolmanifest.vdf")

    with pytest.raises(ProtonUnavailableError):
        selector.select_proton_with_source("123", "epic:x")
    assert toasts == [(proton_choice.FAILED_KEY, "proton_experimental")]


def test_a_missing_global_choice_stops_and_never_falls_back(tiers, toasts):
    tiers["global"] = "Proton-CachyOS"

    with pytest.raises(ProtonUnavailableError) as err:
        selector.select_proton_with_source("123", "epic:x")
    assert err.value.context["source"] == "global-default"
    assert toasts == [(proton_choice.MISSING_KEY, "Proton-CachyOS")]


async def test_prefix_creation_failure_under_a_choice_never_switches_to_ge(toasts, monkeypatch):
    resolve = MagicMock()
    monkeypatch.setattr(ge_fallback, "_resolve_ge_proton", resolve)
    plan = SimpleNamespace(
        state=SimpleNamespace(proton_chosen=True, proton_tool_id="proton_experimental"),
        context=SimpleNamespace(game_key="gog:1", steam_app_id="123"),
    )

    with pytest.raises(ProtonUnavailableError):
        await ge_fallback.fallback_to_ge_proton(plan, Path("/nonexistent/prefix"))
    resolve.assert_not_called()
    assert toasts == [(proton_choice.FAILED_KEY, "proton_experimental")]


async def test_a_chosen_proton_error_gets_one_toast_not_two(monkeypatch):
    from unifideck.services.launcher import error_toasts

    generic = AsyncMock()
    monkeypatch.setattr(error_toasts, "emit_launcher_error_toast", generic)
    monkeypatch.setattr("unifideck.launcher.frontend_bridge.launcher_toast", lambda *a, **k: None)
    err = proton_choice.unusable("GE-Proton-Gone", "steam", missing=True)
    svc = SimpleNamespace(_launch_history=None)
    ctx = SimpleNamespace(store="gog", game_id="1", game_key="gog:1")

    await error_toasts.handle_launcher_error(svc, ctx, err)

    generic.assert_not_awaited()


def test_decide_proton_marks_a_chosen_proton(monkeypatch):
    from unifideck.launcher import proton as proton_pkg
    from unifideck.launcher.proton import prefix_setup, setup_proton

    monkeypatch.setattr(proton_pkg, "select_proton_with_source", lambda *_a: (_EXP, "proton_experimental", "global-default"))
    monkeypatch.setattr(prefix_setup, "_build_plan", lambda *a, **k: SimpleNamespace(prefix_path=Path("/nonexistent/prefix")))
    monkeypatch.setattr(setup_proton, "choose", lambda _c, _r, sel: (sel[0], sel[1], False))
    monkeypatch.setattr(prefix_setup, "_record_choice", lambda _t: None)
    state = SimpleNamespace(proton_chosen=False)
    ctx = SimpleNamespace(steam_app_id="123", game_key="gog:1")

    prefix_setup._decide_proton(ctx, state, "/usr/bin/python3")

    assert state.proton_chosen is True
