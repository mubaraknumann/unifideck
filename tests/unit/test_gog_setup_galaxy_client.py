from __future__ import annotations

import unifideck.launcher.proton.compat.gog_setup as gog_setup
from unifideck.launcher.proton.compat.gog_setup import scripts


def _recorder(monkeypatch, module, name, result=True):
    calls: list[tuple] = []

    async def fake(*args, **kwargs):
        calls.append((args, kwargs))
        return result

    monkeypatch.setattr(module, name, fake)
    return calls


async def test_apply_galaxy_client_key_writes_the_wrapper_key(monkeypatch) -> None:
    calls = _recorder(monkeypatch, scripts, "run_setup_exe")

    assert await scripts.apply_galaxy_client_key(None) is True

    assert len(calls) == 1
    (plan, exe, args), kwargs = calls[0]
    assert plan is None
    assert exe == "reg.exe"
    assert args == [
        "add",
        "HKLM\\SOFTWARE\\WOW6432Node\\GOG.com\\GalaxyClient\\paths",
        "/v", "client", "/t", "REG_SZ",
        "/d", "C:\\Program Files (x86)\\GOG Galaxy",
        "/f",
    ]
    assert kwargs["store"] == "gog"
    assert kwargs["timeout_s"] == 30


async def test_ensure_galaxy_client_key_writes_marker_once(monkeypatch, tmp_path) -> None:
    calls = _recorder(monkeypatch, gog_setup, "apply_galaxy_client_key")

    await gog_setup._ensure_galaxy_client_key(None, tmp_path)
    await gog_setup._ensure_galaxy_client_key(None, tmp_path)

    assert len(calls) == 1
    assert (tmp_path / gog_setup._GALAXY_KEY_MARKER).is_file()


async def test_ensure_galaxy_client_key_retries_after_failure(monkeypatch, tmp_path) -> None:
    calls = _recorder(monkeypatch, gog_setup, "apply_galaxy_client_key", result=False)

    await gog_setup._ensure_galaxy_client_key(None, tmp_path)
    await gog_setup._ensure_galaxy_client_key(None, tmp_path)

    assert len(calls) == 2
    assert not (tmp_path / gog_setup._GALAXY_KEY_MARKER).exists()
