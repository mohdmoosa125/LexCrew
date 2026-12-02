"""One lock for everything that rewrites the judgment library.

The index builder (judgments_aws/index.py build) and LexSentinel's maintenance both take this lock, so the two can
never work on the library at the same time. Standard library only; it imports nothing from the rest of the project.

How it works: the lock is held by the operating system on an open file (index/library.lock), not by the file merely
being there. When the holder ends for any reason, even a crash or a power cut, the system lets go of it by itself,
so there is never a left-over lock to clear by hand (a holder that ends normally also removes the file; after a
crash the file stays, unlocked and harmless). The file also says in words who holds it ("what, pid, since"),
for the message the other program shows.

    with LibraryLock(what="index build") as lock:      # raises LibraryBusy when another program holds it
        subprocess.run(command, env={**os.environ, **lock.child_env()})

A program started by the holder with child_env() is let through without taking the lock again: it works under
its parent's lock (LEXCREW_LIBRARY_LOCK_PID names the holder, which must really hold the lock and be an ancestor).

LEXCREW_LIBRARY_LOCK_FILE=<path> points the default lock somewhere else (tests use it; never set it otherwise).
"""
import os
import re
import sys
import time
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent / "library" / "judgments" / "library.lock"
ENV_FILE = "LEXCREW_LIBRARY_LOCK_FILE"
ENV_PID = "LEXCREW_LIBRARY_LOCK_PID"
_BYTE = 1 << 30          # the one byte that is locked: far past the words, so other programs can still read them


class LibraryBusy(Exception):
    """Another program is changing the library right now."""


def default_path():
    return Path(os.environ.get(ENV_FILE) or DEFAULT)


def holder(path=None):
    """What the lock file says about who holds it ('' when it says nothing). Words only: it proves nothing."""
    try:
        with open(path or default_path(), "rb") as handle:
            return handle.read(400).decode("utf-8", "replace").strip()
    except OSError:
        return ""


def _holder_pid(path):
    found = re.search(r"\bpid (\d+)\b", holder(path))
    return int(found.group(1)) if found else None


def _windows_processes():
    """{pid: parent pid} for every running process, and a function giving a process's start time (or None)."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    parents = {}
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)                 # TH32CS_SNAPPROCESS
    if snapshot and snapshot != wintypes.HANDLE(-1).value:
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(Entry)
            more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                parents[entry.th32ProcessID] = entry.th32ParentProcessID
                more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel.CloseHandle(snapshot)

    def started(pid):
        handle = kernel.OpenProcess(0x1000, False, pid)               # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        finally:
            kernel.CloseHandle(handle)

    return parents, started


def _posix_parent(pid):
    try:
        with open(f"/proc/{pid}/stat", "rb") as handle:
            return int(handle.read().rsplit(b")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        pass
    try:
        import subprocess
        out = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout
        return int(out.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def is_ancestor(pid):
    """Is `pid` a running process that started (directly or through others) the current one?"""
    if not pid or pid == os.getpid():
        return False
    if os.name == "nt":
        parents, started = _windows_processes()
        current, seen = os.getpid(), set()
        while current in parents and current not in seen:
            seen.add(current)
            parent = parents[current]
            born, parent_born = started(current), started(parent)
            if born is not None and parent_born is not None and parent_born > born:
                return False                                           # the number was given to a newer program
            if parent == pid:
                return True
            current = parent
        return False
    current, seen = os.getpid(), set()
    while current and current > 1 and current not in seen:
        seen.add(current)
        current = _posix_parent(current)
        if current == pid:
            return True
    return False


class LibraryLock:
    """The library's single-writer lock. Not waited for: if it is held, LibraryBusy is raised at once."""

    def __init__(self, path=None, what=""):
        self.path = Path(path) if path else default_path()
        self.what = what or Path(sys.argv[0] or "python").name
        self.handle, self.inherited, self.owner_pid = None, False, None

    @property
    def held(self):
        return self.handle is not None or self.inherited

    def _lock(self, handle):
        if os.name == "nt":
            import msvcrt
            os.lseek(handle, _BYTE, os.SEEK_SET)
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)                 # fails at once when another handle has it
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(self, handle):
        if os.name == "nt":
            import msvcrt
            os.lseek(handle, _BYTE, os.SEEK_SET)
            msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_UN)

    def _open_and_lock(self):
        """Open the lock file and lock it; OSError when another program has it. The file is removed when the holder
        lets go, so after locking it is checked that this is still the file at that path (a new one may have replaced it)."""
        for _ in range(20):
            handle = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
            try:
                self._lock(handle)
                if os.name == "nt":                                    # Windows cannot remove a file that is open
                    return handle
                mine, there = os.fstat(handle), os.stat(self.path)
                if (mine.st_dev, mine.st_ino) == (there.st_dev, there.st_ino):
                    return handle
            except FileNotFoundError:
                pass
            except OSError:
                os.close(handle)
                raise
            os.close(handle)                                           # locked a file that was just removed: once more
        raise OSError("the lock file kept changing")

    def acquire(self):
        if self.held:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            handle = self._open_and_lock()
        except OSError:
            parent = os.environ.get(ENV_PID, "")
            if parent.isdigit() and int(parent) == _holder_pid(self.path) and is_ancestor(int(parent)):
                self.inherited, self.owner_pid = True, int(parent)     # the program that started this one holds it
                return self
            who = holder(self.path) or "another program"
            raise LibraryBusy(f"the law library is being changed by another program ({who}); "
                              "try again when it has finished") from None
        try:
            os.lseek(handle, 0, os.SEEK_SET)
            os.ftruncate(handle, 0)
            os.write(handle, f"{self.what} pid {os.getpid()} since {time.strftime('%Y-%m-%dT%H:%M:%S')}".encode("utf-8"))
        except OSError:
            pass                                                       # the words are for the message only
        self.handle, self.owner_pid = handle, os.getpid()
        return self

    def release(self):
        handle, self.handle, self.inherited = self.handle, None, False
        if handle is None:
            return
        try:
            try:
                os.ftruncate(handle, 0)
                if os.name != "nt":
                    os.unlink(self.path)                               # while still locked, so no one can be misled
            except OSError:
                pass
            self._unlock(handle)
        except OSError:
            pass
        finally:
            os.close(handle)                                           # closing lets go of the lock in any case
        if os.name == "nt":
            try:
                os.unlink(self.path)                                   # refused if another program has opened it: fine
            except OSError:
                pass

    def child_env(self):
        """Variables for a program this holder starts, so that it works under this lock instead of being refused."""
        return {ENV_PID: str(self.owner_pid)} if self.held and self.owner_pid else {}

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *_):
        self.release()
