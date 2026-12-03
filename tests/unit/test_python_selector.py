from __future__ import annotations

from pathlib import Path

import pytest

from unifideck.launcher.proton.infrastructure import selector
from unifideck.launcher.types.errors import DependencyMissingError


def test_finds_future_python_version_from_path(tmp_path: Path, monkeypatch) -> None:
    executable = tmp_path / "python3"
    executable.touch()
    monkeypatch.setattr(selector, "PYTHON_CANDIDATES", [])
    monkeypatch.setattr(selector.shutil, "which", lambda _name: str(executable))
    monkeypatch.setattr(
        selector.subprocess,
        "check_output",
        lambda *args, **kwargs: b"3.15",
    )

    assert selector.find_python_3_10_plus() == executable


@pytest.mark.parametrize("version", [b"3.9", b"4.0"])
def test_rejects_unsupported_python_version(
    tmp_path: Path,
    monkeypatch,
    version: bytes,
) -> None:
    executable = tmp_path / "python3"
    executable.touch()
    monkeypatch.setattr(selector, "PYTHON_CANDIDATES", [str(executable)])
    monkeypatch.setattr(selector.shutil, "which", lambda _name: None)
    monkeypatch.setattr(
        selector.subprocess,
        "check_output",
        lambda *args, **kwargs: version,
    )

    with pytest.raises(DependencyMissingError) as error:
        selector.find_python_3_10_plus()

    assert error.value.context["tried"] == [str(executable)]
