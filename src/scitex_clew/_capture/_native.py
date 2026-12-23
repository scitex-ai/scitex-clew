#!/usr/bin/env python3
"""Files opened by compiled code: what Python's ``open`` event never shows.

``pandas.read_parquet``, ``pyarrow``, ``h5py``, OpenCV, ``soundfile`` and
``lxml`` open their files in C, C++ or Rust. The audit hook does not see that,
so such an input was missing from the run's record without a word.

Linux can tell. A fanotify group without privileges (kernel 5.13 and later)
reports the opens in a marked directory with the file's name, and gives the
process id only for the listener's own opens: ``0`` stands for every other
process. So this run's opens, from any library and any thread, can be told
from an editor's or another run's. What a child process opens also arrives as
``0`` and stays the matter of :mod:`scitex_clew._capture._children`.

Division of labour
------------------
Every open that Python announces is decided by the audit hook, with its rules
for savers and for clew's own hashing. This module only adds reads that Python
never announced, and files modified by compiled code (``DataFrame.to_parquet``).
A modification counts only for a file that was opened during the run: a log
that the shell redirects the run's output to was opened before it.
To keep the order, the queue is emptied right before Python opens, renames,
removes or truncates a file or starts a child process: what is in the queue
then was opened by compiled code, and its bytes are still there to be hashed.

Limits, all named in ``metadata["capture"]["compiled_code"]``: Linux 5.13 or
later and a file system with file handles are needed; directories made during
the run, renamed during it or outside the project root are not watched; a file
that compiled code both reads and changes is an output only; a file reached
through a symlink is recorded without the link; a project with more than
:data:`MAX_DIRS` directories is watched in part; a file larger than
:data:`MAX_BYTES` is named but not hashed, because these formats are read in
slices and the hash needs the whole file; a file that compiled code renames, or
that is put in place with ``os.link``, is not seen under its new name. A file
opened before the run and changed during it is listed under ``changed_only``: a
redirected log and an output opened too early look the same from here.
``SCITEX_CLEW_NATIVE_CAPTURE=0`` turns it off.
"""

from __future__ import annotations

import ctypes
import errno
import os
import struct
import sys
import threading
from typing import Callable, Iterator

from .._core import getLogger

logger = getLogger("scitex_clew._capture")

__all__ = ["DRAIN_EVENTS", "ENV_VAR", "MAX_BYTES", "MAX_DIRS", "NativeOpenCapture", "OpenWatch"]

ENV_VAR = "SCITEX_CLEW_NATIVE_CAPTURE"
_FALSY = {"0", "false", "no", "off"}
#: Directories watched at most; walking and marking them costs start-up time.
MAX_DIRS = 5_000
#: A larger file that compiled code opened is named, not hashed (about 30 s).
MAX_BYTES = 10 * 1024**3
#: Longest wait at close for another thread that is still hashing.
CLOSE_WAIT_S = 600.0
#: Audit events before which the queue is emptied: the bytes are about to go.
DRAIN_EVENTS = frozenset({"os.rename", "os.remove", "os.truncate"})

#: SQLite's side files and coverage's database: tool state, not run data.
_SIDE_FILES = ("-journal", "-wal", "-shm")
_TOOL_FILES = (".coverage", ".testmondata")

_AT_FDCWD = -100
_INIT_FLAGS = 0x1 | 0x2 | 0x200 | 0x400 | 0x800  # CLOEXEC NONBLOCK FID DIR_FID NAME
_MARK_ADD_ONLYDIR = 0x1 | 0x8
_MODIFY, _OPEN, _Q_OVERFLOW = 0x2, 0x20, 0x4000
_EVENT_ON_CHILD = 0x08000000
_INFO_DFID_NAME = 2
_HEADER = struct.Struct("=IBBHQii")
_MAX_HANDLE = 128


class _FileHandle(ctypes.Structure):
    _fields_ = [
        ("bytes", ctypes.c_uint),
        ("type", ctypes.c_int),
        ("data", ctypes.c_ubyte * _MAX_HANDLE),
    ]


class OpenWatch:
    """The opens and modifications this process makes in a set of directories."""

    def __init__(self):
        if not sys.platform.startswith("linux"):
            raise OSError("needs Linux")
        libc = ctypes.CDLL(None, use_errno=True)
        try:
            self._mark, self._handle_of = libc.fanotify_mark, libc.name_to_handle_at
            init = libc.fanotify_init
        except AttributeError as exc:
            raise OSError(f"the C library has no fanotify ({exc})") from exc
        init.argtypes = [ctypes.c_uint, ctypes.c_uint]
        self._mark.argtypes = [
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_uint64,
            ctypes.c_int,
            ctypes.c_char_p,
        ]
        self._handle_of.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.POINTER(_FileHandle),
            ctypes.POINTER(ctypes.c_int),
            ctypes.c_int,
        ]
        self.fd = init(_INIT_FLAGS, os.O_RDONLY)
        if self.fd < 0:
            raise self._error("fanotify_init")
        self.pid = os.getpid()
        self.overflowed = False
        # Two file systems may give their directories the same handle.
        self._dirs: dict[tuple[int, bytes], dict[bytes, str]] = {}
        self._count = 0

    @staticmethod
    def _error(what: str) -> OSError:
        code = ctypes.get_errno()
        return OSError(code, f"{what}: {os.strerror(code)}")

    def add(self, directory: str) -> None:
        """Watch the files directly in ``directory``; raises OSError."""
        raw = os.fsencode(directory)
        handle, mount = _FileHandle(bytes=_MAX_HANDLE), ctypes.c_int()
        if self._handle_of(_AT_FDCWD, raw, ctypes.byref(handle), ctypes.byref(mount), 0):
            raise self._error("name_to_handle_at")
        mask = _OPEN | _MODIFY | _EVENT_ON_CHILD
        if self._mark(self.fd, _MARK_ADD_ONLYDIR, mask, _AT_FDCWD, raw):
            raise self._error("fanotify_mark")
        fsid = os.statvfs(directory).f_fsid
        key = (handle.type, bytes(handle.data[: handle.bytes]))
        self._dirs.setdefault(key, {})[
            struct.pack("=II", fsid & 0xFFFFFFFF, fsid >> 32 & 0xFFFFFFFF)
        ] = directory
        self._count += 1

    def __len__(self) -> int:
        return self._count

    def drain(self) -> dict[str, int]:
        """``{path: event mask}`` of this process's events since the last call."""
        seen: dict[str, int] = {}
        if self.fd < 0 or os.getpid() != self.pid:
            return seen  # a forked child must not take the parent's events
        while True:
            try:
                buf = os.read(self.fd, 65_536)
            except BlockingIOError:
                return seen
            if not buf:
                return seen
            for mask, pid, info in self._events(buf):
                if mask & _Q_OVERFLOW:
                    self.overflowed = True
                elif pid == self.pid and (path := self._path(info)) is not None:
                    seen[path] = seen.get(path, 0) | mask

    @staticmethod
    def _events(buf: bytes) -> Iterator[tuple[int, int, bytes]]:
        offset = 0
        while offset < len(buf):
            length, _, _, meta, mask, _, pid = _HEADER.unpack_from(buf, offset)
            yield mask, pid, buf[offset + meta : offset + length]
            offset += length

    def _path(self, info: bytes) -> str | None:
        offset = 0
        while offset + 4 <= len(info):
            kind, _, length = struct.unpack_from("=BBH", info, offset)
            if kind == _INFO_DFID_NAME:
                size, handle_type = struct.unpack_from("=Ii", info, offset + 12)
                start = offset + 20
                known = self._dirs.get((handle_type, info[start : start + size]), {})
                if len(known) == 1:
                    (directory,) = known.values()
                else:
                    directory = known.get(info[offset + 4 : offset + 12])
                name = info[start + size : offset + length].split(b"\0", 1)[0]
                if directory is None or name in (b"", b"."):
                    return None
                return os.path.join(directory, os.fsdecode(name))
            offset += length
        return None

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


class NativeOpenCapture:
    """Mixin of :class:`~scitex_clew._capture._run.RunCapture`."""

    def _init_native(self) -> None:
        self._watch: OpenWatch | None = None
        self._announced: set[str] = set()
        self._python_writes: set[str] = set()
        self._opened: set[str] = set()
        self._real_of: dict[str, str | None] = {}
        self._drain_lock = threading.Lock()
        self._drain_thread: int | None = None  # who holds the lock
        self.native_state = "off (the audit hook is not active)"
        self.native_reads: list[str] = []
        self.native_writes: list[str] = []
        self.native_too_large: list[str] = []
        self.native_changed_only: set[str] = set()

    def start_native(self, skip_dir: Callable[[str], bool]) -> None:
        """Watch the project's directories; a refusal is stated, never raised."""
        if os.environ.get(ENV_VAR, "1").strip().lower() in _FALSY:
            self.native_state = f"disabled ({ENV_VAR}=0)"
            return
        watch = None
        try:
            watch = OpenWatch()
            left_out = self._watch_tree(watch, skip_dir)
        except OSError as exc:
            if watch is not None:
                watch.close()
            self.native_state = f"unavailable ({exc.strerror or exc})"
            return
        self._watch = watch
        self.native_state = f"partial ({left_out})" if left_out else "active"

    def _watch_tree(self, watch: OpenWatch, skip_dir: Callable[[str], bool]) -> str:
        """Mark the root and its directories; says what was left out, if any."""
        watch.add(self.root)  # a refusal here is one for the whole project
        tried, refused = 1, 0
        for parent, dirs, _ in os.walk(self.root):
            dirs[:] = sorted(
                d
                for d in dirs
                if not os.path.islink(p := os.path.join(parent, d)) and not skip_dir(p)
            )
            for name in dirs:
                if tried >= MAX_DIRS:  # tried, not marked: the walk must end
                    return f"first {MAX_DIRS} directories"
                tried += 1
                try:
                    watch.add(os.path.join(parent, name))
                except OSError as exc:
                    if exc.errno == errno.ENOSPC:
                        return f"first {len(watch)} directories: the user's limit"
                    refused += 1
        return f"{refused} directories cannot be watched" if refused else ""

    def announce(self, raw, writes: bool = False) -> None:
        """Python is about to open ``raw``: that open is the audit hook's."""
        if self._watch is None or isinstance(raw, int) or os.getpid() != self.pid:
            return
        try:
            real = self._real_in_root(raw)
        except (TypeError, ValueError, OSError):
            return
        if real is None:
            return
        self.drain_native()  # what is queued by now was opened by compiled code
        self._announced.add(real)
        if writes:
            self._python_writes.add(real)

    def _real_in_root(self, raw) -> str | None:
        key = os.path.abspath(os.fsdecode(raw))
        if key not in self._real_of:
            real = os.path.realpath(key)
            inside = real.startswith(self.root + os.sep)
            self._real_of[key] = real if inside else None
        return self._real_of[key]

    def drain_native(self, wait: float = 0.0) -> bool:
        """Record what compiled code opened since the last call.

        False when another thread was still at it after ``wait`` seconds.
        """
        from ._run import _tls

        # One thread at a time; the hashing below opens files itself.
        watch = self._watch
        if watch is None:
            return True
        me = threading.get_ident()
        if self._drain_thread == me:
            return False  # a signal handler inside our own hashing: never wait
        if not self._drain_lock.acquire(blocking=wait > 0, timeout=wait or -1):
            return False
        self._drain_thread = me
        was_busy = getattr(_tls, "busy", False)
        _tls.busy = True
        try:
            for path, mask in watch.drain().items():
                self._on_native(path, mask)
        except Exception as exc:  # noqa: BLE001 - must never break the user's code
            self._fail(f"compiled-code capture: {type(exc).__name__}: {exc}")
        finally:
            _tls.busy = was_busy
            self._drain_thread = None
            self._drain_lock.release()
        return True

    def _on_native(self, path: str, mask: int) -> None:
        # An announcement covers the open it was made for, not a later one by
        # compiled code (the file may have been hashed here before the run read it).
        announced = path in self._announced
        self._announced.discard(path)
        if mask & _OPEN:
            self._opened.add(path)
        name = os.path.basename(path)
        if name.endswith(_SIDE_FILES) or name.startswith(_TOOL_FILES):
            return
        decision = self._decide(path)
        if decision is None or decision[1]:
            return
        real = decision[0]
        if mask & _MODIFY:
            # Python's own writes are the hook's; a file nobody opened during the
            # run was open before it (``run.py > run.log``) and is no output.
            if path in self._python_writes or real in self.writes:
                return
            if path not in self._opened:
                self.native_changed_only.add(real)
            else:
                self._note_write(real)
                self.native_writes.append(real)
            return
        if announced or real in self._read_set or real in self.writes:
            return
        if real in self.tracker._inputs or real in self.tracker._outputs:
            return  # stx.io recorded it
        if not os.path.isfile(real) or real in self.native_too_large:
            return
        if os.path.getsize(real) > MAX_BYTES:
            self.native_too_large.append(real)
            logger.warning(
                "clew: %s was read by compiled code and is NOT recorded as an "
                "input: it is larger than %d GiB. Record it with "
                "clew.record_input if a claim rests on it",
                real,
                MAX_BYTES // 1024**3,
            )
            return
        self._hash_read(real)
        self.native_reads.append(real)

    def finish_native(self) -> None:
        """Take the last events and stop watching."""
        if self._watch is None or os.getpid() != self.pid:
            return  # a forked child has a copy of the lock that nobody releases
        if not self.drain_native(wait=CLOSE_WAIT_S):
            self.native_state = "incomplete (another thread was still hashing)"
            logger.warning(
                "clew: session %s closed while another thread was hashing — some "
                "files read by compiled code may be missing from its record",
                getattr(self.tracker, "session_id", "?"),
            )
        if self._watch.overflowed:
            self.native_state = "incomplete (the kernel dropped events)"
            logger.warning(
                "clew: session %s — this and other programs opened more files in the "
                "project at once than could be noted; some files read by compiled "
                "code may be missing from the record",
                getattr(self.tracker, "session_id", "?"),
            )
        self.stop_native()

    def stop_native(self) -> None:
        """Give the watch back to the system, without recording anything."""
        watch, self._watch = self._watch, None
        if watch is not None and os.getpid() == self.pid:
            watch.close()

    def native_summary(self) -> dict:
        return {
            "state": self.native_state,
            "reads": sorted(self.native_reads),
            "writes": sorted(self.native_writes),
            # A file the run recorded itself (clew.record_input) is not missing.
            "too_large": sorted(
                p for p in self.native_too_large if p not in self.tracker._inputs
            ),
            "changed_only": sorted(self.native_changed_only),
        }


# EOF
