"""Inspect one file inside a survey folder and change nothing.

inspect_file reads one regular file under a survey root and returns a dict
that json.dumps can write. The dict gives the relative path, the size, the
extension, a SHA-256 hash, the type that the content shows, and a bounded
view of the content. The function opens the file for reading only. It does
not run, change, rename, move, or convert the file, and it does not unpack
an archive.

The path check and the open are one step. On POSIX the tool opens the root
folder and then opens each path component relative to the folder before
it, with no-follow flags. A link is read as text and followed by the same
walk, so a folder that another process swaps for a link cannot move the
read outside the root. A folder is inside the root when the walk reaches
it from the root, or when it has the device and inode numbers of the root.
The walk opens a folder with search permission only where the system
allows it, so a folder that a user can pass through but not list does not
stop the read.
On Windows, os.open has no dir_fd, so the tool opens the file and then asks
the system for the real path of the open handle.

The type comes from the bytes. The extension gives only a second opinion in
extension_type, so a PDF with any name is still a PDF.

The text, hex, strings, and auto modes return raw bytes of the file as
decoded text, hexadecimal bytes, or printable runs. A caller that forwards
the result to a model decides whether that exposure is allowed. This module
never decides that. The metadata mode returns no content.

Content reads stop at max_bytes, and the type detection sees only those
bytes. The hash covers the size that the first fstat of the open file gives
and reads it in 1 MiB chunks, because a hash of a prefix is not a file
hash. A file that grows during the read does not extend the hash. A second
fstat finds a change, and a note says how many bytes the hash covers. A
file larger than HASH_CEILING_BYTES gets no hash, and the result gives the
reason. A ZIP file is also checked for Office Open XML member names. That
check reads the ZIP central directory at the end of the file, uses only the
names, and skips a directory larger than ZIP_DIRECTORY_CEILING. The local
header of [Content_Types].xml must also hold that name.

The JSON form of the result stays within max_output_chars plus
OUTPUT_ENVELOPE_CHARS. max_output_chars has a floor of MIN_OUTPUT_CHARS.
The metadata fields count against that total, so the content gets the
space that remains.

The module needs only the standard library. A legacy encoding comes from a
chain of candidates. The chain tries the chardet answer and the
charset_normalizer answer. It tries the code pages of
Codes/docreview/readability.py when neither detector answers. It also
tries them after the answers when the read has no accented Latin word and
most of its non-ASCII bytes sit in runs of three or more. Each candidate must
decode the whole read strictly and pass the checks of _accept_guess. When
no candidate passes, the text decodes as cp1252 or latin-1. Every path
works without chardet, charset_normalizer, and readability.py. Without
chardet, a result with a heuristic encoding carries a note that the guess
is weaker.
"""
from __future__ import annotations

import codecs
import errno
import hashlib
import json
import mimetypes
import os
import re
import stat
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

try:
    from chardet import detect as _chardet_detect
except Exception:  # A missing or broken install turns the helper off.
    _chardet_detect = None

try:
    from charset_normalizer import from_bytes as _charset_from_bytes
except Exception:  # A missing or broken install turns the helper off.
    _charset_from_bytes = None


DEFAULT_MAX_BYTES = 65_536
MAX_BYTES_CEILING = 1_048_576
HASH_CEILING_BYTES = 2 * 1024 ** 3
HASH_CHUNK_BYTES = 1_048_576
HEX_WIDTH = 16
MIN_STRING_LEN = 4
MAX_STRINGS = 200
MAX_STRING_CHARS = 200
DEFAULT_MAX_OUTPUT_CHARS = 16_000
MIN_OUTPUT_CHARS = 4_096
OUTPUT_ENVELOPE_CHARS = 2_048
ZIP_DIRECTORY_CEILING = 16 * 1024 ** 2
MAX_LINK_HOPS = 40
MODES = ("auto", "text", "hex", "strings", "metadata")

# The UTF-16 test looks at this many bytes from the start of the file.
UTF16_SAMPLE_BYTES = 512

# The encoding guess looks at this many bytes from the start of the file.
# A guess on the whole megabyte takes seconds and is rarely better.
HEURISTIC_SAMPLE_BYTES = 65_536

# A JSON hex row or strings item is always longer than this many
# characters. The output fit uses it as a lower bound on the size.
_MIN_ITEM_CHARS = 30

# The output fit keeps this many characters free for the encoding fields,
# the warning, and the note that a cut adds after the metadata check.
_PAYLOAD_FIELD_RESERVE = 512

# A long path shows in this many JSON characters when the bound needs it.
_SHORT_PATH_CHARS = OUTPUT_ENVELOPE_CHARS // 2
_LAST_RESORT_CHARS = 256


class InspectError(Exception):
    """The tool refused the call. The message says why in one sentence."""


# Each entry is (leading bytes, MIME type, signature name). The list holds
# only signatures with a fixed, documented header.
_MAGIC = (
    (b"%PDF-", "application/pdf", "PDF"),
    (b"PK\x03\x04", "application/zip", "ZIP"),
    (b"PK\x05\x06", "application/zip", "ZIP (empty archive)"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "application/x-ole-storage",
     "OLE2 compound file"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "PNG"),
    (b"\xff\xd8\xff", "image/jpeg", "JPEG"),
    (b"GIF87a", "image/gif", "GIF"),
    (b"GIF89a", "image/gif", "GIF"),
    # Deflate (8) is the only compression method that RFC 1952 defines,
    # so the third byte makes the two-byte gzip magic certain.
    (b"\x1f\x8b\x08", "application/gzip", "gzip"),
    (b"7z\xbc\xaf\x27\x1c", "application/x-7z-compressed", "7z"),
    (b"Rar!\x1a\x07", "application/vnd.rar", "RAR"),
    (b"$FL2", "application/x-spss-sav", "SPSS sav"),
    (b"$FL3", "application/x-spss-sav", "SPSS zsav"),
    (b"HEADER RECORD*******LIBRARY HEADER RECORD!!!!!!!",
     "application/x-sas-xport", "SAS XPORT"),
    (b"{\\rtf", "application/rtf", "RTF"),
)

# A bzip2 stream starts with BZh, a block size digit, and then the magic of
# a data block or of the end of the stream. "BZh" alone can start plain text.
_BZIP2 = re.compile(
    rb"BZh[1-9](?:\x31\x41\x59\x26\x53\x59|\x17\x72\x45\x38\x50\x90)")

_STATA_XML_RELEASE = re.compile(
    rb"<stata_dta><header><release>(\d{3})</release>")

# The UTF-32LE mark starts with the UTF-16LE mark, so it comes first.
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le", "UTF-32LE byte order mark"),
    (codecs.BOM_UTF8, "utf-8", "UTF-8 byte order mark"),
    (codecs.BOM_UTF16_LE, "utf-16-le", "UTF-16LE byte order mark"),
    (codecs.BOM_UTF16_BE, "utf-16-be", "UTF-16BE byte order mark"),
)

_OOXML_TYPES = (
    (b"word/",
     "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
     "docx"),
    (b"xl/",
     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
     "xlsx"),
    (b"ppt/",
     "application/vnd.openxmlformats-officedocument.presentationml.presentation",
     "pptx"),
)
_CONTENT_TYPES_NAME = b"[Content_Types].xml"

# The ZIP records that the Office Open XML check reads. The layouts are the
# ones in the PKWARE APPNOTE and in the zipfile module.
_ZIP_END = struct.Struct("<4s4H2LH")
_ZIP64_LOCATOR = struct.Struct("<4sLQL")
_ZIP64_END = struct.Struct("<4sQ2H2L4Q")
_ZIP_CENTRAL = struct.Struct("<4s4B4HL2L5H2L")
_ZIP_LOCAL = struct.Struct("<4s2B4HL2L2H")
_ZIP_EXTRA_HEADER = struct.Struct("<HH")
_ZIP_COMMENT_MAX = 0xFFFF
# One central directory entry holds three variable fields of at most
# 0xFFFF bytes each after its fixed part.
_ZIP_ENTRY_MAX = _ZIP_CENTRAL.size + 3 * 0xFFFF

# Control bytes that plain text does not hold. Tab, line feed, vertical
# tab, form feed, and carriage return (0x09 to 0x0D) are not in the set.
_CONTROL_BYTES = bytes(list(range(0x00, 0x09)) + list(range(0x0E, 0x20))
                       + [0x7F])
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0e-\x1f\x7f]")

# A code page guess that gives C1 control characters is a latin-1 reading
# of Windows-1252 bytes. Real text does not hold them.
_C1_CHARS = re.compile("[\x80-\x9f]")

_ASCII_RUN = re.compile(rb"[\t\x20-\x7e]{%d,}" % MIN_STRING_LEN)
_UTF16LE_RUN = re.compile(rb"(?:[\t\x20-\x7e]\x00){%d,}" % MIN_STRING_LEN)

# The ASCII column of a hex row shows a printable byte as itself and any
# other byte as a period.
_ASCII_VIEW = bytes(b if 0x20 <= b < 0x7F else 0x2E for b in range(256))

_DRIVE = re.compile(r"^[A-Za-z]:")

# The final open is read-only. O_NONBLOCK keeps a FIFO that replaced the
# file from blocking the open, and O_NOCTTY keeps a terminal from becoming
# the controlling terminal. O_NOFOLLOW refuses a link that replaced it.
_OPEN_FLAGS = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
               | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
               | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOCTTY", 0)
               | getattr(os, "O_NOINHERIT", 0))
# The Windows open follows links, and the real path check runs after it.
_FOLLOW_OPEN_FLAGS = _OPEN_FLAGS & ~getattr(os, "O_NOFOLLOW", 0)

# The O_EXEC value in the Darwin fcntl.h. Darwin defines O_SEARCH as O_EXEC
# with O_DIRECTORY, and Python does not export either name on macOS.
_DARWIN_O_EXEC = 0x40000000


def _search_only_flag() -> int:
    """Return the flag that opens a folder with search permission only, or 0.

    A folder with mode 0311 gives search permission and no read permission.
    An O_RDONLY open of it fails, but a file below it can still be opened.
    O_PATH on Linux and O_SEARCH elsewhere open such a folder. The walk
    uses a folder descriptor only as a dir_fd and for fstat, and both work
    with these flags. The value 0 means the walk opens folders O_RDONLY.
    """
    for name in ("O_PATH", "O_SEARCH"):
        value = getattr(os, name, 0)
        if value:
            return value
    if sys.platform == "darwin":
        return _DARWIN_O_EXEC
    return 0


_SEARCH_ONLY = _search_only_flag()
_DIR_FLAGS = ((_SEARCH_ONLY or os.O_RDONLY) | getattr(os, "O_DIRECTORY", 0)
              | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
# The root, "..", and "/" are opened without O_NOFOLLOW. None of them is
# a link that the walk must read.
_ANCHOR_FLAGS = ((_SEARCH_ONLY or os.O_RDONLY)
                 | getattr(os, "O_DIRECTORY", 0)
                 | getattr(os, "O_CLOEXEC", 0))

_HAS_DIR_FD = (hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW")
               and os.open in os.supports_dir_fd
               and os.stat in os.supports_dir_fd
               and os.readlink in os.supports_dir_fd)

# The errors that an open with O_NOFOLLOW or O_DIRECTORY gives when a link
# or a file took the place of the name. FreeBSD gives EMLINK for a link.
_SWAP_ERRNOS = {errno.ELOOP, errno.ENOTDIR, getattr(errno, "EMLINK", -1)}


def inspect_file(root: Path | str, rel_path: str, mode: str = "auto",
                 max_bytes: int = DEFAULT_MAX_BYTES,
                 max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS) -> dict:
    """Inspect one regular file under root and return a JSON-ready dict.

    rel_path is relative to root and can use forward or back slashes. The
    call raises InspectError for an absolute path, a ".." component, a path
    that a link takes outside root, a missing path, and anything that is
    not a regular file.

    mode is one of auto, text, hex, strings, and metadata. The text, hex,
    strings, and auto modes return raw bytes of the file. The caller
    decides whether a model may see them. This function does not decide it.

    max_bytes limits the content read. A value above MAX_BYTES_CEILING is
    clamped, and the result says so. max_output_chars limits the JSON size
    of the result, together with OUTPUT_ENVELOPE_CHARS. A value below
    MIN_OUTPUT_CHARS is raised to it, and the result says so.
    """
    if mode not in MODES:
        raise InspectError(
            f"The mode must be one of {', '.join(MODES)}. "
            f"The call gave {_quote(mode)}.")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) \
            or max_bytes < 1:
        raise InspectError(
            "max_bytes must be a whole number of 1 or more. "
            f"The call gave {_quote(max_bytes)}.")
    if isinstance(max_output_chars, bool) \
            or not isinstance(max_output_chars, int) or max_output_chars < 0:
        raise InspectError(
            "max_output_chars must be a whole number of 0 or more. "
            f"The call gave {_quote(max_output_chars)}.")
    applied = min(max_bytes, MAX_BYTES_CEILING)
    output_applied = max(max_output_chars, MIN_OUTPUT_CHARS)
    limit = output_applied + OUTPUT_ENVELOPE_CHARS

    root_resolved = _resolve_root(root)
    parts = _split_relative(rel_path)
    opened = _open_confined(root_resolved, parts, rel_path)

    notes: list[str] = []
    handle = _wrap_descriptor(opened.descriptor)
    with handle:
        first = opened.info
        size = first.st_size
        data = handle.read(min(applied, size))
        digest, hashed = _hash_first_bytes(handle, data, size)
        truncated = len(data) < size
        kind, bom, utf16 = _classify(data, truncated)
        decoded = _decode_text(data, truncated, bom, utf16) \
            if kind == "text" else None
        detected, signature, basis = _detect(data, truncated, bom, decoded,
                                             handle, size, notes)
        last = os.fstat(handle.fileno())
    changed = (last.st_size != size or last.st_mtime_ns != first.st_mtime_ns
               or (digest is not None and hashed != size))
    if changed:
        if digest is None:
            notes.append("The file changed during the inspection.")
        else:
            notes.append(
                "The file changed during the inspection; the hash covers "
                f"the first {hashed} bytes.")

    name = parts[-1]
    rel_text = "/".join(parts)
    result: dict = {}
    _put_path(result, "path", "path_full", rel_text)
    result.update({
        "size_bytes": size,
        "extension": Path(name).suffix,
        "sha256": digest,
    })
    if digest is None:
        result["sha256_skipped_reason"] = (
            f"The file has {size} bytes, which is more than the hash ceiling "
            f"of {HASH_CEILING_BYTES} bytes, so the tool did not hash it.")
    result["modified_utc"] = _iso(first.st_mtime)
    created = _creation_time(first)
    if created is not None:
        result["created_utc"] = _iso(created)
    result["is_symlink"] = opened.through_link
    if opened.through_link:
        _put_path(result, "link_target", "link_target_full",
                  "/".join(opened.real_parts))
    result.update({
        "detected_type": detected,
        "signature": signature,
        "detection_basis": basis,
        "extension_type": _extension_type(name),
        "content_kind": kind,
        "bytes_inspected": len(data),
        "truncated": truncated,
        "mode": mode,
        "max_bytes_requested": max_bytes,
        "max_bytes_applied": applied,
        "max_bytes_clamped": applied != max_bytes,
        "output_truncated": False,
        "notes": notes,
    })
    if applied != max_bytes:
        notes.append(
            f"The call asked for {max_bytes} bytes. The tool read at most "
            f"{applied} bytes, which is the ceiling.")
    if output_applied != max_output_chars:
        notes.append(
            f"The call asked for at most {max_output_chars} output "
            f"characters. The tool used {output_applied}, which is the "
            "floor.")
    # The note goes in before the metadata check, so the bound counts it.
    if mode in ("text", "auto") and decoded is not None \
            and decoded[2] == "heuristic" and _chardet_detect is None:
        notes.append(_NO_CHARDET_NOTE)

    _enforce_bound(result, limit - _PAYLOAD_FIELD_RESERVE)
    _add_payload(result, mode, kind, data, decoded, limit)
    _enforce_bound(result, limit)
    return result


def _wrap_descriptor(descriptor: int):
    try:
        return os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise


def _hash_first_bytes(handle, data: bytes, size: int):
    """Return (hex digest or None, bytes hashed) for the first size bytes.

    data is the content read, which starts the file. The loop never asks
    for a byte past size, so a file that grows during the read cannot keep
    the loop going.
    """
    if size > HASH_CEILING_BYTES:
        return None, 0
    hasher = hashlib.sha256(data)
    hashed = len(data)
    while hashed < size:
        chunk = handle.read(min(HASH_CHUNK_BYTES, size - hashed))
        if not chunk:
            break
        hasher.update(chunk)
        hashed += len(chunk)
    return hasher.hexdigest(), hashed


# Path confinement.

def _quote(value: object) -> str:
    """Return a short repr of a caller value for a refusal message."""
    text = repr(value)
    return text if len(text) <= 120 else text[:117] + "..."


def _resolve_root(root: Path | str) -> Path:
    try:
        resolved = Path(root).resolve(strict=True)
    except (OSError, RuntimeError, ValueError, TypeError):
        raise InspectError(
            f"The survey root {_quote(str(root))} does not exist or cannot "
            "be resolved.") from None
    if not resolved.is_dir():
        raise InspectError(
            f"The survey root {_quote(str(root))} is not a folder.")
    return resolved


def _split_relative(rel_path: str) -> list[str]:
    if not isinstance(rel_path, str):
        raise InspectError(
            "The path must be a string relative to the survey root. "
            f"The call gave {_quote(rel_path)}.")
    if "\x00" in rel_path:
        raise InspectError(
            "The path contains a NUL character, and a file name cannot "
            "contain one.")
    text = rel_path.replace("\\", "/")
    if text.startswith("/") or _DRIVE.match(text):
        raise InspectError(
            f"The path {_quote(rel_path)} is absolute. Give a path relative "
            "to the survey root.")
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if ".." in parts:
        raise InspectError(
            f"The path {_quote(rel_path)} contains a '..' component. The "
            "tool refuses a path that climbs out of a folder.")
    if os.name == "nt":
        # Windows drops trailing dots and spaces from a name, so ".. " acts
        # as "..", and a colon names an alternate data stream.
        for part in parts:
            if part.rstrip(". ") == "" or ":" in part:
                raise InspectError(
                    f"The path {_quote(rel_path)} contains the component "
                    f"{_quote(part)}, which Windows reads as a special name.")
    if not parts:
        raise InspectError(
            "The path names the survey root itself. Give the path of a file "
            "inside it.")
    return parts


class _Opened(NamedTuple):
    descriptor: int
    info: os.stat_result
    through_link: bool
    real_parts: list[str]


def _identity(info: os.stat_result) -> tuple[int, int]:
    return info.st_dev, info.st_ino


def _open_confined(root_resolved: Path, parts: list[str],
                   rel_path: str) -> _Opened:
    """Open the regular file at parts under the root, or refuse.

    The returned descriptor is open for reading, and its fstat shows a
    regular file inside the root.
    """
    if _HAS_DIR_FD:
        return _open_posix(root_resolved, parts, rel_path)
    return _open_windows(root_resolved, parts, rel_path)


def _refuse_missing(rel_path: str) -> InspectError:
    return InspectError(
        f"The path {_quote(rel_path)} does not exist inside the survey root.")


def _refuse_outside(rel_path: str) -> InspectError:
    return InspectError(
        f"The path {_quote(rel_path)} resolves outside the survey root "
        "through a link. The tool reads only files inside the survey root.")


def _refuse_changed(rel_path: str) -> InspectError:
    return InspectError(
        f"The path {_quote(rel_path)} changed while the tool opened it, so "
        "the tool did not read it.")


def _refuse_system(rel_path: str, exc: OSError) -> InspectError:
    return InspectError(
        f"The path {_quote(rel_path)} cannot be opened for reading. The "
        f"system said: {exc.strerror or exc}.")


def _refuse_kind(rel_path: str, mode: int) -> InspectError:
    return InspectError(
        f"The path {_quote(rel_path)} is {_kind_name(mode)}. The tool "
        "inspects only regular files.")


def _open_folder(path, flags: int, dir_fd=None) -> int:
    """Open a folder with flags, and retry without the search bits on EINVAL.

    A kernel older than the search flag can refuse the flag with EINVAL.
    Apple Python 3.9 exports O_SEARCH as O_EXEC with O_DIRECTORY, so the
    search bits are the bits of _SEARCH_ONLY other than O_DIRECTORY. The
    retry takes away only those bits. It keeps O_DIRECTORY, O_NOFOLLOW, and
    O_CLOEXEC, so it follows no link and a FIFO in the place of a folder
    cannot block it.
    """
    search_bits = _SEARCH_ONLY & ~getattr(os, "O_DIRECTORY", 0)
    try:
        return os.open(path, flags, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno != errno.EINVAL or not flags & search_bits:
            raise
    return os.open(path, (flags & ~search_bits) | os.O_RDONLY, dir_fd=dir_fd)


def _open_posix(root_resolved: Path, parts: list[str],
                rel_path: str) -> _Opened:
    try:
        root_fd = _open_folder(root_resolved, _ANCHOR_FLAGS)
    except OSError as exc:
        raise InspectError(
            f"The survey root {_quote(str(root_resolved))} cannot be opened. "
            f"The system said: {exc.strerror or exc}.") from None
    walk = None
    try:
        walk = _PosixWalk(root_fd, rel_path)
        return walk.run(parts)
    except OSError as exc:
        raise _refuse_system(rel_path, exc) from None
    finally:
        if walk is not None:
            walk.close()
        os.close(root_fd)


class _PosixWalk:
    """Walk a relative path one component at a time from a root descriptor.

    Each folder is opened with O_DIRECTORY and O_NOFOLLOW relative to the
    folder before it, so no step follows a link on its own. A link is read
    with readlink and its target is walked in the same way, from the
    folder that holds the link, or from "/" for an absolute target. That
    gives the same result as a new walk from the root.

    The folder descriptors have search permission only where the system
    allows it. The walk uses them only as dir_fd arguments and for fstat.
    It never lists or reads them.

    The walk is inside while every folder on it comes from the root by
    name. A ".." at the root or an absolute target puts the walk outside.
    An outside walk comes back inside when a folder on it has the device
    and inode numbers of the root. Only an inside walk opens the file.
    """

    def __init__(self, root_fd: int, rel_path: str):
        self.root_fd = root_fd
        self.root_id = _identity(os.fstat(root_fd))
        self.rel_path = rel_path
        # The folder descriptors that the walk owns. Inside, the root
        # descriptor sits below them and names holds their names. Outside,
        # chain[0] is the lowest folder, and names stays empty.
        self.chain: list[int] = []
        self.names: list[str] = []
        self.inside = True
        self.hops = 0
        self.through_link = False

    def close(self) -> None:
        while self.chain:
            os.close(self.chain.pop())

    def current(self) -> int:
        return self.chain[-1] if self.chain else self.root_fd

    def run(self, parts: list[str]) -> _Opened:
        pending = list(reversed(parts))
        while pending:
            name = pending.pop()
            if name == "..":
                self._up()
            elif pending:
                self._down(name, pending)
            else:
                opened = self._final(name, pending)
                if opened is not None:
                    return opened
        # The last step was a link to a folder, or a "..".
        if self.inside:
            raise InspectError(
                f"The path {_quote(self.rel_path)} is a folder. The tool "
                "inspects only regular files.")
        raise _refuse_outside(self.rel_path)

    def _lstat(self, name: str, folder: int):
        try:
            return os.stat(name, dir_fd=folder, follow_symlinks=False)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if not self.inside:
                raise _refuse_outside(self.rel_path) from None
            raise _refuse_system(self.rel_path, exc) from None

    def _down(self, name: str, pending: list[str]) -> None:
        folder = self.current()
        try:
            child = _open_folder(name, _DIR_FLAGS, dir_fd=folder)
        except OSError as exc:
            info = self._lstat(name, folder)
            if info is not None and stat.S_ISLNK(info.st_mode):
                self._follow(name, folder, pending)
                return
            if not self.inside:
                raise _refuse_outside(self.rel_path) from None
            if info is None:
                raise _refuse_missing(self.rel_path) from None
            if stat.S_ISDIR(info.st_mode) and exc.errno in _SWAP_ERRNOS:
                raise _refuse_changed(self.rel_path) from None
            raise _refuse_system(self.rel_path, exc) from None
        self.chain.append(child)
        if self.inside:
            self.names.append(name)
        else:
            self._enter_if_root()

    def _final(self, name: str, pending: list[str]):
        folder = self.current()
        info = self._lstat(name, folder)
        if info is not None and stat.S_ISLNK(info.st_mode):
            self._follow(name, folder, pending)
            return None
        if not self.inside:
            raise _refuse_outside(self.rel_path)
        if info is None:
            raise _refuse_missing(self.rel_path)
        # The type check runs on a stat before the open. An open of a FIFO
        # or a device can block or act on the device, and a stat cannot.
        if not stat.S_ISREG(info.st_mode):
            raise _refuse_kind(self.rel_path, info.st_mode)
        try:
            descriptor = os.open(name, _OPEN_FLAGS, dir_fd=folder)
        except OSError as exc:
            if exc.errno in _SWAP_ERRNOS or exc.errno == errno.ENOENT:
                raise _refuse_changed(self.rel_path) from None
            raise _refuse_system(self.rel_path, exc) from None
        try:
            now = os.fstat(descriptor)
            if not stat.S_ISREG(now.st_mode) \
                    or _identity(now) != _identity(info):
                raise _refuse_changed(self.rel_path)
        except BaseException:
            os.close(descriptor)
            raise
        return _Opened(descriptor, now, self.through_link,
                       self.names + [name])

    def _follow(self, name: str, folder: int, pending: list[str]) -> None:
        self.hops += 1
        if self.hops > MAX_LINK_HOPS:
            raise InspectError(
                f"The path {_quote(self.rel_path)} passes through more than "
                f"{MAX_LINK_HOPS} links, so the tool did not follow it.")
        try:
            target = os.readlink(name, dir_fd=folder)
        except OSError as exc:
            if not self.inside:
                raise _refuse_outside(self.rel_path) from None
            if exc.errno == errno.EINVAL:
                # The name was a link at the stat and is not a link now.
                raise _refuse_changed(self.rel_path) from None
            raise _refuse_system(self.rel_path, exc) from None
        self.through_link = True
        if target.startswith("/"):
            self._to_filesystem_root()
        for part in reversed(target.split("/")):
            if part not in ("", "."):
                pending.append(part)

    def _up(self) -> None:
        if len(self.chain) > (0 if self.inside else 1):
            os.close(self.chain.pop())
            if self.inside:
                self.names.pop()
            return
        try:
            parent = _open_folder("..", _ANCHOR_FLAGS, dir_fd=self.current())
        except OSError:
            raise _refuse_outside(self.rel_path) from None
        self.close()
        self.chain = [parent]
        self.names = []
        self.inside = False
        self._enter_if_root()

    def _to_filesystem_root(self) -> None:
        try:
            top = _open_folder("/", _ANCHOR_FLAGS)
        except OSError:
            raise _refuse_outside(self.rel_path) from None
        self.close()
        self.chain = [top]
        self.names = []
        self.inside = False
        self._enter_if_root()

    def _enter_if_root(self) -> None:
        if _identity(os.fstat(self.chain[-1])) == self.root_id:
            self.close()
            self.names = []
            self.inside = True


def _open_windows(root_resolved: Path, parts: list[str], rel_path: str,
                  final_path=None) -> _Opened:
    """Open the file where os.open has no dir_fd, and check the open handle.

    The open follows links. The check then runs on the open handle, so a
    swap after the open cannot change the answer. final_path(fd) gives the
    real path of the handle. The file is inside when an ancestor of that
    path has the device and inode numbers of the root. The ancestor check
    relies on Windows refusing to rename a folder that holds an open file,
    so that the ancestors stay in place during the check. A run on Windows
    must confirm that. final_path is a parameter so that a test can inject
    the ctypes call.
    """
    final_path = final_path or _final_path_by_handle
    candidate = root_resolved.joinpath(*parts)
    try:
        root_info = os.stat(root_resolved)
    except OSError as exc:
        raise InspectError(
            f"The survey root {_quote(str(root_resolved))} cannot be read. "
            f"The system said: {exc.strerror or exc}.") from None
    try:
        info = os.stat(candidate)
    except FileNotFoundError:
        if os.path.lexists(candidate):
            target = Path(os.path.realpath(candidate))
            if _names_below_root(target, root_info, root_resolved) is None:
                raise _refuse_outside(rel_path) from None
        raise _refuse_missing(rel_path) from None
    except OSError as exc:
        raise _refuse_system(rel_path, exc) from None
    if not stat.S_ISREG(info.st_mode):
        raise _refuse_kind(rel_path, info.st_mode)
    try:
        descriptor = os.open(candidate, _FOLLOW_OPEN_FLAGS)
    except OSError as exc:
        raise _refuse_system(rel_path, exc) from None
    try:
        now = os.fstat(descriptor)
        if not stat.S_ISREG(now.st_mode):
            raise _refuse_changed(rel_path)
        try:
            real = final_path(descriptor)
        except Exception as exc:  # Any failure means no check, so no read.
            raise InspectError(
                f"The tool cannot find the real location of {_quote(rel_path)}"
                f", so it did not read it. The system said: {exc}.") from None
        names = _names_below_root(Path(_strip_extended_prefix(real)),
                                  root_info, root_resolved)
        if not names:
            raise _refuse_outside(rel_path)
    except BaseException:
        os.close(descriptor)
        raise
    through_link = _passes_through_link(root_resolved, parts) \
        or [os.path.normcase(n) for n in names] \
        != [os.path.normcase(p) for p in parts]
    return _Opened(descriptor, now, through_link, names)


def _names_below_root(path: Path, root_info: os.stat_result,
                      root_resolved: Path):
    """Return the names from the root down to path, or None when outside.

    The test compares the device and inode numbers of each ancestor with
    the root. A file system that gives no inode number gets a compare of
    the case-folded path components instead.
    """
    if not root_info.st_ino:
        root_parts = [os.path.normcase(p) for p in root_resolved.parts]
        path_parts = list(path.parts)
        if [os.path.normcase(p) for p in path_parts[:len(root_parts)]] \
                != root_parts:
            return None
        return path_parts[len(root_parts):]
    names: list[str] = []
    current = path
    while True:
        parent = current.parent
        if parent == current:
            return None
        names.append(current.name)
        try:
            info = os.stat(parent)
        except OSError:
            current = parent
            continue
        if _identity(info) == _identity(root_info):
            names.reverse()
            return names
        current = parent


def _strip_extended_prefix(text: str) -> str:
    r"""Turn a \\?\ path from GetFinalPathNameByHandleW into a plain path."""
    if text.startswith("\\\\?\\UNC\\"):
        return "\\\\" + text[len("\\\\?\\UNC\\"):]
    if text.startswith("\\\\?\\"):
        return text[len("\\\\?\\"):]
    return text


def _final_path_by_handle(descriptor: int, get_osfhandle=None,
                          kernel32=None) -> str:
    """Return the real path of an open file with GetFinalPathNameByHandleW.

    get_osfhandle and kernel32 are parameters so that a test on another
    platform can inject them. The call raises OSError when Windows gives
    no path.
    """
    import ctypes  # noqa: PLC0415 - only the Windows branch needs it.
    from ctypes import wintypes  # noqa: PLC0415

    if get_osfhandle is None:
        import msvcrt  # noqa: PLC0415 - Windows only.
        get_osfhandle = msvcrt.get_osfhandle
    if kernel32 is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = kernel32.GetFinalPathNameByHandleW
    function.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD,
                         wintypes.DWORD)
    function.restype = wintypes.DWORD
    handle = get_osfhandle(descriptor)
    size = 1024
    # A Windows path has at most 32767 characters, so three sizes suffice.
    for _ in range(3):
        buffer = ctypes.create_unicode_buffer(size)
        # Flags 0 ask for the normalized name with a drive letter.
        length = function(handle, buffer, size, 0)
        if length == 0:
            last_error = getattr(ctypes, "get_last_error", lambda: 0)()
            raise OSError(last_error, "GetFinalPathNameByHandleW gave no path")
        if length < size:
            return buffer.value
        size = length + 1
    raise OSError(errno.ENAMETOOLONG,
                  "GetFinalPathNameByHandleW gave a path that is too long")


def _passes_through_link(root_resolved: Path, parts: list[str]) -> bool:
    """Return True when the file or a folder on its path is a link."""
    current = root_resolved
    for part in parts:
        current = current / part
        if os.path.islink(current) or _is_junction(current):
            return True
    return False


def _is_junction(path: Path) -> bool:
    check = getattr(os.path, "isjunction", None)
    return bool(check and check(path))


def _kind_name(mode: int) -> str:
    if stat.S_ISDIR(mode):
        return "a folder"
    if stat.S_ISFIFO(mode):
        return "a named pipe (FIFO)"
    if stat.S_ISSOCK(mode):
        return "a socket"
    if stat.S_ISCHR(mode) or stat.S_ISBLK(mode):
        return "a device"
    return "a special file"


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def _creation_time(info: os.stat_result) -> float | None:
    """Return a real creation time, or None when the platform has none.

    A POSIX st_ctime is the time of the last metadata change. It is not a
    creation time, so only Windows uses st_ctime here.
    """
    birth = getattr(info, "st_birthtime", None)
    if birth is not None:
        return birth
    if sys.platform == "win32":
        return info.st_ctime
    return None


def _extension_type(name: str) -> str | None:
    guess = getattr(mimetypes, "guess_file_type", None)
    if guess is not None:
        return guess(name)[0]
    return mimetypes.guess_type(name)[0]


# Text or binary, and the encoding.

def _classify(data: bytes, truncated: bool):
    """Return (content_kind, bom entry or None, (codec, text) or None)."""
    if not data:
        return "empty", None, None
    for entry in _BOMS:
        if data.startswith(entry[0]):
            return "text", entry, None
    if b"\x00" in data:
        utf16 = _utf16_without_bom(data, truncated)
        if utf16 is not None:
            return "text", None, utf16
        return "binary", None, None
    control = len(data) - len(data.translate(None, _CONTROL_BYTES))
    if control * 10 > len(data):
        return "binary", None, None
    return "text", None, None


def _utf16_without_bom(data: bytes, truncated: bool):
    """Return (codec, text) when the bytes show UTF-16 text with no BOM.

    UTF-16 text of Latin script has a NUL in every second byte. At least 90
    percent of one byte parity must be NUL, and at most 10 percent of the
    other parity. The bytes must then decode strictly, and the text must
    hold at most 10 percent control characters. The two extra conditions
    keep an all-zero block or an array of small integers out.
    """
    sample = data[:UTF16_SAMPLE_BYTES]
    even, odd = sample[0::2], sample[1::2]
    if not even or not odd:
        return None
    even_nul = even.count(0) / len(even)
    odd_nul = odd.count(0) / len(odd)
    if odd_nul >= 0.9 and even_nul <= 0.1:
        codec = "utf-16-le"
    elif even_nul >= 0.9 and odd_nul <= 0.1:
        codec = "utf-16-be"
    else:
        return None
    try:
        text = _strict_decode(data, codec, truncated)
    except UnicodeDecodeError:
        return None
    if _control_share(text) > 0.1:
        return None
    return codec, text


def _control_share(text: str) -> float:
    if not text:
        return 0.0
    return len(_CONTROL_CHARS.findall(text)) / len(text)


def _strict_decode(data: bytes, codec: str, truncated: bool) -> str:
    """Decode strictly. A cut read may end inside one multibyte character.

    The incremental decoder keeps an incomplete sequence at the end and
    does not raise for it when final is False. An invalid sequence at any
    other place still raises.
    """
    decoder = codecs.getincrementaldecoder(codec)(errors="strict")
    return decoder.decode(data, final=not truncated)


def _decode_text(data: bytes, truncated: bool, bom, utf16):
    """Return (text, encoding, encoding_basis, warning or None)."""
    if bom is not None:
        mark, codec, _ = bom
        body = data[len(mark):]
        try:
            return _strict_decode(body, codec, truncated), codec, "bom", None
        except UnicodeDecodeError:
            return (body.decode(codec, errors="replace"), codec, "bom",
                    f"The bytes after the {codec} byte order mark do not "
                    "decode cleanly. Each invalid byte shows as U+FFFD.")
    if utf16 is not None:
        codec, text = utf16
        return text, codec, "utf16_pattern", None
    try:
        return _strict_decode(data, "utf-8", truncated), "utf-8", \
            "strict_decode", None
    except UnicodeDecodeError:
        pass
    guess = _heuristic_decode(data, truncated)
    if guess is not None:
        return guess[0], guess[1], "heuristic", None
    try:
        return data.decode("cp1252"), "cp1252", "strict_decode", None
    except UnicodeDecodeError:
        pass
    return data.decode("latin-1"), "latin-1", "fallback", None


# chardet must give at least this confidence for its answer to count. The
# value is the one in readability.py.
_CHARDET_MIN_CONFIDENCE = 0.6

# A result with a heuristic encoding gets this note when chardet did not
# import. charset_normalizer alone gives more wrong answers on short texts.
_NO_CHARDET_NOTE = ("chardet is not installed, so this legacy encoding is a "
                    "weaker guess.")

# The last two steps of _decode_text try these code pages, so the code page
# step of the guess skips them.
_FINAL_CODE_PAGES = frozenset(("cp1252", "iso8859-1"))

# chardet answers a Mac code page for many Windows texts of the same script.
# For the cp1251 bytes of "Образование: высшее" it answers MacCyrillic, and
# the Mac reading changes every capital letter. The Windows code page of the
# script takes the place of such an answer. A Mac code page is never used.
_MAC_TO_WINDOWS = {
    "mac-cyrillic": "cp1251",
    "mac-greek": "cp1253",
    "mac-latin2": "cp1250",
    "mac-roman": "cp1252",
    "mac-turkish": "cp1254",
}


# One or two non-ASCII bytes next to an ASCII letter. An accented letter in
# a Latin word gives this pattern. A Thai, Cyrillic, or Arabic word gives a
# longer run of non-ASCII bytes.
_LATIN_ACCENT = re.compile(
    rb"[A-Za-z][\x80-\xff]{1,2}(?![\x80-\xff])"
    rb"|(?<![\x80-\xff])[\x80-\xff]{1,2}[A-Za-z]")

# A run of three or more non-ASCII bytes. Most bytes of a Thai, Cyrillic,
# or Arabic text sit in such runs. A Latin symbol such as a degree sign or a
# pound sign next to a digit is a run of one byte.
_LONG_RUN = re.compile(rb"[\x80-\xff]{3,}")
_HIGH_BYTES = bytes(range(0x80, 0x100))


def _mostly_long_runs(data: bytes) -> bool:
    """Return True when at least half of the non-ASCII bytes sit in long runs."""
    total = len(data) - len(data.translate(None, _HIGH_BYTES))
    long_bytes = sum(map(len, _LONG_RUN.findall(data)))
    return total > 0 and 2 * long_bytes >= total


def _heuristic_decode(data: bytes, truncated: bool):
    """Return (text, codec) from the first candidate that passes, or None.

    The candidates start with the chardet answer and then the
    charset_normalizer answer. When no detector answers, the candidates are
    the code pages of readability.py in their order. When a detector
    answers, the read has no _LATIN_ACCENT pattern, and at least half of its
    non-ASCII bytes sit in runs of three or more, the code pages follow the
    answers. _candidate_name removes or replaces a candidate
    that must not be used, and _accept_guess checks the rest. A refused
    candidate only moves the guess to the next one, so one wrong detector
    answer cannot win. The detectors see a sample, and each candidate must
    decode the whole read.

    In every other case where the chain refuses every detector answer, the
    guess gives None. _decode_text then goes on to its
    cp1252 and latin-1 steps, and the code pages are not tried. An accented
    Latin word gives a short run of non-ASCII bytes next to letters. For
    such a file, a wrong code page does more harm than the cp1252 step. A
    cp1252 text can hold a byte that cp1252 does not define, and such a
    text can decode strictly in cp1251 or cp1250. "Straße" also decodes
    strictly in cp874.

    A Latin symbol such as a degree sign, a pound sign, or a fraction next to
    a digit is a run of one byte, and it does not match _LATIN_ACCENT. So the
    absence of an accent alone does not show a non-Latin script, and a cp1252
    label such as "0-10°" would read as cp874.

    A Thai, Cyrillic, or Arabic word gives a longer run. For such a file,
    the code pages are the only way to a right reading when the detectors
    see only ASCII or the chain refuses every answer. The measured cost is
    that a very short file, where one run of three or more symbols holds at
    least half of the non-ASCII bytes, can read in a wrong code page when
    chardet is missing.
    """
    plausible, code_pages = _load_readability_checks()
    answers = _detector_answers(_heuristic_sample(data, truncated))
    pages = [page for page in code_pages
             if _candidate_name(page) not in _FINAL_CODE_PAGES]
    if not answers:
        candidates = pages
    elif _LATIN_ACCENT.search(data) is None and _mostly_long_runs(data):
        candidates = list(answers) + pages
    else:
        candidates = answers
    tried: set[str] = set()
    for candidate in candidates:
        name = _candidate_name(candidate)
        if name is None or name in tried:
            continue
        tried.add(name)
        accepted = _accept_guess(data, truncated, name, plausible)
        if accepted is not None:
            return accepted
    return None


def _heuristic_sample(data: bytes, truncated: bool) -> bytes:
    """Return the start of data for the guess, cut after a line feed.

    A cut sample can end inside a multibyte character. A line feed byte is
    never part of a multibyte character in the ASCII-based code pages, so
    the cut after the last one removes that risk.
    """
    sample = data[:HEURISTIC_SAMPLE_BYTES]
    if truncated or len(sample) < len(data):
        end = sample.rfind(b"\n")
        if end > 0:
            sample = sample[:end + 1]
    return sample


def _detector_answers(sample: bytes) -> list[str]:
    """Return the chardet answer and then the charset_normalizer answer.

    A detector that is missing, that raises, or that gives no answer adds
    nothing. A chardet answer below _CHARDET_MIN_CONFIDENCE adds nothing.
    """
    answers: list[str] = []
    if _chardet_detect is not None:
        try:
            guess = _chardet_detect(sample)
            if guess.get("encoding") and (guess.get("confidence") or 0) \
                    >= _CHARDET_MIN_CONFIDENCE:
                answers.append(str(guess["encoding"]))
        except Exception:  # An optional helper fails without harm.
            pass
    if _charset_from_bytes is not None:
        try:
            best = _charset_from_bytes(sample).best()
            if best is not None and best.encoding:
                answers.append(str(best.encoding))
        except Exception:  # An optional helper fails without harm.
            pass
    return answers


def _candidate_name(codec: str) -> str | None:
    """Return the Python codec name to try for a candidate, or None.

    A candidate in the UTF-16 or UTF-32 family gives None. The byte order
    mark and the NUL pattern steps own those encodings, and a guess of them
    turns a short code page text into CJK characters. A mac-* candidate
    gives the Windows code page in _MAC_TO_WINDOWS, or None when the table
    has no entry for it.
    """
    try:
        name = codecs.lookup(codec).name
    except (LookupError, TypeError):
        return None
    if name.startswith(("utf-16", "utf-32")):
        return None
    if name.startswith("mac-"):
        return _MAC_TO_WINDOWS.get(name)
    return name


def _accept_guess(data: bytes, truncated: bool, name: str, plausible):
    """Return (text, name) when the candidate passes every check, or None.

    The whole read must decode strictly. The text must hold no C1 control
    character, because real text does not hold them. When readability.py
    loads, the text must also pass its _is_plausible test.
    """
    try:
        text = _strict_decode(data, name, truncated)
    except (UnicodeDecodeError, LookupError, TypeError, ValueError):
        return None
    # A codec such as base64 gives bytes. It is not a text encoding.
    if not isinstance(text, str) or _C1_CHARS.search(text):
        return None
    if plausible is not None:
        try:
            if not plausible(text):
                return None
        except Exception:  # A broken test cannot pass a candidate.
            return None
    return text, name


_NOT_LOADED = object()
_readability_checks = _NOT_LOADED


def _load_readability_checks():
    """Return (_is_plausible or None, the _CODE_PAGES tuple or ()).

    Both names come from Codes/docreview/readability.py. The import happens
    on the first use and in the same way as in survey_tools.py, so this
    module still imports on a machine that has only the readiness half. The
    result of the first try is kept.
    """
    global _readability_checks
    if _readability_checks is _NOT_LOADED:
        _readability_checks = _import_readability_checks()
    return _readability_checks


def _import_readability_checks():
    missing = (None, ())
    try:
        docreview = Path(__file__).resolve().parent.parent / "docreview"
        if str(docreview) not in sys.path:
            sys.path.insert(0, str(docreview))
        import readability  # noqa: PLC0415

        # A different module with the same name is not the helper.
        if Path(readability.__file__).resolve().parent != docreview:
            return missing
    except Exception:  # A missing module or dependency turns the helper off.
        return missing
    plausible = getattr(readability, "_is_plausible", None)
    code_pages = getattr(readability, "_CODE_PAGES", None)
    if not callable(plausible):
        plausible = None
    if not isinstance(code_pages, (tuple, list)) \
            or not all(isinstance(page, str) for page in code_pages):
        code_pages = ()
    return plausible, tuple(code_pages)


# Type detection.

def _match_signature(data: bytes):
    for magic, mime, name in _MAGIC:
        if data.startswith(magic):
            return mime, name
    if data.startswith(b"<stata_dta>"):
        found = _STATA_XML_RELEASE.match(data)
        release = found.group(1).decode("ascii") if found \
            else "117 or later"
        return "application/x-stata-dta", f"Stata dta (release {release})"
    # A legacy Stata file starts with the release (104 to 115), the byte
    # order (1 or 2), the file type (always 1), and a zero byte.
    if len(data) >= 4 and 104 <= data[0] <= 115 and data[1] in (1, 2) \
            and data[2] == 1 and data[3] == 0:
        return "application/x-stata-dta", f"Stata dta (release {data[0]})"
    if _BZIP2.match(data):
        return "application/x-bzip2", "bzip2"
    return None


def _read_at(handle, offset: int, count: int) -> bytes:
    handle.seek(offset)
    return handle.read(count)


def _ooxml_type(handle, size: int, notes: list[str]):
    """Return (MIME type, short name) for an Office Open XML ZIP, or None.

    The check reads member names only. It extracts nothing. A package needs
    [Content_Types].xml and a member under word/, xl/, or ppt/. The offset
    that the directory gives for [Content_Types].xml must hold a local file
    header with that same name, so a forged directory with no members
    behind it stays a ZIP.
    """
    directory = _zip_directory(handle, size)
    if directory is None:
        return None
    start, length, shift = directory
    if length > ZIP_DIRECTORY_CEILING:
        notes.append(
            f"The ZIP central directory claims {length} bytes, which is more "
            f"than the ceiling of {ZIP_DIRECTORY_CEILING} bytes, so the tool "
            "did not list the member names.")
        return None
    if start < 0 or start + length > size:
        return None
    scan = _scan_central_directory(handle, start, length, shift)
    if scan is None:
        return None
    content_types_at, prefixes = scan
    if content_types_at is None \
            or not _local_header_at(handle, content_types_at, size):
        return None
    for prefix, mime, short in _OOXML_TYPES:
        if prefix in prefixes:
            return mime, short
    return None


def _zip_directory(handle, size: int):
    """Return (start, declared length, offset shift) of the directory.

    The search follows the zipfile module. The end record is the last 22
    bytes when the archive has no comment. Otherwise it is the last
    signature in the final 22 + 65535 bytes. A ZIP64 locator right before
    the end record points to a ZIP64 end record right before the locator.
    The directory ends where those records start. The shift is the
    difference between the real start and the recorded start. It is not
    zero when other bytes come before the archive.
    """
    if size < _ZIP_END.size:
        return None
    tail_start = max(0, size - _ZIP_END.size - _ZIP_COMMENT_MAX)
    tail = _read_at(handle, tail_start, size - tail_start)
    if len(tail) != size - tail_start:
        return None
    last = len(tail) - _ZIP_END.size
    if tail[last:last + 4] == b"PK\x05\x06" and tail[-2:] == b"\x00\x00":
        found = last
    else:
        found = tail.rfind(b"PK\x05\x06")
        if found < 0 or found + _ZIP_END.size > len(tail):
            return None
    fields = _ZIP_END.unpack_from(tail, found)
    length, recorded = fields[5], fields[6]
    end = tail_start + found
    locator_at = end - _ZIP64_LOCATOR.size
    if locator_at >= 0:
        locator = _read_at(handle, locator_at, _ZIP64_LOCATOR.size)
        if len(locator) == _ZIP64_LOCATOR.size \
                and locator[:4] == b"PK\x06\x07":
            _, disk, _, disks = _ZIP64_LOCATOR.unpack(locator)
            if disk != 0 or disks > 1:
                return None
            record_at = locator_at - _ZIP64_END.size
            if record_at >= 0:
                record = _read_at(handle, record_at, _ZIP64_END.size)
                if len(record) == _ZIP64_END.size \
                        and record[:4] == b"PK\x06\x06":
                    values = _ZIP64_END.unpack(record)
                    length, recorded = values[8], values[9]
                    end = record_at
    start = end - length
    return start, length, start - recorded


def _scan_central_directory(handle, start: int, length: int, shift: int):
    """Return (local header offset of [Content_Types].xml or None, prefixes).

    The scan reads the directory in chunks of HASH_CHUNK_BYTES and keeps no
    record per member, so the memory stays small for any member count.
    prefixes is the set of Office prefixes that a member name starts with.
    The call returns None for a damaged directory.
    """
    handle.seek(start)
    unread = length
    buffer = b""
    at = 0
    parsed = 0
    content_types_at = None
    prefixes: set[bytes] = set()
    while parsed < length:
        if unread and len(buffer) - at < _ZIP_ENTRY_MAX:
            chunk = handle.read(min(HASH_CHUNK_BYTES, unread))
            if not chunk:
                return None
            unread -= len(chunk)
            buffer = buffer[at:] + chunk
            at = 0
        if len(buffer) - at < _ZIP_CENTRAL.size:
            return None
        fields = _ZIP_CENTRAL.unpack_from(buffer, at)
        if fields[0] != b"PK\x01\x02":
            return None
        name_len, extra_len, comment_len = fields[12], fields[13], fields[14]
        entry = _ZIP_CENTRAL.size + name_len + extra_len + comment_len
        if len(buffer) - at < entry:
            return None
        name_at = at + _ZIP_CENTRAL.size
        name = buffer[name_at:name_at + name_len]
        if content_types_at is None and name == _CONTENT_TYPES_NAME:
            offset = fields[18]
            if offset == 0xFFFFFFFF:
                extra_at = name_at + name_len
                offset = _zip64_header_offset(
                    buffer[extra_at:extra_at + extra_len], fields)
                if offset is None:
                    return None
            content_types_at = offset + shift
        for prefix, _, _ in _OOXML_TYPES:
            if name.startswith(prefix):
                prefixes.add(prefix)
        at += entry
        parsed += entry
    return content_types_at, prefixes


def _zip64_header_offset(extra: bytes, fields) -> int | None:
    """Return the local header offset from a ZIP64 extra field, or None.

    The ZIP64 field (tag 1) holds the uncompressed size, the compressed
    size, and the offset, in that order. It holds a size only when the
    32-bit field has the value 0xFFFFFFFF.
    """
    at = 0
    while at + _ZIP_EXTRA_HEADER.size <= len(extra):
        tag, body_len = _ZIP_EXTRA_HEADER.unpack_from(extra, at)
        body = extra[at + _ZIP_EXTRA_HEADER.size:
                     at + _ZIP_EXTRA_HEADER.size + body_len]
        if tag == 1:
            skip = 8 * sum(1 for value in (fields[11], fields[10])
                           if value == 0xFFFFFFFF)
            if len(body) < skip + 8:
                return None
            return struct.unpack_from("<Q", body, skip)[0]
        at += _ZIP_EXTRA_HEADER.size + body_len
    return None


def _local_header_at(handle, offset: int, size: int) -> bool:
    """Return True when a local header for [Content_Types].xml is at offset.

    The signature alone is not enough. Every ZIP file starts with it, and
    other bytes can hold it too. The name length field and the name that
    follows the fixed part must also match, as zipfile writes them.
    """
    count = _ZIP_LOCAL.size + len(_CONTENT_TYPES_NAME)
    if offset < 0 or offset + count > size:
        return False
    header = _read_at(handle, offset, count)
    if len(header) != count or header[:4] != b"PK\x03\x04":
        return False
    name_len = _ZIP_LOCAL.unpack_from(header)[10]
    return name_len == len(_CONTENT_TYPES_NAME) \
        and header[_ZIP_LOCAL.size:] == _CONTENT_TYPES_NAME


def _text_type(text: str, complete: bool) -> str:
    head = text.lstrip("\ufeff \t\r\n\x0b\x0c")
    if head.startswith("<?xml"):
        return "application/xml"
    lower = head[:16].lower()
    if lower.startswith("<!doctype html") or lower.startswith("<html"):
        return "text/html"
    # JSON needs the whole file. A top-level object or array is required,
    # because a lone number or word also parses as JSON.
    if complete and head.startswith(("{", "[")):
        try:
            json.loads(text)
            return "application/json"
        except (ValueError, RecursionError):
            pass
    return "text/plain"


def _detect(data: bytes, truncated: bool, bom, decoded, handle, size: int,
            notes: list[str]):
    """Return (detected_type, signature, detection_basis)."""
    if not data:
        return "inode/x-empty", None, "empty"
    found = _match_signature(data)
    if found is not None:
        mime, name = found
        if data.startswith(b"PK\x03\x04"):
            office = _ooxml_type(handle, size, notes)
            if office is not None:
                mime, name = office[0], f"ZIP (Office Open XML {office[1]})"
        return mime, name, "content_signature"
    if bom is not None:
        return _text_type(decoded[0], not truncated), bom[2], \
            "content_signature"
    if decoded is not None:
        return _text_type(decoded[0], not truncated), None, "text_heuristic"
    return "application/octet-stream", None, "fallback"


# Content payloads and the output bound.

def _hex_rows(data: bytes, max_rows: int) -> list[dict]:
    rows = []
    for offset in range(0, min(len(data), max_rows * HEX_WIDTH), HEX_WIDTH):
        chunk = data[offset:offset + HEX_WIDTH]
        rows.append({
            "offset": offset,
            "hex": chunk.hex(" "),
            "ascii": chunk.translate(_ASCII_VIEW).decode("ascii"),
        })
    return rows


def _collect_runs(pattern, data: bytes, codec: str, cap: int):
    runs = []
    for found in pattern.finditer(data):
        if len(runs) >= cap:
            break
        runs.append((found.start(), found.group().decode(codec), codec))
    return runs


def _extract_strings(data: bytes):
    """Return (items, capped). capped is True when a cap shortened the list.

    Each stream keeps one run more than MAX_STRINGS. The merged list is then
    longer than MAX_STRINGS exactly when the data holds more runs than that.
    """
    runs = _collect_runs(_ASCII_RUN, data, "ascii", MAX_STRINGS + 1)
    runs += _collect_runs(_UTF16LE_RUN, data, "utf-16-le", MAX_STRINGS + 1)
    runs.sort(key=lambda run: run[0])
    capped = len(runs) > MAX_STRINGS
    items = []
    for offset, text, codec in runs[:MAX_STRINGS]:
        item = {"offset": offset, "encoding": codec,
                "text": text[:MAX_STRING_CHARS]}
        if len(text) > MAX_STRING_CHARS:
            item["full_length"] = len(text)
            capped = True
        items.append(item)
    return items, capped


def _add_payload(result: dict, mode: str, kind: str, data: bytes, decoded,
                 limit: int) -> None:
    if mode == "metadata":
        _fit(result, {}, {}, limit)
        return
    payload: dict = {}
    totals: dict = {}
    capped = False
    wants_text = mode == "text" or (mode == "auto" and kind != "binary")
    if wants_text:
        if kind == "empty":
            text, encoding, basis, warning = "", None, None, None
        elif decoded is not None:
            text, encoding, basis, warning = decoded
        else:
            text = data.decode("utf-8", errors="replace")
            encoding, basis = "utf-8", "fallback"
            warning = ("The content looks binary. The text is a UTF-8 decode, "
                       "and each invalid byte shows as U+FFFD.")
        result["encoding"] = encoding
        result["encoding_basis"] = basis
        if warning is not None:
            result["warning"] = warning
        payload["text"] = text
        totals["text"] = len(text)
    if mode == "hex" or (mode == "auto" and kind == "binary"):
        row_cap = limit // _MIN_ITEM_CHARS + 2
        payload["hex"] = _hex_rows(data, row_cap)
        totals["hex"] = -(-len(data) // HEX_WIDTH)
    if mode == "strings" or (mode == "auto" and kind == "binary"):
        items, capped = _extract_strings(data)
        payload["strings"] = items
        totals["strings"] = len(items)
        result["strings_truncated"] = capped
    _fit(result, payload, totals, limit, capped)


def _json_len(value) -> int:
    return len(json.dumps(value))


def _put_path(result: dict, key: str, full_key: str, text: str) -> None:
    """Put a path in result, shortened only when it alone passes the envelope.

    A shortened path keeps its start and its end around U+2026, and the
    whole path goes in full_key. The output bound counts both fields.
    """
    if _json_len(text) <= OUTPUT_ENVELOPE_CHARS:
        result[key] = text
        return
    result[key] = _shorten_text(text, _SHORT_PATH_CHARS)
    result[full_key] = text


def _shorten_text(text: str, budget: int) -> str:
    """Return a head, U+2026, and a tail of text in budget JSON characters.

    The tail gets two thirds of the kept characters, because the end of a
    path holds the file name. Each longer choice holds every character of
    the shorter one, so the JSON length grows with it and a binary search
    finds the longest choice that fits.
    """
    if _json_len(text) <= budget:
        return text
    marker = "\u2026"
    best = marker
    low, high = 0, len(text) - 1
    while low <= high:
        keep = (low + high) // 2
        head = keep // 3
        candidate = text[:head] + marker + text[len(text) - (keep - head):]
        if _json_len(candidate) <= budget:
            best = candidate
            low = keep + 1
        else:
            high = keep - 1
    return best


def _enforce_bound(result: dict, limit: int) -> None:
    """Make the metadata fit in limit when the content cut cannot do it.

    The steps run only while the JSON is still too long. First the full
    path fields go, with a note that gives their length. Then the path,
    the link target, and the extension are shortened to a small size. The
    other metadata fields have a fixed, small size, so the result then
    fits in any limit of MIN_OUTPUT_CHARS or more.
    """
    if _json_len(result) <= limit:
        return
    for full_key, label in (("path_full", "path"),
                            ("link_target_full", "link target")):
        if full_key in result:
            length = len(result.pop(full_key))
            result["notes"].append(
                f"The full {label} has {length} characters and does not fit "
                "in the output bound, so the result leaves it out.")
    if _json_len(result) <= limit:
        return
    for key in ("path", "link_target", "extension"):
        if isinstance(result.get(key), str):
            result[key] = _shorten_text(result[key], _LAST_RESORT_CHARS)


def _lower_bound(payload: dict) -> int:
    total = 0
    for key, value in payload.items():
        total += len(value) if key == "text" else len(value) * _MIN_ITEM_CHARS
    return total


def _fit(result: dict, payload: dict, totals: dict, limit: int,
         capped: bool = False) -> None:
    """Put the payload in result and cut it until the JSON fits in limit.

    output_truncated becomes True when the returned payload is shorter than
    the payload that the inspected bytes give. The output bound and the
    strings caps both count.
    """
    result.update(payload)
    complete = all(len(payload[key]) == totals[key] for key in payload)
    if capped:
        result["output_truncated"] = True
    if complete and _lower_bound(payload) <= limit \
            and _json_len(result) <= limit:
        return
    if not payload:
        # Only metadata is left. _enforce_bound shortens it after this.
        return
    result["output_truncated"] = True
    result["notes"].append(
        f"The content was cut to keep the JSON result within {limit} "
        "characters.")
    for key, value in payload.items():
        result[key] = value[:0]
    if "strings" in payload:
        result["strings_truncated"] = True
    if _json_len(result) > limit:
        return
    if "hex" in payload and "strings" in payload:
        # Give the strings half of the free space first, then the hex rows
        # all that remains, then the strings any space the rows left.
        base = _json_len(result)
        _grow(result, "strings", payload["strings"], base + (limit - base) // 2)
        _grow(result, "hex", payload["hex"], limit)
        _grow(result, "strings", payload["strings"], limit)
    else:
        for key, value in payload.items():
            _grow(result, key, value, limit)
    if "strings" in payload:
        result["strings_truncated"] = capped \
            or len(result["strings"]) < len(payload["strings"])


def _grow(result: dict, key: str, full, limit: int) -> None:
    """Make result[key] the longest prefix of full that keeps the JSON fit.

    The current value of result[key] must already fit. The JSON length
    grows with the prefix length, so a binary search finds the answer.
    """
    ceiling = limit if isinstance(full, str) else limit // _MIN_ITEM_CHARS + 1
    low = len(result[key])
    high = min(len(full), ceiling)
    while low < high:
        middle = (low + high + 1) // 2
        result[key] = full[:middle]
        if _json_len(result) <= limit:
            low = middle
        else:
            high = middle - 1
    result[key] = full[:low]
