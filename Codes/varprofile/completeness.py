"""Variable profile completeness check.

A variable with no label is invisible to a harmonizer: the column exists,
holds values like 1, 2 and 9, and nothing on the machine says what they mean.
This check finds every such gap in a dataset and then tries to close it from
the survey's own material, in a strict order of trust:

  1. EXACT. A Stata do-file or .dct that literally states the label. Somebody
     wrote it down; it is a fact, not an inference. Harvested by
     :mod:`label_sources`, and never overruled by anything below.
  2. PROPOSED. A codebook or questionnaire that a person (or a model) can
     read to work the meaning out. This check finds and ranks those documents
     and says which gaps they might answer; it does not invent labels here.
  3. UNRESOLVED. Nothing in the survey explains it. That is a real finding
     and belongs in front of a person.

The output is a completeness record per variable plus a summary, written as
JSON, CSV and Markdown. Nothing in the survey is modified: this check reads.

    python3 completeness.py <survey folder> [--dataset Data/Stata/x.dta]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import label_sources

# A variable is treated as categorical when it is integer-like and one of
# these holds. The thresholds mirror the Stata profiler already in the repo
# so the two tools never disagree about what "categorical" means.
CATEGORICAL_MAX_DISTINCT = 12
CODE_LIKE_TOKENS = ("code", "cat", "type", "status", "grp", "group", "class",
                    "level", "flag", "ind", "sex", "educ", "marital")
# An identifier is integer with few distinct values in a small file, which is
# exactly the shape of a category. Names settle it: nobody value-labels an ID.
ID_LIKE_TOKENS = ("id", "uuid", "serial", "seq", "number", "num", "folio",
                  "hhid", "pid", "psu", "ssu", "cluster", "weight", "wgt")

DOC_HINTS = {
    "codebook": 5, "code book": 5, "dictionary": 4, "datadictionary": 4,
    "data layout": 4, "layout": 3, "questionnaire": 3, "cuestionario": 3,
    "manual": 2, "methodology": 1,
}
DOC_EXTENSIONS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".txt", ".md"}

STATUS_COMPLETE = "complete"
STATUS_NO_VAR_LABEL = "no_variable_label"
STATUS_NO_VALUE_LABELS = "no_value_labels"
STATUS_PARTIAL_VALUE_LABELS = "partial_value_labels"


@dataclass
class VariableRecord:
    variable: str
    variable_label: str | None
    is_categorical: bool
    distinct_values: int
    observed_values: list = field(default_factory=list)
    unlabelled_values: list = field(default_factory=list)
    status: str = STATUS_COMPLETE
    # The two gaps are independent: a variable can lack both a description
    # and its value labels, and each is closed by its own source.
    needs_variable_label: bool = False
    needs_value_labels: bool = False
    has_value_labels: bool = False
    resolved_from: str | None = None      # the file that closed the gap
    resolution_kind: str | None = None    # "exact" only, in this module
    proposed_variable_label: str | None = None
    proposed_value_labels: dict = field(default_factory=dict)
    recovered_from_sibling: bool = False


def _looks_code_like(name: str) -> bool:
    lowered = name.lower()
    return any(token in lowered for token in CODE_LIKE_TOKENS)


def _looks_like_identifier(name: str) -> bool:
    lowered = name.lower()
    return any(lowered == token or lowered.endswith("_" + token)
               or lowered.startswith(token + "_") or lowered == token
               for token in ID_LIKE_TOKENS)


def _normalise_values(mapping: dict) -> dict:
    """Value-label keys as ints. SPSS hands them back as floats (9.0)."""
    out = {}
    for key, text in (mapping or {}).items():
        try:
            number = float(key)
        except (TypeError, ValueError):
            continue
        if number == int(number):
            out[int(number)] = str(text)
    return out


def _resettle(record: "VariableRecord") -> None:
    """The record's status, derived from the gaps still open. Worst first.

    Called on the first pass and again after every source is consulted, so
    the status can never drift from the flags it summarises.
    """
    if record.needs_variable_label:
        record.status = STATUS_NO_VAR_LABEL
    elif record.needs_value_labels:
        knows_some = bool(record.has_value_labels or record.proposed_value_labels)
        record.status = (STATUS_PARTIAL_VALUE_LABELS if knows_some
                         else STATUS_NO_VALUE_LABELS)
    else:
        record.status = STATUS_COMPLETE


def read_dataset(path: Path) -> tuple[Any, Any]:
    """Return (dataframe, metadata) for one dataset, labels included."""
    import pyreadstat

    suffix = path.suffix.lower()
    if suffix == ".dta":
        return pyreadstat.read_dta(str(path))
    if suffix == ".sav":
        return pyreadstat.read_sav(str(path))
    raise ValueError(f"no label-aware reader for {suffix!r}; "
                     "this check reads .dta and .sav")


def profile_variables(frame: Any, meta: Any) -> list[VariableRecord]:
    """One completeness record per variable, before any source is consulted."""
    import pandas as pd

    var_labels = dict(getattr(meta, "column_names_to_labels", {}) or {})
    value_labels = dict(getattr(meta, "variable_value_labels", {}) or {})

    records: list[VariableRecord] = []
    for name in list(frame.columns):
        series = frame[name]
        label = (var_labels.get(name) or "").strip() or None
        mapping = _normalise_values(value_labels.get(name))

        non_null = series.dropna()
        distinct = int(non_null.nunique())
        numeric = pd.api.types.is_numeric_dtype(series)
        integer_like = False
        observed: list = []
        if numeric and len(non_null):
            integer_like = bool((non_null == non_null.round()).all())
            if integer_like and distinct <= 200:
                observed = sorted(int(v) for v in non_null.unique())

        rows = int(len(series))
        categorical = bool(integer_like and (
            # The dataset saying so is authoritative: nobody attaches value
            # labels to something that is not a category.
            mapping
            # Otherwise guess, and refuse to guess on identifiers: they are
            # integers with many distinct values, which is a category's shape.
            or (not _looks_like_identifier(name)
                and (rows == 0 or distinct < rows)
                and (_looks_code_like(name)
                     or distinct <= CATEGORICAL_MAX_DISTINCT))
        ))

        unlabelled: list = []
        if categorical and observed:
            labelled = {int(k) for k in mapping}
            unlabelled = [v for v in observed if v not in labelled]

        record = VariableRecord(
            needs_variable_label=(label is None),
            needs_value_labels=bool(categorical and (not mapping or unlabelled)),
            has_value_labels=bool(mapping),
            variable=name,
            variable_label=label,
            is_categorical=categorical,
            distinct_values=distinct,
            observed_values=observed[:50],
            unlabelled_values=unlabelled[:50],
        )
        _resettle(record)
        records.append(record)
    return records


def apply_exact_sources(records: list[VariableRecord],
                        harvest: label_sources.Harvest) -> None:
    """Close what the survey's own command files already state.

    An exact source only ever ADDS: it fills a missing variable label or
    supplies value labels that were absent. It never overwrites a label the
    dataset already carries, because the dataset is the thing being described.
    """
    for record in records:
        gained = False

        if record.needs_variable_label:
            proposed = harvest.variable_labels.get(record.variable)
            if proposed:
                record.proposed_variable_label = proposed
                record.resolved_from = harvest.provenance.get(
                    f"var:{record.variable}")
                record.needs_variable_label = False
                gained = True

        if record.needs_value_labels:
            mapping = harvest.value_labels_for(record.variable)
            if mapping:
                needed = record.unlabelled_values or record.observed_values
                covered = [v for v in needed if v in mapping]
                if covered:
                    record.proposed_value_labels = {
                        str(int(k)): v for k, v in sorted(mapping.items())
                    }
                    set_name = harvest.variable_to_set.get(record.variable, "")
                    record.resolved_from = (
                        record.resolved_from
                        or harvest.provenance.get(f"set:{set_name}"))
                    gained = True
                    if len(covered) == len(needed):
                        record.needs_value_labels = False

        if gained:
            record.resolution_kind = "exact"
            _resettle(record)


def find_document_sources(survey_root: Path) -> list[dict]:
    """Documents that could explain what remains, best candidates first."""
    survey_root = Path(survey_root)
    found: list[dict] = []
    for path in sorted(survey_root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in DOC_EXTENSIONS:
            continue
        rel = path.relative_to(survey_root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        lowered = str(rel).lower()
        score = sum(weight for hint, weight in DOC_HINTS.items()
                    if hint in lowered)
        if score:
            found.append({"file": str(rel), "score": score,
                          "size_bytes": path.stat().st_size})
    found.sort(key=lambda entry: (-entry["score"], entry["file"]))
    return found[:25]


def check(survey_root: Path, dataset: Path) -> dict:
    """The whole check for one dataset. Returns the summary record."""
    survey_root = Path(survey_root).resolve()
    dataset = Path(dataset).resolve()
    frame, meta = read_dataset(dataset)
    records = profile_variables(frame, meta)

    harvest, files_read = label_sources.harvest_folder(survey_root)
    apply_exact_sources(records, harvest)

    # The source file this dataset was converted from is the other exact
    # authority, and the most common one: SPSS keeps labels that a .dta
    # conversion can drop.
    sibling = find_sibling(survey_root, dataset)
    if sibling and any(r.status != STATUS_COMPLETE for r in records):
        apply_sibling_source(records, sibling, survey_root)

    unresolved = [r for r in records if r.status != STATUS_COMPLETE]
    documents = find_document_sources(survey_root) if unresolved else []

    counts = {
        "variables": len(records),
        "complete": sum(1 for r in records if r.status == STATUS_COMPLETE),
        "no_variable_label": sum(1 for r in records
                                 if r.status == STATUS_NO_VAR_LABEL),
        "no_value_labels": sum(1 for r in records
                               if r.status == STATUS_NO_VALUE_LABELS),
        "partial_value_labels": sum(1 for r in records
                                    if r.status == STATUS_PARTIAL_VALUE_LABELS),
        "closed_by_exact_source": sum(1 for r in records
                                      if r.resolution_kind == "exact"),
    }
    counts["unresolved"] = len(unresolved)
    counts["recovered_from_source_file"] = sum(
        1 for r in records if r.recovered_from_sibling)
    complete = counts["unresolved"] == 0

    return {
        "source_file_checked": (str(sibling.relative_to(survey_root))
                                if sibling and survey_root in sibling.parents
                                else (sibling.name if sibling else None)),
        "survey": survey_root.name,
        "dataset": str(dataset.relative_to(survey_root))
        if survey_root in dataset.parents else str(dataset),
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "complete": complete,
        "counts": counts,
        "command_files_read": files_read,
        "candidate_documents": documents,
        "variables": [asdict(r) for r in records],
    }


# ---------------------------------------------------------------------------
# recovery from the source file the dataset was converted from
# ---------------------------------------------------------------------------

SIBLING_EXTENSIONS = (".sav", ".dta")


def read_metadata_only(path: Path):
    """Labels without the data. Fast enough to run on every sibling."""
    import pyreadstat

    suffix = path.suffix.lower()
    reader = {"dta": pyreadstat.read_dta, "sav": pyreadstat.read_sav}[suffix[1:]]
    _, meta = reader(str(path), metadataonly=True)
    return meta


def find_sibling(survey_root: Path, dataset: Path) -> Path | None:
    """The same dataset in another format, if the survey ships one.

    SPSS carries variable and value labels; a conversion to .dta can drop
    them. When it does, the labels are not missing at all, they are sitting
    in the file the .dta was made from. That is the most common cause of an
    unlabelled GLD dataset and the easiest to fix exactly.
    """
    stem = dataset.stem.lower()
    for candidate in sorted(Path(survey_root).rglob("*")):
        if not candidate.is_file() or candidate == dataset:
            continue
        if candidate.suffix.lower() not in SIBLING_EXTENSIONS:
            continue
        if candidate.stem.lower() == stem:
            return candidate
    return None


def apply_sibling_source(records: list[VariableRecord], sibling: Path,
                         survey_root: Path) -> int:
    """Fill gaps from the sibling's metadata. Returns how many it closed."""
    try:
        meta = read_metadata_only(sibling)
    except Exception:
        return 0
    origin = str(sibling.relative_to(survey_root)) \
        if survey_root in sibling.parents else sibling.name
    var_labels = dict(getattr(meta, "column_names_to_labels", {}) or {})
    value_labels = dict(getattr(meta, "variable_value_labels", {}) or {})

    closed = 0
    for record in records:
        gained = False
        if record.needs_variable_label:
            proposed = (var_labels.get(record.variable) or "").strip()
            if proposed:
                record.proposed_variable_label = proposed
                record.resolved_from = record.resolved_from or origin
                record.needs_variable_label = False
                gained = True
        if record.needs_value_labels:
            mapping = _normalise_values(value_labels.get(record.variable))
            if mapping:
                needed = record.unlabelled_values or record.observed_values
                covered = [v for v in needed if v in mapping]
                if covered:
                    record.proposed_value_labels = {
                        str(int(k)): v for k, v in sorted(mapping.items())
                    }
                    record.resolved_from = record.resolved_from or origin
                    gained = True
                    if len(covered) == len(needed):
                        record.needs_value_labels = False
        if gained:
            record.resolution_kind = "exact"
            record.recovered_from_sibling = True
            was_open = record.status != STATUS_COMPLETE
            _resettle(record)
            if was_open and record.status == STATUS_COMPLETE:
                closed += 1
    return closed


def _stata_quote(text: str) -> str:
    """A Stata string literal: quotes doubled, control characters dropped."""
    cleaned = "".join(ch for ch in str(text) if ch.isprintable())
    return cleaned.replace('"', '""')


def write_apply_labels_do(summary: dict, dataset: Path, out_dir: Path) -> Path | None:
    """Write a do-file that reapplies every EXACTLY recovered label.

    A proposal, not an action: the file is written into the metadata folder,
    never into the survey's Programs folder, and nothing runs it. A person
    reads it, and runs it if they agree.
    """
    recoverable = [r for r in summary["variables"]
                   if r.get("resolution_kind") == "exact"
                   and (r.get("proposed_variable_label")
                        or r.get("proposed_value_labels"))]
    if not recoverable:
        return None

    lines = [
        "* Proposed label recovery, written by the variable profile",
        "* completeness check. NOTHING HAS BEEN RUN.",
        "*",
        "* Every label below was taken from a file that states it exactly:",
        "* a do-file, a .dct dictionary, or the source dataset this one was",
        "* converted from. None of it was inferred. Read it, then run it",
        "* yourself if you agree.",
        "*",
        f"* dataset: {summary['dataset']}",
        f"* written: {summary['checked_at_utc']}",
        "",
        "version 16.0",
        f'use "{dataset}", clear',
        "",
    ]
    for record in recoverable:
        name = record["variable"]
        origin = record.get("resolved_from") or "unknown source"
        lines.append(f"* {name}  <- {origin}")
        if record.get("proposed_variable_label"):
            lines.append(
                f'label variable {name} "'
                f'{_stata_quote(record["proposed_variable_label"])}"')
        mapping = record.get("proposed_value_labels") or {}
        if mapping:
            set_name = f"{name}_lbl"[:32]
            pairs = " ".join(
                f'{int(value)} "{_stata_quote(text)}"'
                for value, text in sorted(mapping.items(), key=lambda kv: int(kv[0]))
            )
            lines.append(f"label define {set_name} {pairs}, replace")
            lines.append(f"label values {name} {set_name}")
        lines.append("")

    lines += ["* When you are satisfied, save the dataset yourself:",
              f'* save "{dataset}", replace', ""]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "apply_labels_PROPOSED.do"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------

CSV_FIELDS = ["variable", "status", "variable_label", "is_categorical",
              "distinct_values", "unlabelled_values", "resolution_kind",
              "resolved_from", "proposed_variable_label"]


def write_reports(summary: dict, out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    json_path = out_dir / "variable_completeness.json"
    json_path.write_text(json.dumps(summary, indent=2, default=str))
    written["json"] = json_path

    csv_path = out_dir / "variable_completeness.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for record in summary["variables"]:
            row = {key: record.get(key, "") for key in CSV_FIELDS}
            row["unlabelled_values"] = ", ".join(
                str(v) for v in record.get("unlabelled_values", [])[:20])
            writer.writerow(row)
    written["csv"] = csv_path

    counts = summary["counts"]
    lines = [
        "# Variable profile completeness",
        "",
        "This check is report only. It changed nothing in the survey.",
        "",
        f"- Survey: `{summary['survey']}`",
        f"- Dataset: `{summary['dataset']}`",
        f"- Complete: `{'yes' if summary['complete'] else 'no'}`",
        "",
        "## Counts",
        "",
        "| Count | Variables |",
        "|---|---:|",
        f"| Variables in total | {counts['variables']} |",
        f"| Fully labelled | {counts['complete']} |",
        f"| No variable label | {counts['no_variable_label']} |",
        f"| Categorical with no value labels | {counts['no_value_labels']} |",
        f"| Categorical with some values unlabelled | {counts['partial_value_labels']} |",
        f"| Closed from an exact source | {counts['closed_by_exact_source']} |",
        f"| Recovered from the source dataset | {counts['recovered_from_source_file']} |",
        f"| Still unresolved | {counts['unresolved']} |",
        "",
        "A gap closed from an exact source is not a guess: a do-file, a .dct "
        "dictionary, or the file this dataset was converted from states the "
        "label literally. A gap left unresolved is one nothing in the survey "
        "explains, and it needs a person.",
        "",
    ]
    if summary.get("source_file_checked"):
        lines += [f"Source dataset compared: `{summary['source_file_checked']}`",
                  ""]

    unresolved = [r for r in summary["variables"]
                  if r["status"] != STATUS_COMPLETE]
    if unresolved:
        lines += ["## Variables still needing documentation", "",
                  "| Variable | What is missing | Values seen |", "|---|---|---|"]
        for record in unresolved[:200]:
            values = ", ".join(str(v) for v in record["unlabelled_values"][:12]) \
                or ", ".join(str(v) for v in record["observed_values"][:12])
            lines.append(f"| `{record['variable']}` | {record['status']} | {values} |")
        lines.append("")

    recovered = [r for r in summary["variables"]
                 if r.get("resolution_kind") == "exact"]
    if recovered:
        lines += ["## Recovered exactly", "",
                  "| Variable | Label | From |", "|---|---|---|"]
        for record in recovered[:200]:
            label = record.get("proposed_variable_label") or "(value labels)"
            lines.append(f"| `{record['variable']}` | {label} | "
                         f"`{record.get('resolved_from') or ''}` |")
        lines.append("")

    if summary.get("candidate_documents"):
        lines += ["## Documents that might explain the rest", "",
                  "Ranked by how likely the name is to be a codebook or "
                  "dictionary. Nothing was read from them by this check.", "",
                  "| Document | Score |", "|---|---:|"]
        for entry in summary["candidate_documents"][:15]:
            lines.append(f"| `{entry['file']}` | {entry['score']} |")
        lines.append("")

    md_path = out_dir / "variable_completeness.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    written["md"] = md_path
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder to check")
    parser.add_argument("--dataset", type=Path, default=None,
                        help="one dataset; default is every .dta under Data/Stata")
    parser.add_argument("--out", type=Path, default=None,
                        help="where the reports go")
    args = parser.parse_args()

    survey = args.survey_dir.resolve()
    if not survey.is_dir():
        sys.exit(f"not a folder: {survey}")

    if args.dataset:
        datasets = [args.dataset.resolve()]
    else:
        datasets = sorted(survey.rglob("Data/Stata/*.dta"))
    if not datasets:
        sys.exit("no .dta found; give --dataset explicitly")

    out_root = args.out.resolve() if args.out else survey / "variable_completeness"
    for dataset in datasets:
        summary = check(survey, dataset)
        out_dir = out_root / dataset.stem if len(datasets) > 1 else out_root
        written = write_reports(summary, out_dir)
        do_file = write_apply_labels_do(summary, dataset, out_dir)
        counts = summary["counts"]
        print(f"\n{dataset.name}: "
              f"{counts['complete']}/{counts['variables']} fully labelled, "
              f"{counts['closed_by_exact_source']} recoverable exactly, "
              f"{counts['unresolved']} still unresolved")
        print(f"  report: {written['md']}")
        if do_file:
            print(f"  proposed label recovery (NOT run): {do_file}")


if __name__ == "__main__":
    main()
