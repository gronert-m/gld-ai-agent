"""Create ontology-shaped classifier results for one ``docreview`` file.

This module validates one raw provider answer and returns a ``ClassifyResult``
whose native payload is a ``DocumentReviewCase`` plus zero or more
``DocumentCandidate`` objects. In the nine-stage pipeline, it runs after intake,
readability, and handover, and before assemble, blocking, decide, review, and
filing.

Readable documents are answered by a provider: either fixture data or the live
model. Unreadable documents and handover failures become blocked results
without a provider call. Later stages use the result to build names, apply
blocking policy, choose actions, and render review output; this module does not
name, decide, review, or move files.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vendored import load_json
from contracts import Contracts, ClassifierValidationError
import response_provider


def _locator_from_text(location: str | None) -> dict[str, Any] | None:
    if not location:
        return None
    text = str(location).strip()
    if not text:
        return None
    import re

    match = re.search(r"pages?\s+(\d+)(?:\s*[-–]\s*(\d+))?", text, re.I)
    if match:
        start = int(match.group(1))
        end = int(match.group(2) or start)
        return {"kind": "pages", "page_start": start, "page_end": end}
    return {"kind": "section", "section_label": text}


def _normalize_evidence(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for item in items or []:
        statement = item.get("statement") or item.get("finding")
        if not statement:
            continue
        locator = item.get("locator") or _locator_from_text(item.get("location"))
        support = item.get("supports_property") or item.get("decision")
        if support == "type_code":
            support = "document_genre"
        row = {"statement": str(statement)}
        if locator:
            row["locator"] = locator
        if support:
            row["supports_property"] = str(support)
        evidence.append(row)
    return evidence


def _fields_from_legacy_kind(kind: str | None) -> dict[str, Any]:
    """Map historical compound document names to ontology fields.

    This adapter is used only at provider/test boundaries while fixtures and
    contracts are migrated. Downstream code consumes the decomposed fields.
    """
    mapping: dict[str, dict[str, Any]] = {
        "questionnaire": {
            "document_genre": "questionnaire",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "data_layout": {
            "document_genre": "data_layout",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "questionnaire_support": {
            "document_genre": "questionnaire_support",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "annual_report": {
            "document_genre": "report",
            "reporting_frequency": "annual",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "quarterly_report": {
            "document_genre": "report",
            "reporting_frequency": "quarterly",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "monthly_report": {
            "document_genre": "report",
            "reporting_frequency": "monthly",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "methodology": {
            "document_genre": "methodology_note",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "sampling": {
            "document_genre": "sampling_note",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "manual": {
            "document_genre": "manual",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "codebook": {
            "document_genre": "codebook",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
        "industry_classification_isic": {
            "document_genre": "classification_code_list",
            "reporting_frequency": "not_applicable",
            "classification_domain": "industry",
            "classification_standard": "isic",
        },
        "industry_classification_other": {
            "document_genre": "classification_code_list",
            "reporting_frequency": "not_applicable",
            "classification_domain": "industry",
            "classification_standard": "other",
        },
        "occupation_classification_isco": {
            "document_genre": "classification_code_list",
            "reporting_frequency": "not_applicable",
            "classification_domain": "occupation",
            "classification_standard": "isco",
        },
        "occupation_classification_other": {
            "document_genre": "classification_code_list",
            "reporting_frequency": "not_applicable",
            "classification_domain": "occupation",
            "classification_standard": "other",
        },
        "subnational_classification": {
            "document_genre": "classification_code_list",
            "reporting_frequency": "not_applicable",
            "classification_domain": "subnational_geography",
            "classification_standard": "national",
        },
        "other": {
            "document_genre": "other",
            "reporting_frequency": "not_applicable",
            "classification_domain": "not_applicable",
            "classification_standard": "not_applicable",
        },
    }
    return dict(mapping.get(kind or "", {}))


def _candidate_from_response(response: dict[str, Any], index: int = 1) -> dict[str, Any] | None:
    if response.get("assessment_outcome") in {"unknown", "not_assessed", "invalid"}:
        return None
    fields = {
        "document_genre": response.get("document_genre"),
        "reporting_frequency": response.get("reporting_frequency", "not_applicable"),
        "classification_domain": response.get("classification_domain", "not_applicable"),
        "classification_standard": response.get("classification_standard", "not_applicable"),
    }
    if not fields["document_genre"] and "type_code" in response:
        fields.update(_fields_from_legacy_kind(response.get("type_code")))
    if not fields["document_genre"]:
        return None
    evidence = _normalize_evidence(response.get("evidence"))
    locators = response.get("locators") or response.get("extent") or []
    if not locators:
        locators = [{"kind": "whole_file"}]
    return {
        "candidate_id": response.get("candidate_id") or f"{response['current_file_name']}#candidate-{index}",
        "descriptive_label": response.get("descriptive_label")
        or response.get("descriptor")
        or fields["document_genre"],
        "stated_title": response.get("stated_title"),
        "document_genre": fields["document_genre"],
        "reporting_frequency": fields["reporting_frequency"],
        "classification_domain": fields["classification_domain"],
        "classification_standard": fields["classification_standard"],
        "classification_version": response.get("classification_version"),
        "destination": response.get("destination"),
        "descriptor": response.get("descriptor"),
        "language": response.get("language"),
        "is_language_suffix_required": response.get("is_language_suffix_required"),
        "locators": locators,
        "role": response.get("role") or "primary",
        "boundary_certainty": response.get("boundary_certainty") or "unknown",
        "completeness": response.get("completeness") or "unknown",
        "certainty": response.get("certainty", "not_applicable"),
        "uncertain_fields": [
            "document_genre" if value == "type_code" else value
            for value in response.get("uncertain_fields", [])
        ],
        "evidence": evidence or [{"statement": "No supporting evidence was provided."}],
        "disposition": response.get("disposition") or "proposed",
    }


def normalize_response(response: dict[str, Any]) -> dict[str, Any]:
    """Return the ontology-native response shape expected downstream."""
    base = {
        "current_file_name": response.get("current_file_name"),
        "readability_status": response.get("readability_status"),
        "survey_identifier_determined": response.get("survey_identifier_determined"),
        "survey_identifier": response.get("survey_identifier"),
        "source_context": response.get("source_context"),
        "document_year_stated": response.get("document_year_stated"),
        "review_reason": response.get("review_reason"),
        "blocking_flags": response.get("blocking_flags", []),
        "certainty": response.get("certainty"),
    }
    base = {key: value for key, value in base.items() if value is not None or key in {
        "survey_identifier", "source_context", "document_year_stated", "review_reason"
    }}
    if "document_candidates" in response:
        candidates = []
        for index, candidate in enumerate(response.get("document_candidates") or [], 1):
            merged = dict(response)
            merged.update(candidate)
            candidates.append(_candidate_from_response(merged, index))
        normalized = dict(base)
        normalized["assessment_outcome"] = response.get("assessment_outcome", "classified")
        normalized["document_candidates"] = [c for c in candidates if c]
        return normalized

    normalized = dict(base)
    if response.get("type_code") in {"unknown", "unreadable"}:
        normalized["assessment_outcome"] = (
            "not_assessed" if response.get("type_code") == "unreadable" else "unknown"
        )
        normalized["document_candidates"] = []
    else:
        normalized["assessment_outcome"] = "classified"
        candidate = _candidate_from_response(response)
        normalized["document_candidates"] = [candidate] if candidate else []
    return normalized


@dataclass
class DocumentCandidate:
    """A provisional document found inside the reviewed file."""

    candidate_id: str
    file_name: str
    review_case_id: str
    descriptive_label: str
    document_genre: str | None = None
    reporting_frequency: str = "not_applicable"
    classification_domain: str = "not_applicable"
    classification_standard: str = "not_applicable"
    stated_title: str | None = None
    destination: str | None = None
    descriptor: str | None = None
    language: str | None = None
    is_language_suffix_required: bool | None = None
    classification_version: str | None = None
    locators: list[dict[str, Any]] = field(default_factory=list)
    role: str = "primary"
    boundary_certainty: str = "unknown"
    completeness: str = "unknown"
    certainty: str = "not_applicable"
    uncertain_fields: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    disposition: str = "proposed"
    confirmed_occurrence: dict[str, Any] | None = None

    @property
    def classification_tuple(self) -> tuple[str | None, str, str, str]:
        return (
            self.document_genre,
            self.reporting_frequency,
            self.classification_domain,
            self.classification_standard,
        )


@dataclass
class DocumentReviewCase:
    """Operational review state for one file."""

    review_case_id: str
    file_name: str
    readability_status: str
    representation_kind: str
    coverage: dict[str, Any]
    assessment_outcome: str
    candidates: list[DocumentCandidate] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    recommended_action: str = "no_action"


@dataclass
class ClassifyResult:
    """The ontology-shaped classification record consumed downstream."""

    file_name: str
    readability_status: str
    unreadable: bool = False
    schema_valid: bool = True
    survey_identifier: str | None = None
    survey_identifier_determined: bool = True
    review_case: DocumentReviewCase | None = None
    certainty: str = "not_applicable"
    uncertain_fields: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    review_reason: str | None = None
    alternative_classification: dict[str, Any] | None = None
    # The year stated inside the document, not the folder year. blocking.py
    # compares the two when this value is present.
    document_year_stated: int | None = None
    # Provider-reported flags plus flags raised by this module's safeguards.
    blocking_flags: list[str] = field(default_factory=list)
    # Records that handover could not prepare content for the provider.
    handover_skipped: bool = False
    handover_reason: str | None = None

    @property
    def candidates(self) -> list[DocumentCandidate]:
        return self.review_case.candidates if self.review_case else []

    @property
    def primary_candidate(self) -> DocumentCandidate | None:
        return self.candidates[0] if self.candidates else None

    @property
    def destination(self) -> str | None:
        return self.primary_candidate.destination if self.primary_candidate else None

    @property
    def descriptor(self) -> str | None:
        return self.primary_candidate.descriptor if self.primary_candidate else None

    @property
    def language(self) -> str | None:
        return self.primary_candidate.language if self.primary_candidate else None

    @property
    def is_language_suffix_required(self) -> bool | None:
        candidate = self.primary_candidate
        return candidate.is_language_suffix_required if candidate else None

    @property
    def classification_version(self) -> str | None:
        candidate = self.primary_candidate
        return candidate.classification_version if candidate else None

    @property
    def document_genre(self) -> str | None:
        candidate = self.primary_candidate
        return candidate.document_genre if candidate else None


def load_responses(path: Path | str) -> dict[str, Any]:
    """Load fixture classifications keyed by current intake filenames."""
    return load_json(Path(path))


def unreadable_result(file_name: str, readability_status: str) -> ClassifyResult:
    """Return a blocked result for a file whose content cannot be read.

    Readability has already identified the file as unreadable. The classifier
    records that state directly instead of asking a provider for an answer that
    could only rely on filename or folder context.
    """
    case = DocumentReviewCase(
        review_case_id=f"{file_name}#review",
        file_name=file_name,
        readability_status=readability_status,
        representation_kind="none",
        coverage={"completeness": "none", "included": [], "truncated": False, "reason": readability_status},
        assessment_outcome="not_assessed",
    )
    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=True,
        review_case=case,
        certainty="not_applicable",
        blocking_flags=["file_unreadable"],
        evidence=[{"statement": f"File is {readability_status}; cannot be read."}],
    )


def skipped_result(file_name: str, readability_status: str, reason: str) -> ClassifyResult:
    """Return a blocked result when handover cannot prepare model content.

    Handover is the pipeline stage that packages readable document content for
    the live model. When it cannot build that packet, ``run_read_path`` skips
    the provider and preserves the reason for review and audit output.
    """
    case = DocumentReviewCase(
        review_case_id=f"{file_name}#review",
        file_name=file_name,
        readability_status=readability_status,
        representation_kind="none",
        coverage={"completeness": "none", "included": [], "truncated": False, "reason": reason},
        assessment_outcome="not_assessed",
    )
    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=True,
        review_case=case,
        certainty="not_applicable",
        blocking_flags=["file_unreadable"],
        evidence=[{"statement": f"No document could be handed to the classifier: {reason}"}],
        review_reason=f"Skipped before the classifier: {reason}",
        handover_skipped=True,
        handover_reason=reason,
    )


def classify(
    file_name: str,
    readability_status: str,
    responses: Any,
    contracts: Contracts,
    packet: Any = None,
) -> ClassifyResult:
    """Return the normalized classification for one intake file.

    ``responses`` may already be a provider, a fixture mapping, or a fixture
    JSON path. A live provider receives ``packet`` from handover; a fixture
    provider uses the file name. Provider failures propagate to the orchestrator,
    while schema failures return an invalid result that the blocking stage can
    turn into a batch stop.
    """
    # Unreadable files cannot support a content-based answer. Return a blocking
    # result before resolving or calling the provider.
    if contracts.is_unreadable_status(readability_status):
        return unreadable_result(file_name, readability_status)

    # Resolve the answer source after the unreadable short-circuit so fixtures
    # do not need entries for files that cannot be classified from content.
    provider = response_provider.coerce_provider(responses)
    raw_response = provider.get(packet if packet is not None else file_name)
    forbidden = {"proposed_file_name", "proposed_filename", "filename"}
    if forbidden.intersection(raw_response):
        return ClassifyResult(
            file_name=file_name,
            readability_status=readability_status,
            schema_valid=False,
            certainty="not_applicable",
            blocking_flags=["schema_validation_failed"],
            review_reason="Schema validation failed: model attempted to name the file",
        )
    response = normalize_response(raw_response)

    # Validate at the provider boundary. Invalid answers keep the file in the
    # batch as a blocked result, which lets blocking.py halt deterministically.
    try:
        contracts.validate_classifier_output(response)
    except ClassifierValidationError as exc:
        return ClassifyResult(
            file_name=file_name,
            readability_status=readability_status,
            schema_valid=False,
            # An invalid answer contains no usable classification judgment.
            certainty="not_applicable",
            blocking_flags=["schema_validation_failed"],
            review_reason=f"Schema validation failed: {exc}",
        )

    # Carry provider-reported blocking codes forward so the deterministic
    # blocking stage can combine them with checks raised by code.
    model_flags = [flag["code"] for flag in response.get("blocking_flags", [])]

    candidates: list[DocumentCandidate] = []
    for item in response.get("document_candidates", []):
        certainty = item.get("certainty", response.get("certainty", "not_applicable"))
        candidates.append(DocumentCandidate(
            candidate_id=item["candidate_id"],
            file_name=file_name,
            review_case_id=f"{file_name}#review",
            descriptive_label=item["descriptive_label"],
            stated_title=item.get("stated_title"),
            document_genre=item.get("document_genre"),
            reporting_frequency=item.get("reporting_frequency", "not_applicable"),
            classification_domain=item.get("classification_domain", "not_applicable"),
            classification_standard=item.get("classification_standard", "not_applicable"),
            classification_version=item.get("classification_version"),
            destination=item.get("destination"),
            descriptor=item.get("descriptor"),
            language=item.get("language"),
            is_language_suffix_required=item.get("is_language_suffix_required"),
            locators=list(item.get("locators") or [{"kind": "whole_file"}]),
            role=item.get("role", "primary"),
            boundary_certainty=item.get("boundary_certainty", "unknown"),
            completeness=item.get("completeness", "unknown"),
            certainty=certainty,
            uncertain_fields=list(item.get("uncertain_fields", [])),
            evidence=list(item.get("evidence", [])),
            disposition=item.get("disposition", "proposed"),
        ))
    certainty = candidates[0].certainty if candidates else response.get("certainty", "not_applicable")
    if response.get("assessment_outcome") == "unknown" and certainty == "sure":
        certainty = "review"

    review_case = DocumentReviewCase(
        review_case_id=f"{file_name}#review",
        file_name=file_name,
        readability_status=readability_status,
        representation_kind=(packet or {}).get("representation_kind", "none" if packet is None else "converted_text"),
        coverage=(packet or {}).get("coverage") or {
            "completeness": "unknown",
            "included": [],
            "truncated": False,
        },
        assessment_outcome=response.get("assessment_outcome", "classified"),
        candidates=candidates,
    )

    # Convert the validated answer into the stable shape used by assemble,
    # blocking, decide, and review. Missing optional fields remain empty.
    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=False,
        schema_valid=True,
        survey_identifier=response.get("survey_identifier"),
        survey_identifier_determined=response.get("survey_identifier_determined", True),
        review_case=review_case,
        certainty=certainty,
        uncertain_fields=list(candidates[0].uncertain_fields if candidates else response.get("uncertain_fields", [])),
        evidence=list(candidates[0].evidence if candidates else _normalize_evidence(response.get("evidence"))),
        review_reason=response.get("review_reason"),
        alternative_classification=response.get("alternative_classification"),
        document_year_stated=response.get("document_year_stated"),
        blocking_flags=model_flags,
    )
