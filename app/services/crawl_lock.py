"""Cross-process crawl lock (lock file), so the web server and the scheduled
Windows task never crawl at the same time."""

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from app import config

# Legacy or incomplete lock files have no reliable process owner to inspect.
STALE_AFTER_SECONDS = 2 * 60 * 60


def lock_path() -> Path:
    return Path(config.DATA_DIR) / "crawl.lock"


def _read() -> Optional[dict]:
    try:
        value = json.loads(lock_path().read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def _valid_pid(info) -> Optional[int]:
    pid = info.get("pid") if isinstance(info, dict) else None
    # bool is an int subclass; neither bool nor a wrapped Windows DWORD is a PID.
    return pid if type(pid) is int and 0 < pid <= 0xFFFFFFFF else None


def _posix_process_alive(pid: int) -> Optional[bool]:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # Exists, but is owned by another account.
    except (OSError, OverflowError):
        return None
    return True


def _windows_process_alive(pid: int) -> Optional[bool]:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE only.
    if not handle:
        # ERROR_INVALID_PARAMETER means this PID no longer exists. Access denied
        # and other errors cannot prove death, so never steal such a lock.
        return False if ctypes.get_last_error() == 87 else None
    try:
        state = kernel32.WaitForSingleObject(handle, 0)
        if state == 0:  # WAIT_OBJECT_0: the process exited.
            return False
        if state == 0x00000102:  # WAIT_TIMEOUT: the process is running.
            return True
        return None
    finally:
        kernel32.CloseHandle(handle)


def _process_alive(pid: int) -> Optional[bool]:
    return _windows_process_alive(pid) if os.name == "nt" else _posix_process_alive(pid)


def _is_held(stat, info) -> bool:
    pid = _valid_pid(info)
    if pid is not None:
        # A live or inaccessible process is protected regardless of lock age.
        # Reused PIDs are also conservative: an unrelated live process may delay
        # recovery, but cannot cause an active crawl to lose its lock.
        return _process_alive(pid) is not False
    return time.time() - stat.st_mtime < STALE_AFTER_SECONDS


def _identity(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _unlink_unchanged(path, original) -> bool:
    """Avoid removing a replacement written while checking the old owner."""
    try:
        if _identity(path.stat()) != _identity(original):
            return False
        path.unlink()
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def is_locked() -> bool:
    p = lock_path()
    try:
        stat = p.stat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return _is_held(stat, _read())


def acquire(owner: str) -> bool:
    """Creates the lock file atomically. Returns False if another live process holds it."""
    p = lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        original = p.stat()
    except FileNotFoundError:
        original = None
    except OSError:
        return False
    if original is not None:
        if _is_held(original, _read()) or not _unlink_unchanged(p, original):
            return False
    try:
        fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"owner": owner, "pid": os.getpid(), "since": datetime.now().isoformat(timespec="seconds")}, f)
    return True


def release() -> None:
    p = lock_path()
    try:
        original = p.stat()
    except OSError:
        return
    info = _read()
    if _valid_pid(info) != os.getpid():
        return  # Unreadable/in-progress files and other owners are not ours.
    _unlink_unchanged(p, original)


def holder() -> Optional[dict]:
    return _read() if is_locked() else None
