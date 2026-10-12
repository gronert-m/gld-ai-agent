"""One spelling for a resolved path, for a containment check.

Windows returns a resolved path longer than 260 characters with the
extended-length prefix when long-path support is off, which is usual on a
bank laptop, and returns the shorter folder above it without the prefix.
A check that a file lies inside a folder then compares two spellings of
one tree and decides the file is outside. resolved() removes the prefix,
so both sides of is_relative_to use one spelling. On macOS and Linux it is
Path.resolve().

short_paths.resolved in Codes/readiness holds the same rule, because
varprofile imports nothing from readiness. Change the two together.
"""
from __future__ import annotations

from pathlib import Path

EXTENDED_PREFIX = "\\\\?\\"
EXTENDED_UNC_PREFIX = "\\\\?\\UNC\\"


def plain_path_text(text: str) -> str:
    """The path text without the Windows extended-length prefix."""
    if text.startswith(EXTENDED_UNC_PREFIX):
        return "\\\\" + text[len(EXTENDED_UNC_PREFIX):]
    if text.startswith(EXTENDED_PREFIX):
        return text[len(EXTENDED_PREFIX):]
    return text


def resolved(path) -> Path:
    """Path(path).resolve() in one spelling. Use it on both sides."""
    return Path(plain_path_text(str(Path(path).resolve())))
