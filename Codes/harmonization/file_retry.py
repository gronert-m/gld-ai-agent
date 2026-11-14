"""Try a file replace, link, rename or removal again when Windows refuses it.

On Windows, os.replace, os.link, os.rename and os.unlink raise
PermissionError while another program holds the file. OneDrive and
antivirus programs do this for a short time after a file changes, and the
survey folders are synced by OneDrive. The helpers here try the operation
again after short waits (5 seconds in total). Then they raise
FileHeldError. Its message names the file and the action, and never holds
a data value.

CHANGED (2026-10-20, held folder): ``rename`` says "move" in its message.
It said "create", which is wrong for the folder move of a fresh run. The
payload publish still says "create" (action="create"). ``holders`` asks the
Windows Restart Manager which programs hold a file below a folder, so the
fresh run can name them. Owner, 2026-10-20: "Yes do this".
"""
from __future__ import annotations

import os
from pathlib import Path
import threading
import time
from typing import Any, Callable

# The waits between the tries, in seconds (5 seconds in total).
WAITS = (0.1, 0.2, 0.4, 0.8, 1.5, 2.0)
sleep = time.sleep


class FileHeldError(PermissionError):
    """The system still refused a file operation after the last try."""


def _retry(operation: Callable[[], Any], action: str, path: Any) -> None:
    for wait in (*WAITS, None):
        try:
            operation()
            return
        except PermissionError as error:
            if wait is None:
                system = "Windows" if os.name == "nt" else "The system"
                raise FileHeldError(
                    f"{system} would not let the run {action} {Path(path).name}. "
                    "OneDrive or an antivirus may be holding it. "
                    "Run the same command again."
                ) from error
            sleep(wait)


def replace(source: Any, target: Any) -> None:
    _retry(lambda: os.replace(source, target), "replace", target)


def link(source: Any, target: Any) -> None:
    _retry(lambda: os.link(source, target), "create", target)


def rename(source: Any, target: Any, *, action: str = "move") -> None:
    _retry(lambda: os.rename(source, target), action, target)


# Added (2026-11-14, sections in parallel). Agents of a parallel run append
# to the same files from more than one thread. One write at a time keeps
# each line whole.
_APPEND_LOCK = threading.Lock()


def append(path: Any, text: str) -> None:
    """Append ``text`` to a file. The open tries again after the short
    waits, as the replace does.

    Added (2026-10-03, hotfix): the request log of a session. The owner's
    correction of 2026-10-03: "Retry the request-log append with the same
    file retry as _atomic_json (OneDrive locks)." Only the open tries
    again, so a line is never written twice."""
    with _APPEND_LOCK:
        opened: list[Any] = []
        _retry(lambda: opened.append(
            open(path, "a", encoding="utf-8", newline="\n")), "append to", path)
        with opened[0] as handle:
            handle.write(text)


def remove(path: Any) -> None:
    """Remove a temporary file. A file that the system keeps stays in
    place, because a failed cleanup must never fail the run."""
    try:
        _retry(lambda: os.unlink(path), "remove", path)
    except OSError:
        pass


# The most files that ``holders`` gives to the Restart Manager, so a big
# folder does not make a long call.
HOLDER_FILES = 2000
# The Restart Manager codes (winerror.h) and its name limits (RestartManager.h).
_ERROR_MORE_DATA = 234
_APP_NAME = 256
_SERVICE_NAME = 64
_SESSION_KEY = 33


def _on_windows() -> bool:
    return os.name == "nt"


def holders(folder: Any) -> list[str]:
    """The names of the programs that hold a file below ``folder``, as the
    Windows Restart Manager gives them (for example "Microsoft Excel").

    The list is empty on a system that is not Windows, for a folder with no
    file, and when a call fails. It never raises. It reads only the names of
    the files, never their content.

    Added (2026-10-20, held folder). Owner, 2026-10-19: "maybe say, please
    close VS Code or Notepad, which could hold... this information that
    would block it... Before suggesting that, please make sure". The names
    come from Windows, so the advice is checked and not a guess."""
    if not _on_windows():
        return []
    try:
        root = Path(folder)
        files: list[str] = []
        for path in ([root] if root.is_file() else sorted(root.rglob("*"))):
            if path.is_file():
                files.append(str(path))
                if len(files) >= HOLDER_FILES:
                    break
        return _restart_manager(files) if files else []
    except Exception:  # noqa: BLE001 - no name is the safe answer
        return []


def _restart_manager(files: list[str]) -> list[str]:
    """The Restart Manager calls of ``holders``. Windows only."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    class FileTime(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

    class UniqueProcess(ctypes.Structure):
        _fields_ = [("process_id", wintypes.DWORD), ("start_time", FileTime)]

    class ProcessInfo(ctypes.Structure):
        _fields_ = [("process", UniqueProcess),
                    ("app_name", ctypes.c_wchar * _APP_NAME),
                    ("service_name", ctypes.c_wchar * _SERVICE_NAME),
                    ("app_type", ctypes.c_int),
                    ("app_status", wintypes.ULONG),
                    ("session_id", wintypes.DWORD),
                    ("restartable", wintypes.BOOL)]

    manager = ctypes.WinDLL("rstrtmgr")
    start = manager.RmStartSession
    start.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
                      ctypes.c_wchar_p]
    start.restype = wintypes.DWORD
    register = manager.RmRegisterResources
    register.argtypes = [wintypes.DWORD, wintypes.UINT,
                         ctypes.POINTER(wintypes.LPCWSTR), wintypes.UINT,
                         ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p]
    register.restype = wintypes.DWORD
    get_list = manager.RmGetList
    get_list.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.UINT),
                         ctypes.POINTER(wintypes.UINT),
                         ctypes.POINTER(ProcessInfo),
                         ctypes.POINTER(wintypes.DWORD)]
    get_list.restype = wintypes.DWORD
    end = manager.RmEndSession
    end.argtypes = [wintypes.DWORD]
    end.restype = wintypes.DWORD

    session = wintypes.DWORD(0)
    key = ctypes.create_unicode_buffer(_SESSION_KEY)
    if start(ctypes.byref(session), 0, key) != 0:
        return []
    try:
        names = (wintypes.LPCWSTR * len(files))(*files)
        if register(session, len(files), names, 0, None, 0, None) != 0:
            return []
        needed = wintypes.UINT(0)
        count = wintypes.UINT(0)
        reasons = wintypes.DWORD(0)
        result = get_list(session, ctypes.byref(needed), ctypes.byref(count),
                          None, ctypes.byref(reasons))
        for _try in range(3):
            if result != _ERROR_MORE_DATA:
                return []
            count = wintypes.UINT(needed.value)
            found = (ProcessInfo * max(needed.value, 1))()
            result = get_list(session, ctypes.byref(needed), ctypes.byref(count),
                              found, ctypes.byref(reasons))
            if result == 0:
                return sorted({found[index].app_name.strip()
                               for index in range(count.value)
                               if found[index].app_name.strip()})
        return []
    finally:
        end(session)
