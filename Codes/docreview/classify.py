"""Step 2.3 - Classify.

The classifier's ANSWER comes from a provider (``response_provider``); this
module owns everything around it. For an unreadable file it short-circuits
WITHOUT touching the provider - that short-circuit is a cost guard as much as a
correctness one, because an unreadable file would otherwise buy a paid model
call on a document nobody can read. For every other file it asks the provider,
validates the answer against the frozen schema, and returns the classification
parts. A validation failure is a recorded outcome (schema_validation_failed),
never a swallowed exception.

The provider is the ONLY thing that changes between a fixture run and a live
run. Nothing below ``contracts.validate_classifier_output`` knows or cares which
one served the object:

  * ``FixtureProvider``   - the canned ``fixtures/responses.json``.
  * ``LiveModelProvider`` - a real multimodal model that reads the document.

``responses`` still accepts a plain dict for backwards compatibility, so an
existing call site keeps working unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vendored import load_json
from contracts import Contracts, ClassifierValidationError
import readability
import response_provider


@dataclass
class ClassifyResult:
    file_name: str
    readability_status: str
    unreadable: bool = False
    schema_valid: bool = True
    survey_identifier: str | None = None
    survey_identifier_determined: bool = True
    type_code: str | None = None
    destination: str | None = None
    descriptor: str | None = None
    language: str | None = None
    is_language_suffix_required: bool | None = None
    classification_version: str | None = None
    # One of "sure", "review", "not_applicable". No number, ever. The default is
    # the safe one: not_applicable never files itself, so a result nobody filled
    # in cannot be filed by accident.
    certainty: str = "not_applicable"
    uncertain_fields: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    review_reason: str | None = None
    alternative_classification: dict[str, Any] | None = None
    # The year the DOCUMENT states about itself (schema: document_year_stated).
    # It is NOT the folder year. Deterministic code in blocking.py compares the
    # two and raises document_year_mismatch on a disagreement. Absent in the
    # answer is the same as null: no year was stated, so no check runs.
    document_year_stated: int | None = None
    # Per-file blocking codes the model can see (schema blocking_flags) plus
    # the code-detected short-circuit / validation ones.
    blocking_flags: list[str] = field(default_factory=list)
    # True when the file never reached the classifier because no document could
    # be handed over (see ``skipped_result``). Audit/telemetry only.
    handover_skipped: bool = False
    handover_reason: str | None = None
    # True when a cached-only read found no cached answer for this file (see
    # ``pending_result``). The file is readable and model-bound; the model
    # call waits for the next consent.
    pending_classification: bool = False


def load_responses(path: Path | str) -> dict[str, Any]:
    """Load the canned responses.json (object keyed by current filename)."""
    return load_json(Path(path))


# What to do about a format this pipeline cannot open. The remedy is one
# step a person can take, named for the format they actually have. A note
# that says only "unsupported" tells the reader their file is a problem and
# leaves them to work out the rest.
_REMEDIES = {
    ".doc": "Save it as .docx and run again.",
    ".rtf": "Save it as .docx and run again.",
    ".odt": "Save it as .docx and run again.",
    ".pages": "Export it as .docx or PDF and run again.",
    ".ppt": "Export it as a PDF and run again.",
    ".pptx": "Export it as a PDF and run again.",
    ".xlsb": "Save it as .xlsx and run again.",
    ".zip": "Unzip it into the Doc folder and run again.",
    ".rar": "Extract it into the Doc folder and run again.",
    ".7z": "Extract it into the Doc folder and run again.",
}


# The status word in front of a specific reason, such as
# "Corrupted: the PDF does not open: EOF marker not found."
_STATUS_WORDS = {"unsupported": "Unsupported", "encrypted": "Encrypted",
                 "corrupted": "Corrupted", "empty": "Empty"}


def unreadable_reason(file_name: str, readability_status: str,
                      reason: str | None = None) -> str:
    """One sentence saying what is wrong and, when it is knowable, what to do.

    The status alone is a category, not an instruction. A folder from a
    statistics office is full of formats older than the pipeline, and for
    most of them the fix is one save-as away.

    ``reason`` is readability.explain's reason for this file. With it, the
    sentence names the status and the specific cause, such as "Corrupted:
    the PDF does not open: EOF marker not found." Without it, the sentence
    says only what the status means.
    """
    suffix = Path(file_name).suffix.lower()
    if reason and str(reason).strip():
        word = _STATUS_WORDS.get(readability_status, readability_status)
        sentence = f"{word}: {str(reason).strip().rstrip('.')}."
        remedy = None
        if readability_status == "unsupported":
            remedy = _REMEDIES.get(suffix)
        elif readability_status == "encrypted":
            remedy = "Remove the password and run again."
        return f"{sentence} {remedy}" if remedy else sentence
    if readability_status == "unsupported":
        named = suffix or "no extension"
        remedy = _REMEDIES.get(suffix)
        if remedy:
            return f"This pipeline cannot open {named}. {remedy}"
        readable = sorted(readability.SUPPORTED_EXTENSIONS)
        return (f"This pipeline cannot open {named}. It reads "
                f"{', '.join(readable[:-1])} and {readable[-1]}.")
    if readability_status == "encrypted":
        return "The file is password protected. Remove the password and run again."
    if readability_status == "empty":
        return "The file holds nothing to read."
    if readability_status == "corrupted":
        return "The file is damaged and will not open."
    return f"File is {readability_status}; cannot be read."


def unreadable_result(file_name: str, readability_status: str,
                      reason: str | None = None) -> ClassifyResult:
    """The short-circuit result for a file that cannot be read at all.

    ``reason`` is readability.explain's reason, and it goes into the
    evidence, which the review table, the audit log and the screen show.
    """
    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=True,
        type_code="unreadable",
        destination=None,
        # Nobody judged this file, so there is no judgment to rate. That is
        # not_applicable, not review: review means we looked and hesitated.
        certainty="not_applicable",
        blocking_flags=["file_unreadable"],
        evidence=[{"finding": unreadable_reason(file_name, readability_status,
                                                reason)}],
    )


def readme_result(file_name: str, readability_status: str) -> ClassifyResult:
    """The settled result for the provenance ReadMe.

    Its name is fixed by contract and its home is Doc/Technical, so the
    classification is known before anything is read. Certainty is `sure`
    because nothing was guessed: the filename IS the identification.
    """
    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=False,
        type_code="other",
        destination="Technical",
        certainty="sure",
        evidence=[{"finding": "The provenance ReadMe, identified by its fixed "
                              "filename. It is never renamed and belongs in "
                              "Doc/Technical."}],
    )


def skipped_result(file_name: str, readability_status: str, reason: str) -> ClassifyResult:
    """The result for a file whose content could not be handed to the model.

    ``handover.build_packet`` returns ``buildable: False`` when it cannot get a
    document in front of the model (a scan in a format with no converter, a
    file with no substantive text, an oversized attachment, a PDF that will not
    open). Such a file is RECORDED and SKIPPED: sending it would be a paid call
    on empty content whose only remaining signal is the filename, which is
    exactly the confident-wrong generator this design exists to prevent.

    The result carries the same shape as the unreadable short-circuit - no
    classification is invented, ``file_unreadable`` fires, and the file routes
    to a human - plus the handover reason so the row says why.
    """
    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=True,
        type_code="unreadable",
        destination=None,
        # Same as the unreadable short-circuit: no document reached the model,
        # so no judgment exists to rate.
        certainty="not_applicable",
        blocking_flags=["file_unreadable"],
        evidence=[{"finding": f"No document could be handed to the classifier: {reason}"}],
        review_reason=f"Skipped before the classifier: {reason}",
        handover_skipped=True,
        handover_reason=reason,
    )


# The one evidence sentence for a cached-only miss. run_read_path carries it
# in skipped_before_classifier and the row shows it as the reason. The exact
# wording is a seam contract; screens and tests match it.
NOT_YET_CLASSIFIED = "not yet classified; the model call waits for the next consent"


def pending_result(file_name: str, readability_status: str) -> ClassifyResult:
    """The result for a readable file a cached-only read could not serve.

    The file is model-bound but no run has paid for its answer yet, and a
    cached-only read never calls. This is a first-class SKIP, not a fault:
    no blocking code fires, the type stays None so no name is built, and
    ``certainty`` stays not_applicable so the decision gate routes the row
    to needs_human on its own. It must never look like an unreadable file,
    a schema failure, or a batch block.
    """
    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=False,
        schema_valid=True,
        type_code=None,
        destination=None,
        certainty="not_applicable",
        blocking_flags=[],
        # The one sentence lives in the evidence finding alone. Setting
        # review_reason too would print it twice on the row.
        evidence=[{"finding": NOT_YET_CLASSIFIED}],
        pending_classification=True,
    )


def classify(
    file_name: str,
    readability_status: str,
    responses: Any,
    contracts: Contracts,
    packet: Any = None,
    readability_reason: str | None = None,
) -> ClassifyResult:
    """Classify one file.

    ``responses`` is the provider seam: a provider object, a plain dict of
    canned answers, or a path to ``responses.json``. ``packet`` is the content
    packet from ``handover.build_packet``; it is required by a live provider and
    ignored by the fixture one. When it is None the file NAME is used as the
    lookup key, which is all the fixture provider ever needed.
    ``readability_reason`` is readability.explain's reason; an unreadable
    file carries it in its evidence.
    """
    # Short-circuit: unreadable files need no model answer. This stays AHEAD of
    # the provider on purpose - reaching the provider here would be a wasted
    # paid call on a file that by definition carries nothing to read.
    if contracts.is_unreadable_status(readability_status):
        return unreadable_result(file_name, readability_status,
                                 readability_reason)

    # The same reasoning for the provenance ReadMe. It is identified by its
    # one fixed filename, it is never renamed, and it always belongs in
    # Doc/Technical, so there is nothing for a model to decide and paying
    # for the call would buy an answer that is thrown away.
    if file_name == contracts.readme_filename():
        return readme_result(file_name, readability_status)

    provider = response_provider.coerce_provider(responses)
    response = provider.get(packet if packet is not None else file_name)

    try:
        contracts.validate_classifier_output(response)
    except ClassifierValidationError as exc:
        return ClassifyResult(
            file_name=file_name,
            readability_status=readability_status,
            schema_valid=False,
            # The answer is unusable, so we hold no judgment about this file at
            # all. not_applicable, and it routes to a person either way because
            # schema_validation_failed is a blocking code.
            certainty="not_applicable",
            blocking_flags=["schema_validation_failed"],
            review_reason=f"Schema validation failed: {exc}",
        )

    model_flags = [flag["code"] for flag in response.get("blocking_flags", [])]

    # Certainty is set by plain code, not passed through. The schema says an
    # unreadable file is ALWAYS not_applicable and an Unknown classification is
    # NEVER sure, but the schema only enforces the unreadable half - "unknown" +
    # "sure" validates. A model that says it cannot tell what a file is, and
    # says it confidently, must not read as sure anywhere downstream, so the
    # correction happens here rather than being hoped for.
    #
    # The two hatches differ on purpose. Unreadable means nothing was ever
    # judged, so not_applicable. Unknown means the model did read the file and
    # still could not choose, so review - unless it already said not_applicable,
    # which is a weaker claim and stands.
    type_code = response.get("type_code")
    certainty = response.get("certainty", "not_applicable")
    if type_code == "unreadable":
        certainty = "not_applicable"
    elif type_code == "unknown" and certainty == "sure":
        certainty = "review"

    return ClassifyResult(
        file_name=file_name,
        readability_status=readability_status,
        unreadable=False,
        schema_valid=True,
        survey_identifier=response.get("survey_identifier"),
        survey_identifier_determined=response.get("survey_identifier_determined", True),
        type_code=type_code,
        destination=response.get("destination"),
        descriptor=response.get("descriptor"),
        language=response.get("language"),
        is_language_suffix_required=response.get("is_language_suffix_required"),
        classification_version=response.get("classification_version"),
        certainty=certainty,
        uncertain_fields=list(response.get("uncertain_fields", [])),
        evidence=list(response.get("evidence", [])),
        review_reason=response.get("review_reason"),
        alternative_classification=response.get("alternative_classification"),
        document_year_stated=response.get("document_year_stated"),
        blocking_flags=model_flags,
    )
