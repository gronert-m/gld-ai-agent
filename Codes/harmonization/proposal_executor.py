"""Execute a validated ``lstatus`` proposal without running model-written code.

The model proposal is data: this module interprets only the small, frozen
construction language accepted by ``output_lstatus.json``.  It never evaluates
Python text, Stata text, or an expression supplied as source code.

``execute_lstatus`` is the controller-facing API.  It returns the ordinary
``proposal_runtime.ExecutionResult`` needed by the checker together with a
JSON-safe display summary for the console.  ``LstatusRuntimeExecutor`` adapts
that API to the current runtime callback while retaining the summary for the
review screen.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from numbers import Real
from typing import Any, Mapping, Optional, Sequence

try:
    from . import checker_layer, proposal_runtime, schema_catalog
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import checker_layer
    import proposal_runtime
    import schema_catalog


# The checker owns the condition states and the route walk. Sharing them
# keeps the executor and the checker on the same rule for the same rows.
_UNKNOWN = checker_layer.UNKNOWN
_NOT_APPLICABLE = checker_layer.NOT_APPLICABLE
_LABELS = {
    1: "Employed",
    2: "Unemployed",
    3: "Outside the labor force",
}
# Question-state counts from the shared route walk. The walk also counts
# the unresolved and no-true-route rows, which the display already holds.
_ROUTE_STATE_DISPLAY = (
    "applicable_missing_rows",
    "structural_skip_rows",
    "unresolved_applicability_rows",
    "later_route_rows",
)
_SUPPORTED_STRATEGIES = {
    "verified_gld_variable_retained",
    "direct_copy",
    "recode_or_standardize",
    "multi_question_construction",
}


class ProposalExecutionError(ValueError):
    """The validated proposal cannot be executed against the supplied columns."""


@dataclass(frozen=True)
class LstatusExecution:
    """Controlled result plus the aggregate-only data needed by the console."""

    result: proposal_runtime.ExecutionResult
    display: Mapping[str, Any]


def _equal(left: Any, right: Any) -> bool:
    return checker_layer.equal(left, right)


def _missing(value: Any) -> bool:
    return checker_layer.missing(value)


def _has(value: Any, options: Sequence[Any]) -> bool:
    return any(_equal(value, option) for option in options)


def _json_scalar(value: Any) -> Any:
    """Normalize a result scalar for stable JSON hashing and display."""
    if _missing(value):
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Real):
        number = float(value)
        if not math.isfinite(number):
            raise ProposalExecutionError("The lstatus result contains a non-finite number")
        return int(number) if number.is_integer() else number
    if isinstance(value, str):
        return value
    raise ProposalExecutionError(
        "The lstatus result contains a value that is not a JSON scalar"
    )


def _result_revision(values: Sequence[Any]) -> str:
    """Fingerprint the result without building a second respondent-sized list.

    The byte stream deliberately matches the former canonical JSON document,
    ``{"values":[...],"variable":"lstatus"}``.  Existing revisions therefore
    keep their meaning while a large result now needs only one scalar-sized
    temporary allocation at a time.
    """
    digest = hashlib.sha256()
    digest.update(b'{"values":[')
    for index, value in enumerate(values):
        if index:
            digest.update(b",")
        encoded = json.dumps(
            _json_scalar(value),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        digest.update(encoded)
    digest.update(b'],"variable":"lstatus"}')
    return digest.hexdigest()


def _prepare_columns(
    columns: Mapping[str, Sequence[Any]],
    *,
    label: str,
    copy_inputs: bool,
) -> dict[str, Sequence[Any]]:
    if not isinstance(columns, Mapping):
        raise ProposalExecutionError(f"{label} must be a mapping of columns")
    if type(copy_inputs) is not bool:
        raise ProposalExecutionError("copy_inputs must be boolean")
    prepared: dict[str, Sequence[Any]] = {}
    expected_length: Optional[int] = None
    for name, values in columns.items():
        if not isinstance(name, str) or not name:
            raise ProposalExecutionError(f"{label} contains an invalid column name")
        if isinstance(values, (str, bytes)):
            raise ProposalExecutionError(f"{label} column {name} is not a sequence")
        try:
            column = copy.deepcopy(list(values)) if copy_inputs else values
            length = len(column)
        except TypeError:
            raise ProposalExecutionError(
                f"{label} column {name} is not a sequence"
            ) from None
        if expected_length is None:
            expected_length = length
        elif length != expected_length:
            raise ProposalExecutionError(f"{label} columns have different row counts")
        prepared[name] = column
    return prepared


def _copy_columns(
    columns: Mapping[str, Sequence[Any]], *, label: str
) -> dict[str, Sequence[Any]]:
    """Compatibility wrapper for the defensive public default."""
    return _prepare_columns(columns, label=label, copy_inputs=True)


def _row_count(*column_sets: Mapping[str, Sequence[Any]]) -> int:
    lengths = {len(column) for columns in column_sets for column in columns.values()}
    if len(lengths) > 1:
        raise ProposalExecutionError("Input and dependency columns have different row counts")
    return next(iter(lengths), 0)


def _lossless_numeric(value: Any) -> int | float:
    if isinstance(value, bool):
        raise ProposalExecutionError("Boolean source value cannot be converted to lstatus")
    try:
        number = Decimal(str(value).strip())
    except (AttributeError, InvalidOperation):
        raise ProposalExecutionError(
            "A nonmissing source value cannot be converted losslessly to numeric lstatus"
        ) from None
    if not number.is_finite():
        raise ProposalExecutionError(
            "A nonmissing source value cannot be converted losslessly to numeric lstatus"
        )
    return int(number) if number == number.to_integral_value() else float(number)


class _Interpreter:
    """Evaluate the schema's restricted conditions with three-valued logic."""

    def __init__(
        self,
        proposal: Mapping[str, Any],
        before: Mapping[str, Sequence[Any]],
        dependencies: Mapping[str, Sequence[Any]],
    ) -> None:
        self.proposal = proposal
        self.before = before
        self.dependencies = dependencies
        self.sources = {item["id"]: item for item in proposal.get("sources", [])}
        self.questions = {item["id"]: item for item in proposal.get("questions", [])}
        self.bindings = {
            item["question_id"]: item for item in proposal.get("bindings", [])
        }
        self.question_stack: set[str] = set()
        self._memo_row: Optional[int] = None
        self._memo: dict[str, Any] = {}

    def source_value(self, source_id: str, row: int) -> Any:
        source = self.sources.get(source_id)
        if source is None:
            return _UNKNOWN
        columns = self.dependencies if source.get("kind") == "derived_source" else self.before
        if source_id not in columns:
            return _UNKNOWN
        value = columns[source_id][row]
        if _has(value, source.get("missing_codes", [])):
            return None
        return value

    def input_value(self, reference: Mapping[str, Any], row: int) -> Any:
        if "source_id" in reference:
            return self.source_value(reference["source_id"], row)
        if "gld_variable" in reference:
            column = self.dependencies.get(reference["gld_variable"])
            return _UNKNOWN if column is None else column[row]
        if "question_id" not in reference:
            return _UNKNOWN
        question_id = reference["question_id"]
        if self.question_stack:
            return self._question_value(question_id, row)
        # A top-level value does not depend on the call path, so one row
        # keeps it. The route walk and its diagnostics then read it once.
        if self._memo_row != row:
            self._memo_row, self._memo = row, {}
        if question_id not in self._memo:
            self._memo[question_id] = self._question_value(question_id, row)
        return self._memo[question_id]

    def _question_value(self, question_id: str, row: int) -> Any:
        question = self.questions.get(question_id)
        binding = self.bindings.get(question_id)
        if question is None or binding is None or binding.get("status") != "matched":
            return _UNKNOWN
        if question_id in self.question_stack:
            return _UNKNOWN
        self.question_stack.add(question_id)
        try:
            applicable = self.condition(
                question.get("applies_if"), row, applicability=True
            )
        finally:
            self.question_stack.remove(question_id)
        if applicable is None:
            return _UNKNOWN
        if applicable is False or applicable is _NOT_APPLICABLE:
            # A skipped question is not the same thing as an applicable
            # question with a missing response.  Keep that distinction so an
            # explicit ``question == null`` test cannot classify someone who
            # was never asked the question.
            return _NOT_APPLICABLE

        source_ids = binding.get("source_ids", [])
        code_map = binding.get("code_map", [])
        if not code_map:
            if len(source_ids) != 1:
                return _UNKNOWN
            return self.source_value(source_ids[0], row)

        found: list[Any] = []
        saw_nonmissing = False
        for source_id in source_ids:
            value = self.source_value(source_id, row)
            if value is _UNKNOWN:
                return _UNKNOWN
            if _missing(value):
                continue
            saw_nonmissing = True
            matches = [
                item["question_code"]
                for item in code_map
                if item["source_id"] == source_id
                and _has(value, item["stored_codes"])
            ]
            if not matches:
                return _UNKNOWN
            found.extend(matches)
        if question.get("response_type") == "multiple_choice":
            return found if saw_nonmissing else None
        if not saw_nonmissing:
            return None
        return found[0] if len(found) == 1 else _UNKNOWN

    def condition(
        self, condition: Any, row: int, applicability: bool = False
    ) -> Any:
        """Evaluate a condition with distinct unknown and not-applicable states.

        ``_NOT_APPLICABLE`` is false for route selection, but it is preserved
        through negation.  That lets an alternate questionnaire form fall
        through to its own route without turning ``not(skipped question)``
        into positive evidence.

        When ``applicability`` is true, the condition is a question's
        ``applies_if``.  There, a skipped question has no answer, and
        ``checker_layer.absent_answer`` gives the value of the test.
        """
        if not isinstance(condition, Mapping):
            return None
        if condition.get("always") is True:
            return True
        if condition.get("unresolved") is True:
            return None
        for key in ("all", "any"):
            if key in condition:
                values = [
                    self.condition(child, row, applicability)
                    for child in condition[key]
                ]
                if key == "all":
                    if False in values:
                        return False
                    if any(value is _NOT_APPLICABLE for value in values):
                        return _NOT_APPLICABLE
                    return None if None in values else True
                if True in values:
                    return True
                if None in values:
                    return None
                return (
                    _NOT_APPLICABLE
                    if any(value is _NOT_APPLICABLE for value in values)
                    else False
                )
        if "not" in condition:
            value = self.condition(condition["not"], row, applicability)
            if value is _NOT_APPLICABLE:
                return _NOT_APPLICABLE
            return None if value is None else not value

        left = self.input_value(
            condition.get("input", condition.get("left", {})), row
        )
        right = (
            self.input_value(condition["right"], row)
            if "right" in condition
            else condition.get("value")
        )
        if left is _UNKNOWN or right is _UNKNOWN:
            return None
        if left is _NOT_APPLICABLE or right is _NOT_APPLICABLE:
            if applicability:
                return checker_layer.absent_answer(condition)
            return _NOT_APPLICABLE
        operator = condition.get("operator")
        literal_null = "value" in condition and condition["value"] is None
        if operator in {"eq", "ne"}:
            if literal_null:
                state = _missing(left)
                return state if operator == "eq" else not state
            if _missing(left) or _missing(right):
                return None
            state = _equal(left, right)
            return state if operator == "eq" else not state
        if _missing(left) or _missing(right):
            return None
        if operator in {"in", "not_in"}:
            state = _has(left, right)
            return state if operator == "in" else not state
        if operator in {"contains_any", "contains_all"}:
            if not isinstance(left, (list, tuple, set)):
                return None
            hits = [_has(value, left) for value in right]
            return any(hits) if operator == "contains_any" else all(hits)
        if not checker_layer.numeric(left) or not checker_layer.numeric(right):
            return None
        return {
            "lt": left < right,
            "le": left <= right,
            "gt": left > right,
            "ge": left >= right,
        }.get(operator)


def _build_display(
    values: Sequence[Any],
    *,
    revision: str,
    strategy: Optional[str],
    out_of_scope_rows: int,
    scope_unknown_rows: int,
    route_counts: Sequence[int],
    routes: Sequence[Mapping[str, Any]],
    unresolved_route_rows: int,
    no_true_route_rows: int,
    unmapped_rows: int,
    labor_age_gate_status: str,
    labor_age_rows_set_missing: int,
    route_states: Optional[Mapping[str, int]] = None,
) -> dict[str, Any]:
    total = len(values)

    def aggregate(value: Optional[int], label: str) -> dict[str, Any]:
        count = sum(
            _missing(item) if value is None else _equal(item, value)
            for item in values
        )
        return {
            "value": value,
            "label": label,
            "count": count,
            "percent": round(100 * count / total, 6) if total else 0.0,
        }

    categories = [aggregate(value, label) for value, label in _LABELS.items()]
    categories.append(aggregate(None, "Missing or unresolved"))
    known = sum(item["count"] for item in categories)
    if known < total:
        categories.append({
            "value": "other",
            "label": "Outside the canonical 1/2/3 domain",
            "count": total - known,
            "percent": round(100 * (total - known) / total, 6) if total else 0.0,
        })

    route_rows = []
    for index, count in enumerate(route_counts):
        route = routes[index]
        route_rows.append({
            "index": index + 1,
            "assigned_value": route["assign"]["value"],
            "label": _LABELS.get(route["assign"]["value"], "Other"),
            "count": count,
            "explanation": route.get("explanation", ""),
        })
    return {
        "variable": "lstatus",
        "strategy": strategy,
        "total_rows": total,
        "categories": categories,
        "out_of_scope_rows": out_of_scope_rows,
        "scope_unknown_rows": scope_unknown_rows,
        "route_counts": route_rows,
        "unresolved_route_rows": unresolved_route_rows,
        "no_true_route_rows": no_true_route_rows,
        "unmapped_rows": unmapped_rows,
        **{
            name: int((route_states or {}).get(name, 0))
            for name in _ROUTE_STATE_DISPLAY
        },
        "labor_age_gate": {
            "status": labor_age_gate_status,
            "rows_set_missing": labor_age_rows_set_missing,
        },
        "result_revision": revision,
    }


def execute_lstatus(
    proposal: Mapping[str, Any],
    before: Mapping[str, Sequence[Any]],
    *,
    dependency_columns: Optional[Mapping[str, Sequence[Any]]] = None,
    dependency_revisions: Optional[Mapping[str, str]] = None,
    copy_inputs: bool = True,
) -> LstatusExecution:
    """Execute one schema-valid lstatus proposal over trusted in-memory columns.

    Provided-source fallback is executed only when the proposal explicitly uses
    that source through direct copy, recoding, or an ordered route.  Merely
    listing a provided comparator never turns it into an implicit fallback.
    """
    if not isinstance(proposal, Mapping):
        raise ProposalExecutionError("proposal must be a mapping")
    proposal_copy = copy.deepcopy(dict(proposal))
    if proposal_copy.get("variable") != "lstatus":
        raise ProposalExecutionError("The restricted executor accepts only lstatus")

    base_columns = _prepare_columns(
        before, label="before", copy_inputs=copy_inputs
    )
    dependency_values = _prepare_columns(
        dependency_columns or {}, label="dependency_columns",
        copy_inputs=copy_inputs,
    )
    overlap = set(base_columns) & set(dependency_values)
    if overlap:
        raise ProposalExecutionError(
            "Dependency columns collide with assembled columns: "
            + ", ".join(sorted(overlap))
        )
    row_count = _row_count(base_columns, dependency_values)
    revisions = dict(dependency_revisions or {})
    expected_dependencies = set(proposal_copy.get("dependencies", []))
    if set(dependency_values) != expected_dependencies:
        raise ProposalExecutionError(
            "Materialized dependency columns must exactly match proposal dependencies"
        )
    if set(revisions) != expected_dependencies:
        raise ProposalExecutionError(
            "Dependency revisions must exactly match proposal dependencies"
        )
    for variable, revision in revisions.items():
        if not isinstance(revision, str) or len(revision) != 64 or any(
            character not in "0123456789abcdef" for character in revision
        ):
            raise ProposalExecutionError(
                f"Dependency revision for {variable} is not a lowercase SHA-256"
            )

    try:
        schema_catalog.validate_proposal(
            proposal_copy, available_columns=set(base_columns)
        )
    except Exception as error:
        raise ProposalExecutionError(
            f"The lstatus proposal failed local validation ({type(error).__name__})"
        ) from error

    # ``base_columns`` is already a defensive copy for the public default.  In
    # the trusted in-process path it contains read-only views.  Either way,
    # unchanged columns can be shared; only new outputs and preservation
    # aliases need new storage.
    after = dict(base_columns)
    after.update(dependency_values)
    for item in proposal_copy.get("preserve_and_compare", {}).get(
        "preserved_names", []
    ):
        source_id, alias = item["source_id"], item["name"]
        if source_id not in base_columns:
            raise ProposalExecutionError(
                f"Provided source {source_id} is unavailable for preservation"
            )
        if alias in after:
            raise ProposalExecutionError(f"Preservation alias already exists: {alias}")
        after[alias] = copy.deepcopy(list(base_columns[source_id]))

    interpreter = _Interpreter(proposal_copy, base_columns, dependency_values)
    construction = proposal_copy.get("construction")
    strategy = construction.get("strategy") if construction else None
    if strategy is not None and strategy not in _SUPPORTED_STRATEGIES:
        raise ProposalExecutionError(
            f"Unsupported lstatus construction strategy: {strategy}"
        )
    preserved_target = any(
        item["source_id"] == "lstatus"
        for item in proposal_copy.get("preserve_and_compare", {}).get(
            "preserved_names", []
        )
    )
    if (
        "lstatus" in base_columns
        and strategy != "verified_gld_variable_retained"
        and not preserved_target
    ):
        raise ProposalExecutionError(
            "An existing lstatus input must be preserved under an approved alias"
        )

    values: list[Any] = [None] * row_count
    routes = construction.get("routes", []) if construction else []
    route_counts = [0] * len(routes)
    route_walk = checker_layer.RouteDiagnostics(
        routes, proposal_copy.get("questions", [])
    )
    out_of_scope_rows = scope_unknown_rows = 0
    unresolved_route_rows = no_true_route_rows = unmapped_rows = 0
    scope = proposal_copy.get("scope", {}).get("applies_if", {"always": True})

    for row in range(row_count):
        applicable = interpreter.condition(scope, row)
        if applicable is False or applicable is _NOT_APPLICABLE:
            out_of_scope_rows += 1
            continue
        if applicable is None:
            scope_unknown_rows += 1
            continue
        if construction is None:
            continue

        if strategy in {"verified_gld_variable_retained", "direct_copy"}:
            value = interpreter.source_value(construction["source_id"], row)
            if value is _UNKNOWN:
                raise ProposalExecutionError("The selected lstatus source is unavailable")
            if _missing(value):
                continue
            conversion = construction.get("conversion", "identity")
            values[row] = (
                _lossless_numeric(value)
                if conversion == "lossless_numeric"
                else copy.deepcopy(value)
            )
            continue

        if strategy == "recode_or_standardize":
            value = interpreter.source_value(construction["source_id"], row)
            if value is _UNKNOWN:
                raise ProposalExecutionError("The selected lstatus source is unavailable")
            if _missing(value):
                continue
            matches = [
                item["target"]
                for item in construction["mapping"]
                if _has(value, item["source_codes"])
            ]
            if len(matches) > 1:
                raise ProposalExecutionError(
                    "One source value matches more than one lstatus recode row"
                )
            if matches:
                values[row] = copy.deepcopy(matches[0])
            else:
                unmapped_rows += 1
            continue

        # The shared walk stops at the first true or unknown route. A route
        # that only tests a skipped question does not stop it.
        index, outcome = route_walk.walk(interpreter, row)
        if outcome == "assigned":
            values[row] = copy.deepcopy(
                route_walk.routes[index]["assign"]["value"]
            )
            route_counts[index] += 1
        elif outcome == "unknown":
            unresolved_route_rows += 1
        else:
            no_true_route_rows += 1

    # The official lstatus template applies the labor-age rule after its main
    # construction.  Reproduce that rule only when both inputs are approved,
    # materialized dependencies.  Raw same-named assembly columns are never
    # silently treated as approved GLD outputs.
    labor_age_gate_status = "pending_dependencies"
    labor_age_rows_set_missing = 0
    if {"age", "minlaborage"} <= set(dependency_values):
        labor_age_gate_status = "applied"
        ages = dependency_values["age"]
        minimum_ages = dependency_values["minlaborage"]
        for row, (age, minimum_age) in enumerate(zip(ages, minimum_ages)):
            if (_missing(values[row]) or _missing(age) or _missing(minimum_age)
                    or not checker_layer.numeric(age)
                    or not checker_layer.numeric(minimum_age)):
                continue
            if age < minimum_age:
                values[row] = None
                labor_age_rows_set_missing += 1

    revision = _result_revision(values)
    after["lstatus"] = values
    result = proposal_runtime.ExecutionResult(
        after=after,
        result_revision=revision,
        dependency_revisions=revisions,
    )
    display = _build_display(
        values,
        revision=revision,
        strategy=strategy,
        out_of_scope_rows=out_of_scope_rows,
        scope_unknown_rows=scope_unknown_rows,
        route_counts=route_counts,
        routes=routes,
        unresolved_route_rows=unresolved_route_rows,
        no_true_route_rows=no_true_route_rows,
        unmapped_rows=unmapped_rows,
        labor_age_gate_status=labor_age_gate_status,
        labor_age_rows_set_missing=labor_age_rows_set_missing,
        route_states=route_walk.counts,
    )
    return LstatusExecution(result=result, display=display)


class LstatusRuntimeExecutor:
    """Adapt ``execute_lstatus`` to ``proposal_runtime.run_submission``.

    The runtime passes the locally rendered template block to every executor.
    This adapter intentionally does not interpret or execute that text; it uses
    only the validated proposal captured at construction time.
    """

    def __init__(
        self,
        proposal: Mapping[str, Any],
        before: Mapping[str, Sequence[Any]],
        *,
        dependency_columns: Optional[Mapping[str, Sequence[Any]]] = None,
        dependency_revisions: Optional[Mapping[str, str]] = None,
        copy_inputs: bool = True,
    ) -> None:
        self._proposal = copy.deepcopy(dict(proposal))
        self._before = _prepare_columns(
            before, label="before", copy_inputs=copy_inputs
        )
        self._dependency_columns = _prepare_columns(
            dependency_columns or {}, label="dependency_columns",
            copy_inputs=copy_inputs,
        )
        self._dependency_revisions = copy.deepcopy(dict(dependency_revisions or {}))
        self.last_execution: Optional[LstatusExecution] = None

    def __call__(self, rendered_block: str) -> proposal_runtime.ExecutionResult:
        if not isinstance(rendered_block, str):
            raise ProposalExecutionError("The trusted rendered block must be text")
        self.last_execution = execute_lstatus(
            self._proposal,
            self._before,
            dependency_columns=self._dependency_columns,
            dependency_revisions=self._dependency_revisions,
            copy_inputs=False,
        )
        return self.last_execution.result
