"""Validate and review questionnaire-derived label proposals.

The statistical profile, questionnaire manifest, and existing review artifact
remain the sources of truth.  This module accepts only proposals that point to
those exact inputs.  It never edits a profile workbook or a data file; callers
can use :func:`review_items` and :func:`apply_review_selections` to build the
small, identity-based change set for a later workbook integration step.

Category mappings are intentionally stricter than variable-label proposals.
A stored code must exist in the current categorical profile and must map by the
same printed code or by a documented crosswalk.  Position and option order are
never evidence.  Free-text values are never enumerated here.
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

from jsonschema import Draft7Validator

import category_labels
import reviewed_labels as reviewed_label_module
import workbook_labels
import workbook_metadata


SCHEMA_VERSION = "1.0"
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
) -> list[dict[str, Any]]:
    """Return only unresolved label work that is safe to send to a model.

    The records contain aggregate profile metadata and typed category codes,
    never observations.  Unsafe string values and high-cardinality sets are
    withheld.  Existing labels and exact workbook/review tombstones are not
    offered again.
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
    accepted_variables, rejected_variables, accepted_values, rejected_values = reviewed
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
        )
        open_categories = []
        observed_categories = []
        if key in safe_categories:
            for identity, row in sorted(categories[key].items()):
                has_label = (
                    bool(str(row.get("value_label") or "").strip())
                    and not category_labels.is_value_as_label(
                        row.get("raw_value"), row.get("value_label")
                    )
                ) or (*key, identity) in accepted_values
                rejected = _workbook_rejected(row) \
                    or (*key, identity) in rejected_values
                decided = has_label or rejected
                category = {
                    "value_kind": row["value_kind"],
                    "raw_value_text": row["raw_value"],
                    "code_identity": identity,
                }
                observed_categories.append({
                    **category,
                    "status": (
                        "labelled" if has_label
                        else "rejected" if rejected
                        else "open"
                    ),
                    "current_label": (
                        str(row.get("value_label") or "").strip() or None
                    ),
                })
                if decided:
                    continue
                open_categories.append(category)
        if not variable_open and not open_categories:
            continue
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
            "variable_label_open": variable_open,
            "category_status": category_status,
            "open_categories": open_categories,
            # Full safe code context lets the specialist distinguish a
            # questionnaire option that is already labelled from one that is
            # absent in the data.  Only ``open_categories`` may be proposed.
            "observed_categories": observed_categories,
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
    """Normalize PDF extraction and cited wording for conservative matching."""
    return " ".join(re.sub(r"[^\w]+", " ", str(value or "").casefold()).split())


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
    translated = question.get("translation_status") == "translated_to_english"
    question_claim = question.get("text_original") if translated \
        else question.get("text_en")
    if not question_claim:
        visual_only = True
    elif page_text is not None and not _claim_is_on_page(question_claim, page_text):
        raise QuestionnaireLabelsError(
            "question wording does not match the cited questionnaire page"
        )

    for option in question.get("options") or []:
        option_claim = option.get("text_original") if translated \
            else option.get("text_en")
        if not option_claim:
            visual_only = True
        elif page_text is not None and not _claim_is_on_page(option_claim, page_text):
            raise QuestionnaireLabelsError(
                "questionnaire option does not match the cited page"
            )
        printed = option.get("printed_code")
        if (printed is not None and page_text is not None
                and not _claim_is_on_page(printed, page_text)):
            raise QuestionnaireLabelsError(
                "questionnaire option code does not match the cited page"
            )

    for mapping in proposal.get("category_mappings") or []:
        crosswalk = mapping.get("mapping_evidence")
        if not isinstance(crosswalk, Mapping):
            continue
        crosswalk_text = _page_text(
            questionnaire_page_texts,
            crosswalk["document_id"],
            crosswalk["page"],
        )
        if crosswalk_text is None:
            visual_only = True
        elif not _claim_is_on_page(crosswalk.get("quote"), crosswalk_text):
            raise QuestionnaireLabelsError(
                "documented crosswalk quote does not match the cited page"
            )
    return "visual_only" if visual_only else "verified"


def _prepare_grounded_proposal(
        raw: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
) -> dict[str, Any]:
    proposal = deepcopy(dict(raw))
    if _proposal_grounding_status(proposal, questionnaire_page_texts) == "verified":
        return proposal
    limitations = proposal.setdefault("limitations", [])
    if VISUAL_ONLY_LIMITATION not in limitations:
        limitations.append(VISUAL_ONLY_LIMITATION)
    if proposal.get("certainty") == "high":
        proposal["certainty"] = "medium"
    binding = proposal.get("source_binding") or {}
    if binding.get("certainty") == "high":
        binding["certainty"] = "medium"
    candidate = proposal.get("proposed_variable_label")
    if isinstance(candidate, dict) and candidate.get("certainty") == "high":
        candidate["certainty"] = "medium"
    for mapping in proposal.get("category_mappings") or []:
        if mapping.get("certainty") == "high":
            mapping["certainty"] = "medium"
    return proposal


def _validate_grounded_proposal(
        proposal: Mapping[str, Any],
        questionnaire_page_texts: Mapping[str, Mapping[Any, Any]],
) -> None:
    status = _proposal_grounding_status(proposal, questionnaire_page_texts)
    if status == "verified":
        return
    if (VISUAL_ONLY_LIMITATION not in (proposal.get("limitations") or [])
            or proposal.get("certainty") == "high"
            or (proposal.get("source_binding") or {}).get("certainty") == "high"):
        raise QuestionnaireLabelsError(
            "visual-only questionnaire evidence was not marked for manual review"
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
        categories: Mapping[tuple[str, str], Mapping[str, Mapping[str, Any]]],
        safe_categories: set[tuple[str, str]],
        page_counts: Mapping[str, int],
        reviewed: tuple[set[tuple[str, str]], set[tuple[str, str]],
                        set[tuple[str, str, str]], set[tuple[str, str, str]]],
) -> None:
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

    options: dict[str, Mapping[str, Any]] = {}
    printed_codes: set[str] = set()
    for option in question["options"]:
        option_id = option["option_id"]
        if option_id in options:
            raise QuestionnaireLabelsError("question evidence repeats an option id")
        options[option_id] = option
        printed = option["printed_code"]
        if printed is not None:
            if printed in printed_codes:
                raise QuestionnaireLabelsError("question evidence repeats a printed code")
            printed_codes.add(printed)

    binding = proposal["source_binding"]
    if binding["basis"] == "exact_question_id":
        question_id = question["question_id"]
        folded = lambda value: re.sub(  # noqa: E731 - local normalization rule
            r"[^a-z0-9]+", "_", str(value).casefold()
        ).strip("_")
        if question_id is None or folded(question_id) != folded(variable):
            raise QuestionnaireLabelsError("exact question-id binding does not match the source")

    accepted_variables, rejected_variables, accepted_values, rejected_values = reviewed
    variable_candidate = proposal["proposed_variable_label"]
    if variable_candidate is None and not proposal["category_mappings"]:
        raise QuestionnaireLabelsError(
            "proposal contains no label candidate; use an unresolved answer"
        )
    profile_label = profiles[key].get("variable_label")
    if variable_candidate is not None:
        if category_labels.is_real_variable_label(variable, profile_label) \
                or _workbook_rejected(profiles[key]) \
                or key in accepted_variables or key in rejected_variables:
            raise QuestionnaireLabelsError("proposal would overwrite a decided variable label")
        if not category_labels.is_real_variable_label(variable, variable_candidate["text"]):
            raise QuestionnaireLabelsError("proposal contains a variable-name placeholder")

    mappings = proposal["category_mappings"]
    unmatched_codes = proposal["unmatched_stored_codes"]
    if (mappings or unmatched_codes) and key not in safe_categories:
        raise QuestionnaireLabelsError("proposal attempts to enumerate withheld category values")
    open_codes = {
        identity
        for identity, row in categories.get(key, {}).items()
        if (
            not str(row.get("value_label") or "").strip()
            or category_labels.is_value_as_label(
                row.get("raw_value"), row.get("value_label")
            )
        ) and not _workbook_rejected(row)
    }

    mapped_codes: set[str] = set()
    used_options: set[str] = set()
    for mapping in mappings:
        kind, raw, identity = _typed_code(mapping["stored_code"])
        row = categories.get(key, {}).get(identity)
        if row is None or row.get("value_kind") != kind \
                or row.get("raw_value") != raw:
            raise QuestionnaireLabelsError("proposal names an unknown stored code")
        if identity in mapped_codes:
            raise QuestionnaireLabelsError("proposal maps a stored code more than once")
        if (*key, identity) in accepted_values or (*key, identity) in rejected_values \
                or identity not in open_codes:
            raise QuestionnaireLabelsError("proposal would overwrite a decided category label")
        option = options.get(mapping["option_id"])
        if option is None:
            raise QuestionnaireLabelsError("proposal names an unknown questionnaire option")
        if mapping["option_id"] in used_options:
            raise QuestionnaireLabelsError("proposal maps a questionnaire option more than once")
        if mapping["mapping_basis"] == "exact_code":
            if not _same_printed_code(kind, raw, option["printed_code"]):
                raise QuestionnaireLabelsError("exact-code mapping does not match the printed code")
            if mapping["mapping_evidence"] is not None:
                raise QuestionnaireLabelsError(
                    "exact-code mapping must not claim separate crosswalk evidence"
                )
        else:
            crosswalk = mapping["mapping_evidence"]
            if not isinstance(crosswalk, Mapping):
                raise QuestionnaireLabelsError(
                    "documented crosswalk mapping lacks evidence"
                )
            crosswalk_document = crosswalk.get("document_id")
            crosswalk_page = crosswalk.get("page")
            if (crosswalk_document not in page_counts
                    or not isinstance(crosswalk_page, int)
                    or isinstance(crosswalk_page, bool)
                    or crosswalk_page < 1
                    or crosswalk_page > page_counts[crosswalk_document]):
                raise QuestionnaireLabelsError(
                    "documented crosswalk names an unknown questionnaire page"
                )
        if mapping["proposed_label"].strip() != option["text_en"].strip():
            raise QuestionnaireLabelsError("category label does not match the questionnaire option")
        if len(mapping["proposed_label"]) > workbook_labels.CATEGORY_LABEL_MAX:
            raise QuestionnaireLabelsError("questionnaire category label is too long")
        if category_labels.is_value_as_label(raw, mapping["proposed_label"]):
            raise QuestionnaireLabelsError("proposal contains a category-code placeholder")
        mapped_codes.add(identity)
        used_options.add(mapping["option_id"])

    listed_unmatched_codes: set[str] = set()
    for unmatched in unmatched_codes:
        kind, raw, identity = _typed_code(unmatched["stored_code"])
        row = categories.get(key, {}).get(identity)
        if row is None or row.get("value_kind") != kind \
                or row.get("raw_value") != raw:
            raise QuestionnaireLabelsError("proposal names an unknown stored code")
        if identity in listed_unmatched_codes or identity in mapped_codes:
            raise QuestionnaireLabelsError("proposal repeats a stored code")
        if (*key, identity) in accepted_values or (*key, identity) in rejected_values \
                or identity not in open_codes:
            raise QuestionnaireLabelsError("proposal would overwrite a decided category label")
        listed_unmatched_codes.add(identity)

    eligible_open_codes = {
        identity for identity in open_codes
        if (*key, identity) not in accepted_values
        and (*key, identity) not in rejected_values
    }
    if key in safe_categories \
            and mapped_codes | listed_unmatched_codes != eligible_open_codes:
        raise QuestionnaireLabelsError("proposal does not account for every open stored code")

    listed_unmatched_options: set[str] = set()
    for unmatched in proposal["unmatched_questionnaire_options"]:
        option_id = unmatched["option_id"]
        if option_id not in options:
            raise QuestionnaireLabelsError("proposal names an unknown questionnaire option")
        if option_id in listed_unmatched_options or option_id in used_options:
            raise QuestionnaireLabelsError("proposal repeats a questionnaire option")
        if unmatched["reason"] == "already_labelled":
            option = options[option_id]
            found = False
            for identity, row in categories.get(key, {}).items():
                has_label = (
                    bool(str(row.get("value_label") or "").strip())
                    and not category_labels.is_value_as_label(
                        row.get("raw_value"), row.get("value_label")
                    )
                ) or (*key, identity) in accepted_values
                if has_label and _same_printed_code(
                        row["value_kind"], row["raw_value"],
                        option["printed_code"]):
                    found = True
                    break
            if not found:
                raise QuestionnaireLabelsError(
                    "already-labelled option has no matching decided stored code"
                )
        listed_unmatched_options.add(option_id)
    if used_options | listed_unmatched_options != set(options):
        raise QuestionnaireLabelsError(
            "proposal does not account for every questionnaire option"
        )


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
    profiles, categories, safe_categories = _profile_context(
        profile_rows, category_rows
    )
    _, page_counts = _validated_manifest(questionnaire_manifest)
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
            categories=categories,
            safe_categories=safe_categories,
            page_counts=page_counts,
            reviewed=reviewed,
        )
        _validate_grounded_proposal(proposal, questionnaire_page_texts)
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
                    categories=categories,
                    safe_categories=safe_categories,
                    page_counts=page_counts,
                    reviewed=reviewed,
                )
                _validate_grounded_proposal(candidate, questionnaire_page_texts)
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
        accepted_variables, rejected_variables, accepted_values, rejected_values = reviewed
        profile = profiles[key]
        decided = (
            category_labels.is_real_variable_label(
                key[1], profile.get("variable_label")
            )
            or _workbook_rejected(profile)
            or key in accepted_variables
            or key in rejected_variables
            or any(item[:2] == key for item in accepted_values | rejected_values)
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
    profiles, categories, safe_categories = _profile_context(
        profile_rows, category_rows
    )
    _, page_counts = _validated_manifest(questionnaire_manifest)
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
            categories=categories,
            safe_categories=safe_categories,
            page_counts=page_counts,
            reviewed=reviewed,
        )
    try:
        grounded = [
            _prepare_grounded_proposal(item, questionnaire_page_texts)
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
        if candidate is not None:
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
        for mapping in proposal["category_mappings"]:
            code = mapping["stored_code"]
            items.append({
                "item_id": _review_id(
                    "category", dataset, variable, code["code_identity"]
                ),
                "kind": "category",
                "source_dataset": dataset,
                "source_variable": variable,
                "value_kind": code["value_kind"],
                "raw_value_text": code["raw_value_text"],
                "code_identity": code["code_identity"],
                "candidate_text": mapping["proposed_label"],
                "certainty": mapping["certainty"],
                "limitations": deepcopy(mapping["limitations"]),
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
