"""Validate and publish same-format repairs without interpreting survey values.

The caller supplies the reader settings and asks the person for one confirmation
before publishing. Conversion to Stata is a separate step. Diagnostics contain
structure only; neither diagnostics nor exceptions expose cell values.
"""
from __future__ import annotations

import codecs
import csv
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import io
import os
from pathlib import Path
import stat
import tempfile
import time
from typing import Iterator

TEXT_EXTENSIONS = frozenset({".csv", ".tsv", ".tab", ".txt"})
DELIMITED_EXTENSIONS = TEXT_EXTENSIONS
MAX_SECONDS = 120.0
PROBE_BYTES = 64 * 1024
PROBE_RECORDS = 50
_CHUNK_BYTES = 1024 * 1024


class DataRepairError(ValueError):
    """A repair could not be established without risking a change to values."""


class _Deadline:
    def __init__(self) -> None:
        self.end = time.monotonic() + MAX_SECONDS

    def check(self) -> None:
        if time.monotonic() > self.end:
            raise DataRepairError("The file repair exceeded its 120-second time limit.")


def _regular(path: Path) -> os.stat_result:
    try:
        result = path.lstat()
    except OSError as exc:
        raise DataRepairError("The source file cannot be accessed.") from exc
    if not stat.S_ISREG(result.st_mode):
        raise DataRepairError("The source must be a regular file, not a link or a special file.")
    return result


@contextmanager
def _open_binary(path: Path) -> Iterator[io.BufferedReader]:
    before = _regular(path)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise DataRepairError("The source file could not be opened safely.") from exc
    with os.fdopen(fd, "rb") as handle:
        opened = os.fstat(handle.fileno())
        if not stat.S_ISREG(opened.st_mode) or (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise DataRepairError("The source file changed while it was opened.")
        yield handle


class _TimedReader(io.RawIOBase):
    """Check the deadline between buffered reads, including inside long records."""
    def __init__(self, handle: io.BufferedReader, deadline: _Deadline):
        super().__init__()
        self.handle, self.deadline = handle, deadline

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: bytearray) -> int:
        self.deadline.check()
        size = self.handle.readinto(buffer)
        self.deadline.check()
        return size


@contextmanager
def _open_text(path: Path, encoding: str, deadline: _Deadline) -> Iterator[io.TextIOWrapper]:
    with _open_binary(path) as handle:
        with io.TextIOWrapper(io.BufferedReader(_TimedReader(handle, deadline)),
                              encoding=encoding, errors="strict", newline="") as text:
            yield text


def _hash_file(path: Path, deadline: _Deadline) -> str:
    digest = hashlib.sha256()
    with _open_binary(path) as handle:
        while True:
            deadline.check()
            chunk = handle.read(_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    deadline.check()
    return digest.hexdigest()


def _normal_options(options: dict) -> dict:
    if not isinstance(options, dict):
        raise DataRepairError("Reader settings must be an object.")
    if set(options) - {"encoding", "delimiter", "quotechar", "escapechar", "doublequote"}:
        raise DataRepairError("Only encoding, delimiter and quoting settings can be changed.")
    encoding = options.get("encoding")
    if not isinstance(encoding, str) or not encoding or len(encoding) > 80:
        raise DataRepairError("Specify the source text encoding.")
    try:
        encoding = codecs.lookup(encoding).name
    except LookupError as exc:
        raise DataRepairError("The requested text encoding is not available.") from exc
    # Python also exposes binary transforms through codecs.lookup; these are not encodings.
    try:
        b"".decode(encoding)
    except (LookupError, TypeError) as exc:
        raise DataRepairError("The requested codec is not a text encoding.") from exc
    delimiter = options.get("delimiter")
    quotechar = options.get("quotechar", '"')
    escapechar = options.get("escapechar")
    doublequote = options.get("doublequote", True)
    for value, label in ((delimiter, "delimiter"), (quotechar, "quote character")):
        if not isinstance(value, str) or len(value) != 1 or value in "\r\n\x00":
            raise DataRepairError(f"The {label} must be one non-newline character.")
    if delimiter == quotechar:
        raise DataRepairError("Delimiter and quote character must differ.")
    if escapechar is not None and (not isinstance(escapechar, str) or len(escapechar) != 1
                                   or escapechar in "\r\n\x00" or escapechar in (delimiter, quotechar)):
        raise DataRepairError("The escape character must differ from the delimiter and quote character.")
    if not isinstance(doublequote, bool):
        raise DataRepairError("doublequote must be true or false.")
    return {"encoding": encoding, "delimiter": delimiter, "quotechar": quotechar,
            "escapechar": escapechar, "doublequote": doublequote}


def _reader_options(options: dict) -> dict:
    return {name: options[name] for name in ("delimiter", "quotechar", "escapechar", "doublequote")}


def _format(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in DELIMITED_EXTENSIONS:
        raise DataRepairError("Same-format repair currently supports delimited CSV, TSV, TAB and TXT files. This format needs a different reader.")
    return suffix


def _bom(raw: bytes) -> tuple[str | None, str | None]:
    for mark, name, encoding in ((codecs.BOM_UTF32_LE, "UTF-32 LE", "utf-32"),
                                (codecs.BOM_UTF32_BE, "UTF-32 BE", "utf-32"),
                                (codecs.BOM_UTF16_LE, "UTF-16 LE", "utf-16"),
                                (codecs.BOM_UTF16_BE, "UTF-16 BE", "utf-16"),
                                (codecs.BOM_UTF8, "UTF-8", "utf-8-sig")):
        if raw.startswith(mark):
            return name, encoding
    return None, None


def probe_file(path: Path) -> dict:
    """Return bounded structural evidence, never header names or cell values."""
    path = Path(path)
    info = _regular(path)
    if path.suffix.lower() not in DELIMITED_EXTENSIONS:
        return {"status": "unsupported", "supported": False, "format": path.suffix.lower(),
                "bytes": info.st_size, "needs_repair": False,
                "reason": "This format needs a different reader; delimited-text repair cannot interpret it."}
    deadline = _Deadline()
    with _open_binary(path) as handle:
        raw = handle.read(PROBE_BYTES + 1)
    truncated = len(raw) > PROBE_BYTES
    raw = raw[:PROBE_BYTES]
    bom, bom_encoding = _bom(raw)
    encodings = [bom_encoding] if bom_encoding else ["utf-8", "cp1252", "latin-1"]
    candidates = []
    usable_encodings = []
    for encoding in encodings:
        deadline.check()
        try:
            text = codecs.getincrementaldecoder(encoding)(errors="strict").decode(raw, final=not truncated)
        except UnicodeError:
            continue
        if "\x00" in text:
            continue
        usable_encodings.append(encoding)
        physical_lines = sum(1 for _ in io.StringIO(text, newline=""))
        for delimiter in (",", "\t", ";", "|"):
            widths = Counter()
            parser_error = None
            invalid_header = False
            reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
            try:
                for row in reader:
                    deadline.check()
                    if truncated and reader.line_num == physical_lines and not text.endswith(("\n", "\r")):
                        # A byte-limited sample may end halfway through an otherwise valid row.
                        break
                    if not widths:
                        invalid_header = (not row or any(not name.strip() for name in row)
                                          or len(set(row)) != len(row))
                    widths[len(row)] += 1
                    if sum(widths.values()) >= PROBE_RECORDS:
                        break
            except csv.Error:
                parser_error = ("sample_incomplete_or_invalid"
                                if truncated and reader.line_num >= physical_lines
                                else "invalid_quoting_or_record")
            candidates.append({"encoding": encoding, "delimiter": delimiter,
                               "sampled_records": sum(widths.values()),
                               "columns": next(iter(widths)) if len(widths) == 1 else None,
                               "record_widths": {str(width): count for width, count in sorted(widths.items())},
                               "consistent": len(widths) == 1 and bool(widths) and not parser_error and not invalid_header,
                               "invalid_header": invalid_header,
                               "parser_error": parser_error})
        # A successful UTF-8 decode is unambiguous relative to the legacy guesses.
        if encoding == "utf-8":
            break
    expected_delimiters = {"\t"} if path.suffix.lower() in {".tab", ".tsv"} else {","}
    if path.suffix.lower() == ".txt":
        expected_delimiters.add("\t")
    expected = [candidate for candidate in candidates
                if candidate["delimiter"] in expected_delimiters]
    normal = any(candidate["consistent"] and candidate["columns"] and candidate["columns"] > 1
                 for candidate in expected)
    if bom_encoding in {"utf-16", "utf-32"}:
        needs_repair, reason = True, "The normal reader does not support this file's Unicode encoding."
    elif not usable_encodings:
        needs_repair, reason = True, "The sample could not be decoded as supported delimited text."
    elif not bom_encoding and "utf-8" not in usable_encodings and any(0x80 <= byte <= 0x9f for byte in raw):
        needs_repair, reason = True, "The legacy text encoding is ambiguous; the normal reader may decode punctuation incorrectly."
    elif normal:
        needs_repair, reason = False, "The sample is readable with the normal delimiter and encoding."
    elif truncated and any(candidate["parser_error"] == "sample_incomplete_or_invalid" for candidate in expected):
        needs_repair, reason = False, "The bounded sample ends inside a record; a complete read is needed."
    else:
        needs_repair, reason = True, "The normal reader found one column, irregular records, or invalid quoting; investigate the reader settings."
    return {"status": "ok", "supported": True, "format": path.suffix.lower(),
            "needs_repair": needs_repair, "reason": reason,
            "bytes": info.st_size, "sample_bytes": len(raw), "sample_truncated": truncated,
            "bom": bom, "encoding_candidates": usable_encodings, "candidates": candidates,
            "note": "These are sample diagnostics, not proof of a reader. Test the full file before asking to save it."}


def _digest_row(digest, row: list[str]) -> None:
    digest.update(len(row).to_bytes(8, "big"))
    for cell in row:
        encoded = cell.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)


def _walk(path: Path, options: dict, deadline: _Deadline, writer=None) -> tuple[str, int, int]:
    digest = hashlib.sha256()
    count, width = 0, None
    try:
        with _open_text(path, options["encoding"], deadline) as handle:
            reader = csv.reader(handle, strict=True, **_reader_options(options))
            for record, row in enumerate(reader, 1):
                deadline.check()
                if width is None:
                    width = len(row)
                    if not width or any(not name.strip() for name in row):
                        raise DataRepairError("The first record contains an empty column name; a header cannot be guessed.")
                    if width < 2:
                        raise DataRepairError("The proposed reader produces only one column. The normal data reader cannot accept this as a repaired dataset.")
                    if row[0].startswith("\ufeff"):
                        raise DataRepairError("The encoding leaves a byte-order mark in the header. Choose the BOM-aware encoding.")
                    if len(set(row)) != width:
                        raise DataRepairError("The first record contains duplicate column names; a header cannot be guessed.")
                elif len(row) != width:
                    raise DataRepairError(f"Logical record {record} has a different number of fields. No records were skipped.")
                if any("\x00" in cell for cell in row):
                    raise DataRepairError("The decoded file contains NUL characters. The reader settings are not usable.")
                _digest_row(digest, row)
                if writer is not None:
                    writer.writerow(row)
                count += 1
    except UnicodeError as exc:
        raise DataRepairError("The chosen encoding cannot decode the whole file without changing bytes.") from exc
    except csv.Error as exc:
        raise DataRepairError("The whole file could not be parsed with these quoting settings; it may be truncated or malformed.") from exc
    except OSError as exc:
        raise DataRepairError("The file could not be read or the temporary repair could not be written.") from exc
    if width is None or count < 2:
        raise DataRepairError("The file has no data records after its header.")
    return digest.hexdigest(), count - 1, width


@dataclass
class PreparedRepair:
    source_path: Path
    staged_path: Path
    source_sha256: str
    repaired_sha256: str
    rows: int
    columns: int
    options: dict
    output_delimiter: str
    staging_directory: Path

    @property
    def summary(self) -> dict:
        return {"rows": self.rows, "columns": self.columns,
                "source_encoding": self.options["encoding"], "source_delimiter": self.options["delimiter"],
                "output_encoding": "utf-8", "output_delimiter": self.output_delimiter,
                "all_cells_verified": True, "source_sha256": self.source_sha256,
                "repaired_sha256": self.repaired_sha256}

    def close(self) -> None:
        self.staged_path.unlink(missing_ok=True)
        try:
            self.staging_directory.rmdir()
        except FileNotFoundError:
            pass

    def __enter__(self) -> PreparedRepair:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def prepare_repair(path: Path, options: dict, *, staging_dir: Path | None = None) -> PreparedRepair:
    """Stage a repair and compare every logical cell before any confirmation."""
    path = Path(path).absolute()
    suffix = _format(path)
    options = _normal_options(options)
    deadline = _Deadline()
    source_sha256 = _hash_file(path, deadline)
    output_delimiter = "\t" if suffix in {".tsv", ".tab"} else ","
    output_options = _normal_options({"encoding": "utf-8", "delimiter": output_delimiter})
    try:
        staging_directory = Path(tempfile.mkdtemp(prefix=".gld-repair-", dir=staging_dir))
    except OSError as exc:
        raise DataRepairError("A temporary repair folder could not be created. The source was not changed.") from exc
    staged = staging_directory / path.name
    try:
        with staged.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, delimiter=output_delimiter, lineterminator="\r\n")
            expected, rows, columns = _walk(path, options, deadline, writer)
            handle.flush()
            os.fsync(handle.fileno())
        if suffix == ".txt":
            with _open_text(staged, "utf-8", deadline) as handle:
                first = handle.readline(1024 * 1024 + 1)
            if len(first) > 1024 * 1024:
                raise DataRepairError("The header exceeds the normal reader's limit.")
            choices = [delimiter for delimiter in (",", "\t")
                       if len(next(csv.reader([first], delimiter=delimiter))) > 1]
            if choices != [output_delimiter]:
                raise DataRepairError("The repaired TXT header remains ambiguous to the normal reader. Its column names cannot be changed by repair.")
        actual = _walk(staged, output_options, deadline)
        if actual != (expected, rows, columns):
            raise DataRepairError("The temporary repair did not preserve every field and record.")
        if _hash_file(path, deadline) != source_sha256:
            raise DataRepairError("The source file changed during the repair test. Test it again.")
        repaired_sha256 = _hash_file(staged, deadline)
        if repaired_sha256 == source_sha256:
            raise DataRepairError("These reader settings produce an unchanged file; no repair is needed.")
        return PreparedRepair(path, staged, source_sha256, repaired_sha256, rows, columns,
                              options, output_delimiter, staging_directory)
    except BaseException as exc:
        staged.unlink(missing_ok=True)
        staging_directory.rmdir()
        if isinstance(exc, OSError):
            raise DataRepairError("The temporary repair could not be written. The source was not changed.") from exc
        raise


def _copy_exact(source: Path, target: Path, deadline: _Deadline) -> None:
    """Create a new file exclusively. The caller owns cleanup of a partial copy."""
    with _open_binary(source) as original:
        with target.open("xb") as destination:
            while True:
                deadline.check()
                chunk = original.read(_CHUNK_BYTES)
                if not chunk:
                    break
                destination.write(chunk)
            destination.flush()
            os.fsync(destination.fileno())


def publish_repair(prepared: PreparedRepair, archive_path: Path) -> dict:
    """After the caller's yes, retain the original and atomically publish repair."""
    archive_path = Path(archive_path).absolute()
    source = prepared.source_path
    deadline = _Deadline()
    if archive_path == source or archive_path == prepared.staged_path:
        raise DataRepairError("The archive must have a separate path.")
    if _hash_file(source, deadline) != prepared.source_sha256:
        raise DataRepairError("The source changed after the repair test. Nothing was replaced.")
    if _hash_file(prepared.staged_path, deadline) != prepared.repaired_sha256:
        raise DataRepairError("The temporary repair changed after validation. Nothing was replaced.")
    if archive_path.exists() or archive_path.is_symlink():
        raise DataRepairError("The approved archive path is now occupied. Nothing was replaced.")
    created_archive = False
    archive_verified = False
    try:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with _open_binary(source) as original, archive_path.open("xb") as destination:
            created_archive = True
            while True:
                deadline.check()
                chunk = original.read(_CHUNK_BYTES)
                if not chunk:
                    break
                destination.write(chunk)
            destination.flush()
            os.fsync(destination.fileno())
        if _hash_file(archive_path, deadline) != prepared.source_sha256:
            raise DataRepairError("The original could not be archived unchanged. Nothing was replaced.")
        archive_verified = True
        if _hash_file(source, deadline) != prepared.source_sha256:
            raise DataRepairError("The source changed while archiving. Nothing was replaced.")
        os.replace(prepared.staged_path, source)
        if _hash_file(source, deadline) != prepared.repaired_sha256:
            raise DataRepairError("The published repair could not be verified.")
    except BaseException as exc:
        # Detect replacement by bytes, including an interrupt immediately after os.replace.
        # A fresh deadline lets rollback finish after the repair's time budget is spent.
        rollback_deadline = _Deadline()
        try:
            current = _hash_file(source, rollback_deadline) if archive_verified else None
            if archive_verified and current == prepared.repaired_sha256:
                with tempfile.NamedTemporaryFile(dir=source.parent, prefix=".gld-restore-", delete=False) as temporary:
                    restore = Path(temporary.name)
                try:
                    restore.unlink()
                    _copy_exact(archive_path, restore, rollback_deadline)
                    if _hash_file(restore, rollback_deadline) != prepared.source_sha256:
                        raise DataRepairError("The rollback copy did not match the original.")
                    os.replace(restore, source)
                    current = prepared.source_sha256
                finally:
                    restore.unlink(missing_ok=True)
            if created_archive and (not archive_verified or current == prepared.source_sha256):
                archive_path.unlink(missing_ok=True)
        except BaseException as rollback_error:
            if archive_verified:
                message = "Repair stopped and automatic restoration could not finish. The original archive was retained; inspect both paths before retrying."
            else:
                message = "Repair stopped before replacing the source. The partial archive could not be removed; inspect its path before retrying."
            raise DataRepairError(message) from rollback_error
        if isinstance(exc, (KeyboardInterrupt, SystemExit, DataRepairError)):
            raise
        raise DataRepairError("The repair could not be saved. The source was not replaced, or was restored from its original bytes.") from exc
    return {"status": "repaired", "source_path": str(source), "archive_path": str(archive_path),
            "source_sha256": prepared.source_sha256, "repaired_sha256": prepared.repaired_sha256,
            "rows": prepared.rows, "columns": prepared.columns, "options": dict(prepared.options),
            "output_encoding": "utf-8", "output_delimiter": prepared.output_delimiter,
            "all_cells_verified": True}
