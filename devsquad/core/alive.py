# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Whether the DevSquad that works on a run is still there.

A run holds a lock of the operating system on a small file beside its record. The system frees it when the process is gone,
however that happened, so nobody has to be asked and no process number can belong to somebody else by now.
"""

import contextlib
import os
import pathlib
import platform
import threading
import time
from typing import Callable, Optional

try:
    import fcntl
except ImportError:         # Windows
    fcntl = None
    import msvcrt

HERE = platform.node()      # written into the file: on another computer, in a synchronised folder, the lock says nothing
FAR = 1 << 20               # Windows locks bytes, and nobody can read those, so it's one far behind the text
_ASKING = threading.Lock()  # Windows knows no shared lock: two who ask at the same time would take each other for the run. This is for one process


def _take(fd: int, only_asking: bool) -> bool:
    """False when somebody else has it. Not fcntl.lockf: that belongs to the process, so asking about a run of our own would free it."""
    try:
        if fcntl:
            fcntl.flock(fd, (fcntl.LOCK_SH if only_asking else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        else:
            os.lseek(fd, FAR, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        return True
    except (BlockingIOError, PermissionError):
        return False


def _close(fd: int) -> None:
    if fcntl is None:           # closing frees it too, but Windows may take its time then
        with contextlib.suppress(OSError):
            os.lseek(fd, FAR, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    os.close(fd)


def hold(path: pathlib.Path) -> Callable[[], None]:
    """Holds the lock until this process is gone, or until the function it returns is called, which also removes the file.
    Where that isn't possible there's no file, and the run goes on without."""
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)      # no program that this one starts inherits it
    except OSError:
        return lambda: None

    def let_go() -> None:
        # On Windows a file that is open can't be removed. Elsewhere it goes first, so that nobody finds it without its lock
        steps = [lambda: os.unlink(path), lambda: _close(fd)]
        for step in steps if fcntl else reversed(steps):
            with contextlib.suppress(OSError):
                step()
    try:
        until = time.monotonic() + 2
        while not _take(fd, only_asking=False):
            if time.monotonic() > until:                        # it's another run's, so it isn't ours to remove either
                os.close(fd)
                return lambda: None
            time.sleep(0.01)                                    # somebody is asking just now
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, HERE.encode())
    except OSError:
        let_go()
        return lambda: None
    if held(path) is not True:                                  # some network disks say yes and keep nothing
        let_go()
        return lambda: None
    return let_go


def held(path: pathlib.Path) -> Optional[bool]:
    """True: the run's process is there. False: it's gone. None: that can't be said, because there's no such file or it's another computer's."""
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return None
    try:
        with _ASKING:
            if not _take(fd, only_asking=True):
                if fcntl:
                    return True
                time.sleep(0.03)        # and this for two: another DevSquad that only asks is done by now
                if not _take(fd, only_asking=True):
                    return True
            os.lseek(fd, 0, os.SEEK_SET)
            return False if os.read(fd, 1000) == HERE.encode() else None
    except OSError:
        return None
    finally:
        _close(fd)
