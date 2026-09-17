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

The size limit works in two ways. A reader that loads a plain file whole
refuses a file above max_file_bytes. A reader for a zip package (.xlsx,
.docx, .pptx, .odt) reads only the XML parts that hold text, never media,
and all of those reads go through _Package, one bounded member reader. The
declared sizes of the parts it reads count toward max_file_bytes, so a
large package full of photographs still reads, and a package whose text
parts expand above the limit is unsupported.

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
# Encoding detection on a text file larger than this runs on a sample of
# this size. The whole file is then decoded with the detected encoding.
DETECTION_SAMPLE_BYTES = 1_000_000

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
) -> Extraction:
    """Read the text of one file into located units.

    The order of checks is the same as readability.rate. A path that is not
    a readable regular file is unsupported first. A zero-byte file is empty
    next. An extension without a reader is unsupported next. Then the family
    reader runs. Any exception from a family reader becomes a corrupted
    result, because a reader that fails on a file has found a file it cannot
    parse. Only path.stat() raises, when the file vanished, and a bad
    keyword value raises ValueError before the file is touched.
    """
    _check_count("max_file_bytes", max_file_bytes)
    _check_count("max_units", max_units)
    _check_count("max_chars", max_chars)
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

    limits = _Limits(max_file_bytes, max_units, max_chars)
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
) -> Extraction:
    """Turn a finished collector into an Extraction.

    Failed parts with nothing read give corrupted. Failed parts next to
    parts that parsed give partial, and the units that did come out stay in
    the result. A reader that stopped early on a valid file, listed in
    incomplete, gives partial. A clean parse without text gives empty,
    unless a scan limit skipped content, which gives partial.
    """
    for unit in collector.units:
        if not isinstance(unit.location, str):
            unit.location = str(unit.location)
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


def _decode_bytes(raw: bytes) -> tuple[str | None, str]:
    """(text, encoding), or (None, "") when no plausible decode exists.

    A file up to DETECTION_SAMPLE_BYTES goes through readability.decode_text
    unchanged, so it reads the same way as in the rest of the doc check. A
    larger file runs the same detection on a sample of that size, because
    the detectors take minutes on 50 MB. The whole file is then decoded with
    the detected encoding. When the bytes after the sample do not fit, the
    detection runs once more on a sample that starts at the first byte that
    failed. The code pages that decode_text tries last come after that.
    """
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
            text = raw.decode(encoding)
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
            chunk = stream.read(1 << 16)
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
                        elements[-1].remove(element)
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


def _first_undecodable_offset(path: Path, encoding: str) -> int | None:
    """The offset of the first byte that does not decode, or None."""
    decoder = codecs.getincrementaldecoder(encoding)("strict")
    offset = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1 << 20)
            try:
                decoder.decode(chunk, not chunk)
            except UnicodeDecodeError as exc:
                return max(0, offset + exc.start)
            if not chunk:
                return None
            offset += len(chunk)


def _xml_retry_encoding(path: Path) -> str | None:
    """The encoding for the one retry of an XML file that did not parse.

    A retry happens only when the bytes do not decode in the encoding the
    file declares. The detection then runs on a bounded sample: the first
    DETECTION_SAMPLE_BYTES, or a sample of that size at the first bad byte
    when the start of the file decodes cleanly.
    """
    with path.open("rb") as handle:
        head = handle.read(DETECTION_SAMPLE_BYTES)
    declared = _declared_xml_encoding(head)
    if declared is None:
        return None
    try:
        bad_at = _first_undecodable_offset(path, declared)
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
    """A zip member stream that never returns more than the declared size."""

    def __init__(self, inner, declared: int):
        self.inner = inner
        self.remaining = declared

    def read(self, size: int = -1) -> bytes:
        if self.remaining <= 0:
            return b""
        if size is None or size < 0 or size > self.remaining:
            size = self.remaining
        data = self.inner.read(size)
        self.remaining -= len(data)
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
    A member counts once, however often it is opened.
    """

    def __init__(self, archive: zipfile.ZipFile, limit: int):
        self.archive = archive
        self.limit = limit
        self.infos = {info.filename: info for info in archive.infolist()}
        self._folded: dict[str, str] = {}
        for name in self.infos:
            self._folded.setdefault(name.lower(), name)
        self.charged: dict[str, int] = {}

    @property
    def used(self) -> int:
        return sum(self.charged.values())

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
        return _MemberStream(self.archive.open(info), info.file_size)

    def read(self, name: str) -> bytes:
        with self.open(name) as stream:
            return stream.read()


def _open_package(path: Path, family: str, what: str, limits: _Limits):
    """(archive, package, None), or (None, None, a verdict).

    The verdicts come from the zip directory alone, and no member is read:
    a file that is not a zip is corrupted, a member with the encryption flag
    is encrypted, and a directory whose sizes cannot be true is corrupted.
    """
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
    return archive, _Package(archive, limits.max_file_bytes), None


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
    """
    name = package.find(_rels_name(part) if part else "_rels/.rels")
    if name is None:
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
        return []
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
    paths grows with depth, and not with depth squared.
    """

    __slots__ = ("parent", "segment", "ordinal", "group")

    def __init__(self, parent, segment: str, ordinal: int = 0, group=None):
        self.parent = parent
        self.segment = segment
        self.ordinal = ordinal
        self.group = group

    def __str__(self) -> str:
        steps = []
        node = self
        while node is not None:
            if node.group is not None and node.group[0] > 1:
                steps.append(f"/{node.segment}[{node.ordinal}]")
            else:
                steps.append("/" + node.segment)
            node = node.parent
        return "".join(reversed(steps))


class _AttributePath:
    __slots__ = ("node", "name")

    def __init__(self, node: _PathNode, name: str):
        self.node = node
        self.name = name

    def __str__(self) -> str:
        return f"{self.node}/@{self.name}"


def _read_xml(path: Path, size: int, limits: _Limits) -> Extraction:
    family = "xml"
    refused = _too_large(family, size, limits)
    if refused:
        return refused

    collector = _Collector(limits)
    try:
        incomplete = _xml_pass(lambda: path.open("rb"), collector)
        return _result(family, collector, [], 1, [], incomplete)
    except _EntityDeclared:
        return Extraction("corrupted", ENTITY_REASON, family)
    except Exception as exc:  # noqa: BLE001 - expat's codec hook raises other types
        first = exc

    # The bytes may not match their declared encoding, for example a file
    # that says UTF-8 and was saved in Windows-1252. The reader tries once
    # more with the encoding the doc check's decoder detects. The first
    # error is the one reported, because it describes the file as it is.
    encoding = _xml_retry_encoding(path)
    if encoding is not None:
        collector = _Collector(limits)
        try:
            incomplete = _xml_pass(
                lambda: _TranscodedStream(path.open("rb"), encoding), collector)
        except _EntityDeclared:
            return Extraction("corrupted", ENTITY_REASON, family)
        except Exception:  # noqa: BLE001 - the first error is reported
            pass
        else:
            note = ("the XML bytes did not match their declared encoding; "
                    f"the doc check's decoder read them as {encoding}")
            return _result(family, collector, [], 1, [note], incomplete)
    return Extraction(
        "corrupted", f"the XML does not parse: {_short(str(first), 200)}", family
    )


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
    """
    stack: list[list] = []
    for event, element in events:
        if event == "start":
            tag = _local(element.tag)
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
                    key = (tag, identity)
                    key_group = parent[3].get(key)
                    if key_group is None:
                        key_group = parent[3][key] = [0]
                    key_group[0] += 1
                    segment = f"{tag}[@{identity[0]}={_quote(identity[1])}]"
                    node = _PathNode(parent[1], segment, key_group[0], key_group)
            else:
                node = _PathNode(None, tag)
            stack.append([element, node, None, None, None])
            if attributes:
                for key, value in attributes.items():
                    if key in _ALWAYS_ATTRIBUTES or tag in _ALL_ATTRIBUTE_ELEMENTS:
                        value = value.strip()
                        if value and not collector.add(_AttributePath(node, key), value):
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
        return not_a_workbook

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
            notes.append(f"the styles part {styles_part} does not parse, so "
                         "dates show as serial numbers")

    from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH

    context = _SheetContext(strings, date_styles, delta_styles,
                            MAC_EPOCH if date1904 else WINDOWS_EPOCH)
    collector = _Collector(limits)
    failures: list[str] = []
    sheets_ok = 0
    for title, target in worksheets:
        if collector.full or context.stopped:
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
            collector.rollback(mark)
            failures.append(
                f"sheet {_quote(title)} does not read: {_short(str(exc), 200)}"
            )
    return _result(family, collector, failures, sheets_ok, notes,
                   context.incomplete)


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

    text, encoding = _decode_bytes(path.read_bytes())
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return Extraction("empty", NO_TEXT_REASON, family)

    if path.suffix.lower() == ".tsv":
        delimiter = "\t"
    else:
        delimiter = _sniff_delimiter(text)
    header = _header_row(text, delimiter)

    collector = _Collector(limits)
    failures: list[str] = []
    rows_ok = 0
    lines = itertools.chain(io.StringIO(text, newline=""), [_END_OF_FILE])
    reader = csv.reader(lines, delimiter=delimiter)
    try:
        for row_number, row in enumerate(reader, start=1):
            if row == [_END_OF_FILE]:
                break
            unterminated = bool(row) and row[-1].endswith(_END_OF_FILE)
            if unterminated:
                row[-1] = row[-1][:-len(_END_OF_FILE)]
            for column, cell in enumerate(row, start=1):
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
    return _result(family, collector, failures, rows_ok, _decode_note(encoding))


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

    text, encoding = _decode_bytes(path.read_bytes())
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return Extraction("empty", NO_TEXT_REASON, family)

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
    return _result(family, collector, [], 1, _decode_note(encoding))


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

    def flush(self) -> str:
        text = " ".join("".join(self.buffer).split())
        self.buffer = []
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

    text, encoding = _decode_bytes(path.read_bytes())
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return Extraction("empty", NO_TEXT_REASON, family)

    collector = _Collector(limits)
    parser = _HtmlBlocks(collector)
    failures: list[str] = []
    try:
        for start in range(0, len(text), 65536):
            parser.feed(text[start:start + 65536])
            if parser.stopped:
                break
        if not parser.stopped:
            parser.close()
            parser.flush()
    except Exception as exc:  # noqa: BLE001
        failures.append(f"the HTML stops parsing: {_short(str(exc), 200)}")
    return _result(family, collector, failures, 0 if failures else 1,
                   _decode_note(encoding))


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
        return Extraction(
            "corrupted",
            f"the Word document does not open: {main} does not parse: "
            f"{_short(str(exc), 200)}",
            family,
        )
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
        if collector.full:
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
            collector.rollback(mark)
            failures.append(f"{what} ({name}) does not parse: {_short(str(exc), 200)}")

    notes = [] if collector.found_text else _media_note(package.infos, "word/media/")
    return _result(family, collector, failures, 1, notes, incomplete)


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
            _walk_odt_events(events, collector)
    except _OverBudget:
        raise
    except _TooDeep:
        incomplete.append(_depth_note("content.xml"))
    except _EntityDeclared:
        return Extraction("corrupted", f"content.xml {ENTITY_REASON}", family)
    except Exception as exc:  # noqa: BLE001
        return Extraction(
            "corrupted",
            f"content.xml does not parse: {_short(str(exc), 200)}",
            family,
        )
    return _result(family, collector, [], 1, [], incomplete)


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
    """A paragraph or a comment that collects text pieces."""

    __slots__ = ("label", "comment", "anchor", "parts", "pending", "paragraphs")

    def __init__(self, label: str, comment: bool, anchor):
        self.label = label
        self.comment = comment
        self.anchor = anchor
        self.parts: list[str] = []
        self.pending: list[tuple[str, str]] = []
        self.paragraphs = 0


def _walk_odt_events(events, collector: _Collector) -> None:
    """Emit one unit per text:p and text:h, and one per comment.

    Paragraphs are numbered in start tag order. A paragraph inside another
    paragraph, such as one in a footnote body or a frame, is its own unit,
    and it comes after the paragraph that holds it. A comment
    (office:annotation) is one unit located "comment in paragraph N". Its
    author and date are left out, and its paragraphs do not get numbers.

    Each frame is [element, owner, last child, keeps text].
    """
    frames: list[list] = []
    number = 0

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
                    owner.parts.append(piece)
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
                        owner.parts.append("\n")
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
                    owner.parts.append(" " * max(1, min(count, 1000)))
                elif tag == _ODF_TAB:
                    owner.parts.append("\t")
                elif tag == _ODF_LINE_BREAK:
                    owner.parts.append("\n")
            frames.append([element, owner, None, keeps])
            continue

        frame = frames.pop()
        owner = frame[1]
        piece = element.text if frame[2] is None else frame[2].tail
        if piece and owner is not None and frame[3] and tag not in (
                _ODF_SPACE, _ODF_TAB, _ODF_LINE_BREAK):
            owner.parts.append(piece)
        parent = frames[-1] if frames else None
        if parent is not None:
            parent[2] = element
        if owner is None or (parent is not None and parent[1] is owner):
            continue
        units = [(owner.label, "".join(owner.parts).strip())] + owner.pending
        destination = owner.anchor if owner.comment else enclosing_paragraph()
        if destination is not None:
            destination.pending.extend(units)
            continue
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

    data = path.read_bytes()
    stripped = data.lstrip(b" \t\r\n")
    if stripped.startswith(b"\xef\xbb\xbf"):
        stripped = stripped[3:]
    if not stripped.startswith(b"{\\rtf"):
        return Extraction(
            "corrupted",
            "the file does not start with {\\rtf, so it is not a valid RTF file",
            family,
        )

    collector = _Collector(limits)
    open_groups = _rtf_paragraphs(stripped, collector)
    failures = []
    if open_groups:
        failures.append(
            f"the file ends inside {open_groups} open groups, so it looks cut short"
        )
    return _result(family, collector, failures, 0)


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
                stack.append((skip, uc))
                if len(stack) > _RTF_MAX_DEPTH:
                    skip = True
                group_start = True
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
    return len(stack)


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
    left in the package, so the reader skips it with a note. Notes come
    through each slide's relationships, and a notes target outside
    ppt/notesSlides/ is skipped with a note.
    """
    main = _main_part(package, "ppt/presentation.xml")
    if main is None:
        return Extraction(
            "corrupted",
            "a zip archive that is not a presentation: it has no "
            "ppt/presentation.xml",
            family,
        )
    relationships = {rid: (rtype, target, raw)
                     for rid, rtype, target, raw in _relationships(package, main)}
    try:
        slide_ids = _presentation_slide_ids(package, main)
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
        return Extraction(
            "corrupted",
            f"the presentation does not open: {main} does not parse: "
            f"{_short(str(exc), 200)}",
            family,
        )

    notes: list[str] = []
    slides: list[tuple[int, str]] = []
    listed: set[str] = set()
    for number, rid in enumerate(slide_ids, start=1):
        rtype, target, raw = relationships.get(rid, ("", None, ""))
        name = package.find(target) if rtype.endswith("/slide") else None
        if name is None or not name.lower().endswith(".xml"):
            notes.append(f"slide {number} points to {target or raw or rid!s}, "
                         "which is not a slide part in the package; the reader "
                         "skipped it")
            continue
        listed.add(name)
        slides.append((number, name))
    unlisted = sorted((name for name in package.infos
                       if _SLIDE_PART.match(name) and name not in listed),
                      key=_natural_key)
    if unlisted:
        shown = ", ".join(unlisted[:5]) + (", ..." if len(unlisted) > 5 else "")
        notes.append(f"the package holds {len(unlisted)} slide parts that {main} "
                     f"does not list ({shown}); the reader skipped them")

    plan: list[tuple[int, str, str | None]] = []
    for number, name in slides:
        notes_name = None
        for _, rtype, target, raw in _relationships(package, name):
            if not rtype.endswith("/notesSlide"):
                continue
            inside = (target is not None and target.startswith(_NOTES_FOLDER)
                      and "/" not in target[len(_NOTES_FOLDER):])
            if not inside:
                notes.append(f"slide {number} notes point to {target or raw}, "
                             f"outside {_NOTES_FOLDER}; the reader skipped them")
            else:
                notes_name = package.find(target)
            break
        plan.append((number, name, notes_name))
    package.require([part for _, name, notes_name in plan
                     for part in (name, notes_name) if part])

    collector = _Collector(limits)
    failures: list[str] = []
    incomplete: list[str] = []
    parts_ok = 0
    for number, name, notes_name in plan:
        if collector.full:
            break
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
    return _result(family, collector, failures, parts_ok, notes + extra, incomplete)


def _presentation_slide_ids(package: _Package, part: str) -> list[str]:
    ids: list[str] = []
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
        collector.rollback(mark)
        failures.append(f"{what} {verb}: {_short(str(exc), 200)}")
        return False
    return True


def _emit_drawing_paragraphs(package: _Package, part: str, location: str,
                             skip_types, collector: _Collector) -> None:
    """One unit per DrawingML paragraph (a:p), in document order.

    A shape whose placeholder type is in skip_types is left out. In
    mc:AlternateContent, only the first mc:Choice is read.
    """
    frames: list[tuple[str | None, list | None]] = []
    shapes: list[list] = []
    paragraph: list[str] | None = None
    skip = 0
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
                        # A placeholder without a type attribute is an object
                        # placeholder.
                        shapes[-1][0] = element.get("type", "obj")
                elif local == "p" and "drawingml" in namespace:
                    if shapes and shapes[-1][0] in skip_types:
                        skip = 1
                        continue
                    if paragraph is None:
                        paragraph = []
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
                text = "".join(paragraph).strip()
                paragraph = None
                if not collector.add(location, text):
                    return
            elif paragraph is not None:
                namespace, local = _split_tag(element.tag)
                if "drawingml" in namespace:
                    if local == "t":
                        paragraph.append(element.text or "")
                    elif local == "br":
                        paragraph.append("\n")


# ---------------------------------------------------------------------------
# structured (.json .yaml .yml)
# ---------------------------------------------------------------------------


_PLAIN_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _read_structured(path: Path, size: int, limits: _Limits) -> Extraction:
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

    text, encoding = _decode_bytes(path.read_bytes())
    if text is None:
        return Extraction(
            "corrupted",
            "the bytes do not decode as text in any encoding the doc check knows",
            family,
        )
    if not text.strip():
        return Extraction("empty", NO_TEXT_REASON, family)

    kind = "YAML" if is_yaml else "JSON"
    collector = _Collector(limits)
    try:
        if is_yaml:
            documents = list(yaml.safe_load_all(text))
        else:
            documents = [json.loads(text)]
    except RecursionError:
        # The parser recurses once per level, so a valid file that nests a
        # few hundred levels deep fails there. A walk over the parser's
        # events or tokens has no recursion, and it stops at
        # MAX_STRUCTURED_DEPTH.
        collector = _Collector(limits)
        try:
            if is_yaml:
                incomplete = _walk_yaml_events(text, collector, yaml)
            else:
                incomplete = _walk_json_tokens(text, collector)
        except Exception as exc:  # noqa: BLE001
            return Extraction(
                "corrupted", f"the {kind} does not parse: {_short(str(exc), 200)}",
                family,
            )
        return _result(family, collector, [], 1, _decode_note(encoding), incomplete)
    except Exception as exc:  # noqa: BLE001
        return Extraction(
            "corrupted", f"the {kind} does not parse: {_short(str(exc), 200)}",
            family,
        )

    _walk_structured(documents, collector)
    return _result(family, collector, [], 1, _decode_note(encoding))


def _walk_structured(documents: list, collector: _Collector) -> None:
    """Emit every string and number with a JSONPath location.

    List indices are 0-based, as JSONPath writes them. YAML aliases can make
    one list or mapping appear in many places, or inside itself. The walk
    reads each container once, which stops alias bombs and cycles.
    """
    several = len(documents) > 1
    seen: set[int] = set()
    for number, document in enumerate(documents, start=1):
        prefix = f"document {number}, " if several else ""
        stack: list[tuple[object, str]] = [(document, "$")]
        while stack:
            if collector.full:
                return
            value, path = stack.pop()
            if isinstance(value, dict):
                if id(value) in seen:
                    continue
                seen.add(id(value))
                for key, child in reversed(list(value.items())):
                    stack.append((child, path + _key_segment(key)))
            elif isinstance(value, (list, tuple)):
                if id(value) in seen:
                    continue
                seen.add(id(value))
                for index in range(len(value) - 1, -1, -1):
                    stack.append((value[index], f"{path}[{index}]"))
            else:
                _emit_scalar(collector, prefix + path, value)


def _emit_scalar(collector: _Collector, location: str, value) -> bool:
    if isinstance(value, bool) or value is None:
        return not collector.full
    if isinstance(value, (str, int, float)):
        return collector.add(location, str(value).strip())
    if isinstance(value, (_dt.datetime, _dt.date)):
        return collector.add(location, value.isoformat())
    return not collector.full


def _key_segment(key) -> str:
    if isinstance(key, str) and _PLAIN_KEY.fullmatch(key):
        return f".{key}"
    text = str(key).replace("\\", "\\\\").replace("'", "\\'")
    return f"['{text}']"


def _structured_depth_note(kind: str) -> str:
    return (f"the {kind} nests deeper than {MAX_STRUCTURED_DEPTH} levels, so "
            "the reader stopped at that depth and did not read the rest")


def _walk_yaml_events(text: str, collector: _Collector, yaml) -> list[str]:
    """Emit YAML scalars from the parser's events, without recursion.

    PyYAML's safe loader resolves and builds each scalar on its own, so a
    scalar reads as in safe_load. An alias to a scalar repeats the scalar,
    and an alias to a container is skipped, as the container walk does. A
    mapping key that is itself a container gets the key "?".
    """
    loader = yaml.SafeLoader("")
    anchors: dict[str, object] = {}
    container = object()
    documents = 0
    prefix = ""
    # A frame is [kind, path, state]. For "seq", state is the next index.
    # For "map", state is None while a key comes next, and a one-item list
    # with the key while its value comes next. A "key" frame is a container
    # used as a mapping key, and nothing inside it is emitted.
    frames: list[list] = []

    def slot() -> str | None:
        """The path of the next node: None for a key, "" inside a key."""
        if not frames:
            return prefix + "$"
        frame = frames[-1]
        if frame[0] == "seq":
            frame[2] += 1
            return f"{frame[1]}[{frame[2] - 1}]"
        if frame[0] == "map":
            if frame[2] is None:
                return None
            key = frame[2][0]
            frame[2] = None
            return frame[1] + _key_segment(key)
        return ""

    def scalar_value(event):
        tag = event.tag
        if tag is None or tag == "!":
            tag = loader.resolve(yaml.ScalarNode, event.value, event.implicit)
        node = yaml.ScalarNode(tag, event.value, event.start_mark, event.end_mark,
                               style=event.style)
        value = loader.construct_object(node)
        loader.constructed_objects.clear()
        return value

    for event in yaml.parse(text, Loader=yaml.SafeLoader):
        if isinstance(event, yaml.DocumentStartEvent):
            documents += 1
            if documents == 2:
                for unit in collector.units:
                    unit.location = f"document 1, {unit.location}"
            prefix = f"document {documents}, " if documents > 1 else ""
        elif isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
            if len(frames) >= MAX_STRUCTURED_DEPTH:
                return [_structured_depth_note("YAML")]
            if event.anchor:
                anchors[event.anchor] = container
            path = slot()
            if path is None:
                frames[-1][2] = ["?"]
                frames.append(["key", "", None])
            elif not path:
                frames.append(["key", "", None])
            elif isinstance(event, yaml.MappingStartEvent):
                frames.append(["map", path, None])
            else:
                frames.append(["seq", path, 0])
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
    return []


_JSON_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?")
_JSON_WORDS = (("true", True), ("false", False), ("null", None),
               ("NaN", float("nan")), ("Infinity", float("inf")),
               ("-Infinity", float("-inf")))
_JSON_SPACE = re.compile(r"[ \t\n\r]*")


def _walk_json_tokens(text: str, collector: _Collector) -> list[str]:
    """Emit JSON scalars from a token scan, without recursion.

    Strings decode with json's own scanstring, and numbers with json.loads,
    so values read as in json.loads. The scan raises ValueError at the first
    token that breaks the JSON grammar.
    """
    from json.decoder import scanstring

    frames: list[list] = []   # [kind, path, next index, key]
    position = _JSON_SPACE.match(text, 0).end()
    expect = "value"

    def next_path() -> str:
        if not frames:
            return "$"
        frame = frames[-1]
        if frame[0] == "[":
            path = f"{frame[1]}[{frame[2]}]"
            frame[2] += 1
            return path
        return frame[1] + _key_segment(frame[3])

    def after_value() -> str:
        return "comma" if frames else "done"

    while True:
        if expect == "done":
            if position != len(text):
                raise ValueError(f"extra data at character {position}")
            return []
        if position >= len(text):
            raise ValueError("the JSON ends before its last value")
        character = text[position]
        if expect in ("value", "value_or_end"):
            if expect == "value_or_end" and character == "]":
                frames.pop()
                position += 1
                expect = after_value()
            elif character in "[{":
                if len(frames) >= MAX_STRUCTURED_DEPTH:
                    return [_structured_depth_note("JSON")]
                frames.append([character, next_path(), 0, None])
                position += 1
                expect = "value_or_end" if character == "[" else "key_or_end"
            elif character == '"':
                path = next_path()
                value, position = scanstring(text, position + 1)
                if not _emit_scalar(collector, path, value):
                    return []
                expect = after_value()
            else:
                path = next_path()
                match = _JSON_NUMBER.match(text, position)
                if match and not text.startswith("-Infinity", position):
                    value = json.loads(match.group(0))
                    position = match.end()
                else:
                    for word, value in _JSON_WORDS:
                        if text.startswith(word, position):
                            position += len(word)
                            break
                    else:
                        raise ValueError(f"unexpected character at {position}")
                if not _emit_scalar(collector, path, value):
                    return []
                expect = after_value()
        elif expect in ("key", "key_or_end"):
            if expect == "key_or_end" and character == "}":
                frames.pop()
                position += 1
                expect = after_value()
            elif character == '"':
                frames[-1][3], position = scanstring(text, position + 1)
                position = _JSON_SPACE.match(text, position).end()
                if text[position:position + 1] != ":":
                    raise ValueError(f"expected ':' at character {position}")
                position += 1
                expect = "value"
            else:
                raise ValueError(f"expected a key at character {position}")
        elif expect == "comma":
            closer = "]" if frames[-1][0] == "[" else "}"
            if character == ",":
                position += 1
                expect = "value" if closer == "]" else "key"
            elif character == closer:
                frames.pop()
                position += 1
                expect = after_value()
            else:
                raise ValueError(f"expected ',' or {closer!r} at character {position}")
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
