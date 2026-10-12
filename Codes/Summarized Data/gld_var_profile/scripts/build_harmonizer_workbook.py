from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

import pandas as pd


# This script is also copied into a survey's Work folder and loaded directly
# by tests, so resolve its shared identity helper beside the script itself.
_identity_spec = importlib.util.spec_from_file_location(
    "gld_category_identity", Path(__file__).with_name("category_identity.py"))
_identity = importlib.util.module_from_spec(_identity_spec)
_identity_spec.loader.exec_module(_identity)


PROJECT_ROOT = Path.cwd()
DEFAULT_OUTPUT_STUB = "geo_2023_raw"


SECTION_LABELS = {
    "ids": "ID",
    "survey_timing": "survey timing",
    "demographics": "demographics",
    "geography": "geography",
    "education": "education",
    "labor": "labor status",
    "hours": "hours of work",
    "earnings": "labor income",
    "occupation": "occupation",
    "industry": "industry",
    "migration": "migration",
    "weights": "weight",
}

INSTRUCTIONS = [
    {
        "topic": "Purpose",
        "note": "This workbook is a review aid for GLD harmonization. It summarizes raw metadata and observed categories; it does not decide final harmonized variables.",
    },
    {
        "topic": "Candidate targets",
        "note": "likely_gld_target is a machine-generated lead using GLD variable names. It must be checked against the questionnaire, raw value labels, skip patterns, and distributions.",
    },
    {
        "topic": "Review status",
        "note": "Use harmonizer_review_status, selected_gld_target, and harmonizer_note to record the human decision. The default status is not_reviewed.",
    },
    {
        "topic": "Safe use",
        "note": "Do not copy candidate targets directly into a harmonization do-file without documenting the evidence behind the coding decision.",
    },
    {
        "topic": "Refreshing a review",
        "note": "Refreshes preserve review decisions and proposed labels by dataset, variable, and category. Changed or removed rows are retained in review_archive; changed variables need review again. Other sheets remain in the workbook.",
    },
]

COLUMN_DICTIONARY = [
    {
        "sheet": "raw_variable_profile",
        "column": "source_dataset",
        "definition": "Raw Stata file where the variable appears.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "variable",
        "definition": "Raw variable name in the source dataset.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "original_source_file",
        "definition": "Original file verified against the saved conversion record; blank when unverified.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "original_variable_name",
        "definition": "Exact original column header before conversion. The variable column remains the actual Stata name.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "original_column_ordinal",
        "definition": "One-based column position in the original input, recorded during conversion.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "name_mapping_status",
        "definition": "Whether the conversion record matches the current original and Stata files: verified, stale, invalid or unverified.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "variable_label",
        "definition": "Variable label stored in the raw Stata file.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "likely_gld_section",
        "definition": "Machine-generated GLD topic area suggested from the raw variable name, label, and type.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "likely_gld_target",
        "definition": "Machine-generated GLD variable-name lead. This is not a final harmonization decision.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "candidate_strength",
        "definition": "Rule-based confidence flag for the candidate lead: strong or moderate candidates are shown in this sheet.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "candidate_reason",
        "definition": "Short explanation of why the raw variable was suggested as relevant to the GLD target.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "candidate_use",
        "definition": "Reminder that candidate targets are leads to verify before coding, not approved mappings.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "harmonizer_review_status",
        "definition": "Human review status. Default is not_reviewed; harmonizers can update this after checking the questionnaire and data.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "selected_gld_target",
        "definition": "Human-selected GLD target variable, if the harmonizer accepts or revises the candidate lead.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "harmonizer_note",
        "definition": "Human note documenting the evidence, caveat, or reason for accepting/rejecting a candidate.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "storage_type",
        "definition": "Stata storage type of the raw variable, such as byte, int, long, float, double, or str#.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "display_format",
        "definition": "Stata display format attached to the raw variable.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "value_label_name",
        "definition": "Name of the Stata value-label set attached to the raw variable, if any.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "total_obs",
        "definition": "Total observations in the source dataset.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "nonmissing",
        "definition": "Number of observations with nonmissing values for the raw variable.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "missing",
        "definition": "Number of observations with missing values for the raw variable.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "distinct_nonmissing",
        "definition": "Number of distinct nonmissing values observed for the raw variable.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "mean",
        "definition": "Mean for numeric raw variables; blank for string variables.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "min",
        "definition": "Minimum for numeric raw variables; blank for string variables.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "max",
        "definition": "Maximum for numeric raw variables; blank for string variables.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "rule_based_type",
        "definition": "Descriptive type assigned by the profiler, such as numeric_id, binary, categorical, continuous, or text_string.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "classification_reason",
        "definition": "Explanation of the rule used to assign rule_based_type.",
    },
    {
        "sheet": "raw_variable_profile",
        "column": "review_flag",
        "definition": "Additional profiler warning for variables that deserve closer human inspection.",
    },
    {
        "sheet": "categorical_values",
        "column": "source_dataset",
        "definition": "Raw Stata file where the categorical variable appears.",
    },
    {
        "sheet": "categorical_values",
        "column": "variable",
        "definition": "Raw variable name whose observed categories are listed.",
    },
    {
        "sheet": "categorical_values",
        "column": "variable_label",
        "definition": "Variable label stored in the raw Stata file.",
    },
    {
        "sheet": "categorical_values",
        "column": "raw_value",
        "definition": "Lossless observed raw code or string category, stored as text. value_kind identifies numeric versus string codes.",
    },
    {
        "sheet": "categorical_values",
        "column": "value_kind",
        "definition": "Source category type: string or numeric. Digit-only strings retain leading zeros and remain distinct from numeric codes.",
    },
    {
        "sheet": "categorical_values",
        "column": "value_label",
        "definition": "Source value label or string category; blank for numeric codes without a label. label_source distinguishes raw, missing, and proposed labels.",
    },
    {
        "sheet": "categorical_values",
        "column": "n_obs",
        "definition": "Number of observations with this raw value in the source dataset.",
    },
]

REVIEW_COLUMNS = ("harmonizer_review_status", "selected_gld_target", "harmonizer_note")
ORIGINAL_NAME_COLUMNS = ("original_source_file", "original_variable_name",
                         "original_column_ordinal", "name_mapping_status")
PROFILE_SHEET = "raw_variable_profile"
VALUES_SHEET = "categorical_values"
BUILD_MARKER_SHEET = "_gld_profile_build"


def _text(value) -> str:
    return "" if pd.isna(value) else str(value)


def _same(left, right) -> bool:
    if not _text(left) and not _text(right):
        return True
    return left == right


def _row_key(row: dict, sheet: str, *, metadata: dict | None = None) -> tuple:
    key = (_text(row.get("source_dataset")), _text(row.get("variable")))
    if sheet == VALUES_SHEET:
        kind = _identity.value_kind(row, (metadata or {}).get(key, {}))
        key += (_identity.value_key(row.get("raw_value"), kind),)
    return key


def _letters_and_digits(value) -> str:
    return "".join(ch for ch in str("" if value is None else value).casefold()
                   if ch.isalnum())


def label_repeats_name(name, label) -> bool:
    """True when a variable label only repeats the variable name.

    The comparison folds the case and removes every character that is not
    a letter or a digit, so the label "Q1.03" repeats the name q1_03. Such
    a label is no label. This is a copy of category_labels.is_name_as_label
    in Codes/varprofile, because these scripts are copied into the survey
    and run there. Change them together.
    """
    folded = _letters_and_digits(label)
    return bool(folded) and folded == _letters_and_digits(name)


def _label_repeats_code(row: dict, label: str, metadata: dict, key: tuple) -> bool:
    try:
        return _row_key({**row, "raw_value": label}, VALUES_SHEET, metadata=metadata) == key
    except ValueError:
        # A nonnumeric legacy label may be a person's work. It is not the old
        # numeric display fallback and must remain eligible for preservation.
        return False


def validate_identities(sheets: dict[str, pd.DataFrame]) -> dict:
    """Validate new rows even on a first build, before opening any old workbook."""
    metadata = {}
    for row in sheets[PROFILE_SHEET].to_dict("records"):
        key = _row_key(row, PROFILE_SHEET)
        if not all(key):
            raise ValueError(f"missing profile identity: {key}")
        if key in metadata:
            raise ValueError(f"duplicate review identity in {PROFILE_SHEET}: {key}")
        metadata[key] = row
    seen = set()
    kinds = []
    for row in sheets[VALUES_SHEET].to_dict("records"):
        variable_key = _row_key(row, PROFILE_SHEET)
        if variable_key not in metadata:
            raise ValueError(f"category has no variable profile: {variable_key}")
        key = _row_key(row, VALUES_SHEET, metadata=metadata)
        if key in seen:
            raise ValueError(f"duplicate review identity in {VALUES_SHEET}: {key}")
        seen.add(key)
        kinds.append(_identity.value_kind(row, metadata[variable_key]))
    sheets[VALUES_SHEET]["value_kind"] = kinds
    return metadata


def prepare_labels(profile: pd.DataFrame, categorical: pd.DataFrame) -> None:
    """Separate numeric display fallbacks from actual source labels.

    Both engines' CSVs repeat the code when no label set is attached.
    The profile's metadata distinguishes that fallback from a genuine
    source label such as the literal string "1".
    """
    metadata = {_row_key(row, PROFILE_SHEET): row
                for row in profile.to_dict("records")}
    profile["variable_label"] = profile["variable_label"].astype(object)
    categorical["value_label"] = categorical["value_label"].astype(object)
    for index, row in categorical.iterrows():
        raw = metadata.get(_row_key(row, PROFILE_SHEET), {})
        if (raw and _identity.value_kind(row, raw) == "numeric"
                and not _text(raw.get("value_label_name"))):
            categorical.at[index, "value_label"] = ""
    for frame, label in ((profile, "variable_label"),
                         (categorical, "value_label")):
        frame["label_source"] = frame[label].map(
            lambda value: "raw" if _text(value).strip() else "missing")


def preserve_review(sheets: dict[str, pd.DataFrame], previous) -> list[dict]:
    """Carry review by identity; keep a readable record of source changes.

    Generated metadata refreshes. Human columns and labels fill the same
    identities in the new tables. Removed identities and changed source
    rows stay in an archive, so a source revision cannot erase the only
    copy of a review decision.
    """
    archive = []
    changed_variables = set()
    changed_categories = set()
    source_metadata = {_row_key(row, PROFILE_SHEET): row
                       for row in sheets[PROFILE_SHEET].to_dict("records")}
    previous_metadata = {}
    if PROFILE_SHEET in previous.sheetnames:
        rows = list(previous[PROFILE_SHEET].values)
        if rows:
            previous_metadata = {
                _row_key(record, PROFILE_SHEET): record
                for record in (dict(zip(rows[0], row)) for row in rows[1:])}

    def identity(row, name, metadata):
        return _row_key(row, name, metadata=metadata)

    refreshed_at = datetime.now(timezone.utc).isoformat()
    for name, label in ((PROFILE_SHEET, "variable_label"),
                        (VALUES_SHEET, "value_label")):
        if name not in previous.sheetnames:
            continue
        rows = list(previous[name].values)
        if not rows:
            continue
        old_rows = [dict(zip(rows[0], row)) for row in rows[1:]
                    if any(value is not None for value in row)]
        fresh = sheets[name]
        for column in (label, *REVIEW_COLUMNS):
            if column in fresh:
                fresh[column] = fresh[column].astype(object)
        fresh_rows = fresh.to_dict("records")
        new_by_key = {}
        current_by_index = dict(zip(fresh.index, fresh_rows))
        for index, row in current_by_index.items():
            key = identity(row, name, source_metadata)
            if key in new_by_key:
                raise ValueError(f"duplicate review identity in {name}: {key}")
            new_by_key[key] = index
        seen = set()
        for old in old_rows:
            key = identity(old, name, previous_metadata)
            if key in seen:
                raise ValueError(f"duplicate existing review identity in {name}: {key}")
            seen.add(key)
            index = new_by_key.get(key)
            reason = "row no longer present" if index is None else ""
            if index is not None:
                current = current_by_index[index]
                fields = (("storage_type", "value_label_name", "rule_based_type",
                           "total_obs", "nonmissing", "missing", "distinct_nonmissing",
                           "mean", "min", "max", "original_source_file", "original_variable_name",
                           "original_column_ordinal", "name_mapping_status") if name == PROFILE_SHEET
                          else ("n_obs",))
                altered = [field for field in fields
                           if (field in old and field in current or field in ORIGINAL_NAME_COLUMNS)
                           and not _same(old.get(field), current.get(field))]
                old_label, new_label = _text(old.get(label)), _text(current.get(label))
                if name == PROFILE_SHEET and label_repeats_name(
                        current.get("variable"), new_label):
                    # The source's label only repeats the name, so it is no
                    # label. A proposal or a review that filled it is kept,
                    # as one that filled a blank cell is kept.
                    new_label = ""
                origin = _text(old.get("label_source"))
                fresh_origin = _text(current.get("label_source"))
                # A label-review decision applies to the proposal/source gap
                # the reviewer saw. If a later raw-data revision supplies an
                # authoritative label, archive that old decision instead of
                # letting an approval or rejection attach to new source text.
                authoritative_label_arrived = bool(
                    new_label and fresh_origin == "raw" and origin != "raw"
                )
                if name == VALUES_SHEET and not new_label and origin in ("", "raw"):
                    # Before provenance was added, no-set numeric codes
                    # were copied into value_label. Do not adopt those
                    # legacy display fallbacks as a person's decision.
                    source = source_metadata.get(key[:2], {})
                    old_source = previous_metadata.get(key[:2], {})
                    if (source and old_source
                            and not _text(source.get("value_label_name"))
                            and not _text(old_source.get("value_label_name"))
                            and not _text(source.get("storage_type")).startswith("str")
                            and not _text(old_source.get("storage_type")).startswith("str")
                            and _label_repeats_code(old, old_label, previous_metadata, key)):
                        old_label = ""
                # Source labels win conflicts. A proposal only occupies
                # a source gap; when the source changes we retain its
                # previous value in the archive for a person to inspect.
                labels_differ = not _same(old.get(label), current.get(label))
                if ((origin == "raw" and old_label and labels_differ)
                        or (new_label and labels_differ)):
                    altered.append(label)
                if authoritative_label_arrived and "label_source" not in altered:
                    altered.append("label_source")
                if altered:
                    reason = "source changed: " + ", ".join(altered)
                for column in REVIEW_COLUMNS:
                    if column in old:
                        if column not in fresh:
                            fresh[column] = ""
                        fresh.at[index, column] = old[column]
                # Custom review columns also belong to the person.
                for column, value in old.items():
                    if (column and column not in current and column not in REVIEW_COLUMNS
                            and column not in ORIGINAL_NAME_COLUMNS):
                        if (column == "label_review_status"
                                and authoritative_label_arrived):
                            continue
                        if column not in fresh:
                            fresh[column] = ""
                        fresh.at[index, column] = value
                if not new_label and old_label and origin != "raw":
                    fresh.at[index, label] = old_label
                    fresh.at[index, "label_source"] = (
                        "reviewed" if origin in ("", "missing") else origin)
                if reason:
                    changed_variables.add(key[:2])
            if reason:
                archive.append({"archived_at_utc": refreshed_at,
                                "sheet": name, "reason": reason, **old})
                if name == VALUES_SHEET:
                    changed_categories.add(key[:2])
        if name == VALUES_SHEET:
            changed_categories.update(key[:2] for key in new_by_key.keys() - seen
                                      if key[:2] in previous_metadata)
    changed_variables.update(changed_categories)
    archived_profiles = {_row_key(row, PROFILE_SHEET) for row in archive
                         if row["sheet"] == PROFILE_SHEET}
    for key in sorted(changed_categories - archived_profiles):
        if key in previous_metadata:
            archive.append({"archived_at_utc": refreshed_at,
                            "sheet": PROFILE_SHEET,
                            "reason": "category values changed", **previous_metadata[key]})
    profile = sheets[PROFILE_SHEET]
    for index, row in profile.iterrows():
        if _row_key(row, PROFILE_SHEET) in changed_variables:
            profile.at[index, "harmonizer_review_status"] = "needs_review"
    variable_labels = {_row_key(row, PROFILE_SHEET): row["variable_label"]
                       for row in profile.to_dict("records")}
    categories = sheets[VALUES_SHEET]
    for index, row in categories.iterrows():
        if not _text(row.get("variable_label")):
            categories.at[index, "variable_label"] = variable_labels.get(
                _row_key(row, PROFILE_SHEET), "")
    return archive


def write_workbook(path: Path, sheets: dict[str, pd.DataFrame], *,
                   build_id: str | None = None) -> None:
    """Publish a complete refresh, retaining the old file on any failure."""
    import openpyxl

    validate_identities(sheets)
    path.parent.mkdir(parents=True, exist_ok=True)
    def fingerprint():
        return hashlib.sha256(path.read_bytes()).digest() if path.exists() else None

    original_fingerprint = fingerprint()
    previous = openpyxl.load_workbook(path) if path.exists() else None
    archive = []
    try:
        if previous is not None:
            archive = preserve_review(sheets, previous)
            if archive and "review_archive" in previous.sheetnames:
                rows = list(previous["review_archive"].values)
                if rows:
                    archive = [dict(zip(rows[0], row)) for row in rows[1:]] + archive
    finally:
        if previous is not None:
            previous.close()
    if archive:
        sheets["review_archive"] = pd.DataFrame(archive)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=path.stem + ".", suffix=".part.xlsx", dir=path.parent)
    os.close(descriptor)
    temp = Path(temp_name)
    try:
        options = {}
        if path.exists():
            # Starting from a copy retains the person's other sheets and
            # their formatting; only generated tables are replaced.
            shutil.copy2(path, temp)
            options = {"mode": "a", "if_sheet_exists": "replace"}
        with pd.ExcelWriter(temp, engine="openpyxl", **options) as writer:
            for name, frame in sheets.items():
                frame.to_excel(writer, index=False, sheet_name=name)
                # Excel formulas, numeric inference, and its 32,767-character
                # cell limit must not silently reinterpret generated text.
                sheet = writer.book[name]
                for row_index, row in enumerate(frame.itertuples(index=False, name=None), 2):
                    for column_index, value in enumerate(row, 1):
                        column = frame.columns[column_index - 1]
                        if column == "raw_value" and not pd.isna(value):
                            value = str(value)
                        if isinstance(value, str):
                            if len(value) > 32767:
                                raise ValueError(f"{name}.{column} exceeds Excel's text cell limit; "
                                                 "complete values remain in the profile CSVs")
                            cell = sheet.cell(row_index, column_index)
                            cell.value = value
                            cell.data_type = "s"
                            if column == "raw_value":
                                cell.number_format = "@"
            if BUILD_MARKER_SHEET in writer.book.sheetnames:
                del writer.book[BUILD_MARKER_SHEET]
            if build_id is not None:
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", build_id):
                    raise ValueError("invalid profile build identifier")
                marker = writer.book.create_sheet(BUILD_MARKER_SHEET)
                marker.append(["key", "value"])
                marker.append(["schema_version", "1"])
                marker.append(["build_id", build_id])
                marker.sheet_state = "veryHidden"
        # Validate the complete ZIP before replacing a usable workbook.
        check = openpyxl.load_workbook(temp, read_only=True)
        check.close()
        if fingerprint() != original_fingerprint:
            raise RuntimeError("the workbook changed during refresh; the newer workbook "
                               "was kept. Close it and retry the refresh.")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    if archive:
        print(f"Review history retained in {path.name}: review_archive.")


def read_csv_flexible(path: Path) -> pd.DataFrame:
    # Most columns are identities or source text. Inference would turn '01'
    # into 1 and literal 'NA' into missing before metadata could distinguish it.
    try:
        frame = pd.read_csv(path, encoding="utf-8", dtype=str, keep_default_na=False)
    except UnicodeDecodeError:
        frame = pd.read_csv(path, encoding="latin-1", dtype=str, keep_default_na=False)
    for column in ("total_obs", "nonmissing", "missing", "distinct_nonmissing",
                   "mean", "min", "max", "n_obs", "candidate_score"):
        if column in frame:
            frame[column] = pd.to_numeric(frame[column].replace("", None), errors="raise")
    return frame


def build_profile_with_sections(
    profile: pd.DataFrame, candidates: pd.DataFrame
) -> pd.DataFrame:
    candidates = candidates.copy()

    # Only keep genuinely useful routing hints for the profile sheet.
    if candidates.empty or "candidate_strength" not in candidates.columns:
        profile["likely_gld_section"] = ""
        profile["likely_gld_target"] = ""
        profile["candidate_strength"] = ""
        profile["candidate_reason"] = ""
        profile["candidate_use"] = ""
        profile["harmonizer_review_status"] = "not_reviewed"
        profile["selected_gld_target"] = ""
        profile["harmonizer_note"] = ""
        return profile

    candidates = candidates[candidates["candidate_strength"].isin(["strong", "moderate"])].copy()

    if candidates.empty:
        profile["likely_gld_section"] = ""
        profile["likely_gld_target"] = ""
        profile["candidate_strength"] = ""
        profile["candidate_reason"] = ""
        profile["candidate_use"] = ""
        profile["harmonizer_review_status"] = "not_reviewed"
        profile["selected_gld_target"] = ""
        profile["harmonizer_note"] = ""
        return profile

    candidates["likely_gld_section"] = candidates["gld_domain"].map(SECTION_LABELS).fillna("")

    candidates = candidates.sort_values(
        by=["raw_file", "raw_var", "candidate_score", "candidate_strength"],
        ascending=[True, True, False, True],
    )

    top = candidates.drop_duplicates(subset=["raw_file", "raw_var"], keep="first")[
        ["raw_file", "raw_var", "likely_gld_section", "gld_target", "candidate_strength", "candidate_reason"]
    ].rename(
        columns={
            "raw_file": "source_dataset",
            "raw_var": "variable",
            "gld_target": "likely_gld_target",
            "candidate_strength": "candidate_strength",
            "candidate_reason": "candidate_reason",
        }
    )

    merged = profile.merge(top, on=["source_dataset", "variable"], how="left")
    merged["likely_gld_section"] = merged["likely_gld_section"].fillna("")
    merged["likely_gld_target"] = merged["likely_gld_target"].fillna("")
    merged["candidate_strength"] = merged["candidate_strength"].fillna("")
    merged["candidate_reason"] = merged["candidate_reason"].fillna("")
    merged["candidate_use"] = merged["likely_gld_target"].apply(
        lambda x: "candidate_only_verify_before_coding" if x else ""
    )
    merged["harmonizer_review_status"] = "not_reviewed"
    merged["selected_gld_target"] = ""
    merged["harmonizer_note"] = ""

    cols = [
        "source_dataset",
        "variable",
        "variable_label",
        "likely_gld_section",
        "likely_gld_target",
        "candidate_strength",
        "candidate_reason",
        "candidate_use",
        "harmonizer_review_status",
        "selected_gld_target",
        "harmonizer_note",
        "storage_type",
        "display_format",
        "value_label_name",
        "total_obs",
        "nonmissing",
        "missing",
        "distinct_nonmissing",
        "mean",
        "min",
        "max",
        "rule_based_type",
        "classification_reason",
        "review_flag",
    ]
    cols.extend(name for name in ORIGINAL_NAME_COLUMNS
                if name in merged.columns)
    return merged[cols]


def build_instructions_sheet() -> pd.DataFrame:
    return pd.DataFrame(INSTRUCTIONS)


def build_column_dictionary_sheet() -> pd.DataFrame:
    return pd.DataFrame(COLUMN_DICTIONARY)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build the harmonizer-facing workbook from the raw variable "
            "profile, categorical-value dictionary, and GLD candidate hints."
        )
    )
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--output-stub", default=DEFAULT_OUTPUT_STUB)
    parser.add_argument("--profile-csv", type=Path)
    parser.add_argument("--categorical-csv", type=Path)
    parser.add_argument("--candidate-csv", type=Path)
    parser.add_argument("--out-xlsx", type=Path)
    parser.add_argument("--build-id", help="Current profile build identity for a verified completion receipt")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    profile_csv = args.profile_csv or (
        args.project_root / "output" / "csv" / f"{args.output_stub}_variable_profile_combined.csv"
    )
    categorical_csv = args.categorical_csv or (
        args.project_root / "output" / "categorical_csv" / f"{args.output_stub}_categorical_breakdown_combined.csv"
    )
    candidate_csv = args.candidate_csv or (
        args.project_root / "output" / "candidate_csv" / f"{args.output_stub}_gld_candidate_mapping.csv"
    )
    out_xlsx = args.out_xlsx or (
        args.project_root / "output" / f"{args.output_stub}_harmonizer_workbook.xlsx"
    )

    profile = read_csv_flexible(profile_csv)
    categorical = read_csv_flexible(categorical_csv)
    candidates = read_csv_flexible(candidate_csv)

    profile_sheet = build_profile_with_sections(profile, candidates)
    categorical_sheet = categorical.copy()
    prepare_labels(profile_sheet, categorical_sheet)
    instructions_sheet = build_instructions_sheet()
    column_dictionary_sheet = build_column_dictionary_sheet()

    write_workbook(out_xlsx, {
        "instructions": instructions_sheet,
        "column_dictionary": column_dictionary_sheet,
        PROFILE_SHEET: profile_sheet,
        VALUES_SHEET: categorical_sheet,
    }, build_id=args.build_id)

    if args.build_id:
        out_xlsx.with_suffix(".built.json").write_text(json.dumps({
            "build_id": args.build_id,
            "workbook_sha256": hashlib.sha256(out_xlsx.read_bytes()).hexdigest(),
        }), encoding="utf-8")

    print(out_xlsx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
