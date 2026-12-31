"""Crawl restarts recover dead owners without stealing active or unknown owners."""

import json
import os
import subprocess
import sys
import time

import pytest

from app import config
from app.services import crawl_lock


@pytest.fixture()
def lock_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return crawl_lock.lock_path()


def _write(path, info, *, old=False):
    path.write_text(json.dumps(info), encoding="utf-8")
    if old:
        stamp = time.time() - crawl_lock.STALE_AFTER_SECONDS - 60
        os.utime(path, (stamp, stamp))


def test_dead_subprocess_owner_is_recovered_immediately(lock_file):
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(timeout=10)
    _write(lock_file, {"pid": process.pid, "owner": "interrupted-service"})

    assert crawl_lock.is_locked() is False
    assert crawl_lock.acquire("restarted-service") is True
    assert crawl_lock.holder()["pid"] == os.getpid()
    crawl_lock.release()
    assert not lock_file.exists()


def test_old_live_subprocess_cannot_be_stolen(lock_file):
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        _write(lock_file, {"pid": process.pid, "owner": "slow-crawl"}, old=True)
        assert crawl_lock.is_locked() is True
        assert crawl_lock.acquire("another-crawl") is False
        crawl_lock.release()
        assert json.loads(lock_file.read_text())["pid"] == process.pid
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.mark.parametrize("old", [False, True])
def test_unknown_process_state_is_always_protected(lock_file, monkeypatch, old):
    _write(lock_file, {"pid": 123456, "owner": "inaccessible"}, old=old)
    monkeypatch.setattr(crawl_lock, "_process_alive", lambda pid: None)
    assert crawl_lock.is_locked() is True
    assert crawl_lock.acquire("replacement") is False


@pytest.mark.parametrize("info", [{}, {"pid": True}, {"pid": 0}, {"pid": -1},
                                  {"pid": "123"}, {"pid": 1.5}, {"pid": 2 ** 40}, [], None])
def test_legacy_and_invalid_pids_keep_age_fallback(lock_file, info):
    _write(lock_file, info)
    assert crawl_lock.is_locked() is True
    crawl_lock.release()
    assert lock_file.exists()
    _write(lock_file, info, old=True)
    assert crawl_lock.is_locked() is False
    assert crawl_lock.acquire("new") is True
    crawl_lock.release()
    assert not lock_file.exists()


@pytest.mark.parametrize("content", ["", "{", "not-json"])
def test_release_preserves_in_progress_or_unreadable_payload(lock_file, content):
    lock_file.write_text(content, encoding="utf-8")
    assert crawl_lock.is_locked() is True
    crawl_lock.release()
    assert lock_file.read_text(encoding="utf-8") == content


def test_release_removes_only_current_process_lock(lock_file):
    _write(lock_file, {"pid": os.getpid(), "owner": "this-process"}, old=True)
    assert crawl_lock.is_locked() is True
    crawl_lock.release()
    assert not lock_file.exists()


def test_stale_owner_replaced_during_probe_is_not_unlinked(lock_file, monkeypatch):
    _write(lock_file, {"pid": 12345, "owner": "dead-owner"})

    def replaced(pid):
        lock_file.unlink()
        _write(lock_file, {"pid": os.getpid(), "owner": "replacement-written-during-probe"})
        return False

    monkeypatch.setattr(crawl_lock, "_process_alive", replaced)
    assert crawl_lock.acquire("contender") is False
    assert json.loads(lock_file.read_text())["owner"] == "replacement-written-during-probe"


def test_release_preserves_replacement_written_during_read(lock_file, monkeypatch):
    _write(lock_file, {"pid": os.getpid(), "owner": "original"})

    def replaced():
        lock_file.unlink()
        _write(lock_file, {"pid": os.getpid(), "owner": "replacement-written-during-release"})
        return {"pid": os.getpid(), "owner": "original"}

    monkeypatch.setattr(crawl_lock, "_read", replaced)
    crawl_lock.release()
    assert json.loads(lock_file.read_text())["owner"] == "replacement-written-during-release"


@pytest.mark.parametrize("error,expected", [(ProcessLookupError(), False),
                                           (PermissionError(), True), (OSError(), None)])
def test_posix_liveness_error_semantics(monkeypatch, error, expected):
    def fail(pid, signal):
        raise error

    monkeypatch.setattr(os, "kill", fail)
    assert crawl_lock._posix_process_alive(12345) is expected


def test_posix_liveness_uses_non_destructive_probe(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "kill", lambda pid, signal: calls.append((pid, signal)))
    assert crawl_lock._posix_process_alive(12345) is True
    assert calls == [(12345, 0)]


class _WindowsCall:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


def _windows_api(monkeypatch, *, handle, state=0, error=0):
    import ctypes
    from types import SimpleNamespace

    calls = []
    api = SimpleNamespace(
        OpenProcess=_WindowsCall(lambda *args: calls.append(("open", *args)) or handle),
        WaitForSingleObject=_WindowsCall(lambda *args: calls.append(("wait", *args)) or state),
        CloseHandle=_WindowsCall(lambda *args: calls.append(("close", *args)) or True))
    monkeypatch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: api, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: error, raising=False)
    return calls


@pytest.mark.parametrize("state,expected", [(0, False), (258, True), (0xFFFFFFFF, None)])
def test_windows_wait_result_closes_handle_and_never_terminates(monkeypatch, state, expected):
    calls = _windows_api(monkeypatch, handle=123, state=state)
    assert crawl_lock._windows_process_alive(9876) is expected
    assert calls == [("open", 0x00100000, False, 9876), ("wait", 123, 0), ("close", 123)]


@pytest.mark.parametrize("error,expected", [(87, False), (5, None), (6, None)])
def test_windows_only_missing_pid_establishes_death(monkeypatch, error, expected):
    calls = _windows_api(monkeypatch, handle=0, error=error)
    assert crawl_lock._windows_process_alive(9876) is expected
    assert calls == [("open", 0x00100000, False, 9876)]
