# Copied from gld_pipeline/common.py; reconcile at integration (Workstream 5).
#
# Only the small, side-effect-free helpers listed in the WS2 build spec are
# copied here (hashing, atomic writers, JSON/file-record readers). The folder
# name parser GLD_ROOT_RE / identity() is deliberately NOT copied: it only
# matches HARMONIZED names and returns NO MATCH on a master folder such as
# GEO_2024_LFS_V01_M. A new master-aware parser lives in intake.py instead.
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def atomic_text(path: Path, content: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=f".{path.name}.", suffix=".tmp", delete=False,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def atomic_json(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n")


def file_record(path: Path) -> dict[str, str]:
    resolved = Path(path).resolve()
    return {"path": str(resolved), "sha256": sha256_file(resolved)}


def holders_of(path: Path | str) -> list[str]:
    """Friendly names of the programs holding a file open.

    Windows only, through the Restart Manager, the same channel the
    installer uses for "close these programs first". Empty on any
    failure or off Windows, so a caller can always fall back to a
    generic sentence.
    """
    if sys.platform != "win32":
        return []
    try:
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415

        rm = ctypes.WinDLL("Rstrtmgr")

        class _Process(ctypes.Structure):
            _fields_ = [("dwProcessId", wintypes.DWORD),
                        ("ProcessStartTime", wintypes.FILETIME)]

        class _Info(ctypes.Structure):
            _fields_ = [("Process", _Process),
                        ("strAppName", ctypes.c_wchar * 256),
                        ("strServiceShortName", ctypes.c_wchar * 64),
                        ("ApplicationType", wintypes.DWORD),
                        ("AppStatus", wintypes.ULONG),
                        ("TSSessionId", wintypes.DWORD),
                        ("bRestartable", wintypes.BOOL)]

        handle = wintypes.DWORD()
        key = ctypes.create_unicode_buffer(34)
        if rm.RmStartSession(ctypes.byref(handle), 0, key):
            return []
        try:
            files = (ctypes.c_wchar_p * 1)(str(Path(path)))
            if rm.RmRegisterResources(handle, 1, files, 0, None, 0, None):
                return []
            needed = wintypes.DWORD()
            count = wintypes.DWORD(0)
            reason = wintypes.DWORD()
            got = rm.RmGetList(handle, ctypes.byref(needed),
                               ctypes.byref(count), None,
                               ctypes.byref(reason))
            if got != 234 or not needed.value:  # 234 = more data waits
                return []
            infos = (_Info * needed.value)()
            count = wintypes.DWORD(needed.value)
            if rm.RmGetList(handle, ctypes.byref(needed),
                            ctypes.byref(count), infos,
                            ctypes.byref(reason)):
                return []
            return sorted({info.strAppName for info in infos[:count.value]
                           if info.strAppName})
        finally:
            rm.RmEndSession(handle)
    except Exception:
        return []


def locked_file_message(path: Path | str) -> str:
    """The plain sentence for "another process holds this file"."""
    name = Path(path).name
    holders = holders_of(path)
    if holders:
        return (f"{name} is open in {' and '.join(holders)}. Close it "
                "there and say yes again.")
    return (f"{name} is open in another program. Excel, the Explorer "
            "preview pane, and the OneDrive sync are the usual holders. "
            "Close it and say yes again.")
