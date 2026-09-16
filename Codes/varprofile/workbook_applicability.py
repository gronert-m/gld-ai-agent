"""Write applicability acceptances into the harmonizer workbook.

The applicability pass decides, per GLD concept, which raw variable
supplies it. This module writes those acceptances into the workbook the
variable profiler builds. It touches three review columns on the
``raw_variable_profile`` sheet:

    harmonizer_review_status
    selected_gld_target
    harmonizer_note

THE RULE THAT GOVERNS EVERY WRITE: a human decision is never
overwritten. The pass touches a row only when harmonizer_review_status
is blank, "not_reviewed", "machine_proposed", or "needs_review". Every
other status is a person's decision, and the row stays as it is.

Two of the four fillable statuses need care:

* "needs_review" is machine-set by a workbook refresh
  (build_harmonizer_workbook.py sets it when the source changed under an
  old review). The pass may fill such a row, but the new note must keep
  the sentence "a data refresh flagged this row". The old row content
  survives in the workbook's review_archive sheet.
* A blank or "not_reviewed" status beside a non-blank target or note
  means a person typed into the row without setting the status. The pass
  skips that row and reports it, because a write would erase the text.

Every write sets harmonizer_review_status to "machine_proposed", so a
later run can recognize its own work and replace it. The note carries
the guard line "accepted <var> as first match; also plausible, not
examined: <names>", so a reviewer sees what the pass did not examine.

The module reads the acceptance entries as plain dicts. It does not
import the applicability pass, so the two files build independently.
An acceptance entry carries:

    concept        the GLD concept (variable) name the row supplies
    dataset        the source dataset file name or path
    variable       the primary raw variable name
    also_plausible later candidate names the pass did not examine
    companions     raw variables that travel with the primary, optional
    certainty      "sure" or "unsure", optional

The write is idempotent. A second run with the same acceptances leaves
the workbook byte-identical in content, and the refresh flag sentence
survives the rewrite of a machine-written note.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

PROFILE_SHEET = "raw_variable_profile"
STATUS_COLUMN = "harmonizer_review_status"
TARGET_COLUMN = "selected_gld_target"
NOTE_COLUMN = "harmonizer_note"

MACHINE_PROPOSED = "machine_proposed"
FILLABLE_STATUSES = ("", "not_reviewed", "machine_proposed", "needs_review")
REFRESH_FLAG = "a data refresh flagged this row"


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _dataset_name(value: Any) -> str:
    """Join on the basename, accepting reports written on either platform."""
    return str(value or "").replace("\\", "/").rsplit("/", 1)[-1]


def guard_line(variable: str, also_plausible: Iterable[str] = ()) -> str:
    """The disclosure sentence for one acceptance.

    The pass accepts the first satisfying variable and stops. The later
    candidates were never examined, and the note must say so.
    """
    names = [str(name) for name in also_plausible if _text(name)]
    line = f"accepted {variable} as first match"
    if names:
        line += "; also plausible, not examined: " + ", ".join(names)
    return line


def build_note(acceptance: dict, *, keep_refresh_flag: bool = False) -> str:
    """The full note for one acceptance, guard line included."""
    parts = []
    if keep_refresh_flag:
        parts.append(REFRESH_FLAG)
    parts.append(guard_line(acceptance["variable"],
                            acceptance.get("also_plausible") or ()))
    if _text(acceptance.get("certainty")) == "unsure":
        parts.append("the model marked this acceptance unsure")
    companions = [str(name) for name in (acceptance.get("companions") or ())
                  if _text(name)]
    if companions:
        parts.append("companions: " + ", ".join(companions))
    return ". ".join(parts)


def load_acceptances(source: Path | str | dict) -> list[dict]:
    """Read acceptance entries from variable_applicability.json.

    ``source`` is the report path or the already-parsed dict. The loader
    accepts three shapes: a top-level "acceptances" list, a "datasets"
    list whose groups carry per-dataset acceptances, and a "concepts"
    list whose entries carry an "acceptance" object. The key name
    "acceptance" is the one variable_applicability.py writes; an open
    concept carries None there, and the loader skips it. An entry
    without a concept, dataset, and variable is dropped.
    """
    if isinstance(source, dict):
        report = source
    else:
        report = json.loads(Path(source).read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        return []
    raw: list[dict] = []
    top = report.get("acceptances")
    if isinstance(top, list):
        raw.extend(entry for entry in top if isinstance(entry, dict))
    for group in report.get("datasets") or ():
        if not isinstance(group, dict):
            continue
        for entry in group.get("acceptances") or ():
            if isinstance(entry, dict):
                raw.append({"dataset": group.get("dataset"), **entry})
    for group in report.get("concepts") or ():
        if not isinstance(group, dict):
            continue
        entry = group.get("acceptance")
        if isinstance(entry, dict):
            raw.append({"concept": group.get("concept"), **entry})
    return [entry for entry in raw
            if _text(entry.get("concept")) and _text(entry.get("dataset"))
            and _text(entry.get("variable"))]


def _headers(sheet) -> dict[str, int]:
    """Column name to 1-based index, from the first row."""
    return {str(cell.value): index
            for index, cell in enumerate(sheet[1], start=1)
            if cell.value is not None}


def _acceptances_by_row(acceptances: list[dict]) -> tuple[dict, list[dict]]:
    """Index the acceptances by (dataset basename, variable).

    The applicability pass lets several concepts claim one variable and
    records the conflict. One workbook cell holds one target, so the
    first acceptance in list order wins the row. The later claims come
    back as conflicts, and the caller reports them.
    """
    by_key: dict[tuple[str, str], dict] = {}
    conflicts: list[dict] = []
    for acceptance in acceptances:
        key = (_dataset_name(acceptance["dataset"]),
               str(acceptance["variable"]))
        held = by_key.get(key)
        if held is None:
            by_key[key] = acceptance
        elif _text(held.get("concept")) != _text(acceptance.get("concept")):
            conflicts.append({"dataset": key[0], "variable": key[1],
                              "written": held["concept"],
                              "skipped": acceptance["concept"]})
    return by_key, conflicts


def plan(workbook_path: Path | str, acceptances: list[dict]) -> dict:
    """What writing the acceptances would do, without writing anything.

    Each change carries the row's stable key (dataset, variable), never
    only a row number, so a caller that asks a person first can aim the
    later write at the same row even if rows moved.
    """
    import openpyxl  # noqa: PLC0415 - only this step needs it

    path = Path(workbook_path)
    by_key, conflicts = _acceptances_by_row(list(acceptances))
    result: dict[str, Any] = {
        "workbook": str(path), "changes": [], "conflicts": conflicts,
        "kept_human": [], "skipped_inconsistent": [], "unmatched": [],
        "filled_blank": 0, "filled_not_reviewed": 0,
        "replaced_machine": 0, "filled_needs_review": 0,
        "missing_sheet": False,
    }
    book = openpyxl.load_workbook(path)
    try:
        if PROFILE_SHEET not in book.sheetnames:
            result["missing_sheet"] = True
            return result
        sheet = book[PROFILE_SHEET]
        headers = _headers(sheet)
        for column in ("source_dataset", "variable", STATUS_COLUMN,
                       TARGET_COLUMN, NOTE_COLUMN):
            if column not in headers:
                raise ValueError(f"the workbook lacks the column {column!r}")
        matched = set()
        seen_rows = set()
        for row in range(2, sheet.max_row + 1):
            key = (_dataset_name(sheet.cell(row, headers["source_dataset"]).value),
                   _text(sheet.cell(row, headers["variable"]).value))
            if not key[1]:
                continue
            if key in seen_rows:
                raise ValueError(f"duplicate variable identity in workbook: {key}")
            seen_rows.add(key)
            acceptance = by_key.get(key)
            if acceptance is None:
                continue
            matched.add(key)
            status = _text(sheet.cell(row, headers[STATUS_COLUMN]).value)
            target = _text(sheet.cell(row, headers[TARGET_COLUMN]).value)
            note = _text(sheet.cell(row, headers[NOTE_COLUMN]).value)
            if status.casefold() not in FILLABLE_STATUSES:
                result["kept_human"].append(
                    {"key": key, "status": status,
                     "concept": acceptance["concept"]})
                continue
            if status.casefold() in ("", "not_reviewed") and (target or note):
                # A person typed into the row without setting the status.
                # A write here would erase that text.
                result["skipped_inconsistent"].append(
                    {"key": key, "status": status, "target": target,
                     "note": note, "concept": acceptance["concept"]})
                continue
            keep_flag = (status.casefold() == "needs_review"
                         or REFRESH_FLAG in note)
            change = {
                "row": row, "key": key, "status_before": status,
                "concept": acceptance["concept"],
                "status": MACHINE_PROPOSED,
                "target": str(acceptance["concept"]),
                "note": build_note(acceptance, keep_refresh_flag=keep_flag),
            }
            result["changes"].append(change)
            if not status:
                result["filled_blank"] += 1
            elif status.casefold() == "not_reviewed":
                result["filled_not_reviewed"] += 1
            elif status.casefold() == "needs_review":
                result["filled_needs_review"] += 1
            else:
                result["replaced_machine"] += 1
        result["unmatched"] = [
            {"dataset": dataset, "variable": variable,
             "concept": by_key[(dataset, variable)]["concept"]}
            for dataset, variable in sorted(by_key.keys() - matched)]
        return result
    finally:
        book.close()


def apply(workbook_path: Path | str, acceptances: list[dict]) -> dict:
    """Write the acceptances into the workbook and return the outcome.

    The plan is recomputed here rather than passed in, so the cells are
    checked again against the file as it is now. A person may have typed
    a decision between the plan and the write, and theirs must win.

    The file is written through a temporary name and moved into place,
    so an interrupted write cannot leave a half-saved workbook where a
    complete one used to be.
    """
    import openpyxl  # noqa: PLC0415

    path = Path(workbook_path)
    outcome = plan(path, acceptances)
    outcome["written"] = False
    if outcome["missing_sheet"] or not outcome["changes"]:
        return outcome
    book = openpyxl.load_workbook(path)
    try:
        sheet = book[PROFILE_SHEET]
        headers = _headers(sheet)
        for change in outcome["changes"]:
            for column, value in ((STATUS_COLUMN, change["status"]),
                                  (TARGET_COLUMN, change["target"]),
                                  (NOTE_COLUMN, change["note"])):
                cell = sheet.cell(change["row"], headers[column])
                cell.value = value
                cell.data_type = "s"
        temp = path.with_name(path.name + ".part")
        book.save(temp)
    finally:
        book.close()
    temp.replace(path)
    outcome["written"] = True
    return outcome
