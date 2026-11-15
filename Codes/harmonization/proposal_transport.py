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
import uuid
from copy import deepcopy
from typing import Any, Callable, Iterable, Mapping

try:
    from . import override_rules, schema_catalog, source_labels
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import override_rules
    import schema_catalog
    import source_labels

TOOL_NAME = "submit_variable_proposal"
REPAIR_TOOL_NAME = "repair_variable_proposal"
DEFAULT_MAX_PROPOSAL_BYTES = 2_000_000
DEFAULT_MAX_JSON_DEPTH = 100
DEFAULT_MAX_PATCH_OPERATIONS = 128
DEFAULT_MAX_PATCH_BYTES = 65_536
DRAFT_DEPENDENCY_REVISION = "DRAFT"
# CHANGED (2026-10-17, the label checks flag): the start of the flag of a
# card revision that the person asked for. The plain flag text of the
# column follows it (source_labels.flag_texts). It replaces
# SOURCE_LABEL_OVERRIDE_NOTE, which ended with a colon and the codes.
SOURCE_LABEL_PERSON_NOTE = (
    "Applied at your request. Source labels could not be verified automatically. "
)
# The needed_evidence of every limitation that the recode label rule writes.
# It marks the generated flag, so a later revision replaces it.
SOURCE_LABEL_OVERRIDE_EVIDENCE = source_labels.FLAG_EVIDENCE
# CHANGED (2026-10-27, check audit): the needed_evidence of every limitation
# that the fill flags write (_record_fill_flags): the route flags and the
# flag of a proposal that cites no question. It marks the generated flag, so
# a later revision replaces it. Owner, 2026-10-17: "checks flag, never
# block".
FILL_FLAG_EVIDENCE = schema_catalog.FILL_FLAG_EVIDENCE
# The flag of a proposal that cites no question of the questionnaire. It was
# the refusal QuestionnaireEvidenceError.
NO_QUESTION_FLAG = ("The proposal cites no question, although the survey has "
                    "a questionnaire.")
# Added (2026-11-12, patch of the card proposal): the base_revision that
# names the proposal of the card in a card talk. The drafts of a session
# count from 1, so 0 never names a draft. Owner, 2026-11-12: "Ok so lets
# add the patch thing".
CARD_REVISION = 0
# The refusal of a patch whose base_revision names neither the proposal of
# the card nor the draft that waits for a repair. Nothing changes.
STALE_PATCH = ("The patch names {named}, which is not current. "
               "Revision 0 is the proposal of the card{held}. Send a patch "
               "of a current revision, or a whole proposal. Nothing changed.")


class ProposalTransportError(ValueError):
    """A proposal could not cross the model-to-runtime trust boundary."""


class StalePatch(ProposalTransportError):
    """A patch named a revision that is not current, so nothing changed.

    Added (2026-11-12, patch of the card proposal). Only a session with a
    proposal of the card (set_base) raises it."""


class _StalePatch(ProposalTransportError):
    """The private form of StalePatch inside the disposable frame."""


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
                 error_count: int = 1) -> None:
        super().__init__(message)
        self.locations = tuple(locations)
        self.error_count = max(int(error_count), 1)


class OverrideDeclined(ProposalTransportError):
    """The person kept the rules of the override question.

    Added (2026-11-04, the override question). ``rules`` holds the plain
    texts of the rules, which code writes from the rule table. The draft
    stays in the session, so the agent can repair it or send another one.
    reply() is the answer of the submit to the agent."""

    def __init__(self, rules: Iterable[str]) -> None:
        self.rules = tuple(str(text) for text in rules)
        super().__init__(override_rules.DECLINED_DETAIL)

    def reply(self) -> dict[str, Any]:
        return override_rules.declined_reply(self.rules)


class _OverrideDeclined(_SafeProposalTransportError):
    """The private form of OverrideDeclined inside the disposable frame."""

    def __init__(self, rules: Iterable[str]) -> None:
        self.rules = tuple(str(text) for text in rules)
        super().__init__(override_rules.DECLINED_DETAIL)


def tool_schema(variable: str) -> dict[str, Any]:
    """Return a gateway-neutral tool definition for one expected variable."""
    return section_tool_schema([variable])


def section_tool_schema(allowed_variables: Iterable[str], *,
                        thesaurus: bool = False,
                        reference: bool = False) -> dict[str, Any]:
    """Return one stable submit tool for a section's allowed variables.

    The enum helps the model, but it is not the security boundary.  Every
    submission still passes an explicit ``expected_variable`` to the local
    decoder or :class:`ProposalDraftSession`.

    CHANGED (2026-10-08, category thesaurus): with ``thesaurus`` the tool
    has the optional property ``thesaurus_changes``: one reason for each
    stored code of a thesaurus match that the proposal maps to another code.
    The fill offers it only when its evidence has thesaurus matches, so the
    tool of every other fill keeps its bytes. ``required`` does not change.
    The fill session takes the argument out before the envelope check
    (thesaurus.take_changes), so the proposal and its output schema do not
    change.

    CHANGED (2026-11-12, reference payload): with ``reference`` the tool has
    the optional property ``reference_match``: what the agent says about the
    match between the reference year and its proposal. The fill offers it
    only when its evidence holds the reference payload, so the tool of every
    other fill keeps its bytes. The fill session takes the argument out
    before the envelope check (reference_payload.take_match).
    """
    variables = _normalize_allowed_variables(allowed_variables)
    tool = _section_tool(variables)
    if thesaurus:
        tool["input_schema"]["properties"][THESAURUS_CHANGES] = deepcopy(
            _THESAURUS_CHANGES_SCHEMA)
    if reference:
        tool["input_schema"]["properties"][REFERENCE_MATCH] = deepcopy(
            _REFERENCE_MATCH_SCHEMA)
    return tool


# Added (2026-11-12, reference payload): the optional submit argument of a
# fill with a reference payload (section_tool_schema). Code adds the facts of
# the two profiles and the extent (reference_payload.match_record).
REFERENCE_MATCH = "reference_match"
_REFERENCE_MATCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": (
        "Give it for a variable that has an entry in "
        "evidence.reference_harmonization. It says how the proposal matches "
        "the harmonization of the reference year."
    ),
    "required": ["inputs", "result", "note"],
    "properties": {
        "inputs": {
            "type": "array",
            "description": "One item for each input of the reference block.",
            "items": {
                "type": "object",
                "required": ["reference", "target", "match", "label"],
                "properties": {
                    "reference": {"type": "string"},
                    "target": {"type": ["string", "null"]},
                    "match": {"enum": ["same", "same_with_differences",
                                       "semantic", "none"]},
                    "label": {"enum": ["same", "semantic", "different"]},
                },
            },
        },
        "version_check": {
            "type": "object",
            "required": ["result", "evidence"],
            "properties": {
                "result": {"enum": ["same", "changed", "not_sure"]},
                "evidence": {"type": "string"},
            },
        },
        "result": {"enum": ["kept", "kept_with_changes", "not_used"]},
        "note": {"type": "string"},
    },
}


# CHANGED (2026-10-08, category thesaurus): the optional submit argument of a
# fill with thesaurus matches (section_tool_schema).
THESAURUS_CHANGES = "thesaurus_changes"
_THESAURUS_CHANGES_SCHEMA: dict[str, Any] = {
    "type": "array",
    "maxItems": 50,
    "description": (
        "Optional. One item for each stored code of a match in "
        "evidence.thesaurus that the proposal maps to another code."
    ),
    "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["column", "stored_code", "reason"],
        "properties": {
            "column": {"type": "string"},
            "stored_code": {"type": "string"},
            "reason": {"type": "string", "minLength": 1, "maxLength": 300},
        },
    },
}


def _section_tool(variables: list[str]) -> dict[str, Any]:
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
    allowed_batch_variables: Iterable[str] | None = None,
    deferred_dependencies: Iterable[str] | None = None,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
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
            allowed_batch_variables=allowed_batch_variables,
            deferred_dependencies=deferred_dependencies,
            batch_proposals=batch_proposals,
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
    del allowed_batch_variables, deferred_dependencies, batch_proposals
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
    allowed_batch_variables: Iterable[str] | None,
    deferred_dependencies: Iterable[str] | None,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None,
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
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
        batch_proposals=batch_proposals,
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
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
        max_proposal_bytes=max_proposal_bytes,
        max_json_depth=max_json_depth,
    )
    validation = _validate_candidate(
        proposal,
        available_columns=available_columns,
        proposal_schema=proposal_schema,
        expected_dependency_revisions=expected_dependency_revisions,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
        batch_proposals=batch_proposals,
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
        proposal_schema: Mapping[str, Any],
        expected_input_revision: Mapping[str, Any],
        expected_shared_payload_sha256: str,
        expected_survey_id: str | None = None,
        expected_row_unit: str | None = None,
        questionnaire_documents: Mapping[str, int] | None = None,
        require_questionnaire_evidence: bool = False,
        expected_dependency_revisions: Mapping[str, str] | None = None,
        allowed_batch_variables: Iterable[str] | None = None,
        deferred_dependencies: Iterable[str] | None = None,
        batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
        max_proposal_bytes: int = DEFAULT_MAX_PROPOSAL_BYTES,
        max_json_depth: int = DEFAULT_MAX_JSON_DEPTH,
        max_patch_operations: int = DEFAULT_MAX_PATCH_OPERATIONS,
        max_patch_bytes: int = DEFAULT_MAX_PATCH_BYTES,
        semantic_check: Callable[[Mapping[str, Any]], list] | None = None,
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
            allowed_batch_variables=allowed_batch_variables,
            deferred_dependencies=deferred_dependencies,
            batch_proposals=batch_proposals,
            max_proposal_bytes=max_proposal_bytes,
            max_json_depth=max_json_depth,
        )
        if max_patch_operations < 1:
            raise ValueError("max_patch_operations must be positive")
        if max_patch_bytes < 1:
            raise ValueError("max_patch_bytes must be positive")
        if not isinstance(require_questionnaire_evidence, bool):
            raise ValueError("require_questionnaire_evidence must be boolean")
        self._expected_variable = expected_variable
        self._available_columns = deepcopy(available_columns)
        self._expected_input_revision = deepcopy(dict(expected_input_revision))
        self._expected_shared_payload_sha256 = expected_shared_payload_sha256
        self._proposal_schema = deepcopy(dict(proposal_schema))
        self._expected_survey_id = expected_survey_id
        self._expected_row_unit = expected_row_unit
        self._require_questionnaire_evidence = require_questionnaire_evidence
        self._expected_dependency_revisions = (
            None if expected_dependency_revisions is None
            else deepcopy(dict(expected_dependency_revisions))
        )
        allowed_order = tuple(allowed_batch_variables or ())
        _batch_names(allowed_order, "allowed_batch_variables")
        self._allowed_batch_variables = allowed_order
        self._deferred_dependencies = _batch_names(
            deferred_dependencies, "deferred_dependencies")
        if not self._deferred_dependencies <= set(self._allowed_batch_variables):
            raise ValueError(
                "deferred_dependencies must be included in allowed_batch_variables"
            )
        # Deliberately retain the caller-owned mapping. The section session
        # adds each proposal only after its acceptance receipt is durable, so
        # every later slot validates against the accepted graph as it exists.
        self._batch_proposals = batch_proposals
        self._max_proposal_bytes = max_proposal_bytes
        self._max_json_depth = max_json_depth
        self._max_patch_operations = max_patch_operations
        self._max_patch_bytes = max_patch_bytes
        self._draft: dict[str, Any] | None = None
        self._validation: dict[str, Any] | None = None
        self._revision = 0
        # Added (2026-11-12, patch of the card proposal): the proposal of
        # the card in a card talk (set_base), or None. A patch with
        # base_revision CARD_REVISION applies to a copy of it. It never
        # changes, so a refused patch leaves it as it was.
        self._base: dict[str, Any] | None = None
        # CHANGED (2026-10-01, B4b item 14): the recode label rule of the
        # session (source_labels.problems), or None. It runs after the other
        # checks, as a repairable refusal.
        self._semantic_check = semantic_check
        # CHANGED (2026-10-02, direct instruction): True when the person's
        # message is the basis of the proposal (the [s] card conversation).
        # The message then counts as the evidence of the questionnaire
        # rule (B3 F4): a proposal with no question is not refused for
        # that. The binding rule of a cited question does not change.
        # CHANGED (2026-10-27, check audit): with no person, a proposal that
        # cites no question gets a flag (NO_QUESTION_FLAG), and with the
        # person it gets none.
        self.person_basis = False
        # CHANGED (2026-10-04, routes build, additions C and D): the route
        # rules of a fill slot (route_chain.route_problems), or None. The
        # fill session sets it for a variable that may use routes. It runs
        # after the schema, reference and dependency checks.
        # CHANGED (2026-10-27, check audit): it gives flags that become
        # limitations (_record_fill_flags). It was a repairable refusal.
        self.route_rule: Callable[[Mapping[str, Any], bool], list] | None = None
        # CHANGED (2026-10-05, the subnatid1 rule "code - name"): the code
        # rule of a slot (code_name.apply), or None. The fill sets it for
        # subnatid1. It runs after every other check: it gives the proposal
        # with the targets that code writes, or a repairable refusal. Owner,
        # 2026-10-05: "ok add it in the next things to do".
        self.code_rule: Callable[[Mapping[str, Any]], tuple[Any, Any]] | None = None
        # Added (2026-11-04, the override question): the state of the
        # override question. The card talk sets these after a typed message
        # of the person (card_conversation.CardConversation._update_slots).
        # A fill, the second look and the resolve turn keep the defaults, so
        # they run no dry run and ask no question.
        # - ``override_ask(request)`` asks the person and gives "yes", "no"
        #   or "none". None: no question and no dry run.
        # - ``override_held``: the override entries of the receipt of the
        #   card (override_rules.receipt_overrides).
        # - ``override_declined``: the (rule id, strategy) pairs that the
        #   person kept in the current message.
        # - ``runtime_strategies``, ``column_types``, ``column_formats``:
        #   the runtime list of the card and the kind and the display format
        #   of each assembled column, for the dry run.
        # - ``override_granted`` and ``override_kept``: the receipt entries
        #   of the last draft (a yes, and the entries that code added back).
        #   ``override_record`` is the answer record of a yes, which the card
        #   talk writes. The slot saves them at acceptance.
        self.override_ask: Callable[[Mapping[str, Any]], str] | None = None
        self.override_held: tuple[Mapping[str, Any], ...] = ()
        self.override_declined: set[tuple[str, str]] = set()
        self.runtime_strategies: tuple[str, ...] | None = None
        self.column_types: Mapping[str, str] | None = None
        self.column_formats: Mapping[str, str] | None = None
        self.override_granted: list[dict[str, Any]] = []
        self.override_kept: list[dict[str, Any]] = []
        self.override_record: dict[str, Any] | None = None
        # Added (2026-11-14, the check at submit): ``construction_check``
        # gets the valid draft and gives the reason of a construction fault
        # that the card check finds, or None. The Fill session and the card
        # talk set it (_construction_fault). None: no check.
        self.construction_check: Callable[[Mapping[str, Any]], str | None] | None = None
        # Added (2026-11-15, the column types): what code changed in the
        # types of the draft (_match_column_types). The slot saves it in
        # the acceptance receipt, and the card shows it in NOTES.
        self.column_type_changes: list[dict[str, Any]] = []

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

    @property
    def has_base(self) -> bool:
        return self._base is not None

    def set_base(self, proposal: Any) -> None:
        """Keep a copy of the proposal of the card as the base of a patch
        (Added 2026-11-12, patch of the card proposal). A value that is not
        a proposal of this variable gives no base."""
        self._base = (deepcopy(dict(proposal)) if isinstance(proposal, Mapping)
                      and proposal.get("variable") == self._expected_variable
                      else None)

    def submit(
        self, arguments: str | Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Replace the current draft with a full, correctly bound submission."""
        safe_message: str | None = None
        safe_locations: tuple[str, ...] = ()
        error_count = 1
        needs_repair = False
        declined: tuple[str, ...] | None = None
        try:
            return _submit_draft(self, arguments)
        # Added (2026-11-04, the override question): the person kept the
        # rules of the question. The texts come from the rule table.
        except _OverrideDeclined as error:
            declined = error.rules
        except _CandidateValidationError as error:
            safe_message = str(error)
            safe_locations = error.locations
            error_count = error.error_count
            needs_repair = True
        except _SafeProposalTransportError as error:
            safe_message = str(error)
        except Exception as error:
            safe_message = (
                "The proposal transport failed safely "
                f"({_safe_error_code(error)})"
            )

        del arguments
        if declined is not None:
            raise OverrideDeclined(declined)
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
        declined: tuple[str, ...] | None = None
        stale: str | None = None
        try:
            return _repair_draft(self, arguments)
        # Added (2026-11-04, the override question), as in submit().
        except _OverrideDeclined as error:
            declined = error.rules
        # Added (2026-11-12, patch of the card proposal).
        except _StalePatch as error:
            stale = str(error)
        except _CandidateValidationError as error:
            safe_message = str(error)
            safe_locations = error.locations
            error_count = error.error_count
            needs_repair = True
        except _SafeProposalTransportError as error:
            safe_message = str(error)
        except Exception as error:
            safe_message = (
                "The proposal repair failed safely "
                f"({_safe_error_code(error)})"
            )

        del arguments
        if declined is not None:
            raise OverrideDeclined(declined)
        if stale is not None:
            raise StalePatch(stale)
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
    candidate = _load_submission(
        arguments,
        expected_variable=session._expected_variable,
        max_proposal_bytes=session._max_proposal_bytes,
        max_json_depth=session._max_json_depth,
    )
    # CHANGED (2026-09-29, check cleanup): code fills the task identity from
    # the trusted payload, so the model no longer copies it.
    _fill_task_identity(candidate, session)
    # CHANGED (2026-10-27, the card agent): the structure of the marks of
    # the person. The draft is kept, so the agent can repair a refused mark.
    refusal = _person_evidence(candidate, session)
    # CHANGED (2026-10-27, the card agent marks): the alias of the assembled
    # column with the GLD name, for a construction that the person directed.
    if refusal is None:
        _directed_alias(candidate, session)
    # Added (2026-11-04, the override question): only code writes an
    # override limitation (_own_overrides).
    _own_overrides(session, candidate)
    candidate = _match_column_types(session, candidate, keep=False)
    # A candidate for this task may be retained even when its schema is
    # invalid. It never leaves the session until fully valid.
    session._set_draft(candidate)
    if refusal is not None:
        raise refusal
    # Added (2026-11-04, the override question): the dry run of a card talk
    # with a person. A yes adds the override limitations to the draft.
    if _override_dry_run(session, candidate):
        session._draft = deepcopy(dict(candidate))
    validation = _validate_candidate(
        candidate,
        available_columns=session._available_columns,
        proposal_schema=session._proposal_schema,
        require_questionnaire_evidence=session._require_questionnaire_evidence,
        expected_dependency_revisions=session._expected_dependency_revisions,
        allowed_batch_variables=session._allowed_batch_variables,
        deferred_dependencies=session._deferred_dependencies,
        batch_proposals=session._batch_proposals,
        semantic_check=session._semantic_check,
        person_basis=bool(getattr(session, "person_basis", False)),
        route_rule=getattr(session, "route_rule", None),
    )
    validation = _apply_code_rule(session, validation)
    _record_label_override(session, validation)
    _record_fill_flags(session, validation)
    _construction_fault(session)
    session._validation = validation
    return session.accepted()


def _match_column_types(session: ProposalDraftSession,
                        candidate: dict[str, Any], *, keep: bool) -> dict[str, Any]:
    """The candidate with the types of its columns
    (schema_catalog.match_column_types), with the column types of the
    session. ``column_type_changes`` of the session lists what code changed
    in the draft. A repair (``keep``) adds to the list of the draft that it
    changes. A full submission starts a new list.

    Added (2026-11-15, the column types). This is the place where a
    submitted, repaired or patched proposal becomes the draft. So the
    stored proposal holds the types, and every reader sees the same
    proposal. A candidate that needs no change stays the same object."""
    fixed, changes = schema_catalog.match_column_types(
        candidate, dict(getattr(session, "column_types", None) or {}))
    held = list(getattr(session, "column_type_changes", None) or []) if keep else []
    for change in changes:
        same = next((item for item in held if item.get("column") == change["column"]
                     and item.get("kind") == change.get("kind")), None)
        if same is None:
            held.append(dict(change))
        elif "codes" in change:
            same["codes"] = max(same["codes"], change["codes"])
    session.column_type_changes = held
    return fixed


def _construction_fault(session: ProposalDraftSession) -> None:
    """The check at submit: a construction fault that the card check finds
    in a valid draft refuses the draft in the same turn, with its reason.
    The draft stays, so the agent can repair it. With no check, or with no
    fault, nothing changes.

    Added (2026-11-14, the check at submit). Before, the Fill session
    accepted a formula on a text column, and the card check refused it
    later with no reason for the agent."""
    check = getattr(session, "construction_check", None)
    if check is None or session._draft is None:
        return
    reason = check(deepcopy(session._draft))
    if reason:
        raise _CandidateValidationError(reason, locations=("/construction",))


def _repair_draft(
    session: ProposalDraftSession,
    arguments: str | Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Process a repair in a disposable frame containing private values."""
    # A repair may change any part of the draft. The complete draft is
    # validated again after each patch.
    # CHANGED (2026-09-29, check cleanup): the section session refuses a
    # repair without an invalid draft (section.repair_budget).
    envelope = _load_repair_envelope(
        arguments,
        expected_variable=session._expected_variable,
        max_proposal_bytes=session._max_proposal_bytes,
        max_json_depth=session._max_json_depth,
        max_patch_operations=session._max_patch_operations,
        max_patch_bytes=session._max_patch_bytes,
    )
    # CHANGED (2026-11-12, patch of the card proposal): in a card talk the
    # patch can also change the proposal of the card. Then it goes through
    # every step below, as a whole proposal does.
    candidate = _apply_patch(_patch_source(session, envelope["base_revision"]),
                             envelope["patch"])
    # A patch may touch an identity field. The fill puts the trusted value
    # back.
    _fill_task_identity(candidate, session)
    # CHANGED (2026-10-27, the card agent): a patch may add or change a mark
    # of the person, so its structure is checked again.
    refusal = _person_evidence(candidate, session)
    if refusal is None:
        _directed_alias(candidate, session)
    # Added (2026-11-04, the override question), as in _submit_draft.
    _own_overrides(session, candidate)
    candidate = _match_column_types(session, candidate, keep=True)
    _check_encoded_size(candidate, "Proposal", session._max_proposal_bytes)
    session._set_draft(candidate)
    if refusal is not None:
        raise refusal
    if _override_dry_run(session, candidate):
        session._draft = deepcopy(dict(candidate))
    validation = _validate_candidate(
        candidate,
        available_columns=session._available_columns,
        proposal_schema=session._proposal_schema,
        require_questionnaire_evidence=session._require_questionnaire_evidence,
        expected_dependency_revisions=session._expected_dependency_revisions,
        allowed_batch_variables=session._allowed_batch_variables,
        deferred_dependencies=session._deferred_dependencies,
        batch_proposals=session._batch_proposals,
        semantic_check=session._semantic_check,
        person_basis=bool(getattr(session, "person_basis", False)),
        route_rule=getattr(session, "route_rule", None),
    )
    validation = _apply_code_rule(session, validation)
    _record_label_override(session, validation)
    _record_fill_flags(session, validation)
    _construction_fault(session)
    session._validation = validation
    return session.accepted()


def _patch_source(session: ProposalDraftSession, named: Any) -> Mapping[str, Any]:
    """The proposal that a patch changes.

    Added (2026-11-12, patch of the card proposal). With no proposal of the
    card, it is the draft that waits, and base_revision is not read, as
    before. With one, CARD_REVISION names the proposal of the card, and the
    revision of the draft that waits names that draft. Another revision is
    stale: _StalePatch, before any change."""
    base = getattr(session, "_base", None)
    if base is None:
        return session._draft
    number = named if isinstance(named, int) and not isinstance(named, bool) else None
    if number == CARD_REVISION:
        return base
    waiting = session._draft is not None and session._validation is None
    if waiting and number == session._revision:
        return session._draft
    held = (f", and revision {session._revision} is the draft that waits for a repair"
            if waiting else "")
    shown = (f"revision {number}" if number is not None
             else "a revision that is not a number")
    raise _StalePatch(STALE_PATCH.format(named=shown, held=held))


def _record_label_override(session: ProposalDraftSession,
                           validation: Mapping[str, Any]) -> None:
    """Keep the warning with the proposal even if its receipt is recovered.

    CHANGED (2026-10-17, the label checks flag): the fill and the [s]
    revision both get the flag. Owner, 2026-10-17: "Please stop having so
    strict checks. Remove the checks. Checking the page and the code, and
    letting that block the proposal." Each column gets one limitation with
    its plain flag text (source_labels.flag_texts), which lists every code.
    A revision that the person asked for starts with
    SOURCE_LABEL_PERSON_NOTE. The generated limitation is found by its
    needed_evidence (SOURCE_LABEL_OVERRIDE_EVIDENCE), so the text of a
    proposal saved before this change is replaced too."""
    if session._semantic_check is None \
            or session._draft.get("status") not in {"proposed", "partial"}:
        return
    override = validation.get("source_label_override")
    candidate = deepcopy(session._draft)
    # A new revision may supply the missing evidence. Replace only this
    # generated warning after the label check runs, preserving other notes.
    candidate["limitations"] = [
        item for item in candidate["limitations"]
        if item["needed_evidence"] != SOURCE_LABEL_OVERRIDE_EVIDENCE
    ]
    if override:
        # CHANGED (2026-10-27, the card agent marks): the codes of a mapping
        # row that the person directed get no flag (source_labels.problems
        # skips them). In a proposal with such a mark, every other code is a
        # choice of the agent, so its flag has no SOURCE_LABEL_PERSON_NOTE
        # and keeps "The agent mapped". A talk proposal with no mark keeps
        # the note, as before.
        start = (SOURCE_LABEL_PERSON_NOTE
                 if override.get("basis") == "person_instruction"
                 and not schema_catalog.person_parts(candidate) else "")
        for column, text in override["flags"].items():
            candidate["limitations"].append({
                "affected_refs": [column],
                "issue": start + text,
                "needed_evidence": SOURCE_LABEL_OVERRIDE_EVIDENCE,
            })
    if candidate == session._draft:
        return
    # CHANGED (2026-10-27, check audit): a revision can make the generated
    # label flag go away. When the proposal is then partial with no other
    # limitation, code sets the status to proposed and accepts it. Before,
    # the transport refused it and asked the agent to set the status, which
    # spent a repair. Owner, 2026-10-26: "Stop being so anal."
    if candidate.get("status") == "partial" and not candidate["limitations"]:
        candidate["status"] = "proposed"
    # The fixed warning uses the existing proposal shape and checker. It
    # survives restarts and rebuilt-input carry, and makes the card yellow.
    schema_catalog.validate_proposal(
        candidate,
        available_columns=session._available_columns,
        output_schema=_schema_allowing_draft_revisions(
            session._proposal_schema,
            allow_draft=bool(session._deferred_dependencies),
        ),
    )
    _check_encoded_size(candidate, "Proposal", session._max_proposal_bytes)
    session._draft = candidate


def _record_fill_flags(session: ProposalDraftSession,
                       validation: Mapping[str, Any]) -> None:
    """Write each fill flag of the validation as one limitation of the
    draft, so the card shows it in NOTES and the checker gives review.

    Added (2026-10-27, check audit). The fill flags are the route flags
    (route_chain.route_problems) and the flag of a proposal that cites no
    question (NO_QUESTION_FLAG). They were refusals of the fill. Owner,
    2026-10-17: "checks flag, never block". A limitation that the flags
    wrote before is found by its needed_evidence (FILL_FLAG_EVIDENCE), so a
    new revision replaces it, and a flag that no longer holds goes. The other
    limitations stay. A partial proposal that loses its only limitation this
    way gets the status proposed, as for the label flag."""
    if session._draft.get("status") not in {"proposed", "partial"}:
        return
    flags = list(dict.fromkeys(
        text for text in validation.get("fill_flags") or []
        if isinstance(text, str) and text.strip()))
    candidate = deepcopy(session._draft)
    candidate["limitations"] = [
        item for item in candidate.get("limitations") or []
        if not (isinstance(item, Mapping)
                and item.get("needed_evidence") == FILL_FLAG_EVIDENCE)
    ] + [{"affected_refs": [], "issue": text, "needed_evidence": FILL_FLAG_EVIDENCE}
         for text in flags]
    if candidate == session._draft:
        return
    if candidate.get("status") == "partial" and not candidate["limitations"]:
        candidate["status"] = "proposed"
    schema_catalog.validate_proposal(
        candidate,
        available_columns=session._available_columns,
        output_schema=_schema_allowing_draft_revisions(
            session._proposal_schema,
            allow_draft=bool(session._deferred_dependencies),
        ),
    )
    _check_encoded_size(candidate, "Proposal", session._max_proposal_bytes)
    session._draft = candidate


def _apply_code_rule(session: ProposalDraftSession,
                     validation: dict[str, Any]) -> dict[str, Any]:
    """Run the code rule of the session on its valid draft.

    Added (2026-10-05, the subnatid1 rule "code - name"). Owner, 2026-10-05:
    "ok add it in the next things to do". A refusal is repairable, and the
    draft stays as the agent sent it. A proposal with the targets that code
    writes becomes the draft, and every check runs on it again."""
    rule = getattr(session, "code_rule", None)
    if rule is None:
        return validation
    written, refusal = rule(session._draft)
    if refusal is not None:
        message, locations = refusal
        raise _CandidateValidationError(message, locations=tuple(locations))
    if written is None:
        return validation
    session._set_draft(written)
    return _validate_candidate(
        session._draft,
        available_columns=session._available_columns,
        proposal_schema=session._proposal_schema,
        require_questionnaire_evidence=session._require_questionnaire_evidence,
        expected_dependency_revisions=session._expected_dependency_revisions,
        allowed_batch_variables=session._allowed_batch_variables,
        deferred_dependencies=session._deferred_dependencies,
        batch_proposals=session._batch_proposals,
        semantic_check=session._semantic_check,
        person_basis=bool(getattr(session, "person_basis", False)),
        route_rule=getattr(session, "route_rule", None),
    )


def _fill_task_identity(proposal: dict[str, Any],
                        session: ProposalDraftSession) -> None:
    """Set the task identity of a draft from the trusted session values."""
    proposal["variable"] = session._expected_variable
    proposal["input_revision"] = deepcopy(session._expected_input_revision)
    proposal["shared_payload_sha256"] = session._expected_shared_payload_sha256
    if session._expected_survey_id is not None:
        proposal["survey_id"] = session._expected_survey_id
    scope = proposal.get("scope")
    if session._expected_row_unit is not None and isinstance(scope, dict):
        scope["row_unit"] = session._expected_row_unit
    # CHANGED (2026-10-01, B4b simulation fix F1): an approved output that
    # only the operation reads leaves dependencies before the pins are set.
    _drop_operation_inputs(proposal)
    # CHANGED (2026-10-27, check audit): code writes the list of
    # dependencies from the proposal (_derive_dependencies), so the agent
    # spends no repair on it. A used GLD output with no approved result
    # keeps the handling of before: the pins below stop, and the dependency
    # check refuses it.
    _derive_dependencies(proposal)
    # CHANGED (2026-09-30, B1 run loop): the pins of the declared
    # dependencies come from the trusted approvals of the payload, so the
    # model does not copy them. Spec R5: "The transport fills
    # dependency_revisions from the trusted approvals, so the model does not
    # copy the pins." A name without an approval keeps the model's pins, and
    # the dependency check then refuses the proposal.
    expected = session._expected_dependency_revisions or {}
    deferred = getattr(session, "_deferred_dependencies", frozenset())
    allowed = getattr(session, "_allowed_batch_variables", frozenset())
    # CHANGED (2026-10-27, check audit): a submission with no
    # dependency_revisions gets an empty map, which the pins below fill. A
    # name with no approval then gets the reference refusal of a missing
    # revision and the repairable dependency error, and no schema error.
    # Code invents no pin.
    if "dependency_revisions" not in proposal:
        proposal["dependency_revisions"] = {}
    dependencies = proposal.get("dependencies")
    if isinstance(dependencies, list) and all(isinstance(name, str)
                                              for name in dependencies):
        pins: dict[str, str] = {}
        for name in dependencies:
            if name in expected:
                pins[name] = expected[name]
            elif name in deferred and name in allowed:
                pins[name] = DRAFT_DEPENDENCY_REVISION
            else:
                # Leave the model's mapping in place. The dependency check
                # below gives the ordinary repairable unapproved-reference
                # error without manufacturing an identity for this name.
                break
        else:
            proposal["dependency_revisions"] = pins


# CHANGED (2026-10-27, the card agent): the refusals of a mark of the person
# (_person_evidence). Each one is repairable.
PERSON_NO_PERSON = ("Only a message of the person can be cited as "
                    "person_instruction.")
PERSON_BAD_REFERENCE = ('The reference of a person_instruction item is '
                        '"message n", with n from 1 to {count}.')
PERSON_NO_TEXT = "A person_instruction item has page null and quote null."
_MESSAGE_REFERENCE = re.compile(r"message\s+([0-9]{1,6})", re.IGNORECASE)
# CHANGED (2026-10-27, the card agent marks): the type refusal of a target
# that the person directed (_validate_candidate). It is the only check that
# stops such a part.
DIRECTED_TYPE_RULE = ("A value that the person set has the wrong type for "
                      "{variable}, so the do-file cannot store it. {variable} "
                      "takes {kinds}. Ask the person how to write the value, "
                      "and do not choose it yourself.")
_KIND_WORDS = {"number": "a number", "string": "a text", "boolean": "true or false",
               "null": "a blank"}


def _kind_words(families: Iterable[str] | None) -> str:
    """"a number", "a text" or "a number or a text" (Added 2026-10-27, the
    card agent marks)."""
    words = [_KIND_WORDS.get(name, name) for name in sorted(families or ())]
    return " or ".join(words) if words else "a value of its contract"


def _person_evidence(proposal: dict[str, Any],
                     session: ProposalDraftSession) -> "_CandidateValidationError | None":
    """Check the structure of each evidence item of kind person_instruction,
    and write its reference in the form of code. The refusal, or None.

    Added (2026-10-27, the card agent). Owner, 2026-10-26: "I'm responsible
    for harmonization, not you." The agent marks a part that the person
    directed with such an item. Code reads no word of a message. It checks
    three things:

    - A session with no person (``person_basis`` False, or no
      ``person_messages``) refuses every such item. A fill, the second look
      and the resolve turn before the first typed message have no person.
      So no fill can mark its own parts.
    - The reference is "message n", with n from 1 to the count of
      ``person_messages``, or the text that code wrote for that n.
    - The page and the quote are null, so the proposal holds no text that
      the person typed.

    ``session.person_messages`` holds one reference text for each message,
    in order, for example "card talk of 2026-10-27, message 2" or "note of
    2026-10-27". Code writes that text in place of "message n". The do-file
    note reads it."""
    evidence = proposal.get("evidence")
    if not isinstance(evidence, list):
        return None
    texts = [str(text) for text in getattr(session, "person_messages", ()) or ()]
    person = bool(getattr(session, "person_basis", False)) and bool(texts)
    problems: list[tuple[str, str]] = []
    for index, item in enumerate(evidence):
        if not isinstance(item, dict) \
                or item.get("kind") != schema_catalog.PERSON_INSTRUCTION:
            continue
        if not person:
            problems.append((PERSON_NO_PERSON, f"/evidence/{index}/kind"))
            continue
        if item.get("page") is not None or item.get("quote") is not None:
            problems.append((PERSON_NO_TEXT, f"/evidence/{index}"))
            continue
        reference = item.get("reference")
        number = None
        if isinstance(reference, str):
            found = _MESSAGE_REFERENCE.fullmatch(reference.strip())
            if found is not None:
                number = int(found.group(1))
            elif reference in texts:
                number = texts.index(reference) + 1
        if number is None or not 1 <= number <= len(texts):
            problems.append((PERSON_BAD_REFERENCE.format(count=len(texts)),
                             f"/evidence/{index}/reference"))
            continue
        item["reference"] = texts[number - 1]
    if not problems:
        return None
    rules = list(dict.fromkeys(rule for rule, _pointer in problems))
    pointers = list(dict.fromkeys(pointer for _rule, pointer in problems))
    # CHANGED (2026-11-14, card text has no limit): the message names every
    # pointer. The card history and the fill_failed card show it, and it
    # kept only the first 40. The locations field keeps its bound.
    return _CandidateValidationError(
        " ".join(rules) + " (PersonInstructionError at proposal:"
        + ",".join(pointers) + ")",
        locations=tuple(pointers[:MAX_REPORTED_LOCATIONS]),
        error_count=len(problems))


def _directed_alias(proposal: dict[str, Any], session: ProposalDraftSession) -> None:
    """Keep the assembled column with the GLD name under the alias
    <name>_src, for a construction that the person directed.

    Added (2026-10-27, the card agent marks). The executor and the do-file
    refuse a construction that replaces an assembled column of its own name
    with no alias (the input preservation guard). The guard stays. When the
    person directs the whole construction, code adds the alias, as
    code_built.keep_assembled does for a card of code. The schema check
    lets such an alias stay outside the provided sources. A proposal that
    names the column already, a retained column, and a column whose alias
    name exists, keep their proposal, so the guard decides as before."""
    variable = proposal.get("variable")
    try:
        columns = set(session._available_columns or ())
    except TypeError:
        return
    construction = proposal.get("construction")
    compare = proposal.get("preserve_and_compare")
    if not isinstance(variable, str) or variable not in columns \
            or not isinstance(construction, dict) \
            or construction.get("strategy") == "verified_gld_variable_retained" \
            or not isinstance(compare, dict) \
            or not isinstance(compare.get("preserved_names"), list) \
            or not schema_catalog.directed(schema_catalog.person_parts(proposal),
                                           "/construction"):
        return
    preserved = compare["preserved_names"]
    if any(isinstance(item, Mapping) and item.get("source_id") == variable
           for item in preserved):
        return
    alias = f"{variable}_src"
    sources = proposal.get("sources")
    if not isinstance(sources, list):
        return
    taken = columns | {item.get("id") for item in sources if isinstance(item, Mapping)} \
        | {item.get("name") for item in preserved if isinstance(item, Mapping)}
    if alias in taken:
        return
    # The column becomes a raw_answer source, so the alias names a source.
    if not any(isinstance(item, Mapping) and item.get("id") == variable
               for item in sources):
        sources.append({"id": variable, "kind": "raw_answer", "missing_codes": []})
    preserved.append({"source_id": variable, "name": alias})


def _talk_person(session: ProposalDraftSession) -> bool:
    """True in a card talk with a person: the talk set the override
    question, and a typed message is the basis of the draft. Added
    (2026-11-04, the override question)."""
    return (callable(getattr(session, "override_ask", None))
            and bool(getattr(session, "person_basis", False))
            and bool(getattr(session, "person_messages", ())))


def _own_overrides(session: ProposalDraftSession, candidate: dict[str, Any]) -> None:
    """Only code writes an override limitation.

    Added (2026-11-04, the override question). Code removes each override
    limitation of a model draft, in every session. In a card talk with a
    person, code adds back each override of the receipt of the card that
    still applies to the same strategy and the same person-directed value
    (override_rules.own_overrides). The entries that it added back go into
    the receipt of the next acceptance. A fill, the second look and the
    resolve turn never take over an override with no question. An entry
    covers only its own rule, so a new rule of the same value gets the
    question (_override_dry_run)."""
    session.override_granted = []
    session.override_record = None
    session.override_kept = override_rules.own_overrides(
        candidate, getattr(session, "override_held", ()) or (),
        schema=session._proposal_schema, person=_talk_person(session))


def _dry_run_refusal(texts: list[str], pointers: list[str], check: str
                     ) -> _CandidateValidationError:
    """One repairable refusal of the dry run with its plain texts. The
    pointers hold trusted schema names and array indexes only.

    CHANGED (2026-11-14, card text has no limit): the message names every
    pointer. It kept only the first 40. The locations field keeps its
    bound."""
    shown = list(dict.fromkeys(pointers)) or ["/construction"]
    return _CandidateValidationError(
        " ".join(dict.fromkeys(texts)) + f" ({check} at proposal:" + ",".join(shown) + ")",
        locations=tuple(shown[:MAX_REPORTED_LOCATIONS]), error_count=max(len(texts), 1))


def _override_dry_run(session: ProposalDraftSession, candidate: dict[str, Any]) -> bool:
    """The dry run of a draft in a card talk with a person. True after a
    yes, when code added the override limitations to ``candidate``.

    Added (2026-11-04, the override question). Owner, 2026-11-03: "we should
    be able to note first during the proposal stage that, oh, that is not
    possible because of this check". Each step runs only in a card talk
    with a person, so a fill, the second look and the resolve turn keep the
    handling of before (the cannot_run card after acceptance):

    1. A form that the program cannot run refuses the draft before the
       question, with its plain text: a literal that Stata cannot write, a
       copy of a column of another kind, and a strategy or an operation that
       the card does not run (override_rules.run_gate).
    2. A strategy rule of the contract (override_rules.strategy_rule_faults)
       is the only rule that a yes can set aside. When the draft with the
       override still fails a check, that refusal comes first, so the agent
       repairs the form. When the person did not direct the whole
       construction, the refusal names the rule and the mark. When the
       person kept one of the rules in this message, the refusal says so,
       and no second question comes.
    3. Else code asks one question for all the rules of the change. On yes
       it adds one override limitation for each rule. On no it raises
       _OverrideDeclined, and the draft stays for a repair.

    CHANGED (2026-11-14, flag and do not block). Owner, 2026-11-13: "it
    should not block me, just flag that it is an issue". Step 3 asks no
    question now. A draft whose whole construction the person directed
    takes the path of a yes: code adds the override limitations, so the
    card flags the change and the do-file gets a note. The answer to the
    agent names each rule in plain words (override_rules.directed_answer).
    The refusal of step 2 for a part that the person did not direct stays.

    An override that code added back from the receipt covers only its own
    rule. The question names only the rules that no override of the draft
    covers (override_rules.uncovered_faults), so a new rule of the same
    value gets a question, and a covered rule gets none."""
    if not _talk_person(session):
        return False
    variable = session._expected_variable
    trusted = _schema_property_names(variable)
    texts: list[str] = []
    pointers: list[str] = []
    literals = override_rules.literal_faults(candidate)
    if literals:
        texts.append(override_rules.LITERAL_RULE.format(variable=variable))
        pointers += [_pointer(path, trusted) for path in literals]
    kind = override_rules.copy_kind_fault(candidate, session._proposal_schema,
                                          getattr(session, "column_types", None))
    if kind is not None:
        texts.append(override_rules.kind_text(kind, variable))
        pointers.append(kind["pointer"])
    gate = override_rules.run_gate(
        candidate, runtime_strategies=getattr(session, "runtime_strategies", None),
        column_formats=getattr(session, "column_formats", None))
    if gate is not None:
        texts.append(override_rules.gate_text(gate, variable))
        pointers.append(gate["pointer"])
    if texts:
        raise _dry_run_refusal(texts, pointers, override_rules.FORM_CHECK)
    # An override that code added back covers its own rule only. The rules
    # that no override covers need a yes of the person.
    faults = override_rules.uncovered_faults(session._proposal_schema, candidate)
    if not faults:
        return False
    rules = [override_rules.fault_text(fault, variable) for fault in faults]
    notes = [override_rules.fault_note(fault, variable) for fault in faults]
    where = [pointer for fault in faults for pointer in fault["pointers"]]
    widened = deepcopy(candidate)
    widened["limitations"] = [*(widened.get("limitations") or []),
                              *(override_rules.override_limitation(note) for note in notes)]
    # The draft with the override must pass every check. Else its refusal
    # is a form fault that the agent repairs first.
    _validate_candidate(
        widened,
        available_columns=session._available_columns,
        proposal_schema=session._proposal_schema,
        require_questionnaire_evidence=session._require_questionnaire_evidence,
        expected_dependency_revisions=session._expected_dependency_revisions,
        allowed_batch_variables=session._allowed_batch_variables,
        deferred_dependencies=session._deferred_dependencies,
        batch_proposals=session._batch_proposals,
        semantic_check=session._semantic_check,
        person_basis=bool(getattr(session, "person_basis", False)),
        route_rule=getattr(session, "route_rule", None),
    )
    if not override_rules.whole_mark(candidate):
        raise _dry_run_refusal([*rules, override_rules.MARK_LINE], where,
                               override_rules.RULE_CHECK)
    # CHANGED (2026-11-14, flag and do not block): the person directed the
    # whole construction, so code applies it with no question. The entries
    # of override_granted carry the answer to the agent.
    # CHANGED (2026-11-14, early fixes): the hook override_directed of the
    # card talk writes the override record with the answer "directed", so
    # the receipt keeps the entries. A session with no hook keeps no record.
    candidate["limitations"] = [
        *(candidate.get("limitations") or []),
        *(override_rules.override_limitation(note) for note in notes)]
    answers = [override_rules.directed_answer(fault, variable) for fault in faults]
    request_id = str(uuid.uuid4())
    session.override_granted = override_rules.receipt_entries(
        faults, answers, proposal=candidate, request_id=request_id)
    directed = getattr(session, "override_directed", None)
    if callable(directed):
        directed({"request_id": request_id,
                  "faults": [dict(fault) for fault in faults], "notes": notes})
    return True


def _drop_operation_inputs(proposal: dict[str, Any]) -> None:
    """Remove from dependencies an approved output that only the operation
    reads.

    Added (2026-10-01, B4b simulation fix F1). band_midpoint reads the
    approved empstat as an approved column (schema_catalog.OPERATION_INPUTS,
    decision B4b-D7). A proposal may list empstat in dependencies or leave
    it out, and code removes it when no condition, expression or
    derived_source names it. So both forms give the same saved proposal,
    the same execution and the same pins, and a skipped empstat gives
    "waits for empstat" (decision D3) with no repair. A name that a
    condition uses stays, because the condition reads the declared
    column. Its revision goes too."""
    reads = schema_catalog.operation_reads(proposal)
    dependencies = proposal.get("dependencies")
    if not reads or not isinstance(dependencies, list):
        return
    named = schema_catalog.named_gld_outputs(proposal)
    dropped = {name for name in reads if name in dependencies and name not in named}
    if not dropped:
        return
    proposal["dependencies"] = [name for name in dependencies
                                if not (isinstance(name, str) and name in dropped)]
    revisions = proposal.get("dependency_revisions")
    if isinstance(revisions, dict):
        for name in dropped:
            revisions.pop(name, None)


def _derive_dependencies(proposal: dict[str, Any]) -> None:
    """Write ``dependencies`` from the GLD outputs that the proposal uses.

    Added (2026-10-27, check audit). The list holds each GLD output that a
    condition, an expression or a derived_source names
    (schema_catalog.named_gld_outputs): first the declared names that the
    proposal uses, in their order, then each used GLD variable of the
    catalog that the list left out, in name order. A declared name that
    nothing uses goes, with its
    revision. Before, validate_proposal refused both faults, and the agent
    spent a repair on the list. An approved output that only the operation
    reads is not named (_drop_operation_inputs). A proposal with no list of
    names keeps its fields, and the schema check refuses it.

    CHANGED (2026-10-27, check audit): a proposal with no ``dependencies``
    field gets the list from code, as one with an empty list does. The
    output schema makes the field optional now, because the fill prompt
    says that the runtime fills it. Before, a submission that left it out
    was refused. A proposal with no ``dependency_revisions`` field gets an
    empty map before the pins (_fill_task_identity)."""
    if "dependencies" not in proposal:
        proposal["dependencies"] = []
    dependencies = proposal.get("dependencies")
    if not isinstance(dependencies, list) \
            or not all(isinstance(name, str) for name in dependencies):
        return
    used = schema_catalog.named_gld_outputs(proposal)
    # Code adds only a name of the GLD catalog. A derived_source id that is
    # no GLD variable is a source of the wrong kind, and the reference check
    # then names its kind and the repair.
    known = set().union(*(set(values) for values in
                          schema_catalog.catalog_scopes().values()))
    derived = [name for name in dict.fromkeys(dependencies) if name in used]
    derived += sorted(name for name in used if name not in derived and name in known)
    if derived == dependencies:
        return
    proposal["dependencies"] = derived
    revisions = proposal.get("dependency_revisions")
    if isinstance(revisions, dict):
        for name in [name for name in revisions if name not in derived]:
            revisions.pop(name, None)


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


def _batch_names(values: Iterable[str] | None, label: str) -> frozenset[str]:
    """Return a checked set of trusted active-variable names."""
    if values is None:
        return frozenset()
    if isinstance(values, (str, bytes)):
        raise ValueError(f"{label} must be a collection of active variables")
    try:
        names = tuple(values)
    except TypeError:
        raise ValueError(
            f"{label} must be a collection of active variables") from None
    active = set(schema_catalog.catalog_scopes()["active"])
    if not all(isinstance(name, str) and name in active for name in names):
        raise ValueError(f"{label} contains an unknown or inactive variable")
    if len(set(names)) != len(names):
        raise ValueError(f"{label} contains a duplicate variable")
    return frozenset(names)


def _check_batch_proposals(
    proposals: Mapping[str, Mapping[str, Any]] | None,
    allowed: frozenset[str],
) -> None:
    if proposals is None:
        return
    if not isinstance(proposals, Mapping):
        raise ValueError("batch_proposals must be a trusted mapping")
    for variable, proposal in proposals.items():
        if variable not in allowed or not isinstance(proposal, Mapping) \
                or proposal.get("variable") != variable:
            raise ValueError("batch_proposals contains an invalid proposal")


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
    allowed_batch_variables: Iterable[str] | None = None,
    deferred_dependencies: Iterable[str] | None = None,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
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
    try:
        allowed = _batch_names(
            allowed_batch_variables, "allowed_batch_variables")
        deferred = _batch_names(
            deferred_dependencies, "deferred_dependencies")
        if not deferred <= allowed:
            raise ValueError(
                "deferred_dependencies must be included in allowed_batch_variables"
            )
        _check_batch_proposals(batch_proposals, allowed)
    except ValueError as error:
        raise _SafeProposalTransportError(str(error)) from None


def _load_bound_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    expected_input_revision: Mapping[str, Any],
    expected_shared_payload_sha256: str,
    expected_survey_id: str | None,
    expected_row_unit: str | None,
    expected_dependency_revisions: Mapping[str, str] | None,
    allowed_batch_variables: Iterable[str] | None,
    deferred_dependencies: Iterable[str] | None,
    max_proposal_bytes: int,
    max_json_depth: int,
) -> dict[str, Any]:
    """Load a submission and check that its body matches the trusted task.

    The execution revalidation uses this path, so a saved proposal of
    another payload is still refused."""
    proposal = _load_submission(
        arguments,
        expected_variable=expected_variable,
        max_proposal_bytes=max_proposal_bytes,
        max_json_depth=max_json_depth,
    )
    _assert_bound_proposal(
        proposal,
        expected_variable=expected_variable,
        expected_input_revision=expected_input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        expected_survey_id=expected_survey_id,
        expected_row_unit=expected_row_unit,
        expected_dependency_revisions=expected_dependency_revisions,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
    )
    return proposal


def _load_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    max_proposal_bytes: int,
    max_json_depth: int,
) -> dict[str, Any]:
    """Check the submit envelope and return a copy of its proposal object."""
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
    return deepcopy(dict(proposal_value))


def _assert_bound_proposal(
    proposal: Mapping[str, Any],
    *,
    expected_variable: str,
    expected_input_revision: Mapping[str, Any],
    expected_shared_payload_sha256: str,
    expected_survey_id: str | None,
    expected_row_unit: str | None,
    expected_dependency_revisions: Mapping[str, str] | None,
    allowed_batch_variables: Iterable[str] | None,
    deferred_dependencies: Iterable[str] | None,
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
    problem = _dependency_problem(
        proposal,
        expected_dependency_revisions,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
    )
    if problem is not None:
        raise _SafeProposalTransportError(problem[0])


# CHANGED (2026-09-29, check cleanup): the message names the conditions too.
# A repair that empties only the two lists leaves the GLD condition, and the
# next error then ends the attempt.
# CHANGED (2026-09-30, B1 run loop): a proposal may use the approved results
# of earlier variables. Spec R5: "The fill may then declare a dependency on
# them, for example the scope lstatus == 1."
_UNAPPROVED_DEPENDENCY = (
    "The proposal names a dependency without an approved result. Use only the "
    "approved results of this task, or remove the GLD variable from the "
    "conditions and from dependencies."
)
_STALE_DEPENDENCY = (
    "The proposal dependency revisions do not match the approved results"
)


def _dependency_problem(
    proposal: Mapping[str, Any],
    expected: Mapping[str, str] | None,
    *,
    allowed_batch_variables: Iterable[str] | None = None,
    deferred_dependencies: Iterable[str] | None = None,
) -> tuple[str, str] | None:
    """Return the fixed message and the pointer of a dependency fault.

    A dependency without an approved result, or a revision that differs
    from the approved result, is a fault. None means no fault."""
    if expected is None and allowed_batch_variables is None \
            and deferred_dependencies is None:
        return None
    approved = dict(expected or {})
    allowed = set(allowed_batch_variables or ())
    deferred = set(deferred_dependencies or ())
    dependencies = proposal.get("dependencies")
    revisions = proposal.get("dependency_revisions")
    if not isinstance(dependencies, list) \
            or not all(isinstance(name, str) for name in dependencies) \
            or not isinstance(revisions, Mapping):
        return None
    variable = proposal.get("variable")
    if variable in dependencies:
        return "A proposal cannot depend on itself", "/dependencies"
    if any(name not in approved and not (name in allowed and name in deferred)
           for name in dependencies):
        return _UNAPPROVED_DEPENDENCY, "/dependencies"
    wanted = {
        name: (DRAFT_DEPENDENCY_REVISION
               if name in allowed and name in deferred
               else approved[name])
        for name in dependencies
    }
    if dict(revisions) != wanted:
        return _STALE_DEPENDENCY, "/dependency_revisions"
    return None


def _schema_allowing_draft_revisions(
    proposal_schema: Mapping[str, Any],
    *,
    allow_draft: bool,
) -> dict[str, Any]:
    """Return the exact schema with one runtime-owned draft marker added.

    The task schema shown to the model continues to require real SHA-256
    revisions. The transport, rather than the model, writes ``DRAFT`` only
    for a trusted same-batch dependency that has no result yet.
    """
    schema = deepcopy(dict(proposal_schema))
    if not allow_draft:
        return schema
    properties = schema.get("properties")
    dependency_schema = (properties.get("dependency_revisions")
                         if isinstance(properties, dict) else None)
    if not isinstance(dependency_schema, dict):
        raise _SafeProposalTransportError(
            "The exact task output schema has no dependency revision mapping"
        )
    value_schema = dependency_schema.get("additionalProperties")
    if not isinstance(value_schema, Mapping):
        raise _SafeProposalTransportError(
            "The exact task output schema has no dependency revision value rule"
        )
    dependency_schema["additionalProperties"] = {
        "anyOf": [deepcopy(dict(value_schema)),
                  {"const": DRAFT_DEPENDENCY_REVISION}],
    }
    return schema


def _batch_parents(variable: str, proposal: Mapping[str, Any] | None) -> set[str]:
    parents = set(schema_catalog.NEEDS.get(variable, ()))
    detail = schema_catalog.CODE_INPUTS.get(variable)
    if isinstance(detail, str):
        parents.add(detail)
    if isinstance(proposal, Mapping):
        dependencies = proposal.get("dependencies")
        if isinstance(dependencies, list):
            parents.update(name for name in dependencies if isinstance(name, str))
        parents.update(schema_catalog.operation_reads(dict(proposal)))
    return parents


def validate_batch_dependency_graph(
    proposals: Mapping[str, Mapping[str, Any]],
    *,
    allowed_batch_variables: Iterable[str],
    approved_variables: Iterable[str] = (),
) -> tuple[str, ...]:
    """Validate the trusted batch graph and return a parent-first order.

    All allowed variables participate because their fixed ``NEEDS`` and
    ``CODE_INPUTS`` edges are known before a proposal is returned. Declared
    and operation edges are added as proposals arrive. An edge may point
    outside the batch only when that variable already has an approved result.
    """
    try:
        allowed_order = tuple(allowed_batch_variables)
        allowed = _batch_names(allowed_order, "allowed_batch_variables")
        approved = _batch_names(approved_variables, "approved_variables")
        _check_batch_proposals(proposals, allowed)
    except ValueError as error:
        raise _SafeProposalTransportError(str(error)) from None

    rank = {name: index for index, name in enumerate(allowed_order)}
    edges: dict[str, set[str]] = {name: set() for name in allowed_order}
    for variable in allowed_order:
        proposal = proposals.get(variable)
        for parent in _batch_parents(variable, proposal):
            if parent == variable:
                raise _SafeProposalTransportError(
                    f"The batch dependency graph contains a self-cycle at {variable}"
                )
            if parent in allowed:
                edges[variable].add(parent)
            elif proposal is not None \
                    and parent in set(proposal.get("dependencies") or ()) \
                    and parent not in approved:
                raise _SafeProposalTransportError(
                    f"The proposal for {variable} names a dependency outside "
                    "the trusted batch and approved results"
                )

    visiting: set[str] = set()
    visited: set[str] = set()
    order: list[str] = []
    path: list[str] = []

    def visit(variable: str) -> None:
        if variable in visited:
            return
        if variable in visiting:
            start = path.index(variable)
            cycle = path[start:] + [variable]
            raise _SafeProposalTransportError(
                "The batch dependency graph contains a cycle: "
                + " -> ".join(cycle)
            )
        visiting.add(variable)
        path.append(variable)
        for parent in sorted(edges[variable], key=rank.__getitem__):
            visit(parent)
        path.pop()
        visiting.remove(variable)
        visited.add(variable)
        order.append(variable)

    for variable in allowed_order:
        visit(variable)
    return tuple(order)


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
    """Every schema error of one proposal, in path order.

    CHANGED (2026-10-27, the card agent marks): the check reads the masked
    copy (schema_catalog.person_masked), so a target that the person
    directed may lie outside the codes, the range or the pattern."""
    from jsonschema import Draft7Validator

    try:
        validator = Draft7Validator(dict(proposal_schema))
        errors = list(validator.iter_errors(
            schema_catalog.person_masked(dict(proposal), dict(proposal_schema))))
    except Exception:
        # A broken schema is reported by the authoritative check below.
        return []
    return sorted(errors, key=lambda error: [
        str(part) for part in error.absolute_path
    ])


def _deepest_error(error: Any) -> Any:
    """The error of the longest instance path in the context of one schema
    error (Added 2026-10-08, the arithmetic operation)."""
    best = error
    for child in getattr(error, "context", None) or ():
        found = _deepest_error(child)
        if len(found.absolute_path) > len(best.absolute_path):
            best = found
    return best


def _operation_errors(
    proposal: Mapping[str, Any], proposal_schema: Mapping[str, Any]
) -> tuple[int, list[str]]:
    """The schema errors of an arithmetic construction against the shape of
    its operation alone, as (count, locations). (0, []) for another
    construction.

    Added (2026-10-08, the arithmetic operation). The error of the
    construction oneOf lists the shapes of every other strategy, so a broken
    formula got eight locations and none of them pointed into the formula.
    The narrowed check validates the construction alone against the shape
    of arithmetic with the $defs of the output schema, and it takes the
    deepest error of the context of each error. The pointer holds trusted
    schema names and array indexes only. Only arithmetic gets the narrowed
    check, so the repair locations of the other operations do not move.

    CHANGED (2026-10-27, the card agent marks): the check reads the masked
    copy (schema_catalog.person_masked), as _schema_errors does."""
    from jsonschema import Draft7Validator

    proposal = schema_catalog.person_masked(dict(proposal), dict(proposal_schema))
    construction = proposal.get("construction")
    if not isinstance(construction, Mapping) \
            or construction.get("operation") != "arithmetic":
        return 0, []
    choices = ((proposal_schema.get("properties") or {}).get("construction")
               or {}).get("oneOf") or []
    shape = next((item for item in choices if isinstance(item, Mapping)
                  and ((item.get("properties") or {}).get("operation") or {}).get("const")
                  == "arithmetic"), None)
    if shape is None:
        return 0, []
    try:
        validator = Draft7Validator({**shape, "$defs": proposal_schema.get("$defs") or {}})
        errors = sorted(validator.iter_errors(construction),
                        key=lambda error: [str(part) for part in error.absolute_path])
    except Exception:
        # A broken schema is reported by the authoritative check below.
        return 0, []
    trusted_names = _schema_property_names(proposal.get("variable"))
    locations: list[str] = []
    for error in errors:
        pointer = _pointer(["construction", *_deepest_error(error).absolute_path],
                           trusted_names)
        if pointer not in locations:
            locations.append(pointer)
    return len(errors), locations


def _validate_candidate(
    proposal: Mapping[str, Any], *, available_columns: Any,
    proposal_schema: Mapping[str, Any],
    require_questionnaire_evidence: bool = False,
    expected_dependency_revisions: Mapping[str, str] | None = None,
    allowed_batch_variables: Iterable[str] | None = None,
    deferred_dependencies: Iterable[str] | None = None,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
    semantic_check: Callable[[Mapping[str, Any]], list] | None = None,
    person_basis: bool = False,
    route_rule: Callable[[Mapping[str, Any], bool], list] | None = None,
) -> dict[str, Any]:
    local_schema = _schema_allowing_draft_revisions(
        proposal_schema,
        allow_draft=bool(tuple(deferred_dependencies or ())),
    )
    # Added (2026-11-04, the override question): a proposal with an override
    # limitation allows the strategy of its construction against each rule
    # that an override covers. Only code writes the limitation, after a yes
    # of the person, so the submit, the later fills and the export
    # (validate_submission) honor the yes. The checks below read the same
    # schema.
    local_schema = override_rules.schema_with_override(local_schema, proposal)
    # CHANGED (2026-10-27, the card agent marks): a target that the person
    # directed passes the schema check by its masked copy, but a target of
    # the wrong JSON type keeps the type refusal, because the do-file cannot
    # store it. The message tells the agent to ask the person how to write
    # the value. It names the pointers and the type, never the value.
    faults = schema_catalog.directed_type_faults(dict(proposal), local_schema)
    if faults:
        value_schema = (local_schema.get("$defs") or {}).get("value") or {}
        raise _CandidateValidationError(
            DIRECTED_TYPE_RULE.format(
                variable=proposal.get("variable"),
                kinds=_kind_words(schema_catalog.value_families(value_schema)))
            + " (ValidationError at proposal:" + ",".join(faults) + ")",
            locations=tuple(faults), error_count=len(faults))
    # CHANGED (2026-10-08, the arithmetic operation): a broken formula gets
    # the locations of the narrowed check (_operation_errors), in the same
    # message form as the schema check below.
    count, narrowed = _operation_errors(proposal, local_schema)
    if count:
        raise _CandidateValidationError(
            f"The submitted proposal failed its local schema check in "
            f"{count} places (ValidationError at proposal:"
            + ",".join(narrowed) + ")",
            locations=narrowed[:MAX_REPORTED_LOCATIONS],
            error_count=count,
        )
    # CHANGED (2026-09-29, lstatus MVP): one answer reports every schema
    # error with its location, so that one repair can fix them all.
    schema_errors = _schema_errors(proposal, local_schema)
    if len(schema_errors) > 1:
        variable = proposal.get("variable")
        locations: list[str] = []
        for error in schema_errors:
            for location in _safe_proposal_locations(error, variable):
                if location not in locations:
                    locations.append(location)
        raise _CandidateValidationError(
            f"The submitted proposal failed its local schema check in "
            f"{len(schema_errors)} places (ValidationError at proposal:"
            + ",".join(locations) + ")",
            locations=locations[:MAX_REPORTED_LOCATIONS],
            error_count=len(schema_errors),
        )
    # CHANGED (2026-09-29, check cleanup): a dependency without an approved
    # result is a repairable error, not the end of the attempt.
    # CHANGED (2026-10-27, check audit): the dependency check runs before the
    # reference checks, so one message holds its fault and every reference
    # fault (PC-26). The check reads only dependencies and
    # dependency_revisions, and it gives None for a malformed list.
    problem = _dependency_problem(
        proposal,
        expected_dependency_revisions,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
    )
    try:
        result = schema_catalog.validate_proposal(
            proposal, available_columns=available_columns,
            output_schema=local_schema,
        )
    except Exception as error:
        # jsonschema error strings embed the rejected instance, which can expose
        # questionnaire or respondent-derived content. Keep only a bounded
        # exception code, the fixed rule text and paths made from trusted
        # schema property names and array indexes.
        # CHANGED (2026-09-29, check cleanup): a semantic rule error gives
        # the model the rule text and the real location, so that a repair
        # can fix it.
        # CHANGED (2026-09-30, fix 4): the rule text also names the ids of
        # the items at fault, in their safe short form.
        # CHANGED (2026-10-27, check audit): the error count is the number of
        # reference faults (ProposalReferenceError.count), plus one for a
        # dependency fault. Before, the count was always 1, so a repair that
        # fixed one fault of several showed no progress.
        code = _safe_error_code(error)
        rule = _semantic_rule(error)
        # CHANGED (2026-11-14, card text has no limit): the message names
        # every pointer. The locations field keeps its bound.
        locations = _safe_proposal_locations(error, proposal.get("variable"))
        count = 1
        if rule:
            messages = list(getattr(error, "messages", None) or (rule,))
            if problem is not None:
                message, pointer = problem
                messages.append(message)
                if pointer not in locations:
                    locations = (*locations, pointer)
            rule = schema_catalog.ProposalReferenceError.joined(messages)
            count = len(messages)
        shown = (" at proposal:" + ",".join(locations)) if locations else ""
        raise _CandidateValidationError(
            "The submitted proposal failed its authoritative local schema or "
            "reference checks" + (f": {rule}" if rule else "")
            + f" ({code}{shown})",
            locations=locations[:MAX_REPORTED_LOCATIONS],
            error_count=count,
        )

    if problem is not None:
        message, pointer = problem
        raise _CandidateValidationError(
            f"{message} (DependencyApprovalError at proposal:{pointer})",
            locations=(pointer,),
        )

    if allowed_batch_variables:
        combined = dict(batch_proposals or {})
        variable = proposal.get("variable")
        if isinstance(variable, str):
            combined[variable] = proposal
        try:
            validate_batch_dependency_graph(
                combined,
                allowed_batch_variables=allowed_batch_variables,
                approved_variables=(expected_dependency_revisions or {}).keys(),
            )
        except _SafeProposalTransportError as error:
            raise _CandidateValidationError(
                str(error) + " (DependencyGraphError at proposal:/dependencies)",
                locations=("/dependencies",),
            ) from None

    # CHANGED (2026-10-27, check audit): the fill flags of this validation
    # (_record_fill_flags). Each one becomes a limitation of the proposal.
    fill_flags: list[str] = []
    if require_questionnaire_evidence \
            and proposal.get("status") in {"proposed", "partial"}:
        # CHANGED (2026-10-02, direct instruction): the person's message
        # counts as the evidence when it is the basis (person_basis).
        # CHANGED (2026-10-27, check audit): a proposal that cites no
        # question gets a flag on the card, and the transport accepts it. It
        # was the refusal QuestionnaireEvidenceError, which could leave the
        # card unresolved after a fill with no person. A citation changes no
        # number. Owner, 2026-10-17: "checks flag, never block".
        if not proposal.get("questions") and not person_basis:
            fill_flags.append(NO_QUESTION_FLAG)
        # CHANGED (2026-09-29, check cleanup): a proposal that uses only
        # provided variables may have no binding at all.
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
            # CHANGED (2026-11-14, card text has no limit): the message
            # names every location. It kept only the first 40. The
            # locations field keeps its bound.
            raise _CandidateValidationError(
                "A data condition uses questions without a matched binding: "
                + _shown_question_ids(unbound)
                + ". Bind the question, or use a proxy or a provided variable "
                "for that step and name it in substitutes "
                f"(QuestionnaireBindingError at proposal:{','.join(locations)})",
                locations=locations[:MAX_REPORTED_LOCATIONS],
            )
    # CHANGED (2026-10-04, routes build, additions C and D): the route rules
    # of the fill (route_chain.route_problems). Owner, 2026-10-04: "it
    # should first classify if this is a multi-varianle of multi-qeuestion
    # resopnse". The message holds names, ids and counts, never a value.
    # CHANGED (2026-10-27, check audit): each route rule gives a flag of the
    # card, and the transport accepts the proposal. Routes for a variable
    # that the find marked "one question" and a chain from the questionnaire
    # when no document prints a skip rule were refusals. The do-file runs
    # the routes in both cases. Owner, 2026-10-17: "checks flag, never
    # block".
    if route_rule is not None:
        fill_flags += [text for text, _pointer in route_rule(proposal, person_basis)]
    if fill_flags:
        # Keep the flags in the acceptance receipt, as the label flags are
        # kept below. _record_fill_flags writes them into the proposal.
        result["fill_flags"] = fill_flags
    # CHANGED (2026-10-01, B4b item 14): the recode label rule. A recode that
    # maps an observed stored code with no value label and no checked code
    # label source is refused with a repair, so the agent binds the source
    # or leaves the code out, and the code stays missing. Owner, 2026-10-01:
    # "How did it know that 1 is no education? Maybe we need a map output
    # there showing how those missing labels map to the labels in the
    # questionnaire or codebook". The message holds codes, ids and pages,
    # never a label text.
    # CHANGED (2026-10-17, the label checks flag): a fault of the rule never
    # refuses the proposal, in the fill and in [s]. It becomes a flag that
    # the proposal, the acceptance receipt and the card keep. Owner,
    # 2026-10-17: "Please stop having so strict checks. Remove the checks.
    # Checking the page and the code, and letting that block the proposal."
    # Only an item of the check that is not a fault of the label rule still
    # refuses.
    # CHANGED (2026-10-20, no quote rule): the flags of
    # schema_catalog.validate_proposal (an industry_orig zero that is a
    # documented missing code with no quoted document) take the same path as
    # the label flags: one limitation for each column, which the card shows
    # in NOTES. Owner decision of 2026-10-20: "Yes, don't refuse."
    if semantic_check is not None \
            and proposal.get("status") in {"proposed", "partial"}:
        found = semantic_check(proposal)
        if found and any(not isinstance(problem, source_labels.Problem)
                         or problem.kind not in {"no_label", "quote_not_found"}
                         for problem in found):
            raise _CandidateValidationError(
                source_labels.problem_message(found),
                locations=source_labels.problem_pointers(found),
                error_count=len(found),
            )
        checked = [item for item in result.get("flags") or []
                   if isinstance(item, Mapping)]
        if found or checked:
            flags = (source_labels.flag_texts(found, proposal.get("variable"))
                     if found else {})
            for item in checked:
                column, text = str(item.get("column") or ""), str(item.get("text") or "")
                flags[column] = f"{flags[column]} {text}" if column in flags else text
            # Keep the failed evidence check in the acceptance receipt so the
            # card flags it, including after a restart. This does not change
            # source labels or claim that the document was verified.
            result["source_label_override"] = {
                "basis": "person_instruction" if person_basis else "label_check",
                "flags": flags,
                "problems": [{
                    "kind": problem.kind,
                    "column": problem.column,
                    "codes": list(problem.keys),
                    "locations": list(problem.pointers),
                    "document_id": problem.document_id,
                    "page": problem.page,
                    "question_id": problem.question,
                    "evidence_id": problem.evidence_id,
                } for problem in found] + [{
                    "kind": str(item.get("kind") or ""),
                    "column": str(item.get("column") or ""),
                    "codes": [],
                    "locations": list(item.get("locations") or []),
                    "document_id": "",
                    "page": None,
                    "question_id": "",
                    "evidence_id": "",
                } for item in checked],
            }
    # CHANGED (2026-09-29, check cleanup): the questionnaire citations are
    # not checked against the manifest. A citation changes no number. The
    # page reader skips a bad citation, and the quote check shows it as
    # missing evidence.
    return result


def _load_repair_envelope(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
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
    # CHANGED (2026-09-29, check cleanup): an attempt has one draft, so the
    # value of base_revision is ignored.
    patch = envelope["patch"]
    if not isinstance(patch, list) or not patch:
        raise _SafeProposalTransportError("patch must be a non-empty JSON array")
    if len(patch) > max_patch_operations:
        raise _SafeProposalTransportError(
            "Patch exceeds the configured operation limit"
        )
    _check_encoded_size(patch, "Patch", max_patch_bytes)
    # CHANGED (2026-09-29, check cleanup): the operations are applied in
    # order, so two operations may touch one path. A patch may also touch an
    # identity field, because the fill puts the trusted value back.
    for index, operation in enumerate(patch, start=1):
        if not isinstance(operation, Mapping):
            raise _SafeProposalTransportError(
                f"Patch operation {index} must be a JSON object"
            )
        op = operation.get("op")
        expected_operation_keys = {"op", "path"}
        if op in {"add", "replace"}:
            expected_operation_keys.add("value")
        # CHANGED (2026-09-29, check cleanup): a value field on remove is
        # ignored.
        present_keys = set(operation) - ({"value"} if op == "remove" else set())
        if present_keys != expected_operation_keys:
            raise _SafeProposalTransportError(
                f"Patch operation {index} has invalid fields"
            )
        if op not in {"add", "replace", "remove"}:
            raise _SafeProposalTransportError(
                f"Patch operation {index} uses an unsupported operation"
            )
        _parse_pointer(operation.get("path"), operation_index=index)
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


def _shown_question_ids(question_ids: Iterable[Any]) -> str:
    """Name model-written question ids only when they have a safe short form.

    An id with a space or another character outside the pattern is counted,
    not shown. At most schema_catalog.MAX_SHOWN_IDS ids are shown.
    """
    # CHANGED (2026-09-30, fix 4): the catalog rule errors name ids in the
    # same safe form, so the pattern has one home in schema_catalog.
    return schema_catalog.shown_ids(question_ids)


def _safe_pointer_list(pointers: Iterable[Any], variable: Any) -> list[str]:
    """Rebuild each pointer from trusted schema names and array indexes.

    CHANGED (2026-11-14, card text has no limit): the list holds every
    pointer. It stopped at 12, so a refusal message lost the other
    pointers. A caller bounds its locations field."""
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
    return result


# CHANGED (2026-09-30, fix 4): the table of rule texts and default
# locations is gone. Every rule error of the catalog is now a
# ProposalReferenceError. It names the ids of the items at fault in their safe
# short form and carries the exact locations.
def _semantic_rule(error: BaseException) -> str | None:
    """Return the message of a catalog rule error, or None.

    A jsonschema error gives None, because its message holds model values.
    A ProposalReferenceError gives its whole message. The message holds fixed
    text, field names and ids in the form of schema_catalog.shown_ids. It
    never holds a data value or free model text. Another error gives None."""
    if isinstance(error, schema_catalog.ProposalReferenceError):
        return str(error)
    return None


def _safe_proposal_locations(error: BaseException, variable: Any) -> tuple[str, ...]:
    """Return the instance pointers of one error for one JSON Patch repair.

    CHANGED (2026-11-14, card text has no limit): the tuple holds every
    pointer. It stopped at 12, so a refusal message lost the other
    pointers. A caller bounds its locations field."""
    # CHANGED (2026-09-29, data logic): a reference error of the catalog
    # carries its exact locations.
    # CHANGED (2026-09-30, fix 4): another error that is not a jsonschema
    # error gets "/". Only a fault of the trusted caller input is left there.
    explicit = getattr(error, "locations", None)
    if isinstance(explicit, (tuple, list)):
        found = _safe_pointer_list(explicit, variable)
        if found:
            return tuple(found)
    trusted_names = _schema_property_names(variable)
    if not trusted_names:
        return ()
    if not hasattr(error, "absolute_path"):
        return ("/",)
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
