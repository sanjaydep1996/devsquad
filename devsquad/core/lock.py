# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""The lock on test runs: generated tests write only in their throwaway copy, and reach nobody.

The operating system holds the lock, so it also covers every program a test starts, and a test can't take it off:
- Linux: Landlock for files (Linux 5.13 or newer). For connections, a private network that holds nothing but the
  run itself, or where that isn't allowed (in containers, on Ubuntu), a filter that refuses network sockets.
- macOS: Seatbelt, through sandbox-exec. Connections to programs on the same computer stay possible there.
- Windows has nothing DevSquad can use without extra software. `probe` says so, and the run's log passes it on.

What it doesn't do: a test can still read your files, change permissions of files you own, and on Linux talk to
programs that listen on a socket file you may use, such as Docker's.

This file also runs on its own, as the small program that puts the lock on and then becomes the test command.
"""

import ctypes
import functools
import json
import os
import struct
import subprocess
import sys
import tempfile
from typing import List, NamedTuple

FAILED = 126                                                # the test command never started


class Lock(NamedTuple):
    kind: str       # "linux", "macos", or "" when this computer can't lock
    network: str    # "private" (own servers work), "none" (no sockets at all), "local" (this computer only), "open"


def wrap(command: List[str], writable: List[str], lock: Lock) -> List[str]:
    """The same command, locked. It may write only in the `writable` folders."""
    return [sys.executable, "-I", os.path.abspath(__file__), json.dumps({"kind": lock.kind, "network": lock.network, "writable": [os.path.realpath(w) for w in writable]}), *command]


@functools.lru_cache(maxsize=None)
def probe() -> Lock:
    """What this computer can do, found out by trying it once."""
    kinds = {"linux": [Lock("linux", "private"), Lock("linux", "none")], "darwin": [Lock("macos", "local")]}.get(sys.platform, [])
    for lock in kinds:
        try:
            if subprocess.run(wrap([sys.executable, "-I", "-c", ""], [tempfile.gettempdir()], lock), capture_output=True, stdin=subprocess.DEVNULL, timeout=20).returncode == 0:
                return lock
        except (OSError, subprocess.SubprocessError):
            continue
    return Lock("", "open")


# ----- Linux -----
WRITE_FILE, TRUNCATE = 1 << 1, 1 << 14
DEVICES = ("/dev/null", "/dev/zero", "/dev/full", "/dev/random", "/dev/urandom", "/dev/tty", "/dev/ptmx")
SHARED = ("/dev/shm", "/dev/pts")                           # memory shared between processes, and terminals of their own
SOCKET_CALL = {"x86_64": (0xC000003E, 41), "aarch64": (0xC00000B7, 198), "riscv64": (0xC00000F3, 198)}
IO_URING_SETUP = 425


def _call(libc, *args) -> int:
    result = libc.syscall(*(ctypes.c_long(a) if isinstance(a, int) else a for a in args))
    if result < 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number))
    return result


def _private_network(libc) -> None:
    """A network of its own, where only 127.0.0.1 exists."""
    import fcntl
    import socket
    uid, gid = os.geteuid(), os.getegid()
    if libc.unshare(0x10000000 | 0x40000000) != 0:          # CLONE_NEWUSER | CLONE_NEWNET
        raise OSError(ctypes.get_errno(), "no private network")
    for name, text in (("setgroups", "deny"), ("uid_map", f"{uid} {uid} 1"), ("gid_map", f"{gid} {gid} 1")):
        with open(f"/proc/self/{name}", "w") as f:
            f.write(text)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        fcntl.ioctl(s, 0x8914, struct.pack("16sH14x", b"lo", 0x1))     # SIOCSIFFLAGS: switch 127.0.0.1 on


def _no_sockets(libc) -> None:
    """Refuses every socket that isn't for programs on this computer, for good."""
    arch, socket_call = SOCKET_CALL[os.uname().machine]
    load, equal, bits, answer = 0x20, 0x15, 0x45, 0x06      # BPF: load a word, jump if equal, jump if any bit is set, return
    allow, refuse, missing = 0x7FFF0000, 0x00050000 | 13, 0x00050000 | 38       # EACCES, ENOSYS
    program = [(load, 0, 0, 4), (equal, 0, 8, arch),        # another kind of processor code: refuse
               (load, 0, 0, 0), (bits, 6, 0, 0x40000000),   # x86's second numbering: refuse
               (equal, 6, 0, IO_URING_SETUP), (equal, 0, 3, socket_call),
               (load, 0, 0, 16), (equal, 1, 0, 1), (equal, 0, 1, 16),           # only AF_UNIX and AF_NETLINK
               (answer, 0, 0, allow), (answer, 0, 0, refuse), (answer, 0, 0, missing)]
    code = b"".join(struct.pack("HBBI", *step) for step in program)
    buffer = ctypes.create_string_buffer(code, len(code))

    class Program(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ushort), ("filter", ctypes.c_void_p)]
    if libc.prctl(22, 2, ctypes.byref(Program(len(program), ctypes.cast(buffer, ctypes.c_void_p).value)), 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "no socket filter")


def _only_write_in(libc, writable: List[str]) -> None:
    version = _call(libc, 444, None, 0, 1)
    rights = sum(1 << b for b in (1, *range(4, 13))) | (1 << 13 if version >= 2 else 0) | (TRUNCATE if version >= 3 else 0)     # write, make, remove, move, cut
    attributes = struct.pack("QQQ", rights, 0, 3)[:8 if version < 4 else 16 if version < 6 else 24]     # 3: no signals and no hidden sockets to programs outside
    ruleset = _call(libc, 444, ctypes.create_string_buffer(attributes, len(attributes)), len(attributes), 0)
    for path in (*writable, *SHARED, *DEVICES):
        try:
            handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            if path in writable:
                raise
            continue
        allowed = rights if os.path.isdir(path) else rights & (WRITE_FILE | TRUNCATE)
        rule = struct.pack("=Qi", allowed, handle)
        _call(libc, 445, ruleset, 1, ctypes.create_string_buffer(rule, len(rule)), 0)
        os.close(handle)
    _call(libc, 446, ruleset, 0)
    os.close(ruleset)


def _lock_linux(network: str, writable: List[str]) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if network == "private":
        _private_network(libc)
    if libc.prctl(38, 1, 0, 0, 0) != 0:                     # no program started from here can gain rights
        raise OSError(ctypes.get_errno(), "no_new_privs")
    _only_write_in(libc, writable)
    if network == "none":
        _no_sockets(libc)


# ----- macOS -----
def _seatbelt(network: str, writable: List[str]) -> str:
    quote = lambda path: '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'
    rules = ["(version 1)", "(allow default)", "(deny file-write*)",
             "(allow file-write* " + " ".join([*(f"(subpath {quote(w)})" for w in writable), *(f'(literal "{d}")' for d in DEVICES), '(literal "/dev/dtracehelper")', '(regex #"^/dev/(ttys|pty|fd/)")']) + ")"]
    if network != "open":
        own = " ".join(f"(subpath {quote(w)})" for w in writable)
        # Not `network*` with `local ip`: that also matches calls to the internet, whose own end isn't fixed yet
        rules += ["(deny network*)", '(allow network-bind (local ip "localhost:*"))', '(allow network-inbound (local ip "localhost:*"))', '(allow network-outbound (remote ip "localhost:*"))',
                  *([f"(allow network* {own})"] if own else [])]
    return "\n".join(rules)


def main(argv: List[str]) -> int:
    spec, command = json.loads(argv[0]), argv[1:]
    try:
        if spec["kind"] == "linux" and sys.platform == "linux":
            _lock_linux(spec["network"], spec["writable"])
        elif spec["kind"] == "macos" and sys.platform == "darwin":
            command = ["/usr/bin/sandbox-exec", "-p", _seatbelt(spec["network"], spec["writable"]), *command]
        else:
            raise OSError(f"this isn't {spec['kind']}")
    except (OSError, KeyError, AttributeError) as e:
        print(f"Not run: the lock for test runs couldn't be put on ({e}).", flush=True)
        return FAILED
    try:
        os.execvp(command[0], command)
    except OSError as e:
        print(f"Not run: '{command[0]}' couldn't be started ({e}).", flush=True)
        return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
