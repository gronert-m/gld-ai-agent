"""Read an auditable label overlay without changing workbooks or raw data.

Exact dataset, variable and typed category identities are required. Model-facing
lookups expose labels, their provenance, and an allow-list of aggregate profile
counts; they never expose review notes, formula expressions, or unlabelled
category observations.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any

import workbook_labels

REJECTED = {"rejected", "reject", "excluded", "invalid"}
APPROVED = {"approved", "accepted", "reviewed", "confirmed"}
TRUSTED_SOURCES = {"raw", "reviewed", "recovered (exact)"}
SAFE_PROFILE_FIELDS = {
    "display_format", "value_label_name", "total_obs", "nonmissing",
    "missing", "distinct_nonmissing", "rule_based_type",
    "classification_reason", "review_flag",
}


def _fingerprint(path: Path) -> dict:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"sha256": digest.hexdigest(), "size": path.stat().st_size}


def _snapshot_hash(snapshot: dict) -> str:
    payload = {key: snapshot.get(key) for key in ("status", "fingerprint", "entries", "issues")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def metadata_reference(snapshot: dict | None) -> dict:
    """A stable audit reference; do not disclose machine-specific paths."""
    snapshot = snapshot or {}
    return {"status": snapshot.get("status", "missing"),
            "workbook": Path(snapshot["path"]).name if snapshot.get("path") else None,
            "fingerprint": deepcopy(snapshot.get("fingerprint")),
            "snapshot_sha256": snapshot.get("snapshot_sha256")}


class WorkbookBlocked(ValueError):
    """The label workbook blocks the run. The text of the error is the
    value-free reason that the run records. ``lines`` are the plain
    sentences for the screen: the problem, the workbook file names and
    the action (``blocked_lines``)."""

    def __init__(self, message: str, lines: list[str]) -> None:
        super().__init__(message)
        self.lines = list(lines)


# The words for the folder of the workbook on the screen, with the path
# separator of the machine (a backslash on Windows).
PREP_FOLDER_WORDS = str(Path("Work", "harmonization-prep", "varprofile",
                             "output"))

def _excel_lock(path: Path) -> bool:
    """True when Excel holds the workbook open: its lock file
    "~$<name>" is in the same folder. Excel shortens a long name in the
    lock file, so the end of the name also counts."""
    try:
        for other in path.parent.iterdir():
            name = other.name
            if name.startswith("~$") and name != "~$" and (
                    name[2:] == path.name or path.name.endswith(name[2:])):
                return True
    except OSError:
        return False
    return False


def blocked_lines(snapshot: dict) -> list[str]:
    """The plain sentences for a blocked workbook: what is wrong, the
    file name of the workbook and the action. The lines name files
    only, never a cell value."""
    issue = str((snapshot.get("issues") or [""])[0])
    path = Path(str(snapshot["path"])) if snapshot.get("path") else None
    name = path.name if path else "the label workbook"
    again = "Then run the same command again."
    without = ("Without it, the run uses the labels of the datasets.")
    # The run reads one exact path (workbook_labels.prep_workbook_path),
    # so two workbooks cannot block it, and that case has no sentence.
    if snapshot.get("locked"):
        return [f"The label workbook {name} could not be read. It may be "
                "open in Excel.",
                "Close it, then run the same command again."]
    if issue.startswith("explicit"):
        return ["The workbook that --workbook names is missing, or it is "
                "not a raw label workbook of harmonization-prep.",
                "Give the path of the workbook in " + PREP_FOLDER_WORDS
                + ". " + again]
    reasons = (
        ("formula", f"The label workbook {name} has a formula in a cell "
                    "that the run reads.",
         "Replace each formula in the label columns with its value, and "
         "save the workbook."),
        ("duplicate variable", f"The label workbook {name} lists one "
                               "variable two times.",
         "Delete the extra row, and save the workbook."),
        ("duplicate category", f"The label workbook {name} lists one "
                               "category two times.",
         "Delete the extra row, and save the workbook."),
        ("duplicate metadata column", f"The label workbook {name} has "
                                      "one column two times.",
         "Delete the extra column, and save the workbook."),
        ("required label identity columns", f"The label workbook {name} "
                                            "has no column that the run "
                                            "needs.",
         "Build the workbook again with harmonization-prep."),
        ("raw variable profile sheet", f"The label workbook {name} has no "
                                       "sheet raw_variable_profile.",
         "Build the workbook again with harmonization-prep."),
        ("category identity", f"The label workbook {name} has a category "
                              "row for a variable that it does not list.",
         "Add the variable row, or delete the category row, and save the "
         "workbook."),
        ("workbook has an invalid", f"The label workbook {name} has a row "
                                    "with no dataset or variable name.",
         "Fill in the names, or delete the row, and save the workbook."),
        ("workbook labels must be text", f"The label workbook {name} has a "
                                         "label that is not text.",
         "Write each label as text, and save the workbook."),
        ("workbook profile counts", f"The label workbook {name} has a "
                                    "count that is not a whole number.",
         "Correct the count, and save the workbook."),
        ("label workbook changed", f"The label workbook {name} changed "
                                   "while the run read it.",
         "Close it in Excel if it is open."),
    )
    for head, problem, action in reasons:
        if issue.startswith(head):
            return [problem, f"{action} {again}",
                    f"Or move it out of {PREP_FOLDER_WORDS}. {without}"]
    return [f"The label workbook {name} could not be read.",
            "Close it if it is open in Excel, and check that "
            "harmonization-prep built it. " + again,
            f"Or move it out of {PREP_FOLDER_WORDS}. {without}"]


def assert_unchanged(snapshot: dict) -> None:
    if snapshot.get("snapshot_sha256") != _snapshot_hash(snapshot):
        raise ValueError("workbook metadata snapshot changed after it was read")
    if snapshot.get("status") == "blocked":
        raise WorkbookBlocked(
            "workbook label metadata is blocked; resolve its reported issues",
            blocked_lines(snapshot))
    if snapshot.get("status") == "ready":
        try:
            current = _fingerprint(Path(snapshot["path"]))
        except OSError:
            raise ValueError("label workbook is no longer readable") from None
        if current != snapshot["fingerprint"]:
            raise ValueError("label workbook changed after the metadata snapshot was read")


def _value(cell) -> Any:
    if cell.data_type == "f":
        raise ValueError("formula cells cannot supply label metadata")
    return cell.value


def _rows(sheet, required: set[str], optional: set[str]):
    headers = {}
    for index, cell in enumerate(next(sheet.iter_rows()), start=0):
        if cell.data_type == "f":
            raise ValueError("formula header cannot identify label metadata")
        if cell.value in required | optional:
            if cell.value in headers:
                raise ValueError("duplicate metadata column in workbook")
            headers[cell.value] = index
    if required - headers.keys():
        raise ValueError("required label identity columns are missing from workbook")
    for cells in sheet.iter_rows(min_row=2):
        row = {name: _value(cells[index]) for name, index in headers.items()}
        if any(value is not None for value in row.values()):
            yield row


def _identity(row: dict) -> tuple[str, str]:
    key = (row.get("source_dataset"), row.get("variable"))
    if any(not isinstance(value, str) or not value or any(ord(c) < 32 for c in value) for value in key):
        raise ValueError("workbook has an invalid dataset or variable identity")
    return key


def _label(row: dict, field: str) -> dict:
    label = row.get(field)
    if label is not None and not isinstance(label, str):
        raise ValueError("workbook labels must be text")
    had_label = bool(label and label.strip())
    source = str(row.get("label_source") or "unknown").strip()
    explicit_review = str(row.get("label_review_status") or row.get("review_status") or "").strip()
    review = explicit_review or str(row.get("harmonizer_review_status") or "").strip()
    # ``harmonizer_review_status`` approves or rejects a proposed GLD target,
    # not the text in this label cell.  Keep that status available to the
    # existing mapping UI, but only a label-specific review column (or an
    # explicit rejected source mark) may suppress a label.
    rejected = (explicit_review.casefold() in REJECTED
                or source.casefold() in REJECTED)
    label = label.strip() if label and not rejected else None
    # Approval of a GLD target is not evidence that its proposed label is right.
    uncertain = bool(label and explicit_review.casefold() not in APPROVED
                     and (source.casefold() not in TRUSTED_SOURCES
                          or explicit_review.casefold() in {"needs_review", "unsure", "uncertain"}))
    return {"label": label, "label_source": source,
            "review_status": review,
            "explicit_label_review_status": explicit_review,
            "uncertain": uncertain, "rejected": rejected,
            "had_label": had_label}


def _count(value: Any, field: str) -> int | None:
    """Normalize safe workbook counts without exposing cell-level values."""
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError("workbook profile counts must be nonnegative integers")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("workbook profile counts must be nonnegative integers") from None
    if not number.is_integer() or number < 0:
        raise ValueError("workbook profile counts must be nonnegative integers")
    return int(number)


def _is_raw_workbook(path: Path) -> bool:
    return (path.is_file() and not path.name.startswith("~$")
            and path.name.endswith(workbook_labels.WORKBOOK_GLOB.lstrip("*"))
            and "assembled-varprofile" not in {p.casefold() for p in path.parts})


def load_metadata(survey: Path | str, workbook_path: Path | str | None = None,
                  output_roots=()) -> dict:
    """Capture one raw workbook, rejecting malformed identities.

    With no explicit workbook, the workbook is the one exact path where
    harmonization-prep writes it (workbook_labels.prep_workbook_path). A
    missing file means "use the dataset labels only".

    output_roots may contain the durable and active short output roots. When
    the exact path lies under the durable root, it is read through the active
    short path. An explicit workbook may live elsewhere, but must be a raw
    profiler book.
    """
    import openpyxl

    snapshot = {"status": "missing", "path": None, "fingerprint": None,
                "entries": [], "issues": []}
    book = None
    try:
        roots = tuple(Path(root) for root in output_roots)
        def active_path(path):
            if len(roots) == 2 and path.is_relative_to(roots[0]):
                short = roots[1] / path.relative_to(roots[0])
                if short.is_file():
                    return short
            return path
        if workbook_path is not None:
            candidates = [active_path(Path(workbook_path))]
            if (not candidates[0].is_file() or candidates[0].suffix.lower() != ".xlsx"
                    or "assembled-varprofile" in {part.casefold() for part in candidates[0].parts}):
                raise ValueError("explicit raw label workbook is missing or is not a raw profiler workbook")
        else:
            # The one exact path where harmonization-prep writes the
            # workbook (the owner's rule of 2026-09-25). The run never
            # searches the folders, so a leftover workbook elsewhere, or a
            # second workbook beside it, is never read.
            exact = workbook_labels.prep_workbook_path(survey)
            candidates = [active_path(exact)] if exact is not None else []
            candidates = [path for path in candidates if _is_raw_workbook(path)]
        unique = {}
        for path in candidates:
            path = active_path(path)
            unique[path.resolve()] = path.absolute()
        if not unique:
            snapshot["issues"].append("No raw label workbook was found; use dataset labels only.")
        else:
            path = next(iter(unique.values()))
            # The path comes first, so a read that fails can still name
            # the workbook on the screen.
            snapshot["path"] = str(path)
            before = _fingerprint(path)
            snapshot["fingerprint"] = before
            book = openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
            if workbook_labels.PROFILE_SHEET not in book:
                raise ValueError("raw variable profile sheet is missing from workbook")
            entries = {}
            optional = ({"label_source", "label_review_status", "review_status",
                         "harmonizer_review_status"} | SAFE_PROFILE_FIELDS)
            for row in _rows(book[workbook_labels.PROFILE_SHEET],
                             {"source_dataset", "variable", "variable_label", "storage_type"}, optional):
                key = _identity(row)
                if key in entries:
                    raise ValueError("duplicate variable identity in workbook")
                label = _label(row, "variable_label")
                profile = {
                    "display_format": str(row.get("display_format") or ""),
                    "value_label_name": str(row.get("value_label_name") or ""),
                    "total_obs": _count(row.get("total_obs"), "total_obs"),
                    "nonmissing": _count(row.get("nonmissing"), "nonmissing"),
                    "missing": _count(row.get("missing"), "missing"),
                    "distinct_nonmissing": _count(
                        row.get("distinct_nonmissing"), "distinct_nonmissing"),
                    "rule_based_type": str(row.get("rule_based_type") or ""),
                    "classification_reason": str(
                        row.get("classification_reason") or ""),
                    "review_flag": str(row.get("review_flag") or ""),
                }
                entries[key] = {"dataset": key[0], "variable": key[1],
                                "storage_type": str(row["storage_type"] or ""),
                                "variable_label": label.pop("label"), **label,
                                **profile, "categories": [], "issues": []}
            if workbook_labels.VALUES_SHEET in book:
                seen = set()
                for row in _rows(book[workbook_labels.VALUES_SHEET],
                                 {"source_dataset", "variable", "raw_value", "value_label"},
                                 optional | {"value_kind"}):
                    key = _identity(row)
                    if key not in entries:
                        raise ValueError("category identity has no matching variable profile")
                    kind = workbook_labels._identity.value_kind(row, entries[key])
                    typed = workbook_labels._identity.value_key(row["raw_value"], kind)
                    if (*key, typed) in seen:
                        raise ValueError("duplicate category identity in workbook")
                    seen.add((*key, typed))
                    label = _label(row, "value_label")
                    # The profiler echoes string values as labels. An unchanged
                    # echo is not an explanatory label or a safe model payload.
                    if kind == "string" and label["label"] == row["raw_value"]:
                        continue
                    # A label-specific rejection remains as a value-free
                    # tombstone. Downstream code needs its exact typed code to
                    # prevent an inherited assembled label from reappearing.
                    if label["label"] or label["rejected"]:
                        entries[key]["categories"].append({"code": str(row["raw_value"]),
                            "value_kind": kind, "code_identity": typed, **label})
            if _fingerprint(path) != before:
                raise ValueError("label workbook changed while reading its metadata")
            snapshot.update(status="ready", entries=list(entries.values()))
    except Exception as exc:
        # Parsing exceptions can embed cell contents. Keep their values local.
        message = str(exc) if isinstance(exc, ValueError) and str(exc).startswith((
            "formula", "duplicate", "required", "workbook", "raw variable", "category identity",
            "explicit", "multiple", "label workbook")) else "Workbook label metadata could not be read safely."
        snapshot.update(status="blocked", entries=[], issues=[message])
        # Windows locks a workbook that is open in Excel, so the read
        # fails with a PermissionError. Excel also writes a "~$" lock
        # file beside the workbook. Either one gives the Excel sentence.
        held = Path(snapshot["path"]) if snapshot.get("path") else None
        if isinstance(exc, PermissionError) or (held is not None and _excel_lock(held)):
            snapshot["locked"] = True
    finally:
        if book is not None:
            book.close()
    snapshot["snapshot_sha256"] = _snapshot_hash(snapshot)
    return snapshot


def lookup_variable(snapshot: dict, dataset: str, variable: str) -> dict:
    """Return one exact metadata identity, without a fallback to similar names."""
    assert_unchanged(snapshot)
    for entry in snapshot["entries"]:
        if (entry["dataset"], entry["variable"]) == (dataset, variable):
            return {"status": "ready", **deepcopy(entry)}
    return {"status": "missing", "dataset": dataset, "variable": variable,
            "variable_label": None, "categories": [], "issues": ["No exact workbook identity found."]}


def lookup_dataset(snapshot: dict, dataset: str) -> dict:
    assert_unchanged(snapshot)
    entries = [deepcopy(entry) for entry in snapshot["entries"] if entry["dataset"] == dataset]
    return {"status": "ready" if entries else "missing", "dataset": dataset, "variables": entries}


def _definition_conflicts(entries: list[dict]) -> list[str]:
    """Find contradictory usable definitions without inventing missing labels."""
    normalize = lambda value: " ".join(str(value).split()).casefold()
    problems = []
    labels = {normalize(entry["variable_label"]) for entry in entries if entry.get("variable_label")}
    if len(labels) > 1:
        problems.append("workbook variable labels disagree")
    categories = {}
    kinds = set()
    for entry in entries:
        for category in entry.get("categories") or []:
            if not category.get("label") or category.get("rejected"):
                continue
            kinds.add(category["value_kind"])
            categories.setdefault(category["code_identity"], set()).add(normalize(category["label"]))
    if len(kinds) > 1:
        problems.append("workbook category types disagree")
    if any(len(labels) > 1 for labels in categories.values()):
        problems.append("workbook labels disagree for the same typed category code")
    return problems


def _index(snapshot: dict) -> dict:
    return {(entry["dataset"], entry["variable"]): entry for entry in snapshot["entries"]}


def coverage_issues(snapshot: dict, checks: list[dict]) -> list[dict]:
    """Block a combined-file shortcut whose workbook definitions contradict.

    The data engine separately verifies physical types, raw definitions, actual
    values and source fingerprints. This guard binds those checks to the label
    workbook used for reasoning, including differently named implicit keys.
    Missing labels do not imply disagreement: verified source lineage can supply
    them later. Uncertain but nonconflicting proposals remain a review warning.
    """
    assert_unchanged(snapshot)
    index = _index(snapshot)
    issues = []
    for check in checks:
        mapping = dict(zip(check["component_key"], check["combined_key"]))
        mapping.update(check.get("columns") or {})
        for source, target in mapping.items():
            entries = [index.get((check["component"], source)), index.get((check["combined"], target))]
            available = [entry for entry in entries if entry is not None]
            for problem in _definition_conflicts(available):
                issues.append({"severity": "blocking", "message":
                    f"{check['component']}/{source} → {check['combined']}/{target}: {problem}; reconcile the definitions before using the combined-file shortcut.",
                    "files": [check["component"], check["combined"]]})
            if any(entry.get("uncertain") or any(category.get("uncertain") for category in entry.get("categories", []))
                   for entry in available):
                issues.append({"severity": "review", "message":
                    f"{check['component']}/{source} → {check['combined']}/{target}: workbook labels include unconfirmed proposals; coverage proves preservation, not the proposed meaning.",
                    "files": [check["component"], check["combined"]]})
    assert_unchanged(snapshot)
    return issues


def assembly_issues(snapshot: dict, preview_result: dict) -> list[dict]:
    """Check every assembled column's contributors against workbook meanings."""
    assert_unchanged(snapshot)
    index = _index(snapshot)
    issues = []
    for output in preview_result.get("outputs") or []:
        for column, origins in (output.get("lineage") or {}).items():
            keys = list(dict.fromkeys((origin["dataset"], origin["variable"]) for origin in origins))
            entries = [index[key] for key in keys if key in index]
            files = sorted({dataset for dataset, variable in keys})
            for problem in _definition_conflicts(entries):
                issues.append({"severity": "blocking", "message":
                    f"{output['id']}/{column}: {problem}; keep distinct concepts or codes in separate columns until reconciled.",
                    "files": files})
            if any(entry.get("uncertain") or any(category.get("uncertain") for category in entry.get("categories", []))
                   for entry in entries):
                issues.append({"severity": "review", "message":
                    f"{output['id']}/{column}: workbook labels include unconfirmed proposals; retain their uncertainty.",
                    "files": files})
            if any(entry.get("rejected") or any(category.get("rejected") for category in entry.get("categories", []))
                   for entry in entries):
                issues.append({"severity": "review", "message":
                    f"{output['id']}/{column}: rejected workbook labels were withheld.", "files": files})
    assert_unchanged(snapshot)
    return issues
