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

A variable label that only repeats the variable name ("Q1.03" for q1_03)
says nothing about the variable, so it counts as blank for filling
(category_labels.is_name_as_label). The profile builder marks such a
cell raw, because the text came with the dataset, and the raw mark does
not lock it. Only a proposal that is a real label fills it. The dataset
itself still holds its own text. A value label cell has no such rule
here.

Every row gets a ``label_source`` column saying where its label came from:

    raw                 the label came with the dataset
    reviewed            a person filled a previously missing label
    recovered (exact)   a checked source explicitly supplied the label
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

import hashlib
import io
import json
import importlib.util
import sys
from pathlib import Path
from typing import Any, Iterable

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import category_labels  # noqa: E402 - the name-as-label rule

# Stata's maximum variable-label length.  Keep the constraint here because
# this module is the last boundary before a reviewed edit enters the workbook.
STATA_VARIABLE_LABEL_MAX = 80
# Stay below Excel's 32,767-character cell ceiling and Stata's long value-label
# ceiling so no accepted category text can be silently truncated on save.
CATEGORY_LABEL_MAX = 32_000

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
RECOVERED = "recovered (exact)"
SURE = "proposed (sure)"
UNSURE = "proposed (unsure)"
UNKNOWN = "unknown"


# --- finding the workbook -------------------------------------------------

# The one folder where harmonization-prep writes the raw workbook, under
# the survey's Work folder: Work/harmonization-prep/varprofile/output
# (run_harmonization_prep.build_the_profiles). prep_paths.PREP_DIRNAME
# names the first folder.
PREP_WORKBOOK_PARTS = ("harmonization-prep", "varprofile", "output")


def prep_workbook_folder(survey_root: Path | str) -> Path | None:
    """The folder where harmonization-prep writes the raw workbook, or
    None when the survey folder does not exist.

    ``survey_root`` can be the survey folder, or its master or
    harmonized folder (survey_paths.survey_folder_of climbs to the
    survey folder, as prep does). The Work folder follows the GLD rule
    of prep_paths.work_folder: the Work folder of the newest *_A_GLD
    folder, else <survey>/Work. The path is not resolved, so it keeps
    the spelling of ``survey_root``.
    """
    root = _survey_folder(survey_root)
    if not root.is_dir():
        return None
    harmonized = sorted(path for path in root.iterdir()
                        if path.is_dir() and path.name.endswith("_A_GLD"))
    work = (harmonized[-1] / "Work") if harmonized else (root / "Work")
    return work.joinpath(*PREP_WORKBOOK_PARTS)


def _survey_folder(survey_root: Path | str) -> Path:
    readiness = str(Path(__file__).resolve().parent.parent / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    from survey_paths import survey_folder_of  # noqa: PLC0415

    return survey_folder_of(Path(survey_root))


def prep_workbook_path(survey_root: Path | str) -> Path | None:
    """The one raw workbook of the survey: the exact path where
    harmonization-prep writes it, or None when the survey folder does
    not exist. The file itself may be missing.

    The name comes from the build receipt of prep
    (<stub>_build.json in the same folder) when the receipt names a
    workbook file in that folder. Otherwise it is the name that prep
    computes: build_profiles.workbook_path(<prep>/varprofile,
    build_profiles.output_stub(<survey folder>)). The run never
    searches the folders, so a leftover workbook in another place is
    never read.
    """
    folder = prep_workbook_folder(survey_root)
    if folder is None:
        return None
    import build_profiles  # noqa: PLC0415 - the one naming rule of prep

    root = _survey_folder(survey_root)
    stub = build_profiles.output_stub(root.resolve())
    computed = build_profiles.workbook_path(folder.parent, stub)
    try:
        receipt = json.loads((folder / f"{stub}_build.json")
                             .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return computed
    name = receipt.get("workbook") if isinstance(receipt, dict) else None
    if (not isinstance(name, str) or not name.endswith(WORKBOOK_GLOB.lstrip("*"))
            or Path(name).name != name or "\\" in name):
        return computed
    recorded = folder / name
    try:
        if not recorded.resolve().is_relative_to(folder.resolve()):
            return computed
    except OSError:
        return computed
    return recorded


def find_workbooks(survey_root: Path | str) -> list[Path]:
    """The raw-data harmonizer workbook that harmonization-prep wrote,
    as a list with one path, or an empty list.

    The path is exact (``prep_workbook_path``): the run never searches
    the folders, so a leftover workbook in another folder, for example
    Work/harmonization-readiness from an earlier layout, is not read.
    An empty list means that prep has not built the profile for this
    survey, which is a plain skip and not a fault.
    """
    path = prep_workbook_path(survey_root)
    if path is None or not path.is_file():
        return []
    return [path]


# --- reading the proposals ------------------------------------------------

def _code(value: Any) -> str:
    """Keep the proposal's spelling until the source variable type is known."""
    return str(value)


def _dataset_name(value: Any) -> str:
    """Join on the basename, accepting reports written on either platform."""
    return str(value or "").replace("\\", "/").rsplit("/", 1)[-1]


def _read_reports(paths: Iterable[Path | str]) -> list[dict]:
    reports = []
    for path in paths:
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and _dataset_name(report.get("dataset")):
            reports.append(report)
    return reports


def _exact_source(entry: dict, field: str, *, legacy_summary: bool = True) -> str:
    """Require source evidence for this field, allowing the legacy summary."""
    source = entry.get(field)
    if legacy_summary and (source is None or source == ""):
        source = entry.get("resolved_from")
    if (not isinstance(source, str) or not source.strip()
            or source.strip().casefold() == "unknown source"):
        return ""
    return source


def load_exact_proposals(paths: Iterable[Path | str]) -> dict[str, dict]:
    """Read exact recoveries from caller-selected current completeness reports.

    The caller supplies reports from the current check. This loader does not
    discover historical reports or treat a model's certainty as exact evidence.
    """
    return load_proposals((), exact_paths=paths)


def load_proposals(paths: Iterable[Path | str], *,
                   exact_paths: Iterable[Path | str] = ()) -> dict[str, dict]:
    """Combine exact recoveries and document proposals, with exact precedence.

    Returns variables[(dataset, variable)] and values[(dataset, variable, code)]
    as (label, provenance mark). Codes remain literal until the workbook supplies
    their type. Basename collisions across either kind of report withhold both
    datasets; an exact recovery must carry source evidence for the filled field.
    Source-backed string mappings are independent of resolution_kind because
    they describe categories without resolving the separate need for encoding.
    A model report contributes variable labels only. A category label reaches
    values from an exact source alone, so an old report that still carries
    proposed_value_labels in a model bucket adds nothing.
    """
    exact_reports = _read_reports(exact_paths)
    model_reports = _read_reports(paths)
    names_seen: dict[str, set[str]] = {}
    for report in (*exact_reports, *model_reports):
        full = str(report["dataset"]).replace("\\", "/")
        names_seen.setdefault(_dataset_name(full), set()).add(full)
    collided = {name for name, full_names in names_seen.items() if len(full_names) > 1}
    variables: dict[tuple[str, str], tuple[str, str]] = {}
    values: dict[tuple[str, str, str], tuple[str, str]] = {}
    value_kinds = {}
    sources = {"variables": {}, "values": {}}

    def add_exact(bucket, key, label, source):
        if not source or not isinstance(label, str) or not label.strip():
            return
        target = variables if bucket == "variables" else values
        if key in target and target[key][0] != label:
            raise ValueError(f"conflicting exact label recoveries for {key}")
        target[key] = (label, RECOVERED)
        sources[bucket].setdefault(key, [])
        if source not in sources[bucket][key]:
            sources[bucket][key].append(source)

    for report in exact_reports:
        dataset = _dataset_name(report["dataset"])
        if dataset in collided:
            continue
        entries = report.get("variables")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = entry.get("variable")
            if not isinstance(name, str) or not name:
                continue
            string_mapping = entry.get("string_value_labels")
            string_source = _exact_source(entry, "string_labels_source", legacy_summary=False)
            if isinstance(string_mapping, dict) and string_source:
                for code, label in string_mapping.items():
                    if not isinstance(label, str) or not label.strip():
                        continue
                    key = (dataset, name, _code(code))
                    add_exact("values", key, label, string_source)
                    value_kinds[key] = "string"
            if entry.get("resolution_kind") != "exact":
                continue
            add_exact("variables", (dataset, name), entry.get("proposed_variable_label"),
                      _exact_source(entry, "variable_label_source"))
            mapping = entry.get("proposed_value_labels")
            if isinstance(mapping, dict):
                source = _exact_source(entry, "value_labels_source")
                for code, label in mapping.items():
                    add_exact("values", (dataset, name, _code(code)), label, source)

    for report in model_reports:
        dataset = _dataset_name(report["dataset"])
        if dataset in collided:
            continue
        for bucket, certainty in (("proposals_sure", SURE),
                                  ("proposals_unsure", UNSURE)):
            entries = report.get(bucket)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("variable") or "")
                if not name:
                    continue
                label = entry.get("proposed_variable_label")
                if label:
                    variables.setdefault((dataset, name), (str(label), certainty))
                # A model proposes variable labels only. The proposal schema
                # allows no category label, so a report that carries one comes
                # from a run before that rule and this function ignores it.
    return {"variables": variables, "values": values,
            "collided_datasets": sorted(collided), "exact_sources": sources,
            "value_kinds": value_kinds}


# --- the sheets -----------------------------------------------------------

def _headers(sheet) -> dict[str, int]:
    """Column name to 1-based index, from the first row."""
    return {str(cell.value): index
            for index, cell in enumerate(sheet[1], start=1)
            if cell.value is not None}


def _blank(value: Any) -> bool:
    return value is None or not str(value).strip()


def _plan_sheet(sheet, label_column: str, key_of, lookup, *,
                names_are_blank: bool = False) -> list[dict]:
    """What would change in one sheet. Reads only, writes nothing.

    Every change carries the row's stable key: (dataset, variable) for a
    variable label, (dataset, variable, code) for a value label. A caller
    that offers a per-proposal choice must hold keys, never row numbers,
    because a row number can move between the question and the write and
    a key cannot.

    ``names_are_blank`` is True for the variable labels. Then a label
    that only repeats the variable name is open for a real proposal,
    also when its row is marked raw or missing. Without a real proposal
    the row is handled as before.
    """
    headers = _headers(sheet)
    if label_column not in headers or "variable" not in headers:
        return []
    label_at = headers[label_column]
    source_at = headers.get(SOURCE_COLUMN)
    review_at = headers.get("label_review_status")
    changes: list[dict] = []
    for row in range(2, sheet.max_row + 1):
        review_status = sheet.cell(row, review_at).value if review_at else None
        if str(review_status or "").strip().casefold() == "rejected":
            # A rejection is an explicit, text-free decision.  It must block
            # every later questionnaire, exact-source, and legacy proposal in
            # the same way that a filled label blocks them.
            continue
        marked = sheet.cell(row, source_at).value if source_at else None
        label = sheet.cell(row, label_at).value
        repeats_name = bool(names_are_blank and not _blank(label)
                            and category_labels.is_name_as_label(
                                sheet.cell(row, headers["variable"]).value,
                                label))
        if (not _blank(marked) and marked != "missing"
                and not (repeats_name and marked in {RAW, UNKNOWN})):
            # An earlier run already decided about this row. Deciding again
            # would relabel a proposal as raw the moment it was written.
            continue
        key = key_of(sheet, headers, row)
        found = lookup.get(key) if (_blank(label) or repeats_name) else None
        if repeats_name and found is not None \
                and not category_labels.is_real_variable_label(key[1], found[0]):
            # A proposal that only repeats the name is no better.
            found = None
        if not _blank(label) and found is None:
            if marked not in {RAW, UNKNOWN}:
                changes.append({"row": row,
                                "mark": (REVIEWED if marked == "missing"
                                         else UNKNOWN),
                                "label": None,
                                "key": key})
            continue
        if found is None:
            continue
        if (not names_are_blank
                and len(str(found[0])) > CATEGORY_LABEL_MAX):
            raise ValueError(
                f"a category label exceeds {CATEGORY_LABEL_MAX} characters"
            )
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
        declared = proposals.get("value_kinds", {}).get((dataset, variable, code))
        if declared is not None and declared != kind:
            raise ValueError(f"label source type {declared!r} conflicts with workbook category type {kind!r}: "
                             f"{(dataset, variable, code)}")
        key = (dataset, variable, _identity.value_key(code, kind))
        if key in lookup and lookup[key] != label:
            previous = lookup[key]
            if previous[1] == RECOVERED and label[1] != RECOVERED:
                continue
            if previous[1] != RECOVERED and label[1] == RECOVERED:
                lookup[key] = label
                continue
            raise ValueError(f"conflicting label proposals for category: {key}")
        lookup[key] = label
    return metadata, lookup


def _plan_open_workbook(book, path: Path, proposals: dict) -> dict:
    """Plan against the exact open workbook instance a caller supplies."""
    metadata, category_lookup = _category_lookup(book, proposals)
    result: dict[str, Any] = {"workbook": str(path), "sheets": {},
                              "filled": 0, "marked_raw": 0,
                              "marked_reviewed": 0,
                              "marked_unknown": 0,
                              "recovered_exact": 0,
                              "missing": []}
    for sheet_name, label_column, key_of, lookup in (
            (PROFILE_SHEET, "variable_label", _variable_key,
             proposals["variables"]),
            (VALUES_SHEET, "value_label",
             lambda sheet, headers, row: _value_key(sheet, headers, row, metadata),
             category_lookup)):
        if sheet_name not in book.sheetnames:
            result["missing"].append(sheet_name)
            continue
        changes = _plan_sheet(book[sheet_name], label_column, key_of, lookup,
                              names_are_blank=sheet_name == PROFILE_SHEET)
        filled = [c for c in changes if c["label"] is not None]
        result["sheets"][sheet_name] = {
            "filled": len(filled),
            "sure": sum(1 for c in filled if c["mark"] == SURE),
            "unsure": sum(1 for c in filled if c["mark"] == UNSURE),
            "recovered_exact": sum(c["mark"] == RECOVERED for c in filled),
            "marked_raw": sum(c["mark"] == RAW for c in changes),
            "marked_reviewed": sum(c["mark"] == REVIEWED for c in changes),
            "marked_unknown": sum(c["mark"] == UNKNOWN for c in changes),
            "changes": changes,
        }
        result["filled"] += len(filled)
        result["recovered_exact"] += result["sheets"][sheet_name]["recovered_exact"]
        result["marked_raw"] += result["sheets"][sheet_name]["marked_raw"]
        result["marked_reviewed"] += result["sheets"][sheet_name]["marked_reviewed"]
        result["marked_unknown"] += result["sheets"][sheet_name]["marked_unknown"]
    return result


def plan(workbook_path: Path | str, proposals: dict) -> dict:
    """What writing the proposals would do, without writing anything.

    The confirmation screen is built from this, so a person sees the real
    numbers before typing yes rather than after.
    """
    import openpyxl  # noqa: PLC0415 - only this step needs it

    path = Path(workbook_path)
    book = openpyxl.load_workbook(path)
    try:
        return _plan_open_workbook(book, path, proposals)
    finally:
        book.close()


def _file_fingerprint(path: Path) -> str:
    """SHA-256 of a workbook at the instant it is about to be replaced."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apply(workbook_path: Path | str, proposals: dict,
          keys: Iterable[tuple] | None = None) -> dict:
    """Write the proposals into the workbook. Only blank labels are filled,
    and a variable label that only repeats the name counts as blank.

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
            detail["recovered_exact"] = sum(c["mark"] == RECOVERED for c in filled)
            detail["marked_raw"] = sum(c["mark"] == RAW for c in kept)
            detail["marked_reviewed"] = sum(c["mark"] == REVIEWED for c in kept)
            detail["marked_unknown"] = sum(c["mark"] == UNKNOWN for c in kept)
        outcome["filled"] = sum(d["filled"]
                                for d in outcome["sheets"].values())
        outcome["recovered_exact"] = sum(d["recovered_exact"]
                                         for d in outcome["sheets"].values())
        outcome["marked_raw"] = sum(d["marked_raw"]
                                    for d in outcome["sheets"].values())
        outcome["marked_reviewed"] = sum(d["marked_reviewed"]
                                          for d in outcome["sheets"].values())
        outcome["marked_unknown"] = sum(d["marked_unknown"]
                                         for d in outcome["sheets"].values())
    if not (outcome["filled"] or outcome["marked_raw"]
            or outcome["marked_reviewed"] or outcome["marked_unknown"]):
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


def apply_review_decisions(workbook_path: Path | str, proposals: dict,
                           decisions: Iterable[dict]) -> dict:
    """Apply explicit accept/edit/reject decisions to the review workbook.

    ``decisions`` are keyed by the stable keys returned by :func:`plan`.
    Accepted labels keep their proposal provenance, edited labels become
    ``reviewed``, and rejected blank cells receive a text-free
    ``label_review_status`` tombstone. Deferred proposals are omitted.

    The raw datasets are never opened. The plan and write use the same
    in-memory workbook snapshot, so a row number from an earlier screen can
    never target a different label. Its file fingerprint is checked again
    immediately before replacement, preserving any concurrent human edit.
    """
    import openpyxl  # noqa: PLC0415 - only this step needs it

    normalized: dict[tuple, dict] = {}
    for raw in decisions:
        if not isinstance(raw, dict):
            raise ValueError("a label review decision is not an object")
        key_value = raw.get("key")
        if (not isinstance(key_value, (tuple, list))
                or len(key_value) not in {2, 3}):
            raise ValueError("a label review decision has no stable key")
        key = tuple(key_value)
        action = raw.get("action")
        if action not in {"accept", "edit", "reject", "defer"}:
            raise ValueError(f"unknown label review action: {action!r}")
        if key in normalized:
            raise ValueError(f"duplicate label review decision: {key}")
        label = raw.get("label")
        if action == "edit" and (not isinstance(label, str)
                                  or not label.strip()):
            raise ValueError("an edited label must contain text")
        normalized[key] = {"action": action,
                           "label": label.strip() if isinstance(label, str)
                           else None}

    path = Path(workbook_path)
    snapshot = path.read_bytes()
    snapshot_fingerprint = hashlib.sha256(snapshot).hexdigest()
    book = openpyxl.load_workbook(io.BytesIO(snapshot))
    try:
        outcome = _plan_open_workbook(book, path, proposals)
        available = {
            tuple(change["key"])
            for detail in outcome["sheets"].values()
            for change in detail.get("changes", [])
            if change.get("label") is not None
        }
        unknown = sorted(key for key, decision in normalized.items()
                         if decision["action"] != "defer" and key not in available)
        if unknown:
            raise ValueError(
                f"label review decision no longer matches the workbook: {unknown[0]}"
            )

        changes_by_key = {
            tuple(change["key"]): change
            for detail in outcome["sheets"].values()
            for change in detail.get("changes", [])
            if change.get("label") is not None
        }
        for key, decision in normalized.items():
            if decision["action"] not in {"accept", "edit"}:
                continue
            text = (decision["label"] if decision["action"] == "edit"
                    else str(changes_by_key[key]["label"]))
            if len(key) == 2:
                if (decision["action"] == "edit"
                        and len(text) > STATA_VARIABLE_LABEL_MAX):
                    raise ValueError(
                        "an edited variable label exceeds "
                        f"{STATA_VARIABLE_LABEL_MAX} characters"
                    )
                if (decision["action"] == "edit"
                        and not category_labels.is_real_variable_label(
                            key[1], text)):
                    raise ValueError(
                        "an edited variable label must describe the variable"
                    )
            else:
                if len(text) > CATEGORY_LABEL_MAX:
                    raise ValueError(
                        "a category label exceeds "
                        f"{CATEGORY_LABEL_MAX} characters"
                    )
                raw_value = changes_by_key[key].get("raw_value")
                if (decision["action"] == "edit"
                        and category_labels.is_value_as_label(raw_value, text)):
                    raise ValueError(
                        "an edited category label must not repeat its raw code"
                    )
    except Exception:
        book.close()
        raise

    accepted = edited = rejected = 0
    temp = path.with_name(path.name + ".part")
    written_fingerprint = None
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
                headers[SOURCE_COLUMN] = source_at
            review_at = headers.get("label_review_status")
            if review_at is None:
                review_at = max(headers.values()) + 1
                sheet.cell(1, review_at).value = "label_review_status"
                headers["label_review_status"] = review_at
            label_at = headers[label_column]
            for change in detail.get("changes", []):
                if change.get("label") is None:
                    continue
                key = tuple(change["key"])
                decision = normalized.get(key, {"action": "defer", "label": None})
                action = decision["action"]
                if action == "defer":
                    continue
                if action == "reject":
                    sheet.cell(change["row"], review_at).value = "rejected"
                    rejected += 1
                    continue
                text = (decision["label"] if action == "edit"
                        else change["label"])
                cell = sheet.cell(change["row"], label_at)
                cell.value = text
                cell.data_type = "s"
                sheet.cell(change["row"], source_at).value = (
                    REVIEWED if action == "edit" else change["mark"]
                )
                sheet.cell(change["row"], review_at).value = "approved"
                if action == "edit":
                    edited += 1
                else:
                    accepted += 1
        if not (accepted or edited or rejected):
            return {**outcome, "written": False, "accepted": 0,
                    "edited": 0, "rejected": 0, "deferred": len(normalized)}
        book.save(temp)
        written_fingerprint = _file_fingerprint(temp)
    finally:
        book.close()
    try:
        current_fingerprint = _file_fingerprint(path)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    if current_fingerprint != snapshot_fingerprint:
        temp.unlink(missing_ok=True)
        raise ValueError("workbook changed while label decisions were being applied")
    temp.replace(path)
    return {**outcome, "written": True, "accepted": accepted,
            "edited": edited, "rejected": rejected,
            "workbook_sha256": written_fingerprint,
            "deferred": sum(1 for item in normalized.values()
                            if item["action"] == "defer")}


# The marks of a label the workbook carries because a person accepted it
# in harmonization-prep: a human-reviewed entry, exact recovery, or a model's
# proposal that the person explicitly accepted.
ACCEPTED_MARKS = (REVIEWED, RECOVERED, SURE, UNSURE)


def accepted_labels(workbook_path: Path | str) -> list[tuple[str, str, str, str]]:
    """(dataset, variable, label, mark) of every accepted variable label.

    Read from the raw_variable_profile sheet: each row whose label_source
    is reviewed, recovered (exact), proposed (sure) or proposed (unsure) and whose
    label cell is filled. The order is the sheet's. harmonization-prep
    writes these into variable_labels.do after the workbook write, so the
    do-file holds the same labels the workbook holds. Nothing is written.
    """
    import openpyxl  # noqa: PLC0415 - only this step needs it

    book = openpyxl.load_workbook(Path(workbook_path), read_only=True)
    try:
        if PROFILE_SHEET not in book.sheetnames:
            return []
        rows = book[PROFILE_SHEET].iter_rows(values_only=True)
        head = next(rows, None) or ()
        at = {str(name): index for index, name in enumerate(head)
              if name is not None}
        needed = ("variable", "variable_label", SOURCE_COLUMN)
        if any(name not in at for name in needed):
            return []
        found = []
        for row in rows:
            mark = row[at[SOURCE_COLUMN]] if at[SOURCE_COLUMN] < len(row) else None
            label = row[at["variable_label"]] if at["variable_label"] < len(row) else None
            variable = str(row[at["variable"]] or "")
            if mark not in ACCEPTED_MARKS or _blank(label):
                continue
            # Human edits enter through a stricter boundary and must remain
            # descriptive.  Preserve historical SURE/UNSURE/RECOVERED rows,
            # including old labels such as ``sex`` -> ``Sex`` whose semantics
            # predate that review rule.
            if (mark == REVIEWED
                    and not category_labels.is_real_variable_label(
                        variable, label)):
                continue
            dataset = (_dataset_name(row[at["source_dataset"]])
                       if "source_dataset" in at else "")
            found.append((dataset, variable, str(label), str(mark)))
        return found
    finally:
        book.close()
