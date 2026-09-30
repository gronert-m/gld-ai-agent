"""Transport model proposals through a small schema, then validate locally.

The variable output schemas intentionally use full Draft 7 JSON Schema.  A
model gateway may accept a smaller schema dialect for tool arguments.  Rather
than weaken the authoritative variable schema, this module transports the
proposal as JSON text and applies the full schema and reference checks after
the tool call returns.
"""
from __future__ import annotations

import json
import math
import re
from copy import deepcopy
from typing import Any, Iterable, Mapping

try:
    from . import schema_catalog
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import schema_catalog

TOOL_NAME = "submit_variable_proposal"
REPAIR_TOOL_NAME = "repair_variable_proposal"
DEFAULT_MAX_PROPOSAL_BYTES = 2_000_000
DEFAULT_MAX_JSON_DEPTH = 100
DEFAULT_MAX_PATCH_OPERATIONS = 128
DEFAULT_MAX_PATCH_BYTES = 65_536


class ProposalTransportError(ValueError):
    """A proposal could not cross the model-to-runtime trust boundary."""


class ProposalRepairRequired(ProposalTransportError):
    """A bound draft is retained in memory and needs a restricted repair.

    ``base_revision`` is an opaque, runtime-owned counter.  The exception never
    carries the rejected proposal or patch.
    """

    def __init__(
        self,
        message: str,
        *,
        base_revision: int,
        locations: Iterable[str] = (),
        error_count: int = 1,
    ) -> None:
        super().__init__(message)
        self.base_revision = base_revision
        self.locations = tuple(locations)
        # The number of local errors in this answer. A second repair is
        # allowed only when a repair leaves fewer errors than before.
        self.error_count = max(int(error_count), 1)


class _SafeProposalTransportError(ProposalTransportError):
    """An internal rejection whose message contains runtime-owned text only."""


class _CandidateValidationError(_SafeProposalTransportError):
    """A correctly bound candidate failed authoritative local validation."""

    def __init__(self, message: str, *, locations: Iterable[str] = (),
                 repair_locations: Iterable[str] | None = None,
                 error_count: int = 1) -> None:
        super().__init__(message)
        self.locations = tuple(locations)
        self.repair_locations = tuple(
            self.locations if repair_locations is None else repair_locations
        )
        self.error_count = max(int(error_count), 1)


def tool_schema(variable: str) -> dict[str, Any]:
    """Return a gateway-neutral tool definition for one expected variable."""
    return section_tool_schema([variable])


def section_tool_schema(allowed_variables: Iterable[str]) -> dict[str, Any]:
    """Return one stable submit tool for a section's allowed variables.

    The enum helps the model, but it is not the security boundary.  Every
    submission still passes an explicit ``expected_variable`` to the local
    decoder or :class:`ProposalDraftSession`.
    """
    variables = _normalize_allowed_variables(allowed_variables)
    return {
        "name": TOOL_NAME,
        "description": (
            "Submit one GLD variable proposal. The runtime will validate it "
            "against the complete local output schema."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {
                    "type": "string",
                    "enum": variables,
                    "description": "The GLD output variable assigned to this task.",
                },
                "proposal": {
                    "type": "object",
                    "description": (
                        "A proposal conforming to the supplied local output schema. "
                        "The gateway leaves this object open; the authoritative local "
                        "validator applies every variable-specific constraint."
                    ),
                },
            },
            "required": ["variable", "proposal"],
            "additionalProperties": False,
        },
    }


def repair_tool_schema(allowed_variables: str | Iterable[str]) -> dict[str, Any]:
    """Return the small transport schema for an incremental proposal repair."""
    if isinstance(allowed_variables, str):
        allowed_variables = [allowed_variables]
    variables = _normalize_allowed_variables(allowed_variables)
    return {
        "name": REPAIR_TOOL_NAME,
        "description": (
            "Repair the current in-memory proposal draft with a small JSON "
            "Patch. Only add, replace, and remove operations are accepted."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {"type": "string", "enum": variables},
                "base_revision": {"type": "integer", "minimum": 1},
                "patch": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": DEFAULT_MAX_PATCH_OPERATIONS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {
                                "type": "string",
                                "enum": ["add", "replace", "remove"],
                            },
                            "path": {"type": "string"},
                            # Optional at the gateway because remove has no value.
                            # The local decoder enforces operation-specific fields.
                            "value": {},
                        },
                        "required": ["op", "path"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["variable", "base_revision", "patch"],
            "additionalProperties": False,
        },
    }


def decode_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    available_columns: Any = None,
    proposal_schema: Mapping[str, Any] | None = None,
    expected_input_revision: Mapping[str, Any] | None = None,
    expected_shared_payload_sha256: str | None = None,
    expected_survey_id: str | None = None,
    expected_row_unit: str | None = None,
    questionnaire_documents: Mapping[str, int] | None = None,
    expected_dependency_revisions: Mapping[str, str] | None = None,
    max_proposal_bytes: int = DEFAULT_MAX_PROPOSAL_BYTES,
    max_json_depth: int = DEFAULT_MAX_JSON_DEPTH,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Decode a tool call and apply the authoritative local validation.

    ``arguments`` may be the raw JSON arguments emitted by a gateway or the
    already-decoded mapping used by tests and local runners.  Duplicate object
    keys and non-finite numbers are rejected before schema validation.

    The untrusted arguments are processed in a private frame.  On failure this
    public frame retains only a bounded, non-payload error message before it
    raises.  This keeps rejected questionnaire text and respondent-derived
    values out of the exception chain and transport traceback locals.
    """
    safe_message: str | None = None
    try:
        return _decode_submission(
            arguments,
            expected_variable=expected_variable,
            available_columns=available_columns,
            proposal_schema=proposal_schema,
            expected_input_revision=expected_input_revision,
            expected_shared_payload_sha256=expected_shared_payload_sha256,
            expected_survey_id=expected_survey_id,
            expected_row_unit=expected_row_unit,
            questionnaire_documents=questionnaire_documents,
            expected_dependency_revisions=expected_dependency_revisions,
            max_proposal_bytes=max_proposal_bytes,
            max_json_depth=max_json_depth,
        )
    except _SafeProposalTransportError as error:
        # All messages produced below are fixed runtime text plus trusted schema
        # metadata.  Do not retain the exception object outside this handler.
        safe_message = str(error)
    except Exception as error:
        # Unexpected parser/validator failures expose only a bounded class code.
        safe_message = (
            "The proposal transport failed safely "
            f"({_safe_error_code(error)})"
        )

    # Delete every caller-supplied object before creating the public exception.
    # Raising after the handlers also prevents implicit exception chaining.
    del arguments, available_columns, proposal_schema, expected_input_revision
    del expected_shared_payload_sha256
    del expected_survey_id, expected_row_unit, questionnaire_documents
    del expected_dependency_revisions
    raise ProposalTransportError(safe_message)


def _decode_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    available_columns: Any,
    proposal_schema: Mapping[str, Any] | None,
    expected_input_revision: Mapping[str, Any] | None,
    expected_shared_payload_sha256: str | None,
    expected_survey_id: str | None,
    expected_row_unit: str | None,
    questionnaire_documents: Mapping[str, int] | None,
    expected_dependency_revisions: Mapping[str, str] | None,
    max_proposal_bytes: int,
    max_json_depth: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Process untrusted proposal content inside a disposable stack frame."""
    _check_trusted_context(
        expected_variable=expected_variable,
        available_columns=available_columns,
        proposal_schema=proposal_schema,
        expected_input_revision=expected_input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        expected_survey_id=expected_survey_id,
        expected_row_unit=expected_row_unit,
        questionnaire_documents=questionnaire_documents,
        expected_dependency_revisions=expected_dependency_revisions,
        max_proposal_bytes=max_proposal_bytes,
        max_json_depth=max_json_depth,
    )
    proposal = _load_bound_submission(
        arguments,
        expected_variable=expected_variable,
        expected_input_revision=expected_input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        expected_survey_id=expected_survey_id,
        expected_row_unit=expected_row_unit,
        expected_dependency_revisions=expected_dependency_revisions,
        max_proposal_bytes=max_proposal_bytes,
        max_json_depth=max_json_depth,
    )
    validation = _validate_candidate(
        proposal,
        available_columns=available_columns,
        proposal_schema=proposal_schema,
        questionnaire_documents=questionnaire_documents,
    )
    return proposal, validation


class ProposalDraftSession:
    """Keep one proposal draft in memory while the model repairs it.

    Bound but schema-invalid proposals remain private to this object.  Callers
    receive only a safe validation location and an integer revision to use in
    the next repair call.  Neither invalid drafts nor patch envelopes are
    written by this class.  Only :meth:`accepted` exposes a defensive copy, and
    only after the complete proposal validates.
    """

    def __init__(
        self,
        *,
        expected_variable: str,
        available_columns: Any,
        available_category_values: Mapping[str, Any] | None = None,
        proposal_schema: Mapping[str, Any],
        expected_input_revision: Mapping[str, Any],
        expected_shared_payload_sha256: str,
        expected_survey_id: str | None = None,
        expected_row_unit: str | None = None,
        questionnaire_documents: Mapping[str, int] | None = None,
        require_questionnaire_evidence: bool = False,
        expected_dependency_revisions: Mapping[str, str] | None = None,
        max_proposal_bytes: int = DEFAULT_MAX_PROPOSAL_BYTES,
        max_json_depth: int = DEFAULT_MAX_JSON_DEPTH,
        max_patch_operations: int = DEFAULT_MAX_PATCH_OPERATIONS,
        max_patch_bytes: int = DEFAULT_MAX_PATCH_BYTES,
    ) -> None:
        _check_trusted_context(
            expected_variable=expected_variable,
            available_columns=available_columns,
            proposal_schema=proposal_schema,
            expected_input_revision=expected_input_revision,
            expected_shared_payload_sha256=expected_shared_payload_sha256,
            expected_survey_id=expected_survey_id,
            expected_row_unit=expected_row_unit,
            questionnaire_documents=questionnaire_documents,
            expected_dependency_revisions=expected_dependency_revisions,
            max_proposal_bytes=max_proposal_bytes,
            max_json_depth=max_json_depth,
        )
        if max_patch_operations < 1:
            raise ValueError("max_patch_operations must be positive")
        if max_patch_bytes < 1:
            raise ValueError("max_patch_bytes must be positive")
        if not isinstance(require_questionnaire_evidence, bool):
            raise ValueError("require_questionnaire_evidence must be boolean")
        if available_category_values is not None \
                and not isinstance(available_category_values, Mapping):
            raise ValueError("available_category_values must be a mapping")
        self._expected_variable = expected_variable
        self._available_columns = deepcopy(available_columns)
        self._available_category_values = (
            None if available_category_values is None
            else deepcopy(dict(available_category_values))
        )
        self._expected_input_revision = deepcopy(dict(expected_input_revision))
        self._expected_shared_payload_sha256 = expected_shared_payload_sha256
        self._proposal_schema = deepcopy(dict(proposal_schema))
        self._expected_survey_id = expected_survey_id
        self._expected_row_unit = expected_row_unit
        self._questionnaire_documents = (
            None if questionnaire_documents is None
            else deepcopy(dict(questionnaire_documents))
        )
        self._require_questionnaire_evidence = require_questionnaire_evidence
        self._expected_dependency_revisions = (
            None if expected_dependency_revisions is None
            else deepcopy(dict(expected_dependency_revisions))
        )
        self._max_proposal_bytes = max_proposal_bytes
        self._max_json_depth = max_json_depth
        self._max_patch_operations = max_patch_operations
        self._max_patch_bytes = max_patch_bytes
        self._draft: dict[str, Any] | None = None
        self._validation: dict[str, Any] | None = None
        self._repair_locations: tuple[str, ...] = ()
        self._revision = 0

    @property
    def revision(self) -> int:
        """Return the current runtime-owned draft revision, or zero if empty."""
        return self._revision

    @property
    def has_draft(self) -> bool:
        return self._draft is not None

    @property
    def is_valid(self) -> bool:
        return self._draft is not None and self._validation is not None

    def submit(
        self, arguments: str | Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Replace the current draft with a full, correctly bound submission."""
        safe_message: str | None = None
        safe_locations: tuple[str, ...] = ()
        error_count = 1
        needs_repair = False
        try:
            return _submit_draft(self, arguments)
        except _CandidateValidationError as error:
            safe_message = str(error)
            safe_locations = error.locations
            error_count = error.error_count
            self._repair_locations = error.repair_locations
            needs_repair = True
        except _SafeProposalTransportError as error:
            safe_message = str(error)
        except Exception as error:
            safe_message = (
                "The proposal transport failed safely "
                f"({_safe_error_code(error)})"
            )

        del arguments
        if needs_repair:
            raise ProposalRepairRequired(
                safe_message,
                base_revision=self._revision,
                locations=safe_locations,
                error_count=error_count,
            )
        raise ProposalTransportError(safe_message)

    def repair(
        self, arguments: str | Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Apply a restricted patch, then validate the complete patched draft."""
        safe_message: str | None = None
        safe_locations: tuple[str, ...] = ()
        error_count = 1
        needs_repair = False
        try:
            return _repair_draft(self, arguments)
        except _CandidateValidationError as error:
            safe_message = str(error)
            safe_locations = error.locations
            error_count = error.error_count
            self._repair_locations = error.repair_locations
            needs_repair = True
        except _SafeProposalTransportError as error:
            safe_message = str(error)
        except Exception as error:
            safe_message = (
                "The proposal repair failed safely "
                f"({_safe_error_code(error)})"
            )

        del arguments
        if needs_repair:
            raise ProposalRepairRequired(
                safe_message,
                base_revision=self._revision,
                locations=safe_locations,
                error_count=error_count,
            )
        raise ProposalTransportError(safe_message)

    def accepted(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return defensive copies of the current valid proposal and result."""
        if self._draft is None or self._validation is None:
            raise ProposalTransportError(
                "The current in-memory proposal draft has not passed validation"
            )
        return deepcopy(self._draft), deepcopy(self._validation)

    def _set_draft(self, proposal: Mapping[str, Any]) -> None:
        self._draft = deepcopy(dict(proposal))
        self._validation = None
        self._revision += 1


def _submit_draft(
    session: ProposalDraftSession,
    arguments: str | Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Process a full draft in a disposable frame containing private values."""
    candidate = _load_bound_submission(
        arguments,
        expected_variable=session._expected_variable,
        expected_input_revision=session._expected_input_revision,
        expected_shared_payload_sha256=session._expected_shared_payload_sha256,
        expected_survey_id=session._expected_survey_id,
        expected_row_unit=session._expected_row_unit,
        expected_dependency_revisions=session._expected_dependency_revisions,
        max_proposal_bytes=session._max_proposal_bytes,
        max_json_depth=session._max_json_depth,
    )
    # A correctly bound candidate may be retained even when its schema is
    # invalid. It never leaves the session until fully valid.
    session._set_draft(candidate)
    validation = _validate_candidate(
        candidate,
        available_columns=session._available_columns,
        proposal_schema=session._proposal_schema,
        available_category_values=session._available_category_values,
        questionnaire_documents=session._questionnaire_documents,
        require_questionnaire_evidence=session._require_questionnaire_evidence,
    )
    session._validation = validation
    session._repair_locations = ()
    return session.accepted()


def _repair_draft(
    session: ProposalDraftSession,
    arguments: str | Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Process a repair in a disposable frame containing private values."""
    # CHANGED (2026-09-29, data logic): a repair may change any part of the
    # draft. The complete draft is validated again after each patch, so a
    # rule that limits a patch to the reported locations guards nothing. An
    # error without a mapped location can also be repaired.
    if session._draft is None or session._validation is not None:
        raise _SafeProposalTransportError(
            "The current proposal draft does not require a repair"
        )
    envelope = _load_repair_envelope(
        arguments,
        expected_variable=session._expected_variable,
        expected_revision=session._revision,
        max_proposal_bytes=session._max_proposal_bytes,
        max_json_depth=session._max_json_depth,
        max_patch_operations=session._max_patch_operations,
        max_patch_bytes=session._max_patch_bytes,
    )
    candidate = _apply_patch(session._draft, envelope["patch"])
    _assert_bound_proposal(
        candidate,
        expected_variable=session._expected_variable,
        expected_input_revision=session._expected_input_revision,
        expected_shared_payload_sha256=session._expected_shared_payload_sha256,
        expected_survey_id=session._expected_survey_id,
        expected_row_unit=session._expected_row_unit,
        expected_dependency_revisions=session._expected_dependency_revisions,
    )
    _check_encoded_size(candidate, "Proposal", session._max_proposal_bytes)
    session._set_draft(candidate)
    validation = _validate_candidate(
        candidate,
        available_columns=session._available_columns,
        proposal_schema=session._proposal_schema,
        available_category_values=session._available_category_values,
        questionnaire_documents=session._questionnaire_documents,
        require_questionnaire_evidence=session._require_questionnaire_evidence,
    )
    session._validation = validation
    session._repair_locations = ()
    return session.accepted()


def load_output_schema(variable: str) -> dict[str, Any]:
    """Load the complete local output schema to include in the model packet."""
    _assert_known_variable(variable)
    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _normalize_allowed_variables(variables: Iterable[str]) -> list[str]:
    if isinstance(variables, str):
        variables = [variables]
    try:
        result = list(variables)
    except TypeError as error:
        raise _SafeProposalTransportError(
            "allowed_variables must be an iterable of active GLD variable names"
        ) from None
    if not result:
        raise _SafeProposalTransportError("At least one active GLD variable is required")
    seen: set[str] = set()
    for variable in result:
        _assert_known_variable(variable)
        if variable in seen:
            raise _SafeProposalTransportError(
                "Allowed GLD variables must not be duplicated"
            )
        seen.add(variable)
    return result


def _check_trusted_context(
    *,
    expected_variable: str,
    available_columns: Any,
    proposal_schema: Mapping[str, Any] | None,
    expected_input_revision: Mapping[str, Any] | None,
    expected_shared_payload_sha256: str | None,
    expected_survey_id: str | None,
    expected_row_unit: str | None,
    questionnaire_documents: Mapping[str, int] | None,
    expected_dependency_revisions: Mapping[str, str] | None,
    max_proposal_bytes: int,
    max_json_depth: int,
) -> None:
    _assert_known_variable(expected_variable)
    if max_proposal_bytes < 1:
        raise ValueError("max_proposal_bytes must be positive")
    if max_json_depth < 1:
        raise ValueError("max_json_depth must be positive")
    if expected_input_revision is None:
        raise _SafeProposalTransportError(
            "A trusted approved assembly revision is required to accept a proposal"
        )
    if (not isinstance(expected_shared_payload_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}",
                                expected_shared_payload_sha256)):
        raise _SafeProposalTransportError(
            "A trusted shared-payload revision is required to accept a proposal"
        )
    if not isinstance(proposal_schema, Mapping):
        raise _SafeProposalTransportError(
            "The exact task output schema is required to accept a proposal"
        )
    try:
        from jsonschema import Draft7Validator
        Draft7Validator.check_schema(dict(proposal_schema))
    except Exception:
        raise _SafeProposalTransportError(
            "The exact task output schema is invalid"
        ) from None
    if available_columns is None:
        raise _SafeProposalTransportError(
            "The trusted approved assembly column inventory is required to accept a proposal"
        )
    if expected_survey_id is not None and (
        not isinstance(expected_survey_id, str) or not expected_survey_id
    ):
        raise _SafeProposalTransportError(
            "The trusted survey id must be a nonempty string"
        )
    if expected_row_unit is not None and expected_row_unit not in {
        "person", "person_period", "household", "survey",
    }:
        raise _SafeProposalTransportError("The trusted row unit is invalid")
    if questionnaire_documents is not None:
        if not isinstance(questionnaire_documents, Mapping):
            raise _SafeProposalTransportError(
                "The trusted questionnaire manifest must be a mapping"
            )
        for document_id, pages in questionnaire_documents.items():
            if not isinstance(document_id, str) or not document_id \
                    or isinstance(pages, bool) or not isinstance(pages, int) \
                    or pages < 1:
                raise _SafeProposalTransportError(
                    "The trusted questionnaire manifest is invalid"
                )
    if expected_dependency_revisions is not None:
        if not isinstance(expected_dependency_revisions, Mapping):
            raise _SafeProposalTransportError(
                "The trusted dependency revisions must be a mapping"
            )
        for variable, revision in expected_dependency_revisions.items():
            if not isinstance(variable, str) or not variable \
                    or not isinstance(revision, str) \
                    or not re.fullmatch(r"[0-9a-f]{64}", revision):
                raise _SafeProposalTransportError(
                    "The trusted dependency revisions are invalid"
                )


def _load_bound_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    expected_input_revision: Mapping[str, Any],
    expected_shared_payload_sha256: str,
    expected_survey_id: str | None,
    expected_row_unit: str | None,
    expected_dependency_revisions: Mapping[str, str] | None,
    max_proposal_bytes: int,
    max_json_depth: int,
) -> dict[str, Any]:
    envelope = _load_object(arguments, "tool arguments", max_proposal_bytes)
    _check_json_shape(envelope, max_depth=max_json_depth)
    expected_keys = {"variable", "proposal"}
    if set(envelope) != expected_keys:
        missing = sorted(expected_keys - set(envelope))
        extra = sorted(set(envelope) - expected_keys)
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if extra:
            details.append("unexpected extra field(s)")
        raise _SafeProposalTransportError(
            "Invalid proposal envelope: " + "; ".join(details)
        )
    if envelope["variable"] != expected_variable:
        raise _SafeProposalTransportError(
            f"Proposal was submitted for a different variable; expected {expected_variable!r}."
        )
    proposal_value = envelope["proposal"]
    if not isinstance(proposal_value, Mapping):
        raise _SafeProposalTransportError("proposal must be a JSON object")
    _check_encoded_size(proposal_value, "Proposal", max_proposal_bytes)
    proposal = deepcopy(dict(proposal_value))
    _assert_bound_proposal(
        proposal,
        expected_variable=expected_variable,
        expected_input_revision=expected_input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        expected_survey_id=expected_survey_id,
        expected_row_unit=expected_row_unit,
        expected_dependency_revisions=expected_dependency_revisions,
    )
    return proposal


def _assert_bound_proposal(
    proposal: Mapping[str, Any],
    *,
    expected_variable: str,
    expected_input_revision: Mapping[str, Any],
    expected_shared_payload_sha256: str,
    expected_survey_id: str | None,
    expected_row_unit: str | None,
    expected_dependency_revisions: Mapping[str, str] | None,
) -> None:
    if proposal.get("variable") != expected_variable:
        raise _SafeProposalTransportError(
            "The proposal body does not match the variable assigned to this task"
        )
    if proposal.get("input_revision") != dict(expected_input_revision):
        raise _SafeProposalTransportError(
            "The proposal was built from a different assembly or manifest revision"
        )
    if proposal.get("shared_payload_sha256") != expected_shared_payload_sha256:
        raise _SafeProposalTransportError(
            "The proposal was built from a different shared payload revision"
        )
    if expected_survey_id is not None \
            and proposal.get("survey_id") != expected_survey_id:
        raise _SafeProposalTransportError(
            "The proposal was built for a different survey"
        )
    scope = proposal.get("scope")
    if expected_row_unit is not None and (
        not isinstance(scope, Mapping)
        or scope.get("row_unit") != expected_row_unit
    ):
        raise _SafeProposalTransportError(
            "The proposal was built for a different assembled row unit"
        )
    if expected_dependency_revisions is not None:
        dependencies = proposal.get("dependencies")
        revisions = proposal.get("dependency_revisions")
        if isinstance(dependencies, list) \
                and all(isinstance(name, str) for name in dependencies) \
                and isinstance(revisions, Mapping):
            if any(name not in expected_dependency_revisions
                   for name in dependencies):
                raise _SafeProposalTransportError(
                    "The proposal names a dependency without an approved result"
                )
            expected = {
                name: expected_dependency_revisions[name]
                for name in dependencies
            }
            if dict(revisions) != expected:
                raise _SafeProposalTransportError(
                    "The proposal dependency revisions do not match the approved results"
                )


def _check_encoded_size(value: Any, label: str, max_bytes: int) -> None:
    try:
        encoded = json.dumps(
            value, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as error:
        if isinstance(error, ValueError) and "Out of range float" in str(error):
            raise _SafeProposalTransportError(
                "Non-finite JSON numbers are not allowed"
            )
        raise _SafeProposalTransportError(
            f"{label} contains invalid JSON values ({_safe_error_code(error)})"
        )
    if len(encoded) > max_bytes:
        raise _SafeProposalTransportError(
            f"{label} exceeds the configured transport limit"
        )


MAX_REPORTED_LOCATIONS = 40


def _schema_errors(
    proposal: Mapping[str, Any], proposal_schema: Mapping[str, Any]
) -> list[Any]:
    """Every schema error of one proposal, in path order."""
    from jsonschema import Draft7Validator

    try:
        validator = Draft7Validator(dict(proposal_schema))
        errors = list(validator.iter_errors(proposal))
    except Exception:
        # A broken schema is reported by the authoritative check below.
        return []
    return sorted(errors, key=lambda error: [
        str(part) for part in error.absolute_path
    ])


def _validate_candidate(
    proposal: Mapping[str, Any], *, available_columns: Any,
    proposal_schema: Mapping[str, Any],
    questionnaire_documents: Mapping[str, int] | None,
    available_category_values: Mapping[str, Any] | None = None,
    require_questionnaire_evidence: bool = False,
) -> dict[str, Any]:
    # CHANGED (2026-09-29, lstatus MVP): one answer reports every schema
    # error with its location, so that one repair can fix them all.
    schema_errors = _schema_errors(proposal, proposal_schema)
    if len(schema_errors) > 1:
        variable = proposal.get("variable")
        locations: list[str] = []
        repair_locations: list[str] = []
        for error in schema_errors:
            for location in _safe_proposal_locations(error, variable):
                if location not in locations:
                    locations.append(location)
            for location in _private_repair_locations(error, variable):
                if location not in repair_locations:
                    repair_locations.append(location)
        locations = locations[:MAX_REPORTED_LOCATIONS]
        repair_locations = repair_locations[:MAX_REPORTED_LOCATIONS]
        raise _CandidateValidationError(
            f"The submitted proposal failed its local schema check in "
            f"{len(schema_errors)} places (ValidationError at proposal:"
            + ",".join(locations) + ")",
            locations=locations,
            repair_locations=repair_locations,
            error_count=len(schema_errors),
        )
    try:
        result = schema_catalog.validate_proposal(
            proposal, available_columns=available_columns,
            available_category_values=available_category_values,
            output_schema=proposal_schema,
        )
    except Exception as error:
        # jsonschema error strings embed the rejected instance, which can expose
        # questionnaire or respondent-derived content. Keep only a bounded
        # exception code and paths made from trusted schema property names and
        # array indexes.
        code = _safe_error_code(error)
        locations = _safe_proposal_locations(error, proposal.get("variable"))
        shown = (" at proposal:" + ",".join(locations)) if locations else ""
        raise _CandidateValidationError(
            "The submitted proposal failed its authoritative local schema or "
            f"reference checks ({code}{shown})",
            locations=locations,
            repair_locations=_private_repair_locations(
                error, proposal.get("variable")
            ),
        )

    if require_questionnaire_evidence \
            and proposal.get("status") in {"proposed", "partial"}:
        if not proposal.get("questions"):
            pointer = "/questions"
            raise _CandidateValidationError(
                "The variable task requires verified questionnaire evidence "
                f"before a proposal can be accepted (QuestionnaireEvidenceError at proposal:{pointer})",
                locations=(pointer,),
            )
        if not proposal.get("bindings"):
            pointer = "/bindings"
            raise _CandidateValidationError(
                "The variable task requires a source binding for its verified "
                f"questionnaire evidence (QuestionnaireBindingError at proposal:{pointer})",
                locations=(pointer,),
            )
        # CHANGED (2026-09-29, data logic): a question that is missing from
        # the data never blocks the proposal. Only a data condition (a route
        # when, the scope or another executed condition) needs a matched
        # binding. The message names the questions and the locations of
        # their conditions, so that the repair can bind the question or use
        # a proxy or a provided variable for that step.
        unbound = result.get("question_inputs_without_confirmed_bindings")
        if unbound:
            locations = ["/bindings"]
            for location in _safe_pointer_list(
                    result.get("unbound_question_locations") or (),
                    proposal.get("variable")):
                if location not in locations:
                    locations.append(location)
            locations = locations[:MAX_REPORTED_LOCATIONS]
            raise _CandidateValidationError(
                "A data condition uses questions without a matched binding: "
                + _shown_question_ids(unbound)
                + ". Bind the question, or use a proxy or a provided variable "
                "for that step and name it in substitutes "
                f"(QuestionnaireBindingError at proposal:{','.join(locations)})",
                locations=locations,
            )
    if questionnaire_documents is not None:
        for index, question in enumerate(proposal.get("questions") or []):
            document_id = question.get("document_id")
            if document_id not in questionnaire_documents:
                pointer = f"/questions/{index}/document_id"
                raise _CandidateValidationError(
                    "The submitted proposal names a questionnaire outside "
                    f"the trusted manifest (QuestionnaireReferenceError at proposal:{pointer})",
                    locations=(pointer,),
                )
            page = question.get("page")
            if not isinstance(page, int) or isinstance(page, bool) \
                    or page < 1 or page > questionnaire_documents[document_id]:
                pointer = f"/questions/{index}/page"
                raise _CandidateValidationError(
                    "The submitted proposal names a questionnaire page outside "
                    f"the trusted manifest (QuestionnairePageError at proposal:{pointer})",
                    locations=(pointer,),
                )
        for index, evidence in enumerate(proposal.get("evidence") or []):
            if evidence.get("kind") != "questionnaire":
                continue
            reference = evidence.get("reference")
            document_id = _questionnaire_document_from_reference(
                reference, questionnaire_documents
            )
            if document_id is None:
                pointer = f"/evidence/{index}/reference"
                raise _CandidateValidationError(
                    "The submitted proposal cites questionnaire evidence outside "
                    f"the trusted manifest (QuestionnaireReferenceError at proposal:{pointer})",
                    locations=(pointer,),
                )
            page = evidence.get("page")
            if not isinstance(page, int) or isinstance(page, bool) \
                    or page < 1 or page > questionnaire_documents[document_id]:
                pointer = f"/evidence/{index}/page"
                raise _CandidateValidationError(
                    "The submitted proposal cites a questionnaire evidence page "
                    "outside the trusted manifest "
                    f"(QuestionnairePageError at proposal:{pointer})",
                    locations=(pointer,),
                )
        result = dict(result)
        # This proves document and page provenance.  It deliberately does not
        # claim that arbitrary wording copied by the model was text-matched
        # against the PDF, since translated and layout-split text may differ.
        result["questionnaire_locations_checked"] = True
    return result


def _questionnaire_document_from_reference(
    reference: Any,
    questionnaire_documents: Mapping[str, int],
) -> str | None:
    """Resolve ``document`` or ``document:question`` against the manifest."""
    if not isinstance(reference, str) or not reference:
        return None
    if reference in questionnaire_documents:
        return reference
    matches = [
        document_id
        for document_id in questionnaire_documents
        if reference.startswith(document_id + ":")
        and len(reference) > len(document_id) + 1
    ]
    return matches[0] if len(matches) == 1 else None


def _load_repair_envelope(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    expected_revision: int,
    max_proposal_bytes: int,
    max_json_depth: int,
    max_patch_operations: int,
    max_patch_bytes: int,
) -> dict[str, Any]:
    envelope = _load_object(arguments, "repair arguments", max_proposal_bytes)
    _check_json_shape(envelope, max_depth=max_json_depth)
    expected_keys = {"variable", "base_revision", "patch"}
    if set(envelope) != expected_keys:
        missing = sorted(expected_keys - set(envelope))
        extra = sorted(set(envelope) - expected_keys)
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if extra:
            details.append("unexpected extra field(s)")
        raise _SafeProposalTransportError(
            "Invalid repair envelope: " + "; ".join(details)
        )
    if envelope["variable"] != expected_variable:
        raise _SafeProposalTransportError(
            f"Repair was submitted for a different variable; expected {expected_variable!r}."
        )
    revision = envelope["base_revision"]
    if isinstance(revision, bool) or not isinstance(revision, int):
        raise _SafeProposalTransportError("base_revision must be an integer")
    if revision != expected_revision:
        raise _SafeProposalTransportError(
            "Repair was based on a stale in-memory proposal revision"
        )
    patch = envelope["patch"]
    if not isinstance(patch, list) or not patch:
        raise _SafeProposalTransportError("patch must be a non-empty JSON array")
    if len(patch) > max_patch_operations:
        raise _SafeProposalTransportError(
            "Patch exceeds the configured operation limit"
        )
    _check_encoded_size(patch, "Patch", max_patch_bytes)
    normalized_paths: list[tuple[str, ...]] = []
    for index, operation in enumerate(patch, start=1):
        if not isinstance(operation, Mapping):
            raise _SafeProposalTransportError(
                f"Patch operation {index} must be a JSON object"
            )
        op = operation.get("op")
        expected_operation_keys = {"op", "path"}
        if op in {"add", "replace"}:
            expected_operation_keys.add("value")
        if set(operation) != expected_operation_keys:
            raise _SafeProposalTransportError(
                f"Patch operation {index} has invalid fields"
            )
        if op not in {"add", "replace", "remove"}:
            raise _SafeProposalTransportError(
                f"Patch operation {index} uses an unsupported operation"
            )
        tokens = _parse_pointer(operation.get("path"), operation_index=index)
        _assert_mutable_path(tokens, operation_index=index)
        for previous in normalized_paths:
            common = min(len(previous), len(tokens))
            if previous[:common] == tokens[:common]:
                raise _SafeProposalTransportError(
                    "Patch contains duplicate or overlapping paths"
                )
        normalized_paths.append(tokens)
    return envelope


def _parse_pointer(path: Any, *, operation_index: int) -> tuple[str, ...]:
    if not isinstance(path, str) or not path.startswith("/") or path == "/":
        raise _SafeProposalTransportError(
            f"Patch operation {operation_index} has an invalid JSON Pointer"
        )
    raw_tokens = path[1:].split("/")
    tokens: list[str] = []
    for raw in raw_tokens:
        if re.search(r"~(?:[^01]|$)", raw):
            raise _SafeProposalTransportError(
                f"Patch operation {operation_index} has an invalid JSON Pointer escape"
            )
        token = raw.replace("~1", "/").replace("~0", "~")
        if not token or token in {"__proto__", "prototype", "constructor"}:
            raise _SafeProposalTransportError(
                f"Patch operation {operation_index} has an unsafe JSON Pointer"
            )
        tokens.append(token)
    return tuple(tokens)


def _assert_mutable_path(tokens: tuple[str, ...], *, operation_index: int) -> None:
    # Task identity and the trusted input revision must be replaced by a fresh
    # full submission, never edited through a repair call.
    if tokens[0] in {"variable", "survey_id", "input_revision",
                     "shared_payload_sha256",
                     "schema_version"}:
        raise _SafeProposalTransportError(
            f"Patch operation {operation_index} targets an immutable proposal field"
        )


def _apply_patch(
    draft: Mapping[str, Any], patch: list[Mapping[str, Any]]
) -> dict[str, Any]:
    candidate = deepcopy(dict(draft))
    for index, operation in enumerate(patch, start=1):
        tokens = _parse_pointer(operation["path"], operation_index=index)
        parent: Any = candidate
        for token in tokens[:-1]:
            parent = _descend_pointer(parent, token, operation_index=index)
        final = tokens[-1]
        op = operation["op"]
        if isinstance(parent, dict):
            if op == "add":
                parent[final] = deepcopy(operation["value"])
            elif op == "replace":
                if final not in parent:
                    raise _SafeProposalTransportError(
                        f"Patch operation {index} cannot replace a missing location"
                    )
                parent[final] = deepcopy(operation["value"])
            else:
                if final not in parent:
                    raise _SafeProposalTransportError(
                        f"Patch operation {index} cannot remove a missing location"
                    )
                del parent[final]
        elif isinstance(parent, list):
            if op == "add" and final == "-":
                parent.append(deepcopy(operation["value"]))
                continue
            position = _array_index(final, operation_index=index)
            if op == "add":
                if position > len(parent):
                    raise _SafeProposalTransportError(
                        f"Patch operation {index} has an out-of-range array location"
                    )
                parent.insert(position, deepcopy(operation["value"]))
            else:
                if position >= len(parent):
                    raise _SafeProposalTransportError(
                        f"Patch operation {index} has an out-of-range array location"
                    )
                if op == "replace":
                    parent[position] = deepcopy(operation["value"])
                else:
                    del parent[position]
        else:
            raise _SafeProposalTransportError(
                f"Patch operation {index} cannot descend through a scalar value"
            )
    return candidate


def _descend_pointer(parent: Any, token: str, *, operation_index: int) -> Any:
    if isinstance(parent, dict):
        if token not in parent:
            raise _SafeProposalTransportError(
                f"Patch operation {operation_index} has a missing parent location"
            )
        return parent[token]
    if isinstance(parent, list):
        position = _array_index(token, operation_index=operation_index)
        if position >= len(parent):
            raise _SafeProposalTransportError(
                f"Patch operation {operation_index} has an out-of-range array location"
            )
        return parent[position]
    raise _SafeProposalTransportError(
        f"Patch operation {operation_index} cannot descend through a scalar value"
    )


def _array_index(token: str, *, operation_index: int) -> int:
    if not re.fullmatch(r"0|[1-9][0-9]*", token):
        raise _SafeProposalTransportError(
            f"Patch operation {operation_index} has an invalid array index"
        )
    return int(token)


def _assert_known_variable(variable: str) -> None:
    active = set(schema_catalog.catalog_scopes()["active"])
    path = schema_catalog.ROOT / "output schema" / f"output_{variable}.json"
    if (not isinstance(variable, str) or not variable or variable not in active
            or not path.is_file()):
        raise _SafeProposalTransportError(f"Unknown active GLD variable: {variable!r}")


def _load_object(
    value: str | Mapping[str, Any], label: str, max_bytes: int
) -> dict[str, Any]:
    if isinstance(value, Mapping):
        result = dict(value)
        try:
            encoded = json.dumps(
                result, allow_nan=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as error:
            if isinstance(error, ValueError) and "Out of range float" in str(error):
                raise _SafeProposalTransportError(
                    "Non-finite JSON numbers are not allowed"
                )
            raise _SafeProposalTransportError(
                f"{label} contains values that cannot be represented in JSON "
                f"({_safe_error_code(error)})"
            )
        if len(encoded) > max_bytes:
            raise _SafeProposalTransportError(f"{label} exceeds the configured transport limit")
    elif isinstance(value, str):
        if len(value.encode("utf-8")) > max_bytes:
            raise _SafeProposalTransportError(f"{label} exceeds the configured transport limit")
        try:
            result = json.loads(
                value,
                object_pairs_hook=_unique_object,
                parse_constant=lambda token: _reject_constant(token),
            )
        except _SafeProposalTransportError:
            raise
        except (TypeError, ValueError, RecursionError) as error:
            raise _SafeProposalTransportError(
                f"{label} is not valid JSON ({_safe_error_code(error)})"
            )
    else:
        raise _SafeProposalTransportError(f"{label} must be an object or JSON text")
    if not isinstance(result, dict):
        raise _SafeProposalTransportError(f"{label} must decode to a JSON object")
    return result


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _SafeProposalTransportError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(token: str) -> None:
    raise _SafeProposalTransportError(f"Non-finite JSON number is not allowed: {token}")


def _safe_error_code(error: BaseException) -> str:
    """Return a bounded identifier without serializing exception arguments."""
    code = type(error).__name__
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", code):
        return "ValidationFailure"
    return code


def _schema_property_names(variable: Any) -> set[str]:
    """Collect field names from the trusted local output schema."""
    if not isinstance(variable, str):
        return set()
    try:
        schema = load_output_schema(variable)
    except Exception:
        return set()
    names: set[str] = set()
    stack = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            properties = node.get("properties")
            if isinstance(properties, Mapping):
                names.update(key for key in properties if isinstance(key, str))
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return names


def _pointer(parts: Iterable[Any], trusted_names: set[str]) -> str:
    """Build a JSON Pointer without copying model-authored property names."""
    safe: list[str] = []
    for part in parts:
        if isinstance(part, int) and not isinstance(part, bool) and part >= 0:
            safe.append(str(part))
        elif isinstance(part, str) and part in trusted_names:
            safe.append(part.replace("~", "~0").replace("/", "~1"))
        else:
            break
    return "/" + "/".join(safe) if safe else "/"


_SHOWN_QUESTION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}\Z")
MAX_SHOWN_QUESTION_IDS = 12


def _shown_question_ids(question_ids: Iterable[Any]) -> str:
    """Name model-written question ids only when they have a safe short form.

    An id with a space or another character outside the pattern is counted,
    not shown. At most MAX_SHOWN_QUESTION_IDS ids are shown.
    """
    items = list(question_ids)
    shown = [item for item in items if isinstance(item, str)
             and _SHOWN_QUESTION_ID.fullmatch(item)][:MAX_SHOWN_QUESTION_IDS]
    rest = len(items) - len(shown)
    text = ", ".join(shown)
    if rest:
        text += (" and " if text else "") + f"{rest} more"
    return text


def _safe_pointer_list(pointers: Iterable[Any], variable: Any) -> list[str]:
    """Rebuild each pointer from trusted schema names and array indexes."""
    trusted_names = _schema_property_names(variable)
    result: list[str] = []
    if not trusted_names:
        return result
    for location in pointers:
        if not isinstance(location, str) or not location.startswith("/"):
            continue
        tokens: list[Any] = []
        for raw in location[1:].split("/"):
            token = raw.replace("~1", "/").replace("~0", "~")
            tokens.append(int(token) if token.isdigit() else token)
        pointer = _pointer(tokens, trusted_names)
        if pointer != "/" and pointer not in result:
            result.append(pointer)
        if len(result) >= 12:
            break
    return result


def _semantic_location(error: BaseException) -> tuple[str, ...]:
    """Map known local semantic checks to machine-owned repair locations."""
    message = str(error)
    mappings = (
        ("Unknown bound question", "/bindings"),
        ("Unknown binding source", "/bindings"),
        ("Invalid response-code binding", "/bindings"),
        ("Unknown questionnaire response code", "/questions"),
        ("Question input lacks evidence or binding", "/bindings"),
        ("Unknown evidence reference", "/evidence"),
        ("Unknown source", "/sources"),
        ("Source is absent from the approved assembly", "/sources"),
        ("Unknown GLD dependency", "/dependencies"),
        ("Undeclared GLD dependency", "/dependencies"),
        ("Proposal dependencies must be exactly", "/dependencies"),
        ("Dependency revisions must match", "/dependency_revisions"),
        ("Alias is outside provided-source list", "/preserve_and_compare"),
        ("Duplicate preserved name", "/preserve_and_compare"),
        ("Provided source alias collides", "/preserve_and_compare"),
        ("Questionnaire condition", "/construction/routes"),
        ("Substitution", "/construction/routes"),
        ("A provided substitution", "/construction/routes"),
        ("Code alignment", "/preserve_and_compare"),
    )
    return tuple(pointer for prefix, pointer in mappings
                 if message.startswith(prefix))[:1]


def _safe_proposal_locations(error: BaseException, variable: Any) -> tuple[str, ...]:
    """Return bounded instance pointers suitable for one JSON Patch repair."""
    # CHANGED (2026-09-29, data logic): a reference error of the catalog
    # carries its exact locations. Another semantic error, which is not a
    # jsonschema error, uses the table of _semantic_location.
    explicit = getattr(error, "locations", None)
    if isinstance(explicit, (tuple, list)):
        found = _safe_pointer_list(explicit, variable)
        if found:
            return tuple(found)
    trusted_names = _schema_property_names(variable)
    if not trusted_names:
        return _semantic_location(error)
    if not hasattr(error, "absolute_path"):
        return _semantic_location(error) or ("/",)
    candidates = list(getattr(error, "context", None) or []) or [error]
    locations: list[str] = []
    for candidate in candidates:
        parts = list(getattr(candidate, "absolute_path", None) or [])
        if getattr(candidate, "validator", None) == "required":
            required = getattr(candidate, "validator_value", None)
            instance = getattr(candidate, "instance", None)
            if isinstance(required, list) and isinstance(instance, Mapping):
                missing = [name for name in required
                           if name in trusted_names and name not in instance]
                for name in missing:
                    pointer = _pointer([*parts, name], trusted_names)
                    if pointer not in locations:
                        locations.append(pointer)
                if missing:
                    continue
        pointer = _pointer(parts, trusted_names)
        if pointer not in locations:
            locations.append(pointer)
        if len(locations) >= 12:
            break
    return tuple(locations) if locations else _semantic_location(error)


def _raw_pointer(parts: Iterable[Any]) -> str:
    """Build an internal pointer; unlike public locations it may name extras."""
    encoded: list[str] = []
    for part in parts:
        if isinstance(part, int) and not isinstance(part, bool) and part >= 0:
            encoded.append(str(part))
        elif isinstance(part, str) and part:
            encoded.append(part.replace("~", "~0").replace("/", "~1"))
        else:
            return "/"
    return "/" + "/".join(encoded) if encoded else "/"


def _private_repair_locations(
    error: BaseException, variable: Any,
) -> tuple[str, ...]:
    """Keep exact repair targets privately while exposing only safe names."""
    locations = [
        location for location in _safe_proposal_locations(error, variable)
        if location != "/"
    ]
    candidates = list(getattr(error, "context", None) or []) or [error]
    for candidate in candidates:
        if getattr(candidate, "validator", None) != "additionalProperties":
            continue
        instance = getattr(candidate, "instance", None)
        schema = getattr(candidate, "schema", None)
        properties = schema.get("properties") if isinstance(schema, Mapping) else None
        if not isinstance(instance, Mapping) or not isinstance(properties, Mapping):
            continue
        parent = list(getattr(candidate, "absolute_path", None) or [])
        for extra in instance:
            if isinstance(extra, str) and extra not in properties:
                pointer = _raw_pointer([*parent, extra])
                if pointer != "/" and pointer not in locations:
                    locations.append(pointer)
                if len(locations) >= 12:
                    return tuple(locations)
    return tuple(locations)


def _check_json_shape(value: Any, *, max_depth: int) -> None:
    """Reject hostile nesting and non-JSON values without recursive descent."""
    stack = [(value, 1)]
    nodes = 0
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if depth > max_depth:
            raise _SafeProposalTransportError("Proposal JSON exceeds the nesting limit")
        if nodes > 1_000_000:
            raise _SafeProposalTransportError("Proposal JSON contains too many values")
        if isinstance(node, Mapping):
            for key, child in node.items():
                if not isinstance(key, str):
                    raise _SafeProposalTransportError("Proposal JSON object keys must be strings")
                stack.append((child, depth + 1))
        elif isinstance(node, list):
            stack.extend((child, depth + 1) for child in node)
        elif node is None or isinstance(node, (str, bool, int)):
            continue
        elif isinstance(node, float):
            if not math.isfinite(node):
                raise _SafeProposalTransportError("Non-finite JSON numbers are not allowed")
        else:
            raise _SafeProposalTransportError(
                "Proposal contains a value that cannot be represented in JSON"
            )
