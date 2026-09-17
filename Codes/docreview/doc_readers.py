"""Content readers for the doc check.

readability.rate says how far a file opens. This module reads the text
itself and splits it into located units, so that a reader can cite
"Sheet1!B4", "slide 3" or an XML path instead of a whole file.

Every result carries one code from readability_statuses.yaml. The reader
keeps four failure kinds apart that the doc check used to report as one
"unreadable" verdict:

- unsupported: no reader exists for the extension, an optional package is
  missing on this machine, the path is not a readable regular file, or the
  file is above a size limit. A size reason always names the size and the
  limit.
- corrupted: the file claims a format, but the parse fails. A zip package
  whose directory declares sizes that cannot be true is corrupted too.
- encrypted: the file is locked with a password.
- empty: the file has zero bytes, or it opened and holds no text.

A reader that stops early on a valid file, for example at MAX_XML_DEPTH,
gives partial with a note. A reader that stops at max_units, max_chars or a
scan limit sets truncated and says which limit stopped it.

max_scan_bytes is the work budget of one call. When a caller gives it, a
reader reads at most that many bytes of the file, or of the decompressed
parts of a zip package, whether or not it finds text in them. The rating
runs on every file on every run, so it needs this bound: a file without
early text otherwise costs a walk of the whole file. When the budget stops a
reader, the text found so far gives machine_readable with truncated set, and
no text gives partial with a note. A parse error that the cut causes is not
corruption, so it never gives corrupted. The .xls reader (xlrd) and an
injected legacy_office_reader load the file whole, so the budget does not
bound them.

The size limit works in two ways. A reader that loads a plain file whole
refuses a file above max_file_bytes. A reader for a zip package (.xlsx,
.docx, .pptx, .odt) reads only the XML parts that hold text, never media,
and all of those reads go through _Package, one bounded member reader. The
declared sizes of the parts it reads count toward max_file_bytes, so a
large package full of photographs still reads, and a package whose text
parts expand above the limit is unsupported.

A zip package with more than MAX_ZIP_MEMBERS members, with a central
directory above MAX_ZIP_DIRECTORY_BYTES, or with an entry whose extra field
is above MAX_ZIP_EXTRA_BYTES, is unsupported. The reader walks the headers
of the central directory itself before zipfile reads the directory, because
zipfile builds an object for every member, and decodes every extra field,
before any other limit applies.

A location is bounded. A key, a tag, an attribute name or an identity value
keeps at most MAX_SEGMENT_CHARS characters in a location, and a whole
location keeps at most MAX_LOCATION_CHARS characters. LOCATION_CUT_MARK
shows each cut. A path that is too long keeps its end, which is nearest the
text, and a JSON or YAML path also keeps its root, such as "$" or
"document 2, $". Every unit holds its own location, and the readers build
each location in steps of bounded length, so a file of long keys or of deep
long tags costs no more memory per unit than a file of short ones.

A location stays distinct after a cut. Two long keys, tags, identity values
or attribute names that differ only after the cut would share a location, so
the second and every later one inside the same container carries an index:
an XML tag or an attribute name gets "[2]", and a JSON or YAML key gets
"['the cut key' #2]". The index goes inside the brackets of a key, because
"[2]" after a key already means item 2 of the list under that key.

A reason never quotes the text of the file. A parser message that quotes a
token of the file keeps the kind of error and its place, and it leaves the
token out.

A bad file never raises. A vanished file raises FileNotFoundError from the
first stat call, exactly like readability.rate. A bad keyword value, such as
max_units=None, raises ValueError at the call, because it is a caller error
and not a property of the file. Optional packages are imported inside the
reader that needs them, so this module imports on a machine without them.

This module does not import win32com. A caller that can read legacy .doc
and .ppt files passes legacy_office_reader to extract.
"""
from __future__ import annotations

import codecs
import contextlib
import csv
import datetime as _dt
import importlib
import io
import itertools
import json
import posixpath
import re
import stat as _stat
import struct
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import BinaryIO, Callable, Iterator
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from xml.parsers import expat

# The module is imported whole, and its functions are looked up at call
# time. readability.py can then import this module later without a
# circular import failing on a name that is not defined yet.
import readability as _readability


# ---------------------------------------------------------------------------
# public data shapes
# ---------------------------------------------------------------------------


@dataclass
class Unit:
    """One piece of extracted text and the place in the file it came from."""

    location: str
    text: str


@dataclass
class Extraction:
    """The result of one extract call.

    status is always a code from readability_statuses.yaml. units holds the
    text that came out, also for a partial result. truncated is true when a
    limit cut the reading: max_units, max_chars, or a scan limit such as
    MAX_SHEET_CELLS_SCANNED. notes says which limit did it.
    """

    status: str
    reason: str
    family: str
    units: list[Unit] = field(default_factory=list)
    truncated: bool = False
    notes: list[str] = field(default_factory=list)


# The fixed list in "Environment Prepping/readability_statuses.yaml". The
# reader returns no other code.
STATUSES = frozenset({
    "machine_readable", "image_scan", "partial", "encrypted",
    "corrupted", "unsupported", "empty",
})

EMPTY_BYTES_REASON = "the file is empty (0 bytes)"
NO_TEXT_REASON = "the file opened, and it holds no extractable text"
LEGACY_OFFICE_REASON = (
    "a legacy Word or PowerPoint file; this machine has no reader for it, "
    "and the doc check's upgrade converts it to .docx or .pptx"
)
ENTITY_REASON = "declares XML entities, which this reader does not expand"
LEGACY_WORKBOOK_REASON = "a legacy binary workbook saved under a new extension"
LEGACY_WORD_REASON = "a legacy binary Word document saved under a new extension"
LEGACY_PRESENTATION_REASON = (
    "a legacy binary presentation saved under a new extension"
)
PERMISSION_REASON = "the file cannot be opened: permission denied"
DIRECTORY_REASON = "the path is a directory, not a file"
NOT_A_FILE_REASON = "the path is not a regular file, so no reader opens it"

# An XML element deeper than this stops the reading of its part. Real
# codebooks and Office parts nest a few dozen levels. The cap keeps the
# parser's own stack of open elements small, whatever the file holds.
MAX_XML_DEPTH = 256
# A JSON or YAML container deeper than this stops the walk.
MAX_STRUCTURED_DEPTH = 256
# The .xlsx reader stops after this many cell and row elements in total.
MAX_SHEET_CELLS_SCANNED = 2_000_000
# Excel has 16,384 columns, so a row with more cell elements is not a sheet
# that Excel wrote. The reader skips the cells after this count.
MAX_ROW_CELLS_SCANNED = 16_384
# PyYAML parses in pure Python, at about 0.5 MB a second, so YAML has its own
# lower size limit.
MAX_YAML_BYTES = 5_000_000
# For the same reason, a YAML file gets this share of max_scan_bytes: one
# eighth, so 250,000 bytes of a 2,000,000-byte budget. PyYAML scans 250 KB of
# a list of nulls in about one second.
YAML_SCAN_DIVISOR = 8
# Encoding detection on a text file larger than this runs on a sample of
# this size. The whole file is then decoded with the detected encoding. The
# detectors cost about 2.5 seconds a megabyte, and they give the same answer
# on 100 KB of a syntax file as on 1 MB, so the rating of a legacy code page
# file stays well under a second.
DETECTION_SAMPLE_BYTES = 100_000
# A location names the place of a unit in the file. A key, a tag, an
# attribute name or an identity value keeps at most MAX_SEGMENT_CHARS
# characters in it, and the whole location keeps at most MAX_LOCATION_CHARS.
# Each unit holds its own location. Before these caps, one JSON key of
# 1.5 MB above 20,000 values took more than 2 GB of memory in one packet.
MAX_SEGMENT_CHARS = 80
MAX_LOCATION_CHARS = 512
# The text that marks a cut segment or a cut location.
LOCATION_CUT_MARK = "..."
# A zip package with more members than this is unsupported. zipfile builds
# one ZipInfo object and two dictionary entries per member when it opens the
# package, and _Package adds two more. A made-up .pptx with 565,005 empty
# members took 418 MB of memory to rate on a Mac, before any other limit
# applied. A real Office or OpenDocument file has a few hundred members.
MAX_ZIP_MEMBERS = 120_000
# A zip package whose central directory is larger than this is unsupported
# too. zipfile reads the whole directory into memory and keeps every member
# name, so long names cost memory that the member count does not show: a
# made-up .pptx of 20,000 members with names of 10,000 characters took
# 457 MB to rate. 120,000 members with names of 87 characters fit.
MAX_ZIP_DIRECTORY_BYTES = 16_000_000
# A zip package with an entry whose extra field is larger than this is
# unsupported too. zipfile.ZipInfo._decodeExtra copies the rest of the extra
# field once for every record in it, so the cost grows with the square of
# the length of the extra field. A made-up .pptx of 248 members, 243 of them
# with an extra field of 65,532 bytes, stays under both limits above and
# still took 2.94 seconds in one zipfile.ZipFile call, and 5.71 seconds to
# build its packet. A real zip entry has an extra field of a few dozen bytes.
MAX_ZIP_EXTRA_BYTES = 4_096

# The family names each extension. The extension, and not the content,
# picks the reader, so that the result matches what readability.rate and
# the taxonomy expect for the same file name.
_FAMILY_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "xml": (".xml",),
    "sheet": (".xlsx", ".xlsm"),
    "legacy_sheet": (".xls",),
    "delimited": (".csv", ".tsv"),
    "text": (".txt", ".md", ".asc", ".do", ".ado", ".dct", ".sps", ".sas",
             ".dcf"),
    "html": (".html", ".htm"),
    "word": (".docx",),
    "legacy_office": (".doc", ".ppt"),
    "odt": (".odt",),
    "rtf": (".rtf",),
    "presentation": (".pptx",),
    "structured": (".json", ".yaml", ".yml"),
}
FAMILY_BY_EXTENSION: dict[str, str] = {
    ext: family
    for family, extensions in _FAMILY_EXTENSIONS.items()
    for ext in extensions
}
SUPPORTED_EXTENSIONS = frozenset(FAMILY_BY_EXTENSION)

# Scanned images need OCR, and OCR is out of scope for this reader. They get
# their own reason so that a person knows why the file was not read.
OCR_IMAGE_EXTENSIONS = frozenset({".tif", ".tiff", ".jpg", ".jpeg", ".png"})

# The family name on a result for an extension that has no reader.
NO_FAMILY = "none"

LegacyOfficeReader = Callable[[Path], Extraction]


# ---------------------------------------------------------------------------
# the entry points
# ---------------------------------------------------------------------------


def extract(
    path: Path | str,
    *,
    max_file_bytes: int = 50_000_000,
    max_units: int = 20_000,
    max_chars: int = 2_000_000,
    legacy_office_reader: LegacyOfficeReader | None = None,
    max_scan_bytes: int | None = None,
) -> Extraction:
    """Read the text of one file into located units.

    The order of checks is the same as readability.rate. A path that is not
    a readable regular file is unsupported first. A zero-byte file is empty
    next. An extension without a reader is unsupported next. Then the family
    reader runs. Any exception from a family reader becomes a corrupted
    result, because a reader that fails on a file has found a file it cannot
    parse. Only path.stat() raises, when the file vanished, and a bad
    keyword value raises ValueError before the file is touched.

    max_scan_bytes None means that only max_file_bytes bounds the reading.
    A number is the work budget that the module docstring describes.
    """
    _check_count("max_file_bytes", max_file_bytes)
    _check_count("max_units", max_units)
    _check_count("max_chars", max_chars)
    if max_scan_bytes is not None:
        _check_count("max_scan_bytes", max_scan_bytes)
    if legacy_office_reader is not None and not callable(legacy_office_reader):
        raise ValueError(
            "legacy_office_reader must be a callable or None, not "
            f"{legacy_office_reader!r}"
        )

    path = Path(path)
    ext = path.suffix.lower()
    family = FAMILY_BY_EXTENSION.get(ext)
    shown = family or NO_FAMILY

    try:
        info = path.stat()
    except PermissionError:
        return Extraction("unsupported", PERMISSION_REASON, shown)
    if _stat.S_ISDIR(info.st_mode):
        return Extraction("unsupported", DIRECTORY_REASON, shown)
    if not _stat.S_ISREG(info.st_mode):
        return Extraction("unsupported", NOT_A_FILE_REASON, shown)
    size = info.st_size

    if size == 0:
        return Extraction("empty", EMPTY_BYTES_REASON, shown)
    if family is None:
        return Extraction("unsupported", _unsupported_reason(ext), NO_FAMILY)
    try:
        with path.open("rb"):
            pass
    except PermissionError:
        return Extraction("unsupported", PERMISSION_REASON, family)

    limits = _Limits(max_file_bytes, max_units, max_chars, max_scan_bytes)
    try:
        if family == "legacy_office":
            return _read_legacy_office(path, size, limits, legacy_office_reader)
        return _READERS[family](path, size, limits)
    except PermissionError:
        return Extraction("unsupported", PERMISSION_REASON, family)
    except Exception as exc:  # noqa: BLE001 - a bad file never raises
        return Extraction(
            "corrupted",
            f"the {family} reader could not parse the file: "
            f"{type(exc).__name__}: {_short(str(exc), 200)}",
            family,
        )


def _check_count(name: str, value) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a whole number of 0 or more, not {value!r}")


def render(extraction: Extraction, max_chars: int) -> str:
    """Write the units as "[location] text" lines, within max_chars.

    Each unit starts on its own line. A text unit can hold line breaks of
    its own, because a block of 40 source lines keeps its layout. The render
    keeps whole units only. When units do not fit, a closing note says how
    many of them the render cut. When the extraction itself was truncated, a
    second note says so, because the file then can hold more text than any
    render can show. Only a max_chars smaller than the closing notes gives a
    longer result, because the notes are always kept.
    """
    lines = [f"[{unit.location}] {unit.text}" for unit in extraction.units]
    tail: list[str] = []
    if extraction.truncated:
        tail.append(
            "[note: the extraction stopped at one of its limits, so the file "
            "can hold more text than these units]"
        )

    if _joined_length(lines + tail) <= max_chars:
        return "\n".join(lines + tail)

    total = len(lines)
    longest_note = _render_cut_note(total, total, max_chars)
    budget = max_chars - _joined_length([longest_note] + tail) - 1
    kept: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + (1 if kept else 0)
        if used + cost > budget:
            break
        kept.append(line)
        used += cost
    note = _render_cut_note(total - len(kept), total, max_chars)
    return "\n".join(kept + [note] + tail)


def _render_cut_note(cut: int, total: int, max_chars: int) -> str:
    return (
        f"[note: the render cut {cut} of {total} units to stay within "
        f"{max_chars} characters]"
    )


def _joined_length(parts: list[str]) -> int:
    return sum(len(part) for part in parts) + max(len(parts) - 1, 0)


# ---------------------------------------------------------------------------
# shared machinery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Limits:
    max_file_bytes: int
    max_units: int
    max_chars: int
    max_scan_bytes: int | None = None


class _Scan:
    """The byte budget of one reading, shared by every stream it opens.

    used counts the bytes that the streams gave to a reader. exhausted is
    true when a stream refused bytes because the budget was spent and the
    file or the part had more. A reader checks exhausted when a parse fails,
    because a parse that stops at the budget fails on a document that is
    not broken.
    """

    __slots__ = ("limit", "used", "exhausted")

    def __init__(self, limit: int | None):
        self.limit = limit
        self.used = 0
        self.exhausted = False

    def left(self) -> int | None:
        return None if self.limit is None else max(self.limit - self.used, 0)

    @property
    def note(self) -> str:
        return (f"the reader stopped after scanning {self.limit:,} bytes "
                f"(max_scan_bytes={self.limit}), so the file holds more than "
                "it read")


class _ScanStream:
    """A file stream that stops at the scan budget.

    tail is given once, at the first read after the budget ran out, when
    the file holds more bytes. The XML reader gives the empty element <a/>.
    Inside a text node, that element makes the parser hand over the text
    read so far, and the walk emits it. Everywhere else it adds no text: in
    a tag or an attribute value it is a syntax error, which the cut
    explains, and in a comment it is comment text.
    """

    def __init__(self, raw: BinaryIO, scan: _Scan, tail: bytes = b""):
        self.raw = raw
        self.scan = scan
        self.tail = tail

    def read(self, size: int = -1) -> bytes:
        left = self.scan.left()
        if left is not None:
            if left == 0:
                if not self.scan.exhausted and self.raw.read(1):
                    self.scan.exhausted = True
                    return self.tail
                return b""
            if size is None or size < 0 or size > left:
                size = left
        data = self.raw.read(-1 if size is None else size)
        self.scan.used += len(data)
        return data

    def close(self) -> None:
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def _read_scanned(path: Path, scan: _Scan) -> bytes:
    """The bytes of a plain file, at most what the scan budget allows."""
    with path.open("rb") as handle:
        left = scan.left()
        if left is None:
            data = handle.read()
        else:
            data = handle.read(left)
            if handle.read(1):
                scan.exhausted = True
    scan.used += len(data)
    return data


def _blank(family: str, scan: _Scan) -> Extraction:
    """A text that holds only white space: empty, or partial after a cut."""
    if scan.exhausted:
        return Extraction("partial", scan.note, family, [], True, [scan.note])
    return Extraction("empty", NO_TEXT_REASON, family)


def _cut_short(family: str, scan: _Scan) -> Extraction:
    """The budget stopped a reader before it found any text."""
    return Extraction("partial", scan.note, family, [], True, [scan.note])


class _Collector:
    """Collects units and stops honestly at max_units and max_chars.

    add returns False when the reader must stop. A blank text is not a unit,
    and it does not use the budget. found_text records whether the file had
    any text at all, so that a cut at zero units is not reported as empty.

    A location can be an object that becomes a string later. The XML reader
    uses this, because the path of an element depends on siblings that come
    after it. _result turns every location into a string.
    """

    def __init__(self, limits: _Limits):
        self.max_units = limits.max_units
        self.max_chars = limits.max_chars
        self.units: list[Unit] = []
        self.chars = 0
        self.truncated = False
        self.found_text = False
        self.cut_notes: list[str] = []
        self._stop: tuple[str, object] | None = None

    @property
    def full(self) -> bool:
        return self.truncated

    @property
    def limit_note(self) -> str:
        if self._stop is None:
            return ""
        kind, location = self._stop
        if kind == "units":
            return (f"the extraction stopped at max_units={self.max_units}, "
                    "and the file holds more units")
        if kind == "chars":
            return (f"the extraction stopped at max_chars={self.max_chars}, "
                    "and the file holds more text")
        return (f"the extraction stopped at max_chars={self.max_chars}; "
                f"the unit at {location} was cut short")

    def add(self, location, text: str | None) -> bool:
        if text is None or not text.strip():
            return not self.truncated
        self.found_text = True
        if self.truncated:
            return False
        if len(self.units) >= self.max_units:
            self._halt("units", None)
            return False
        remaining = self.max_chars - self.chars
        if remaining <= 0:
            self._halt("chars", None)
            return False
        if len(text) > remaining:
            self.units.append(Unit(location, text[:remaining]))
            self.chars += remaining
            self._halt("cut", location)
            return False
        self.units.append(Unit(location, text))
        self.chars += len(text)
        return True

    def mark_cut(self, note: str) -> None:
        """Record a limit that skipped content, and keep reading."""
        if note not in self.cut_notes:
            self.cut_notes.append(note)

    def checkpoint(self) -> tuple:
        return (len(self.units), self.chars, self.found_text, self.truncated,
                self._stop, len(self.cut_notes))

    def rollback(self, mark: tuple) -> None:
        """Forget the units of a part that failed to parse."""
        count, chars, found, truncated, stop, cuts = mark
        del self.units[count:]
        del self.cut_notes[cuts:]
        self.chars, self.found_text, self.truncated, self._stop = (
            chars, found, truncated, stop)

    def _halt(self, kind: str, location) -> None:
        self.truncated = True
        self._stop = (kind, location)


def _result(
    family: str,
    collector: _Collector,
    failures: list[str],
    parts_ok: int,
    notes: list[str] | None = None,
    incomplete: list[str] | None = None,
    scan: _Scan | None = None,
) -> Extraction:
    """Turn a finished collector into an Extraction.

    Failed parts with nothing read give corrupted. Failed parts next to
    parts that parsed give partial, and the units that did come out stay in
    the result. A reader that stopped early on a valid file, listed in
    incomplete, gives partial. A clean parse without text gives empty,
    unless a scan limit skipped content, which gives partial. A spent scan
    budget counts as a scan limit.
    """
    if scan is not None and scan.exhausted:
        collector.mark_cut(scan.note)
    for unit in collector.units:
        # Each reader builds a bounded location. The cut here holds every
        # reader to MAX_LOCATION_CHARS, a sheet name included.
        unit.location = _cut_location(str(unit.location))
    incomplete = list(incomplete or [])
    all_notes = (list(failures) + list(notes or []) + incomplete
                 + list(collector.cut_notes))
    if collector.truncated:
        all_notes.append(collector.limit_note)
    truncated = collector.truncated or bool(collector.cut_notes)

    if failures:
        if parts_ok or collector.units:
            if len(failures) == 1:
                reason = f"one part did not parse: {failures[0]}"
            else:
                reason = (
                    f"{len(failures)} parts did not parse; "
                    f"the first: {failures[0]}"
                )
            return Extraction("partial", reason, family, collector.units,
                              truncated, all_notes)
        return Extraction("corrupted", failures[0], family, [], False,
                          all_notes)

    if incomplete:
        if len(incomplete) == 1:
            reason = incomplete[0]
        else:
            reason = (f"{len(incomplete)} parts stopped early; "
                      f"the first: {incomplete[0]}")
        return Extraction("partial", reason, family, collector.units,
                          truncated, all_notes)

    if not collector.found_text:
        if collector.cut_notes:
            return Extraction("partial", collector.cut_notes[0], family, [],
                              True, all_notes)
        return Extraction("empty", NO_TEXT_REASON, family, [], False,
                          all_notes)
    reason = (
        f"the file opened, and {len(collector.units)} text units "
        "were extracted"
    )
    return Extraction("machine_readable", reason, family, collector.units,
                      truncated, all_notes)


def _unsupported_reason(ext: str) -> str:
    if ext in OCR_IMAGE_EXTENSIONS:
        return f"an image file ({ext}); this reader does not run OCR"
    if not ext:
        return "the file has no extension, so no reader applies"
    return f"no reader handles the {ext} extension"


def _optional(module_name: str):
    """Import an optional package, or return None when it is not there.

    Any failure counts as missing, because a broken install cannot read the
    file either.
    """
    try:
        return importlib.import_module(module_name)
    except Exception:  # noqa: BLE001
        return None


def _missing_package(family: str, package: str) -> Extraction:
    return Extraction(
        "unsupported",
        f"the {package} package is not installed, so this machine cannot "
        "read this format",
        family,
    )


def _too_large(family: str, size: int, limits: _Limits,
               limit: int | None = None) -> Extraction | None:
    """Refuse a file that the reader would load whole above its limit.

    readability_statuses.yaml has no code for a size limit. unsupported is
    the closest code, because the reader refuses the file before it opens
    it, and the reason names the size and the limit.
    """
    limit = limits.max_file_bytes if limit is None else limit
    if size <= limit:
        return None
    return Extraction(
        "unsupported",
        f"the file is {size:,} bytes, above this reader's limit of "
        f"{limit:,} bytes",
        family,
    )


def _decode_note(encoding: str) -> list[str]:
    if encoding.lower().replace("_", "-") in ("utf-8", "ascii"):
        return []
    return [f"decoded as {encoding}"]


def _short(text: str, limit: int = 60) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _cut_segment(text: str) -> str:
    """A key, a tag or a name, cut to MAX_SEGMENT_CHARS characters."""
    if len(text) <= MAX_SEGMENT_CHARS:
        return text
    return text[:MAX_SEGMENT_CHARS - len(LOCATION_CUT_MARK)] + LOCATION_CUT_MARK


def _cut_location(location: str, keep: int = 0) -> str:
    """A location of at most MAX_LOCATION_CHARS characters.

    A longer location keeps its first keep characters, such as the "$" of a
    JSON path, then LOCATION_CUT_MARK, then its end. A path that grows one
    step at a time and is cut after each step gives the same text as a cut
    of the whole path, so a reader never needs to build the whole path.
    """
    if len(location) <= MAX_LOCATION_CHARS:
        return location
    keep = min(keep, MAX_LOCATION_CHARS // 2)
    end = MAX_LOCATION_CHARS - keep - len(LOCATION_CUT_MARK)
    return location[:keep] + LOCATION_CUT_MARK + location[-end:]


# A quoted piece of a parser message. Parsers quote the text of the file at
# the place where they stopped, such as a tag, a keyword or a value.
_QUOTED_PIECE = re.compile(r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*\"""")
# A quoted piece that is not text of the file stays: a PyYAML token name such
# as '<block end>', or one punctuation character such as ':'.
_KEPT_PIECE = re.compile(r"""(['"])(?:<[a-z ]+>|[^\w\s'"\\])\1""")


def _without_quoted_text(message: str) -> str:
    """A parser message without the quoted pieces of the file's text."""
    kept = _QUOTED_PIECE.sub(
        lambda match: match.group(0) if _KEPT_PIECE.fullmatch(match.group(0)) else "",
        message)
    return " ".join(kept.split()).replace(" ,", ",")


def _xml_error_text(exc: BaseException) -> str:
    """The kind of an XML parse error and its place, without the file's text.

    expat names each error with a fixed message and gives the line and the
    column. ElementTree can add the name of an undefined entity to that
    message, so the message comes from the error code. The name of an
    unknown encoding is text of the file, so that error gets a fixed
    sentence. Any other error keeps its message without quoted pieces.
    """
    code = getattr(exc, "code", None)
    if isinstance(exc, (ET.ParseError, expat.ExpatError)) and isinstance(code, int):
        message = expat.ErrorString(code)
        position = getattr(exc, "position", None) or (
            getattr(exc, "lineno", None), getattr(exc, "offset", None))
        if message and position[0] is not None:
            return f"{message}: line {position[0]}, column {position[1]}"
        if message:
            return message
    if isinstance(exc, LookupError) and str(exc).startswith("unknown encoding"):
        return ("the XML declaration names an encoding that this reader does not "
                f"know ({type(exc).__name__})")
    return _short(_without_quoted_text(str(exc)), 200) or type(exc).__name__


def _quote(value: str) -> str:
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    return "'" + value.replace("'", "&apos;") + "'"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _split_tag(tag: str) -> tuple[str, str]:
    if tag.startswith("{") and "}" in tag:
        namespace, local = tag[1:].split("}", 1)
        return namespace, local
    return "", tag


# ---------------------------------------------------------------------------
# text decoding with a bounded detection sample
# ---------------------------------------------------------------------------


_CONTROL_CHARACTERS = tuple(chr(code) for code in range(32) if chr(code) not in "\t\r\n")


def _plausible(text: str) -> bool:
    """readability._is_plausible, with the count done by str.count in C."""
    if not text:
        return True
    controls = sum(map(text.count, _CONTROL_CHARACTERS))
    return controls / len(text) < 0.01


def _utf8_safe_sample(sample: bytes) -> bytes:
    """Cut a sample back to a whole UTF-8 character when it is UTF-8.

    A sample that stops inside a multibyte character would fail to decode
    as UTF-8, and the detectors would then guess a wrong code page.
    """
    try:
        _, consumed = codecs.utf_8_decode(sample, "strict", False)
    except UnicodeDecodeError:
        return sample
    return sample[:consumed]


def _codec_key(encoding: str) -> str:
    try:
        return codecs.lookup(encoding).name
    except LookupError:
        return encoding.lower()


def _drop_cut_character(raw: bytes) -> bytes:
    """Remove a character that the scan budget cut in two at the end.

    A decode of the cut bytes would otherwise fail on the last character,
    and a code page that accepts every byte would then win. The check knows
    UTF-8 and the byte-order marks. _decode_bytes handles the other codecs
    that use more than one byte for a character.
    """
    for bom, encoding in _readability._BOMS:
        if not raw.startswith(bom):
            continue
        if encoding == "utf-32":
            return raw[:len(raw) - len(raw) % 4]
        if encoding == "utf-16":
            end = len(raw) - len(raw) % 2
            if end >= 4:
                order = "big" if raw.startswith(b"\xfe\xff") else "little"
                if 0xD800 <= int.from_bytes(raw[end - 2:end], order) <= 0xDBFF:
                    end -= 2
            return raw[:end]
        break
    return _utf8_safe_sample(raw)


def _strict_decode(raw: bytes, encoding: str, cut: bool) -> str:
    """raw.decode(encoding), which forgives only a character cut at the end."""
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError as exc:
        if not cut or exc.start < len(raw) - 4:
            raise
        return raw[:exc.start].decode(encoding)


def _decode_bytes(raw: bytes, cut: bool = False) -> tuple[str | None, str]:
    """(text, encoding), or (None, "") when no plausible decode exists.

    A file up to DETECTION_SAMPLE_BYTES goes through readability.decode_text
    unchanged, so it reads the same way as in the rest of the doc check. A
    larger file runs the same detection on a sample of that size, because
    the detectors take minutes on 50 MB. The whole file is then decoded with
    the detected encoding. When the bytes after the sample do not fit, the
    detection runs once more on a sample that starts at the first byte that
    failed. The code pages that decode_text tries last come after that.

    cut says that the scan budget stopped the reading, so the last
    character can be incomplete. That character is left out.
    """
    if cut:
        raw = _drop_cut_character(raw)
    if len(raw) <= DETECTION_SAMPLE_BYTES:
        return _readability.decode_text(raw)
    for bom, encoding in _readability._BOMS:
        if raw.startswith(bom):
            try:
                return raw.decode(encoding), encoding
            except (UnicodeDecodeError, LookupError):
                break

    _, guess = _readability.decode_text(
        _utf8_safe_sample(raw[:DETECTION_SAMPLE_BYTES]))
    queue = [guess] if guess else []
    fallbacks = ["utf-8", *_readability._CODE_PAGES]
    tried: set[str] = set()
    window_used = False
    while queue or fallbacks:
        encoding = queue.pop(0) if queue else fallbacks.pop(0)
        key = _codec_key(encoding)
        if key in tried:
            continue
        tried.add(key)
        try:
            text = _strict_decode(raw, encoding, cut)
        except UnicodeDecodeError as exc:
            if not window_used:
                window_used = True
                window = raw[exc.start:exc.start + DETECTION_SAMPLE_BYTES]
                _, guess = _readability.decode_text(window)
                if guess:
                    queue.append(guess)
            continue
        except LookupError:
            continue
        if _plausible(text):
            return text, encoding
    return None, ""


# ---------------------------------------------------------------------------
# streaming XML without entity expansion
# ---------------------------------------------------------------------------


class _EntityDeclared(Exception):
    """The XML declares an entity, which this reader refuses."""


class _TooDeep(Exception):
    """An element opened deeper than MAX_XML_DEPTH."""


class _WrongRoot(Exception):
    """The main part of a package holds a different kind of document."""


class _PrologDone(Exception):
    pass


def _refuse_entities(stream: BinaryIO) -> None:
    """Raise _EntityDeclared when the prolog declares an entity.

    Entity declarations can stand only in the DOCTYPE, before the root
    element. expat parses the prolog and calls the handler at the first
    declaration, before any reference to the entity, so an expansion attack
    stops before it expands anything. The pass stops at the root start tag.
    A syntax error is left to the main parse, which reports it.
    """
    parser = expat.ParserCreate(namespace_separator="}")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def refuse(*_args) -> None:
        raise _EntityDeclared()

    def stop(*_args) -> None:
        raise _PrologDone()

    parser.EntityDeclHandler = refuse
    parser.UnparsedEntityDeclHandler = refuse
    parser.StartElementHandler = stop
    try:
        while True:
            # Small reads, because the pass usually stops within the first
            # kilobyte or two, and every byte it reads counts toward the scan
            # budget, also for a zip part that the main pass reads again.
            chunk = stream.read(1 << 10)
            parser.Parse(chunk, not chunk)
            if not chunk:
                return
    except (_PrologDone, expat.ExpatError):
        return


def _iter_xml(open_stream: Callable[[], BinaryIO],
              keep: frozenset[str] = frozenset()) -> Iterator[tuple[str, ET.Element]]:
    """Yield ("start" | "end", element) pairs from ElementTree.iterparse.

    The prolog pass runs first on its own stream, and refuses entities. The
    main pass keeps memory flat: after an end event, the element leaves its
    parent, so no element collects children. ElementTree still sets the tail
    of a detached element, so a consumer that holds the element reads its
    tail at the next sibling's start or at the parent's end. The children of
    an element whose local name is in keep stay attached until that element
    ends, so a consumer can read a small record, such as a cell, as a tree.
    A start tag deeper than MAX_XML_DEPTH raises _TooDeep.
    """
    with open_stream() as stream:
        _refuse_entities(stream)
    limit = MAX_XML_DEPTH
    with open_stream() as stream:
        elements: list[ET.Element] = []
        if not keep:
            for event, element in ET.iterparse(stream, events=("start", "end")):
                if event == "start":
                    if len(elements) >= limit:
                        raise _TooDeep()
                    elements.append(element)
                    yield event, element
                else:
                    yield event, element
                    elements.pop()
                    if elements:
                        # The element is the only child left in its parent,
                        # because every earlier child left at its own end.
                        del elements[-1][:]
            return
        flags: list[bool] = []
        kept = 0
        for event, element in ET.iterparse(stream, events=("start", "end")):
            if event == "start":
                if len(elements) >= limit:
                    raise _TooDeep()
                tag = element.tag
                flag = tag[tag.rfind("}") + 1:] in keep
                elements.append(element)
                flags.append(flag)
                kept += flag
                yield event, element
            else:
                yield event, element
                elements.pop()
                if flags.pop():
                    kept -= 1
                if elements and not kept:
                    elements[-1].remove(element)


def _depth_note(what: str) -> str:
    return (f"{what} nests deeper than {MAX_XML_DEPTH} levels, so the reader "
            "stopped at that depth and did not read the rest")


class _TranscodedStream:
    """A byte stream that decodes a file and yields UTF-8 for the parser.

    The encoding in the XML declaration is removed, because the bytes that
    reach the parser are UTF-8.
    """

    def __init__(self, raw: BinaryIO, encoding: str):
        self.raw = raw
        self.decoder = codecs.getincrementaldecoder(encoding)("strict")
        self.buffer = b""
        self.first = True
        self.done = False

    def read(self, size: int = -1) -> bytes:
        while not self.done and (size < 0 or len(self.buffer) < size):
            chunk = self.raw.read(1 << 16)
            text = self.decoder.decode(chunk, not chunk)
            if self.first:
                self.first = False
                text = _XML_ENCODING_DECLARATION.sub(r"\1", text.lstrip("\ufeff"), count=1)
            self.buffer += text.encode("utf-8")
            if not chunk:
                self.done = True
        if size < 0:
            data, self.buffer = self.buffer, b""
        else:
            data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data

    def close(self) -> None:
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


_XML_ENCODING_DECLARATION = re.compile(
    r"^(\s*<\?xml[^>]*?)\s+encoding\s*=\s*(\"[^\"]*\"|'[^']*')", re.IGNORECASE
)
_XML_DECLARED_ENCODING = re.compile(
    rb"^\s*<\?xml[^>]*?encoding\s*=\s*[\"']([A-Za-z][A-Za-z0-9._-]*)[\"']"
)


def _declared_xml_encoding(head: bytes) -> str | None:
    """The encoding the XML declares, "utf-8" by default, None for UTF-16."""
    if head.startswith(b"\xef\xbb\xbf"):
        return "utf-8"
    if head.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00<", b"<\x00")):
        return None
    match = _XML_DECLARED_ENCODING.match(head[:1024])
    if match is None:
        return "utf-8"
    name = match.group(1).decode("ascii")
    return name if _is_text_codec(name) else None


def _is_text_codec(name: str) -> bool:
    """True for a codec that decodes bytes to text, such as cp1252.

    Codecs such as base64 or zlib also have names, but they turn bytes into
    bytes, and they are not an encoding for a text file.
    """
    try:
        return bool(getattr(codecs.lookup(name), "_is_text_encoding", True))
    except LookupError:
        return False


def _first_undecodable_offset(path: Path, encoding: str,
                              limit: int | None = None) -> int | None:
    """The offset of the first byte that does not decode, or None.

    With a limit, only the first limit bytes are checked, and a character
    that the limit cuts in two is not an error.
    """
    decoder = codecs.getincrementaldecoder(encoding)("strict")
    offset = 0
    with path.open("rb") as handle:
        while True:
            size = 1 << 20
            if limit is not None:
                size = min(size, limit - offset)
            chunk = handle.read(size) if size > 0 else b""
            final = not chunk and (limit is None or offset < limit)
            try:
                decoder.decode(chunk, final)
            except UnicodeDecodeError as exc:
                return max(0, offset + exc.start)
            if not chunk:
                return None
            offset += len(chunk)


def _xml_retry_encoding(path: Path, limit: int | None = None) -> str | None:
    """The encoding for the one retry of an XML file that did not parse.

    A retry happens only when the bytes do not decode in the encoding the
    file declares. The detection then runs on a bounded sample: the first
    DETECTION_SAMPLE_BYTES, or a sample of that size at the first bad byte
    when the start of the file decodes cleanly. With a scan budget, the
    check for a bad byte reads only the bytes within that budget.
    """
    with path.open("rb") as handle:
        head = handle.read(DETECTION_SAMPLE_BYTES)
    declared = _declared_xml_encoding(head)
    if declared is None:
        return None
    try:
        bad_at = _first_undecodable_offset(path, declared, limit)
    except (LookupError, ValueError):
        return None
    if bad_at is None:
        return None
    sample = head
    if bad_at >= len(head) - 4:
        with path.open("rb") as handle:
            handle.seek(bad_at)
            sample = handle.read(DETECTION_SAMPLE_BYTES)
    _, encoding = _readability.decode_text(_utf8_safe_sample(sample))
    if (not encoding or not _is_text_codec(encoding)
            or _codec_key(encoding) == _codec_key(declared)):
        return None
    return encoding


# ---------------------------------------------------------------------------
# zip packages (.xlsx .xlsm .docx .pptx .odt)
# ---------------------------------------------------------------------------


# The name of the stream that an encrypted OOXML package carries inside its
# OLE2 container, as it is stored in the OLE2 directory.
_ENCRYPTION_INFO = "EncryptionInfo".encode("utf-16-le")
# Deflate cannot expand one compressed byte into more than 1,032 bytes.
_DEFLATE_MAX_RATIO = 1032


def _ole2_verdict(path: Path, family: str, legacy_reason: str) -> Extraction | None:
    """Judge an OOXML extension whose bytes start with the OLE2 magic.

    Office wraps a password-protected .xlsx, .docx or .pptx in an OLE2
    container that holds an EncryptionInfo stream. An OLE2 file without that
    stream is an old binary file that someone renamed.
    """
    if not _readability._has_ole2_magic(path):
        return None
    if _file_contains(path, _ENCRYPTION_INFO):
        return Extraction(
            "encrypted",
            "the file is password protected: an encrypted Office package "
            "inside an OLE2 container",
            family,
        )
    return Extraction("corrupted", legacy_reason, family)


def _file_contains(path: Path, needle: bytes) -> bool:
    """Scan a file in chunks for a byte string, without loading it whole."""
    overlap = len(needle) - 1
    tail = b""
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1 << 20)
            if not chunk:
                return False
            if needle in tail + chunk:
                return True
            tail = chunk[-overlap:]


class _OverBudget(Exception):
    """A member read would take the package above max_file_bytes."""

    def __init__(self, needed: int, limit: int):
        super().__init__(f"{needed:,} bytes, above the limit of {limit:,} bytes")
        self.needed = needed
        self.limit = limit


def _over_budget(family: str, exc: _OverBudget) -> Extraction:
    return Extraction(
        "unsupported",
        f"the parts this reader reads expand to {exc.needed:,} bytes, above "
        f"this reader's limit of {exc.limit:,} bytes",
        family,
    )


class _MemberStream:
    """A zip member stream that never returns more than the declared size.

    With a scan, the decompressed bytes it returns count toward the scan
    budget, and it stops when the budget is spent.
    """

    def __init__(self, inner, declared: int, scan: _Scan | None = None):
        self.inner = inner
        self.remaining = declared
        self.scan = scan

    def read(self, size: int = -1) -> bytes:
        if self.remaining <= 0:
            return b""
        if size is None or size < 0 or size > self.remaining:
            size = self.remaining
        scan = self.scan
        if scan is not None and scan.limit is not None:
            left = scan.limit - scan.used
            if left <= 0:
                scan.exhausted = True
                return b""
            size = min(size, left)
        data = self.inner.read(size)
        self.remaining -= len(data)
        if scan is not None:
            scan.used += len(data)
        return data

    def close(self) -> None:
        self.inner.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


class _Package:
    """The one bounded member reader for a zip package.

    Every member read in this module goes through open. Before it opens a
    member, it checks the member's declared size against what is left of
    max_file_bytes, so a read that would pass the limit raises _OverBudget
    and reads nothing. The stream it returns stops at the declared size.
    A member counts once, however often it is opened. used is the running
    total of the declared sizes charged so far.

    scan is the work budget: the decompressed bytes that every stream
    returns count toward it, also when a member opens a second time.
    relationships keeps the relationships of each part that was read, so
    that no relationships part is parsed twice.
    """

    def __init__(self, archive: zipfile.ZipFile, limit: int,
                 scan_limit: int | None = None):
        self.archive = archive
        self.limit = limit
        self.infos = {info.filename: info for info in archive.infolist()}
        self._folded: dict[str, str] = {}
        for name in self.infos:
            self._folded.setdefault(name.lower(), name)
        self.charged: dict[str, int] = {}
        self.used = 0
        self.scan = _Scan(scan_limit)
        self.relationships: dict[str, list] = {}

    def find(self, name: str | None) -> str | None:
        """The member name, matched without case as OPC part names are."""
        if not name:
            return None
        if name in self.infos:
            return name
        return self._folded.get(name.lower())

    def require(self, names) -> None:
        """Raise _OverBudget now when these members together pass the limit."""
        extra = sum(self.infos[name].file_size for name in set(names)
                    if name in self.infos and name not in self.charged)
        if self.used + extra > self.limit:
            raise _OverBudget(self.used + extra, self.limit)

    def open(self, name: str) -> _MemberStream:
        info = self.infos[name]
        if name not in self.charged:
            needed = self.used + info.file_size
            if needed > self.limit:
                raise _OverBudget(needed, self.limit)
            self.charged[name] = info.file_size
            self.used = needed
        return _MemberStream(self.archive.open(info), info.file_size, self.scan)

    def read(self, name: str) -> bytes:
        with self.open(name) as stream:
            return stream.read()


def _open_package(path: Path, family: str, what: str, limits: _Limits):
    """(archive, package, None), or (None, None, a verdict).

    The verdicts come from the zip directory alone, and no member is read:
    a package with more than MAX_ZIP_MEMBERS members, a directory above
    MAX_ZIP_DIRECTORY_BYTES, or an entry whose extra field is above
    MAX_ZIP_EXTRA_BYTES is unsupported before zipfile reads its directory, a
    file that is not a zip is corrupted, a member with the encryption flag
    is encrypted, and a directory whose sizes cannot be true is corrupted.
    """
    too_many = _too_many_members(path, family)
    if too_many:
        return None, None, too_many
    try:
        archive = zipfile.ZipFile(path)
    except Exception:  # noqa: BLE001
        return None, None, Extraction(
            "corrupted",
            f"the file is not a valid zip package, so it is not a readable {what}",
            family,
        )
    infos = archive.infolist()
    verdict = _zip_encrypted(infos, family) or _impossible_sizes(
        infos, path.stat().st_size, family)
    if verdict:
        archive.close()
        return None, None, verdict
    return archive, _Package(archive, limits.max_file_bytes, limits.max_scan_bytes), None


# The zip records that _too_many_members reads, as the zip format fixes them.
_ZIP_END = struct.Struct("<4s4H2LH")            # end of central directory
_ZIP64_LOCATOR = struct.Struct("<4sLQL")        # zip64 end of central directory locator
_ZIP64_END = struct.Struct("<4sQ2H2L4Q")        # zip64 end of central directory record
_ZIP_ENTRY_SIZE = 46                            # a central directory entry before its name
_ZIP_MAX_COMMENT = 65_535
# The value a 32-bit field of the end record holds when the true value lives
# in the zip64 end record instead.
_ZIP_NO_VALUE_32 = 0xFFFF_FFFF


def _too_many_members(path: Path, family: str) -> Extraction | None:
    """Refuse a zip package above one of the three zip directory limits.

    The counts and the sizes come from the end records, before zipfile reads
    the central directory. The end of central directory record holds a
    16-bit count, and a zip64 end record, when a locator points to one,
    holds a 64-bit count. zipfile trusts neither count: it reads entries
    until the directory size in the end record is used up. This check
    therefore walks the entry headers of every package itself, from each
    start that an interpreter can use, and it stops one entry past
    MAX_ZIP_MEMBERS. The walk also reads the extra field length of each
    header, and it stops at the first entry above MAX_ZIP_EXTRA_BYTES. The
    walk costs about 0.04 seconds for 120,000 entries, against 0.28 seconds
    for the zipfile parse of the same directory, so it runs for every
    package and not only for a large directory. A file without an end record
    is left to zipfile, which rates it as not a zip package.
    """
    limit = MAX_ZIP_MEMBERS
    try:
        with path.open("rb") as handle:
            found = _zip_directory(handle)
            if found is None:
                return None
            declared, starts, size = found
            if declared > limit:
                return Extraction(
                    "unsupported",
                    f"the zip package lists {declared:,} members, above this "
                    f"reader's limit of {limit:,} members",
                    family,
                )
            if size > MAX_ZIP_DIRECTORY_BYTES:
                return Extraction(
                    "unsupported",
                    f"the zip directory is {size:,} bytes, above this reader's "
                    f"limit of {MAX_ZIP_DIRECTORY_BYTES:,} bytes",
                    family,
                )
            for start in starts:
                count, extra = _count_zip_entries(handle, start, size, limit + 1)
                if extra:
                    return Extraction(
                        "unsupported",
                        f"a zip entry has an extra field of {extra:,} bytes, above "
                        f"this reader's limit of {MAX_ZIP_EXTRA_BYTES:,} bytes",
                        family,
                    )
                if count > limit:
                    return Extraction(
                        "unsupported",
                        f"the zip directory holds more than {limit:,} members, "
                        f"although its end record declares {declared:,}; this "
                        f"reader's limit is {limit:,} members",
                        family,
                    )
    except OSError:
        return None
    return None


def _zip_directory(handle) -> tuple[int, tuple[int, ...], int] | None:
    """(largest declared count, the directory starts, largest declared size).

    The end record is found the way zipfile finds it: at the end of the
    file, or before a comment of at most 65,535 bytes. Three records can
    state the count and the size of the directory: the end record, the zip64
    end record that lies just before the locator, and the zip64 end record
    at the offset the locator gives. An older zipfile reads the record
    before the locator, and a newer one reads the record at the locator's
    offset, so this function takes the largest count and the largest size of
    all three, and it returns every directory start that one of them
    implies. The caller walks the entries from each start, so the package is
    refused whichever record the interpreter follows.

    A 32-bit field of the end record holds _ZIP_NO_VALUE_32 when the true
    value lives in the zip64 record, so a zip64 size replaces that
    placeholder instead of losing to it.
    """
    handle.seek(0, 2)
    file_size = handle.tell()
    if file_size < _ZIP_END.size:
        return None
    tail_start = max(file_size - _ZIP_MAX_COMMENT - _ZIP_END.size, 0)
    handle.seek(tail_start)
    tail = handle.read()
    if tail[-_ZIP_END.size:-_ZIP_END.size + 4] == b"PK\x05\x06" and tail[-2:] == b"\0\0":
        at = len(tail) - _ZIP_END.size
    else:
        at = tail.rfind(b"PK\x05\x06")
    if at < 0 or len(tail) - at < _ZIP_END.size:
        return None
    fields = _ZIP_END.unpack_from(tail, at)
    declared = max(fields[3], fields[4])
    size = fields[5]
    end_at = tail_start + at
    # zipfile puts the directory where the end record's size says. The
    # record's own offset field is the start of a package with nothing in
    # front of it, and it is the start zipfile uses when it trusts the
    # offset, so it is a candidate too.
    starts = {end_at - size, fields[6]}

    locator_at = end_at - _ZIP64_LOCATOR.size
    if locator_at >= 0:
        handle.seek(locator_at)
        locator = handle.read(_ZIP64_LOCATOR.size)
        if len(locator) == _ZIP64_LOCATOR.size and locator[:4] == b"PK\x06\x07":
            record_offset = _ZIP64_LOCATOR.unpack(locator)[2]
            zip64_records = _ZIP64_END.size + _ZIP64_LOCATOR.size
            for offset in dict.fromkeys((locator_at - _ZIP64_END.size, record_offset)):
                if offset < 0 or offset > file_size - _ZIP64_END.size:
                    continue
                handle.seek(offset)
                record = handle.read(_ZIP64_END.size)
                if record[:4] != b"PK\x06\x06":
                    continue
                values = _ZIP64_END.unpack(record)
                declared = max(declared, values[6], values[7])
                size = (values[8] if size == _ZIP_NO_VALUE_32
                        else max(size, values[8]))
                starts.add(end_at - values[8] - zip64_records)
                starts.add(values[9])
    return declared, tuple(sorted(s for s in starts if 0 <= s < file_size)), size


def _count_zip_entries(handle, start: int, size: int,
                       stop: int) -> tuple[int, int]:
    """(the entries from start, up to stop; the first extra field above the limit).

    The walk reads each 46-byte entry header and skips its name, extra
    field and comment, so it holds no entry in memory. It stops at a header
    that is cut short or that has the wrong signature, where zipfile stops
    with an error too. It also stops at the first extra field above
    MAX_ZIP_EXTRA_BYTES and reports that length, because zipfile decodes
    every extra field at a cost that grows with the square of its length.
    """
    if start < 0:
        return 0, 0
    handle.seek(start)
    count = used = 0
    while used < size and count < stop:
        header = handle.read(_ZIP_ENTRY_SIZE)
        if len(header) < _ZIP_ENTRY_SIZE or header[:4] != b"PK\x01\x02":
            break
        name, extra, comment = struct.unpack_from("<3H", header, 28)
        if extra > MAX_ZIP_EXTRA_BYTES:
            return count, extra
        handle.seek(name + extra + comment, 1)
        used += _ZIP_ENTRY_SIZE + name + extra + comment
        count += 1
    return count, 0


def _zip_encrypted(infos: list[zipfile.ZipInfo], family: str) -> Extraction | None:
    """A member with the zip encryption flag cannot be read without a password."""
    if any(info.flag_bits & 0x1 for info in infos):
        return Extraction(
            "encrypted",
            "the zip package has password-protected members",
            family,
        )
    return None


def _impossible_sizes(infos: list[zipfile.ZipInfo], archive_size: int,
                      family: str) -> Extraction | None:
    """Refuse a zip directory whose declared sizes cannot be true.

    A stored member has equal sizes. A deflated member cannot expand more
    than deflate allows. No member can run past the end of the file. A file
    that breaks one of these rules was changed by hand, and the reader does
    not trust any size in it.
    """
    for info in infos:
        problem = None
        if info.compress_type == zipfile.ZIP_STORED and info.file_size != info.compress_size:
            problem = (f"{info.filename} is stored without compression, but "
                       f"declares {info.file_size:,} bytes from "
                       f"{info.compress_size:,} stored bytes")
        elif (info.compress_type == zipfile.ZIP_DEFLATED
              and info.file_size > info.compress_size * _DEFLATE_MAX_RATIO + 1024):
            problem = (f"{info.filename} declares {info.file_size:,} bytes from "
                       f"{info.compress_size:,} compressed bytes, more than "
                       "deflate can produce")
        elif info.header_offset + info.compress_size > archive_size:
            problem = (f"{info.filename} declares {info.compress_size:,} "
                       "compressed bytes that run past the end of the file")
        if problem:
            return Extraction(
                "corrupted",
                f"the zip directory declares sizes that cannot be true: "
                f"{problem}; the reader refuses the file as a possible zip bomb",
                family,
            )
    return None


def _media_note(names, prefix: str) -> list[str]:
    count = sum(1 for name in names if name.startswith(prefix))
    if not count:
        return []
    return [f"the package holds {count} embedded media files, which this "
            "reader does not OCR"]


def _rels_name(part: str) -> str:
    folder, base = posixpath.split(part)
    return posixpath.join(folder, "_rels", base + ".rels")


def _resolve_target(source: str, target: str) -> str | None:
    """The part name a relationship target points to, or None."""
    target = unquote(target.strip()).split("#", 1)[0]
    if not target or "://" in target:
        return None
    if target.startswith("/"):
        resolved = posixpath.normpath(target.lstrip("/"))
    else:
        resolved = posixpath.normpath(
            posixpath.join(posixpath.dirname(source), target))
    if resolved in (".", "..") or resolved.startswith("../"):
        return None
    return resolved


def _relationships(package: _Package, part: str) -> list[tuple[str, str, str | None, str]]:
    """(Id, Type, resolved target, raw target) for a part's relationships.

    The source part "" means the package root. External targets resolve to
    None. A missing or broken relationships part gives an empty list, so the
    caller can fall back to the usual part names. _OverBudget still raises.
    A part that the scan budget cut gives the relationships read before the
    cut. The result is kept, so a second call does not read the part again.
    """
    cached = package.relationships.get(part)
    if cached is not None:
        return cached
    name = package.find(_rels_name(part) if part else "_rels/.rels")
    if name is None:
        package.relationships[part] = []
        return []
    found = []
    try:
        with contextlib.closing(_iter_xml(lambda: package.open(name))) as events:
            for event, element in events:
                if event != "start" or _local(element.tag) != "Relationship":
                    continue
                raw = element.get("Target") or ""
                target = None
                if (element.get("TargetMode") or "").lower() != "external":
                    target = _resolve_target(part, raw)
                found.append((element.get("Id") or "", element.get("Type") or "",
                              target, raw))
    except _OverBudget:
        raise
    except Exception:  # noqa: BLE001 - a broken relationships part is skipped
        if not package.scan.exhausted:
            found = []
    package.relationships[part] = found
    return found


def _main_part(package: _Package, default: str) -> str | None:
    """The officeDocument part named in _rels/.rels, else the usual name."""
    for _, rtype, target, _raw in _relationships(package, ""):
        if rtype.endswith("/officeDocument") and target:
            name = package.find(target)
            if name is not None:
                return name
    return package.find(default)


# ---------------------------------------------------------------------------
# xml (.xml, DDI codebooks included)
# ---------------------------------------------------------------------------


# Attributes that carry a label or an identity on any element.
_ALWAYS_ATTRIBUTES = frozenset({"name", "ID", "label"})
# On these DDI elements, every attribute with a value is content.
_ALL_ATTRIBUTE_ELEMENTS = frozenset({"var", "catgry"})


class _PathNode:
    """One step of an element path, turned into a string only when needed.

    A 1-based index is part of the step only when a sibling shares the key,
    as XPath users write it. The count of siblings with the key lives in
    group, which later siblings still raise. A location that refers to this
    node therefore reads the final count when _result turns it into a
    string. The stack keeps one node per open element, so the memory for
    paths grows with depth, and not with depth squared. A segment holds at
    most MAX_SEGMENT_CHARS characters of a tag or an identity value.
    """

    __slots__ = ("parent", "segment", "ordinal", "group")

    def __init__(self, parent, segment: str, ordinal: int = 0, group=None):
        self.parent = parent
        self.segment = segment
        self.ordinal = ordinal
        self.group = group

    def __str__(self) -> str:
        return self.location()

    def location(self, suffix: str = "") -> str:
        """The path to this node, then suffix, cut to MAX_LOCATION_CHARS.

        The walk goes up from this node and stops as soon as its steps hold
        more than MAX_LOCATION_CHARS characters. The kept end of the path
        lies within those steps, so the whole path of a deep element is
        never built.
        """
        steps = [suffix]
        length = len(suffix)
        node = self
        while node is not None and length <= MAX_LOCATION_CHARS:
            if node.group is not None and node.group[0] > 1:
                step = f"/{node.segment}[{node.ordinal}]"
            else:
                step = "/" + node.segment
            steps.append(step)
            length += len(step)
            node = node.parent
        return _cut_location("".join(reversed(steps)))


class _AttributePath:
    __slots__ = ("node", "name")

    def __init__(self, node: _PathNode, name: str):
        self.node = node
        self.name = name

    def __str__(self) -> str:
        return self.node.location(f"/@{self.name}")


def _read_xml(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "xml"
    refused = _too_large(family, size, limits)
    if refused:
        return refused

    collector = _Collector(limits)
    scan = _Scan(limits.max_scan_bytes)
    try:
        incomplete = _xml_pass(
            lambda: _ScanStream(path.open("rb"), scan, _XML_CUT_TAIL), collector)
        return _result(family, collector, [], 1, [], incomplete, scan)
    except _EntityDeclared:
        return Extraction("corrupted", ENTITY_REASON, family)
    except Exception as exc:  # noqa: BLE001 - expat's codec hook raises other types
        if scan.exhausted:
            # The parse failed because the budget ended the document early.
            return _result(family, collector, [], 1, [], [], scan)
        first = exc

    # The bytes may not match their declared encoding, for example a file
    # that says UTF-8 and was saved in Windows-1252. The reader tries once
    # more with the encoding the doc check's decoder detects. The first
    # error is the one reported, because it describes the file as it is.
    encoding = _xml_retry_encoding(path, limits.max_scan_bytes)
    if encoding is not None:
        collector = _Collector(limits)
        scan = _Scan(limits.max_scan_bytes)
        note = ("the XML bytes did not match their declared encoding; "
                f"the doc check's decoder read them as {encoding}")
        try:
            incomplete = _xml_pass(
                lambda: _TranscodedStream(
                    _ScanStream(path.open("rb"), scan, _XML_CUT_TAIL), encoding),
                collector)
        except _EntityDeclared:
            return Extraction("corrupted", ENTITY_REASON, family)
        except Exception:  # noqa: BLE001 - the first error is reported
            if scan.exhausted:
                return _result(family, collector, [], 1, [note], [], scan)
        else:
            return _result(family, collector, [], 1, [note], incomplete, scan)
    return Extraction(
        "corrupted", f"the XML does not parse: {_xml_error_text(first)}", family
    )


# The element that _ScanStream adds after a cut in an XML file.
_XML_CUT_TAIL = b"<a/>"


def _xml_pass(open_stream: Callable[[], BinaryIO], collector: _Collector) -> list[str]:
    try:
        with contextlib.closing(_iter_xml(open_stream)) as events:
            _walk_xml_events(events, collector)
    except _TooDeep:
        return [_depth_note("the XML")]
    return []


def _walk_xml_events(events, collector: _Collector) -> None:
    """Emit units in document order from start and end events.

    Each frame is [element, path node, tag groups, key groups, last child].
    Element text is located at the element. A tail is text that follows a
    child inside the parent, so it is located at the parent. The text of an
    element is complete at its first child's start or at its end, and a
    child's tail is complete at the next sibling's start or at the parent's
    end, so the walk reads each piece at that moment.

    A tag, an identity value and an attribute name go into a location cut
    to MAX_SEGMENT_CHARS. The sibling groups count by the cut text, so two
    long tags that differ only after the cut get an index each. The
    attribute names of one element count the same way, so two long
    attribute names that differ only after the cut give two locations, such
    as /var/@aaa...[2].
    """
    stack: list[list] = []
    for event, element in events:
        if event == "start":
            tag = _cut_segment(_local(element.tag))
            attributes = ({_local(key): value for key, value in element.attrib.items()}
                          if element.attrib else None)
            if stack:
                parent = stack[-1]
                last = parent[4]
                piece = parent[0].text if last is None else last.tail
                if piece and not collector.add(parent[1], piece.strip()):
                    return
                parent[4] = None
                if parent[2] is None:
                    parent[2], parent[3] = {}, {}
                tag_group = parent[2].get(tag)
                if tag_group is None:
                    tag_group = parent[2][tag] = [0]
                tag_group[0] += 1
                identity = _identity(attributes) if attributes else None
                if identity is None:
                    node = _PathNode(parent[1], tag, tag_group[0], tag_group)
                else:
                    shown = _cut_segment(identity[1])
                    key = (tag, identity[0], shown)
                    key_group = parent[3].get(key)
                    if key_group is None:
                        key_group = parent[3][key] = [0]
                    key_group[0] += 1
                    segment = f"{tag}[@{identity[0]}={_quote(shown)}]"
                    node = _PathNode(parent[1], segment, key_group[0], key_group)
            else:
                node = _PathNode(None, tag)
            stack.append([element, node, None, None, None])
            if attributes:
                names = None
                for key, value in attributes.items():
                    if key not in _ALWAYS_ATTRIBUTES and tag not in _ALL_ATTRIBUTE_ELEMENTS:
                        continue
                    value = value.strip()
                    if not value:
                        continue
                    name = _cut_segment(key)
                    if _marked_key(key):
                        if names is None:
                            names = {}
                        repeat = names[name] = names.get(name, 0) + 1
                        if repeat > 1:
                            name = f"{name}[{repeat}]"
                    if not collector.add(_AttributePath(node, name), value):
                        return
        else:
            frame = stack.pop()
            last = frame[4]
            piece = element.text if last is None else last.tail
            if piece and not collector.add(frame[1], piece.strip()):
                return
            if stack:
                stack[-1][4] = element


def _identity(attributes: dict[str, str]) -> tuple[str, str] | None:
    """A name or ID attribute identifies an element, as in var[@name='age']."""
    for key in ("name", "ID"):
        value = (attributes.get(key) or "").strip()
        if value:
            return key, value
    return None


# ---------------------------------------------------------------------------
# sheet (.xlsx .xlsm) and legacy_sheet (.xls)
# ---------------------------------------------------------------------------


_PLAIN_SHEET_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")
_CELL_REFERENCE = re.compile(r"\$?([A-Za-z]{1,3})\$?([0-9]+)")


def _cell_ref(sheet_name: str, column: int, row: int) -> str:
    """An Excel reference such as Sheet1!B4, with the sheet name quoted when
    Excel would quote it."""
    if _PLAIN_SHEET_NAME.fullmatch(sheet_name):
        name = sheet_name
    else:
        name = "'" + sheet_name.replace("'", "''") + "'"
    return f"{name}!{_column_letter(column)}{row}"


def _column_letter(index: int) -> str:
    letters = ""
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _column_index(letters: str) -> int:
    index = 0
    for letter in letters.upper():
        index = index * 26 + ord(letter) - 64
    return index


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    return str(value).strip()


def _read_sheet(path: Path, size: int, limits: _Limits,
                family: str = "sheet") -> Extraction:
    openpyxl = _optional("openpyxl")
    if openpyxl is None:
        return _missing_package(family, "openpyxl")

    verdict = _ole2_verdict(path, family, LEGACY_WORKBOOK_REASON)
    if verdict:
        return verdict

    archive, package, bad = _open_package(path, family, "workbook", limits)
    if bad:
        return bad
    with archive:
        try:
            return _read_workbook(package, limits, family)
        except _OverBudget as exc:
            return _over_budget(family, exc)


def _read_workbook(package: _Package, limits: _Limits, family: str) -> Extraction:
    """Read the cells of every worksheet through the bounded reader.

    The parts come from the package graph: _rels/.rels names the workbook,
    and the workbook's relationships name the worksheets, the shared strings
    and the styles. These are the parts openpyxl reads for cell values, and
    they are the only parts this reader opens. Their declared sizes count
    toward max_file_bytes before any cell is read.
    """
    not_a_workbook = Extraction(
        "corrupted", "a zip archive that is not a workbook: it has no workbook part",
        family)
    if package.find("[Content_Types].xml") is None:
        return not_a_workbook
    main = _main_part(package, "xl/workbook.xml")
    if main is None:
        return _cut_short(family, package.scan) if package.scan.exhausted else not_a_workbook

    relationships = _relationships(package, main)
    try:
        sheets, date1904 = _workbook_sheets(package, main)
    except _WrongRoot:
        return Extraction(
            "corrupted",
            f"a zip archive that is not a workbook: its main part {main} "
            "holds no workbook",
            family,
        )
    except _OverBudget:
        raise
    except _EntityDeclared:
        return Extraction("corrupted", f"{main} {ENTITY_REASON}", family)
    except Exception as exc:  # noqa: BLE001
        if package.scan.exhausted:
            return _cut_short(family, package.scan)
        return Extraction(
            "corrupted",
            f"the workbook does not open: {main} does not parse: "
            f"{_short(str(exc), 200)}",
            family,
        )

    by_id = {rid: (rtype, target, raw) for rid, rtype, target, raw in relationships}
    strings_target = styles_target = None
    for _, rtype, target, raw in relationships:
        if rtype.endswith("/sharedStrings") and strings_target is None:
            strings_target = target or raw
        elif rtype.endswith("/styles") and styles_target is None:
            styles_target = target or raw
    worksheets: list[tuple[str, str]] = []
    for title, rid in sheets:
        rtype, target, raw = by_id.get(rid, ("", None, ""))
        if rtype.endswith("/worksheet"):
            worksheets.append((title, target or raw))

    graph = [part for part in (strings_target, styles_target) if part]
    graph += [target for _, target in worksheets]
    for part in graph:
        if not part.lower().endswith(".xml"):
            return Extraction(
                "unsupported",
                f"the workbook names the part {part}, which is not an XML "
                "part; this reader reads only XML parts, so it does not read "
                "this workbook",
                family,
            )
    strings_part = package.find(strings_target)
    styles_part = package.find(styles_target)
    package.require([name for name in [strings_part, styles_part]
                     + [package.find(target) for _, target in worksheets] if name])

    notes: list[str] = []
    strings: list[str] = []
    if strings_part is not None:
        try:
            strings = _shared_strings(package, strings_part)
        except _OverBudget:
            raise
        except Exception as exc:  # noqa: BLE001
            if package.scan.exhausted:
                return _cut_short(family, package.scan)
            return Extraction(
                "corrupted",
                f"the workbook does not open: {strings_part} does not parse: "
                f"{_short(str(exc), 200)}",
                family,
            )
    date_styles: set[int] = set()
    delta_styles: set[int] = set()
    if styles_part is not None:
        try:
            date_styles, delta_styles = _date_styles(package, styles_part)
        except _OverBudget:
            raise
        except Exception:  # noqa: BLE001
            if package.scan.exhausted:
                return _cut_short(family, package.scan)
            notes.append(f"the styles part {styles_part} does not parse, so "
                         "dates show as serial numbers")

    from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH

    context = _SheetContext(strings, date_styles, delta_styles,
                            MAC_EPOCH if date1904 else WINDOWS_EPOCH)
    collector = _Collector(limits)
    failures: list[str] = []
    sheets_ok = 0
    for title, target in worksheets:
        if collector.full or context.stopped or package.scan.exhausted:
            break
        name = package.find(target)
        if name is None:
            failures.append(f"sheet {_quote(title)} does not read: its part "
                            f"{target} is not in the package")
            continue
        mark = collector.checkpoint()
        try:
            _read_worksheet(package, name, title, context, collector)
            sheets_ok += 1
        except _OverBudget:
            raise
        except _TooDeep:
            sheets_ok += 1
            context.incomplete.append(_depth_note(f"sheet {_quote(title)}"))
        except Exception as exc:  # noqa: BLE001
            if package.scan.exhausted:
                # The budget ended the sheet. The cells read before the cut
                # are real, so they stay.
                break
            collector.rollback(mark)
            failures.append(
                f"sheet {_quote(title)} does not read: {_short(str(exc), 200)}"
            )
    return _result(family, collector, failures, sheets_ok, notes,
                   context.incomplete, package.scan)


def _workbook_sheets(package: _Package, part: str) -> tuple[list[tuple[str, str | None]], bool]:
    sheets: list[tuple[str, str | None]] = []
    date1904 = False
    first = True
    with contextlib.closing(_iter_xml(lambda: package.open(part))) as events:
        for event, element in events:
            if event != "start":
                continue
            local = _local(element.tag)
            if first:
                first = False
                if local != "workbook":
                    raise _WrongRoot(local)
            if local == "sheet":
                rid = next((value for key, value in element.attrib.items()
                            if _local(key) == "id" and "relationships" in key), None)
                sheets.append((element.get("name") or "", rid))
            elif local == "workbookPr":
                date1904 = str(element.get("date1904", "")).lower() in ("1", "true")
    return sheets, date1904


def _string_item_text(item: ET.Element) -> str:
    """The text of an si or is element: t, and t inside r, without rPh."""
    parts = []
    for child in item:
        local = _local(child.tag)
        if local == "t":
            parts.append(child.text or "")
        elif local == "r":
            for grandchild in child:
                if _local(grandchild.tag) == "t":
                    parts.append(grandchild.text or "")
    return "".join(parts)


def _shared_strings(package: _Package, part: str) -> list[str]:
    strings: list[str] = []
    keep = frozenset({"si"})
    with contextlib.closing(_iter_xml(lambda: package.open(part), keep)) as events:
        for event, element in events:
            if event == "end" and _local(element.tag) == "si":
                strings.append(_string_item_text(element).replace("x005F_", ""))
    return strings


def _date_styles(package: _Package, part: str) -> tuple[set[int], set[int]]:
    """The cell style indexes whose number format shows a date or a duration."""
    from openpyxl.styles.numbers import BUILTIN_FORMATS, is_date_format, is_timedelta_format

    custom: dict[int, str] = {}
    formats: list[int] = []
    parents: list[str] = []
    with contextlib.closing(_iter_xml(lambda: package.open(part))) as events:
        for event, element in events:
            local = _local(element.tag)
            if event == "start":
                if local == "numFmt" and parents and parents[-1] == "numFmts":
                    try:
                        custom[int(element.get("numFmtId"))] = element.get("formatCode") or ""
                    except (TypeError, ValueError):
                        pass
                elif local == "xf" and parents and parents[-1] == "cellXfs":
                    try:
                        formats.append(int(element.get("numFmtId", 0)))
                    except (TypeError, ValueError):
                        formats.append(0)
                parents.append(local)
            else:
                parents.pop()
    dates: set[int] = set()
    durations: set[int] = set()
    for index, number in enumerate(formats):
        code = custom.get(number, BUILTIN_FORMATS.get(number))
        if is_date_format(code):
            dates.add(index)
        if is_timedelta_format(code):
            durations.add(index)
    return dates, durations


class _SheetContext:
    """What every worksheet of one workbook shares, and the scan count."""

    def __init__(self, strings, date_styles, delta_styles, epoch):
        self.strings = strings
        self.date_styles = date_styles
        self.delta_styles = delta_styles
        self.epoch = epoch
        self.scanned = 0
        self.stopped = False
        self.incomplete: list[str] = []


def _read_worksheet(package: _Package, part: str, title: str,
                    context: _SheetContext, collector: _Collector) -> None:
    """Emit the cells of one worksheet in row order.

    Every row and cell element counts toward MAX_SHEET_CELLS_SCANNED, and
    the reading of the workbook stops at that count. A row with more than
    MAX_ROW_CELLS_SCANNED cells has the rest of its cells skipped. Both cuts
    leave a note, and the extraction is truncated. An empty cell element
    costs one count and no parsing.
    """
    row = 0
    column = 0
    row_cells = 0
    pending_ref: str | None = None
    masters: dict[str, tuple[str, str]] = {}
    parents: list[str] = []
    keep = frozenset({"c"})
    cell_limit = MAX_SHEET_CELLS_SCANNED
    row_limit = MAX_ROW_CELLS_SCANNED
    with contextlib.closing(_iter_xml(lambda: package.open(part), keep)) as events:
        for event, element in events:
            tag = element.tag
            local = tag[tag.rfind("}") + 1:]
            if event == "start":
                if local == "row" and parents and parents[-1] == "sheetData":
                    context.scanned += 1
                    if context.scanned > cell_limit:
                        _stop_scan(context, collector)
                        return
                    number = element.get("r")
                    row = int(number) if number and number.isdigit() else row + 1
                    column = 0
                    row_cells = 0
                    pending_ref = None
                parents.append(local)
                continue
            parents.pop()
            if local != "c" or not parents or parents[-1] != "row":
                continue
            context.scanned += 1
            if context.scanned > cell_limit:
                _stop_scan(context, collector)
                return
            row_cells += 1
            if row_cells > row_limit:
                if row_cells == row_limit + 1:
                    collector.mark_cut(
                        f"sheet {_quote(title)} has a row with more than "
                        f"{row_limit:,} cells; the reader skipped the cells "
                        "after that count in such rows")
                continue
            ref = element.get("r")
            if ref is not None and not len(element):
                # An empty cell has no text. Its reference is parsed only if
                # a later cell without a reference needs the column.
                pending_ref = ref
                continue
            match = _CELL_REFERENCE.fullmatch(ref) if ref is not None else None
            if match:
                cell_row = int(match.group(2))
                column = _column_index(match.group(1))
            else:
                if pending_ref is not None:
                    earlier = _CELL_REFERENCE.fullmatch(pending_ref)
                    if earlier:
                        column = _column_index(earlier.group(1))
                column += 1
                cell_row = row
            pending_ref = None
            if not len(element):
                continue
            text = _worksheet_cell_text(element, cell_row, column, context, masters)
            if text and not collector.add(_cell_ref(title, column, cell_row), text):
                return


def _stop_scan(context: _SheetContext, collector: _Collector) -> None:
    context.stopped = True
    collector.mark_cut(
        f"the reader stopped after scanning {MAX_SHEET_CELLS_SCANNED:,} cells "
        "and rows, so the workbook holds more than it read")


def _worksheet_cell_text(cell: ET.Element, row: int, column: int,
                         context: _SheetContext, masters: dict) -> str:
    """The text of one c element, as openpyxl reads it with data_only=True.

    A formula without a cached value gives its formula text, with the
    prefix "formula: ", so a workbook that holds only formulas is not empty.
    A shared formula that has no text of its own is translated from the
    first cell that shares it.
    """
    kind = cell.get("t", "n")
    value_element = formula = inline = None
    for child in cell:
        local = _local(child.tag)
        if local == "v":
            value_element = child
        elif local == "f":
            formula = child
        elif local == "is":
            inline = child
    if formula is not None and formula.get("t") == "shared" and formula.text:
        masters.setdefault(formula.get("si"), (formula.text, f"{_column_letter(column)}{row}"))

    if kind == "inlineStr":
        return _cell_text(_string_item_text(inline)) if inline is not None else ""
    value = value_element.text if value_element is not None else None
    if value:
        if kind == "n":
            number = float(value) if any(mark in value for mark in ".Ee") else int(value)
            style = cell.get("s")
            style = int(style) if style else 0
            if style in context.date_styles:
                from openpyxl.utils.datetime import from_excel

                try:
                    return _cell_text(from_excel(
                        number, context.epoch,
                        timedelta=style in context.delta_styles))
                except (OverflowError, ValueError):
                    return "#VALUE!"
            return _cell_text(number)
        if kind == "s":
            return _cell_text(context.strings[int(value)])
        if kind == "b":
            return _cell_text(bool(int(value)))
        if kind == "d":
            from openpyxl.utils.datetime import from_ISO8601

            return _cell_text(from_ISO8601(value))
        return _cell_text(value)
    if formula is None:
        return ""
    text = _formula_text(formula, f"{_column_letter(column)}{row}", masters)
    return f"formula: {text}" if text else ""


def _formula_text(formula: ET.Element, coordinate: str, masters: dict) -> str | None:
    if formula.get("t") == "shared" and not formula.text:
        master = masters.get(formula.get("si"))
        if master is None:
            return None
        from openpyxl.formula.translate import Translator

        try:
            return Translator("=" + master[0], origin=master[1]).translate_formula(coordinate)
        except Exception:  # noqa: BLE001 - an odd formula keeps no text
            return None
    return "=" + formula.text if formula.text else None


_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _read_legacy_sheet(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "legacy_sheet"
    with path.open("rb") as handle:
        head = handle.read(4096)
    if head[:4] == b"PK\x03\x04":
        # An .xlsx workbook saved under the .xls name. The .xlsx reader
        # reads it, and the note says why.
        result = _read_sheet(path, size, limits, family=family)
        result.notes.insert(0, "an .xlsx workbook saved under the .xls "
                               "extension; the .xlsx reader read it")
        return result

    if not head.startswith(_OLE2_MAGIC):
        # Web portals often export an HTML table, an XML spreadsheet or a
        # tab-separated text file under the .xls name, and Excel opens them.
        kind = _text_workbook_kind(head)
        if kind is not None:
            reader, what = {
                "html": (_read_html, "an HTML file"),
                "xml": (_read_xml, "an XML file"),
                "delimited": (_read_delimited, "a delimited text file"),
            }[kind]
            result = reader(path, size, limits)
            result.family = family
            result.notes.insert(
                0, f"{what} saved under the .xls extension; the {kind} reader read it")
            return result

    xlrd = _optional("xlrd")
    if xlrd is None:
        return _missing_package(family, "xlrd")
    refused = _too_large(family, size, limits)
    if refused:
        return refused

    try:
        book = xlrd.open_workbook(str(path), on_demand=True,
                                  logfile=io.StringIO(), verbosity=0)
    except Exception as exc:  # noqa: BLE001
        message = str(exc)
        if "encrypt" in message.lower() or "password" in message.lower():
            return Extraction(
                "encrypted",
                f"the workbook is password protected: {_short(message, 200)}",
                family,
            )
        return Extraction(
            "corrupted",
            f"the workbook does not open: {_short(message, 200)}",
            family,
        )

    collector = _Collector(limits)
    failures: list[str] = []
    sheets_ok = 0
    try:
        for index in range(book.nsheets):
            if collector.full:
                break
            try:
                sheet = book.sheet_by_index(index)
                _read_xlrd_sheet(xlrd, book, sheet, collector)
                sheets_ok += 1
                book.unload_sheet(index)
            except Exception as exc:  # noqa: BLE001
                failures.append(
                    f"sheet {index + 1} does not read: {_short(str(exc), 200)}"
                )
    finally:
        try:
            book.release_resources()
        except Exception:  # noqa: BLE001
            pass
    return _result(family, collector, failures, sheets_ok)


def _text_workbook_kind(head: bytes) -> str | None:
    """"html", "xml" or "delimited" for a text file under .xls, else None."""
    text = None
    for bom, encoding in _readability._BOMS:
        if head.startswith(bom):
            text = head.decode(encoding, "ignore")
            break
    if text is None:
        if b"\x00" in head:
            return None
        text, _ = _readability.decode_text(_utf8_safe_sample(head))
        if text is None:
            return None
    lowered = text.lstrip("\ufeff \t\r\n").lower()
    if "<html" in lowered or lowered.startswith(("<!doctype html", "<table")):
        return "html"
    if lowered.startswith("<?xml") or "urn:schemas-microsoft-com:office:spreadsheet" in lowered:
        return "xml"
    delimiter, consistency, fields, rows = _delimiter_votes(text)
    if delimiter is not None and fields >= 2 and rows >= 2 and consistency >= 0.8:
        return "delimited"
    return None


def _read_xlrd_sheet(xlrd, book, sheet, collector: _Collector) -> None:
    name = str(sheet.name)
    for row_index in range(sheet.nrows):
        for column_index, cell in enumerate(sheet.row(row_index)):
            text = _xlrd_cell_text(xlrd, book, cell)
            if not text:
                continue
            ref = _cell_ref(name, column_index + 1, row_index + 1)
            if not collector.add(ref, text):
                return


def _xlrd_cell_text(xlrd, book, cell) -> str:
    kind = cell.ctype
    if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
        return ""
    if kind == xlrd.XL_CELL_NUMBER:
        return _cell_text(float(cell.value))
    if kind == xlrd.XL_CELL_DATE:
        try:
            return xlrd.xldate.xldate_as_datetime(cell.value, book.datemode).isoformat()
        except Exception:  # noqa: BLE001
            return _cell_text(cell.value)
    if kind == xlrd.XL_CELL_BOOLEAN:
        return "TRUE" if cell.value else "FALSE"
    return str(cell.value).strip()


# ---------------------------------------------------------------------------
# delimited (.csv .tsv)
# ---------------------------------------------------------------------------


_NUMBER = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")
_DECIMAL_COMMA = re.compile(r"[-+]?\d+,\d+")
_SNIFF_CHARS = 65536
_SNIFF_ROWS = 50
_HEADER_SAMPLE_ROWS = 20
# The csv reader sees this line after the last line of the file. When the
# file ends inside a quoted field, the line becomes part of that field.
_END_OF_FILE = "\x00doc-readers-end-of-file\x00"


def _read_delimited(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "delimited"
    refused = _too_large(family, size, limits)
    if refused:
        return refused

    scan = _Scan(limits.max_scan_bytes)
    text, encoding = _decode_bytes(_read_scanned(path, scan), scan.exhausted)
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return _blank(family, scan)

    if path.suffix.lower() == ".tsv":
        delimiter = "\t"
    else:
        delimiter = _sniff_delimiter(text)
    header = _header_row(text, delimiter)

    collector = _Collector(limits)
    failures: list[str] = []
    rows_ok = 0
    cell_limit = MAX_ROW_CELLS_SCANNED
    lines = itertools.chain(_lines_with_ends(text), [_END_OF_FILE])
    reader = csv.reader(lines, delimiter=delimiter)
    try:
        for row_number, row in enumerate(reader, start=1):
            if row == [_END_OF_FILE]:
                break
            unterminated = bool(row) and row[-1].endswith(_END_OF_FILE)
            if unterminated:
                row[-1] = row[-1][:-len(_END_OF_FILE)]
            if len(row) > cell_limit:
                collector.mark_cut(
                    f"a row has more than {cell_limit:,} cells; the reader "
                    "skipped the cells after that count in such rows")
            for column, cell in enumerate(itertools.islice(row, cell_limit), start=1):
                cell = cell.strip()
                if not cell:
                    continue
                location = f"row {row_number}, column {column}"
                if header is not None and row_number > 1 and column <= len(header):
                    location += f" (header: {_short(header[column - 1])})"
                if not collector.add(location, cell):
                    break
            rows_ok += 1
            if unterminated:
                if not scan.exhausted:
                    # A cut inside a quoted field is the budget, not damage.
                    failures.append(
                        f"the quoted field in row {row_number} is never closed, "
                        "so the reader read the rest of the file as one cell")
                break
            if collector.full:
                break
    except csv.Error as exc:
        failures.append(
            f"the delimited text stops parsing near line {reader.line_num}: "
            f"{_short(str(exc), 200)}"
        )
    return _result(family, collector, failures, rows_ok, _decode_note(encoding),
                   scan=scan)


def _lines_with_ends(text: str, piece: int = 1 << 20) -> Iterator[str]:
    """The lines of text with their line ends, as io.StringIO(text, newline="") gives them.

    io.StringIO keeps its buffer at four bytes a character, so a StringIO on
    the whole text costs four times the text. The text goes to StringIO in
    pieces of about one megabyte instead. A piece ends just after a line
    end, and never between a CR and its LF, so the lines are the same.
    """
    start = 0
    length = len(text)
    while start < length:
        end = start + piece
        if end < length:
            found = _LINE_END_AFTER.search(text, end)
            end = found.end() if found else length
        else:
            end = length
        yield from io.StringIO(text[start:end], newline="")
        start = end


# A line end that a piece can stop after: an LF, or a CR that no LF follows.
_LINE_END_AFTER = re.compile(r"\n|\r(?!\n)")


def _sample_rows(text: str, delimiter: str, limit: int) -> list[list[str]]:
    sample = text[:_SNIFF_CHARS]
    if len(text) > _SNIFF_CHARS and "\n" in sample:
        sample = sample[:sample.rindex("\n") + 1]
    rows: list[list[str]] = []
    try:
        for row in csv.reader(io.StringIO(sample, newline=""), delimiter=delimiter):
            if row:
                rows.append(row)
            if len(rows) >= limit:
                break
    except csv.Error:
        pass
    return rows


def _delimiter_votes(text: str) -> tuple[str | None, float, int, int]:
    """(delimiter, share of rows with the usual field count, that count, rows).

    Each candidate splits the first rows. The best candidate splits the most
    rows into the same number of fields, at least two. A tie goes to the
    candidate whose fields hold decimal commas, because an office that writes
    decimal commas uses ";" between fields. The next tie goes to more fields,
    then to the order ",", ";", tab, "|".
    """
    best = None
    for preference, delimiter in enumerate((",", ";", "\t", "|")):
        rows = _sample_rows(text, delimiter, _SNIFF_ROWS)
        if not rows:
            continue
        counts = Counter(len(row) for row in rows)
        fields, frequency = max(counts.items(), key=lambda item: (item[1], item[0]))
        if fields < 2:
            continue
        consistency = frequency / len(rows)
        decimal_commas = delimiter != "," and any(
            _DECIMAL_COMMA.fullmatch(cell.strip()) for row in rows for cell in row)
        key = (consistency, decimal_commas, fields, -preference)
        if best is None or key > best[0]:
            best = (key, delimiter, consistency, fields, len(rows))
    if best is None:
        return None, 0.0, 0, 0
    return best[1], best[2], best[3], best[4]


def _sniff_delimiter(text: str) -> str:
    delimiter, _, _, _ = _delimiter_votes(text)
    return delimiter or ","


def _header_row(text: str, delimiter: str) -> list[str] | None:
    rows = _sample_rows(text, delimiter, _HEADER_SAMPLE_ROWS + 1)
    if not rows or not _looks_like_header(rows[0], rows[1:]):
        return None
    return [cell.strip() for cell in rows[0]]


def _is_number(cell: str) -> bool:
    return bool(_NUMBER.fullmatch(cell) or _DECIMAL_COMMA.fullmatch(cell))


def _looks_like_header(row: list[str], below: list[list[str]] = ()) -> bool:
    """Row 1 is a header when every cell is a non-blank, non-numeric, unique
    name, and at least one cell differs in shape from the cells below it.

    A row whose every cell has the same shape as the cells below it looks
    like data, such as "Male,Urban" above "Female,Rural". The shape of a cell
    is: a number, or the word count, the letter case and whether it holds
    digits. The rule is simple on purpose, so that a person can predict it.
    """
    cells = [cell.strip() for cell in row]
    if not cells or any(not cell for cell in cells):
        return False
    if any(_is_number(cell) for cell in cells):
        return False
    if len(set(cells)) != len(cells):
        return False
    compared = 0
    for column, cell in enumerate(cells):
        values = [other[column].strip() for other in below
                  if column < len(other) and other[column].strip()]
        if not values:
            continue
        compared += 1
        shape = _cell_shape(cell)
        if any(_cell_shape(value) != shape for value in values):
            return True
    return compared == 0


def _cell_shape(cell: str) -> tuple:
    if _is_number(cell):
        return ("number",)
    letters = [character for character in cell if character.isalpha()]
    if not letters:
        case = "none"
    elif all(character.islower() for character in letters):
        case = "lower"
    elif all(character.isupper() for character in letters):
        case = "upper"
    elif letters[0].isupper() and all(character.islower() for character in letters[1:]):
        case = "title"
    else:
        case = "mixed"
    return ("text", min(len(cell.split()), 3), case,
            any(character.isdigit() for character in cell))


# ---------------------------------------------------------------------------
# text (.txt .md .asc .do .ado .dct .sps .sas .dcf)
# ---------------------------------------------------------------------------


_LINES_PER_UNIT = 40
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


def _read_text(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "text"
    refused = _too_large(family, size, limits)
    if refused:
        return refused

    scan = _Scan(limits.max_scan_bytes)
    text, encoding = _decode_bytes(_read_scanned(path, scan), scan.exhausted)
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return _blank(family, scan)

    collector = _Collector(limits)
    lines = _iter_lines(text)
    start = 0
    while True:
        chunk = list(itertools.islice(lines, _LINES_PER_UNIT))
        if not chunk:
            break
        body = "\n".join(chunk).rstrip()
        if body.strip():
            location = f"lines {start + 1}-{start + len(chunk)}"
            if not collector.add(location, body):
                break
        start += len(chunk)
    return _result(family, collector, [], 1, _decode_note(encoding), scan=scan)


def _iter_lines(text: str) -> Iterator[str]:
    """Lines without their line ends.

    Only CR and LF end a line here. str.splitlines also splits on form
    feeds and other separators, and the line numbers would then disagree
    with a text editor.
    """
    position = 0
    for match in _LINE_BREAK.finditer(text):
        yield text[position:match.start()]
        position = match.end()
    if position < len(text):
        yield text[position:]


# ---------------------------------------------------------------------------
# html (.html .htm)
# ---------------------------------------------------------------------------


_HTML_SKIP = ("script", "style")
# The start tags that HTML5 allows in head. Any other start tag ends the
# head, as a browser ends it, even when the page never writes </head>.
_HTML_HEAD_TAGS = frozenset({
    "base", "basefont", "bgsound", "link", "meta", "noframes", "noscript",
    "script", "style", "template", "title",
})
_HTML_HEAD_TEXT_TAGS = frozenset({"noframes", "noscript", "template", "title"})
_HTML_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_HTML_BLOCKS = frozenset({
    "address", "article", "aside", "blockquote", "body", "caption", "dd",
    "details", "dialog", "div", "dl", "dt", "fieldset", "figcaption",
    "figure", "footer", "form", "header", "hr", "html", "legend", "li",
    "main", "nav", "ol", "p", "pre", "section", "summary", "table", "tbody",
    "td", "tfoot", "th", "thead", "tr", "ul",
}) | _HTML_HEADINGS


class _HtmlBlocks(HTMLParser):
    """Splits HTML text into blocks at block-level tags.

    Text inside script, style and head is skipped. The head ends at </head>,
    at <body>, at the first start tag that HTML5 does not allow in head, or
    at text outside title and the other head elements that hold text. Each
    block is located by its number and by the nearest heading before it.
    """

    def __init__(self, collector: _Collector):
        super().__init__(convert_charrefs=True)
        self.collector = collector
        self.skip = {tag: 0 for tag in _HTML_SKIP}
        self.mode = "before"      # "before" the head, in "head", or in "body"
        self.head_text = 0        # open title, noscript and similar in head
        self.buffer: list[str] = []
        self.buffered = 0
        self.compact_at = collector.max_chars - collector.chars
        self.heading: tuple[str, str] | None = None
        self.blocks = 0
        self.stopped = False

    def _leave_head(self) -> None:
        self.mode = "body"
        self.head_text = 0

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            if self.mode == "before":
                self.mode = "head"
            return
        if self.mode in ("before", "head") and tag != "html":
            if tag in _HTML_HEAD_TAGS:
                self.mode = "head"
                if tag in _HTML_HEAD_TEXT_TAGS:
                    self.head_text += 1
            else:
                self._leave_head()
        if tag in self.skip:
            self.flush()
            self.skip[tag] += 1
            return
        if tag in _HTML_BLOCKS:
            self.flush()
        elif tag == "br":
            self.buffer.append(" ")

    def handle_endtag(self, tag):
        if tag == "head":
            if self.mode == "head":
                self._leave_head()
            return
        if self.mode == "head" and tag in _HTML_HEAD_TEXT_TAGS and self.head_text:
            self.head_text -= 1
        if tag in self.skip:
            if self.skip[tag]:
                self.skip[tag] -= 1
            return
        if tag in _HTML_BLOCKS:
            text = self.flush()
            if tag in _HTML_HEADINGS and text:
                self.heading = (tag, text)

    def handle_data(self, data):
        if self.stopped or any(self.skip.values()):
            return
        if self.mode != "body":
            if self.head_text or not data.strip():
                return
            self._leave_head()
        self.buffer.append(data)
        self.buffered += len(data)
        if self.buffered > self.compact_at:
            self._compact()

    def _compact(self) -> None:
        """Keep a long block within max_chars.

        The buffer collapses its white space, as flush does. A block whose
        collapsed text is longer than the characters the collector has left
        is cut there anyway, so it is flushed now and the reader stops. The
        unit is the same as a flush at the end of the block would give.
        """
        raw = "".join(self.buffer)
        text = " ".join(raw.split())
        remaining = self.collector.max_chars - self.collector.chars
        if len(text) > remaining:
            self.buffer = [text]
            self.flush()
            self.stopped = True
            return
        if raw[:1].isspace():
            text = " " + text
        if raw[-1:].isspace() and text.strip():
            text += " "
        self.buffer = [text]
        self.buffered = len(text)
        self.compact_at = max(remaining, 2 * len(text))

    def flush(self) -> str:
        if not self.buffer:
            return ""
        text = " ".join("".join(self.buffer).split())
        self.buffer = []
        self.buffered = 0
        self.compact_at = self.collector.max_chars - self.collector.chars
        if not text or self.stopped:
            return text
        self.blocks += 1
        location = f"block {self.blocks}"
        if self.heading:
            tag, heading = self.heading
            location = f"{tag} {_quote(_short(heading))}, {location}"
        if not self.collector.add(location, text):
            self.stopped = True
        return text


def _read_html(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "html"
    refused = _too_large(family, size, limits)
    if refused:
        return refused

    scan = _Scan(limits.max_scan_bytes)
    text, encoding = _decode_bytes(_read_scanned(path, scan), scan.exhausted)
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return _blank(family, scan)

    collector = _Collector(limits)
    parser = _HtmlBlocks(collector)
    failures: list[str] = []
    try:
        for start in range(0, len(text), 65536):
            parser.feed(text[start:start + 65536])
            if parser.stopped:
                break
        if not parser.stopped:
            if not scan.exhausted:
                # close() reads a cut tag at the end as text, so it runs
                # only when the reader saw the whole file.
                parser.close()
            parser.flush()
    except Exception as exc:  # noqa: BLE001
        # html.parser quotes the text where it stopped, such as a keyword in
        # a marked section, so the reason keeps the message without it and
        # gives the place. The column starts at 1.
        line, offset = parser.getpos()
        message = _short(_without_quoted_text(str(exc)), 200) or type(exc).__name__
        failures.append(f"the HTML stops parsing: {message} "
                        f"(line {line}, column {offset + 1})")
    return _result(family, collector, failures, 0 if failures else 1,
                   _decode_note(encoding), scan=scan)


# ---------------------------------------------------------------------------
# word (.docx)
# ---------------------------------------------------------------------------


_W_NAMESPACES = frozenset({
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
})
_MC_NAMESPACE = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_REL_ID_ATTRIBUTES = (
    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id",
    "{http://purl.oclc.org/ooxml/officeDocument/relationships}id",
)
# Tracked deletions, moved-from text and field instructions are not text
# that the document shows.
_WORD_SKIPPED = frozenset({"del", "moveFrom", "delText", "instrText"})
_NOTE_SEPARATORS = frozenset({"separator", "continuationSeparator",
                              "continuationNotice"})


class _WordBox:
    """A place that holds paragraphs: the body, a cell, a header, a footer,
    a footnote, an endnote or a text box.

    The body gives each paragraph its own numbered unit. Every other box
    joins its paragraphs into one unit at its label, and it writes that unit
    before a nested table, so the text keeps its order. sink is the paragraph
    that a text box sits in: units made inside it wait in that paragraph's
    pending list, and they come out after the paragraph's own unit.
    """

    __slots__ = ("label", "numbered", "sink", "depth", "buffer", "pending",
                 "paragraphs", "tables")

    def __init__(self, label, numbered, sink, depth):
        self.label = label
        self.numbered = numbered
        self.sink = sink
        self.depth = depth
        self.buffer: list[str] = []
        self.pending: list[tuple[str, str]] = []
        self.paragraphs = 0
        self.tables = 0


class _WordTable:
    __slots__ = ("prefix", "sink", "rows", "depth")

    def __init__(self, prefix, sink, depth):
        self.prefix = prefix
        self.sink = sink
        self.rows = 0
        self.depth = depth


class _WordRow:
    __slots__ = ("label", "sink", "cells", "depth")

    def __init__(self, label, sink, depth):
        self.label = label
        self.sink = sink
        self.cells = 0
        self.depth = depth


class _WordParagraph:
    __slots__ = ("box", "number", "anchor", "parts", "pending", "sink", "depth")

    def __init__(self, box, number, anchor, sink, depth):
        self.box = box
        self.number = number
        self.anchor = anchor
        self.parts: list[str] = []
        self.pending: list[tuple[str, str]] = []
        self.sink = sink
        self.depth = depth


class _WordWalker:
    """Reads WordprocessingML text from start and end events.

    A paragraph's text is every w:t descendant in document order. That
    includes content controls (w:sdt) at every level, insertions (w:ins),
    simple fields, smart tags and hyperlinks. It leaves out deletions and
    field instructions. Text boxes (w:txbxContent) get their own units,
    located "text box in paragraph 12". In mc:AlternateContent, only the
    first mc:Choice is read, because mc:Fallback repeats the same text.
    """

    def __init__(self, collector: _Collector, root_label: str | None = None):
        self.collector = collector
        self.root_label = root_label
        self.stack: list[tuple[str | None, object, str, str]] = []
        self.boxes: list[_WordBox] = []
        self.tables: list[_WordTable] = []
        self.rows: list[_WordRow] = []
        self.paragraphs: list[_WordParagraph] = []
        self.skip = 0
        self.note_counts = {"footnote": 0, "endnote": 0}
        self.references: list[str] = []
        self.root: tuple[str, str] | None = None
        self.stopped = False

    def feed(self, event: str, element: ET.Element) -> None:
        if event == "start":
            self._start(element)
        else:
            self._end(element)

    def _push(self, kind, obj, namespace, local) -> None:
        self.stack.append((kind, obj, namespace, local))

    def _open_box(self) -> _WordBox | None:
        """The innermost box, when no paragraph is open inside it."""
        if not self.boxes:
            return None
        box = self.boxes[-1]
        if self.paragraphs and self.paragraphs[-1].depth > box.depth:
            return None
        return box

    def _start(self, element: ET.Element) -> None:
        if self.skip:
            self.skip += 1
            return
        namespace, local = _split_tag(element.tag)
        depth = len(self.stack)
        if self.root is None:
            self.root = (namespace, local)
        parent = self.stack[-1] if self.stack else None

        if namespace == _MC_NAMESPACE:
            if local in ("Choice", "Fallback") and parent is not None and parent[0] == "alt":
                if parent[1][0]:
                    self.skip = 1
                    return
                parent[1][0] = True
            if local == "AlternateContent":
                self._push("alt", [False], namespace, local)
            else:
                self._push(None, None, namespace, local)
            return
        if namespace not in _W_NAMESPACES:
            self._push(None, None, namespace, local)
            return
        if local in _WORD_SKIPPED:
            self.skip = 1
            return

        if local == "body" and not self.boxes:
            box = _WordBox(None, True, None, depth)
            self.boxes.append(box)
            self._push("box", box, namespace, local)
        elif local in ("hdr", "ftr") and not self.boxes:
            box = _WordBox(self.root_label or local, False, None, depth)
            self.boxes.append(box)
            self._push("box", box, namespace, local)
        elif local in ("footnote", "endnote") and not self.boxes:
            if element.get(f"{{{namespace}}}type") in _NOTE_SEPARATORS:
                self.skip = 1
                return
            self.note_counts[local] += 1
            box = _WordBox(f"{local} {self.note_counts[local]}", False, None, depth)
            self.boxes.append(box)
            self._push("box", box, namespace, local)
        elif local == "txbxContent":
            anchor = self.paragraphs[-1] if self.paragraphs else None
            label = f"text box in {anchor.anchor}" if anchor else "text box"
            box = _WordBox(label, False, anchor, depth)
            self.boxes.append(box)
            self._push("box", box, namespace, local)
        elif local == "tbl":
            owner = self._open_box()
            if owner is None:
                self._push(None, None, namespace, local)
                return
            owner.tables += 1
            if not owner.numbered:
                self._flush(owner)
            prefix = (f"table {owner.tables}" if owner.label is None
                      else f"{owner.label}, table {owner.tables}")
            table = _WordTable(prefix, owner.sink, depth)
            self.tables.append(table)
            self._push("table", table, namespace, local)
        elif local == "tr" and self.tables:
            table = self.tables[-1]
            table.rows += 1
            row = _WordRow(f"{table.prefix}, row {table.rows}", table.sink, depth)
            self.rows.append(row)
            self._push("row", row, namespace, local)
        elif local == "tc" and self.rows:
            row = self.rows[-1]
            row.cells += 1
            box = _WordBox(f"{row.label}, cell {row.cells}", False, row.sink, depth)
            self.boxes.append(box)
            self._push("box", box, namespace, local)
        elif local == "p":
            owner = self._open_box()
            if owner is None:
                self._push(None, None, namespace, local)
                return
            if owner.numbered:
                owner.paragraphs += 1
                paragraph = _WordParagraph(owner, owner.paragraphs,
                                           f"paragraph {owner.paragraphs}",
                                           owner.sink, depth)
            else:
                paragraph = _WordParagraph(owner, None, owner.label, owner.sink, depth)
            self.paragraphs.append(paragraph)
            self._push("paragraph", paragraph, namespace, local)
        else:
            if local in ("headerReference", "footerReference"):
                for name in _REL_ID_ATTRIBUTES:
                    rid = element.get(name)
                    if rid:
                        self.references.append(rid)
                        break
            self._push(None, None, namespace, local)

    def _end(self, element: ET.Element) -> None:
        if self.skip:
            self.skip -= 1
            return
        kind, obj, namespace, local = self.stack.pop()
        if kind is None:
            if namespace in _W_NAMESPACES and self.paragraphs:
                paragraph = self.paragraphs[-1]
                if self.boxes and self.boxes[-1].depth > paragraph.depth:
                    return
                if local == "t":
                    paragraph.parts.append(element.text or "")
                elif self.stack and self.stack[-1][3] == "r":
                    if local in ("tab", "ptab"):
                        paragraph.parts.append("\t")
                    elif local == "br":
                        if element.get(f"{{{namespace}}}type", "textWrapping") == "textWrapping":
                            paragraph.parts.append("\n")
                    elif local == "cr":
                        paragraph.parts.append("\n")
                    elif local == "noBreakHyphen":
                        paragraph.parts.append("-")
            return
        if kind == "paragraph":
            self.paragraphs.pop()
            text = "".join(obj.parts)
            if obj.box.numbered:
                self._emit([(obj.anchor, text.strip())] + obj.pending, obj.sink)
            else:
                obj.box.buffer.append(text)
                obj.box.pending.extend(obj.pending)
        elif kind == "box":
            self.boxes.pop()
            self._flush(obj)
        elif kind == "table":
            self.tables.pop()
        elif kind == "row":
            self.rows.pop()

    def _flush(self, box: _WordBox) -> None:
        if box.numbered:
            return
        units = [(box.label, "\n".join(box.buffer).strip())] + box.pending
        box.buffer = []
        box.pending = []
        self._emit(units, box.sink)

    def _emit(self, units: list[tuple[str, str]], sink) -> None:
        if sink is not None:
            sink.pending.extend(units)
            return
        for label, text in units:
            if not self.collector.add(label, text):
                self.stopped = True
                return


def _read_word(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "word"
    verdict = _ole2_verdict(path, family, LEGACY_WORD_REASON)
    if verdict:
        return verdict

    archive, package, bad = _open_package(path, family, "Word document", limits)
    if bad:
        return bad
    with archive:
        try:
            return _read_word_package(package, limits, family)
        except _OverBudget as exc:
            return _over_budget(family, exc)


def _walk_word_part(package: _Package, part: str, walker: _WordWalker) -> None:
    with contextlib.closing(_iter_xml(lambda: package.open(part))) as events:
        for event, element in events:
            walker.feed(event, element)
            if walker.stopped:
                return


def _read_word_package(package: _Package, limits: _Limits, family: str) -> Extraction:
    """Read the main part, then headers, footers, footnotes and endnotes.

    The main part comes from the officeDocument relationship, so a package
    whose main part is word/document2.xml reads too. The other parts come
    from the main part's relationships. Media parts are never opened, and
    they do not count toward max_file_bytes.
    """
    main = _main_part(package, "word/document.xml")
    if main is None:
        if package.scan.exhausted:
            return _cut_short(family, package.scan)
        return Extraction(
            "corrupted",
            "a zip archive that is not a Word document: it has no main document part",
            family,
        )

    relationships = _relationships(package, main)
    by_id = {rid: (rtype.rsplit("/", 1)[-1], target, raw)
             for rid, rtype, target, raw in relationships}
    wanted = [package.find(target) for _, rtype, target, _ in relationships
              if rtype.rsplit("/", 1)[-1] in ("header", "footer", "footnotes", "endnotes")]
    package.require([main] + [name for name in wanted if name])

    collector = _Collector(limits)
    failures: list[str] = []
    incomplete: list[str] = []
    walker = _WordWalker(collector)
    try:
        _walk_word_part(package, main, walker)
    except _OverBudget:
        raise
    except _TooDeep:
        incomplete.append(_depth_note(main))
    except _EntityDeclared:
        return Extraction("corrupted", f"{main} {ENTITY_REASON}", family)
    except Exception as exc:  # noqa: BLE001
        if not package.scan.exhausted:
            return Extraction(
                "corrupted",
                f"the Word document does not open: {main} does not parse: "
                f"{_short(str(exc), 200)}",
                family,
            )
    if walker.root is None and package.scan.exhausted:
        return _cut_short(family, package.scan)
    root_namespace, root_local = walker.root or ("", "")
    if root_namespace not in _W_NAMESPACES or root_local != "document":
        return Extraction(
            "corrupted",
            f"a zip archive that is not a Word document: its main part {main} "
            "holds no Word document",
            family,
        )

    extra: list[tuple[str | None, str | None, str]] = []
    for kind in ("header", "footer"):
        ordered: list[str] = []
        for rid in walker.references:
            rel_kind, target, raw = by_id.get(rid, ("", None, ""))
            if rel_kind == kind and (target or raw) not in ordered:
                ordered.append(target or raw)
        for _, rtype, target, raw in relationships:
            if rtype.rsplit("/", 1)[-1] == kind and (target or raw) not in ordered:
                ordered.append(target or raw)
        for number, target in enumerate(ordered, start=1):
            extra.append((f"{kind} {number}", target, f"{kind} {number}"))
    for kind in ("footnotes", "endnotes"):
        for _, rtype, target, raw in relationships:
            if rtype.rsplit("/", 1)[-1] == kind:
                extra.append((None, target or raw, f"the {kind} part"))
                break

    for label, target, what in extra:
        if collector.full or package.scan.exhausted:
            break
        name = package.find(target)
        if name is None:
            failures.append(f"{what} names the part {target}, which is not in the package")
            continue
        mark = collector.checkpoint()
        try:
            _walk_word_part(package, name, _WordWalker(collector, label))
        except _OverBudget:
            raise
        except _TooDeep:
            incomplete.append(_depth_note(name))
        except _EntityDeclared:
            collector.rollback(mark)
            failures.append(f"{what} ({name}) {ENTITY_REASON}")
        except Exception as exc:  # noqa: BLE001
            if package.scan.exhausted:
                break
            collector.rollback(mark)
            failures.append(f"{what} ({name}) does not parse: {_short(str(exc), 200)}")

    notes = [] if collector.found_text else _media_note(package.infos, "word/media/")
    return _result(family, collector, failures, 1, notes, incomplete, package.scan)


# ---------------------------------------------------------------------------
# odt
# ---------------------------------------------------------------------------


_ODF_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_ODF_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_ODF_P = f"{{{_ODF_TEXT}}}p"
_ODF_H = f"{{{_ODF_TEXT}}}h"
_ODF_SPACE = f"{{{_ODF_TEXT}}}s"
_ODF_TAB = f"{{{_ODF_TEXT}}}tab"
_ODF_LINE_BREAK = f"{{{_ODF_TEXT}}}line-break"
_ODF_ANNOTATION = f"{{{_ODF_OFFICE}}}annotation"
# The author and the date of a comment are metadata, and not comment text.
_ODF_ANNOTATION_METADATA = frozenset({
    "{http://purl.org/dc/elements/1.1/}creator",
    "{http://purl.org/dc/elements/1.1/}date",
    "{urn:oasis:names:tc:opendocument:xmlns:meta:1.0}date-string",
    f"{{{_ODF_OFFICE}}}annotation-end",
})


def _read_odt(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "odt"
    archive, package, bad = _open_package(path, family, "OpenDocument text file",
                                          limits)
    if bad:
        return bad
    with archive:
        try:
            return _read_odt_package(package, limits, family)
        except _OverBudget as exc:
            return _over_budget(family, exc)


def _read_odt_package(package: _Package, limits: _Limits, family: str) -> Extraction:
    manifest = package.find("META-INF/manifest.xml")
    content = package.find("content.xml")
    package.require([name for name in (manifest, content) if name])

    if manifest is not None and _manifest_declares_encryption(package, manifest):
        return Extraction(
            "encrypted",
            "the document is password protected: its manifest declares "
            "encryption data",
            family,
        )
    if content is None:
        return Extraction(
            "corrupted",
            "a zip archive that is not an OpenDocument text file: it has "
            "no content.xml",
            family,
        )

    collector = _Collector(limits)
    incomplete: list[str] = []
    try:
        with contextlib.closing(_iter_xml(lambda: package.open(content))) as events:
            _walk_odt_events(events, collector, package.scan)
    except _OverBudget:
        raise
    except _TooDeep:
        incomplete.append(_depth_note("content.xml"))
    except _EntityDeclared:
        return Extraction("corrupted", f"content.xml {ENTITY_REASON}", family)
    except Exception as exc:  # noqa: BLE001
        if not package.scan.exhausted:
            return Extraction(
                "corrupted",
                f"content.xml does not parse: {_xml_error_text(exc)}",
                family,
            )
    return _result(family, collector, [], 1, [], incomplete, package.scan)


def _manifest_declares_encryption(package: _Package, name: str) -> bool:
    try:
        with contextlib.closing(_iter_xml(lambda: package.open(name))) as events:
            for event, element in events:
                if event == "start" and _local(element.tag) == "encryption-data":
                    return True
        return False
    except _OverBudget:
        raise
    except Exception:  # noqa: BLE001
        try:
            return b"encryption-data" in package.read(name)
        except _OverBudget:
            raise
        except Exception:  # noqa: BLE001 - content.xml then reports the damage
            return False


class _OdtOwner:
    """A paragraph or a comment that collects text pieces.

    parts keeps at most max_chars + 1 characters, spaces from text:s
    included, and pending keeps at most max_units units. The collector
    cannot take more than that from one owner, so a larger owner is cut
    anyway. White space before the first text is not kept, because the unit
    is stripped, so it uses none of the room. overflow records that text
    other than white space was left out, so the result says that the reading
    was cut.
    """

    __slots__ = ("label", "comment", "anchor", "parts", "pending", "paragraphs",
                 "size", "overflow")

    def __init__(self, label: str, comment: bool, anchor):
        self.label = label
        self.comment = comment
        self.anchor = anchor
        self.parts: list[str] = []
        self.pending: list[tuple[str, str]] = []
        self.paragraphs = 0
        self.size = 0
        self.overflow = False

    def add(self, piece: str, cap: int) -> None:
        if not self.parts and (not piece or piece.isspace()):
            return
        room = cap - self.size
        if len(piece) > room:
            if not self.overflow and piece[max(room, 0):].strip():
                self.overflow = True
            piece = piece[:max(room, 0)]
        if piece:
            self.parts.append(piece)
            self.size += len(piece)

    def hold(self, units: list[tuple[str, str]], cap: int) -> None:
        room = cap - len(self.pending)
        if len(units) > room:
            if any(text for _, text in units[max(room, 0):]):
                self.overflow = True
            units = units[:max(room, 0)]
        self.pending.extend(units)


_ODT_CUT_NOTE = ("a paragraph or a comment holds more text than the extraction "
                 "can keep, so the reader cut it")


def _walk_odt_events(events, collector: _Collector, scan: _Scan | None = None) -> None:
    """Emit one unit per text:p and text:h, and one per comment.

    Paragraphs are numbered in start tag order. A paragraph inside another
    paragraph, such as one in a footnote body or a frame, is its own unit,
    and it comes after the paragraph that holds it. A comment
    (office:annotation) is one unit located "comment in paragraph N". Its
    author and date are left out, and its paragraphs do not get numbers.
    When the scan budget ends the part, the paragraphs and comments that
    are open give their text so far, outermost first, before the error goes
    to the caller.

    Each frame is [element, owner, last child, keeps text].
    """
    frames: list[list] = []
    try:
        _walk_odt_frames(events, collector, frames)
    except Exception:
        if scan is not None and scan.exhausted:
            _flush_odt_owners(frames, collector)
        raise


def _flush_odt_owners(frames: list[list], collector: _Collector) -> None:
    seen: set[int] = set()
    for frame in frames:
        owner = frame[1]
        if owner is None or id(owner) in seen:
            continue
        seen.add(id(owner))
        if owner.overflow:
            collector.mark_cut(_ODT_CUT_NOTE)
        units = [(owner.label, "".join(owner.parts).strip())] + owner.pending
        for label, text in units:
            if not collector.add(label, text):
                return


def _walk_odt_frames(events, collector: _Collector, frames: list[list]) -> None:
    number = 0
    chars = collector.max_chars + 1
    units_cap = collector.max_units + 1

    def enclosing_paragraph():
        for frame in reversed(frames):
            owner = frame[1]
            if owner is not None and not owner.comment:
                return owner
        return None

    for event, element in events:
        tag = element.tag
        if event == "start":
            parent = frames[-1] if frames else None
            owner = parent[1] if parent else None
            keeps = parent[3] if parent else True
            if parent is not None:
                piece = parent[0].text if parent[2] is None else parent[2].tail
                if piece and owner is not None and keeps:
                    owner.add(piece, chars)
                parent[2] = None
            if tag == _ODF_ANNOTATION:
                anchor = enclosing_paragraph()
                owner = _OdtOwner(f"comment in {anchor.label}" if anchor else "comment",
                                  True, anchor)
                keeps = True
            elif tag in _ODF_ANNOTATION_METADATA:
                keeps = False
            elif tag in (_ODF_P, _ODF_H):
                if owner is not None and owner.comment:
                    if owner.paragraphs:
                        owner.add("\n", chars)
                    owner.paragraphs += 1
                else:
                    number += 1
                    owner = _OdtOwner(f"paragraph {number}", False, None)
                    keeps = True
            elif owner is not None and keeps:
                if tag == _ODF_SPACE:
                    try:
                        count = int(element.get(f"{{{_ODF_TEXT}}}c", "1"))
                    except ValueError:
                        count = 1
                    if owner.parts and owner.size < chars:
                        owner.add(" " * max(1, min(count, 1000)), chars)
                elif tag == _ODF_TAB:
                    owner.add("\t", chars)
                elif tag == _ODF_LINE_BREAK:
                    owner.add("\n", chars)
            frames.append([element, owner, None, keeps])
            continue

        frame = frames.pop()
        owner = frame[1]
        piece = element.text if frame[2] is None else frame[2].tail
        if piece and owner is not None and frame[3] and tag not in (
                _ODF_SPACE, _ODF_TAB, _ODF_LINE_BREAK):
            owner.add(piece, chars)
        parent = frames[-1] if frames else None
        if parent is not None:
            parent[2] = element
        if owner is None or (parent is not None and parent[1] is owner):
            continue
        units = [(owner.label, "".join(owner.parts).strip())] + owner.pending
        owner.parts, owner.pending = [], []
        destination = owner.anchor if owner.comment else enclosing_paragraph()
        if destination is not None:
            destination.hold(units, units_cap)
            if owner.overflow:
                destination.overflow = True
            continue
        if owner.overflow:
            collector.mark_cut(_ODT_CUT_NOTE)
        for label, text in units:
            if not collector.add(label, text):
                return


# ---------------------------------------------------------------------------
# rtf
# ---------------------------------------------------------------------------


_RTF_TOKEN = re.compile(
    rb"\\([a-zA-Z]{1,32})(-?[0-9]{1,10})? ?"  # 1, 2: a control word
    rb"|\\'([0-9a-fA-F]{2})"                  # 3: a hex escape
    rb"|\\(.)"                                # 4: a control symbol
    rb"|([{}])"                               # 5: a group edge
    rb"|([^\\{}\r\n]+)"                       # 6: a run of text
    rb"|[\r\n]+"                              # raw line ends, which RTF ignores
    rb"|\\",                                  # a lone backslash at the end
    re.DOTALL,
)

# Groups that hold tables, metadata or binary data instead of document text.
# shprslt is the picture that older readers show in place of a shape. The
# shape's own text is in shptxt, which the reader reads.
_RTF_DESTINATIONS = frozenset({
    "fonttbl", "colortbl", "stylesheet", "info", "pict",
    "listtable", "listoverridetable", "revtbl", "rsidtbl", "generator",
    "xmlnstbl", "themedata", "colorschememapping", "datastore",
    "latentstyles", "objdata", "filetbl", "fldinst", "shprslt",
})

_RTF_BREAKS = frozenset({"par", "sect", "page", "row"})
_RTF_CHARACTERS = {
    "line": "\n", "tab": "\t", "cell": "\t",
    "lquote": "\u2018", "rquote": "\u2019",
    "ldblquote": "\u201c", "rdblquote": "\u201d",
    "bullet": "\u2022", "endash": "\u2013", "emdash": "\u2014",
    "emspace": " ", "enspace": " ", "qmspace": " ",
}
_RTF_CHARSETS = {"ansi": "cp1252", "mac": "mac_roman", "pc": "cp437", "pca": "cp850"}
_RTF_MAX_DEPTH = 1000


def _rtf_codec(parameter: bytes | None) -> str:
    try:
        number = int(parameter or b"")
    except ValueError:
        return "cp1252"
    name = {65001: "utf-8", 10000: "mac_roman", 20127: "ascii",
            28591: "latin-1"}.get(number, f"cp{number}")
    try:
        codecs.lookup(name)
    except LookupError:
        return "cp1252"
    return name


def _read_rtf(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "rtf"
    refused = _too_large(family, size, limits)
    if refused:
        return refused

    scan = _Scan(limits.max_scan_bytes)
    data = _read_scanned(path, scan)
    stripped = data.lstrip(b" \t\r\n")
    if stripped.startswith(b"\xef\xbb\xbf"):
        stripped = stripped[3:]
    if not stripped.startswith(b"{\\rtf"):
        if scan.exhausted and len(stripped) < 8:
            return _cut_short(family, scan)
        return Extraction(
            "corrupted",
            "the file does not start with {\\rtf, so it is not a valid RTF file",
            family,
        )

    collector = _Collector(limits)
    open_groups = _rtf_paragraphs(stripped, collector)
    failures = []
    if open_groups and not scan.exhausted:
        failures.append(
            f"the file ends inside {open_groups} open groups, so it looks cut short"
        )
    return _result(family, collector, failures, 0, scan=scan)


def _rtf_paragraphs(data: bytes, collector: _Collector) -> int:
    """Emit RTF paragraphs and return the number of groups left open.

    The extractor handles groups, control words, hex escapes in the
    document code page, \\uN with its fallback characters, and skipped
    destinations. The text of a shape (shptxt) is read, also inside the
    skipped shape instructions. It stops when the outer group closes, so
    bytes after the document do not become text.
    """
    codec = "cp1252"
    skip = False
    uc = 1
    stack: list[tuple[bool, int]] = []
    # Groups that open deeper than _RTF_MAX_DEPTH are only counted. Their
    # text is skipped, so their state does not need a stack entry.
    overflow = 0
    pending = 0          # fallback characters still to skip after \uN
    group_start = False  # true directly after "{", where \* is valid
    hex_bytes = bytearray()
    parts: list[str] = []
    paragraph = 0
    position = 0
    length = len(data)

    def flush_hex() -> None:
        if hex_bytes:
            parts.append(bytes(hex_bytes).decode(codec, "replace"))
            hex_bytes.clear()

    def end_paragraph() -> bool:
        nonlocal paragraph
        flush_hex()
        text = "".join(parts)
        parts.clear()
        paragraph += 1
        text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        return collector.add(f"paragraph {paragraph}", text.strip())

    while position < length:
        match = _RTF_TOKEN.match(data, position)
        if match is None:
            position += 1
            continue
        position = match.end()
        word, parameter, hex_digits, symbol, brace, run = match.group(1, 2, 3, 4, 5, 6)
        at_group_start = group_start
        group_start = False
        if hex_digits is None:
            flush_hex()

        if brace is not None:
            pending = 0
            if brace == b"{":
                if len(stack) > _RTF_MAX_DEPTH:
                    overflow += 1
                else:
                    stack.append((skip, uc))
                    if len(stack) > _RTF_MAX_DEPTH:
                        skip = True
                group_start = True
                continue
            if overflow:
                overflow -= 1
                continue
            if stack:
                skip, uc = stack.pop()
            if not stack:
                break
            continue

        if word is not None:
            name = word.decode("ascii")
            if name == "bin":
                position = min(length, position + max(0, int(parameter or 0)))
                continue
            if name == "ansicpg":
                codec = _rtf_codec(parameter)
                continue
            if name in _RTF_CHARSETS and not stack[1:]:
                codec = _RTF_CHARSETS[name]
                continue
            if name == "uc":
                uc = max(0, min(int(parameter or 1), 10))
                continue
            if pending:
                pending -= 1
                continue
            if name == "shptxt":
                if len(stack) <= _RTF_MAX_DEPTH:
                    skip = False
                continue
            if name in _RTF_DESTINATIONS:
                skip = True
                continue
            if skip:
                continue
            if name == "u":
                value = int(parameter or 0)
                if value < 0:
                    value += 65536
                if 0 <= value <= 0xFFFF:
                    parts.append(chr(value))
                pending = uc
                continue
            if name in _RTF_BREAKS:
                if not end_paragraph():
                    return 0
                continue
            if name in _RTF_CHARACTERS:
                parts.append(_RTF_CHARACTERS[name])
            continue

        if hex_digits is not None:
            if pending:
                pending -= 1
                continue
            if not skip:
                hex_bytes.append(int(hex_digits, 16))
            continue

        if symbol is not None:
            if symbol == b"*":
                if at_group_start:
                    skip = True
                continue
            if pending:
                pending -= 1
                continue
            if skip:
                continue
            if symbol in (b"\\", b"{", b"}"):
                parts.append(symbol.decode("ascii"))
            elif symbol == b"~":
                parts.append(" ")
            elif symbol == b"_":
                parts.append("-")
            elif symbol in (b"\n", b"\r"):
                if not end_paragraph():
                    return 0
            continue

        if run is not None:
            if pending:
                cut = min(pending, len(run))
                run = run[cut:]
                pending -= cut
            if not skip and run:
                parts.append(run.decode(codec, "replace"))
            continue

    flush_hex()
    if "".join(parts).strip():
        end_paragraph()
    return len(stack) + overflow


# ---------------------------------------------------------------------------
# presentation (.pptx)
# ---------------------------------------------------------------------------


_SLIDE_PART = re.compile(r"^ppt/slides/[^/]+\.xml$")
_NOTES_FOLDER = "ppt/notesSlides/"
# Placeholders that hold a slide number, a slide picture, a date, a header or
# a footer. Their text repeats on every page and says nothing about the deck.
_SLIDE_SKIP = frozenset({"sldNum"})
_NOTES_SKIP = frozenset({"sldNum", "sldImg", "hdr", "ftr", "dt"})


def _read_presentation(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "presentation"
    verdict = _ole2_verdict(path, family, LEGACY_PRESENTATION_REASON)
    if verdict:
        return verdict

    archive, package, bad = _open_package(path, family, "presentation", limits)
    if bad:
        return bad
    with archive:
        try:
            return _read_presentation_package(package, limits, family)
        except _OverBudget as exc:
            return _over_budget(family, exc)


def _natural_key(name: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def _read_presentation_package(package: _Package, limits: _Limits,
                               family: str) -> Extraction:
    """Read the slides in the order of p:sldIdLst in ppt/presentation.xml.

    Slide numbers are positions in that list, as PowerPoint shows them. A
    slide part that the list does not name is a deleted slide that a tool
    left in the package, so the reader skips it with a note. A list entry
    that names a part an earlier entry named is read only once, with a note.
    Notes come through each slide's relationships, and a notes target
    outside ppt/notesSlides/ is skipped with a note.

    The declared sizes of all listed slide parts count toward
    max_file_bytes before any slide is read. Each slide's relationships are
    read just before the slide, so the reading stops at max_units or at the
    scan budget without reading the relationships of later slides. The
    notes part of a slide counts toward max_file_bytes before that slide is
    read.
    """
    scan = package.scan
    main = _main_part(package, "ppt/presentation.xml")
    if main is None:
        if scan.exhausted:
            return _cut_short(family, scan)
        return Extraction(
            "corrupted",
            "a zip archive that is not a presentation: it has no "
            "ppt/presentation.xml",
            family,
        )
    relationships = {rid: (rtype, target, raw)
                     for rid, rtype, target, raw in _relationships(package, main)}
    slide_ids: list[str] = []
    try:
        _presentation_slide_ids(package, main, slide_ids)
    except _OverBudget:
        raise
    except _WrongRoot:
        return Extraction(
            "corrupted",
            f"a zip archive that is not a presentation: its main part {main} "
            "holds no presentation",
            family,
        )
    except _EntityDeclared:
        return Extraction("corrupted", f"{main} {ENTITY_REASON}", family)
    except Exception as exc:  # noqa: BLE001
        if not scan.exhausted:
            return Extraction(
                "corrupted",
                f"the presentation does not open: {main} does not parse: "
                f"{_xml_error_text(exc)}",
                family,
            )
        # The budget cut the slide list. The entries read before the cut
        # are real, so the reader reads those slides.

    notes: list[str] = []
    slides: list[tuple[int, str]] = []
    first_number: dict[str, int] = {}
    missing = repeats = 0
    for number, rid in enumerate(slide_ids, start=1):
        rtype, target, raw = relationships.get(rid, ("", None, ""))
        name = package.find(target) if rtype.endswith("/slide") else None
        if name is None or not name.lower().endswith(".xml"):
            missing += 1
            if missing <= _SLIDE_NOTE_LIMIT:
                notes.append(f"slide {number} points to {target or raw or rid!s}, "
                             "which is not a slide part in the package; the reader "
                             "skipped it")
            continue
        if name in first_number:
            repeats += 1
            continue
        first_number[name] = number
        slides.append((number, name))
    if missing > _SLIDE_NOTE_LIMIT:
        notes.append(f"{missing - _SLIDE_NOTE_LIMIT} more slides point to parts "
                     "that are not slide parts in the package; the reader skipped them")
    if repeats:
        notes.append(f"{repeats} entries of the slide list in {main} name a slide "
                     "part that an earlier entry names; the reader read each part once")
    unlisted = sorted((name for name in package.infos
                       if _SLIDE_PART.match(name) and name not in first_number),
                      key=_natural_key)
    if unlisted:
        shown = ", ".join(unlisted[:5]) + (", ..." if len(unlisted) > 5 else "")
        notes.append(f"the package holds {len(unlisted)} slide parts that {main} "
                     f"does not list ({shown}); the reader skipped them")
    package.require([name for _, name in slides])

    collector = _Collector(limits)
    failures: list[str] = []
    incomplete: list[str] = []
    parts_ok = 0
    for number, name in slides:
        if collector.full or scan.exhausted:
            break
        notes_name = _slide_notes_part(package, name, number, notes)
        package.require([part for part in (name, notes_name) if part])
        location = f"slide {number}"
        if not _read_slide_part(package, name, location, _SLIDE_SKIP, collector,
                                failures, incomplete):
            continue
        parts_ok += 1
        if collector.full or notes_name is None:
            continue
        _read_slide_part(package, notes_name, f"{location} notes", _NOTES_SKIP,
                         collector, failures, incomplete, notes_part=True)

    extra = [] if collector.found_text else _media_note(package.infos, "ppt/media/")
    return _result(family, collector, failures, parts_ok, notes + extra, incomplete,
                   scan)


# A deck whose slide list names many parts that do not exist gets this many
# notes that name a slide, and one note that counts the rest.
_SLIDE_NOTE_LIMIT = 5


def _slide_notes_part(package: _Package, slide: str, number: int,
                      notes: list[str]) -> str | None:
    """The notes part of one slide, or None. A target outside the folder is noted."""
    for _, rtype, target, raw in _relationships(package, slide):
        if not rtype.endswith("/notesSlide"):
            continue
        inside = (target is not None and target.startswith(_NOTES_FOLDER)
                  and "/" not in target[len(_NOTES_FOLDER):])
        if not inside:
            notes.append(f"slide {number} notes point to {target or raw}, "
                         f"outside {_NOTES_FOLDER}; the reader skipped them")
            return None
        return package.find(target)
    return None


def _presentation_slide_ids(package: _Package, part: str, ids: list[str]) -> list[str]:
    """Add the relationship ids of p:sldIdLst to ids, in order.

    The ids go into the list that the caller passes, so the ids read before
    a scan budget cut stay with the caller when the parse fails.
    """
    parents: list[str] = []
    with contextlib.closing(_iter_xml(lambda: package.open(part))) as events:
        for event, element in events:
            local = _local(element.tag)
            if event == "end":
                parents.pop()
                continue
            if not parents and local != "presentation":
                raise _WrongRoot(local)
            if local == "sldId" and parents and parents[-1] == "sldIdLst":
                rid = next((value for key, value in element.attrib.items()
                            if _local(key) == "id" and "relationships" in key), None)
                if rid:
                    ids.append(rid)
            parents.append(local)
    return ids


def _read_slide_part(package: _Package, part: str, location: str, skip_types,
                     collector: _Collector, failures: list[str],
                     incomplete: list[str], notes_part: bool = False) -> bool:
    """Read one slide or notes part. False when it failed to parse."""
    what = f"{location}" if notes_part else location
    verb = "do not parse" if notes_part else "does not parse"
    mark = collector.checkpoint()
    try:
        _emit_drawing_paragraphs(package, part, location, skip_types, collector)
    except _OverBudget:
        raise
    except _TooDeep:
        incomplete.append(_depth_note(what))
    except _EntityDeclared:
        collector.rollback(mark)
        failures.append(f"{what} {ENTITY_REASON}")
        return False
    except Exception as exc:  # noqa: BLE001
        if package.scan.exhausted:
            # The budget ended the part. The paragraphs read before the cut
            # are real, so they stay.
            return True
        collector.rollback(mark)
        failures.append(f"{what} {verb}: {_xml_error_text(exc)}")
        return False
    return True


def _emit_drawing_paragraphs(package: _Package, part: str, location: str,
                             skip_types, collector: _Collector) -> None:
    """One unit per DrawingML paragraph (a:p), in document order.

    A shape whose placeholder type is in skip_types is left out. In
    mc:AlternateContent, only the first mc:Choice is read. The open
    paragraph keeps at most max_chars + 1 characters, because the collector
    cannot take more from it. When the scan budget ends the part inside a
    paragraph, the text of that paragraph so far becomes a unit before the
    error goes to the caller.
    """
    frames: list[tuple[str | None, list | None]] = []
    shapes: list[list] = []
    paragraph: list[str] | None = None
    size = 0
    overflow = False
    cap = collector.max_chars + 1
    skip = 0

    def emit() -> bool:
        if overflow:
            collector.mark_cut(_DRAWING_CUT_NOTE)
        return collector.add(location, "".join(paragraph).strip())

    try:
        with contextlib.closing(_iter_xml(lambda: package.open(part))) as events:
            for event, element in events:
                if event == "start":
                    if skip:
                        skip += 1
                        continue
                    namespace, local = _split_tag(element.tag)
                    parent = frames[-1] if frames else None
                    if namespace == _MC_NAMESPACE:
                        if (local in ("Choice", "Fallback") and parent is not None
                                and parent[0] == "alt"):
                            if parent[1][0]:
                                skip = 1
                                continue
                            parent[1][0] = True
                        frames.append(("alt", [False]) if local == "AlternateContent"
                                      else (None, None))
                        continue
                    if local == "sp" and "presentationml" in namespace:
                        shape = [None]
                        shapes.append(shape)
                        frames.append(("sp", shape))
                        continue
                    if local == "ph" and "presentationml" in namespace:
                        if shapes and shapes[-1][0] is None:
                            # A placeholder without a type attribute is an
                            # object placeholder.
                            shapes[-1][0] = element.get("type", "obj")
                    elif local == "p" and "drawingml" in namespace:
                        if shapes and shapes[-1][0] in skip_types:
                            skip = 1
                            continue
                        if paragraph is None:
                            paragraph, size, overflow = [], 0, False
                            frames.append(("p", None))
                            continue
                    frames.append((None, None))
                    continue

                if skip:
                    skip -= 1
                    continue
                kind, _ = frames.pop()
                if kind == "sp":
                    shapes.pop()
                elif kind == "p":
                    stop = not emit()
                    paragraph = None
                    if stop:
                        return
                elif paragraph is not None:
                    namespace, local = _split_tag(element.tag)
                    if "drawingml" in namespace:
                        piece = None
                        if local == "t":
                            piece = element.text or ""
                        elif local == "br":
                            piece = "\n"
                        if piece is not None:
                            if size + len(piece) > cap:
                                if piece[max(cap - size, 0):].strip():
                                    overflow = True
                                piece = piece[:max(cap - size, 0)]
                            if piece:
                                paragraph.append(piece)
                                size += len(piece)
    except Exception:
        if package.scan.exhausted and paragraph is not None:
            emit()
        raise


_DRAWING_CUT_NOTE = ("a slide paragraph holds more text than the extraction can "
                     "keep, so the reader cut it")


# ---------------------------------------------------------------------------
# structured (.json .yaml .yml)
# ---------------------------------------------------------------------------


_PLAIN_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _read_structured(path: Path, size: int, limits: _Limits) -> Extraction:
    """Read JSON and YAML scalars with a lazy walk over tokens or events.

    Neither format is loaded into objects first. The walk emits each scalar
    as the parser reaches it, so max_units stops the parsing too, and a file
    of empty lists or nulls costs no more memory than its text. The scan
    budget of a YAML file is max_scan_bytes divided by YAML_SCAN_DIVISOR,
    because PyYAML parses in pure Python.
    """
    family = "structured"
    is_yaml = path.suffix.lower() in (".yaml", ".yml")
    yaml = None
    if is_yaml:
        yaml = _optional("yaml")
        if yaml is None:
            return _missing_package(family, "PyYAML (import name yaml)")
        refused = _too_large(family, size, limits,
                             min(limits.max_file_bytes, MAX_YAML_BYTES))
    else:
        refused = _too_large(family, size, limits)
    if refused:
        return refused

    scan_limit = limits.max_scan_bytes
    if is_yaml and scan_limit is not None:
        scan_limit //= YAML_SCAN_DIVISOR
    scan = _Scan(scan_limit)
    text, encoding = _decode_bytes(_read_scanned(path, scan), scan.exhausted)
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return _blank(family, scan)

    kind = "YAML" if is_yaml else "JSON"
    collector = _Collector(limits)
    try:
        if is_yaml:
            incomplete = _walk_yaml_events(text, collector, yaml, scan.exhausted)
        else:
            incomplete = _walk_json_tokens(text, collector, scan.exhausted)
    except Exception as exc:  # noqa: BLE001
        detail = _yaml_error_text(exc, text) if is_yaml else _short(str(exc), 200)
        return Extraction("corrupted", f"the {kind} does not parse: {detail}", family)
    return _result(family, collector, [], 1, _decode_note(encoding), incomplete, scan)


class _YamlValueError(Exception):
    """A YAML scalar that does not convert to its type, and its place.

    problem_mark has the name that PyYAML gives the place of an error, so
    _yaml_error_at_cut and _yaml_error_text read it the same way.
    """

    def __init__(self, error: BaseException, mark):
        super().__init__(type(error).__name__)
        self.error = error
        self.problem_mark = mark


def _yaml_error_text(exc: BaseException, text: str = "") -> str:
    """The kind of a YAML error and its line and column, without the file's text.

    str() of a PyYAML error quotes the line of the file around the problem,
    and a problem, a tag or a failed value can quote a token of the file. A
    reason goes into the review table, the readiness summary and the chat's
    context, so it names the kind of error and the place, and it leaves the
    content of the file out. A MarkedYAMLError gives its context and problem
    without their quoted pieces. Any other error gives its exception type
    only, with the line and the column when they are known.
    """
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None)
    if isinstance(exc, _YamlValueError):
        detail = f"a value does not convert to its type: {type(exc.error).__name__}"
    elif problem:
        context = getattr(exc, "context", None)
        detail = _without_quoted_text(f"{context}, {problem}" if context else str(problem))
    else:
        detail = type(exc).__name__
    where = ""
    position = getattr(exc, "position", None)
    if mark is not None:
        where = f" (line {mark.line + 1}, column {mark.column + 1})"
    elif isinstance(position, int) and 0 <= position <= len(text):
        # A ReaderError gives a character position and no mark.
        line = text.count("\n", 0, position) + 1
        column = position - text.rfind("\n", 0, position)
        where = f" (line {line}, column {column})"
    return _short(detail, 200) + where


def _emit_scalar(collector: _Collector, location: str, value) -> bool:
    if isinstance(value, bool) or value is None:
        return not collector.full
    if isinstance(value, (str, int, float)):
        return collector.add(location, str(value).strip())
    if isinstance(value, (_dt.datetime, _dt.date)):
        return collector.add(location, value.isoformat())
    return not collector.full


class _Step(str):
    """A path step that is built already, so _key_segment passes it through."""

    __slots__ = ()


def _key_segment(key, repeat: int = 1) -> str:
    """The path step of a mapping key, cut to MAX_SEGMENT_CHARS characters.

    repeat numbers a cut key that repeats inside one container. The number
    goes inside the brackets, because "[2]" after a key already means item 2
    of the list under that key.
    """
    if isinstance(key, _Step):
        return key
    if (isinstance(key, str) and len(key) <= MAX_SEGMENT_CHARS
            and _PLAIN_KEY.fullmatch(key)):
        return f".{key}"
    text = _cut_segment(str(key)).replace("\\", "\\\\").replace("'", "\\'")
    if repeat > 1:
        return f"['{text}' #{repeat}]"
    return f"['{text}']"


def _marked_key(key) -> bool:
    """True when the step of this key can collide with the step of another.

    A key longer than MAX_SEGMENT_CHARS is cut, and a key that holds
    LOCATION_CUT_MARK itself reads like a cut key. Every other key keeps its
    whole text, so its step is already distinct. The two tests here cost one
    length and one substring search, and they keep the walks from building a
    step for every short key.
    """
    return isinstance(key, str) and (len(key) > MAX_SEGMENT_CHARS
                                     or LOCATION_CUT_MARK in key)


def _mapping_step(seen: dict, key) -> _Step:
    """The step of a key from _marked_key, with an index when it repeats.

    Two long keys that differ only after the cut give one step, and a reader
    then cannot tell the two fields apart. seen counts the steps of one
    container, so the second key with a step and every later one carries an
    index.
    """
    step = _key_segment(key)
    repeat = seen[step] = seen.get(step, 0) + 1
    return _Step(step if repeat == 1 else _key_segment(key, repeat))


def _structured_depth_note(kind: str) -> str:
    return (f"the {kind} nests deeper than {MAX_STRUCTURED_DEPTH} levels, so "
            "the reader stopped at that depth and did not read the rest")


def _yaml_error_at_cut(exc: BaseException, text: str) -> bool:
    """True when a YAML error points into the last two lines of a cut text.

    A document that the scan budget cut ends in the middle of a node, and
    PyYAML reports that at the end of the stream. An error earlier in the
    text is a real error.
    """
    mark = getattr(exc, "problem_mark", None)
    if mark is None:
        return False
    last = text.rfind("\n", 0, max(len(text) - 1, 0))
    tail_start = text.rfind("\n", 0, last) + 1 if last > 0 else 0
    return mark.index >= tail_start


def _walk_yaml_events(text: str, collector: _Collector, yaml,
                      cut: bool = False) -> list[str]:
    """Emit YAML scalars from the parser's events, without recursion.

    PyYAML's safe loader resolves and builds each scalar on its own, so a
    scalar reads as in safe_load. An alias to a scalar repeats the scalar,
    and an alias to a container is skipped, because its scalars were read
    where the container was defined. A mapping key that is itself a
    container gets the key "?". A cut key that repeats inside one mapping
    carries an index, so two long keys that differ only after the cut give
    two paths. With cut, an error at the end of the text is the scan budget,
    and the walk ends without an error.
    """
    loader = yaml.SafeLoader("")
    anchors: dict[str, object] = {}
    container = object()
    documents = 0
    prefix = ""
    # A frame is [kind, path, state, cut keys seen]. For "seq", state is the
    # next index. For "map", state is None while a key comes next, and a
    # one-item list with the key while its value comes next. A "key" frame
    # is a container used as a mapping key, and nothing inside it is
    # emitted. The last slot is a dict only after a cut key, and it numbers
    # the cut keys of this mapping.
    frames: list[list] = []

    def slot() -> str | None:
        """The path of the next node: None for a key, "" inside a key.

        Each path is cut to MAX_LOCATION_CHARS as it grows, and it keeps its
        root: "$", or "document 2, $" after the first document.
        """
        if not frames:
            return prefix + "$"
        frame = frames[-1]
        if frame[0] == "seq":
            frame[2] += 1
            return _cut_location(f"{frame[1]}[{frame[2] - 1}]", len(prefix) + 1)
        if frame[0] == "map":
            if frame[2] is None:
                return None
            key = frame[2][0]
            frame[2] = None
            if _marked_key(key):
                if frame[3] is None:
                    frame[3] = {}
                step = _mapping_step(frame[3], key)
            else:
                step = _key_segment(key)
            return _cut_location(frame[1] + step, len(prefix) + 1)
        return ""

    def scalar_value(event):
        tag = event.tag
        if tag is None or tag == "!":
            tag = loader.resolve(yaml.ScalarNode, event.value, event.implicit)
        node = yaml.ScalarNode(tag, event.value, event.start_mark, event.end_mark,
                               style=event.style)
        try:
            value = loader.construct_object(node)
        except yaml.YAMLError:
            raise
        except Exception as exc:  # noqa: BLE001 - int() or float() on a bad value
            raise _YamlValueError(exc, event.start_mark) from exc
        loader.constructed_objects.clear()
        return value

    try:
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.DocumentStartEvent):
                documents += 1
                if documents == 2:
                    first = "document 1, "
                    for unit in collector.units:
                        unit.location = _cut_location(f"{first}{unit.location}",
                                                      len(first) + 1)
                prefix = f"document {documents}, " if documents > 1 else ""
            elif isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                if len(frames) >= MAX_STRUCTURED_DEPTH:
                    return [_structured_depth_note("YAML")]
                if event.anchor:
                    anchors[event.anchor] = container
                path = slot()
                if path is None:
                    frames[-1][2] = ["?"]
                    frames.append(["key", "", None, None])
                elif not path:
                    frames.append(["key", "", None, None])
                elif isinstance(event, yaml.MappingStartEvent):
                    frames.append(["map", path, None, None])
                else:
                    frames.append(["seq", path, 0, None])
            elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                frames.pop()
            elif isinstance(event, (yaml.ScalarEvent, yaml.AliasEvent)):
                if isinstance(event, yaml.ScalarEvent):
                    value = scalar_value(event)
                    if event.anchor:
                        anchors[event.anchor] = value
                else:
                    value = anchors.get(event.anchor, container)
                path = slot()
                if path is None:
                    frames[-1][2] = ["?" if value is container else value]
                elif path and value is not container:
                    if not _emit_scalar(collector, path, value):
                        return []
    except (yaml.YAMLError, _YamlValueError) as exc:
        if cut and _yaml_error_at_cut(exc, text):
            return []
        raise
    return []


_JSON_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?")
_JSON_WORDS = (("true", True), ("false", False), ("null", None),
               ("NaN", float("nan")), ("Infinity", float("inf")),
               ("-Infinity", float("-inf")))
_JSON_SPACE = re.compile(r"[ \t\n\r]*")
_JSON_SPACE_CHARACTERS = frozenset(" \t\n\r")
# The longest word in _JSON_WORDS, "-Infinity", has nine characters.
_JSON_LONGEST_WORD = 9
# The states of the JSON walk: what the next token can be.
_J_VALUE, _J_VALUE_OR_END, _J_KEY, _J_KEY_OR_END, _J_COMMA, _J_DONE = range(6)
_J_END_MESSAGES = {
    _J_VALUE: "Expecting value",
    _J_VALUE_OR_END: "Expecting value",
    _J_KEY: "Expecting property name enclosed in double quotes",
    _J_KEY_OR_END: "Expecting property name enclosed in double quotes",
    _J_COMMA: "Expecting ',' delimiter",
}


def _json_string_cut(exc: ValueError, length: int) -> bool:
    """True when a string error comes from a text that ends inside the string."""
    message = getattr(exc, "msg", "")
    position = getattr(exc, "pos", -1)
    return message.startswith("Unterminated string") or position >= length - 6


def _walk_json_tokens(text: str, collector: _Collector, cut: bool = False) -> list[str]:
    """Emit JSON scalars from a token scan, without recursion.

    Strings decode with json's own scanstring, and numbers with json.loads,
    so values read as in json.loads. true, false and null are not text, so
    they give no unit. A syntax error raises json.JSONDecodeError, with the
    message and the position that json.loads gives. With cut, a text that
    ends inside a value is the scan budget, and the walk ends without an
    error.

    The path of a container is built only when a scalar inside it becomes a
    unit, and an empty [] or {} opens no frame, so a file of empty
    containers or of nulls costs one pass over its characters. A key longer
    than MAX_SEGMENT_CHARS is the one exception: its step is built where the
    key is read, because a cut key that repeats inside one object carries an
    index. Each path is cut to MAX_LOCATION_CHARS as it grows, and it keeps
    its root "$".
    """
    from json import JSONDecodeError
    from json.decoder import scanstring

    length = len(text)
    spaces = _JSON_SPACE_CHARACTERS
    # A frame is [opener, slot in the parent, path or None, count, key, cut
    # keys seen]. For a list, count is the number of values started so far,
    # so the value that is open has the index count - 1. The last slot is a
    # dict only after a cut key, and it numbers the cut keys of this
    # container.
    frames: list[list] = []

    def container_path(depth: int) -> str:
        frame = frames[depth]
        if frame[2] is None:
            top = depth
            while frames[top][2] is None:
                top -= 1
            path = frames[top][2]
            for index in range(top + 1, depth + 1):
                slot = frames[index][1]
                if frames[index - 1][0] == "[":
                    path = _cut_location(f"{path}[{slot}]", 1)
                else:
                    path = _cut_location(path + _key_segment(slot), 1)
                frames[index][2] = path
        return frame[2]

    def value_path() -> str:
        if not frames:
            return "$"
        frame = frames[-1]
        base = container_path(len(frames) - 1)
        if frame[0] == "[":
            return _cut_location(f"{base}[{frame[3] - 1}]", 1)
        return _cut_location(base + _key_segment(frame[4]), 1)

    position = _JSON_SPACE.match(text, 0).end()
    state = _J_VALUE
    while True:
        if position >= length:
            if state == _J_DONE or cut:
                return []
            raise JSONDecodeError(_J_END_MESSAGES[state], text, position)
        character = text[position]
        if state == _J_DONE:
            raise JSONDecodeError("Extra data", text, position)

        if state == _J_VALUE or state == _J_VALUE_OR_END:
            if state == _J_VALUE_OR_END and character == "]":
                frames.pop()
                position += 1
                state = _J_COMMA if frames else _J_DONE
            else:
                if frames and frames[-1][0] == "[":
                    frames[-1][3] += 1
                if character == "[" or character == "{":
                    after = position + 1
                    if after < length and text[after] in spaces:
                        after = _JSON_SPACE.match(text, after).end()
                    closer = "]" if character == "[" else "}"
                    if after < length and text[after] == closer:
                        position = after + 1
                        state = _J_COMMA if frames else _J_DONE
                    else:
                        if len(frames) >= MAX_STRUCTURED_DEPTH:
                            return [_structured_depth_note("JSON")]
                        if frames:
                            parent = frames[-1]
                            slot = parent[3] - 1 if parent[0] == "[" else parent[4]
                            frames.append([character, slot, None, 0, None, None])
                        else:
                            frames.append([character, None, "$", 0, None, None])
                        position += 1
                        state = _J_VALUE_OR_END if character == "[" else _J_KEY_OR_END
                elif character == '"':
                    try:
                        value, position = scanstring(text, position + 1)
                    except JSONDecodeError as exc:
                        if cut and _json_string_cut(exc, length):
                            return []
                        raise
                    value = value.strip()
                    if value and not collector.add(value_path(), value):
                        return []
                    state = _J_COMMA if frames else _J_DONE
                else:
                    match = _JSON_NUMBER.match(text, position)
                    if match and not text.startswith("-Infinity", position):
                        if cut and match.end() == length:
                            return []
                        value = json.loads(match.group(0))
                        position = match.end()
                    else:
                        for word, value in _JSON_WORDS:
                            if text.startswith(word, position):
                                position += len(word)
                                break
                        else:
                            rest = text[position:position + _JSON_LONGEST_WORD]
                            if (cut and length - position < _JSON_LONGEST_WORD
                                    and any(word.startswith(rest) for word, _ in _JSON_WORDS)):
                                return []
                            raise JSONDecodeError("Expecting value", text, position)
                    if value is not None and not isinstance(value, bool):
                        if not collector.add(value_path(), str(value).strip()):
                            return []
                    state = _J_COMMA if frames else _J_DONE

        elif state == _J_COMMA:
            opener = frames[-1][0]
            if character == ",":
                position += 1
                state = _J_VALUE if opener == "[" else _J_KEY
            elif character == ("]" if opener == "[" else "}"):
                frames.pop()
                position += 1
                state = _J_COMMA if frames else _J_DONE
            else:
                raise JSONDecodeError("Expecting ',' delimiter", text, position)

        else:  # _J_KEY or _J_KEY_OR_END
            if state == _J_KEY_OR_END and character == "}":
                frames.pop()
                position += 1
                state = _J_COMMA if frames else _J_DONE
            elif character == '"':
                try:
                    key, position = scanstring(text, position + 1)
                except JSONDecodeError as exc:
                    if cut and _json_string_cut(exc, length):
                        return []
                    raise
                frame = frames[-1]
                if _marked_key(key):
                    if frame[5] is None:
                        frame[5] = {}
                    key = _mapping_step(frame[5], key)
                frame[4] = key
                if position < length and text[position] in spaces:
                    position = _JSON_SPACE.match(text, position).end()
                if position >= length:
                    if cut:
                        return []
                    raise JSONDecodeError("Expecting ':' delimiter", text, position)
                if text[position] != ":":
                    raise JSONDecodeError("Expecting ':' delimiter", text, position)
                position += 1
                state = _J_VALUE
            else:
                raise JSONDecodeError(
                    "Expecting property name enclosed in double quotes", text, position)

        if position < length and text[position] in spaces:
            position = _JSON_SPACE.match(text, position).end()


# ---------------------------------------------------------------------------
# legacy_office (.doc .ppt)
# ---------------------------------------------------------------------------


def _read_legacy_office(path: Path, size: int, limits: _Limits,
                        reader: LegacyOfficeReader | None) -> Extraction:
    family = "legacy_office"
    if reader is None:
        return Extraction("unsupported", LEGACY_OFFICE_REASON, family)
    refused = _too_large(family, size, limits)
    if refused:
        return refused
    try:
        result = reader(path)
    except Exception as exc:  # noqa: BLE001
        return Extraction(
            "corrupted",
            f"the legacy Office reader failed: {type(exc).__name__}: "
            f"{_short(str(exc), 200)}",
            family,
        )
    if not isinstance(result, Extraction):
        return Extraction("unsupported",
                          "the legacy Office reader returned no extraction", family)
    if result.status not in STATUSES:
        return Extraction(
            "corrupted",
            f"the legacy Office reader returned the unknown status {result.status!r}",
            family,
        )

    # The injected reader does not know this call's limits, so they apply here.
    collector = _Collector(limits)
    for unit in result.units or []:
        if not collector.add(str(unit.location), str(unit.text)):
            break
    notes = list(result.notes or [])
    if collector.truncated:
        notes.append(collector.limit_note)
    return Extraction(result.status, result.reason, family, collector.units,
                      bool(result.truncated) or collector.truncated, notes)


_READERS: dict[str, Callable[[Path, int, _Limits], Extraction]] = {
    "xml": _read_xml,
    "sheet": _read_sheet,
    "legacy_sheet": _read_legacy_sheet,
    "delimited": _read_delimited,
    "text": _read_text,
    "html": _read_html,
    "word": _read_word,
    "odt": _read_odt,
    "rtf": _read_rtf,
    "presentation": _read_presentation,
    "structured": _read_structured,
}
