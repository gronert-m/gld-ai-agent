"""Validate and review questionnaire-derived label proposals.

The statistical profile, questionnaire manifest, and existing review artifact
remain the sources of truth.  This module accepts only proposals that point to
those exact inputs.  It never edits a profile workbook or a data file; callers
can use :func:`review_items` and :func:`apply_review_selections` to build the
small, identity-based change set for a later workbook integration step.

CHANGED (2026-10-02, label fill build): a proposal holds a variable label
only. The schema (version 2.0) refuses a category mapping. Category labels
that a person already reviewed stay, and the exact category labels of the
NSO's own files reach the workbook through workbook_labels. Owner,
2026-10-01: "make sure it only does the label for the variable not the
categories". Labelled codes go to the model for context only, and an
unlabelled code is sent as a count. Free-text values are never enumerated
here.

A bulk accept needs more than an exact question id (the bulk rule of
_prepare_grounded_proposal): a cited file must hold the variable name and the
label in one row, and on a cited PDF page the quoted wording must follow a
printed copy of the question id.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from typing import Any, Iterable, Mapping, Sequence
import unicodedata

from jsonschema import Draft7Validator

import category_labels
import reviewed_labels as reviewed_label_module
import workbook_labels
import workbook_metadata


# CHANGED (2026-10-02, label fill build): 2.0 holds variable labels only. A
# pending 1.0 packet fails as stale, so its review stops.
SCHEMA_VERSION = "2.0"
SCHEMA_PATH = (
    Path(__file__).resolve().parent
    / "schemas"
    / "questionnaire-label-proposals.schema.json"
)
CATEGORY_ENUMERATION_MAX = 40
VISUAL_ONLY_LIMITATION = (
    "Questionnaire wording could not be matched to a machine-readable page; "
    "inspect the cited page before accepting this label."
)
# The limitations of the bulk rule (_exact_evidence_problem). Each one says
# what the cited evidence lacks, so the item goes to item-level review.
EXACT_ROW_LIMITATION = (
    "No row of the cited file holds both the variable name and this label; "
    "check the label before accepting it."
)
EXACT_SHEET_LIMITATION = (
    "Another sheet or table of the cited file lists this variable name "
    "without this label; check which one applies before accepting it."
)
EXACT_PAGE_LIMITATION = (
    "The quoted wording does not follow a printed copy of the question id "
    "on the cited page; check the question before accepting this label."
)
# The quoted wording must start at most this many characters after the
# printed question id (a choice of the safety critic, spec 7.2).
EXACT_ID_WINDOW = 40
_WORKBOOK_SUFFIXES = frozenset({".xls", ".xlsx", ".xlsm"})

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DIGIT_CODE = re.compile(r"^[+-]?\d+$")
_WINDOWS_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
_CATEGORY_TYPES = {
    "binary",
    "binary_string",
    "categorical",
    "categorical_string",
}


class QuestionnaireLabelsError(ValueError):
    """A questionnaire-label artifact or one of its trusted inputs is invalid."""


def _canonical_bytes(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        raise QuestionnaireLabelsError(
            "questionnaire-label content is not canonical JSON"
        ) from None


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _sorted_records(rows: Sequence[Mapping[str, Any]], label: str) -> list[dict]:
    if isinstance(rows, (str, bytes)) or not isinstance(rows, Sequence):
        raise QuestionnaireLabelsError(f"{label} must be a sequence of records")
    result = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise QuestionnaireLabelsError(f"{label} contains a malformed record")
        result.append(deepcopy(dict(row)))
    result.sort(key=lambda row: _canonical_bytes(row))
    return result


def _safe_ref(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise QuestionnaireLabelsError("questionnaire manifest has an invalid ref")
    if value.startswith("/") or _WINDOWS_ABSOLUTE.match(value) or "\\" in value:
        raise QuestionnaireLabelsError("questionnaire manifest has an unsafe ref")
    path = PurePosixPath(value)
    if any(part in {"", ".", ".."} for part in path.parts):
        raise QuestionnaireLabelsError("questionnaire manifest has an unsafe ref")
    return value


def _validated_manifest(manifest: Mapping[str, Any]) -> tuple[dict, dict[str, int]]:
    if not isinstance(manifest, Mapping):
        raise QuestionnaireLabelsError("questionnaire manifest is malformed")
    candidate = deepcopy(dict(manifest))
    # CHANGED (2026-09-29, lstatus MVP): an optional "files" list holds the
    # non-PDF questionnaire files. Each one counts as one page for a citation.
    if set(candidate) not in ({"source", "documents"},
                              {"source", "documents", "files"}):
        raise QuestionnaireLabelsError("questionnaire manifest is malformed")
    if candidate["source"] not in {"docreview", "questionnaire_folder", "none"}:
        raise QuestionnaireLabelsError("questionnaire manifest has an invalid source")
    documents = candidate["documents"]
    if not isinstance(documents, list):
        raise QuestionnaireLabelsError("questionnaire manifest is malformed")
    page_counts: dict[str, int] = {}
    refs: set[str] = set()
    normalized = []
    for document in documents:
        if not isinstance(document, Mapping) or set(document) != {
            "id", "ref", "sha256", "size", "pages"
        }:
            raise QuestionnaireLabelsError("questionnaire manifest has a malformed document")
        item = deepcopy(dict(document))
        identifier = item["id"]
        if not isinstance(identifier, str) or not identifier or identifier in page_counts:
            raise QuestionnaireLabelsError("questionnaire manifest has duplicate document ids")
        ref = _safe_ref(item["ref"])
        if ref in refs:
            raise QuestionnaireLabelsError("questionnaire manifest has duplicate document refs")
        if not isinstance(item["sha256"], str) or not _SHA256.fullmatch(item["sha256"]):
            raise QuestionnaireLabelsError("questionnaire manifest has an invalid fingerprint")
        if isinstance(item["size"], bool) or not isinstance(item["size"], int) \
                or item["size"] < 0:
            raise QuestionnaireLabelsError("questionnaire manifest has an invalid size")
        if isinstance(item["pages"], bool) or not isinstance(item["pages"], int) \
                or item["pages"] < 1:
            raise QuestionnaireLabelsError("questionnaire manifest has an invalid page count")
        page_counts[identifier] = item["pages"]
        refs.add(ref)
        normalized.append(item)
    files = candidate.get("files", [])
    if not isinstance(files, list) or ("files" in candidate and not files):
        raise QuestionnaireLabelsError("questionnaire manifest is malformed")
    normalized_files = []
    for document in files:
        if not isinstance(document, Mapping) or set(document) != {
            "id", "ref", "sha256", "size"
        }:
            raise QuestionnaireLabelsError("questionnaire manifest has a malformed file")
        item = deepcopy(dict(document))
        identifier = item["id"]
        if not isinstance(identifier, str) or not identifier or identifier in page_counts:
            raise QuestionnaireLabelsError("questionnaire manifest has duplicate document ids")
        ref = _safe_ref(item["ref"])
        if ref in refs:
            raise QuestionnaireLabelsError("questionnaire manifest has duplicate document refs")
        if not isinstance(item["sha256"], str) or not _SHA256.fullmatch(item["sha256"]):
            raise QuestionnaireLabelsError("questionnaire manifest has an invalid fingerprint")
        if isinstance(item["size"], bool) or not isinstance(item["size"], int) \
                or item["size"] < 1:
            raise QuestionnaireLabelsError("questionnaire manifest has an invalid size")
        page_counts[identifier] = 1
        refs.add(ref)
        normalized_files.append(item)
    listed = normalized or normalized_files
    if candidate["source"] == "none" and listed:
        raise QuestionnaireLabelsError("questionnaire manifest source disagrees with documents")
    if candidate["source"] != "none" and not listed:
        raise QuestionnaireLabelsError("questionnaire manifest source disagrees with documents")
    normalized.sort(key=lambda item: (item["ref"].casefold(), item["id"]))
    result = {"source": candidate["source"], "documents": normalized}
    if normalized_files:
        normalized_files.sort(key=lambda item: (item["ref"].casefold(), item["id"]))
        result["files"] = normalized_files
    return result, page_counts


def _profile_context(
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
) -> tuple[dict[tuple[str, str], dict], dict[tuple[str, str], dict[str, dict]],
           set[tuple[str, str]]]:
    profiles = _sorted_records(profile_rows, "profile rows")
    categories = _sorted_records(category_rows, "category rows")
    by_variable: dict[tuple[str, str], dict] = {}
    for row in profiles:
        dataset = row.get("source_dataset")
        variable = row.get("variable")
        if not isinstance(dataset, str) or not dataset \
                or not isinstance(variable, str) or not variable:
            raise QuestionnaireLabelsError("profile rows contain an invalid source identity")
        key = (dataset, variable)
        if key in by_variable:
            raise QuestionnaireLabelsError("profile rows repeat a source identity")
        by_variable[key] = row

    by_category: dict[tuple[str, str], dict[str, dict]] = {
        key: {} for key in by_variable
    }
    for row in categories:
        dataset = row.get("source_dataset")
        variable = row.get("variable")
        raw_value = row.get("raw_value")
        kind = row.get("value_kind")
        key = (dataset, variable)
        if key not in by_variable or kind not in {"numeric", "string"} \
                or not isinstance(raw_value, str):
            raise QuestionnaireLabelsError("category rows contain an invalid source identity")
        try:
            identity = reviewed_label_module.code_identity(raw_value, kind)
        except (TypeError, ValueError, OverflowError):
            raise QuestionnaireLabelsError("category rows contain an invalid typed code") from None
        if identity in by_category[key]:
            raise QuestionnaireLabelsError("category rows repeat a typed code")
        by_category[key][identity] = row

    safe_categories: set[tuple[str, str]] = set()
    for key, values in by_category.items():
        if not values:
            continue
        profile = by_variable[key]
        if str(profile.get("rule_based_type") or "") not in _CATEGORY_TYPES:
            continue
        if len(values) > CATEGORY_ENUMERATION_MAX:
            continue
        kinds = {row["value_kind"] for row in values.values()}
        if kinds == {"numeric"}:
            safe = True
            for row in values.values():
                try:
                    number = float(row["raw_value"])
                except (TypeError, ValueError, OverflowError):
                    safe = False
                    break
                if not math.isfinite(number) or not number.is_integer():
                    safe = False
                    break
        elif kinds == {"string"}:
            raw_values = [row["raw_value"] for row in values.values()]
            all_digit_codes = all(_DIGIT_CODE.fullmatch(value) for value in raw_values)
            all_source_labelled = all(
                str(row.get("value_label") or "").strip()
                and not category_labels.is_value_as_label(
                    row["raw_value"], row.get("value_label")
                )
                for row in values.values()
            )
            # Unlabelled text values are withheld even when only two short
            # values occur. Cardinality alone cannot distinguish M/F-style
            # codes from initials, names, or other free text.
            safe = all_digit_codes or all_source_labelled
        else:
            safe = False
        if safe:
            safe_categories.add(key)
    return by_variable, by_category, safe_categories


def _workbook_rejected(row: Mapping[str, Any]) -> bool:
    """Use the workbook's label-specific rejection fields, never GLD review."""
    explicit = row.get("label_review_status")
    if explicit in (None, ""):
        explicit = row.get("review_status")
    source = row.get("label_source")
    return str(explicit or "").strip().casefold() in workbook_metadata.REJECTED \
        or str(source or "").strip().casefold() in workbook_metadata.REJECTED


def read_workbook_context(
        workbook_path: Path | str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read one current raw profiler workbook into validator input rows.

    Blank category-label rows are retained.  Formula cells, duplicate or
    untyped identities, non-profiler workbooks, Excel locks, and a file that
    changes during the read all fail closed.  Category scalar identity follows
    the same ``value_kind`` and ``code_identity`` rules as reviewed labels.
    """
    import openpyxl  # noqa: PLC0415 - workbook support is optional to callers

    path = Path(workbook_path)
    if not workbook_metadata._is_raw_workbook(path) \
            or workbook_metadata._excel_lock(path):
        raise QuestionnaireLabelsError("raw profiler workbook is unavailable")
    try:
        before = workbook_metadata._fingerprint(path)
        build_id = reviewed_label_module._workbook_build_id(path)
        book = openpyxl.load_workbook(
            path, read_only=True, data_only=False, keep_links=False
        )
    except Exception:
        raise QuestionnaireLabelsError("raw profiler workbook cannot be read safely") from None
    profile_rows: list[dict[str, Any]] = []
    category_rows: list[dict[str, Any]] = []
    profile_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    optional = (
        {
            "label_source", "label_review_status", "review_status",
            "harmonizer_review_status",
        }
        | workbook_metadata.SAFE_PROFILE_FIELDS
    )
    try:
        if workbook_labels.PROFILE_SHEET not in book.sheetnames:
            raise ValueError
        for row in workbook_metadata._rows(
                book[workbook_labels.PROFILE_SHEET],
                {"source_dataset", "variable", "variable_label", "storage_type"},
                optional):
            key = workbook_metadata._identity(row)
            if key in profile_by_key:
                raise ValueError
            label = row.get("variable_label")
            if label is not None and not isinstance(label, str):
                raise ValueError
            item = {
                "source_dataset": key[0],
                "variable": key[1],
                # Keep the profiler-run identity in the revision-bound rows.
                # Two workbooks can have identical visible values while being
                # separate builds; an artifact from the first must not be
                # accepted against the second.
                "profile_build_id": build_id,
                "variable_label": "" if label is None else label.strip(),
                "storage_type": str(row.get("storage_type") or ""),
                "label_source": str(row.get("label_source") or ""),
                "label_review_status": str(
                    row.get("label_review_status")
                    or row.get("review_status")
                    or ""
                ),
                "harmonizer_review_status": str(
                    row.get("harmonizer_review_status") or ""
                ),
            }
            for field in workbook_metadata.SAFE_PROFILE_FIELDS:
                value = row.get(field)
                if field in {
                    "total_obs", "nonmissing", "missing", "distinct_nonmissing"
                }:
                    value = workbook_metadata._count(value, field)
                else:
                    value = str(value or "")
                item[field] = value
            profile_rows.append(item)
            profile_by_key[key] = item

        if workbook_labels.VALUES_SHEET in book.sheetnames:
            seen: set[tuple[str, str, str]] = set()
            for row in workbook_metadata._rows(
                    book[workbook_labels.VALUES_SHEET],
                    {"source_dataset", "variable", "raw_value", "value_label"},
                    optional | {"value_kind", "n_obs"}):
                key = workbook_metadata._identity(row)
                if key not in profile_by_key or row.get("raw_value") is None:
                    raise ValueError
                kind = workbook_labels._identity.value_kind(
                    row, profile_by_key[key]
                )
                identity = workbook_labels._identity.value_key(
                    row["raw_value"], kind
                )
                if (*key, identity) in seen:
                    raise ValueError
                seen.add((*key, identity))
                label = row.get("value_label")
                if label is not None and not isinstance(label, str):
                    raise ValueError
                category_rows.append({
                    "source_dataset": key[0],
                    "variable": key[1],
                    "raw_value": str(row["raw_value"]),
                    "value_kind": kind,
                    "code_identity": identity,
                    "value_label": "" if label is None else label.strip(),
                    "label_source": str(row.get("label_source") or ""),
                    "label_review_status": str(
                        row.get("label_review_status")
                        or row.get("review_status")
                        or ""
                    ),
                    "harmonizer_review_status": str(
                        row.get("harmonizer_review_status") or ""
                    ),
                    "n_obs": workbook_metadata._count(row.get("n_obs"), "n_obs"),
                })
    except Exception:
        raise QuestionnaireLabelsError("raw profiler workbook cannot be read safely") from None
    finally:
        book.close()
    try:
        after = workbook_metadata._fingerprint(path)
    except OSError:
        raise QuestionnaireLabelsError("raw profiler workbook changed while being read") from None
    if before != after or workbook_metadata._excel_lock(path):
        raise QuestionnaireLabelsError("raw profiler workbook changed while being read")
    profile_rows.sort(key=lambda row: (
        row["source_dataset"].casefold(), row["variable"]
    ))
    category_rows.sort(key=lambda row: (
        row["source_dataset"].casefold(), row["variable"], row["code_identity"]
    ))
    return profile_rows, category_rows


def _reviewed_context(
        document: Mapping[str, Any] | None,
        survey_id: str,
) -> tuple[set[tuple[str, str]], set[tuple[str, str]],
           set[tuple[str, str, str]], set[tuple[str, str, str]]]:
    variable_labels: set[tuple[str, str]] = set()
    rejected_variables: set[tuple[str, str]] = set()
    value_labels: set[tuple[str, str, str]] = set()
    rejected_values: set[tuple[str, str, str]] = set()
    if document is None:
        return variable_labels, rejected_variables, value_labels, rejected_values
    if not isinstance(document, Mapping):
        raise QuestionnaireLabelsError("reviewed-label artifact is malformed")
    try:
        reviewed_label_module.validate_artifact(document)
    except Exception:
        raise QuestionnaireLabelsError("reviewed-label artifact is malformed") from None
    if document.get("survey_id") != survey_id:
        raise QuestionnaireLabelsError("reviewed-label artifact names another survey")
    for variable in document.get("variables") or []:
        key = (variable["source_dataset"], variable["source_variable"])
        if variable.get("variable_label") is not None:
            variable_labels.add(key)
        if variable.get("variable_label_rejected") is True:
            rejected_variables.add(key)
        for value in variable.get("value_labels") or []:
            value_labels.add((*key, value["code_identity"]))
        for value in variable.get("rejected_value_labels") or []:
            rejected_values.add((*key, value["code_identity"]))
    return variable_labels, rejected_variables, value_labels, rejected_values


def candidate_records(
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        *,
        reviewed_labels: Mapping[str, Any] | None = None,
        survey_id: str | None = None,
        exclude: Iterable[tuple[str, str]] = (),
) -> list[dict[str, Any]]:
    """Return only unresolved label work that is safe to send to a model.

    The records contain aggregate profile metadata and labelled category
    codes, never observations.  Unsafe string values and high-cardinality
    sets are withheld.  Existing labels and exact workbook/review tombstones
    are not offered again.

    CHANGED (2026-10-02, label fill build): a record is kept only when its
    variable label is open. ``exclude`` names the (dataset, variable) pairs
    that an exact source labels, such as a DDI codebook; the model does not
    get them, so an exact fact is never replaced by a model guess.
    ``observed_categories`` holds the labelled codes only, and
    ``unlabelled_code_count`` counts the others. The reason: an unlabelled
    numeric column with 2 values counts as binary, and its values are data
    values, not codes (spec 6.2, run r5).
    """
    profiles, categories, safe_categories = _profile_context(
        profile_rows, category_rows
    )
    if reviewed_labels is not None:
        bound_survey = reviewed_labels.get("survey_id")
        expected_survey = survey_id or bound_survey
        reviewed = _reviewed_context(reviewed_labels, expected_survey)
    else:
        reviewed = (set(), set(), set(), set())
    accepted_variables, rejected_variables, accepted_values, _ = reviewed
    excluded = {tuple(item) for item in exclude}
    records = []
    for key in sorted(profiles, key=lambda item: (item[0].casefold(), item[1])):
        profile = profiles[key]
        variable_open = (
            not category_labels.is_real_variable_label(
                key[1], profile.get("variable_label")
            )
            and not _workbook_rejected(profile)
            and key not in accepted_variables
            and key not in rejected_variables
            and key not in excluded
        )
        if not variable_open:
            continue
        observed_categories = []
        unlabelled_codes = 0
        for identity, row in sorted(categories[key].items()):
            has_label = (
                bool(str(row.get("value_label") or "").strip())
                and not category_labels.is_value_as_label(
                    row.get("raw_value"), row.get("value_label")
                )
            ) or (*key, identity) in accepted_values
            if not has_label:
                unlabelled_codes += 1
                continue
            if key not in safe_categories:
                continue
            observed_categories.append({
                "value_kind": row["value_kind"],
                "raw_value_text": row["raw_value"],
                "code_identity": identity,
                "current_label": (
                    str(row.get("value_label") or "").strip() or None
                ),
            })
        category_status = (
            "eligible" if key in safe_categories
            else "withheld" if categories[key]
            else "none"
        )
        records.append({
            "source_dataset": key[0],
            "source_variable": key[1],
            "current_variable_label": str(profile.get("variable_label") or ""),
            "storage_type": str(profile.get("storage_type") or ""),
            "rule_based_type": str(profile.get("rule_based_type") or ""),
            "category_status": category_status,
            # The labelled codes tie the column to a question. They are
            # context only: the fill proposes no category label.
            "observed_categories": observed_categories,
            "unlabelled_code_count": unlabelled_codes,
        })
    return records


def _input_revision(
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        questionnaire_manifest: Mapping[str, Any],
        reviewed_labels: Mapping[str, Any] | None,
) -> dict[str, str | None]:
    profiles = _sorted_records(profile_rows, "profile rows")
    categories = _sorted_records(category_rows, "category rows")
    manifest, _ = _validated_manifest(questionnaire_manifest)
    return {
        "profile_rows_sha256": _sha256(profiles),
        "category_rows_sha256": _sha256(categories),
        "questionnaire_manifest_sha256": _sha256(manifest),
        "reviewed_labels_sha256": (
            None if reviewed_labels is None else _sha256(reviewed_labels)
        ),
    }


def _schema() -> dict[str, Any]:
    with SCHEMA_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def _typed_code(item: Mapping[str, Any]) -> tuple[str, str, str]:
    try:
        kind = item["value_kind"]
        raw = item["raw_value_text"]
        identity = item["code_identity"]
        expected = reviewed_label_module.code_identity(raw, kind)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise QuestionnaireLabelsError("proposal contains an invalid typed code") from None
    if identity != expected:
        raise QuestionnaireLabelsError("proposal contains an inconsistent typed code")
    return kind, raw, identity


def _normalized_evidence_text(value: Any) -> str:
    """Normalize PDF extraction and cited wording for conservative matching.

    CHANGED (2026-10-02, label fill build): the text gets NFKC and casefold.
    Then each character whose Unicode category starts with P, S, Z or C
    becomes a space, and the spaces collapse. Letters, marks and numbers
    stay. The old rule ([^\\w]+) also removed the combining vowel and tone
    marks, so the Hindi words for age and income both became one word
    (spec 7.1, verified by the safety critic's run).
    """
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    kept = "".join(
        " " if unicodedata.category(char)[0] in "PSZC" else char
        for char in text
    )
    return " ".join(kept.split())


def _fold_name(value: Any) -> str:
    """The fold of the exact question-id check: lower case, and each run of
    other characters is one underscore."""
    return re.sub(r"[^a-z0-9]+", "_", str(value).casefold()).strip("_")


def _file_suffixes(manifest: Mapping[str, Any]) -> dict[str, str]:
    """The suffix of each listed file that is not a PDF, keyed by its id."""
    return {
        str(item["id"]): PurePosixPath(str(item["ref"])).suffix.casefold()
        for item in manifest.get("files") or []
    }


def _page_text(
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        document_id: str,
        page: int,
) -> str | None:
    pages = questionnaire_page_texts.get(document_id)
    if not isinstance(pages, Mapping) or page not in pages:
        raise QuestionnaireLabelsError(
            "questionnaire page content was not supplied for evidence validation"
        )
    value = pages[page]
    return str(value) if value is not None and str(value).strip() else None


def _claim_is_on_page(claim: Any, page_text: str) -> bool:
    needle = _normalized_evidence_text(claim)
    return bool(needle and needle in _normalized_evidence_text(page_text))


def _question_claim(question: Mapping[str, Any]) -> Any:
    """The wording that the cited page must print: the original wording of
    a translation, else the English wording."""
    translated = question.get("translation_status") == "translated_to_english"
    return question.get("text_original") if translated else question.get("text_en")


def _proposal_grounding_status(
        proposal: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
) -> str:
    """Return ``verified`` or ``visual_only``; reject mismatched text claims."""
    question = proposal["question"]
    document_id = question["document_id"]
    page = question["page"]
    page_text = _page_text(questionnaire_page_texts, document_id, page)
    visual_only = page_text is None
    question_claim = _question_claim(question)
    if not question_claim:
        visual_only = True
    elif page_text is not None and not _claim_is_on_page(question_claim, page_text):
        raise QuestionnaireLabelsError(
            "question wording does not match the cited questionnaire page"
        )
    return "visual_only" if visual_only else "verified"


_PLACE_LINE = re.compile(r"^\[([^\]]*)\] ?(.*)$", re.S)
_SHEET_ROW_PLACE = re.compile(r"^(?P<sheet>.+) row \d+$", re.S)
_DOCX_CELL_PLACE = re.compile(
    r"^(?P<table>(?:.*, )?table \d+), row (?P<row>\d+), cell \d+$"
)
_COLUMN_PREFIX = re.compile(r"^[A-Z]{1,3}: ")


def _file_rows(text: str, suffix: str) -> list[tuple[Any, list[str] | None, str]]:
    """(sheet, cells, text) for each row of a file's page-1 text.

    The text is the file tool's text: one "[place] text" line per row. A
    line that does not start with a place continues the row before it,
    because a cell can hold several lines. The cells of one .docx table row
    join into one row, and each table counts as one sheet. ``cells`` is
    None for a line of a text file or a .docx text line.
    """
    raw: list[list[str]] = []
    for line in str(text).split("\n"):
        found = _PLACE_LINE.match(line)
        if found:
            raw.append([found.group(1), found.group(2)])
        elif raw:
            raw[-1][1] += "\n" + line
    rows: list[tuple[Any, list[str] | None, str]] = []
    if suffix in _WORKBOOK_SUFFIXES:
        for place, body in raw:
            found = _SHEET_ROW_PLACE.match(place)
            sheet = found.group("sheet") if found else place
            cells = [_COLUMN_PREFIX.sub("", part, count=1)
                     for part in body.split(" | ")]
            rows.append((sheet, cells, body))
    elif suffix == ".csv":
        rows = [(None, body.split(" | "), body) for _, body in raw]
    elif suffix == ".docx":
        tables: dict[tuple[str, str], dict[str, list[str]]] = {}
        for place, body in raw:
            found = _DOCX_CELL_PLACE.match(place)
            if found is None:
                rows.append((None, None, body))
                continue
            key = (found.group("table"), found.group("row"))
            tables.setdefault(key, {}).setdefault(place, []).append(body)
        for (table, _), cells in tables.items():
            joined = [" ".join(lines) for lines in cells.values()]
            rows.append((table, joined, " | ".join(joined)))
    else:
        rows = [(None, None, body) for _, body in raw]
    return rows


def _holds_name(cells: list[str] | None, text: str, name: str) -> bool:
    """A row holds the name when one cell equals it after the fold. A text
    line holds it when it is a whole word of the line."""
    if cells is not None:
        return any(_fold_name(cell) == name for cell in cells)
    return re.search(rf"(?:^|_){re.escape(name)}(?:_|$)",
                     _fold_name(text)) is not None


def _file_evidence_problem(text: str, suffix: str, variable: str,
                           label: str) -> str | None:
    """The limitation of a file citation that fails the bulk rule, or None.

    The item stays high only when (a) a row holds the variable name and the
    proposed label, and (b) no row in another sheet or table holds the name
    without that label. Condition (b) is the safety critic's fix for a
    codebook whose Household and Person sheets both list q1.
    """
    name = _fold_name(variable)
    wanted = _normalized_evidence_text(label)
    if not name or not wanted:
        return EXACT_ROW_LIMITATION
    holding = [(sheet, cells, body) for sheet, cells, body
               in _file_rows(text, suffix) if _holds_name(cells, body, name)]
    matched = {sheet for sheet, _, body in holding
               if wanted in _normalized_evidence_text(body)}
    if not matched:
        return EXACT_ROW_LIMITATION
    if any(cells is not None and sheet not in matched
           for sheet, cells, _ in holding):
        return EXACT_SHEET_LIMITATION
    return None


def _question_id_pattern(question_id: str) -> re.Pattern[str] | None:
    """A pattern for a printed copy of a question id on a normalized page.

    A space in the normalized id matches one or more spaces. Between a
    letter and a digit, zero or more spaces match, so the id Q3 matches a
    printed "Q.3".
    """
    normalized = _normalized_evidence_text(question_id)
    if not normalized:
        return None
    parts = []
    for index, char in enumerate(normalized):
        if char == " ":
            parts.append(r"\s+")
            continue
        before = normalized[index - 1] if index else ""
        if before and before != " " and (
                (before.isalpha() and char.isdigit())
                or (before.isdigit() and char.isalpha())):
            parts.append(r"\s*")
        parts.append(re.escape(char))
    return re.compile(r"(?<!\w)" + "".join(parts) + r"(?!\w)")


def _page_evidence_problem(page_text: str, question_id: Any,
                           wording: Any) -> str | None:
    """The limitation of a PDF citation that fails the bulk rule, or None.

    The item stays high only when the quoted wording starts at most
    EXACT_ID_WINDOW characters after a printed copy of the question id.
    """
    pattern = _question_id_pattern(str(question_id or ""))
    wanted = _normalized_evidence_text(wording)
    if pattern is None or not wanted:
        return EXACT_PAGE_LIMITATION
    page = _normalized_evidence_text(page_text)
    for found in pattern.finditer(page):
        start = page.find(wanted, found.end())
        if 0 <= start and start - found.end() <= EXACT_ID_WINDOW:
            return None
    return EXACT_PAGE_LIMITATION


def _exact_evidence_problem(
        proposal: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        file_suffixes: Mapping[str, str],
) -> str | None:
    """The bulk rule for an exact_question_id binding.

    CHANGED (2026-10-02, label fill build): an exact question id alone made
    an item bulk-exact, and a run wrote sex = "Age in completed years" with
    no question (runs r1 and r11, spec 7.2). The rule returns the
    limitation that says what the evidence lacks, or None when it holds.
    It applies only to the basis exact_question_id on a page with text.
    """
    binding = proposal.get("source_binding") or {}
    if binding.get("basis") != "exact_question_id":
        return None
    question = proposal["question"]
    document_id = question["document_id"]
    page_text = _page_text(questionnaire_page_texts, document_id, question["page"])
    if page_text is None:
        return None
    if document_id in file_suffixes:
        candidate = proposal.get("proposed_variable_label") or {}
        return _file_evidence_problem(
            page_text, file_suffixes[document_id],
            proposal["source_variable"], candidate.get("text") or "",
        )
    return _page_evidence_problem(
        page_text, question.get("question_id"), _question_claim(question)
    )


def _cap_certainty(proposal: dict[str, Any], limitation: str) -> None:
    """Add a limitation and cap every high certainty at medium."""
    limitations = proposal.setdefault("limitations", [])
    if limitation not in limitations:
        limitations.append(limitation)
    if proposal.get("certainty") == "high":
        proposal["certainty"] = "medium"
    binding = proposal.get("source_binding") or {}
    if binding.get("certainty") == "high":
        binding["certainty"] = "medium"
    candidate = proposal.get("proposed_variable_label")
    if isinstance(candidate, dict) and candidate.get("certainty") == "high":
        candidate["certainty"] = "medium"


def _prepare_grounded_proposal(
        raw: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        file_suffixes: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    proposal = deepcopy(dict(raw))
    if _proposal_grounding_status(proposal, questionnaire_page_texts) != "verified":
        _cap_certainty(proposal, VISUAL_ONLY_LIMITATION)
        return proposal
    problem = _exact_evidence_problem(
        proposal, questionnaire_page_texts, file_suffixes or {}
    )
    if problem is not None:
        _cap_certainty(proposal, problem)
    return proposal


def _validate_grounded_proposal(
        proposal: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        file_suffixes: Mapping[str, str] | None = None,
) -> None:
    def marked(limitation: str) -> bool:
        return (limitation in (proposal.get("limitations") or [])
                and proposal.get("certainty") != "high"
                and (proposal.get("source_binding") or {}).get("certainty") != "high")

    status = _proposal_grounding_status(proposal, questionnaire_page_texts)
    if status != "verified":
        if not marked(VISUAL_ONLY_LIMITATION):
            raise QuestionnaireLabelsError(
                "visual-only questionnaire evidence was not marked for manual review"
            )
        return
    problem = _exact_evidence_problem(
        proposal, questionnaire_page_texts, file_suffixes or {}
    )
    if problem is not None and not marked(problem):
        raise QuestionnaireLabelsError(
            "exact question-id evidence was not marked for manual review"
        )


def _same_printed_code(kind: str, raw: str, printed: str | None) -> bool:
    if printed is None:
        return False
    if kind == "string":
        return raw == printed
    try:
        return Decimal(raw) == Decimal(printed)
    except (InvalidOperation, ValueError):
        return False


def _validate_proposal(
        proposal: Mapping[str, Any],
        *,
        profiles: Mapping[tuple[str, str], Mapping[str, Any]],
        page_counts: Mapping[str, int],
        reviewed: tuple[set[tuple[str, str]], set[tuple[str, str]],
                        set[tuple[str, str, str]], set[tuple[str, str, str]]],
) -> None:
    """Check one variable-label proposal against the trusted inputs.

    CHANGED (2026-10-02, label fill build): the option bookkeeping and the
    category checks are gone, because the schema refuses a category
    mapping. Every proposal holds a variable label.
    """
    dataset = proposal["source_dataset"]
    variable = proposal["source_variable"]
    key = (dataset, variable)
    if key not in profiles:
        raise QuestionnaireLabelsError("proposal names an unknown profile source")

    question = proposal["question"]
    document_id = question["document_id"]
    page = question["page"]
    if document_id not in page_counts or page > page_counts[document_id]:
        raise QuestionnaireLabelsError("proposal names an unknown questionnaire page")
    if question["translation_status"] == "translated_to_english" \
            and question["text_original"] is None:
        raise QuestionnaireLabelsError("translated question evidence lacks original text")

    binding = proposal["source_binding"]
    if binding["basis"] == "exact_question_id":
        question_id = question["question_id"]
        if question_id is None or _fold_name(question_id) != _fold_name(variable):
            raise QuestionnaireLabelsError("exact question-id binding does not match the source")

    accepted_variables, rejected_variables, _, _ = reviewed
    variable_candidate = proposal["proposed_variable_label"]
    profile_label = profiles[key].get("variable_label")
    if category_labels.is_real_variable_label(variable, profile_label) \
            or _workbook_rejected(profiles[key]) \
            or key in accepted_variables or key in rejected_variables:
        raise QuestionnaireLabelsError("proposal would overwrite a decided variable label")
    if not category_labels.is_real_variable_label(variable, variable_candidate["text"]):
        raise QuestionnaireLabelsError("proposal contains a variable-name placeholder")


def validate_artifact(
        document: Mapping[str, Any],
        *,
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        questionnaire_manifest: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        reviewed_labels: Mapping[str, Any] | None = None,
) -> None:
    """Validate a proposal artifact against the exact evidence revision."""
    if not isinstance(document, Mapping):
        raise QuestionnaireLabelsError("questionnaire-label artifact is malformed")
    errors = sorted(
        Draft7Validator(_schema()).iter_errors(document),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if errors:
        raise QuestionnaireLabelsError("questionnaire-label artifact failed schema validation")
    profiles, _, _ = _profile_context(profile_rows, category_rows)
    manifest, page_counts = _validated_manifest(questionnaire_manifest)
    file_suffixes = _file_suffixes(manifest)
    reviewed = _reviewed_context(reviewed_labels, document["survey_id"])
    if document["input_revision"] != _input_revision(
        profile_rows, category_rows, questionnaire_manifest, reviewed_labels
    ):
        raise QuestionnaireLabelsError("questionnaire-label artifact is stale")

    proposal_keys: set[tuple[str, str]] = set()
    unresolved_keys: set[tuple[str, str]] = set()
    conflict_keys: set[tuple[str, str]] = set()
    for proposal in document["proposals"]:
        _validate_proposal(
            proposal,
            profiles=profiles,
            page_counts=page_counts,
            reviewed=reviewed,
        )
        _validate_grounded_proposal(
            proposal, questionnaire_page_texts, file_suffixes
        )
        key = (proposal["source_dataset"], proposal["source_variable"])
        if key in proposal_keys:
            raise QuestionnaireLabelsError("artifact repeats a source proposal")
        proposal_keys.add(key)
    for item in document["unresolved"]:
        _validate_unresolved(item, profiles=profiles, reviewed=reviewed)
        key = (item["source_dataset"], item["source_variable"])
        if key in proposal_keys or key in unresolved_keys:
            raise QuestionnaireLabelsError("artifact repeats a source answer")
        unresolved_keys.add(key)
    for conflict in document["conflicts"]:
        key = (conflict["source_dataset"], conflict["source_variable"])
        if key in proposal_keys or key in unresolved_keys or key in conflict_keys:
            raise QuestionnaireLabelsError("artifact repeats a source answer")
        conflict_keys.add(key)
        candidate_hashes = set()
        for candidate in conflict["candidates"]:
            if (candidate["source_dataset"], candidate["source_variable"]) != key:
                raise QuestionnaireLabelsError("conflict candidate has another source identity")
            if "question" in candidate:
                _validate_proposal(
                    candidate,
                    profiles=profiles,
                    page_counts=page_counts,
                    reviewed=reviewed,
                )
                _validate_grounded_proposal(
                    candidate, questionnaire_page_texts, file_suffixes
                )
                kind = "proposal"
            else:
                _validate_unresolved(candidate, profiles=profiles, reviewed=reviewed)
                kind = "unresolved"
            candidate_hashes.add(_sha256({"kind": kind, "answer": candidate}))
        if len(candidate_hashes) < 2:
            raise QuestionnaireLabelsError("conflict does not contain distinct proposals")


def _validate_unresolved(
        item: Mapping[str, Any],
        *,
        profiles: Mapping[tuple[str, str], Mapping[str, Any]],
        reviewed: tuple[set[tuple[str, str]], set[tuple[str, str]],
                        set[tuple[str, str, str]], set[tuple[str, str, str]]],
) -> None:
    key = (item["source_dataset"], item["source_variable"])
    if key not in profiles:
        raise QuestionnaireLabelsError("unresolved answer names an unknown profile source")
    if item["reason"] == "already_decided":
        # CHANGED (2026-10-02, label fill build): only a decision on the
        # variable label counts. A category decision no longer does, because
        # the fill proposes variable labels only.
        accepted_variables, rejected_variables, _, _ = reviewed
        profile = profiles[key]
        decided = (
            category_labels.is_real_variable_label(
                key[1], profile.get("variable_label")
            )
            or _workbook_rejected(profile)
            or key in accepted_variables
            or key in rejected_variables
        )
        if not decided:
            raise QuestionnaireLabelsError("already-decided answer has no decision")


def _consolidate(
        proposals: Iterable[Mapping[str, Any]],
        unresolved: Iterable[Mapping[str, Any]],
) -> tuple[list[dict], list[dict], list[dict]]:
    grouped: dict[tuple[str, str], dict[str, tuple[str, dict]]] = {}
    for kind, answers in (("proposal", proposals), ("unresolved", unresolved)):
        for answer in answers:
            candidate = deepcopy(dict(answer))
            try:
                key = (candidate["source_dataset"], candidate["source_variable"])
            except KeyError:
                raise QuestionnaireLabelsError("answer lacks a source identity") from None
            tagged = {"kind": kind, "answer": candidate}
            grouped.setdefault(key, {})[_sha256(tagged)] = (kind, candidate)
    accepted = []
    unresolved_answers = []
    conflicts = []
    for key in sorted(grouped, key=lambda value: (value[0].casefold(), value[1])):
        candidates = [grouped[key][digest] for digest in sorted(grouped[key])]
        if len(candidates) == 1:
            kind, answer = candidates[0]
            (accepted if kind == "proposal" else unresolved_answers).append(answer)
        else:
            conflicts.append({
                "source_dataset": key[0],
                "source_variable": key[1],
                "reason": "answers_disagree",
                "candidates": [candidate for _, candidate in candidates],
            })
    return accepted, unresolved_answers, conflicts


def build_artifact(
        survey_id: str,
        proposals: Iterable[Mapping[str, Any]],
        *,
        unresolved: Iterable[Mapping[str, Any]] = (),
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        questionnaire_manifest: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        reviewed_labels: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a revision-bound artifact, deduplicating equal model answers."""
    if not isinstance(survey_id, str) or not survey_id:
        raise QuestionnaireLabelsError("survey id is missing")
    raw_proposals = [deepcopy(dict(item)) for item in proposals]
    profiles, _, _ = _profile_context(profile_rows, category_rows)
    manifest, page_counts = _validated_manifest(questionnaire_manifest)
    file_suffixes = _file_suffixes(manifest)
    reviewed = _reviewed_context(reviewed_labels, survey_id)
    schema = _schema()
    proposal_schema = {
        "$schema": schema["$schema"],
        "$ref": "#/$defs/proposal",
        "$defs": schema["$defs"],
    }
    for proposal in raw_proposals:
        if next(Draft7Validator(proposal_schema).iter_errors(proposal), None):
            raise QuestionnaireLabelsError(
                "questionnaire-label artifact failed schema validation"
            )
        _validate_proposal(
            proposal,
            profiles=profiles,
            page_counts=page_counts,
            reviewed=reviewed,
        )
    try:
        grounded = [
            _prepare_grounded_proposal(
                item, questionnaire_page_texts, file_suffixes
            )
            for item in raw_proposals
        ]
    except (KeyError, TypeError):
        raise QuestionnaireLabelsError(
            "questionnaire proposal is malformed"
        ) from None
    accepted, unresolved_answers, conflicts = _consolidate(grounded, unresolved)
    document = {
        "schema_version": SCHEMA_VERSION,
        "survey_id": survey_id,
        "input_revision": _input_revision(
            profile_rows, category_rows, questionnaire_manifest, reviewed_labels
        ),
        "proposals": accepted,
        "unresolved": unresolved_answers,
        "conflicts": conflicts,
    }
    validate_artifact(
        document,
        profile_rows=profile_rows,
        category_rows=category_rows,
        questionnaire_manifest=questionnaire_manifest,
        questionnaire_page_texts=questionnaire_page_texts,
        reviewed_labels=reviewed_labels,
    )
    return document


def consolidate_artifacts(
        documents: Iterable[Mapping[str, Any]],
        *,
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        questionnaire_manifest: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        reviewed_labels: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Combine compatible artifacts; disagreements become explicit conflicts."""
    documents = list(documents)
    if not documents:
        raise QuestionnaireLabelsError("there are no questionnaire-label artifacts")
    survey_ids = set()
    candidates = []
    unresolved_answers = []
    for document in documents:
        validate_artifact(
            document,
            profile_rows=profile_rows,
            category_rows=category_rows,
            questionnaire_manifest=questionnaire_manifest,
            questionnaire_page_texts=questionnaire_page_texts,
            reviewed_labels=reviewed_labels,
        )
        survey_ids.add(document["survey_id"])
        candidates.extend(document["proposals"])
        unresolved_answers.extend(document["unresolved"])
        for conflict in document["conflicts"]:
            for candidate in conflict["candidates"]:
                if "question" in candidate:
                    candidates.append(candidate)
                else:
                    unresolved_answers.append(candidate)
    if len(survey_ids) != 1:
        raise QuestionnaireLabelsError("artifacts name different surveys")
    return build_artifact(
        survey_ids.pop(),
        candidates,
        unresolved=unresolved_answers,
        profile_rows=profile_rows,
        category_rows=category_rows,
        questionnaire_manifest=questionnaire_manifest,
        questionnaire_page_texts=questionnaire_page_texts,
        reviewed_labels=reviewed_labels,
    )


def _atomic_json(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(
                document,
                handle,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
                allow_nan=False,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def write_artifact(
        path: Path | str,
        document: Mapping[str, Any],
        *,
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        questionnaire_manifest: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        reviewed_labels: Mapping[str, Any] | None = None,
) -> Path:
    """Validate and atomically write one questionnaire-label artifact."""
    validate_artifact(
        document,
        profile_rows=profile_rows,
        category_rows=category_rows,
        questionnaire_manifest=questionnaire_manifest,
        questionnaire_page_texts=questionnaire_page_texts,
        reviewed_labels=reviewed_labels,
    )
    target = Path(path)
    _atomic_json(target, document)
    return target


def load_artifact(
        path: Path | str,
        *,
        profile_rows: Sequence[Mapping[str, Any]],
        category_rows: Sequence[Mapping[str, Any]],
        questionnaire_manifest: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
        reviewed_labels: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read and validate one questionnaire-label artifact."""
    try:
        with Path(path).open(encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise QuestionnaireLabelsError("questionnaire-label artifact cannot be read") from None
    validate_artifact(
        document,
        profile_rows=profile_rows,
        category_rows=category_rows,
        questionnaire_manifest=questionnaire_manifest,
        questionnaire_page_texts=questionnaire_page_texts,
        reviewed_labels=reviewed_labels,
    )
    return document


def _review_id(kind: str, dataset: str, variable: str,
               code_identity: str | None = None) -> str:
    identity = {
        "kind": kind,
        "source_dataset": dataset,
        "source_variable": variable,
        "code_identity": code_identity,
    }
    return "qlp-" + _sha256(identity)[:20]


def review_items(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return stable, source-identity review rows for nonconflicting labels."""
    items = []
    for proposal in document.get("proposals") or []:
        dataset = proposal["source_dataset"]
        variable = proposal["source_variable"]
        evidence = {
            "document_id": proposal["question"]["document_id"],
            "page": proposal["question"]["page"],
            "question_id": proposal["question"]["question_id"],
        }
        candidate = proposal["proposed_variable_label"]
        items.append({
            "item_id": _review_id("variable", dataset, variable),
            "kind": "variable",
            "source_dataset": dataset,
            "source_variable": variable,
            "candidate_text": candidate["text"],
            "certainty": candidate["certainty"],
            "limitations": deepcopy(candidate["limitations"]),
            "evidence": evidence,
        })
    items.sort(key=lambda item: (
        item["source_dataset"].casefold(),
        item["source_variable"],
        item["kind"],
        item.get("code_identity") or "",
    ))
    return items


def apply_review_selections(
        document: Mapping[str, Any],
        selections: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve review choices without editing the workbook.

    ``selections`` maps a stable ``item_id`` to ``{"decision": ...}``.
    Decisions are ``accept``, ``edit``, ``reject``, or ``defer``; ``edit``
    alone also requires ``text``.  Omitted items are deferred.  Rejected rows
    retain identity only, so rejected questionnaire text does not become an
    authoritative label by accident.
    """
    if not isinstance(selections, Mapping):
        raise QuestionnaireLabelsError("review selections are malformed")
    items = {item["item_id"]: item for item in review_items(document)}
    if any(item_id not in items for item_id in selections):
        raise QuestionnaireLabelsError("review selection names an unknown item")
    accepted = []
    rejected = []
    deferred = []
    for item_id, item in items.items():
        selection = selections.get(item_id, {"decision": "defer"})
        if not isinstance(selection, Mapping):
            raise QuestionnaireLabelsError("review selection is malformed")
        decision = selection.get("decision")
        allowed_keys = {"decision", "text"} if decision == "edit" else {"decision"}
        if decision not in {"accept", "edit", "reject", "defer"} \
                or set(selection) != allowed_keys:
            raise QuestionnaireLabelsError("review selection is malformed")
        identity = {
            key: deepcopy(item[key])
            for key in (
                "item_id", "kind", "source_dataset", "source_variable",
                "value_kind", "raw_value_text", "code_identity",
            )
            if key in item
        }
        if decision in {"accept", "edit"}:
            text = item["candidate_text"] if decision == "accept" else selection["text"]
            if not isinstance(text, str) or not text.strip():
                raise QuestionnaireLabelsError("reviewed label is blank")
            if item["kind"] == "variable":
                if len(text) > 80:
                    raise QuestionnaireLabelsError("reviewed variable label exceeds 80 characters")
                invalid = not category_labels.is_real_variable_label(
                    item["source_variable"], text
                )
            else:
                invalid = category_labels.is_value_as_label(
                    item["raw_value_text"], text
                )
            if invalid:
                raise QuestionnaireLabelsError("reviewed label is a placeholder")
            accepted.append({
                **identity,
                "text": text.strip(),
                "review_action": decision,
                "provenance": "human_reviewed",
                "evidence": deepcopy(item["evidence"]),
            })
        elif decision == "reject":
            rejected.append(identity)
        else:
            deferred.append(identity)
    return {
        "schema_version": SCHEMA_VERSION,
        "survey_id": document["survey_id"],
        "input_revision": deepcopy(document["input_revision"]),
        "accepted": accepted,
        "rejected": rejected,
        "deferred": deferred,
        "unresolved_conflicts": deepcopy(document.get("conflicts") or []),
    }
