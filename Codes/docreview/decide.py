"""Create the filing recommendation for each file in a docreview run.

``decide`` returns ``auto_file`` or ``needs_human`` after filename checks and
blocking evaluation. In the nine-stage pipeline--intake, readability, handover,
classify, assemble, blocking, decide, review, filing--this is the ``decide``
gate between blocking and review. It rejects any file with failed checks,
file-level blocking conditions, or an unusable classification, then compares the
classifier's certainty (its nonnumeric judgment) with the document type's
taxonomy risk: low-risk types accept ``sure`` or ``review``; high-risk types
require ``sure``. Missing or unrecognized values always require a person.

``batch_status`` separately reports whether the run must stop. A batch halt
prevents the filing stage from moving any files, but it does not change the
recommendation recorded for an otherwise clean file.
"""
from __future__ import annotations

from typing import Any

from assemble import CheckResult
from contracts import Contracts, ContractError
from classify import _fields_from_legacy_kind


SURE = "sure"
REVIEW = "review"
NOT_APPLICABLE = "not_applicable"

# Map each contract-defined auto-file risk level to the certainty values that
# clear it. The type-to-risk assignments live in the taxonomy, so moving a type
# between risk levels is a contract change rather than a code change.
_AUTO_FILE_CERTAINTY: dict[str, frozenset[str]] = {
    "high": frozenset({SURE}),
    "low": frozenset({SURE, REVIEW}),
}


def _candidate_fields(candidate: Any) -> tuple[str | None, str, str, str]:
    if isinstance(candidate, str):
        fields = _fields_from_legacy_kind(candidate)
        return (
            fields.get("document_genre"),
            fields.get("reporting_frequency", "not_applicable"),
            fields.get("classification_domain", "not_applicable"),
            fields.get("classification_standard", "not_applicable"),
        )
    return (
        getattr(candidate, "document_genre", None),
        getattr(candidate, "reporting_frequency", "not_applicable"),
        getattr(candidate, "classification_domain", "not_applicable"),
        getattr(candidate, "classification_standard", "not_applicable"),
    )


def decide(
    check_result: CheckResult | None,
    per_file_blocking: list[str],
    certainty: str,
    candidate: Any,
    contracts: Contracts,
) -> str:
    """Return the recommended action for one candidate.

    ``check_result`` contains the deterministic filename and destination
    checks. ``per_file_blocking`` contains every blocking condition raised for
    this file. These safeguards take precedence over certainty and type risk.

    This decision is independent of the run-level batch halt; ``batch_status``
    and the filing stage handle that separately.
    """
    # Require a trusted proposed name before applying the risk policy. The
    # assemble stage validates name shape, source extension preservation, and
    # destination folder so the gate does not approve an unsafe target.
    if check_result is None:
        return "needs_human"
    if not check_result.all_pass:
        return "needs_human"

    # Honor file-level blocking conditions before certainty. Some conditions
    # only route this file to review, while others also halt the batch later.
    if per_file_blocking:
        return "needs_human"

    # ``not_applicable`` means the classifier could not judge the file, so the
    # gate has no certainty value to weigh against taxonomy risk.
    if certainty == NOT_APPLICABLE:
        return "needs_human"

    # Reject missing, unknown, and contract-defined never-file types before
    # reading a risk level. Escape hatches are fallback types such as
    # ``unknown`` and ``unreadable`` that always need human review.
    genre, frequency, domain, standard = _candidate_fields(candidate)
    if candidate is None or contracts.never_auto_file_classification(genre, frequency, domain, standard):
        return "needs_human"

    # Read the type's risk from the taxonomy. If the contract has no usable
    # risk for the type, route to a person instead of guessing.
    try:
        risk = contracts.classification_auto_file_risk(genre, frequency, domain, standard)
    except ContractError:
        return "needs_human"

    # Apply the certainty requirement for the risk level. Unknown risk or
    # certainty values fail closed, meaning they cannot trigger a file move.
    allowed = _AUTO_FILE_CERTAINTY.get(risk)
    if allowed is None or certainty not in allowed:
        return "needs_human"
    return "auto_file"


def batch_status(blocking: Any) -> str:
    """Return the run-level status without changing any per-file decision.

    The blocking evaluator sets ``halt`` when any condition with the
    ``block_batch`` action occurs anywhere in the run.
    """
    return "halt" if getattr(blocking, "halt", False) else "continue"
