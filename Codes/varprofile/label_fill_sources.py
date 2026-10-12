"""The documents that prep's label fill may read, and the data guard.

Prep's label fill gives the model a list of the survey's documents. The
model decides where to look, and it fetches only the pages and the rows
that it needs. No document is attached in full.

The list starts from payload_builder.questionnaire_manifest, so a file of
Doc/Questionnaires keeps the id that the harmonization agents give it. The
list then adds the PDFs, sheets, .csv, .txt and .docx files of
Doc/Technical, where the GFFS convention files the codebooks.

The data guard reads each table and text file with
survey_tools.document_rows, the reader of the file tool, and counts. A
file that looks like a data export with respondent rows is flagged. A
flagged file stays out of the list unless the person includes it. Owner,
2026-10-02: "These files look like data exports with respondent rows:
<names>. Include them? (y/n)". The notes hold counts, file names and
reasons only. They never hold a cell.

Added (2026-10-02, label fill build). Owner, 2026-10-01: "it shouldnt be
part of the payload, it should just have access to it, and make a decision
efficiently how it will send or pick up the information it needs".

No model call and no network call happens here, and no file is written.
CHANGED (2026-10-08, doc hash once): progress.doc_folder_files, which
fill_sources calls, saves the document hashes in
Work/harmonization/doc-hashes.json when that folder exists and
save_hashes is True.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath
import re
import sys
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (CODES / "harmonization", CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder  # noqa: E402
import progress  # noqa: E402
import survey_tools  # noqa: E402


QUESTIONNAIRES = "Questionnaires"
TECHNICAL = "Technical"
# The files of Doc/Technical that the list adds. The file tool and the
# page tools read these formats.
TECHNICAL_EXTENSIONS = frozenset({
    ".pdf", ".xls", ".xlsx", ".xlsm", ".csv", ".txt", ".docx"})
WORKBOOK_EXTENSIONS = frozenset({".xls", ".xlsx", ".xlsm"})
KINDS = {".pdf": "pdf", ".xls": "sheet", ".xlsx": "sheet", ".xlsm": "sheet",
         ".csv": "csv", ".txt": "text", ".docx": "word"}
# The codes of Environment Prepping/readability_statuses.yaml.
READABILITY_CODES = frozenset({
    "machine_readable", "image_scan", "partial", "encrypted", "corrupted",
    "unsupported", "empty"})

# The thresholds of the data guard. They are choices: real and invented
# files tested them, but they are not measured truths (spec 6.1).
MANY_NAMES = 5            # R1, R2: names in one row
FEW_ROWS = 3              # R1, R2: rows of the sheet
WIDE_SHARE = 0.8          # R1: rows of the most common width
WIDTH_FLOOR = 5           # a width below 5 cells gives no width share
NUMBER_SHARE = 0.8        # R2, R4, R6: share of rows that are numbers
NUMBER_ROW_CELLS = 4      # a number row has 4 or more filled cells
NAME_COLUMN_FLOOR = 3     # R3, R5: distinct names in the name column
LONG_FACTOR = 10          # R3: matching cells over distinct names
BLOCK_ROWS = 20           # R4, R5, R6: rows or lines
LABEL_HEADER_SHARE = 0.9  # R5: rows of the most common width

_NUMBER = re.compile(r"^[+-]?\d+([.,]\d+)?$")
_SHEET_PLACE = re.compile(r".+ row \d+$", re.S)
_COLUMN_LETTER = re.compile(r"^([A-Z]{1,3}): (.*)$", re.S)
_DOCX_CELL = re.compile(r"^(?P<table>(?:.*, )?table \d+), row (?P<row>\d+), "
                        r"cell (?P<cell>\d+)$")
_READER_CODE = re.compile(r"cannot be read: ([a-z_]+):")


def fold_name(value: Any) -> str:
    """A variable name for comparison: lower case, and each run of other
    characters is one underscore. It is the fold of the exact question-id
    check in questionnaire_labels."""
    return re.sub(r"[^a-z0-9]+", "_", str(value).casefold()).strip("_")


@dataclass(frozen=True)
class SourceNote:
    """One file that the list names to the person: a file ref, a folder,
    and a detail of counts and reasons only."""

    ref: str
    detail: str
    folder: str = ""
    sha256: str = ""


@dataclass(frozen=True)
class FillSources:
    """The list of one survey's documents for the label fill.

    ``manifest`` is the questionnaire manifest that the session and its
    validator use. ``document_list`` describes each document for the model.
    ``flagged`` names the files that look like data exports. ``included``
    holds the refs of the flagged files that the person included; the other
    flagged files are not in the manifest. ``not_listed`` names the
    Technical PDFs that do not open. ``partial`` names the files that the
    reader cut.
    """

    manifest: dict
    document_list: tuple[dict, ...]
    flagged: tuple[SourceNote, ...] = ()
    not_listed: tuple[SourceNote, ...] = ()
    partial: tuple[SourceNote, ...] = ()
    included: tuple[str, ...] = ()

    @property
    def listed(self) -> bool:
        """True when the manifest lists one document or file."""
        return bool(self.manifest.get("documents") or self.manifest.get("files"))

    @property
    def left_out(self) -> tuple[SourceNote, ...]:
        """The flagged files that the manifest does not list."""
        return tuple(note for note in self.flagged
                     if note.ref not in self.included)


@dataclass(frozen=True)
class _Shape:
    """What the guard found in one table or text file. ``rules`` is empty
    for a file that the guard does not flag."""

    rules: tuple[str, ...]
    detail: str
    sheets: tuple[tuple[str, int], ...]
    rows: int
    readability: str
    problem: str | None


def _reader_code(problem: str | None, truncated: bool) -> str:
    """The readability code of a file that document_rows read."""
    if problem is None:
        return "partial" if truncated else "machine_readable"
    found = _READER_CODE.search(problem)
    code = found.group(1) if found else ""
    return code if code in READABILITY_CODES else "unsupported"


def _is_number(text: str) -> bool:
    return bool(_NUMBER.match(text.strip()))


def _number_record(text: str) -> bool:
    """A line of 5 or more tokens, 80% of them numbers, or a line of 20 or
    more characters, 80% of them digits."""
    tokens = text.split()
    if len(tokens) >= 5 and sum(_is_number(token) for token in tokens) \
            >= NUMBER_SHARE * len(tokens):
        return True
    joined = "".join(tokens)
    return len(joined) >= 20 and \
        sum(char.isdigit() for char in joined) >= NUMBER_SHARE * len(joined)


def _sheet_cells(text: str) -> list[tuple[str, str]]:
    """The filled cells of a sheet row, as (column, text)."""
    cells = []
    for index, piece in enumerate(text.split(" | ")):
        found = _COLUMN_LETTER.match(piece)
        column, value = (found.group(1), found.group(2)) if found \
            else (str(index), piece)
        if value.strip():
            cells.append((column, value.strip()))
    return cells


def _plain_cells(parts: Iterable[str]) -> list[tuple[str, str]]:
    return [(str(index), part.strip()) for index, part in enumerate(parts)
            if part.strip()]


def _text_cells(lines: list[str]) -> list[list[tuple[str, str]]]:
    """The cells of each .txt line: split on a tab when the line has one,
    else on ";" or "," when that character is in 80% of the first 20
    lines."""
    first = lines[:20]
    separator = None
    for char in (";", ","):
        if first and sum(char in line for line in first) >= 0.8 * len(first):
            separator = char
            break
    found = []
    for line in lines:
        if "\t" in line:
            parts = line.split("\t")
        elif separator:
            parts = line.split(separator)
        else:
            parts = [line]
        found.append(_plain_cells(parts))
    return found


def _counts(rows: list[list[tuple[str, str]]], names: set[str]) -> dict:
    """The counts of one sheet or table: rows, H, D, N, rect and num."""
    filled = [cells for cells in rows if cells]
    total = len(filled)
    if not total:
        return {}
    width, same = Counter(len(cells) for cells in filled).most_common(1)[0]
    rect = same / total if width >= WIDTH_FLOOR else 0.0
    number_rows = sum(
        1 for cells in filled if len(cells) >= NUMBER_ROW_CELLS
        and sum(_is_number(value) for _, value in cells)
        >= NUMBER_SHARE * len(cells))
    most_names = 0
    hits: Counter = Counter()
    distinct: dict[str, set[str]] = {}
    for cells in filled:
        in_row = 0
        for column, value in cells:
            folded = fold_name(value)
            if folded and folded in names:
                in_row += 1
                hits[column] += 1
                distinct.setdefault(column, set()).add(folded)
        most_names = max(most_names, in_row)
    if distinct:
        column = max(distinct, key=lambda key: len(distinct[key]))
        name_count, name_cells = len(distinct[column]), hits[column]
    else:
        name_count = name_cells = 0
    return {"rows": total, "H": most_names, "D": name_count,
            "N": name_cells, "rect": rect, "num": number_rows / total,
            "same": same, "number_rows": number_rows}


def _rules(where: str, counts: dict) -> list[tuple[str, str]]:
    """(rule, detail) for each rule that one sheet or table meets. The
    detail holds counts only."""
    if not counts:
        return []
    found = []
    rows, names = counts["rows"], counts["H"]
    if names >= MANY_NAMES and counts["rect"] >= WIDE_SHARE \
            and rows >= FEW_ROWS:
        found.append(("R1", f"{where} has a row with {names} of the "
                            f"dataset's variable names and {counts['same']} "
                            "rows of the same width"))
    if names >= MANY_NAMES and counts["num"] >= NUMBER_SHARE \
            and rows >= FEW_ROWS:
        found.append(("R2", f"{where} has a row with {names} of the "
                            f"dataset's variable names, and "
                            f"{counts['number_rows']} of its {rows} rows "
                            "are mostly numbers"))
    if counts["D"] >= NAME_COLUMN_FLOOR \
            and counts["N"] > LONG_FACTOR * counts["D"]:
        found.append(("R3", f"{where} has one column that names "
                            f"{counts['D']} of the dataset's variables "
                            f"{counts['N']} times"))
    if rows >= BLOCK_ROWS and counts["num"] >= NUMBER_SHARE:
        found.append(("R4", f"{where} has {counts['number_rows']} rows that "
                            "are mostly numbers"))
    if rows >= BLOCK_ROWS and counts["D"] < NAME_COLUMN_FLOOR \
            and counts["rect"] >= LABEL_HEADER_SHARE:
        found.append(("R5", f"{where} has {counts['same']} of its {rows} "
                            "rows at the same width, with almost no "
                            "variable name"))
    return found


def _shape(path: Path, names: set[str]) -> _Shape:
    """Read one table or text file and apply the guard rules R1 to R7."""
    found = survey_tools.document_rows(path)
    readability = _reader_code(found.problem, found.truncated)
    if found.problem is not None:
        return _Shape((), "", (), 0, readability, found.problem)
    rows = list(found.rows)
    ext = path.suffix.lower()
    tables: list[tuple[str, list[list[tuple[str, str]]]]] = []
    text_lines: list[str] = []
    sheets: tuple[tuple[str, int], ...] = ()
    if ext in WORKBOOK_EXTENSIONS:
        loose = sum(1 for row in rows if not _SHEET_PLACE.fullmatch(row.place)
                    or row.sheet is None)
        if loose:
            # R7: a text or HTML file saved as .xls gives one row for each
            # cell, at a place that is not a sheet row.
            return _Shape(("R7",), f"The file is saved as a workbook, but "
                                   f"{loose} of its {len(rows)} rows are not "
                                   "sheet rows", (), len(rows), readability,
                          None)
        by_sheet: dict[str, list[list[tuple[str, str]]]] = {}
        for row in rows:
            by_sheet.setdefault(row.sheet, []).append(_sheet_cells(row.text))
        sheets = tuple((name, len(cells)) for name, cells in by_sheet.items())
        tables = [(f"Sheet {index}", cells)
                  for index, cells in enumerate(by_sheet.values(), 1)]
    elif ext == ".csv":
        tables = [("The file", [_plain_cells(row.text.split(" | "))
                                for row in rows])]
    elif ext == ".txt":
        text_lines = [row.text for row in rows]
        tables = [("The file", _text_cells(text_lines))]
    elif ext == ".docx":
        # The cells of one table row join into one row, and each table is
        # one sheet. A cell of several lines gives several rows at the same
        # place; they join into one cell.
        grouped: dict[str, dict[str, dict[str, list[str]]]] = {}
        for row in rows:
            cell = _DOCX_CELL.match(row.place)
            if cell is None:
                text_lines.append(row.text)
                continue
            grouped.setdefault(cell.group("table"), {}) \
                .setdefault(cell.group("row"), {}) \
                .setdefault(cell.group("cell"), []).append(row.text)
        tables = [(f"Table {index}",
                   [_plain_cells(" ".join(lines) for lines in cells.values())
                    for cells in table.values()])
                  for index, table in enumerate(grouped.values(), 1)]
    rules: list[tuple[str, str]] = []
    if ext in {".txt", ".docx"} and len(text_lines) >= BLOCK_ROWS:
        records = sum(_number_record(line) for line in text_lines)
        if records >= NUMBER_SHARE * len(text_lines):
            rules.append(("R6", f"The file has {len(text_lines)} text lines, "
                                f"and {records} of them are records of "
                                "numbers"))
    for where, cells in tables:
        rules.extend(_rules(where, _counts(cells, names)))
    ids = tuple(sorted({rule for rule, _ in rules}))
    detail = rules[0][1] if rules else ""
    return _Shape(ids, detail, sheets, len(rows), readability, None)


def _pdf_state(path: Path, *, with_text: bool) -> dict:
    """{"pages", "text_pages"} of a PDF that opens, or {"readability",
    "reason"} of one that does not. ``text_pages`` only with_text."""
    from pypdf import PdfReader  # noqa: PLC0415

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            return {"readability": "encrypted",
                    "reason": "The PDF is encrypted."}
        pages = len(reader.pages)
    except Exception as error:  # noqa: BLE001 - any failure is "does not open"
        return {"readability": "corrupted",
                "reason": f"The PDF does not open ({type(error).__name__})."}
    if pages < 1:
        return {"readability": "empty", "reason": "The PDF has no pages."}
    state: dict[str, Any] = {"pages": pages}
    if with_text:
        text_pages = 0
        for page in reader.pages:
            try:
                text = page.extract_text() or ""
            except Exception:  # noqa: BLE001 - a page that fails has no text
                text = ""
            text_pages += bool(text.strip())
        state["text_pages"] = text_pages
        state["readability"] = ("machine_readable" if text_pages == pages
                                else "image_scan" if text_pages == 0
                                else "partial")
    return state


def _file_entry(identifier: str, folder: str, path: Path, size: int,
                shape: _Shape) -> dict:
    """The document-list entry of one listed file that is not a PDF."""
    kind = KINDS.get(path.suffix.lower(), "text")
    entry: dict[str, Any] = {"id": identifier, "folder": folder,
                             "kind": kind, "size": size}
    if kind == "sheet":
        entry["sheets"] = [{"name": name, "rows": rows}
                           for name, rows in shape.sheets]
    else:
        entry["rows"] = shape.rows
    entry["readability"] = shape.readability
    if shape.problem is not None:
        entry["reason"] = shape.problem
    return entry


def _partial_note(ref: str, folder: str, shape: _Shape) -> SourceNote:
    if shape.sheets:
        detail = f"The reader stopped after {len(shape.sheets)} sheets."
    else:
        detail = f"The reader stopped after {shape.rows} rows."
    return SourceNote(ref, detail, folder)


def fill_sources(survey: Path | str, variable_names: Iterable[str], *,
                 with_readability: bool = False,
                 include: Iterable[str] = (),
                 save_hashes: bool = True) -> FillSources:
    """The list of the survey's documents for the label fill.

    ``variable_names`` are the dataset's variable names. The guard counts
    them in the rows of each table. ``include`` names the refs of flagged
    files that the person included. ``with_readability`` adds the text
    pages and the readability of each PDF; the extraction reads every
    page, so the freshness checks leave it out.

    A Questionnaires PDF that does not open makes
    payload_builder.questionnaire_manifest raise PayloadBuildError, and the
    error reaches the caller. A Technical PDF that does not open is not
    listed; its document-list entry gives the reason.

    CHANGED (2026-10-08, doc hash once, round 1): ``save_hashes`` False
    uses the saved document hashes of the walk and writes no file
    (document_access.document_set for the resume scan of the plan page).
    """
    root = Path(survey)
    names = {folded for folded in (fold_name(name) for name in variable_names)
             if folded}
    wanted = {str(ref) for ref in include}
    base = payload_builder.questionnaire_manifest(root)
    documents: list[dict] = []
    files: list[dict] = []
    entries: list[tuple[str, dict]] = []
    flagged: list[SourceNote] = []
    not_listed: list[SourceNote] = []
    partial: list[SourceNote] = []
    included: list[str] = []
    seen: set[str] = set()
    ids: set[str] = set()

    for item in base.get("documents") or []:
        record = dict(item)
        documents.append(record)
        seen.add(record["sha256"])
        ids.add(record["id"])
        entry: dict[str, Any] = {"id": record["id"], "folder": QUESTIONNAIRES,
                                 "kind": "pdf", "size": record["size"],
                                 "pages": record["pages"]}
        if with_readability:
            state = _pdf_state(root / record["ref"], with_text=True)
            for key in ("text_pages", "readability", "reason"):
                if key in state:
                    entry[key] = state[key]
        entries.append((record["ref"], entry))

    for item in base.get("files") or []:
        record = dict(item)
        seen.add(record["sha256"])
        ids.add(record["id"])
        path = root / record["ref"]
        shape = _shape(path, names)
        if shape.rules:
            flagged.append(SourceNote(record["ref"], shape.detail,
                                      QUESTIONNAIRES, record["sha256"]))
            if record["ref"] not in wanted:
                continue
            included.append(record["ref"])
        files.append(record)
        entries.append((record["ref"], _file_entry(
            record["id"], QUESTIONNAIRES, path, record["size"], shape)))
        if shape.readability == "partial":
            partial.append(_partial_note(record["ref"], QUESTIONNAIRES, shape))

    for path in progress.doc_folder_files(root, TECHNICAL,
                                          TECHNICAL_EXTENSIONS,
                                          save=save_hashes):
        ref = payload_builder._relative_ref(path, root)
        size, digest = payload_builder._fingerprint(path)
        if size < 1 or digest in seen:
            # An empty file holds nothing to read, and a copy of a listed
            # file is listed once.
            continue
        seen.add(digest)
        ext = path.suffix.lower()
        stem = PurePosixPath(ref).stem if ext == ".pdf" \
            else PurePosixPath(ref).name
        identifier = f"technical-{payload_builder._slug(stem)}-{digest[:12]}"
        if identifier in ids:
            identifier += "-" + hashlib.sha256(ref.encode("utf-8")).hexdigest()[:8]
        ids.add(identifier)
        if ext == ".pdf":
            state = _pdf_state(path, with_text=with_readability)
            if "pages" not in state:
                # The session's PDF library refuses a PDF that does not
                # open, and that refusal would stop the whole session.
                entries.append((ref, {"ref": ref, "folder": TECHNICAL,
                                      "kind": "pdf",
                                      "readability": state["readability"],
                                      "reason": state["reason"]}))
                not_listed.append(SourceNote(ref, state["reason"], TECHNICAL,
                                             digest))
                continue
            documents.append({"id": identifier, "ref": ref, "sha256": digest,
                              "size": size, "pages": state["pages"]})
            entry = {"id": identifier, "folder": TECHNICAL, "kind": "pdf",
                     "size": size, "pages": state["pages"]}
            for key in ("text_pages", "readability"):
                if key in state:
                    entry[key] = state[key]
            entries.append((ref, entry))
            continue
        shape = _shape(path, names)
        if shape.rules:
            flagged.append(SourceNote(ref, shape.detail, TECHNICAL, digest))
            if ref not in wanted:
                continue
            included.append(ref)
        files.append({"id": identifier, "ref": ref, "sha256": digest,
                      "size": size})
        entries.append((ref, _file_entry(identifier, TECHNICAL, path, size,
                                         shape)))
        if shape.readability == "partial":
            partial.append(_partial_note(ref, TECHNICAL, shape))

    documents.sort(key=lambda item: item["ref"].casefold())
    files.sort(key=lambda item: item["ref"].casefold())
    manifest: dict[str, Any] = {
        "source": "questionnaire_folder" if documents or files else "none",
        "documents": documents,
    }
    if files:
        manifest["files"] = files
    order = {QUESTIONNAIRES: 0, TECHNICAL: 1}
    entries.sort(key=lambda pair: (order.get(pair[1]["folder"], 2),
                                   pair[0].casefold()))
    return FillSources(
        manifest=manifest,
        document_list=tuple(entry for _, entry in entries),
        flagged=tuple(flagged),
        not_listed=tuple(not_listed),
        partial=tuple(partial),
        included=tuple(included),
    )
