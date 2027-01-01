"""Plugin and Unifideck app never run at the same time (``core/active_host``)."""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from unifideck.core import active_host
from unifideck.core.active_host import (
    PLUGIN,
    STANDALONE,
    HostLock,
    choose_host,
    chosen_host,
    plugin_must_step_aside,
)

_MODULES = Path(active_host.__file__).resolve().parents[2]


def _install_standalone() -> None:
    app = active_host.standalone_dir()
    app.mkdir(parents=True)
    (app / "main.py").write_text("")


@pytest.fixture
def other_process(monkeypatch):
    """Another live process that holds the lock as ``host``."""
    started: list[subprocess.Popen] = []

    def hold(host: str) -> subprocess.Popen:
        code = textwrap.dedent(f"""
            import os, sys
            os.environ["UNIFIDECK_HOST"] = {host!r}
            sys.path.insert(0, {str(_MODULES)!r})
            from unifideck.core.active_host import HostLock
            lock = HostLock()
            print(lock.acquire(), flush=True)
            sys.stdin.read()
        """)
        proc = subprocess.Popen(
            [sys.executable, "-c", code],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        )
        started.append(proc)
        assert proc.stdout.readline().strip() == "True"
        return proc

    yield hold
    for proc in started:
        proc.kill()
        proc.communicate()


def test_plugin_runs_when_the_standalone_was_never_installed():
    assert chosen_host() == PLUGIN
    assert plugin_must_step_aside(HostLock()) is False


def test_plugin_steps_aside_for_a_chosen_standalone():
    _install_standalone()
    choose_host(STANDALONE)
    assert plugin_must_step_aside(HostLock()) is True


def test_plugin_runs_again_after_the_standalone_is_deleted():
    choose_host(STANDALONE)
    assert chosen_host() == PLUGIN
    assert plugin_must_step_aside(HostLock()) is False


def test_plugin_steps_aside_while_the_standalone_still_runs(other_process):
    other_process(STANDALONE)
    assert HostLock().holder() == STANDALONE
    assert plugin_must_step_aside(HostLock()) is True


def test_plugin_does_not_step_aside_for_its_own_old_copy(other_process):
    other_process(PLUGIN)
    assert plugin_must_step_aside(HostLock()) is False


def test_lock_is_free_again_when_its_holder_is_killed(other_process):
    proc = other_process(STANDALONE)
    lock = HostLock()
    assert lock.acquire() is False
    proc.kill()
    proc.wait()
    assert lock.holder() is None
    assert lock.acquire() is True
    assert lock.holder() == PLUGIN
    lock.release()


def test_release_lets_the_next_one_in():
    first, second = HostLock(), HostLock()
    assert first.acquire() and first.acquire()
    assert second.acquire() is False
    first.release()
    assert second.acquire() is True
    second.release()


def test_unusable_lock_file_does_not_stop_the_plugin(monkeypatch):
    def broken(self):
        raise OSError("read-only")
    monkeypatch.setattr(HostLock, "acquire", broken)
    assert plugin_must_step_aside(HostLock()) is False


def test_only_the_two_hosts_can_be_chosen():
    with pytest.raises(ValueError, match="other"):
        choose_host("other")


def test_a_plugin_that_steps_aside_starts_nothing(monkeypatch):
    import asyncio

    import main
    from unifideck.bootstrap import boot, teardown

    async def must_not_run(*_args, **_kwargs):
        raise AssertionError("the plugin started while the Unifideck app is active")
    monkeypatch.setattr(boot, "boot_plugin", must_not_run)
    monkeypatch.setattr(teardown, "unload_plugin", must_not_run)
    _install_standalone()
    choose_host(STANDALONE)

    async def go():
        plugin = main.Plugin()
        await plugin._main()
        state = await plugin.get_host_state()
        await plugin._unload()
        return state
    assert asyncio.run(go())["data"] == {"active": False, "host": PLUGIN}
    assert HostLock().holder() is None


def test_a_working_plugin_holds_the_lock_until_it_unloads(monkeypatch):
    import asyncio

    import main
    from unifideck.bootstrap import boot, teardown
    calls = []

    async def started(*_args, **_kwargs):
        calls.append("boot")

    async def unloaded(*_args, **_kwargs):
        calls.append(HostLock().holder())
    monkeypatch.setattr(boot, "boot_plugin", started)
    monkeypatch.setattr(teardown, "unload_plugin", unloaded)

    async def go():
        plugin = main.Plugin()
        await plugin._main()
        await plugin._unload()
    asyncio.run(go())
    assert calls == ["boot", PLUGIN]
    assert HostLock().holder() is None
