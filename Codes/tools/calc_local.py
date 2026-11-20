"""A temporary local copy of a data file for the calculation tool.

The survey folder can be in a OneDrive folder. The calculation reads a copy
of the data file instead. The copy is in the temporary folder of the
account, outside the survey folder, so a sync client never sees it.

Layout of the copies:

    <temporary folder>/gld-calc/<survey>/<pid>-<time>/

The name of the last folder holds the process id of the program and its
start time in UTC (YYYYMMDDHHMMSS). The file owner.json in that folder holds
the process id too. The function sweep reads that file and deletes each
folder whose program no longer runs.

The module uses the standard library only. It writes nothing outside its
base folder. It registers no exit hook, so the caller must call
Session.close when the work ends.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

__all__ = ["BASE_NAME", "Session", "base_folder", "pid_alive", "sweep"]

BASE_NAME = "gld-calc"
OWNER_FILE = "owner.json"

# INVENTED margin: a copy needs the size of the file plus this much free
# space.
FREE_SPACE_MARGIN = 200 * 1024 * 1024

# INVENTED limit: sweep deletes a folder with no readable owner file only
# after this many seconds. A new folder has no owner file for a short time.
UNREADABLE_MAX_AGE = 24 * 60 * 60

# The copy runs again one time when the source changes while the copy reads
# it.
COPY_TRIES = 2

NAME_LIMIT = 80
FALLBACK_NAME = "survey"

_NOT_IN_NAME = re.compile(r"[^A-Za-z0-9_.-]")

# A process id fits in 32 bits. A larger number is never an id.
_MAX_PID = 0x7FFFFFFF
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_ERROR_ACCESS_DENIED = 5
_STILL_ACTIVE = 259


def base_folder() -> Path:
    """The folder that holds all copies of this account."""
    return Path(tempfile.gettempdir()) / BASE_NAME


def pid_alive(pid) -> bool:
    """True when a process with this id exists.

    The check never signals or ends the process.
    """
    if isinstance(pid, bool) or not isinstance(pid, int):
        return False
    # os.kill(0, 0) and os.kill(-1, 0) address a group of processes, so an
    # id of zero or less must not reach it.
    if not 0 < pid <= _MAX_PID:
        return False
    if os.name == "nt":
        return _alive_on_windows(pid)
    try:
        # Signal 0 tests the id only. It sends nothing to the process.
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # The process exists and belongs to another account.
        return True
    except OSError:
        # The system gave no clear answer. Report the process as alive, so
        # that sweep never deletes a folder that is in use.
        return True
    return True


def _alive_on_windows(pid: int) -> bool:
    # WARNING: never call os.kill here. On Windows it ends the process.
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [
        ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.GetExitCodeProcess.restype = ctypes.c_int
    kernel32.GetExitCodeProcess.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

    handle = kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        # Access denied means that the process exists but is protected.
        return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            # The handle opened, so the process exists. The exit code is
            # unknown.
            return True
        # The process object stays in the system while any program holds a
        # handle to it, also after the process ended. The exit code tells
        # the two cases apart. The code 259 means that the process runs.
        return code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _clean_name(survey) -> str:
    """Keep letters, digits, '_', '-' and '.', at most 80 characters."""
    name = _NOT_IN_NAME.sub("", str(survey))[:NAME_LIMIT]
    # A name of dots only would point to the folder above. Windows also
    # drops a dot at the end of a name.
    return name.strip(".") or FALLBACK_NAME


def _is_inside(path: Path, folder: Path) -> bool:
    """True when path is folder, or lies under it, after links resolve."""
    try:
        inner = os.path.normcase(os.path.realpath(path))
        outer = os.path.normcase(os.path.realpath(folder))
        return os.path.commonpath([inner, outer]) == outer
    except ValueError:
        # The two paths are on different drives.
        return False
    except OSError:
        # The answer is unknown. No copy is the safe choice.
        return True


def _delete(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


@dataclass(frozen=True)
class _Copy:
    path: Path
    size: int
    mtime_ns: int


def _is_current(copy: _Copy, seen: os.stat_result) -> bool:
    """True when the copy still matches the source and the file is whole."""
    if (seen.st_size, seen.st_mtime_ns) != (copy.size, copy.mtime_ns):
        return False
    try:
        return copy.path.stat().st_size == copy.size
    except OSError:
        return False


class Session:
    """The copies that one program makes for one survey.

    A session owns one folder. It copies a source file one time and gives
    the same copy back while the file stays as it was.
    """

    def __init__(self, survey, root=None, base=None, pid=None):
        self.survey = _clean_name(survey)
        self.root = None if root is None else Path(root)
        self.base = base_folder() if base is None else Path(base)
        self.pid = os.getpid() if pid is None else pid
        started = datetime.now(timezone.utc)
        self.started = started.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.folder = (self.base / self.survey
                       / f"{self.pid}-{started:%Y%m%d%H%M%S}")
        self._copies: dict[str, _Copy] = {}
        self._count = 1
        # Two threads of one program can ask for the same copy.
        self._lock = threading.RLock()

    def copy_of(self, source) -> Optional[Path]:
        """The path of a local copy of source, or None.

        None means that the caller reads the source in place. A None result
        leaves no part file. The method never changes the source.
        """
        with self._lock:
            try:
                return self._copy_of(Path(source))
            except OSError:
                return None

    def work_folder(self, name) -> Optional[Path]:
        """A new folder with this name inside the session folder, or None.

        The calculation process keeps its job files and its stack file
        there, outside the survey folder. close and sweep delete it with
        the session. None means that the caller uses another folder: the
        session folder could not be made, or the base folder is inside the
        survey folder.
        """
        with self._lock:
            if self.root is not None and _is_inside(self.base, self.root):
                return None
            try:
                self._make_folder()
                folder = self.folder / _clean_name(name)
                folder.mkdir(mode=0o700)
                return folder
            except OSError:
                return None

    def close(self) -> None:
        """Delete the folder of the session. A second call does nothing."""
        with self._lock:
            shutil.rmtree(self.folder, ignore_errors=True)
            try:
                # rmdir removes the survey folder only when it is empty.
                self.folder.parent.rmdir()
            except OSError:
                pass
            self._copies.clear()

    def _copy_of(self, source: Path) -> Optional[Path]:
        try:
            seen = source.stat()
        except (OSError, ValueError):
            return None
        if not stat.S_ISREG(seen.st_mode):
            return None
        key = os.path.normcase(os.path.realpath(source))
        old = self._copies.get(key)
        if old is not None and _is_current(old, seen):
            return old.path
        made = self._make_copy(source, seen)
        if old is not None:
            # The old copy holds old data. Nobody must read it again.
            del self._copies[key]
            _delete(old.path)
        if made is None:
            return None
        self._copies[key] = made
        return made.path

    def _make_copy(self, source: Path,
                   seen: os.stat_result) -> Optional[_Copy]:
        if self.root is not None and _is_inside(self.base, self.root):
            return None
        if self._free_bytes() < seen.st_size + FREE_SPACE_MARGIN:
            return None
        name = f"{self._count}-{source.name}"
        final = self.folder / name
        part = self.folder / (name + ".part")
        try:
            self._make_folder()
            for _ in range(COPY_TRIES):
                before = source.stat()
                shutil.copyfile(source, part)
                after = source.stat()
                if ((before.st_size, before.st_mtime_ns)
                        == (after.st_size, after.st_mtime_ns)):
                    os.replace(part, final)
                    self._count += 1
                    return _Copy(final, before.st_size, before.st_mtime_ns)
            # The source changed during each try.
            return None
        except OSError:
            return None
        finally:
            _delete(part)

    def _make_folder(self) -> None:
        # Mode 0o700 keeps other accounts out of a shared temporary folder.
        # Windows ignores the mode.
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        owner = self.folder / OWNER_FILE
        if owner.is_file():
            return
        # A program that sweeps at the same time never reads half a file.
        part = self.folder / (OWNER_FILE + ".part")
        part.write_text(
            json.dumps({"pid": self.pid, "started": self.started}),
            encoding="utf-8")
        os.replace(part, owner)

    def _free_bytes(self) -> int:
        # disk_usage needs a folder that exists. The base folder does not
        # exist before the first copy, so ask the nearest folder above it.
        folder = self.base
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        try:
            usage = shutil.disk_usage(folder)
        except OSError:
            return 0
        try:
            return int(usage.free)
        except AttributeError:
            return int(usage[2])


def _owner_pid(owner: Path) -> Optional[int]:
    """The process id in an owner file, or None when the file is unusable."""
    try:
        pid = json.loads(owner.read_text(encoding="utf-8"))["pid"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    return pid


def _is_leftover(session: Path, alive: Callable[[int], bool]) -> bool:
    if session.is_symlink() or not session.is_dir():
        return False
    pid = _owner_pid(session / OWNER_FILE)
    if pid is None:
        return time.time() - session.stat().st_mtime > UNREADABLE_MAX_AGE
    try:
        return not alive(pid)
    except Exception:
        # No answer. Keep the folder, because a program can still use it.
        return False


def sweep(base=None,
          alive: Callable[[int], bool] = pid_alive) -> list[Path]:
    """Delete the session folders that no running program owns.

    The function returns the session folders that it deleted. It also
    removes each survey folder that is empty afterwards. It never raises.
    """
    removed: list[Path] = []
    try:
        folder = base_folder() if base is None else Path(base)
        surveys = sorted(folder.iterdir())
    except Exception:
        return removed
    for survey in surveys:
        try:
            if survey.is_symlink() or not survey.is_dir():
                continue
            sessions = sorted(survey.iterdir())
        except Exception:
            continue
        for session in sessions:
            try:
                if _is_leftover(session, alive):
                    shutil.rmtree(session, ignore_errors=True)
                    if not session.exists():
                        removed.append(session)
            except Exception:
                continue
        try:
            survey.rmdir()
        except Exception:
            pass
    return removed
