"""Write proposed labels into the harmonizer workbook, never into the data.

The raw ``.dta`` files are never touched by anything here. The target is
the workbook the variable profiler builds,
``<survey>/…_A_GLD/Work/…/<stub>_harmonizer_workbook.xlsx``, and inside it
two sheets:

    raw_variable_profile   one row per dataset + variable, with variable_label
    categorical_values     one row per dataset + variable + raw_value,
                           with value_label

THE RULE THAT GOVERNS EVERY WRITE: a label the NSO delivered is never
overwritten. Only a BLANK label cell is ever filled. A survey that already
says what a variable means is the authority on it, and a proposal that
argued with it would destroy the only record of what was actually
delivered.

Every row gets a ``label_source`` column saying where its label came from:

    raw                 the label came with the dataset
    reviewed            a person filled a previously missing label
    proposed (sure)     a model read it out of the survey's own documents
    proposed (unsure)   a model inferred it and said so
    missing or (blank)  still unlabelled, and nothing was found

That column is what keeps the sheet honest once a proposal is written into
the same cell a raw label would occupy. Without it the workbook would
claim the dataset carries a label it does not carry.

The step is idempotent. A second run finds the cell already filled, leaves
it alone, and does not re-mark a row an earlier run decided.
"""
from __future__ import annotations

import json
import importlib.util
from pathlib import Path
from typing import Any, Iterable

_identity_spec = importlib.util.spec_from_file_location(
    "gld_category_identity", Path(__file__).resolve().parents[1]
    / "Summarized Data" / "gld_var_profile" / "scripts" / "category_identity.py")
_identity = importlib.util.module_from_spec(_identity_spec)
_identity_spec.loader.exec_module(_identity)

WORKBOOK_GLOB = "*_harmonizer_workbook.xlsx"
PROFILE_SHEET = "raw_variable_profile"
VALUES_SHEET = "categorical_values"
SOURCE_COLUMN = "label_source"

RAW = "raw"
REVIEWED = "reviewed"
SURE = "proposed (sure)"
UNSURE = "proposed (unsure)"


# --- finding the workbook -------------------------------------------------

def find_workbooks(survey_root: Path | str) -> list[Path]:
    """Every harmonizer workbook under the survey's Work folder.

    The profiler writes into its own project folder, so a workbook only
    reaches the survey when somebody copies it there. That is the layout
    seen in practice: …_A_GLD/Work/<something>/<stub>_harmonizer_workbook.xlsx.

    Returns a LIST on purpose. Zero means the profiler has not been run
    for this survey, which is a plain skip and not a fault. More than one
    is ambiguous, and guessing which workbook a person meant to edit is
    exactly the wrong thing to do.
    """
    root = Path(survey_root)
    if not root.is_dir():
        return []
    found = [path for path in root.rglob(WORKBOOK_GLOB)
             if path.is_file()
             and not path.name.startswith("~$")     # an Excel lock file
             and "Work" in path.parts]
    return sorted(found)


# --- reading the proposals ------------------------------------------------

def _code(value: Any) -> str:
    """Keep the proposal's spelling until the source variable type is known."""
    return str(value)


def _dataset_name(value: Any) -> str:
    """Just the file name. The proposals hold a survey-relative path and
    the workbook holds a bare file name, so the join is on the name."""
    return Path(str(value or "")).name


def load_proposals(paths: Iterable[Path | str]) -> dict[str, dict]:
    """Every proposal from one or more ``document_label_proposals.json``.

    Returns two lookups:

        variables[(dataset, variable)]        -> (label, certainty)
        values[(dataset, variable, code)]     -> (label, certainty)
    """
    variables: dict[tuple[str, str], tuple[str, str]] = {}
    values: dict[tuple[str, str, str], tuple[str, str]] = {}
    names_seen: dict[str, set[str]] = {}
    collided: set[str] = set()
    for path in paths:
        path = Path(path)
        if not path.is_file():
            continue
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # A damaged report is skipped. One bad file must not stop the
            # proposals from every other dataset reaching the workbook.
            continue
        dataset = _dataset_name(report.get("dataset"))
        full = str(report.get("dataset") or "")
        seen = names_seen.setdefault(dataset, set())
        seen.add(full)
        if len(seen) > 1:
            # Two datasets in different folders reduce to one bare name
            # (hh.dta in Q1 and in Q2). Writing either one's labels
            # could land them in the other's cells, so BOTH are refused
            # and the person is told, instead of first-wins-wrong.
            collided.add(dataset)
            continue
        for bucket, certainty in (("proposals_sure", SURE),
                                  ("proposals_unsure", UNSURE)):
            for entry in report.get(bucket, []) or []:
                name = str(entry.get("variable") or "")
                if not name:
                    continue
                label = entry.get("proposed_variable_label")
                if label:
                    variables.setdefault((dataset, name), (str(label), certainty))
                for code, value_label in (entry.get("proposed_value_labels")
                                          or {}).items():
                    if value_label:
                        values.setdefault((dataset, name, _code(code)),
                                          (str(value_label), certainty))
    if collided:
        variables = {key: value for key, value in variables.items()
                     if key[0] not in collided}
        values = {key: value for key, value in values.items()
                  if key[0] not in collided}
    return {"variables": variables, "values": values,
            "collided_datasets": sorted(collided)}


# --- the sheets -----------------------------------------------------------

def _headers(sheet) -> dict[str, int]:
    """Column name to 1-based index, from the first row."""
    return {str(cell.value): index
            for index, cell in enumerate(sheet[1], start=1)
            if cell.value is not None}


def _blank(value: Any) -> bool:
    return value is None or not str(value).strip()


def _plan_sheet(sheet, label_column: str, key_of, lookup) -> list[dict]:
    """What would change in one sheet. Reads only, writes nothing.

    Every change carries the row's stable key: (dataset, variable) for a
    variable label, (dataset, variable, code) for a value label. A caller
    that offers a per-proposal choice must hold keys, never row numbers,
    because a row number can move between the question and the write and
    a key cannot.
    """
    headers = _headers(sheet)
    if label_column not in headers or "variable" not in headers:
        return []
    label_at = headers[label_column]
    source_at = headers.get(SOURCE_COLUMN)
    changes: list[dict] = []
    for row in range(2, sheet.max_row + 1):
        marked = sheet.cell(row, source_at).value if source_at else None
        if not _blank(marked) and marked != "missing":
            # An earlier run already decided about this row. Deciding again
            # would relabel a proposal as raw the moment it was written.
            continue
        key = key_of(sheet, headers, row)
        label = sheet.cell(row, label_at).value
        if not _blank(label):
            changes.append({"row": row,
                            "mark": REVIEWED if marked == "missing" else RAW,
                            "label": None,
                            "key": key})
            continue
        found = lookup.get(key)
        if found is None:
            continue
        changes.append({"row": row, "mark": found[1], "label": found[0],
                        "key": key})
        if "raw_value" in headers:
            changes[-1]["raw_value"] = sheet.cell(row, headers["raw_value"]).value
    return changes


def _variable_key(sheet, headers, row) -> tuple[str, str]:
    return (_dataset_name(sheet.cell(row, headers["source_dataset"]).value)
            if "source_dataset" in headers else "",
            str(sheet.cell(row, headers["variable"]).value or ""))


def _value_key(sheet, headers, row, metadata) -> tuple[str, str, str]:
    dataset, variable = _variable_key(sheet, headers, row)
    code = (sheet.cell(row, headers["raw_value"]).value
            if "raw_value" in headers else None)
    declared = (sheet.cell(row, headers["value_kind"]).value
                if "value_kind" in headers else None)
    kind = _identity.value_kind({"value_kind": declared},
                                metadata.get((dataset, variable), {}))
    return (dataset, variable, _identity.value_key(code, kind))


def _category_lookup(book, proposals):
    """Resolve codes using this workbook's types, rejecting ambiguous aliases."""
    metadata = {}
    if PROFILE_SHEET in book.sheetnames:
        sheet = book[PROFILE_SHEET]
        headers = _headers(sheet)
        for row in range(2, sheet.max_row + 1):
            key = _variable_key(sheet, headers, row)
            if key in metadata:
                raise ValueError(f"duplicate variable identity in workbook: {key}")
            metadata[key] = {name: sheet.cell(row, column).value
                             for name, column in headers.items()}
    lookup = {}
    if VALUES_SHEET not in book.sheetnames:
        return metadata, lookup
    sheet = book[VALUES_SHEET]
    headers = _headers(sheet)
    kinds = {}
    seen = set()
    for row in range(2, sheet.max_row + 1):
        key = _value_key(sheet, headers, row, metadata)
        if key in seen:
            raise ValueError(f"duplicate category identity in workbook: {key}")
        seen.add(key)
        kind = key[2].partition(":")[0]
        if key[:2] in kinds and kinds[key[:2]] != kind:
            raise ValueError(f"conflicting category types in workbook: {key[:2]}")
        kinds[key[:2]] = kind
    for (dataset, variable, code), label in proposals["values"].items():
        kind = kinds.get((dataset, variable))
        if kind is None:
            continue
        key = (dataset, variable, _identity.value_key(code, kind))
        if key in lookup and lookup[key] != label:
            raise ValueError(f"conflicting label proposals for category: {key}")
        lookup[key] = label
    return metadata, lookup


def plan(workbook_path: Path | str, proposals: dict) -> dict:
    """What writing the proposals would do, without writing anything.

    The confirmation screen is built from this, so a person sees the real
    numbers before typing yes rather than after.
    """
    import openpyxl  # noqa: PLC0415 - only this step needs it

    path = Path(workbook_path)
    book = openpyxl.load_workbook(path)
    try:
        metadata, category_lookup = _category_lookup(book, proposals)
        result: dict[str, Any] = {"workbook": str(path), "sheets": {},
                                  "filled": 0, "marked_raw": 0,
                                  "marked_reviewed": 0, "missing": []}
        for sheet_name, label_column, key_of, lookup in (
                (PROFILE_SHEET, "variable_label", _variable_key,
                 proposals["variables"]),
                (VALUES_SHEET, "value_label",
                 lambda sheet, headers, row: _value_key(sheet, headers, row, metadata),
                 category_lookup)):
            if sheet_name not in book.sheetnames:
                result["missing"].append(sheet_name)
                continue
            changes = _plan_sheet(book[sheet_name], label_column, key_of, lookup)
            filled = [c for c in changes if c["label"] is not None]
            result["sheets"][sheet_name] = {
                "filled": len(filled),
                "sure": sum(1 for c in filled if c["mark"] == SURE),
                "unsure": sum(1 for c in filled if c["mark"] == UNSURE),
                "marked_raw": sum(c["mark"] == RAW for c in changes),
                "marked_reviewed": sum(c["mark"] == REVIEWED for c in changes),
                "changes": changes,
            }
            result["filled"] += len(filled)
            result["marked_raw"] += result["sheets"][sheet_name]["marked_raw"]
            result["marked_reviewed"] += result["sheets"][sheet_name]["marked_reviewed"]
        return result
    finally:
        book.close()


def apply(workbook_path: Path | str, proposals: dict,
          keys: Iterable[tuple] | None = None) -> dict:
    """Write the proposals into the workbook. Only blank labels are filled.

    ``keys`` narrows the write to a chosen subset. Each key is a change's
    stable key from the plan: (dataset, variable) for a variable label,
    (dataset, variable, code) for a value label. None means every
    proposal, which is the old behavior. Rows whose label came with the
    dataset are marked raw on every write, chosen subset or not, because
    the mark records a fact about the dataset and writes no label.

    The plan is recomputed here rather than passed in, so the cells are
    checked again against the file as it is NOW. A person may have opened
    the workbook and typed a label in themselves between the question and
    the answer, and theirs must win. The keys make the same guarantee for
    a chosen subset: the write is aimed by key, never by row number, so a
    row that moved cannot receive another row's label.

    The file is written through a temporary name and moved into place, so
    an interrupted write cannot leave a half-saved workbook where a
    complete one used to be.
    """
    import openpyxl  # noqa: PLC0415

    path = Path(workbook_path)
    outcome = plan(path, proposals)
    if keys is not None:
        chosen = {tuple(key) for key in keys}
        for detail in outcome["sheets"].values():
            kept = [change for change in detail["changes"]
                    if change["label"] is None or change["key"] in chosen]
            filled = [change for change in kept
                      if change["label"] is not None]
            detail["changes"] = kept
            detail["filled"] = len(filled)
            detail["sure"] = sum(1 for c in filled if c["mark"] == SURE)
            detail["unsure"] = sum(1 for c in filled if c["mark"] == UNSURE)
            detail["marked_raw"] = sum(c["mark"] == RAW for c in kept)
            detail["marked_reviewed"] = sum(c["mark"] == REVIEWED for c in kept)
        outcome["filled"] = sum(d["filled"]
                                for d in outcome["sheets"].values())
        outcome["marked_raw"] = sum(d["marked_raw"]
                                    for d in outcome["sheets"].values())
        outcome["marked_reviewed"] = sum(d["marked_reviewed"]
                                         for d in outcome["sheets"].values())
    if not (outcome["filled"] or outcome["marked_raw"] or outcome["marked_reviewed"]):
        outcome["written"] = False
        return outcome

    book = openpyxl.load_workbook(path)
    try:
        for sheet_name, label_column in ((PROFILE_SHEET, "variable_label"),
                                         (VALUES_SHEET, "value_label")):
            detail = outcome["sheets"].get(sheet_name)
            if detail is None:
                continue
            sheet = book[sheet_name]
            headers = _headers(sheet)
            source_at = headers.get(SOURCE_COLUMN)
            if source_at is None:
                source_at = (max(headers.values()) if headers else 0) + 1
                sheet.cell(1, source_at).value = SOURCE_COLUMN
            label_at = headers[label_column]
            for change in detail["changes"]:
                if change["label"] is not None:
                    cell = sheet.cell(change["row"], label_at)
                    cell.value = change["label"]
                    cell.data_type = "s"
                sheet.cell(change["row"], source_at).value = change["mark"]
        temp = path.with_name(path.name + ".part")
        book.save(temp)
    finally:
        book.close()
    temp.replace(path)
    outcome["written"] = True
    return outcome
