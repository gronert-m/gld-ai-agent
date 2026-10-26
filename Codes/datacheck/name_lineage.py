"""Observed source-to-DTA column names, bound to the exact two files.

This is conversion evidence, not a rename predictor. A reader must supply the
source file explicitly; a manifest can never choose an arbitrary file to read.
"""
from __future__ import annotations

import csv
import codecs
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile

SCHEMA_VERSION = 1
MAX_SIDECAR_BYTES = 16 * 1024 * 1024
MAX_COLUMNS = 100_000
MAX_NAME_CHARS = 4096
MAX_DELIMITED_ROWS = 20_000_000
MAX_HEADER_BYTES = 1024 * 1024
# The data rows that decide the decimal mark of a semicolon file.
DECIMAL_SAMPLE_ROWS = 1000
_DECIMAL_COMMA = re.compile(r"[+-]?\d+,\d+")
_DECIMAL_POINT = re.compile(r"[+-]?\d*\.\d+")


class LineageError(ValueError):
    """Name correspondence cannot be verified from the available evidence."""


def sidecar_path(target_path: Path | str) -> Path:
    return Path(str(target_path) + ".names.json")


def _stamp(path: Path) -> tuple:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


def fingerprint_file(path: Path | str) -> dict:
    path = Path(path)
    before = _stamp(path)
    if not path.is_file():
        raise LineageError("lineage requires regular source and target files")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if before != _stamp(path):
        raise LineageError(f"file changed during fingerprinting: {path.name}")
    return {"name": path.name, "size_bytes": before[0], "sha256": digest.hexdigest()}


def read_dta_metadata(path: Path | str) -> dict:
    try:
        import pyreadstat
        _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
    except Exception as exc:
        raise LineageError(f"cannot reopen DTA metadata: {type(exc).__name__}: {exc}") from exc
    names = list(meta.column_names)
    if not names or len(names) > MAX_COLUMNS or len(set(names)) != len(names):
        raise LineageError("DTA has an empty, excessive or duplicate column inventory")
    return {"names": names, "rows": meta.number_rows}


def _fingerprint_valid(record) -> bool:
    return (isinstance(record, dict) and isinstance(record.get("name"), str)
            and 0 < len(record["name"]) <= 255 and record["name"] not in {".", ".."}
            and not any(c in record["name"] for c in "/\\\x00:")
            and not any(ord(c) < 32 for c in record["name"])
            and type(record.get("size_bytes")) is int and record["size_bytes"] >= 0
            and isinstance(record.get("sha256"), str) and len(record["sha256"]) == 64
            and all(c in "0123456789abcdef" for c in record["sha256"]))


def _validate(document, target_name: str) -> dict:
    if (not isinstance(document, dict) or type(document.get("schema_version")) is not int
            or document["schema_version"] != SCHEMA_VERSION):
        raise LineageError("unsupported name-lineage schema")
    if document.get("mapping_kind") != "observed_order_preserving":
        raise LineageError("name lineage does not record an observed whole-table conversion")
    for role in ("source", "target"):
        if not _fingerprint_valid(document.get(role)):
            raise LineageError(f"invalid {role} fingerprint")
    if document["target"]["name"] != target_name:
        raise LineageError("lineage identifies a different target basename")
    selection = document.get("source_selection")
    if (not isinstance(selection, dict) or selection.get("full_table") is not True
            or selection.get("order_preserved") is not True):
        raise LineageError("partial or unproven column selection cannot establish lineage")
    importer = document.get("importer")
    if (not isinstance(importer, dict) or not isinstance(importer.get("name"), str)
            or not importer["name"] or not isinstance(importer.get("version"), str)
            or not importer["version"] or not isinstance(importer.get("options"), dict)):
        raise LineageError("lineage must identify the importer, version and options")
    columns = document.get("columns")
    if not isinstance(columns, list) or not 1 <= len(columns) <= MAX_COLUMNS:
        raise LineageError("lineage has an empty or excessive column inventory")
    targets = set()
    for ordinal, column in enumerate(columns, 1):
        if (not isinstance(column, dict) or type(column.get("source_ordinal")) is not int
                or column["source_ordinal"] != ordinal):
            raise LineageError("lineage must include every column in consecutive source order")
        for key in ("source_name", "target_name"):
            if not isinstance(column.get(key), str) or len(column[key]) > MAX_NAME_CHARS:
                raise LineageError(f"invalid {key} in lineage")
        if not column["target_name"] or column["target_name"] in targets:
            raise LineageError("lineage target names must be unique and nonempty")
        targets.add(column["target_name"])
    return document


def read_lineage_header(target_path: Path | str) -> dict:
    """Read bounded schema-checked metadata, without opening a declared source."""
    target = Path(target_path)
    path = sidecar_path(target)
    if path.is_symlink():
        raise LineageError("a name-lineage sidecar must not be a symlink")
    if path.stat().st_size > MAX_SIDECAR_BYTES:
        raise LineageError("name-lineage sidecar exceeds the read limit")
    try:
        with path.open(encoding="utf-8") as handle:
            document = json.load(handle)
    except (ValueError, UnicodeError) as exc:
        raise LineageError("name-lineage sidecar is not valid UTF-8 JSON") from exc
    return _validate(document, target.name)


def read_verified_lineage(target_path: Path | str, source_path: Path | str | None = None) -> dict:
    target = Path(target_path)
    try:
        document = read_lineage_header(target)
    except FileNotFoundError:
        return {"status": "missing", "columns": [], "warnings": ["No observed name-lineage sidecar is present."]}
    except (OSError, ValueError) as exc:
        return {"status": "invalid", "columns": [], "warnings": [str(exc)]}
    result = {**document, "status": "unverified", "columns": [], "warnings": []}
    if source_path is None:
        result["warnings"] = ["The source file must be supplied explicitly to verify this mapping."]
        return result
    source = Path(source_path)
    try:
        source_stamp = _stamp(source)
    except OSError as exc:
        result["warnings"] = [f"Source file is unavailable; mapping remains unverified: {exc}"]
        return result
    try:
        before = _stamp(target)
        for role, path in (("source", source), ("target", target)):
            if fingerprint_file(path) != document[role]:
                result.update(status="stale", warnings=[f"The {role} file no longer matches its lineage fingerprint."])
                return result
        actual = read_dta_metadata(target)["names"]
        if before != _stamp(target) or source_stamp != _stamp(source):
            raise LineageError("source or target changed while verifying its column inventory")
        if actual != [column["target_name"] for column in document["columns"]]:
            raise LineageError("recorded target names do not match the reopened DTA inventory")
    except (OSError, ValueError) as exc:
        result.update(status="invalid", warnings=[str(exc)])
        return result
    result.update(status="verified", columns=document["columns"])
    return result


def write_name_lineage(target_path: Path | str, source_path: Path | str, *,
                       columns: list[dict], importer: dict, source_selection: dict,
                       source_fingerprint: dict | None = None) -> Path:
    """Publish a complete observed mapping only after reopening the saved DTA.

    Producers must pass a pre-conversion source fingerprint to detect an input
    changing during conversion. Callers supplying an already observed immutable
    source may omit it; that fingerprint is then taken at publication time.
    """
    target, source = Path(target_path), Path(source_path)
    source_now = fingerprint_file(source)
    if source_fingerprint is not None and source_now != source_fingerprint:
        raise LineageError("source changed after its column inventory was captured")
    before = _stamp(target)
    actual = read_dta_metadata(target)
    target_fingerprint = fingerprint_file(target)
    if before != _stamp(target):
        raise LineageError("target changed while recording its column inventory")
    document = _validate({"schema_version": SCHEMA_VERSION,
        "mapping_kind": "observed_order_preserving", "created_at": datetime.now(timezone.utc).isoformat(),
        "source": source_now, "target": target_fingerprint, "importer": importer,
        "source_selection": source_selection, "columns": columns}, target.name)
    if actual["names"] != [column["target_name"] for column in columns]:
        raise LineageError("the complete mapping must match actual reopened DTA column order")
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    if len(payload.encode("utf-8")) > MAX_SIDECAR_BYTES:
        raise LineageError("name-lineage sidecar exceeds the write limit")
    destination = sidecar_path(target)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                prefix=".name-lineage-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination


def _header_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime, date)) or (isinstance(value, float) and not math.isfinite(value)):
        raise LineageError("date or nonfinite spreadsheet headers require explicit reviewed selection")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _check_names(names: list[str]) -> list[str]:
    if not 1 <= len(names) <= MAX_COLUMNS or any(len(name) > MAX_NAME_CHARS for name in names):
        raise LineageError("source header inventory is empty or exceeds the bounded name limit")
    return names


def _header_record(handle, delimiter: str) -> list[str]:
    """The first record of a text file that is not blank, read with one
    delimiter. The handle goes back to the start first."""
    handle.seek(0)
    for row in csv.reader(handle, delimiter=delimiter):
        if row and not (len(row) == 1 and not row[0].strip()):
            return row
    return []


def text_delimiter(handle, suffix: str) -> str | None:
    """The delimiter of a delimited text file, from its header record.

    A .tsv and a .tab use a tab. A .csv uses a comma when the header gives
    more than one field with a comma, as before. Else it uses a semicolon
    when the header gives more than one field with a semicolon, and else a
    tab. A .txt uses a comma or a tab when exactly one of the two gives
    more than one field, as before. When neither does, it uses a semicolon
    that gives more than one field. Else the answer is None, and no
    delimiter is guessed. So each file that was read before is read the
    same way. The handle is left at an unknown place: seek before a read.

    CHANGED (2026-10-26, semicolon CSV): a .csv was always read with a
    comma, so a file with semicolons was not a table to the check. The
    owner asked that such a file read. dataset_profile, the inventory below,
    the chat tools (survey_tools) and the calculation tool (calc_child) use
    this one rule, so they read the same table.
    """
    suffix = suffix.lower()
    if suffix in {".tsv", ".tab"}:
        return "\t"

    def splits(delimiter: str) -> bool:
        return len(_header_record(handle, delimiter)) > 1

    if suffix == ".csv":
        for delimiter in (",", ";"):
            if splits(delimiter):
                return delimiter
        return "\t"
    choices = ([d for d in (",", "\t") if splits(d)]
               or [d for d in (";",) if splits(d)])
    return choices[0] if len(choices) == 1 else None


def decimal_mark(path: Path | str, delimiter: str) -> tuple[str, list[str]]:
    """The decimal mark of a semicolon file, and the columns it leaves
    unclear.

    A file with another delimiter keeps the point, as before. In a
    semicolon file the first DECIMAL_SAMPLE_ROWS data rows decide. A number
    such as 1,5 and no number such as 1.5 make the comma the mark. With no
    1,5 the point stays. With both, the sample is not clear: the point
    stays, so a column that holds 1,5 reads as text, and the answer names
    those columns so that the check can flag them. The decimal mark never
    makes a file unreadable.
    """
    if delimiter != ";":
        return ".", []
    comma: set[int] = set()
    point = False
    names: list[str] | None = None
    sampled = 0
    with Path(path).open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        for row in csv.reader(handle, delimiter=delimiter):
            if names is None:
                if row and not (len(row) == 1 and not row[0].strip()):
                    names = row
                continue
            if not row:
                continue
            for index, cell in enumerate(row):
                text = cell.strip()
                if _DECIMAL_COMMA.fullmatch(text):
                    comma.add(index)
                elif _DECIMAL_POINT.fullmatch(text):
                    point = True
            sampled += 1
            if sampled >= DECIMAL_SAMPLE_ROWS:
                break
    if not comma:
        return ".", []
    if not point:
        return ",", []
    names = names or []
    return ".", [names[index] if index < len(names) else f"column {index + 1}"
                 for index in sorted(comma)]


def decimal_selection(path: Path | str, delimiter: str) -> dict:
    """The source_selection keys of the decimal mark. Empty for a file that
    is not a semicolon file, so the record of such a file stays as it was
    before, and the conversion records written before still verify."""
    if delimiter != ";":
        return {}
    mark, unclear = decimal_mark(path, delimiter)
    selection = {"decimal": mark}
    if unclear:
        selection["decimal_unclear"] = unclear
    return selection


def _delimited_inventory(path: Path, *, encoding: str | None = None) -> dict:
    suffix = path.suffix.lower()
    with path.open("rb") as handle:
        prefix = handle.read(4)
    if prefix.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")):
        raise LineageError("unsupported_text_encoding: UTF-16/UTF-32 source headers require explicit encoding support")
    last_error = None
    requested_encoding = encoding
    if encoding is not None:
        try:
            codec = codecs.lookup(encoding).name
        except LookupError as exc:
            raise LineageError(f"observed importer encoding is unsupported by this reader: {encoding}") from exc
        if codec.startswith(("utf-16", "utf-32")):
            raise LineageError("unsupported_text_encoding: UTF-16/UTF-32 headers are not supported")
        encodings = ("utf-8-sig" if codec == "utf-8" else encoding,)
    else:
        encodings = ("utf-8-sig", "latin-1")
    for encoding in encodings:
        try:
            with path.open(encoding=encoding, newline="") as handle:
                first_line = handle.readline(MAX_HEADER_BYTES + 1)
                if len(first_line) > MAX_HEADER_BYTES:
                    raise LineageError("source header exceeds the read limit")
                delimiter = text_delimiter(handle, suffix)
                if delimiter is None:
                    raise LineageError("TXT delimiter is not uniquely comma, tab or semicolon; "
                                       "no mapping is guessed")
                handle.seek(0)
                reader = csv.reader(handle, delimiter=delimiter, strict=True)
                names = _check_names(next(reader, []))
                if reader.line_num != 1:
                    raise LineageError("multiline headers need explicit importer-specific selection")
                rows = 0
                for row in reader:
                    if not row:
                        continue
                    if len(row) != len(names):
                        raise LineageError("delimited rows do not all match the complete header width")
                    rows += 1
                    if rows > MAX_DELIMITED_ROWS:
                        raise LineageError("source row inventory exceeds the bounded read limit")
            return {"names": names, "rows": rows, "source_selection": {
                "sheet": None, "header_row": 1, "delimiter": delimiter,
                "encoding": requested_encoding or ("UTF-8" if encoding == "utf-8-sig" else "ISO-8859-1"),
                **decimal_selection(path, delimiter),
                "full_table": True, "order_preserved": True}}
        except UnicodeDecodeError as exc:
            last_error = exc
        except csv.Error as exc:
            raise LineageError(f"source CSV header/records cannot be inventoried: {exc}") from exc
    raise LineageError(f"source text encoding could not be inventoried: {last_error}")


def capture_source_inventory(source_path: Path | str, *, encoding: str | None = None) -> dict:
    """Capture exact headers before pandas mangling, for a whole-table import.

    Unsupported header layouts produce an explicit failure, never a predicted
    rename. The converter may still run, but cannot publish verified lineage.
    """
    source = Path(source_path)
    fingerprint = fingerprint_file(source)
    suffix = source.suffix.lower()
    if suffix in {".csv", ".tsv", ".tab", ".txt"}:
        result = _delimited_inventory(source, encoding=encoding)
    elif suffix in {".sav", ".dta"}:
        try:
            import pyreadstat
            reader = pyreadstat.read_sav if suffix == ".sav" else pyreadstat.read_dta
            _, meta = reader(str(source), metadataonly=True)
        except Exception as exc:
            raise LineageError(f"source metadata reader unavailable or failed: {type(exc).__name__}: {exc}") from exc
        result = {"names": _check_names(list(meta.column_names)), "rows": meta.number_rows,
                  "source_selection": {"sheet": None, "header_row": None, "full_table": True, "order_preserved": True}}
    elif suffix == ".xlsx":
        try:
            import openpyxl
            workbook = openpyxl.load_workbook(source, read_only=True, data_only=False)
            try:
                sheet = workbook.worksheets[0]
                cells = next(sheet.iter_rows(min_row=1, max_row=1), ())
                if not cells or cells[0].value is None or any(c.data_type == "f" for c in cells):
                    raise LineageError("Excel first-row origin or formula headers require explicit reviewed selection")
                names = _check_names([_header_text(cell.value) for cell in cells])
                result = {"names": names, "rows": sheet.max_row - 1, "source_selection": {
                    "sheet": sheet.title, "header_row": 1, "cellrange": "A1", "full_table": True, "order_preserved": True}}
            finally:
                workbook.close()
        except ImportError as exc:
            raise LineageError("openpyxl is unavailable; Excel names are unverified") from exc
    elif suffix == ".xls":
        try:
            import xlrd
            workbook = xlrd.open_workbook(source, on_demand=True)
            try:
                sheet = workbook.sheet_by_index(0)
                names = _check_names([_header_text(value) for value in sheet.row_values(0)])
                if not names[0]:
                    raise LineageError("Excel first-row origin requires explicit reviewed selection")
                result = {"names": names, "rows": sheet.nrows - 1, "source_selection": {
                    "sheet": sheet.name, "header_row": 1, "cellrange": "A1", "full_table": True, "order_preserved": True}}
            finally:
                workbook.release_resources()
        except ImportError as exc:
            raise LineageError("xlrd is unavailable; legacy XLS names are unverified") from exc
    else:
        raise LineageError(f"source inventory is unsupported for {suffix}")
    if fingerprint_file(source) != fingerprint:
        raise LineageError("source changed while capturing its headers")
    result["fingerprint"] = fingerprint
    return result
