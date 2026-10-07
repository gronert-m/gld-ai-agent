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

A variable label that only repeats the variable name ("Q1.03" for q1_03)
is no label, by the rule of category_labels.is_name_as_label. The label
gate of harmonization-prep counts it as no label, so this check does the
same: the variable needs a label, and a source label that only repeats
the name closes nothing.

The output is a completeness record per variable plus a summary, written as
JSON, CSV and Markdown. Nothing in the survey's data or programs is
modified: this check reads.

No source is taken from an archive folder: Data/Original/Archive,
Data/Stata/Archive, Doc/Questionnaires/Archive, Doc/Technical/Archive, or
an old Data/Archive or Doc/Archive. They keep retired data and the
originals of converted documents, so they do not describe the current
delivery. Every walk of the survey below uses
label_sources.walk_unarchived, which leaves those folders out.

    python3 completeness.py <survey folder> [--dataset Data/Stata/x.dta]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import category_labels
import label_sources

# The guard of household-heads.csv lives in Codes/readiness. The folder is on
# the path for this one import only.
sys.path.append(str(Path(__file__).resolve().parents[1] / "readiness"))
try:
    import household_guard  # noqa: E402
finally:
    sys.path.pop()

# Classification borrows the Stata profiler's name heuristics
# (gld_var_profile/do/programs/profile_variables_program.do): the same
# distinct-value threshold, the same code-like and id-like token lists, and
# the same anchored token matching. The two tools can still disagree on edge
# classes the profiler names separately (constants, labelled unique codes),
# and two differences are deliberate: weights are refused along with
# identifiers because nobody value-labels a sampling weight, and an id-like
# name refuses the guess even for a two-value variable that the profiler
# would call binary.
CATEGORICAL_MAX_DISTINCT = 12
CODE_LIKE_TOKENS = ("code", "cat", "clas", "class", "isco", "isic", "nace",
                    "industry", "occup", "occupation", "status", "type",
                    "sector", "region", "district", "geo", "educ", "level",
                    "quarterno")
ID_LIKE_TOKENS = ("id", "uid", "pid", "hhid", "hid", "memberno", "member",
                  "serial", "folio", "caseid", "cluster", "psu", "line",
                  "personno", "persno", "hh_no", "hhno")
# pweight/fweight/aweight are Stata's own weight-type names, hhweight
# and popweight the common NSO spellings; without them a low-cardinality
# integer frequency weight reads as an unlabelled categorical.
WEIGHT_TOKENS = ("weight", "wgt", "wt", "pweight", "fweight", "aweight",
                 "hhweight", "popweight")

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
# A category variable stored as text ("M"/"F"). Stata cannot attach value
# labels to strings, so the remedy is ENCODING, not labelling, and the
# status is its own word: calling it no_value_labels would send a person
# to write labels Stata cannot hold.
STATUS_STRING_CODED = "string_coded"
# A string value longer than this is prose, not a code: other-specify
# answers and interviewer names must not be flagged for encoding.
STRING_CODE_MAX_CHARS = 24

# The two kinds of a variable stored as text (text_kind). The owner,
# 2026-10-02, asked why the label check said the labels of some variables
# were text when they are numeric: "Maybe it just means there is no
# label?". It means the values are stored as text. It is a note about the
# storage, not a missing label, and the remedy depends on the values.
TEXT_KIND_NUMBERS = "numbers_as_text"
TEXT_KIND_CODES = "text_codes"
TEXT_KIND_NOTES = {
    TEXT_KIND_NUMBERS: "stored as text, the values look like numbers: destring",
    TEXT_KIND_CODES: "stored as text codes such as M/F: encode",
}
TEXT_NOTE = "This is a note, not a missing label."
# One value that looks like a number: digits, an optional sign and an
# optional decimal point. A leading zero ("01") still looks like a number.
_NUMBER_TEXT = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def text_kind(values) -> str:
    """TEXT_KIND_NUMBERS when every non-blank value looks like a number.

    Otherwise TEXT_KIND_CODES, and also for no value at all. The values
    are the observed distinct values of one variable stored as text.
    """
    texts = [str(value).strip() for value in values
             if str(value).strip() != ""]
    if texts and all(_NUMBER_TEXT.fullmatch(text) for text in texts):
        return TEXT_KIND_NUMBERS
    return TEXT_KIND_CODES


def kind_of(entry: dict) -> str:
    """The text kind of one serialised record. A summary written before
    2026-10-02 has no text_kind, so its observed values decide."""
    return (entry.get("text_kind")
            or text_kind(entry.get("observed_values") or []))

# Stata rejects a variable label longer than 80 characters.
STATA_VAR_LABEL_MAX = 80


@dataclass
class VariableRecord:
    variable: str
    variable_label: str | None
    is_categorical: bool
    distinct_values: int
    # Full lists while the check runs; truncated only when the summary is
    # serialised, so coverage decisions never depend on a display cap.
    observed_values: list = field(default_factory=list)
    unlabelled_values: list = field(default_factory=list)
    # The value labels the dataset itself carries, string-keyed for JSON.
    value_labels: dict = field(default_factory=dict)
    # Label keys the dataset carries that are not integers (SPSS string or
    # extended-missing keys); the check cannot carry them, so it says so.
    non_integer_label_keys: list = field(default_factory=list)
    status: str = STATUS_COMPLETE
    # The two gaps are independent: a variable can lack both a description
    # and its value labels, and each is closed by its own source.
    needs_variable_label: bool = False
    needs_value_labels: bool = False
    # One distinct non-missing value. Nobody value-labels the year of a
    # quarterly extract; flagging it as a label gap was noise a person
    # had to dismiss by hand. A constant can still lack its VARIABLE
    # label, so that flag stays live.
    is_constant: bool = False
    # The string-coded categorical: the flag, and the mapping to encode
    # WITH when an exact source states one ("M" means Male). Display
    # and report material only; nothing here writes an encode.
    needs_encoding: bool = False
    # TEXT_KIND_NUMBERS (destring) or TEXT_KIND_CODES (encode) when
    # needs_encoding is set, else None.
    text_kind: str | None = None
    string_value_labels: dict = field(default_factory=dict)
    string_labels_source: str | None = None
    has_value_labels: bool = False
    resolved_from: str | None = None      # every contributing file, joined
    variable_label_source: str | None = None
    value_labels_source: str | None = None
    resolution_kind: str | None = None    # "exact" only, in this module
    closed_by_source: bool = False        # a source closed every open gap
    proposed_variable_label: str | None = None
    # The full mapping a person would apply: the dataset's own labels first,
    # plus what the sources add. Never contradicts the dataset.
    proposed_value_labels: dict = field(default_factory=dict)
    recovered_from_sibling: bool = False
    # The file's label when it only repeats the variable name ("Q1.03"
    # for q1_03). Such a label is no label (category_labels
    # .is_name_as_label), so variable_label is None and the variable
    # needs a label. The text is kept here for the report only.
    label_repeats_name: str | None = None


def _has_token(name: str, tokens: tuple[str, ...]) -> bool:
    """Anchored token match, the way the Stata profiler matches names."""
    lowered = name.lower()
    return any(re.search(rf"(^|_){re.escape(token)}($|_)", lowered)
               for token in tokens)


def _looks_code_like(name: str) -> bool:
    return _has_token(name, CODE_LIKE_TOKENS)


def _refuses_value_labels(name: str) -> bool:
    """Identifiers and weights never get value labels, whatever their shape."""
    return _has_token(name, ID_LIKE_TOKENS + WEIGHT_TOKENS)


def _normalise_values(mapping: dict) -> dict:
    """Value-label keys as ints. SPSS hands them back as floats (9.0).

    A label that only repeats its own value is dropped here, so the
    variable counts as having no label for that category. See
    :mod:`category_labels` for the rule.
    """
    out = {}
    for key, text in (mapping or {}).items():
        try:
            number = float(key)
        except (TypeError, ValueError):
            continue
        if number in (float("inf"), float("-inf")) or number != number:
            continue
        if number == int(number) and not category_labels.is_value_as_label(
                int(number), text):
            out[int(number)] = str(text)
    return out


def _non_integer_keys(mapping: dict) -> list:
    """The label keys that are not integers, as strings."""
    out = []
    for key in (mapping or {}):
        try:
            number = float(key)
            keeps = (number == number
                     and number not in (float("inf"), float("-inf"))
                     and number == int(number))
        except (TypeError, ValueError, OverflowError):
            keeps = False
        if not keeps:
            out.append(str(key))
    return sorted(out)


def _join_sources(*sources: str | None) -> str | None:
    """Distinct '; '-joined source names, in first-seen order."""
    parts: list[str] = []
    for source in sources:
        for part in (source or "").split("; "):
            if part and part not in parts:
                parts.append(part)
    return "; ".join(parts) or None


def _resettle(record: "VariableRecord") -> None:
    """The record's status, derived from the gaps still open. Worst first.

    Called on the first pass and again after every source is consulted, so
    the status can never drift from the flags it summarises.
    """
    if record.needs_variable_label:
        record.status = STATUS_NO_VAR_LABEL
    elif record.needs_encoding:
        record.status = STATUS_STRING_CODED
    elif record.needs_value_labels:
        knows_some = bool(record.has_value_labels or record.proposed_value_labels)
        record.status = (STATUS_PARTIAL_VALUE_LABELS if knows_some
                         else STATUS_NO_VALUE_LABELS)
    else:
        record.status = STATUS_COMPLETE


# The encoding tried when a file's own declaration turns out to be wrong.
# Stata 13 and earlier stored strings in the code page of the machine that
# wrote them, and Windows-1252 is what that was on almost every one of them.
FALLBACK_ENCODING = "WINDOWS-1252"


def _read_with_fallback(reader: Any, path: Path, **kwargs: Any):
    """Read a dataset, and try Windows-1252 when the declared encoding lies.

    No encoding is forced on the first attempt. pyreadstat reads what the
    file declares in its own header, which is right for every file written
    by a Unicode Stata and for every pre-Unicode file that names its code
    page. Forcing an encoding here would corrupt the ones that are correct.

    The second attempt exists because a file can declare UTF-8 and hold a
    byte that is not valid UTF-8. That happens when a pre-Unicode file was
    upgraded, or when something other than Stata wrote it, and it is a real
    file in this collection: the note in dataset_profile._read_stata_frame
    records LFS_ECSTAT_ENG_2022.dta failing this way on a variable label.
    pyreadstat raises UnicodeDecodeError, and Windows-1252 then reads it.

    Nothing here passes errors="ignore" or errors="replace". A label that
    silently loses a character is worse than one that fails loudly, because
    the harmonizer would carry the damaged text forward believing it.
    """
    try:
        return reader(str(path), **kwargs)
    except UnicodeDecodeError:
        return reader(str(path), encoding=FALLBACK_ENCODING, **kwargs)


def read_dataset(path: Path) -> tuple[Any, Any]:
    """Return (dataframe, metadata) for one dataset, labels included."""
    import pyreadstat

    suffix = path.suffix.lower()
    if suffix == ".dta":
        return _read_with_fallback(pyreadstat.read_dta, path)
    if suffix == ".sav":
        return _read_with_fallback(pyreadstat.read_sav, path)
    raise ValueError(f"no label-aware reader for {suffix!r}; "
                     "this check reads .dta and .sav")


def profile_variables(frame: Any, meta: Any) -> list[VariableRecord]:
    """One completeness record per variable, before any source is consulted."""
    import numpy as np
    import pandas as pd

    var_labels = dict(getattr(meta, "column_names_to_labels", {}) or {})
    value_labels = dict(getattr(meta, "variable_value_labels", {}) or {})

    records: list[VariableRecord] = []
    for name in list(frame.columns):
        series = frame[name]
        label = (var_labels.get(name) or "").strip() or None
        # A label that only repeats the name is no label. The label list
        # of prep counts it as no label, so the label check must ask for
        # one too.
        repeats_name = None
        if label is not None and category_labels.is_name_as_label(name, label):
            label, repeats_name = None, label
        raw_mapping = value_labels.get(name)
        mapping = _normalise_values(raw_mapping)

        non_null = series.dropna()
        distinct = int(non_null.nunique())
        numeric = pd.api.types.is_numeric_dtype(series)
        integer_like = False
        observed: list = []
        if numeric and len(non_null):
            # inf survives a .sav round trip; it is not a code, and int()
            # on it raises, so profile the finite values only.
            finite = non_null[np.isfinite(non_null.astype("float64"))]
            if len(finite):
                integer_like = bool((finite == finite.round()).all())
                if integer_like:
                    observed = sorted(int(v) for v in finite.unique())

        nonmissing = int(len(non_null))
        missing = int(len(series)) - nonmissing
        # The profiler's identifier shape: integer, fully unique, nothing
        # missing. Value-labelling such a variable makes no sense.
        unique_no_missing = bool(nonmissing and distinct == nonmissing
                                 and missing == 0)
        categorical = bool(integer_like and (
            # The dataset saying so is authoritative: nobody attaches value
            # labels to something that is not a category.
            mapping
            or (not _refuses_value_labels(name)
                and not unique_no_missing
                and (_looks_code_like(name)
                     or distinct <= CATEGORICAL_MAX_DISTINCT))
        ))

        unlabelled: list = []
        if categorical:
            labelled = {int(k) for k in mapping}
            unlabelled = [v for v in observed if v not in labelled]

        is_constant = bool(nonmissing and distinct == 1)
        needs_encoding = False
        kind = None
        string_map: dict = {}
        string_source = None
        if not numeric and nonmissing and not is_constant \
                and not _refuses_value_labels(name):
            trimmed = non_null.astype(str).str.strip()
            trimmed = trimmed[trimmed != ""]
            values = trimmed.unique()
            if (0 < len(values) <= CATEGORICAL_MAX_DISTINCT
                    and all(len(v) <= STRING_CODE_MAX_CHARS
                            and "\n" not in v for v in values)):
                needs_encoding = True
                kind = text_kind(values)
                observed = sorted(values)
                # The dataset itself may carry the mapping: a .sav's
                # string-keyed value labels survive into the meta.
                keys = {str(k).strip(): str(v)
                        for k, v in (raw_mapping or {}).items()
                        if not str(k).strip().lstrip("-").isdigit()}
                # A string category labelled with its own text is unlabelled.
                keys = category_labels.keep_real_labels(keys)
                if keys:
                    string_map = keys
                    string_source = "the dataset's own value labels"
        record = VariableRecord(
            needs_variable_label=(label is None),
            needs_value_labels=bool(categorical and not is_constant
                                    and (not mapping or unlabelled)),
            has_value_labels=bool(mapping),
            variable=name,
            variable_label=label,
            is_categorical=categorical,
            is_constant=is_constant,
            needs_encoding=needs_encoding,
            text_kind=kind,
            string_value_labels=string_map,
            string_labels_source=string_source,
            distinct_values=distinct,
            observed_values=observed,
            unlabelled_values=unlabelled,
            value_labels={str(k): str(v) for k, v in sorted(mapping.items())},
            non_integer_label_keys=_non_integer_keys(raw_mapping),
            label_repeats_name=repeats_name,
        )
        _resettle(record)
        records.append(record)
    return records


def _apply_exact(record: VariableRecord, var_label: str | None,
                 var_origin: str | None, mapping: dict,
                 map_origin: str | None) -> bool:
    """Fill this record's open gaps from one exact source.

    An exact source only ever ADDS: it fills a missing variable label or
    supplies labels for values the dataset (and any earlier source) leaves
    unlabelled. It never overwrites a label already known, because the
    dataset is the thing being described and the earlier source ranks
    higher in the order of trust.
    """
    gained = False
    # A source that gives a category its own value back describes nothing.
    mapping = category_labels.keep_real_labels(mapping)
    # A source label that only repeats the variable name describes nothing
    # for the same reason.
    if var_label and category_labels.is_name_as_label(record.variable,
                                                      var_label):
        var_label = None

    if record.needs_variable_label and var_label:
        record.proposed_variable_label = var_label
        record.variable_label_source = var_origin or "unknown source"
        record.needs_variable_label = False
        gained = True

    if record.needs_value_labels and mapping:
        known = set(record.value_labels) | set(record.proposed_value_labels)
        adds = {str(int(key)): str(text) for key, text in mapping.items()
                if str(int(key)) not in known}
        # The source must label at least one value that is still unlabelled;
        # a mapping about other values entirely closes nothing.
        useful = [value for value in record.unlabelled_values
                  if str(value) in adds]
        if useful:
            merged = {**adds, **record.proposed_value_labels,
                      **record.value_labels}
            record.proposed_value_labels = {
                key: merged[key] for key in sorted(merged, key=int)}
            record.value_labels_source = _join_sources(
                record.value_labels_source, map_origin or "unknown source")
            covered = set(record.proposed_value_labels)
            if all(str(value) in covered
                   for value in record.unlabelled_values):
                record.needs_value_labels = False
            gained = True

    if gained:
        record.resolution_kind = "exact"
        was_open = record.status != STATUS_COMPLETE
        _resettle(record)
        if was_open and record.status == STATUS_COMPLETE:
            record.closed_by_source = True
        record.resolved_from = _join_sources(
            record.variable_label_source, record.value_labels_source)
    return gained


def apply_exact_sources(records: list[VariableRecord],
                        harvest: label_sources.Harvest) -> None:
    """Close what the survey's own command files already state."""
    for record in records:
        set_name = harvest.variable_to_set.get(record.variable, "")
        _apply_exact(
            record,
            var_label=harvest.variable_labels.get(record.variable),
            var_origin=harvest.provenance.get(f"var:{record.variable}"),
            mapping=harvest.value_labels_for(record.variable),
            map_origin=harvest.provenance.get(f"set:{set_name}"),
        )


def find_document_sources(survey_root: Path) -> list[dict]:
    """Documents that could explain what remains, best candidates first.

    No archive folder is searched (see label_sources.is_archived).

    CHANGED (2026-10-03, guard round 2, verifier B2): the household list is
    never a candidate, by its name or by its header line (household_guard).
    The guard reads the first line of a candidate only. Before this change,
    a copy of the list with a hint word in its path (Doc/Questionnaires/
    q1.txt) was a candidate, and the legacy label proposer sent its full
    text to the model. Owner, 2026-10-03: "the household id should he
    stored somewhere but not in the output".
    """
    survey_root = Path(survey_root)
    found: list[dict] = []
    for path in label_sources.walk_unarchived(survey_root):
        if not path.is_file() or path.suffix.lower() not in DOC_EXTENSIONS:
            continue
        rel = path.relative_to(survey_root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if "variable_completeness" in rel.parts:
            continue
        lowered = str(rel).lower()
        score = sum(weight for hint, weight in DOC_HINTS.items()
                    if hint in lowered)
        if score and household_guard.refused(path, path.absolute()):
            continue
        if score:
            found.append({"file": str(rel), "score": score,
                          "size_bytes": path.stat().st_size})
    # Substance breaks score ties: on the THA retry, six skeletal
    # DataLayout sheets (a thousand characters each) outranked the
    # one fat codebook and starved it out of the document budget.
    found.sort(key=lambda entry: (-entry["score"], -entry["size_bytes"],
                                  entry["file"]))
    return found[:25]


def check(survey_root: Path, dataset: Path) -> dict:
    """The whole check for one dataset. Returns the summary record."""
    survey_root = Path(survey_root).resolve()
    dataset = Path(dataset).resolve()
    frame, meta = read_dataset(dataset)
    records = profile_variables(frame, meta)

    harvest, files_read = label_sources.harvest_folder(survey_root)
    # Ranges (q01-q10) and wildcards (q*) in "label values" only make sense
    # against this dataset's column list; the replay is the authority for
    # every column, including a detach that removed an earlier attachment.
    resolved = harvest.resolve_attachments(list(frame.columns))
    for column in frame.columns:
        if column in resolved:
            harvest.variable_to_set[column] = resolved[column]
        else:
            harvest.variable_to_set.pop(column, None)
    apply_exact_sources(records, harvest)

    # The source file this dataset was converted from is the other exact
    # authority, and the most common one: SPSS keeps labels that a .dta
    # conversion can drop. Candidates are tried best-first, and every
    # candidate gets its turn while gaps stay open: a twin that carries
    # some labels but closes nothing must not shadow the real source.
    sibling_origins: list[str] = []
    for candidate in find_siblings(survey_root, dataset):
        if all(r.status == STATUS_COMPLETE for r in records):
            break
        try:
            sibling_meta = read_metadata_only(candidate)
        except Exception:
            continue
        origin = str(candidate.relative_to(survey_root)) \
            if survey_root in candidate.parents else candidate.name
        _, contributed = apply_sibling_source(records, sibling_meta, origin)
        if contributed:
            sibling_origins.append(origin)

    # SPSS syntax next: a human-written .sps beats only the generated
    # DDI below it. It pays exactly when the survey ships the .sps
    # without the .sav; with the .sav present, the sibling loop above
    # already recovered the same labels.
    sps_read, sps_skipped = apply_sps_sources(records, survey_root)

    # The DDI codebooks, LAST in the exact tier: _apply_exact only adds,
    # so a do-file statement or the sibling source wins every conflict,
    # and the DDI closes what conversion dropped, chiefly value labels.
    ddi_read, ddi_skipped = apply_ddi_sources(records, survey_root, dataset)

    unresolved = [r for r in records if r.status != STATUS_COMPLETE]
    documents = find_document_sources(survey_root) if unresolved else []

    counts = {
        "variables": len(records),
        "complete": sum(1 for r in records if r.status == STATUS_COMPLETE),
        "labelled_in_dataset": sum(1 for r in records
                                   if r.status == STATUS_COMPLETE
                                   and r.resolution_kind is None),
        "no_variable_label": sum(1 for r in records
                                 if r.status == STATUS_NO_VAR_LABEL),
        "no_value_labels": sum(1 for r in records
                               if r.status == STATUS_NO_VALUE_LABELS),
        "partial_value_labels": sum(1 for r in records
                                    if r.status == STATUS_PARTIAL_VALUE_LABELS),
        # Closed means closed: every open gap filled by an exact source. A
        # variable a source only helped stays in partially_recovered and in
        # unresolved, and is never counted as closed.
        "closed_by_exact_source": sum(1 for r in records
                                      if r.closed_by_source),
        "partially_recovered": sum(1 for r in records
                                   if r.resolution_kind == "exact"
                                   and not r.closed_by_source),
        "recovered_from_source_file": sum(1 for r in records
                                          if r.recovered_from_sibling),
        "constant": sum(1 for r in records if r.is_constant),
        "string_coded": sum(1 for r in records
                            if r.status == STATUS_STRING_CODED),
    }
    counts["unresolved"] = len(unresolved)
    complete = counts["unresolved"] == 0

    variables_out = []
    for record in records:
        entry = asdict(record)
        entry["observed_count"] = len(record.observed_values)
        entry["unlabelled_count"] = len(record.unlabelled_values)
        entry["observed_values"] = record.observed_values[:50]
        entry["unlabelled_values"] = record.unlabelled_values[:50]
        variables_out.append(entry)

    return {
        "source_file_checked": "; ".join(sibling_origins) or None,
        "ddi_files_read": ddi_read,
        "ddi_files_skipped": ddi_skipped,
        "sps_files_read": sps_read,
        "sps_statements_skipped": sps_skipped,
        # Two command files stated the same thing differently; the later
        # one won, per Stata's own rule, and a person deserves the list.
        "label_conflicts": [
            f"{c['what']}: {c['kept']['from']} won over "
            f"{c['lost']['from']}"
            for c in getattr(harvest, "conflicts", [])],
        "survey": survey_root.name,
        "dataset": str(dataset.relative_to(survey_root))
        if survey_root in dataset.parents else str(dataset),
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "complete": complete,
        "counts": counts,
        "command_files_read": files_read,
        "candidate_documents": documents,
        "variables": variables_out,
    }


# ---------------------------------------------------------------------------
# recovery from the source file the dataset was converted from
# ---------------------------------------------------------------------------

SIBLING_EXTENSIONS = (".sav", ".dta")


def read_metadata_only(path: Path):
    """Labels without the data. Fast enough to run on every sibling.

    Same encoding rule as read_dataset: read what the file declares, and
    fall back to Windows-1252 only when that declaration turns out to be
    wrong. See _read_with_fallback.
    """
    import pyreadstat

    suffix = path.suffix.lower()
    reader = {"dta": pyreadstat.read_dta, "sav": pyreadstat.read_sav}[suffix[1:]]
    _, meta = _read_with_fallback(reader, path, metadataonly=True)
    return meta


def find_siblings(survey_root: Path, dataset: Path) -> list[Path]:
    """The same dataset in other files, best candidate first.

    SPSS carries variable and value labels; a conversion to .dta can drop
    them. When it does, the labels are not missing at all, they are sitting
    in the file the .dta was made from. A .sav ranks before a .dta, and a
    shallower path before a deeper one; the caller still checks each
    candidate for labels before trusting it.

    A file in an archive folder is never a candidate (see
    label_sources.is_archived). An earlier delivery of the same dataset
    can carry labels that the current delivery does not have.
    """
    stem = dataset.stem.lower()
    # A file of the GLD harmonized folder is a GLD output, not the file the
    # NSO delivered (label_sources.is_harmonized_output).
    candidates = [
        path for path in label_sources.walk_unarchived(survey_root)
        if path.is_file() and path != dataset
        and path.suffix.lower() in SIBLING_EXTENSIONS
        and path.stem.lower() == stem
        and not label_sources.is_harmonized_output(survey_root, path)
    ]
    candidates.sort(key=lambda p: (p.suffix.lower() != ".sav",
                                   len(p.parts), str(p)))
    return candidates


def apply_sps_sources(records: list[VariableRecord],
                      survey_root: Path) -> tuple[list[str], int]:
    """Apply every readable .sps. Returns (files read, statements
    skipped across them). Skipped statements are counted, because a
    silent skip is indistinguishable from an absent source. A .sps in
    an archive folder is not read (see label_sources.is_archived)."""
    read: list[str] = []
    skipped = 0
    for candidate in label_sources.walk_unarchived(survey_root):
        if not fnmatch(candidate.name, "*.sps"):
            continue
        if label_sources.is_harmonized_output(survey_root, candidate):
            continue
        if all(r.status == STATUS_COMPLETE for r in records):
            break
        rel_parts = candidate.relative_to(survey_root).parts
        if any(part.startswith(".") for part in rel_parts)                 or "variable_completeness" in rel_parts:
            continue
        harvest, _reason = label_sources.read_sps(candidate)
        if harvest is None:
            continue
        origin = str(candidate.relative_to(survey_root))
        skipped += harvest.skipped_statements + harvest.skipped_groups
        contributed = False
        for record in records:
            name = record.variable.lower()
            label = harvest.variable_labels.get(name)
            mapping = harvest.values.get(name) or {}
            if _apply_exact(record, label, f"{origin} (SPSS syntax)",
                            dict(mapping), f"{origin} (SPSS syntax)"):
                contributed = True
            strings = harvest.string_values.get(name) or {}
            if record.needs_encoding and strings \
                    and not record.string_value_labels:
                record.string_value_labels = dict(strings)
                record.string_labels_source = f"{origin} (SPSS syntax)"
                contributed = True
        if contributed:
            read.append(origin)
    return read, skipped


def find_ddi_candidates(survey_root: Path) -> list[Path]:
    """Every .xml worth sniffing, under the same exclusions the command
    harvest applies: no dotted paths, never this check's own output, and
    nothing in an archive folder (label_sources.is_archived)."""
    out: list[Path] = []
    for path in label_sources.walk_unarchived(survey_root):
        if not fnmatch(path.name, "*.xml") or not path.is_file():
            continue
        if label_sources.is_harmonized_output(survey_root, path):
            continue
        rel_parts = path.relative_to(survey_root).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        if "variable_completeness" in rel_parts:
            continue
        out.append(path)
    return out


def apply_ddi_sources(records: list[VariableRecord], survey_root: Path,
                      dataset: Path) -> tuple[list[str], list[dict]]:
    """Apply every readable DDI. Returns (files read, files skipped).

    A skip is recorded with its reason: a silent skip would be
    indistinguishable from an absent source, and "the DDI answers this
    but was refused" is a finding a person can act on.
    """
    read: list[str] = []
    skipped: list[dict] = []
    for candidate in find_ddi_candidates(survey_root):
        if all(r.status == STATUS_COMPLETE for r in records):
            break
        harvest, reason = label_sources.read_ddi(candidate)
        origin = str(candidate.relative_to(survey_root))             if Path(survey_root) in candidate.parents else candidate.name
        if harvest is None:
            # An arbitrary report XML is not worth a line; a refused
            # codeBook is.
            if reason and "not codeBook" not in reason                     and "no var elements" not in reason:
                skipped.append({"file": origin, "why": reason})
            continue
        contributed = False
        for record in records:
            var = harvest.variable_for(record.variable, Path(dataset).stem)
            if var is None:
                continue
            if _apply_exact(record, var.label, f"{origin} (DDI)",
                            dict(var.values), f"{origin} (DDI)"):
                contributed = True
            if record.needs_encoding and var.string_values \
                    and not record.string_value_labels:
                record.string_value_labels = dict(var.string_values)
                record.string_labels_source = f"{origin} (DDI)"
                contributed = True
        if contributed:
            read.append(origin)
    return read, skipped


def apply_sibling_source(records: list[VariableRecord], meta: Any,
                         origin: str) -> tuple[int, bool]:
    """Fill gaps from a sibling's metadata.

    Returns (how many variables it closed, whether it contributed at all).
    """
    var_labels = dict(getattr(meta, "column_names_to_labels", {}) or {})
    value_labels = dict(getattr(meta, "variable_value_labels", {}) or {})

    closed = 0
    contributed = False
    for record in records:
        was_complete = record.status == STATUS_COMPLETE
        gained = _apply_exact(
            record,
            var_label=(var_labels.get(record.variable) or "").strip() or None,
            var_origin=origin,
            mapping=_normalise_values(value_labels.get(record.variable)),
            map_origin=origin,
        )
        if gained:
            contributed = True
            record.recovered_from_sibling = True
            if not was_complete and record.status == STATUS_COMPLETE:
                closed += 1
    return closed, contributed


def _stata_literal(text: str, max_len: int | None = None) -> tuple[str, list[str]]:
    """A Stata string literal plus the notes on what had to change.

    Stata has no escape for a quote inside a plain "..." string; the legal
    form is a compound double-quoted string, so a label that contains a
    quote is written as `"..."'. Stata expands macros inside BOTH string
    forms, so a backtick or dollar sign cannot be written literally at all;
    it is removed, and the note says so. Every alteration is returned so
    the proposal can declare it above the statement.
    """
    notes: list[str] = []
    cleaned = "".join(ch for ch in str(text) if ch.isprintable())
    if cleaned != str(text):
        notes.append("control characters were removed")
    for ch, name in (("`", "backtick"), ("$", "dollar sign")):
        if ch in cleaned:
            cleaned = cleaned.replace(ch, "")
            notes.append(f"a {name} was removed; Stata expands macros "
                         "inside strings")
    # A compound string cannot contain the closing "' sequence; break it
    # before measuring the length, so the emitted text never exceeds the
    # limit the truncation note promises.
    if "\"'" in cleaned:
        cleaned = cleaned.replace("\"'", "\" '")
        notes.append('a space was inserted after a quote so the '
                     'quote-apostrophe sequence cannot close the string')
    if max_len is not None and len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
        notes.append(f"label truncated to {max_len} characters; "
                     "Stata allows no more")
    if '"' not in cleaned:
        return f'"{cleaned}"', notes
    return f'`"{cleaned}"\'', notes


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
        "* converted from. None of it was inferred. A value-label set below",
        "* keeps every label the dataset already carries and only adds the",
        "* missing ones. Read it, then run it yourself if you agree.",
        "*",
        f"* dataset: {summary['dataset']}",
        f"* written: {summary['checked_at_utc']}",
        "",
        "version 16.0",
        # Stata's `use` reads .dta only; a .sav needs import spss.
        (f'use "{dataset}", clear'
         if dataset.suffix.lower() == ".dta"
         else f'import spss using "{dataset}", clear'),
        "",
    ]
    used_set_names: set[str] = set()
    for record in recoverable:
        name = record["variable"]
        origins = []
        if record.get("proposed_variable_label"):
            origins.append("variable label: "
                           + (record.get("variable_label_source")
                              or "unknown source"))
        if record.get("proposed_value_labels"):
            origins.append("value labels: "
                           + (record.get("value_labels_source")
                              or "unknown source"))
        lines.append(f"* {name}  <- {'; '.join(origins)}")
        if record.get("proposed_variable_label"):
            literal, notes = _stata_literal(
                record["proposed_variable_label"], STATA_VAR_LABEL_MAX)
            if literal == '""':
                # An empty statement would CLEAR the label, not set one.
                lines.append("* (the recovered variable label was only "
                             "characters that cannot be written literally; "
                             "nothing is applied for it)")
            else:
                for note in notes:
                    lines.append(f"* ({note})")
                lines.append(f"label variable {name} {literal}")
        mapping = record.get("proposed_value_labels") or {}
        if mapping:
            # Stata caps a value-label name at 32 characters; keep the names
            # unique when truncation would make two variables collide.
            base = f"{name[:28]}_lbl"
            set_name, suffix = base, 2
            while set_name in used_set_names:
                set_name = f"{base[:32 - 1 - len(str(suffix))]}_{suffix}"
                suffix += 1
            used_set_names.add(set_name)
            pair_parts = []
            pair_notes: list[str] = []
            for value, text in sorted(mapping.items(),
                                      key=lambda kv: int(kv[0])):
                literal, notes = _stata_literal(text)
                if literal == '""' and str(text).strip():
                    note = ("a value label became empty after the removals; "
                            "review it before running")
                    if note not in pair_notes:
                        pair_notes.append(note)
                pair_parts.append(f"{int(value)} {literal}")
                for note in notes:
                    if note not in pair_notes:
                        pair_notes.append(note)
            for note in pair_notes:
                lines.append(f"* (in the value labels: {note})")
            if record.get("non_integer_label_keys"):
                keys = ", ".join(record["non_integer_label_keys"][:8])
                lines.append(f"* (the dataset also labels non-integer "
                             f"values [{keys}]; this define does not carry "
                             "them, review before running)")
            lines.append(f"label define {set_name} {' '.join(pair_parts)}, replace")
            lines.append(f"label values {name} {set_name}")
        lines.append("")

    if dataset.suffix.lower() == ".dta":
        lines += ["* When you are satisfied, save the dataset yourself:",
                  f'* save "{dataset}", replace', ""]
    else:
        lines += ["* When you are satisfied, save your own Stata copy;",
                  "* the original file stays untouched:",
                  f'* save "{dataset.with_suffix(".dta")}", replace', ""]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "apply_labels_PROPOSED.do"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------

CSV_FIELDS = ["variable", "status", "variable_label", "is_categorical",
              "distinct_values", "unlabelled_count", "unlabelled_values",
              "resolution_kind", "resolved_from", "proposed_variable_label"]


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
    # The string_coded count split by its kind: destring or encode.
    stored_as_text = {TEXT_KIND_NUMBERS: 0, TEXT_KIND_CODES: 0}
    for record in summary["variables"]:
        if record.get("status") == STATUS_STRING_CODED:
            stored_as_text[kind_of(record)] += 1
    lines = [
        "# Variable profile completeness",
        "",
        "This check is report only. It did not change the survey's data or "
        "its programs.",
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
        f"| Complete: labelled, or every gap closed by an exact source "
        f"| {counts['complete']} |",
        f"| Of which labelled fully in the dataset itself "
        f"| {counts['labelled_in_dataset']} |",
        f"| No variable label | {counts['no_variable_label']} |",
        f"| Categorical with no value labels | {counts['no_value_labels']} |",
        f"| Stored as text, the values look like numbers (destring; a "
        f"note, not a missing label) | {stored_as_text[TEXT_KIND_NUMBERS]} |",
        f"| Stored as text codes such as M/F (encode; a note, not a "
        f"missing label) | {stored_as_text[TEXT_KIND_CODES]} |",
        f"| Categorical with some values unlabelled | {counts['partial_value_labels']} |",
        f"| Closed fully from an exact source | {counts['closed_by_exact_source']} |",
        f"| Partially recovered, still open | {counts['partially_recovered']} |",
        f"| The source dataset contributed labels | {counts['recovered_from_source_file']} |",
        f"| Still unresolved | {counts['unresolved']} |",
        "",
        "A gap closed from an exact source is not a guess: a do-file, a .dct "
        "dictionary, or the file this dataset was converted from states the "
        "label literally. A gap left unresolved is one nothing in the survey "
        "explains, and it needs a person.",
        "",
    ]
    if summary.get("label_conflicts"):
        lines += ["## Command files that disagree", "",
                  "The later file won, which is what Stata itself would "
                  "do. A person should check the loser was not the "
                  "better source (a second language, an older version).",
                  ""]
        lines += [f"* {conflict}"
                  for conflict in summary["label_conflicts"][:20]]
        lines.append("")
    if summary.get("source_file_checked"):
        lines += [f"Source dataset compared: `{summary['source_file_checked']}`",
                  ""]

    unresolved = [r for r in summary["variables"]
                  if r["status"] != STATUS_COMPLETE]
    if unresolved:
        lines += ["## Variables still needing documentation", "",
                  "| Variable | What is missing | Values seen |", "|---|---|---|"]
        for record in unresolved[:200]:
            shown = record["unlabelled_values"][:12] \
                or record["observed_values"][:12]
            values = ", ".join(str(v) for v in shown)
            hidden = record.get("unlabelled_count", 0) - len(
                record["unlabelled_values"][:12])
            if record["unlabelled_values"] and hidden > 0:
                values += f", … ({record['unlabelled_count']} unlabelled in total)"
            missing = record["status"]
            if record.get("label_repeats_name"):
                text = str(record["label_repeats_name"]).replace("|", "\\|")
                missing += ("; the file's label only repeats the variable "
                            f"name ({text})")
            if record["status"] == STATUS_STRING_CODED:
                kind = kind_of(record)
                missing = f"{TEXT_KIND_NOTES[kind]}. {TEXT_NOTE}"
                missing += (" Check for leading zeroes first: destring drops "
                            "them." if kind == TEXT_KIND_NUMBERS else
                            " Preserve the original codes.")
                mapping = record.get("string_value_labels") or {}
                if mapping:
                    pairs = "; ".join(f"{k} = {v}" for k, v in
                                      sorted(mapping.items())[:8])
                    source = record.get("string_labels_source") or "a source"
                    missing += f". Documented mapping from {source}: {pairs}"
            lines.append(f"| `{record['variable']}` | {missing} | {values} |")
        lines.append("")

    recovered = [r for r in summary["variables"]
                 if r.get("resolution_kind") == "exact"]
    if recovered:
        lines += ["## Recovered exactly", "",
                  "| Variable | Label | Closed | From |", "|---|---|---|---|"]
        for record in recovered[:200]:
            label = record.get("proposed_variable_label") or "(value labels)"
            done = "fully" if record.get("closed_by_source") else "partly"
            lines.append(f"| `{record['variable']}` | {label} | {done} | "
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


def find_stata_datasets(survey_root: Path) -> list[Path]:
    """Every .dta directly inside a Data/Stata folder of the survey, sorted.

    The result is sorted(survey_root.rglob("Data/Stata/*.dta")) without the
    archived paths. An earlier delivery copied to
    Data/Archive/<name>/Data/Stata is therefore not checked.
    """
    root = Path(survey_root)
    same = os.path.normcase
    return [path for path in label_sources.walk_unarchived(root)
            if fnmatch(path.name, "*.dta")
            and same(path.parent.name) == same("Stata")
            and same(path.parent.parent.name) == same("Data")
            and len(path.relative_to(root).parts) >= 3]


def output_dir_for(dataset: Path, survey: Path, out_root: Path,
                   several: bool) -> Path:
    """One report folder per dataset, mirroring the dataset's folder path so
    two same-stem files in different folders never overwrite each other. A
    dataset outside the survey root keeps its parent folder's name in the
    path for the same reason."""
    if not several:
        return out_root
    if survey in dataset.parents:
        rel = dataset.relative_to(survey)
        return out_root.joinpath(*rel.parent.parts, rel.stem)
    if dataset.parent.name:
        return out_root / f"{dataset.parent.name}_{dataset.stem}"
    return out_root / dataset.stem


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
        datasets = find_stata_datasets(survey)
    if not datasets:
        sys.exit("no .dta found; give --dataset explicitly")

    out_root = args.out.resolve() if args.out else survey / "variable_completeness"
    for dataset in datasets:
        summary = check(survey, dataset)
        out_dir = output_dir_for(dataset, survey, out_root,
                                 several=len(datasets) > 1)
        written = write_reports(summary, out_dir)
        do_file = write_apply_labels_do(summary, dataset, out_dir)
        counts = summary["counts"]
        print(f"\n{dataset.name}: "
              f"{counts['complete']}/{counts['variables']} complete "
              f"({counts['labelled_in_dataset']} labelled in the dataset, "
              f"{counts['closed_by_exact_source']} closed from exact sources), "
              f"{counts['partially_recovered']} partially recovered, "
              f"{counts['unresolved']} unresolved")
        print(f"  report: {written['md']}")
        if do_file:
            print(f"  proposed label recovery (NOT run): {do_file}")


if __name__ == "__main__":
    main()
