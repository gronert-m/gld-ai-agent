"""Own a temporary Windows drive alias while work uses a long output directory.

    with short_output_path(work) as output:
        write_report(output / "report.txt")

The yielded Windows path is deliberately lexical: resolving it can expand the
long path again. Callers must wait for all children using the alias before
leaving the context. This helper removes only its drive mapping, never files.
Other platforms and enabled=False return the original path without creating it.
Abrupt process termination bypasses cleanup; a leftover mapping remains until
its logon session ends or it is explicitly removed after checking ownership.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import ntpath
import os
from pathlib import Path
import re
import threading

IS_WINDOWS = os.name == "nt"
_ALLOCATION_LOCK = threading.Lock()
_LETTERS = tuple(f"{letter}:" for letter in "ZYXWVUTSRQPONMLKJIHGFED")
_RAW_TARGET = 0x1
_REMOVE = 0x2
_EXACT_REMOVE = 0x4
_NO_BROADCAST = 0x8


class ShortPathError(RuntimeError):
    """A short drive alias could not be acquired, verified, or safely removed."""


_EXTENDED_PREFIX = "\\\\?\\"
_EXTENDED_UNC_PREFIX = "\\\\?\\UNC\\"


def plain_path_text(text: str) -> str:
    r"""A resolved path without the Windows extended-length prefix.

    Windows gives back a resolved path longer than 260 characters as
    \\?\C:\... when long-path support is off, which is usual on a bank
    laptop, and it gives the same tree, shorter, as C:\... . So the output
    folder resolves plain and a file five levels below it resolves with the
    prefix, and a containment check decides that the file is outside the
    folder. This removes the prefix, so both sides use one spelling. A
    \\?\UNC\server\share path becomes \\server\share.
    """
    if text.startswith(_EXTENDED_UNC_PREFIX):
        return "\\\\" + text[len(_EXTENDED_UNC_PREFIX):]
    if text.startswith(_EXTENDED_PREFIX):
        return text[len(_EXTENDED_PREFIX):]
    return text


def resolved(path) -> Path:
    """Path(path).resolve() in one spelling, for a containment check.

    Use it on BOTH sides of is_relative_to. See plain_path_text for why.
    """
    return Path(plain_path_text(str(Path(path).resolve())))


def display_path_text(value: object, active_root, durable_root) -> str:
    """Show owned alias paths durably in logs/errors without resolving I/O paths.

    Child tools may print native paths, forward slashes, or escaped repr strings.
    Only a complete root prefix is replaced; similarly named folders stay intact.
    """
    text = str(value)
    active, durable = str(active_root), str(durable_root).rstrip("/\\")
    if active.endswith(("/", "\\")):
        durable += active[-1]
    if active == durable:
        return text
    variants = {active: durable, active.replace("\\", "/"): durable.replace("\\", "/"),
                active.replace("\\", "\\\\"): durable.replace("\\", "\\\\")}
    flags = re.IGNORECASE if re.match(r"^[A-Za-z]:", active) else 0
    for alias in sorted(variants, key=len, reverse=True):
        boundary = "" if alias.endswith(("/", "\\")) else r"(?=$|[/\\\s\"'<>),;:])"
        text = re.sub(r"(?<![\w:/\\])" + re.escape(alias) + boundary,
                      lambda match: variants[alias], text, flags=flags)
    return text


# The aliases that are live in this process, each with its durable root.
# durable_text maps every one of them back. The owner never sees an alias:
# an alias serves Python's own reads and writes during a run and nothing
# else, so every path a person reads, and every path written into a file
# that outlives the run, goes through durable_text.
_LIVE: list[tuple[str, str]] = []


@contextmanager
def shown_as(active, durable):
    """Show ``active`` as ``durable`` while the context is open.

    ``active`` is the folder a run reads and writes through, a drive alias
    on Windows. ``durable`` is the real folder it names. The same folder
    given twice adds nothing.
    """
    pair = (str(active), str(durable))
    live = pair[0] != pair[1]
    if live:
        _LIVE.append(pair)
    try:
        yield
    finally:
        if live and pair in _LIVE:
            _LIVE.remove(pair)


def durable_text(value: object) -> str:
    """``value`` as text, with every live alias replaced by its durable root.

    The one function that maps an alias path back to the durable path. It
    works on a path, a sentence, a JSON text or a whole report, in every
    spelling display_path_text knows. With no live alias the text is
    returned as it is.
    """
    text = str(value)
    for active, durable in reversed(_LIVE):
        text = display_path_text(text, active, durable)
    return text


class _DurableStream:
    """A text stream that writes through durable_text.

    It stands in for sys.stdout and sys.stderr while an alias is live, so
    a line printed by any module shows the durable path. Everything else
    is the wrapped stream's own.
    """

    def __init__(self, stream) -> None:
        self._stream = stream

    def write(self, text):
        return self._stream.write(durable_text(text) if _LIVE else text)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def __getattr__(self, name):
        return getattr(self._stream, name)


@contextmanager
def durable_screen():
    """Send sys.stdout and sys.stderr through durable_text for the context."""
    import sys  # noqa: PLC0415 - the streams of this moment

    saved = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _DurableStream(saved[0]), _DurableStream(saved[1])
    try:
        yield
    finally:
        sys.stdout, sys.stderr = saved


def _extended(path: Path) -> str:
    text = str(path)
    if not text.startswith("\\\\?\\"):
        if text.startswith("\\\\"):
            return "\\\\?\\UNC\\" + text[2:]
        if ntpath.splitdrive(text)[0]:
            return "\\\\?\\" + text
    return text


def _raw_target(path: Path) -> str:
    text = ntpath.normpath(str(path))
    if text.startswith("\\\\?\\UNC\\"):
        text = "\\\\" + text[8:]
    elif text.startswith("\\\\?\\"):
        text = text[4:]
    if not ntpath.isabs(text) or not ntpath.splitdrive(text)[0]:
        raise ShortPathError("A Windows alias requires an absolute drive or UNC directory")
    return "\\??\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\??\\" + text


class _Win32Backend:
    """Win32 equivalents of SUBST, without subprocesses or elevated privileges."""

    def __init__(self, kernel=None, registry=None, last_error=None):
        if kernel is None:
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        if registry is None:
            import winreg
            registry = winreg
        self.kernel, self.registry = kernel, registry
        self.last_error = last_error if last_error is not None else ctypes.get_last_error
        kernel.GetLogicalDrives.argtypes = []
        kernel.GetLogicalDrives.restype = wintypes.DWORD
        kernel.QueryDosDeviceW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        kernel.QueryDosDeviceW.restype = wintypes.DWORD
        kernel.DefineDosDeviceW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR]
        kernel.DefineDosDeviceW.restype = wintypes.BOOL

    def _query(self, name: str | None) -> tuple[str, ...]:
        size = 1024
        while size <= 65536:
            buffer = ctypes.create_unicode_buffer(size)
            count = self.kernel.QueryDosDeviceW(name, buffer, size)
            if count:
                return tuple(value for value in buffer[:count].split("\0") if value)
            error = self.last_error()
            if error == 2 and name is not None:  # ERROR_FILE_NOT_FOUND
                return ()
            if error != 122:  # ERROR_INSUFFICIENT_BUFFER
                raise ShortPathError(f"Could not inspect Windows drive mappings (error {error})")
            size *= 2
        raise ShortPathError("Windows drive mapping inventory exceeds the inspection limit")

    def occupied_letters(self) -> set[str]:
        mask = self.kernel.GetLogicalDrives()
        if not mask:
            raise ShortPathError(f"Could not inspect logical drives (error {self.last_error()})")
        occupied = {f"{chr(65 + index)}:" for index in range(26) if mask & (1 << index)}
        occupied.update(name.upper() for name in self._query(None)
                        if len(name) == 2 and name[0].isascii() and name[0].isalpha() and name[1] == ":")
        # Disconnected persistent network drives can be missing from live
        # device inventories. Reserve their per-user profile letters too.
        try:
            key = self.registry.OpenKey(self.registry.HKEY_CURRENT_USER, "Network")
        except FileNotFoundError:
            return occupied
        except OSError as exc:
            raise ShortPathError("Could not inspect persistent network drive letters") from exc
        with key:
            for index in range(256):
                try:
                    name = self.registry.EnumKey(key, index)
                except OSError as exc:
                    if getattr(exc, "winerror", None) == 259:  # ERROR_NO_MORE_ITEMS
                        break
                    raise ShortPathError("Could not inspect persistent network drive letters") from exc
                if len(name) == 1 and name.isascii() and name.isalpha():
                    occupied.add(name.upper() + ":")
            else:
                raise ShortPathError("Persistent network drive inventory exceeds the inspection limit")
        return occupied

    def mapping(self, letter: str) -> tuple[str, ...]:
        return self._query(letter)

    def create(self, letter: str, target: str) -> None:
        if not self.kernel.DefineDosDeviceW(_RAW_TARGET | _NO_BROADCAST, letter, target):
            raise ShortPathError(f"Could not create temporary drive {letter} (error {self.last_error()})")

    def remove_exact(self, letter: str, target: str) -> None:
        # Exact target removal avoids deleting a replacement mapping if it
        # changes after our ownership check. Never use an unconditional /D.
        # https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-definedosdevicew
        flags = _RAW_TARGET | _REMOVE | _EXACT_REMOVE | _NO_BROADCAST
        if not self.kernel.DefineDosDeviceW(flags, letter, target):
            raise ShortPathError(f"Could not remove owned drive {letter} (error {self.last_error()})")

    def verify_access(self, alias: Path, canonical: Path) -> None:
        if not os.path.samefile(str(alias), _extended(canonical)):
            raise ShortPathError("Temporary drive does not access the intended directory")


def _backend():
    return _Win32Backend()


def _cleanup(backend, letter: str, target: str) -> None:
    current = backend.mapping(letter)
    if not current:
        return
    if current[0] != target:
        raise ShortPathError(f"Temporary drive {letter} changed ownership; its mapping was left intact")
    backend.remove_exact(letter, target)
    if target in backend.mapping(letter):
        raise ShortPathError(f"Owned temporary drive {letter} is still mapped after cleanup")


@contextmanager
def short_output_path(root: Path, *, enabled: bool = True):
    """Yield a short, owned Windows alias until the context exits.

    The canonical directory is created if needed and its contents are retained.
    No existing drive is reused, including one already targeting this directory.
    Any inventory, verification, or cleanup failure raises ShortPathError.
    """
    original = Path(root)
    if not enabled or not IS_WINDOWS:
        yield original
        return
    letter, target = None, None
    try:
        canonical = original.expanduser().resolve()
        os.makedirs(_extended(canonical), exist_ok=True)
        backend = _backend()
        target = _raw_target(canonical)
        # Serialize allocation within this process, then recheck the selected
        # letter immediately before definition. The backend reads both local
        # and global DOS device namespaces for the current logon session.
        with _ALLOCATION_LOCK:
            occupied = backend.occupied_letters()
            selected = next((candidate for candidate in _LETTERS
                             if candidate not in occupied and not backend.mapping(candidate)), None)
            if selected is None:
                raise ShortPathError("No unused drive letter is available for a temporary output alias")
            if selected in backend.occupied_letters() or backend.mapping(selected):
                raise ShortPathError(f"Drive {selected} became occupied before alias creation; nothing was replaced")
            backend.create(selected, target)
            letter = selected  # Ownership begins only after successful creation.
        alias = Path(letter + "/")
    except ShortPathError:
        raise
    except OSError as exc:
        raise ShortPathError(f"Windows output alias could not be created: {exc}") from exc
    try:
        try:
            if backend.mapping(letter) != (target,):
                raise ShortPathError(f"Temporary drive {letter} could not be verified as an exclusive mapping")
            backend.verify_access(alias, canonical)
        except OSError as exc:
            raise ShortPathError(f"Temporary drive {letter} could not access its intended directory: {exc}") from exc
        yield alias
    finally:
        try:
            _cleanup(backend, letter, target)
        except OSError as exc:
            raise ShortPathError(f"Owned temporary drive {letter} could not be cleaned up: {exc}") from exc
