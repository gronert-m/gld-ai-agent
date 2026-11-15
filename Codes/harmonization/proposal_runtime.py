"""Run one validated GLD proposal through rendering, execution and review.

This module is the callable boundary between a model response and the owning
harmonization application.  The labor-status console flow uses it today; later
variables can use the same boundary as their executors and review screens are
connected.  The module deliberately does not start Stata or Python itself.  A
caller supplies a controlled executor that receives only the locally rendered
template block and returns the resulting columns, the saved result fingerprint,
and revisions of any materialized dependency columns.

The sequence is fixed:

1. decode and validate the model submission locally;
2. render the validated construction in the pinned GLD template block;
3. invoke the caller-owned executor;
4. run the deterministic result checker; and
5. create an approval-store record only after an explicit human approval.

Schema-invalid submissions never reach the renderer. Schema-valid proposals
that cannot be compiled safely are rejected before execution. The exception
is a caller that passes ``render_required=False``: it keeps the executor's
numbers and gets one render note. Failed or blocked checks can never be
promoted. A checker ``review`` result may be
promoted only when a human separately acknowledges the documented findings.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Any, Callable, Mapping, Sequence

try:
    from . import checker_layer, proposal_transport, template_adapter
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import checker_layer
    import proposal_transport
    import template_adapter


_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
COMPLETE_APPROVAL_SCOPE = "complete"
ROUTING_ONLY_APPROVAL_SCOPE = "routing_only"
APPROVAL_SCOPES = frozenset({
    COMPLETE_APPROVAL_SCOPE,
    ROUTING_ONLY_APPROVAL_SCOPE,
})


class ProposalRuntimeError(ValueError):
    """The trusted runtime contract was incomplete or internally inconsistent."""


class PromotionError(ProposalRuntimeError):
    """A checked result is not eligible for the approval store."""


class ProposalConstructionError(ProposalRuntimeError):
    """A valid model proposal uses a construction this runtime cannot execute.

    CHANGED (2026-11-14, text weight): ``reason`` holds the reason of the
    refusal in fixed words with a trusted column name
    (construction_reason), or None."""

    reason: str | None = None


@dataclass(frozen=True)
class PreparedProposal:
    """A locally validated proposal and its pinned-template construction block."""

    proposal: dict[str, Any]
    validation: dict[str, Any]
    rendered_block: str
    proposal_revision: str
    # CHANGED (2026-09-29, check cleanup): the reason when the Stata
    # template cannot write the proposal and the caller continues.
    render_note: str | None = None
    # A same-batch draft keeps ``DRAFT`` pins on disk. This execution-only
    # copy replaces them with the real approved parent revisions without
    # changing the proposal or its acceptance fingerprint.
    execution_proposal: dict[str, Any] | None = None


@dataclass(frozen=True)
class ExecutionResult:
    """Result returned by the caller-owned controlled executor."""

    after: Mapping[str, Sequence[Any]]
    result_revision: str
    dependency_revisions: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckedProposal:
    """A prepared proposal paired with its deterministic execution report."""

    prepared: PreparedProposal
    execution: ExecutionResult
    report: dict[str, Any]
    checker_status: str
    checker_report_revision: str
    result_revision: str


Executor = Callable[[str], ExecutionResult]


def _revision(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ProposalRuntimeError(f"{label} must be a lowercase SHA-256 fingerprint")
    return value


def _canonical_revision(value: Mapping[str, Any]) -> str:
    try:
        encoded = json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise ProposalRuntimeError("Validated proposal cannot be fingerprinted as JSON") from error
    return hashlib.sha256(encoded).hexdigest()


def _dependency_revisions(
    approved_dependencies: Mapping[str, Mapping[str, Any]],
    *,
    expected_survey_id: str,
    expected_input_revision: Mapping[str, Any],
) -> dict[str, str]:
    if not isinstance(approved_dependencies, Mapping):
        raise ProposalRuntimeError("approved_dependencies must be a trusted mapping")
    if not isinstance(expected_survey_id, str) or not expected_survey_id:
        raise ProposalRuntimeError("expected_survey_id must be a trusted nonempty string")
    if not isinstance(expected_input_revision, Mapping):
        raise ProposalRuntimeError("expected_input_revision must be a trusted mapping")
    input_revision = dict(expected_input_revision)
    revisions: dict[str, str] = {}
    for variable, identity in approved_dependencies.items():
        if not isinstance(variable, str) or not isinstance(identity, Mapping):
            raise ProposalRuntimeError("approved_dependencies contains an invalid record")
        if set(identity) != {
            "survey_id", "input_revision", "shared_payload_sha256",
            "result_revision", "approval_scope",
        }:
            raise ProposalRuntimeError(
                "approved dependency identities must contain only survey_id, "
                "input_revision, shared_payload_sha256, result_revision and "
                "approval_scope"
            )
        if identity["survey_id"] != expected_survey_id:
            raise ProposalRuntimeError(
                f"approved dependency {variable} belongs to a different survey"
            )
        if identity["input_revision"] != input_revision:
            raise ProposalRuntimeError(
                f"approved dependency {variable} belongs to a different input revision"
            )
        _revision(
            identity["shared_payload_sha256"],
            f"approved dependency {variable} shared_payload_sha256",
        )
        if identity.get("approval_scope") != COMPLETE_APPROVAL_SCOPE:
            raise ProposalRuntimeError(
                f"approved dependency {variable} is not a complete result"
            )
        revisions[variable] = _revision(
            identity.get("result_revision"),
            f"approved dependency {variable} result_revision",
        )
    return revisions


def deferred_dependency_names(proposal: Mapping[str, Any]) -> frozenset[str]:
    """Return the dependencies whose durable proposal pin is ``DRAFT``."""
    if not isinstance(proposal, Mapping):
        raise ProposalRuntimeError("proposal must be a trusted mapping")
    dependencies = proposal.get("dependencies")
    revisions = proposal.get("dependency_revisions")
    # A few old recovery paths can still present a pre-dependency proposal.
    # Its canonical schema validation remains responsible for rejecting it;
    # this probe only decides whether the executor needs an execution-bound
    # copy before that validation runs.
    if dependencies is None and revisions is None:
        return frozenset()
    if not isinstance(dependencies, list) or not isinstance(revisions, Mapping):
        raise ProposalRuntimeError("proposal dependency fields are malformed")
    return frozenset(
        name for name in dependencies
        if isinstance(name, str)
        and revisions.get(name) == proposal_transport.DRAFT_DEPENDENCY_REVISION
    )


def bind_deferred_dependencies(
    proposal: Mapping[str, Any],
    *,
    approved_dependencies: Mapping[str, Mapping[str, Any]],
    expected_survey_id: str,
    expected_input_revision: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind a durable draft to current complete approvals for execution.

    The returned copy is never persisted as the model proposal. Every real
    pin is checked too, so an approval that changed after acceptance cannot
    silently rebind an older proposal.
    """
    if not isinstance(proposal, Mapping):
        raise ProposalRuntimeError("proposal must be a trusted mapping")
    approved = _dependency_revisions(
        approved_dependencies,
        expected_survey_id=expected_survey_id,
        expected_input_revision=expected_input_revision,
    )
    bound = copy.deepcopy(dict(proposal))
    dependencies = bound.get("dependencies")
    revisions = bound.get("dependency_revisions")
    if not isinstance(dependencies, list) \
            or not all(isinstance(name, str) for name in dependencies) \
            or not isinstance(revisions, Mapping) \
            or set(revisions) != set(dependencies):
        raise ProposalRuntimeError("proposal dependency fields are malformed")
    bound_revisions: dict[str, str] = {}
    for name in dependencies:
        if name not in approved:
            raise ProposalRuntimeError(
                f"proposal dependency {name} has no complete approved result"
            )
        pin = revisions[name]
        if pin != proposal_transport.DRAFT_DEPENDENCY_REVISION \
                and pin != approved[name]:
            raise ProposalRuntimeError(
                f"proposal dependency {name} changed after acceptance"
            )
        bound_revisions[name] = approved[name]
    bound["dependency_revisions"] = bound_revisions
    return bound


def bind_draft_dependencies(
    proposal: Mapping[str, Any],
    *,
    approved_dependencies: Mapping[str, Mapping[str, Any]],
    draft_revisions: Mapping[str, str],
    expected_survey_id: str,
    expected_input_revision: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind a proposal to the approvals and the draft results of the run,
    for one draft execution only.

    Added (2026-10-28, second look). Owner, 2026-10-28: "Yes, good Lets try
    to do everything". The draft result of a variable (draft_results.py)
    runs right after its fill, before any card, so a parent often has a
    draft and no approval. A ``DRAFT`` pin then takes the revision of the
    draft result of the parent (``draft_revisions``). A parent with a
    complete approval takes the approved revision, as in
    bind_deferred_dependencies, and a real pin must equal it. A dependency
    with neither, or a real pin on a parent with a draft only, is refused.

    The returned copy is for the execution of the draft only. Code never
    saves it: the proposal on disk keeps its ``DRAFT`` pins, and a card
    executes again with the approvals of the person."""
    if not isinstance(proposal, Mapping):
        raise ProposalRuntimeError("proposal must be a trusted mapping")
    if not isinstance(draft_revisions, Mapping):
        raise ProposalRuntimeError("draft_revisions must be a trusted mapping")
    approved = _dependency_revisions(
        approved_dependencies,
        expected_survey_id=expected_survey_id,
        expected_input_revision=expected_input_revision,
    )
    drafts = {str(name): _revision(value, f"draft result {name} revision")
              for name, value in draft_revisions.items()}
    bound = copy.deepcopy(dict(proposal))
    dependencies = bound.get("dependencies")
    revisions = bound.get("dependency_revisions")
    if not isinstance(dependencies, list) \
            or not all(isinstance(name, str) for name in dependencies) \
            or not isinstance(revisions, Mapping) \
            or set(revisions) != set(dependencies):
        raise ProposalRuntimeError("proposal dependency fields are malformed")
    bound_revisions: dict[str, str] = {}
    for name in dependencies:
        pin = revisions[name]
        if name in approved:
            if pin != proposal_transport.DRAFT_DEPENDENCY_REVISION \
                    and pin != approved[name]:
                raise ProposalRuntimeError(
                    f"proposal dependency {name} changed after acceptance"
                )
            bound_revisions[name] = approved[name]
        elif name in drafts and pin == proposal_transport.DRAFT_DEPENDENCY_REVISION:
            bound_revisions[name] = drafts[name]
        else:
            raise ProposalRuntimeError(
                f"proposal dependency {name} has no approved or draft result"
            )
    bound["dependency_revisions"] = bound_revisions
    return bound


def validate_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    available_columns: Sequence[str] | set[str] | frozenset[str],
    expected_survey_id: str,
    expected_row_unit: str,
    expected_input_revision: Mapping[str, Any],
    expected_shared_payload_sha256: str,
    proposal_schema: Mapping[str, Any],
    approved_dependencies: Mapping[str, Mapping[str, Any]],
    questionnaire_documents: Mapping[str, int] | None = None,
    allowed_batch_variables: Sequence[str] | set[str] | frozenset[str] | None = None,
    deferred_dependencies: Sequence[str] | set[str] | frozenset[str] | None = None,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate a tool submission without compiling or executing it.

    This is the durable model-acceptance boundary.  A controller can record the
    returned proposal and validation receipt before any fallible local rendering
    or execution step.  That keeps a paid, schema-valid proposal recoverable even
    when the local construction is not yet supported.
    """
    dependency_revisions = _dependency_revisions(
        approved_dependencies,
        expected_survey_id=expected_survey_id,
        expected_input_revision=expected_input_revision,
    )
    questionnaire_variables = set(
        proposal_transport.schema_catalog.QUESTIONNAIRE_VARIABLES
    )
    if expected_variable in questionnaire_variables \
            and questionnaire_documents is None:
        raise ProposalRuntimeError(
            "Questionnaire variables require the trusted document/page manifest"
        )
    proposal, validation = proposal_transport.decode_submission(
        arguments,
        expected_variable=expected_variable,
        available_columns=available_columns,
        proposal_schema=proposal_schema,
        expected_input_revision=expected_input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        expected_survey_id=expected_survey_id,
        expected_row_unit=expected_row_unit,
        questionnaire_documents=questionnaire_documents,
        expected_dependency_revisions=dependency_revisions,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
        batch_proposals=batch_proposals,
    )
    return copy.deepcopy(proposal), copy.deepcopy(validation)


def prepare_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    available_columns: Sequence[str] | set[str] | frozenset[str],
    expected_survey_id: str,
    expected_row_unit: str,
    expected_input_revision: Mapping[str, Any],
    expected_shared_payload_sha256: str,
    proposal_schema: Mapping[str, Any],
    approved_dependencies: Mapping[str, Mapping[str, Any]],
    questionnaire_documents: Mapping[str, int] | None = None,
    column_types: Mapping[str, str] | None = None,
    crosswalks: Mapping[str, list[dict[str, Any]]] | None = None,
    render_required: bool = True,
    labor_age_rule: bool = False,
    allowed_batch_variables: Sequence[str] | set[str] | frozenset[str] | None = None,
    deferred_dependencies: Sequence[str] | set[str] | frozenset[str] | None = None,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
    household_period: Sequence[Any] | None = None,
) -> PreparedProposal:
    """Validate a tool submission and render its official template block.

    CHANGED (2026-11-04, rotation panel): ``household_period`` holds the
    trusted time parts (column, width) of a rotation panel. The template
    adapter reads them for hsize, the head rule and the check line of pid.

    With ``render_required=False`` a construction that the template adapter
    cannot write does not stop the run. The block is then one Stata comment,
    and ``render_note`` gives the reason. A fault of the pinned template
    still stops the run.

    CHANGED (2026-09-30, B1 run loop): ``labor_age_rule`` goes to the
    template adapter. The run sets it for lstatus when it gives the
    approved age and minlaborage (decision D1)."""
    if type(labor_age_rule) is not bool:
        raise ProposalRuntimeError("labor_age_rule must be boolean")
    proposal, validation = validate_submission(
        arguments,
        expected_variable=expected_variable,
        available_columns=available_columns,
        expected_survey_id=expected_survey_id,
        expected_row_unit=expected_row_unit,
        expected_input_revision=expected_input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        proposal_schema=proposal_schema,
        approved_dependencies=approved_dependencies,
        questionnaire_documents=questionnaire_documents,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
        batch_proposals=batch_proposals,
    )
    execution_proposal = bind_deferred_dependencies(
        proposal,
        approved_dependencies=approved_dependencies,
        expected_survey_id=expected_survey_id,
        expected_input_revision=expected_input_revision,
    )
    # CHANGED (2026-11-15, the column types): the render and the checker
    # read the proposal with the types of its columns
    # (schema_catalog.match_column_types), as the executor does. A stored
    # proposal has them already, so it does not change. ``proposal`` and its
    # revision stay the stored ones.
    execution_proposal = proposal_transport.schema_catalog.match_column_types(
        execution_proposal, dict(column_types or {}))[0]
    if type(render_required) is not bool:
        raise ProposalRuntimeError("render_required must be boolean")
    render_note = None
    try:
        rendered = template_adapter.render_proposal(
            execution_proposal,
            available_columns=available_columns,
            expected_survey_id=expected_survey_id,
            expected_input_revision=expected_input_revision,
            expected_shared_payload_sha256=expected_shared_payload_sha256,
            proposal_schema=proposal_schema,
            approved_dependencies=approved_dependencies,
            column_types=column_types,
            crosswalks=crosswalks,
            labor_age_rule=labor_age_rule,
            household_period=household_period,
        )
    except template_adapter.UnsupportedConstruction as error:
        if render_required:
            # CHANGED (2026-11-14, text weight): the error keeps the reason
            # (construction_reason). The card and the agent show it.
            refusal = ProposalConstructionError(
                "The validated proposal cannot be rendered by the supported local "
                f"template adapter ({type(error).__name__})"
            )
            refusal.reason = construction_reason(error, available_columns)
            raise refusal from error
        reason = (construction_reason(error, available_columns)
                  or _render_reason(error)).rstrip(".")
        rendered = f"* The Stata template cannot write this proposal: {reason}.\n"
        render_note = (f"The Stata template cannot write this proposal ({reason}). "
                       "The numbers come from the Python executor.")
    except template_adapter.TemplateError as error:
        raise ProposalConstructionError(
            "The validated proposal cannot be rendered by the supported local "
            f"template adapter ({type(error).__name__})"
        ) from error
    return PreparedProposal(
        proposal=proposal,
        validation=validation,
        rendered_block=rendered,
        proposal_revision=_canonical_revision(proposal),
        render_note=render_note,
        execution_proposal=execution_proposal,
    )


_RENDER_REASON = re.compile(r"[A-Za-z][A-Za-z0-9 ,.'()-]{0,119}")


# Added (2026-11-14, text weight): the refusals of a column that is not a
# number (constructions.py). Only these fixed words and a trusted column
# name go to the card, to local-failure.json and to the agent.
_COLUMN_REASON = re.compile(
    r"The (?:formula column|weight source) ([A-Za-z_][A-Za-z0-9_]{0,31}) is not "
    r"(?:a number column|numeric)(?:\. It is a text column\.)?")


def construction_reason(error: BaseException, columns: Any) -> str | None:
    """The reason of a refusal of a column that is not a number, for example
    "The formula column raw_weight is not a number column. It is a text
    column." The column must be in ``columns``, the trusted columns of the
    assembled dataset. Another error or another name gives None, and the
    caller keeps its general text."""
    match = _COLUMN_REASON.fullmatch(str(error).strip())
    try:
        trusted = match is not None and match.group(1) in columns
    except TypeError:
        trusted = False
    if not trusted:
        return None
    text = match.group(0)
    return text if text.endswith(".") else text + "."


def _render_reason(error: BaseException) -> str:
    """Return the fixed text of an adapter message, before the first colon.

    The text after the colon can name a model-written id, so it is dropped.
    A text outside the safe pattern gives a general reason."""
    reason = str(error).split(":", 1)[0].strip()
    return reason if _RENDER_REASON.fullmatch(reason) else "unsupported construction"


def run_submission(
    arguments: str | Mapping[str, Any],
    *,
    expected_variable: str,
    before: Mapping[str, Sequence[Any]],
    available_columns: Sequence[str] | set[str] | frozenset[str],
    expected_survey_id: str,
    expected_row_unit: str,
    expected_input_revision: Mapping[str, Any],
    expected_shared_payload_sha256: str,
    proposal_schema: Mapping[str, Any],
    approved_dependencies: Mapping[str, Mapping[str, Any]],
    checker_context: Mapping[str, Any],
    executor: Executor,
    questionnaire_documents: Mapping[str, int] | None = None,
    column_types: Mapping[str, str] | None = None,
    crosswalks: Mapping[str, list[dict[str, Any]]] | None = None,
    defensive_copy_before: bool = True,
    render_required: bool = True,
    labor_age_rule: bool = False,
    allowed_batch_variables: Sequence[str] | set[str] | frozenset[str] | None = None,
    deferred_dependencies: Sequence[str] | set[str] | frozenset[str] | None = None,
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
    household_period: Sequence[Any] | None = None,
) -> CheckedProposal:
    """Run one submission through the fixed validation-to-check sequence.

    CHANGED (2026-11-04, rotation panel): ``household_period`` goes to
    prepare_submission.

    CHANGED (2026-09-30, B1 run loop): ``labor_age_rule`` goes to
    prepare_submission.

    External executors receive the historical defensive snapshot by default.
    The trusted in-process interpreter may opt into read-only shared column
    views to avoid duplicating an entire assembled dataset in memory.
    """
    if not isinstance(before, Mapping):
        raise ProposalRuntimeError("before-columns must be a mapping")
    if not isinstance(expected_input_revision, Mapping):
        raise ProposalRuntimeError("expected_input_revision must be a trusted mapping")
    if (not isinstance(expected_shared_payload_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}",
                                expected_shared_payload_sha256)):
        raise ProposalRuntimeError(
            "expected_shared_payload_sha256 must be a trusted SHA-256"
        )
    if not isinstance(proposal_schema, Mapping):
        raise ProposalRuntimeError("proposal_schema must be a trusted mapping")
    if not isinstance(approved_dependencies, Mapping):
        raise ProposalRuntimeError("approved_dependencies must be a trusted mapping")
    if type(defensive_copy_before) is not bool:
        raise ProposalRuntimeError("defensive_copy_before must be boolean")
    before_snapshot = (
        copy.deepcopy(dict(before))
        if defensive_copy_before else dict(before)
    )
    input_revision = copy.deepcopy(dict(expected_input_revision))
    dependency_store = copy.deepcopy(dict(approved_dependencies))
    if available_columns is None or isinstance(available_columns, (str, bytes)):
        raise ProposalRuntimeError("available_columns must be a collection of column names")
    try:
        columns = frozenset(available_columns)
    except TypeError:
        raise ProposalRuntimeError(
            "available_columns must be a collection of column names"
        ) from None
    if not all(isinstance(name, str) and name for name in columns):
        raise ProposalRuntimeError("available_columns must contain column names")
    before_names = frozenset(before_snapshot)
    if before_names != columns:
        missing = sorted(columns - before_names)
        extra = sorted(before_names - columns)
        raise ProposalRuntimeError(
            "before-columns must exactly match the approved assembly inventory "
            f"(missing={missing}, extra={extra})"
        )
    if not isinstance(checker_context, Mapping):
        raise ProposalRuntimeError("checker_context must be a trusted mapping")
    context = copy.deepcopy(dict(checker_context))
    supplied_expected = context.get("expected_revision")
    if supplied_expected is not None and supplied_expected != input_revision:
        raise ProposalRuntimeError("checker expected_revision conflicts with the trusted input revision")
    if "actual_revision" not in context:
        raise ProposalRuntimeError("checker actual_revision is required before execution")
    if context["actual_revision"] != input_revision:
        raise ProposalRuntimeError("current assembly revision differs from the approved input revision")
    supplied_survey = context.get("expected_survey_id")
    if supplied_survey is not None and supplied_survey != expected_survey_id:
        raise ProposalRuntimeError("checker expected_survey_id conflicts with the trusted survey")
    supplied_dependencies = context.get("approved_dependencies")
    if supplied_dependencies is not None and supplied_dependencies != dependency_store:
        raise ProposalRuntimeError("checker approved_dependencies conflict with the trusted approval store")
    if "actual_dependency_revisions" in context:
        raise ProposalRuntimeError(
            "actual_dependency_revisions must come from the controlled executor"
        )

    prepared = prepare_submission(
        arguments,
        expected_variable=expected_variable,
        available_columns=columns,
        expected_survey_id=expected_survey_id,
        expected_row_unit=expected_row_unit,
        expected_input_revision=input_revision,
        expected_shared_payload_sha256=expected_shared_payload_sha256,
        proposal_schema=proposal_schema,
        approved_dependencies=dependency_store,
        questionnaire_documents=questionnaire_documents,
        column_types=column_types,
        crosswalks=crosswalks,
        render_required=render_required,
        labor_age_rule=labor_age_rule,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
        batch_proposals=batch_proposals,
        household_period=household_period,
    )
    execution = executor(prepared.rendered_block)
    if not isinstance(execution, ExecutionResult):
        raise ProposalRuntimeError("executor must return ExecutionResult")
    _revision(execution.result_revision, "executor result_revision")
    if not isinstance(execution.after, Mapping):
        raise ProposalRuntimeError("executor after-columns must be a mapping")
    approved_revisions = _dependency_revisions(
        dependency_store,
        expected_survey_id=expected_survey_id,
        expected_input_revision=input_revision,
    )
    execution_proposal = prepared.execution_proposal or prepared.proposal
    dependencies = frozenset(execution_proposal.get("dependencies", []))
    if not dependencies <= approved_revisions.keys():
        raise ProposalRuntimeError("proposal dependency has no trusted approval record")
    if not isinstance(execution.dependency_revisions, Mapping):
        raise ProposalRuntimeError("executor dependency_revisions must be a mapping")
    actual_revisions = dict(execution.dependency_revisions)
    if set(actual_revisions) != dependencies:
        raise ProposalRuntimeError(
            "executor dependency revisions must exactly match proposal dependencies"
        )
    for variable, revision in actual_revisions.items():
        _revision(revision, f"executor dependency {variable} revision")
    context["expected_revision"] = input_revision
    context["expected_shared_payload_sha256"] = \
        expected_shared_payload_sha256
    context["expected_survey_id"] = expected_survey_id
    context["approved_dependencies"] = dependency_store
    context["actual_dependency_revisions"] = actual_revisions
    # CHANGED (2026-10-02, lighter checks): the receipt of the submit step.
    # prepare_submission validated this proposal against this exact column
    # inventory, so the checker reuses that result for its proposal line and
    # does not validate a second time. The runtime always sets the key
    # itself, so a caller cannot supply a receipt. Approved plan of the
    # lighter checks (owner: "Ok"): "Keep one cheap per-card line 'the
    # proposal is well formed' that reuses the submit-time result".
    context["submission_receipt"] = checker_layer.submission_receipt(
        execution_proposal, columns)
    # CHANGED (2026-10-02, lighter checks, verifier round 1): an outside
    # executor gets the defensive snapshot (the default), and the checker
    # keeps its mapping replay for it. Only the trusted in-process executor
    # opts out with defensive_copy_before=False. The runtime always sets the
    # key itself, so a caller cannot turn the replay off through the context.
    context["outside_executor"] = defensive_copy_before

    report = checker_layer.check_result(
        expected_variable,
        before_snapshot,
        execution.after,
        proposal=execution_proposal,
        context=context,
    )
    report = copy.deepcopy(report)
    status = report.get("status")
    return CheckedProposal(
        prepared=prepared,
        execution=execution,
        report=report,
        checker_status=status,
        checker_report_revision=_canonical_revision(report),
        result_revision=execution.result_revision,
    )


def approve_result(
    checked: CheckedProposal,
    *,
    human_decision: str,
    review_acknowledged: bool = False,
    approval_scope: str,
) -> dict[str, Any]:
    """Return the exact approval-store record for an explicitly approved run."""
    if not isinstance(checked, CheckedProposal):
        raise PromotionError("Only a checked proposal can be approved")
    if human_decision != "approve":
        raise PromotionError("Explicit human approval is required")
    if _canonical_revision(checked.prepared.proposal) != checked.prepared.proposal_revision:
        raise PromotionError("Proposal changed after validation")
    if _canonical_revision(checked.report) != checked.checker_report_revision:
        raise PromotionError("Checker report changed after validation")
    if checked.execution.result_revision != checked.result_revision:
        raise PromotionError("Executor result revision changed after validation")
    status = checked.checker_status
    if checked.report.get("status") != status:
        raise PromotionError("Checker status changed after validation")
    if status in {"fail", "blocked"}:
        raise PromotionError(f"A {status} checker result cannot be approved")
    if status not in {"pass", "review"}:
        raise PromotionError("Checker returned an unknown status")
    if status == "review" and review_acknowledged is not True:
        raise PromotionError("Review findings require explicit human acknowledgement")
    if approval_scope not in APPROVAL_SCOPES:
        raise PromotionError("Approval scope is not supported")
    proposal = checked.prepared.proposal
    return copy.deepcopy({
        "variable": proposal["variable"],
        "proposal_revision": checked.prepared.proposal_revision,
        "checker_report_revision": checked.checker_report_revision,
        "checker_status": status,
        "review_acknowledged": status == "review",
        "identity": {
            "survey_id": proposal["survey_id"],
            "input_revision": proposal["input_revision"],
            "shared_payload_sha256": _revision(
                proposal["shared_payload_sha256"],
                "proposal shared_payload_sha256",
            ),
            "result_revision": _revision(
                checked.execution.result_revision, "executor result_revision"
            ),
            "approval_scope": approval_scope,
        },
    })
