"""Execute a validated proposal without running model-written code.

The model proposal is data: this module interprets only the small, frozen
construction language accepted by the output schemas.  It never evaluates
Python text, Stata text, or an expression supplied as source code.

``execute_lstatus`` is the controller-facing API of the labor-status run.  It
returns the ordinary ``proposal_runtime.ExecutionResult`` needed by the
checker together with a JSON-safe display summary for the console.
``LstatusRuntimeExecutor`` adapts that API to the current runtime callback
while retaining the summary for the review screen.

CHANGED (2026-09-30, GEO section run): ``execute_variable`` executes a
proposal of any active variable. It sends ``lstatus`` to ``execute_lstatus``
without a change. For another variable it runs a retained GLD column, a
direct copy, a recode and a fixed value. Each copy follows the run-time rules
of the Stata template, so the Stata block writes the same result. The
labor-age gate runs for lstatus only. ``result_summary`` gives the
aggregate summary of the result, and ``VariableRuntimeExecutor`` is the
runtime adapter.
"""
from __future__ import annotations

import array
import copy
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re
from numbers import Real
import threading
from typing import Any, Mapping, Optional, Sequence

try:
    from . import checker_layer, constructions, proposal_runtime, schema_catalog
    from . import route_chain
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import checker_layer
    import constructions
    import proposal_runtime
    import route_chain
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


def _json_scalar(value: Any, variable: str = "lstatus") -> Any:
    """Normalize a result scalar for stable JSON hashing and display."""
    if _missing(value):
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Real):
        number = float(value)
        if not math.isfinite(number):
            raise ProposalExecutionError(
                f"The {variable} result contains a non-finite number")
        return int(number) if number.is_integer() else number
    if isinstance(value, str):
        return value
    raise ProposalExecutionError(
        f"The {variable} result contains a value that is not a JSON scalar"
    )


def _result_revision(values: Sequence[Any], variable: str = "lstatus") -> str:
    """Fingerprint the result without building a second respondent-sized list.

    The byte stream deliberately matches the former canonical JSON document,
    ``{"values":[...],"variable":"lstatus"}``.  Existing revisions therefore
    keep their meaning while a large result needs only one chunk of scalars
    (at most ``_REVISION_CHUNK`` values) at a time.

    CHANGED (2026-09-30, GEO section run): the stream ends with the name of
    the result variable. For lstatus the bytes are the same as before.
    """
    # CHANGED (2026-11-20, result fingerprint speed): a plain int, float or
    # str skips _json_scalar, and one C encoder call writes a chunk of
    # _REVISION_CHUNK values. The bytes are the same as one json.dumps call
    # for each value. An int goes through float, as in _json_scalar. Every
    # other type still goes through _json_scalar. The tests keep a copy of the
    # former function and compare the two digests.
    digest = hashlib.sha256()
    digest.update(b'{"values":[')
    encode = json.JSONEncoder(ensure_ascii=False, allow_nan=False,
                              separators=(",", ":")).encode
    chunk: list[Any] = []
    first = True
    for value in values:
        kind = type(value)
        if kind is int:
            value = int(float(value))
        elif kind is float:
            if value != value:
                value = None
            elif not math.isfinite(value):
                raise ProposalExecutionError(
                    f"The {variable} result contains a non-finite number")
            elif value.is_integer():
                value = int(value)
        elif kind is str:
            if not value.strip():
                value = None
        elif value is not None:
            value = _json_scalar(value, variable)
        chunk.append(value)
        if len(chunk) >= _REVISION_CHUNK:
            text = encode(chunk)[1:-1]
            digest.update((text if first else "," + text).encode("utf-8"))
            first = False
            chunk.clear()
    if chunk:
        text = encode(chunk)[1:-1]
        digest.update((text if first else "," + text).encode("utf-8"))
    digest.update(b'],"variable":' + json.dumps(variable).encode("utf-8") + b'}')
    return digest.hexdigest()


_REVISION_CHUNK = 65_536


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


def columns_for_block(
    before: Mapping[str, Sequence[Any]],
    approved_columns: Optional[Mapping[str, Sequence[Any]]],
    *,
    dependency_columns: Optional[Mapping[str, Sequence[Any]]] = None,
) -> Mapping[str, Sequence[Any]]:
    """The columns that the block of a later variable reads.

    Added (2026-10-01, B1 run loop, verifier round 1). Spec R5: "Apply the
    fixed lines of the GLD template blocks ... in Python too, so that Python
    and Stata give the same rows." The do-file runs the blocks in template
    order. An earlier block keeps a raw column under its preserved name and
    gives the GLD result the name of its variable, for example `clonevar
    age_orig = age`, `drop age` and `rename ... age`. So a later block reads
    the approved age, not the raw column age. Here each approved column
    that has the name of an assembled column takes the place of that column.
    The names stay the names of the assembly, so the inventory check of the
    runtime holds. The function makes a new mapping and does not change
    ``before``. A name that is not an assembled column is not added.

    CHANGED (2026-10-01, B1 run loop, verifier round 2): a declared
    dependency (``dependency_columns``) takes the place of the assembled
    column with its name too. Spec R5: "The fill may then declare a
    dependency on them". In the do-file the later block reads the GLD result
    under that name, as for an approved column."""
    trusted = {**(approved_columns or {}), **(dependency_columns or {})}
    replaced = {name: column for name, column in trusted.items()
                if name in before}
    if not replaced:
        return before
    return {**before, **replaced}


def _approved_inputs(
    approved_columns: Optional[Mapping[str, Sequence[Any]]],
    base_columns: Mapping[str, Sequence[Any]],
    dependency_values: Mapping[str, Sequence[Any]],
    variable: str,
    *,
    copy_inputs: bool,
) -> tuple[dict[str, Sequence[Any]], dict[str, Sequence[Any]]]:
    """The trusted approved GLD columns of the run, outside the declared
    dependencies.

    Added (2026-09-30, B1 run loop). Spec R5: "Give the checker the approved
    columns that its checks read (lstatus, age, the partner of a pair) as
    trusted context". The first mapping holds every approved column; it is
    an input of the fixed template lines. The second holds the columns that
    go into ``after``. A name that is also an assembled column stays out of
    ``after`` when its values equal the assembled column. When the values
    differ, the executor refuses the card, because a raw column and an
    approved result with one name cannot both hold.

    CHANGED (2026-10-01, B1 run loop, verifier round 1): the run gives
    ``before`` from columns_for_block(), so in the run an approved column and
    the assembled column with its name are equal. The refusal stays for a
    caller that gives the raw column."""
    approved = _prepare_columns(approved_columns or {}, label="approved_columns",
                                copy_inputs=copy_inputs)
    if variable in approved:
        raise ProposalExecutionError(
            f"The approved columns cannot hold the result {variable} itself")
    both = sorted(set(approved) & set(dependency_values))
    if both:
        raise ProposalExecutionError(
            "An approved column is also a declared dependency: " + ", ".join(both))
    extra: dict[str, Sequence[Any]] = {}
    for name, column in approved.items():
        if name not in base_columns:
            extra[name] = column
            continue
        assembled = base_columns[name]
        if len(assembled) != len(column) or any(
                not _equal(left, right) for left, right in zip(assembled, column)):
            raise ProposalExecutionError(
                f"The approved {name} differs from the assembled column {name}")
    return approved, extra


def _refuse_dependency_overlap(
    base_columns: Mapping[str, Sequence[Any]],
    dependency_values: Mapping[str, Sequence[Any]],
) -> None:
    """Refuse a declared dependency whose name is an assembled column with
    other values.

    Added (2026-10-01, B1 run loop, verifier round 2). Spec R5: "The fill may
    then declare a dependency on them". The run gives ``before`` from
    columns_for_block(), so the assembled column with the name of a declared
    dependency holds the approved result, and the two are equal. A raw
    column with other values is still refused, because a raw column and a
    GLD result with one name cannot both hold."""
    collide = sorted(
        name for name in set(base_columns) & set(dependency_values)
        if len(base_columns[name]) != len(dependency_values[name]) or any(
            not _equal(left, right)
            for left, right in zip(base_columns[name], dependency_values[name])))
    if collide:
        raise ProposalExecutionError(
            "Dependency columns collide with assembled columns: "
            + ", ".join(collide)
        )


def _apply_fixed_rules(
    variable: str,
    values: Sequence[Any],
    columns: Mapping[str, Sequence[Any]],
    *,
    cleared_rows: Optional[list] = None,
    filled_rows: Optional[list] = None,
) -> tuple[list[Any], int, tuple]:
    """The fixed template lines of one variable, with trusted inputs only.

    Added (2026-09-30, B1 run loop). Spec R5: "Apply the fixed lines of the
    GLD template blocks, for example `replace empstat = . if lstatus != 1`,
    in Python too, so that Python and Stata give the same rows." A rule
    whose input is not given stays pending, and the values do not change.

    CHANGED (2026-10-04, the route table after the template lines):
    ``cleared_rows`` gets the rows that each line cleared
    (checker_layer.apply_fixed_rules).

    CHANGED (2026-10-08, the education-age rule): the rules are
    template_adapter.final_rules, so the rule of the section "Correction min
    age" follows the fixed lines of the block, as in the do-file. The
    checker replay applies the same rules.

    CHANGED (2026-11-14, lstatus residual): ``filled_rows`` gets the rows
    that the residual of lstatus filled with 3."""
    try:
        try:
            from . import template_adapter  # noqa: PLC0415
        except ImportError:
            import template_adapter  # noqa: PLC0415
        return checker_layer.apply_fixed_rules(
            variable, values, template_adapter.final_rules(variable), columns,
            cleared_rows=cleared_rows, filled_rows=filled_rows)
    except ValueError as error:
        raise ProposalExecutionError(
            f"The fixed lines of the {variable} block cannot run "
            f"({type(error).__name__})") from None


# CHANGED (2026-10-08, the education-age rule): the display key of the rule:
# its status ("applied" or "pending_dependencies") and the people that it
# took out of the universe. Only a variable of the rule has it.
EDUCATION_AGE_GATE = "education_age_gate"


def _education_age_rows(
    variable: str,
    row_count: int,
    trusted: Mapping[str, Sequence[Any]],
) -> tuple[Optional[str], Optional[list[bool]]]:
    """The status of the education-age rule of one variable, and the rows
    that it clears when it applies.

    Added (2026-10-08, the education-age rule). The template clears the
    variables of the section "Correction min age" when `age < ed_mod_age &
    !missing(age)` (template_adapter.education_age_rules). The rule reads
    the approved age and ed_mod_age only (``trusted``), never a raw column.
    It gives (None, None) for a variable outside the rule,
    ("pending_dependencies", None) when an input is not approved, and
    ("applied", rows) else. Owner report, 2026-10-08: "i already stipulated
    in edmodage that the minimum age is... but still calcuates for all"."""
    try:
        try:
            from . import template_adapter  # noqa: PLC0415
        except ImportError:
            import template_adapter  # noqa: PLC0415
        rules = template_adapter.education_age_rules(variable)
    except ValueError as error:
        raise ProposalExecutionError(
            f"The education-age rule of {variable} cannot run "
            f"({type(error).__name__})") from None
    if not rules:
        return None, None
    names = schema_catalog.EDUCATION_AGE_INPUTS
    if any(name not in trusted for name in names):
        return "pending_dependencies", None
    age, minimum = (trusted[name] for name in names)
    if len(age) != row_count or len(minimum) != row_count:
        raise ProposalExecutionError(
            f"An input of the education-age rule of {variable} has another row "
            "count")
    try:
        return "applied", [checker_layer.education_age_clears(age[row], minimum[row])
                           for row in range(row_count)]
    except ValueError as error:
        raise ProposalExecutionError(
            f"The education-age rule of {variable} cannot run "
            f"({type(error).__name__})") from None


def _template_cleared(
    cleared_rows: Sequence[tuple[tuple, Sequence[int]]],
    chosen: Sequence[Optional[int]],
    route_counts: list[int],
) -> list[dict[str, Any]]:
    """The people that the fixed template lines cleared after a route.

    Added (2026-10-04, the route table after the template lines). Each
    route count loses the people that a line cleared, so the route table
    counts each route after the template lines, as NUMBERS does. The return
    value holds one count for each line that cleared people, in template
    order: {"rule": the rule of template_adapter.fixed_rules, "rows": N}.
    ``chosen`` gives the index of the route of each row, or None."""
    found: list[dict[str, Any]] = []
    for rule, rows in cleared_rows:
        for row in rows:
            if chosen[row] is not None:
                route_counts[chosen[row]] -= 1
        if rows:
            found.append({"rule": list(rule), "rows": len(rows)})
    return found


def _head_rule_rows(
    before: Sequence[Any],
    after: Sequence[Any],
    chosen: list[Optional[int]],
    missed: Sequence[Optional[str]],
    route_counts: list[int],
) -> Optional[dict[str, int]]:
    """The people whose relationharm code the head rule changed after a
    route, or None when the rule changed nobody.

    Added (2026-10-04, the route table after the head rule). The check of
    the D2a move found that the route table of a relationharm route card
    counted the codes before the head rule, but NUMBERS counts them after
    it. Each route count loses the people whose code the rule changed, as
    for the template lines (_template_cleared). The return value holds the
    counts of checker_layer.HEAD_RULE_ROWS: the new heads (code 1), the
    heads that got 5, and the new heads that had no value before the rule
    because no route fit them ("no_route") or because a route could not be
    decided ("unknown"), as ``missed`` gives. ``chosen`` gives the index of
    the route of each row, or None. A row that the rule changed gets None,
    so that a later line cannot take it off its route again."""
    found = dict.fromkeys(checker_layer.HEAD_RULE_ROWS, 0)
    for row, (old, new) in enumerate(zip(before, after)):
        if checker_layer.equal(old, new):
            continue
        if checker_layer.equal(new, checker_layer.HEAD_CODE):
            found["new_heads"] += 1
            if missed[row] == "no_route":
                found["new_heads_no_route"] += 1
            elif missed[row] == "unknown":
                found["new_heads_undecided"] += 1
        else:
            found["heads_to_other"] += 1
        if chosen[row] is not None:
            route_counts[chosen[row]] -= 1
            chosen[row] = None
    return found if found["new_heads"] or found["heads_to_other"] else None


# Added (2026-11-21, weighted route counts): the place of each person in
# the route table of one route result, so the card can sum the approved
# weight of each row of the table. Owner, 2026-11-16: "the route table on
# number of people in numbers should have also weighted totals". The weight
# can get its approval after the card ran, so the card sums the weights
# when it shows, and the executor keeps only the places. A place is a small
# number for each row. The places stay in memory and never go to a file or
# into the result revision.
PLACE_OUTSIDE = -1
PLACE_SCOPE_UNKNOWN = -2
PLACE_NO_ROUTE = -3
PLACE_UNDECIDED = -4
PLACE_RESIDUAL = -5
PLACE_RESIDUAL_OUTSIDE = -6
PLACE_RESIDUAL_UNKNOWN = -7
PLACE_HEAD_NEW = -8
PLACE_HEAD_OTHER = -9
# A row that no part of the route table counts. A card with such a row
# shows no weighted count.
PLACE_UNPLACED = -10
# The places fit in one signed byte: routes 0 to 99, template lines -20 to
# -69 and the blank rows of a route that takes a column -70 to -119.
_PLACE_ROUTES = 100
_PLACE_TEMPLATE = -20
_PLACE_ROUTE_BLANK = -70
_PLACE_SPAN = 50
# The places of the last few results of each variable. A check run or a
# draft can execute the same variable again, and the card picks the record
# whose counts agree with its own counts.
_PLACES_KEPT = 3
_PLACES: dict[str, list["RoutePlaces"]] = {}
_PLACES_LOCK = threading.Lock()


@dataclass(frozen=True)
class RoutePlaces:
    """The place of each row of one route result, and the rows outside the
    universe that answered anyway (``answered``) or that a route gives a
    value outside the lstatus group (``group_answered``)."""

    revision: str
    places: array.array
    answered: tuple[int, ...]
    group_answered: tuple[int, ...]


def template_place(index: int) -> int:
    """The place of the people that the template line ``index`` cleared
    (the order of the template_cleared record)."""
    return _PLACE_TEMPLATE - index


def route_blank_place(index: int) -> int:
    """The place of the people of route ``index`` (from 0) that takes a
    column whose value is blank."""
    return _PLACE_ROUTE_BLANK - index


def _new_places(row_count: int, routes: int) -> Optional[array.array]:
    """An unplaced place for each row, or None when the routes do not fit
    in one byte (then the card shows no weighted count)."""
    if routes > _PLACE_SPAN:
        return None
    return array.array("b", [PLACE_UNPLACED]) * row_count


def _place_template_lines(places: array.array,
                          cleared_rows: Sequence[tuple[Any, Sequence[int]]]) -> bool:
    """Give each row that a template line cleared the place of that line,
    in the order of _template_cleared. False when the lines do not fit."""
    index = 0
    for _rule, rows in cleared_rows:
        if not rows:
            continue
        if index >= _PLACE_SPAN:
            return False
        for row in rows:
            places[row] = template_place(index)
        index += 1
    return True


def _keep_places(variable: str, revision: str, places: Optional[array.array],
                 answered: Sequence[int], group_answered: Sequence[int]) -> None:
    """Keep the places of one route result in memory, newest first."""
    if places is None:
        return
    record = RoutePlaces(revision, places, tuple(answered), tuple(group_answered))
    with _PLACES_LOCK:
        kept = [item for item in _PLACES.get(variable, [])
                if not (item.revision == revision and item.places == places
                        and item.answered == record.answered
                        and item.group_answered == record.group_answered)]
        _PLACES[variable] = [record, *kept][:_PLACES_KEPT]


def route_places(variable: Any, revision: Any) -> list[RoutePlaces]:
    """The kept places of the route results of ``variable`` with this
    result revision, newest first. Empty when no route result of this
    process has them."""
    with _PLACES_LOCK:
        return [item for item in _PLACES.get(str(variable), [])
                if item.revision == revision]


def clear_route_places() -> None:
    """Forget every kept place (for the tests)."""
    with _PLACES_LOCK:
        _PLACES.clear()


def _row_count(*column_sets: Mapping[str, Sequence[Any]]) -> int:
    lengths = {len(column) for columns in column_sets for column in columns.values()}
    if len(lengths) > 1:
        raise ProposalExecutionError("Input and dependency columns have different row counts")
    return next(iter(lengths), 0)


def _lossless_numeric(value: Any, target: str = "lstatus") -> int | float:
    if isinstance(value, bool):
        raise ProposalExecutionError(
            f"Boolean source value cannot be converted to {target}")
    try:
        number = Decimal(str(value).strip())
    except (AttributeError, InvalidOperation):
        raise ProposalExecutionError(
            "A nonmissing source value cannot be converted losslessly to "
            f"numeric {target}"
        ) from None
    if not number.is_finite():
        raise ProposalExecutionError(
            "A nonmissing source value cannot be converted losslessly to "
            f"numeric {target}"
        )
    return int(number) if number == number.to_integral_value() else float(number)


# Added (2026-11-14, text weight): the read rule of a text weight. A text
# with one optional sign, ASCII digits with at most one dot and one optional
# exponent is a number. Each other text is missing. The Stata line uses the
# same pattern before real(), because real() also reads texts such as "1d3".
# The checker replay has its own copy of the rule.
TEXT_TO_NUMBER = "text_to_number"
# The display keys of a weight card: the text sources that were read as a
# number, with their count of texts that are not a number, and the count of
# the weights of 0 or less that the rule set to missing.
NUMBER_READS = "number_reads"
NOT_POSITIVE_ROWS = "not_positive_rows"
_NUMBER_TEXT = re.compile(r"[+-]?(?:[0-9]+[.]?[0-9]*|[.][0-9]+)(?:[eE][+-]?[0-9]+)?",
                          re.ASCII)


def _text_number(value: Any) -> tuple[Any, bool]:
    """The number of one text weight value, and True when a text that is
    not blank is not a number. A number stays. A blank gives None."""
    if value is None or isinstance(value, bool):
        return None, value is not None
    if isinstance(value, Real):
        return (None, False) if _missing(value) else (value, False)
    text = str(value).strip(" ")
    if not text:
        return None, False
    if not _NUMBER_TEXT.fullmatch(text):
        return None, True
    number = float(text)
    if not math.isfinite(number):
        return None, True
    return (int(number) if number.is_integer() else number), False


def _number_view(proposal: dict, columns: dict,
                 column_types: Mapping[str, str] | None) -> tuple:
    """The proposal, columns and types with each text source of a weight
    proposal that has the key conversion read as a number, and the rows of
    each such source whose text is not a number, by source name.

    Added (2026-11-14, text weight). Only weight and weight_q read the key.
    A missing code of such a source becomes a number, or goes when it is
    not a number, so the code compares with the number as in the do-file.
    A source with a number type keeps its values."""
    types = dict(column_types or {})
    bad_rows: dict[str, list[int]] = {}
    if proposal.get("variable") not in WEIGHT_VARIABLES:
        return proposal, columns, types, bad_rows
    view = dict(columns)
    for source in proposal.get("sources") or []:
        name = source.get("id")
        if source.get("conversion") != TEXT_TO_NUMBER or name not in view \
                or types.get(name) != "string":
            continue
        values, bad = [], []
        for row, value in enumerate(view[name]):
            number, wrong = _text_number(value)
            values.append(number)
            if wrong:
                bad.append(row)
        view[name] = values
        types[name] = "numeric"
        codes = [_text_number(code)[0] for code in source.get("missing_codes") or []]
        source["missing_codes"] = list(dict.fromkeys(
            code for code in codes if code is not None))
        bad_rows[name] = bad
    return proposal, view, types, bad_rows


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
            # CHANGED (2026-09-29, data logic): a printed skip rule that names
            # a question without a matched binding is questionnaire logic
            # only. The data logic then treats the question as asked.
            applicable = self.condition(
                checker_layer.usable_applies_if(
                    question, self.proposal.get("bindings", [])
                ),
                row,
                applicability=True,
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
            matches = [
                item["question_code"]
                for item in code_map
                if item["source_id"] == source_id
                and _has(value, item["stored_codes"])
            ]
            # CHANGED (2026-09-29, data logic): a stored code outside the code
            # map reads as blank, as the owner's blank reading says.
            if not matches:
                continue
            saw_nonmissing = True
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

        CHANGED (2026-09-29, data logic): a blank is its own value (the
        owner's blank reading). ``checker_layer.compare`` gives the value of
        each leaf test. Only an unresolved condition or an unknown column
        makes a condition unknown.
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
        literal_null = "value" in condition and condition["value"] is None
        return checker_layer.compare(
            condition.get("operator"), left, right, literal_null
        )


def _condition_source_ids(condition: Any) -> set[str]:
    """The source ids that one condition reads directly."""
    found: set[str] = set()
    stack = [condition]
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            for key in ("input", "left", "right"):
                reference = node.get(key)
                if isinstance(reference, Mapping) \
                        and isinstance(reference.get("source_id"), str):
                    found.add(reference["source_id"])
            stack.extend(node.get(key) for key in ("all", "any", "not"))
        elif isinstance(node, list):
            stack.extend(node)
    return found


# The construction keys whose source ids give no value of a row: the
# household keys of a fill, the donor groups of an imputation, the period
# column of a weight, the printed route of lstatus and the evidence.
_NOT_VALUE_KEYS = frozenset({"household_fill", "group_source_ids", "period_id",
                             "questionnaire_when", "evidence_refs"})


def _value_columns(proposal: Mapping[str, Any]) -> set[str]:
    """The source columns that give the value of the variable: the columns
    that the construction reads.

    Added (2026-10-01, B4b simulation fix F2). A column counts when the
    construction names it as a source id (source_id, a key that ends in
    _source_id, a list that ends in source_ids), or binds it to a question
    that a data condition of the construction reads. The keys of
    _NOT_VALUE_KEYS give no value. A fixed value, an unresolved proposal and
    a derived operation read no source column."""
    found: set[str] = set()
    questions: set[str] = set()
    stack: list[Any] = [proposal.get("construction")]
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key in _NOT_VALUE_KEYS:
                    continue
                if isinstance(value, str) and (key == "source_id"
                                               or key.endswith("_source_id")):
                    found.add(value)
                elif isinstance(value, str) and key == "question_id":
                    questions.add(value)
                elif isinstance(value, list) and key.endswith("source_ids"):
                    found.update(item for item in value if isinstance(item, str))
                else:
                    stack.append(value)
        elif isinstance(node, list):
            stack.extend(node)
    for binding in proposal.get("bindings") or []:
        if isinstance(binding, Mapping) and binding.get("question_id") in questions:
            found.update(str(name) for name in binding.get("source_ids") or [])
    return found


def _answered_anyway_columns(
    proposal: Mapping[str, Any],
) -> dict[str, tuple[list[Any], list[Any] | None]]:
    """The columns that count for "answered anyway", once per run.

    CHANGED (2026-09-30, universe rule): the owner asked on 2026-09-30, "lets
    also show asked but outside the universe and show it under not asked."
    A provided classification is the NSO's own code, often filled for every
    person, and a derived source is a GLD output, so neither counts. Every
    column that the scope reads is left out: the source ids of the scope, the
    bound columns of each question of the scope, and, in turn, those of each
    question in the usable skip rule of such a question. The household keys
    are left out too.

    CHANGED (2026-10-01, B4b simulation fix F2): a column counts only when
    it is a source of kind raw_answer that gives the value of the variable
    (_value_columns). Before, every raw_answer source counted. On the GEO
    simulation the wage cards counted the column Employed, which a printed
    filter of B8 reads, and showed 30,195 and 37,605 people who "answered
    anyway". So the count now means what its label says: the people outside
    the universe who still have an answer in a column that gives the value.

    Each column maps to its declared missing codes and, for a column that a
    matched binding maps with a non-empty code map, the stored codes that the
    map lists (else None).
    """
    sources = [item for item in proposal.get("sources") or []
               if isinstance(item, Mapping) and isinstance(item.get("id"), str)]
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    bindings = [item for item in proposal.get("bindings") or []
                if isinstance(item, Mapping)]
    scope = (proposal.get("scope") or {}).get("applies_if")
    left_out = _condition_source_ids(scope)
    queue = list(checker_layer.route_question_ids(scope))
    seen: set[Any] = set()
    while queue:
        question_id = queue.pop(0)
        if question_id in seen:
            continue
        seen.add(question_id)
        for binding in bindings:
            if binding.get("question_id") == question_id:
                left_out.update(str(name) for name in binding.get("source_ids") or [])
        question = questions.get(question_id)
        if isinstance(question, Mapping):
            rule = checker_layer.usable_applies_if(question, bindings)
            left_out |= _condition_source_ids(rule)
            queue += checker_layer.route_question_ids(rule)
    construction = proposal.get("construction")
    fill = construction.get("household_fill") \
        if isinstance(construction, Mapping) else None
    if isinstance(fill, Mapping):
        left_out.update(str(name) for name in fill.get("key_source_ids") or [])
    listed: dict[str, list[Any]] = {}
    for binding in bindings:
        code_map = binding.get("code_map")
        if binding.get("status") != "matched" or not code_map:
            continue
        for name in binding.get("source_ids") or []:
            listed.setdefault(name, [])
        for link in code_map:
            if isinstance(link, Mapping) and link.get("source_id") in listed:
                listed[link["source_id"]].extend(link.get("stored_codes") or [])
    values = _value_columns(proposal)
    return {
        item["id"]: (list(item.get("missing_codes") or []), listed.get(item["id"]))
        for item in sources
        if item.get("kind") == "raw_answer" and item["id"] in values
        and item["id"] not in left_out
    }


def _answered(counted: Mapping[str, tuple[list[Any], list[Any] | None]],
              columns: Mapping[str, Sequence[Any]], row: int) -> bool:
    """True when one counted column of the row holds a value.

    The blank reading of the data logic: a checker-missing value, a declared
    missing code and a stored code outside the code map read as blank."""
    for name, (missing_codes, stored) in counted.items():
        column = columns.get(name)
        if column is None:
            continue
        value = column[row]
        if _missing(value) or _has(value, missing_codes):
            continue
        if stored is not None and not _has(value, stored):
            continue
        return True
    return False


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
    answered_anyway_rows: Optional[int] = None,
    template_cleared: Optional[Sequence[Mapping[str, Any]]] = None,
    residual_rows: int = 0,
    residual_outside_rows: int = 0,
    residual_unknown_rows: int = 0,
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
        **({} if answered_anyway_rows is None
           else {"answered_anyway_rows": answered_anyway_rows}),
        # CHANGED (2026-10-04, the route table after the template lines):
        # the people that the labor-age rule cleared after a route. The
        # route counts above are counted after the rule.
        **({"template_cleared": list(template_cleared)} if template_cleared
           else {}),
        # CHANGED (2026-11-14, lstatus residual): the people that the
        # residual gave 3, when there are some.
        **({"residual_rows": residual_rows} if residual_rows else {}),
        # CHANGED (2026-11-14, residual outside the universe): of these
        # people, the people outside the universe and the people with an
        # unknown scope. The counts above still hold them, but they are
        # not blank.
        **({"residual_outside_rows": residual_outside_rows}
           if residual_outside_rows else {}),
        **({"residual_unknown_rows": residual_unknown_rows}
           if residual_unknown_rows else {}),
        "result_revision": revision,
    }


def execute_lstatus(
    proposal: Mapping[str, Any],
    before: Mapping[str, Sequence[Any]],
    *,
    dependency_columns: Optional[Mapping[str, Sequence[Any]]] = None,
    dependency_revisions: Optional[Mapping[str, str]] = None,
    copy_inputs: bool = True,
    approved_columns: Optional[Mapping[str, Sequence[Any]]] = None,
    column_types: Optional[Mapping[str, str]] = None,
) -> LstatusExecution:
    """Execute one schema-valid lstatus proposal over trusted in-memory columns.

    Provided-source fallback is executed only when the proposal explicitly uses
    that source through direct copy, recoding, or an ordered route.  Merely
    listing a provided comparator never turns it into an implicit fallback.

    CHANGED (2026-09-30, B1 run loop): ``approved_columns`` are trusted
    approved GLD columns outside the declared dependencies (decision D1: the
    run gives the approved age and minlaborage). The labor-age gate is the
    fixed line of the template block, with inputs from the dependency columns
    or the approved columns.
    """
    if not isinstance(proposal, Mapping):
        raise ProposalExecutionError("proposal must be a mapping")
    proposal_copy = copy.deepcopy(dict(proposal))
    # CHANGED (2026-11-15, the column types): a code gets the type of its
    # column, as in the stored proposal (schema_catalog.match_column_types).
    # A saved proposal of before gets it here too.
    proposal_copy = schema_catalog.match_column_types(
        proposal_copy, dict(column_types or {}))[0]
    if proposal_copy.get("variable") != "lstatus":
        raise ProposalExecutionError("The restricted executor accepts only lstatus")

    base_columns = _prepare_columns(
        before, label="before", copy_inputs=copy_inputs
    )
    dependency_values = _prepare_columns(
        dependency_columns or {}, label="dependency_columns",
        copy_inputs=copy_inputs,
    )
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): a declared
    # dependency equal to the assembled column with its name is accepted.
    _refuse_dependency_overlap(base_columns, dependency_values)
    approved_values, approved_extra = _approved_inputs(
        approved_columns, base_columns, dependency_values, "lstatus",
        copy_inputs=copy_inputs)
    row_count = _row_count(base_columns, dependency_values, approved_values)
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
    after.update(approved_extra)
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
    operation = constructions.operation_of(construction)
    if strategy is not None and strategy not in _SUPPORTED_STRATEGIES \
            and operation is None:
        raise ProposalExecutionError(
            f"Unsupported lstatus construction strategy: {strategy}"
        )
    operation_row = None
    if operation is not None:
        try:
            operation_row = constructions.row_function(
                proposal_copy, base_columns, column_types=column_types,
                approved_columns={**dependency_values, **approved_values})
        except constructions.OperationError as error:
            raise ProposalExecutionError(str(error)) from None
    preserved_target = any(
        item["source_id"] == "lstatus"
        for item in proposal_copy.get("preserve_and_compare", {}).get(
            "preserved_names", []
        )
    )
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): an unresolved
    # proposal has no construction, so nothing replaces the raw column. Its
    # result is missing, and a person cannot approve it (spec R6).
    if (
        "lstatus" in base_columns
        and construction is not None
        and strategy != "verified_gld_variable_retained"
        and not preserved_target
    ):
        raise ProposalExecutionError(
            "An existing lstatus input must be preserved under an approved alias"
        )

    values: list[Any] = [None] * row_count
    routes = construction.get("routes", []) if construction else []
    route_counts = [0] * len(routes)
    # CHANGED (2026-10-04, lstatus fix A3, F20, and the route table after
    # the template lines): the index of the route of each row, for the
    # counts after the labor-age rule.
    chosen: list[Optional[int]] = [None] * row_count
    # CHANGED (2026-11-14, lstatus residual): the rows that no route fits
    # and the rows that a route could not decide. The residual takes its
    # rows off these counts.
    no_route_rows: set[int] = set()
    undecided_rows: set[int] = set()
    # CHANGED (2026-11-14, residual outside the universe): the rows outside
    # the universe and the rows with an unknown scope. The residual can
    # also fill these rows.
    outside_rows: set[int] = set()
    unknown_rows: set[int] = set()
    route_walk = checker_layer.RouteDiagnostics(
        routes, proposal_copy.get("questions", [])
    )
    out_of_scope_rows = scope_unknown_rows = 0
    unresolved_route_rows = no_true_route_rows = unmapped_rows = 0
    scope = proposal_copy.get("scope", {}).get("applies_if", {"always": True})
    # CHANGED (2026-09-30, universe rule): the people outside the universe
    # with a value in a counted source column.
    counted = _answered_anyway_columns(proposal_copy)
    answered_anyway_rows = 0
    in_scope = [False] * row_count
    # CHANGED (2026-11-21, weighted route counts): the place of each row in
    # the route table, for the weighted counts of the card (RoutePlaces).
    places = _new_places(row_count, len(routes)) if routes else None
    answered_rows: list[int] = []

    for row in range(row_count):
        applicable = interpreter.condition(scope, row)
        if applicable is False or applicable is _NOT_APPLICABLE:
            out_of_scope_rows += 1
            outside_rows.add(row)
            said = _answered(counted, base_columns, row)
            answered_anyway_rows += said
            if places is not None:
                places[row] = PLACE_OUTSIDE
                if said:
                    answered_rows.append(row)
            continue
        if applicable is None:
            scope_unknown_rows += 1
            unknown_rows.add(row)
            if places is not None:
                places[row] = PLACE_SCOPE_UNKNOWN
            continue
        in_scope[row] = True
        if construction is None:
            continue

        if operation_row is not None:
            try:
                values[row], counted_row = operation_row(row)
            except constructions.OperationError as error:
                raise ProposalExecutionError(str(error)) from None
            unmapped_rows += int(counted_row)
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
            chosen[row] = index
            if places is not None:
                places[row] = index
        elif outcome == "unknown":
            unresolved_route_rows += 1
            undecided_rows.add(row)
            if places is not None:
                places[row] = PLACE_UNDECIDED
        else:
            no_true_route_rows += 1
            no_route_rows.add(row)
            if places is not None:
                places[row] = PLACE_NO_ROUTE

    # The official lstatus template applies the labor-age rule after its main
    # construction.  Reproduce that rule only when both inputs are approved
    # GLD results.  Raw same-named assembly columns are never silently
    # treated as approved GLD outputs.
    # CHANGED (2026-09-30, B1 run loop): the gate is the fixed line of the
    # template block (template_adapter.fixed_rules), and its inputs are the
    # approved dependencies or the approved columns of the run. Decision D1:
    # "lstatus is missing when age is below minlaborage or blank".
    # CHANGED (2026-10-04, the route table after the template lines): the
    # route counts are counted after the rule, and the people that the rule
    # cleared after a route get a count of their own. The values do not
    # change.
    cleared_rows: list = []
    filled_rows: list = []
    values, labor_age_rows_set_missing, pending = _apply_fixed_rules(
        "lstatus", values, {**dependency_values, **approved_values},
        cleared_rows=cleared_rows, filled_rows=filled_rows)
    labor_age_gate_status = "pending_dependencies" if pending else "applied"
    # CHANGED (2026-11-14, lstatus residual): "No route fits" and "could not
    # be decided" count only the people that the residual did not fill.
    no_true_route_rows -= len(no_route_rows.intersection(filled_rows))
    unresolved_route_rows -= len(undecided_rows.intersection(filled_rows))
    # CHANGED (2026-10-04, lstatus fix A3, F20): the route counts are the
    # people that each route gives after the labor-age rule, as NUMBERS
    # counts them. Before, the route table counted them in their route,
    # so "Employed 2" in NUMBERS stood over "1 employed 4" in the route
    # table. The join of the lstatus fix and the route table after the
    # template lines keeps one subtraction: _template_cleared takes each
    # person that the rule cleared off the count of the route.
    template_cleared = (_template_cleared(cleared_rows, chosen, route_counts)
                        if routes else [])

    revision = _result_revision(values)
    # CHANGED (2026-11-21, weighted route counts): the template lines and
    # the residual move their people to their own rows of the route table.
    if places is not None and not _place_template_lines(places, cleared_rows):
        places = None
    if places is not None:
        for row in filled_rows:
            places[row] = (PLACE_RESIDUAL_OUTSIDE if row in outside_rows
                           else PLACE_RESIDUAL_UNKNOWN if row in unknown_rows
                           else PLACE_RESIDUAL)
    _keep_places("lstatus", revision, places, answered_rows, ())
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
        answered_anyway_rows=answered_anyway_rows,
        template_cleared=template_cleared,
        residual_rows=len(filled_rows),
        residual_outside_rows=len(outside_rows.intersection(filled_rows)),
        residual_unknown_rows=len(unknown_rows.intersection(filled_rows)),
    )
    display["route_counts_after_rule"] = True
    if operation is not None:
        display["operation"] = operation
        arithmetic = constructions.arithmetic_summary(
            proposal_copy, base_columns, in_scope, values, cleared_rows)
        if arithmetic is not None:
            display["arithmetic"] = arithmetic
    # CHANGED (2026-10-05, option B): the counts of each data step of a
    # route with the chain source "data", as for the other category
    # variables (execute_variable). Code counts each step from the bound
    # columns. A route with the printed chain has no data step, so its
    # display does not change. Owner, 2026-10-04: "it should imply the route
    # based on the missing, or near missing responses".
    if route_chain.data_routes(proposal_copy):
        display["chain_steps"] = route_chain.step_counts(proposal_copy,
                                                         base_columns)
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
        approved_columns: Optional[Mapping[str, Sequence[Any]]] = None,
        column_types: Optional[Mapping[str, str]] = None,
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
        # CHANGED (2026-09-30, B1 run loop): the approved columns of the run.
        self._approved_columns = _prepare_columns(
            approved_columns or {}, label="approved_columns",
            copy_inputs=copy_inputs,
        )
        self._column_types = dict(column_types or {})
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
            approved_columns=self._approved_columns,
            column_types=self._column_types,
        )
        return self.last_execution.result


# ---------------------------------------------------------------------------
# any active variable
# ---------------------------------------------------------------------------
#
# CHANGED (2026-09-30, GEO section run): the section run executes the
# proposal of any active variable. The strategies below are the ones that
# the local runtime runs. Another strategy raises ProposalExecutionError,
# and the run shows the failure card.

_VARIABLE_STRATEGIES = frozenset({
    "verified_gld_variable_retained",
    "direct_copy",
    "recode_or_standardize",
    "fixed_value_or_metadata",
})
# CHANGED (2026-10-04, routes for every category variable): the routes run
# for a category variable (schema_catalog.ROUTE_VARIABLES).
ROUTE_STRATEGY = "multi_question_construction"
# The patterns of the people whom no route fits that the display keeps.
ROUTE_MISS_PATTERNS = 3
# The answer mark of a column, or of a question without a code map: the
# person has a value. No value is kept.
ANSWERED = "answered"
# CHANGED (2026-10-05, the number routes): the display key of the people of
# each route that takes a column whose value is blank
# (route_chain.route_value_columns).
ROUTE_BLANK = "route_blank_rows"
# CHANGED (2026-10-08, the lstatus universe): the display key of the people
# outside the template universe of a result (_outside_group). Check round 1:
# of every result, not only of a route result.
TEMPLATE_UNIVERSE = "template_universe"


def _route_gives(walk: checker_layer.RouteDiagnostics, interpreter: Any,
                 row: int, route_columns: Mapping[int, str]) -> int:
    """1 when the routes give a value to one row, else 0.

    Added (2026-10-09, the lstatus group). ``walk`` is a walk of its own,
    so its counts are not the counts of the card. A route that takes a
    column gives the value of the column, and a blank or a declared missing
    code is no value, as in the row loop of execute_variable."""
    index, outcome = walk.walk(interpreter, row)
    if outcome != "assigned":
        return 0
    if index in route_columns:
        value = interpreter.source_value(route_columns[index], row)
        return int(value is not _UNKNOWN and not _missing(value))
    return int(not _missing(walk.routes[index]["assign"].get("value")))


def _outside_group(variable: str, columns: Mapping[str, Sequence[Any]],
                   ) -> tuple[Optional[tuple], Optional[list[bool]]]:
    """The fixed template line "lstatus != k" of one variable and, for each
    row, True when that line clears the row (lstatus is not k, or blank).

    Added (2026-10-08, the lstatus universe). Owner, 2026-10-08: "the
    universe for potential_lf and nlfreason should be the out of labor
    force". CHANGED (2026-10-08, check round 1): execute_variable uses it
    for every result, not only for a route result. The test is the test of
    the template line (checker_layer.apply_fixed_rules), so the line clears
    each row that is True here. (None, None) when the block has no such
    line, or when ``columns`` holds no approved lstatus, because the line
    is then pending.

    CHANGED (2026-10-09, the lstatus group): the rule is the "lstatus != k"
    rule of the final rules (template_adapter.lstatus_rule): the template
    line, or the group rule of a variable whose block has no such line
    (industry_orig, occup_orig, unitwage). Owner, 2026-10-09: "It should
    just be everyone in lstatus = 1"."""
    try:
        try:
            from . import template_adapter  # noqa: PLC0415
        except ImportError:
            import template_adapter  # noqa: PLC0415
        rule = template_adapter.lstatus_rule(variable)
    except ValueError:
        # _apply_fixed_rules gives the error of a block that cannot run.
        return None, None
    if rule is None or rule[1] not in columns:
        return None, None
    return rule, [checker_layer.missing(value)
                  or not checker_layer.equal(value, rule[2])
                  for value in columns[rule[1]]]


class RouteMisses:
    """The answers of the people whom no route fits, as patterns.

    Added (2026-10-04, routes for every category variable). The mockup that
    the owner approved ("ok that looks good") flags "23 people said Yes to
    E1 but have no E3 level". The inputs of the routes are walked in the
    order of their first use in the data logic (``when``). A pattern holds
    the answer of each input up to the first blank one, and that blank
    input. A skipped question adds nothing. A question with a code map
    gives its printed answer code. A column, and a question without a code
    map, give only the mark ANSWERED, so no stored value is kept."""

    def __init__(self, proposal: Mapping[str, Any]) -> None:
        construction = proposal.get("construction") or {}
        bindings = {item.get("question_id"): item
                    for item in proposal.get("bindings") or []
                    if isinstance(item, Mapping)}
        questions = {item.get("id"): item for item in proposal.get("questions") or []
                     if isinstance(item, Mapping)}
        self.steps: list[tuple[str, str, bool]] = []
        seen: set[tuple[str, str]] = set()
        for route in construction.get("routes") or []:
            stack = [route.get("when")] if isinstance(route, Mapping) else []
            ordered: list[tuple[str, str]] = []
            while stack:
                node = stack.pop(0)
                if isinstance(node, list):
                    stack[:0] = node
                elif isinstance(node, Mapping):
                    for key in ("input", "left", "right"):
                        reference = node.get(key)
                        if isinstance(reference, Mapping):
                            if isinstance(reference.get("question_id"), str):
                                ordered.append(("question", reference["question_id"]))
                            elif isinstance(reference.get("source_id"), str):
                                ordered.append(("column", reference["source_id"]))
                    stack[:0] = [node[key] for key in ("all", "any", "not")
                                 if key in node]
            for kind, name in ordered:
                if (kind, name) in seen:
                    continue
                seen.add((kind, name))
                binding = bindings.get(name) if kind == "question" else None
                coded = (kind == "question" and isinstance(binding, Mapping)
                         and bool(binding.get("code_map"))
                         and (questions.get(name) or {}).get("response_type")
                         == "single_choice")
                self.steps.append((kind, name, coded))
        self.counts: dict[tuple, int] = {}

    def add(self, interpreter: "_Interpreter", row: int) -> None:
        answers: list[tuple[str, Any]] = []
        blank = None
        for kind, name, coded in self.steps:
            reference = {"question_id": name} if kind == "question" \
                else {"source_id": name}
            value = interpreter.input_value(reference, row)
            if value is _NOT_APPLICABLE or value is _UNKNOWN:
                continue
            if _missing(value):
                blank = name
                break
            answers.append((name, _json_scalar(value) if coded
                            and not isinstance(value, list) else ANSWERED))
        key = (tuple(answers), blank)
        self.counts[key] = self.counts.get(key, 0) + 1

    def summary(self) -> dict[str, Any]:
        """The ROUTE_MISS_PATTERNS largest patterns, in the order of their
        rows, and the rows of the others."""
        ranked = sorted(self.counts.items(), key=lambda item: -item[1])
        shown = ranked[:ROUTE_MISS_PATTERNS]
        return {
            "patterns": [{"answers": [[name, value] for name, value in key[0]],
                          "blank": key[1], "rows": rows}
                         for key, rows in shown],
            "other_rows": sum(rows for _key, rows in ranked[ROUTE_MISS_PATTERNS:]),
        }
# A double holds each whole number below 2**53 exactly. Below that limit,
# str(int(x)) in Python and strofreal(x, "%24.17g") in Stata write the same
# text, so a text copy of a larger number is refused.
_EXACT_WHOLE = 2 ** 53


@dataclass(frozen=True)
class VariableExecution:
    """The controlled result and the aggregate display of one variable.

    CHANGED (2026-10-03, household list): the display of a relationharm
    result also holds ``household_list``, the rows of household-heads.csv
    with the hhid and the pid. proposal_review.persist_checked_attempt
    writes them to that file only."""

    result: proposal_runtime.ExecutionResult
    display: Mapping[str, Any]


def _knowledge(variable: str) -> Mapping[str, Any]:
    """The x-gld part of the variable contract."""
    record = checker_layer.contract(variable)
    knowledge = record.get("x-gld") if isinstance(record, Mapping) else None
    if not isinstance(knowledge, Mapping):
        raise ProposalExecutionError(f"The {variable} contract is unavailable")
    return knowledge


def _target_kind(variable: str) -> str:
    """The kind of the GLD value: string or numeric (the adapter's rule)."""
    record = checker_layer.contract(variable)
    value = (record or {}).get("$defs", {}).get("value", {})
    enum = value.get("enum")
    if value.get("type") == "string" or (
            enum and all(isinstance(item, str) for item in enum)):
        return "string"
    return "numeric"


def _stata_missing(value: Any) -> bool:
    """Stata's missing() of one value: a numeric missing value or "".

    CHANGED (2026-09-30, household fill): checker_layer holds the one rule."""
    return checker_layer.stata_missing(value)


def _whole_text(value: Any, variable: str) -> str:
    """The text of a whole number, as strofreal(x, "%24.17g") writes it.

    The message names the variable only, never the value."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ProposalExecutionError(
            f"A source value of the {variable} text copy is not a number")
    number = float(value)
    if not math.isfinite(number) or not number.is_integer():
        raise ProposalExecutionError(
            f"A source number with a fraction cannot be copied to {variable} "
            "as exact text")
    if abs(number) >= _EXACT_WHOLE:
        raise ProposalExecutionError(
            f"A source number is too large to be copied to {variable} as "
            "exact text")
    return str(int(number))


def _code_text(value: Any, kind: Any) -> str:
    """One text per stored code: 1, 1.0 and "1.0" of a numeric column give 1."""
    if kind == "numeric" and not isinstance(value, bool) and value is not None:
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, ValueError):
            number = None
        if number is not None and number.is_finite():
            if number == number.to_integral_value():
                return str(int(number))
            return format(number.normalize(), "f")
    return str(value)


def _folded(text: Any) -> str:
    return " ".join(str(text).casefold().split())


def _listed_targets(
    proposal: Mapping[str, Any],
    categorical_profiles: Mapping[str, Any] | None,
) -> list[Any] | None:
    """The mapping targets that the values summary may list, or None.

    A string result of a recode lists its values only when the source column
    is enumerated in the categorical profile and each target holds the
    documented label of each of its source codes. The targets are the
    documented category labels of the source, so no respondent value reaches
    the summary.
    """
    variable = str(proposal.get("variable"))
    construction = proposal.get("construction")
    if (not isinstance(construction, Mapping)
            or construction.get("strategy") != "recode_or_standardize"
            or construction.get("unmapped") != "missing_and_flag"
            or _knowledge(variable).get("data_type") != "string"
            or not isinstance(categorical_profiles, Mapping)):
        return None
    source = construction.get("source_id")
    column = next((item for item in categorical_profiles.get("columns") or []
                   if isinstance(item, Mapping) and item.get("variable") == source),
                  None)
    if column is None or column.get("status") != "enumerated":
        return None
    kind = column.get("kind")
    labels = {
        _code_text(item.get("raw_value"), kind): str(
            item.get("effective_value_label") or "").strip()
        for item in column.get("values") or [] if isinstance(item, Mapping)
    }
    targets: list[Any] = []
    for row in construction.get("mapping") or []:
        target = row.get("target") if isinstance(row, Mapping) else None
        if not isinstance(target, str) or not target:
            return None
        for code in row.get("source_codes") or []:
            label = labels.get(_code_text(code, kind))
            if not label or _folded(label) not in _folded(target):
                return None
        if target not in targets:
            targets.append(target)
    return sorted(targets)


# CHANGED (2026-10-04, the minimum ages): the module minimum ages that show
# the data minimum on their card. Owner, 2026-10-04: "so when minlaborage or
# educat minimum age, or any minimum age is not shown... it should still show
# unresolved, BUT somewhere it should show the minimum age with non-missing
# values". No other contract defines a module minimum age.
MINIMUM_AGE_VARIABLES = ("minlaborage", "ed_mod_age")
# CHANGED (2026-10-05, the minimum ages from the data): the same name is the
# operation that code writes when no document states the minimum age
# (schema_catalog.OPERATIONS). Owner, 2026-10-05: "Use the data minimum".
DATA_MINIMUM = "data_minimum"
YOUNGEST_AGES = 3


def data_minimum_source(proposal: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The source that names the column of the data minimum: the first
    source of kind raw_answer, or None.

    Added (2026-10-05, the minimum ages from the data), from data_minimum.
    A column with the name of the variable holds the age limit itself, so
    it names no question."""
    for item in proposal.get("sources") or []:
        if isinstance(item, Mapping) and item.get("kind") == "raw_answer" \
                and isinstance(item.get("id"), str) \
                and item["id"] != proposal.get("variable"):
            return item
    return None


# CHANGED (2026-10-07, the later list, item b): the GLD variables of the
# educational attainment question, and the GLD variable of the school
# attendance question. The contract of ed_mod_age says "Never use the
# educational attainment question"; code flags a data-minimum column that
# only these proposals name (attainment_source).
ATTAINMENT_VARIABLES = ("educat7", "educat_orig")
ATTENDANCE_VARIABLE = "school"


def attainment_source(proposal: Mapping[str, Any],
                      others: Mapping[str, Any] | None) -> str | None:
    """The attainment variable whose proposal lists the data-minimum column
    of an ed_mod_age proposal, or None.

    Added (2026-10-07, the later list, item b). The rule "never the
    educational attainment question" was only in the prompt and the
    contract. ``others`` maps a variable of the same payload to its current
    proposal. Code can tell only when a proposal of educat7 or educat_orig
    lists the column as a source and the school proposal does not: then the
    column is the attainment question. Else (no such proposal, or school
    lists it too) the result is None. Names only."""
    if proposal.get("variable") != "ed_mod_age" or not isinstance(others, Mapping):
        return None
    source = data_minimum_source(proposal)
    if source is None:
        return None
    column = source["id"]

    def lists(name: str) -> bool:
        held = others.get(name)
        return isinstance(held, Mapping) and any(
            isinstance(item, Mapping) and item.get("id") == column
            for item in held.get("sources") or [])

    if lists(ATTENDANCE_VARIABLE):
        return None
    return next((name for name in ATTAINMENT_VARIABLES if lists(name)), None)


# CHANGED (2026-10-08, the data-minimum candidates): when the proposal names
# no column, code picks the candidate columns itself. Owner, 2026-10-08: "it
# needs to identfiy out of all the candidates it addressed during the fill,
# it will check the minimum age, it should just present that", with the
# choices "School's question first" and "Yes, both" (minlaborage too). The
# places of each variable, in priority order: ("proposal", name) is the
# current proposal of name (every raw_answer source of school, the first one
# of lstatus), and ("shortlist", name) is the saved find shortlist of name.
LABOR_STATUS_VARIABLE = "lstatus"
CANDIDATE_PLACES = {
    "ed_mod_age": (("proposal", ATTENDANCE_VARIABLE),
                   ("shortlist", ATTENDANCE_VARIABLE),
                   ("shortlist", "ed_mod_age")),
    "minlaborage": (("shortlist", "minlaborage"),
                    ("proposal", LABOR_STATUS_VARIABLE)),
}
# The current proposals that the data minimum of each variable reads: the
# candidate proposals, and for ed_mod_age the attainment proposals.
DATA_MINIMUM_PROPOSALS = {
    "ed_mod_age": (ATTENDANCE_VARIABLE, *ATTAINMENT_VARIABLES),
    "minlaborage": (LABOR_STATUS_VARIABLE,),
}
# The most candidates of one record: the chosen column and four others.
CANDIDATE_LIMIT = 5
# The statuses of a candidate that is not the chosen column.
CANDIDATE_STATUSES = ("counted", "no_age", "absent", "no_answer")


def candidate_origin(kind: str, name: str) -> str:
    """The words of a place, for example "the school proposal" or "the find
    shortlist of school" (Added 2026-10-08, the data-minimum candidates)."""
    return f"the {name} proposal" if kind == "proposal" \
        else f"the find shortlist of {name}"


def candidate_origins(variable: str) -> tuple[str, ...]:
    """The words of the places of ``variable``, in priority order."""
    return tuple(candidate_origin(kind, name)
                 for kind, name in CANDIDATE_PLACES.get(variable, ()))


def _listed(proposal: Any) -> set[str]:
    """The source ids that a proposal lists, of any kind."""
    if not isinstance(proposal, Mapping):
        return set()
    return {item["id"] for item in proposal.get("sources") or []
            if isinstance(item, Mapping) and isinstance(item.get("id"), str)}


def data_minimum_candidates(variable: str, others: Mapping[str, Any] | None,
                            shortlist: Mapping[str, Any] | None
                            ) -> list[dict[str, Any]]:
    """The candidate columns of the data minimum of a proposal that names no
    column, in priority order, at most CANDIDATE_LIMIT: [{"column",
    "origin", "missing_codes"}].

    Added (2026-10-08, the data-minimum candidates). ``others`` maps a
    variable of the payload to its current proposal, and ``shortlist`` is
    the shortlist of the saved find. A column keeps its first place. The
    missing codes come from the proposal that lists the column; a shortlist
    holds none. Left out: the variable itself and age (they hold the age
    limit and the age), and for ed_mod_age a column that an educat7 or
    educat_orig proposal lists and the school proposal does not (the rule of
    attainment_source: never the attainment question). Names only."""
    others = others if isinstance(others, Mapping) else {}
    shortlist = shortlist if isinstance(shortlist, Mapping) else {}
    left_out = {variable, schema_catalog.DATA_MINIMUM_AGE}
    if variable == "ed_mod_age":
        school = _listed(others.get(ATTENDANCE_VARIABLE))
        for name in ATTAINMENT_VARIABLES:
            left_out |= _listed(others.get(name)) - school
    found: list[dict[str, Any]] = []
    for kind, name in CANDIDATE_PLACES.get(variable, ()):
        pairs: list[tuple[Any, list[Any]]] = []
        if kind == "proposal":
            held = others.get(name)
            items = [item for item in (held.get("sources") or []
                                       if isinstance(held, Mapping) else [])
                     if isinstance(item, Mapping) and item.get("kind") == "raw_answer"]
            if name == LABOR_STATUS_VARIABLE:
                items = items[:1]
            pairs = [(item.get("id"), list(item.get("missing_codes") or []))
                     for item in items]
        else:
            entry = shortlist.get(name)
            if isinstance(entry, Mapping) and not entry.get("no_source"):
                pairs = [(column, []) for column in entry.get("columns") or []]
        for column, codes in pairs:
            if not isinstance(column, str) or not column or column in left_out \
                    or any(item["column"] == column for item in found):
                continue
            found.append({"column": column, "origin": candidate_origin(kind, name),
                          "missing_codes": codes})
            if len(found) == CANDIDATE_LIMIT:
                return found
    return found


def _answer_ages(before: Mapping[str, Sequence[Any]], age: Sequence[Any] | None,
                 name: str, missing_codes: Sequence[Any]
                 ) -> tuple[str, list[dict[str, Any]] | None]:
    """The status of one column and the rows of its YOUNGEST_AGES youngest
    ages with an answer (Added 2026-10-08, from data_minimum)."""
    if age is None:
        return "no_age", None
    column = before.get(name)
    if column is None:
        return "absent", None
    counts = constructions.answer_ages(column, age, missing_codes)
    if not counts:
        return "no_answer", None
    return "counted", [{"age": _plain(years), "rows": counts[years]}
                       for years in sorted(counts)[:YOUNGEST_AGES]]


def _candidate_summary(item: Mapping[str, Any], status: str,
                       youngest: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {"column": item["column"], "origin": item["origin"], "status": status,
            "age": youngest[0]["age"] if youngest else None}


def _from_candidates(before: Mapping[str, Sequence[Any]], age: Sequence[Any] | None,
                     candidates: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The record of a proposal that names no column: the first candidate
    with an answer, else the first candidate, with the others under
    "candidates". With no candidate, the record no_column with an empty
    "candidates" list (Added 2026-10-08, the data-minimum candidates)."""
    tried = [(item, *_answer_ages(before, age, item["column"],
                                  item.get("missing_codes") or []))
             for item in list(candidates)[:CANDIDATE_LIMIT]]
    if not tried:
        return {"status": "no_column", "column": None, "question": None,
                "candidates": []}
    chosen = next((entry for entry in tried if entry[1] == "counted"), tried[0])
    item, status, youngest = chosen
    record: dict[str, Any] = {"status": status, "column": item["column"],
                              "question": None, "origin": item["origin"]}
    if youngest:
        record["youngest"] = youngest
    record["candidates"] = [_candidate_summary(*entry) for entry in tried
                            if entry is not chosen]
    return record


def data_minimum(proposal: Mapping[str, Any],
                 before: Mapping[str, Sequence[Any]],
                 age: Sequence[Any] | None,
                 others: Mapping[str, Any] | None = None, *,
                 candidates: Sequence[Mapping[str, Any]] | None = None,
                 origin: str | None = None) -> dict[str, Any]:
    """The youngest approved age with an answer in the column that the
    proposal names, with the rows of the YOUNGEST_AGES youngest ages.

    Added (2026-10-04, the minimum ages). The agent names the column: the
    first source of kind raw_answer. Code computes the number. ``question``
    is the printed id of a matched question that the proposal binds to the
    column, or None. ``status`` is "counted", "no_column" (the proposal
    names no column), "no_age" (no approved age), "absent" (the column is
    not in the data) or "no_answer" (nobody has an answer). An answer is a
    value that is not blank and not a declared missing code. Ages and counts
    only: no other value of the column is kept.

    CHANGED (2026-10-05, the minimum ages from the data): the count uses
    constructions.answer_ages, the rule of the operation data_minimum, so
    the card and the value agree. Before, a declared missing code also
    matched a value of the other type (a text code and a number).

    CHANGED (2026-10-07, the later list, item b): with ``others`` (the
    current proposals of the payload), the record of ed_mod_age holds
    "attainment", the attainment variable, when the column is the
    attainment question (attainment_source). The card flags it. The value
    does not change: the owner wants the numbers with a flag, not a
    refusal.

    CHANGED (2026-10-08, the data-minimum candidates): ``candidates``
    (data_minimum_candidates) is for a proposal that names no column. The
    record is then the one of the first candidate with an answer, with its
    "origin" (for example "the school proposal") and the other candidates
    (column, origin, status and youngest age). With no candidate the status
    stays no_column, and "candidates" is empty. ``origin`` is for a code
    attempt whose column came from a candidate: the record keeps the column
    of the proposal and lists the other candidates. A proposal that names
    its own column and has no ``origin`` keeps the record of before. Owner,
    2026-10-08: "it will check the minimum age, it should just present
    that"."""
    source = data_minimum_source(proposal)
    if source is None:
        if candidates is None:
            return {"status": "no_column", "column": None, "question": None}
        return _from_candidates(before, age, candidates)
    name = source["id"]
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    question = None
    for binding in proposal.get("bindings") or []:
        if isinstance(binding, Mapping) and binding.get("status") == "matched" \
                and name in (binding.get("source_ids") or []):
            found = questions.get(binding.get("question_id")) or {}
            question = str(found.get("printed_id") or binding.get("question_id"))
            break
    record: dict[str, Any] = {"column": name, "question": question}
    attainment = attainment_source(proposal, others)
    if attainment is not None:
        record["attainment"] = attainment
    status, youngest = _answer_ages(before, age, name,
                                    source.get("missing_codes") or [])
    record = {"status": status, **record}
    if youngest:
        record["youngest"] = youngest
    if origin in candidate_origins(str(proposal.get("variable"))) \
            and candidates is not None:
        record["origin"] = origin
        record["candidates"] = [
            _candidate_summary(item, *_answer_ages(
                before, age, item["column"], item.get("missing_codes") or []))
            for item in candidates if item["column"] != name
        ][:CANDIDATE_LIMIT - 1]
    return record


def _percent_of(count: int, total: int) -> float:
    return round(100 * count / total, 1) if total else 0.0


def _same_code(value: Any, code: Any) -> bool:
    if isinstance(value, bool) or isinstance(code, bool) or _stata_missing(value):
        return False
    try:
        return bool(value == code)
    except (TypeError, ValueError):
        return False


# CHANGED (2026-10-01, B2 new constructions): the variables whose result
# summary has the weights form (spec S5, the weight card).
WEIGHT_VARIABLES = schema_catalog.WEIGHT_VARIABLES

# CHANGED (2026-10-01, B2 new constructions, stage 3): the numbers card (spec
# S6). The bands and flags of CARD-RULES.md section 4, as half-open real
# intervals: (label, low, low included, high, high included), with None for
# an open end. The bands and the flags of one variable cover every real
# number once. A flag has its kind: impossible or implausible. Owner,
# 2026-09-30: "yes, lets have pre-defined bands, or maybe just do summary
# statistics... mean median min max SD".
#
# CHANGED (2026-10-02, domain flag): the age cap is the maximum of the age
# contract (owner: "Dont restrict the age!! Use 200 as the age cap"). An age
# below 0 or above the cap is a row of kind "outside": a table row with no
# line of its own, because the type_domain flag line of the card gives its
# count (owner: "It should just show me the numbers rather than deny the
# coding proposal").
_AGE_CAP = checker_layer.contract("age")["$defs"]["value"]["maximum"]
NUMBER_BANDS: dict[str, dict[str, tuple]] = {
    "age": {
        "bands": (("0-14", 0, True, 15, False), ("15-24", 15, True, 25, False),
                  ("25-64", 25, True, 65, False), ("65+", 65, True, _AGE_CAP, True)),
        "flags": (("below 0", None, False, 0, False, "outside"),
                  (f"above {_AGE_CAP:g}", _AGE_CAP, False, None, False, "outside")),
    },
    "whours": {
        "bands": (("0", 0, True, 0, True), ("1-14", 0, False, 15, False),
                  ("15-29", 15, True, 30, False), ("30-39", 30, True, 40, False),
                  ("40-48", 40, True, 49, False), ("49-60", 49, True, 61, False),
                  ("61-84", 61, True, 85, False), ("85-111", 85, True, 112, False)),
        "flags": (("112-167", 112, True, 168, False, "implausible"),
                  ("168+", 168, True, None, False, "impossible"),
                  ("below 0", None, False, 0, False, "impossible")),
    },
    "wage_no_compen": {
        "bands": (("0 or above", 0, True, None, False),),
        "flags": (("below 0", None, False, 0, False, "impossible"),),
    },
    # CHANGED (2026-10-04, build D2a): the hsize row of CARD-RULES.md
    # section 4, "1, 2, 3, 4, 5, 6, 7-9, 10+" with the flag "0 or below".
    # hsize is a whole count, so the flag holds every value below 1.
    "hsize": {
        "bands": (("1", 1, True, 2, False), ("2", 2, True, 3, False),
                  ("3", 3, True, 4, False), ("4", 4, True, 5, False),
                  ("5", 5, True, 6, False), ("6", 6, True, 7, False),
                  ("7-9", 7, True, 10, False), ("10+", 10, True, None, False)),
        "flags": (("0 or below", None, False, 1, False, "impossible"),),
    },
}
# A number with no bands: one band for every value.
_ANY_NUMBER = {"bands": (("with a value", None, False, None, False),), "flags": ()}
# Decision E2: "A number with 12 values or fewer ... shows one count for each
# value, like a categorical variable".
NUMBER_VALUE_LIMIT = 12
NUMBER_STATS = checker_layer.NUMBER_STATS


def _in_interval(value: float, low: Any, low_in: bool, high: Any,
                 high_in: bool) -> bool:
    if low is not None and (value < low or (value == low and not low_in)):
        return False
    if high is not None and (value > high or (value == high and not high_in)):
        return False
    return True


def numbers_variable(variable: str) -> bool:
    """True for a variable whose result has the numbers form: a numeric
    GLD value (data type numeric_*) with no contract value labels, other
    than weight and weight_q (spec S6)."""
    if variable in WEIGHT_VARIABLES:
        return False
    try:
        knowledge = _knowledge(variable)
    except ProposalExecutionError:
        return False
    return (str(knowledge.get("data_type") or "").startswith("numeric")
            and not knowledge.get("value_labels")
            and _target_kind(variable) == "numeric")


def _plain(number: float) -> int | float:
    return int(number) if number.is_integer() else number


number_stats = checker_layer.number_stats


def _numbers_summary(variable: str, values: Sequence[Any]) -> dict[str, Any]:
    """The numbers form of one result (spec S6, decisions E2 and B2-D17).

    ``values`` holds one count for each value when the nonmissing values
    have 12 distinct values or fewer. Else ``bands`` and ``flags`` count the
    values in the bands of CARD-RULES.md section 4 (one band for a variable
    with no bands), and ``stats`` holds the mean, the median, min, max and
    the sample SD. The nonmissing values are the in-universe values: the
    executor writes a value only inside the scope."""
    total = len(values)
    missing = other = 0
    numbers: list[float] = []
    for value in values:
        if _stata_missing(value):
            missing += 1
        elif checker_layer.numeric(value):
            numbers.append(float(value))
        else:
            other += 1
    distinct = sorted(set(numbers))
    summary: dict[str, Any] = {
        "form": "numbers", "total_rows": total, "missing_rows": missing,
        "distinct_values": len(distinct),
        "values": None, "bands": None, "flags": None, "stats": None,
    }
    if not other and len(distinct) <= NUMBER_VALUE_LIMIT:
        counts: dict[float, int] = {}
        for number in numbers:
            counts[number] = counts.get(number, 0) + 1
        summary["values"] = [{"value": _plain(number), "rows": counts[number]}
                             for number in distinct]
        return summary
    # CHANGED (2026-11-12, section 10): a second-job variable has the bands
    # of its primary counterpart (whours_2, wage_no_compen_2).
    rule = NUMBER_BANDS.get(schema_catalog.primary_of(variable), _ANY_NUMBER)
    bands = [[label, 0, low, low_in, high, high_in]
             for label, low, low_in, high, high_in in rule["bands"]]
    flags = [[label, 0, low, low_in, high, high_in, kind]
             for label, low, low_in, high, high_in, kind in rule["flags"]]
    outside = 0
    for number in numbers:
        row = next((item for item in [*bands, *flags]
                    if _in_interval(number, *item[2:6])), None)
        if row is None:
            outside += 1
        else:
            row[1] += 1
    summary["bands"] = [{"label": item[0], "rows": item[1]} for item in bands]
    summary["flags"] = [{"label": item[0], "kind": item[6], "rows": item[1]}
                        for item in flags]
    if outside:
        summary["flags"].append({"label": "outside the bands", "kind": "impossible",
                                 "rows": outside})
    if other:
        summary["flags"].append({"label": "not a number", "kind": "impossible",
                                 "rows": other})
    summary["stats"] = number_stats(numbers)
    return summary


def result_summary(
    variable: str,
    values: Sequence[Any],
    *,
    listed: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """The aggregate summary of one result, in one of three forms.

    ``codes``: a variable with contract value labels. Each code with its
    label and its rows, then Missing, then the rows outside the codes.
    ``values``: ``listed`` holds the documented category labels that the
    recode writes. Each of them with its rows, then the missing rows.
    ``counts``: the distinct count and the missing count only. CHANGED
    (2026-10-02, short text table): a short text result also holds
    ``values``, one count for each value (short_text_values).

    CHANGED (2026-10-01, B2 new constructions): ``weights`` for weight and
    weight_q (spec S5): the positive, zero, below-0 and missing rows, and
    the sum of the finite weights. A value that is not a finite number
    counts with the rows below 0, because neither can be a weight. The sum
    is the sum of the checker line weight_summary.

    CHANGED (2026-10-01, B2 new constructions, stage 3): ``numbers`` for a
    number with no contract value labels (spec S6, _numbers_summary). A
    string result keeps the counts form.
    """
    total = len(values)
    if variable in WEIGHT_VARIABLES:
        positive = zero = below = missing = 0
        weights: list[float] = []
        for value in values:
            if _stata_missing(value):
                missing += 1
            elif not checker_layer.numeric(value):
                below += 1
            else:
                weights.append(value)
                if value > 0:
                    positive += 1
                elif value == 0:
                    zero += 1
                else:
                    below += 1
        return {"form": "weights", "total_rows": total, "positive_rows": positive,
                "zero_rows": zero, "below_zero_rows": below,
                "missing_rows": missing, "weight_sum": float(sum(weights))}
    if numbers_variable(variable):
        return _numbers_summary(variable, values)
    labels = _knowledge(variable).get("value_labels")
    if isinstance(labels, list) and labels:
        counts = [0] * len(labels)
        missing = unexpected = 0
        for value in values:
            if _stata_missing(value):
                missing += 1
                continue
            index = next((position for position, item in enumerate(labels)
                          if _same_code(value, item.get("value"))), None)
            if index is None:
                unexpected += 1
            else:
                counts[index] += 1
        distribution = [
            {"code": item.get("value"), "label": item.get("label"),
             "rows": count, "percent": _percent_of(count, total)}
            for item, count in zip(labels, counts)
        ]
        distribution.append({"code": None, "label": "Missing", "rows": missing,
                             "percent": _percent_of(missing, total)})
        return {"form": "codes", "total_rows": total,
                "distribution": distribution, "unexpected_rows": unexpected}
    if listed is not None:
        counts_by_value = {value: 0 for value in listed}
        missing = 0
        for value in values:
            if _stata_missing(value):
                missing += 1
            elif isinstance(value, str) and value in counts_by_value:
                counts_by_value[value] += 1
            else:
                raise ProposalExecutionError(
                    f"The {variable} result holds a value outside its "
                    "recode targets")
        return {
            "form": "values", "total_rows": total,
            "distribution": [
                {"value": value, "rows": count,
                 "percent": _percent_of(count, total)}
                for value, count in counts_by_value.items()
            ],
            "missing_rows": missing,
        }
    distinct: dict[Any, int] = {}
    missing = 0
    for value in values:
        if _stata_missing(value):
            missing += 1
        else:
            key = _json_scalar(value, variable)
            distinct[key] = distinct.get(key, 0) + 1
    summary = {"form": "counts", "total_rows": total,
               "distinct_values": len(distinct), "missing_rows": missing}
    # CHANGED (2026-10-02, short text table): a text result with at most
    # TEXT_TABLE_VALUES distinct values, each at most TEXT_TABLE_CHARS
    # characters, keeps one count for each value, so the card tabulates it.
    # Owner, 2026-10-02: "For wave it should tabulate it not do this". A
    # longer list or a longer value keeps the counts only, because it can
    # hold free text.
    if short_text_values(distinct):
        summary["values"] = [{"value": key, "rows": distinct[key]}
                             for key in sorted(distinct)]
    return summary


# CHANGED (2026-10-02, short text table): the limits of a text result that
# the card tabulates (decision E2 gives 12 values for a number).
TEXT_TABLE_VALUES = 12
TEXT_TABLE_CHARS = 30


def short_text_values(values: Any) -> bool:
    """True when ``values`` holds 1 to TEXT_TABLE_VALUES texts, each of 1 to
    TEXT_TABLE_CHARS characters. A number or another type gives False."""
    held = list(values)
    return (0 < len(held) <= TEXT_TABLE_VALUES
            and all(isinstance(item, str) and 0 < len(item) <= TEXT_TABLE_CHARS
                    for item in held))


def _source_kind(column_types: Mapping[str, str] | None, source: Any,
                 variable: str) -> str:
    kind = (column_types or {}).get(source) if isinstance(source, str) else None
    if kind not in {"string", "numeric"}:
        raise ProposalExecutionError(
            f"The {variable} copy needs the trusted column type of its source")
    return kind


def _copy_source(value: Any, source: Mapping[str, Any], kind: str) -> Any:
    """The value of a copy source, or None when it is missing.

    A string source is missing only for "", as Stata's missing() reads it.
    A declared missing code gives missing. A text code compares exactly.
    """
    codes = source.get("missing_codes") or []
    if kind == "string":
        if value is None or (not isinstance(value, str) and _missing(value)):
            return None
        if value == "" or any(isinstance(code, str) and value == code
                              for code in codes):
            return None
        return value
    if _missing(value) or _has(value, codes):
        return None
    return value


def execute_variable(
    proposal: Mapping[str, Any],
    before: Mapping[str, Sequence[Any]],
    *,
    dependency_columns: Optional[Mapping[str, Sequence[Any]]] = None,
    dependency_revisions: Optional[Mapping[str, str]] = None,
    copy_inputs: bool = True,
    column_types: Optional[Mapping[str, str]] = None,
    categorical_profiles: Optional[Mapping[str, Any]] = None,
    approved_columns: Optional[Mapping[str, Sequence[Any]]] = None,
    column_formats: Optional[Mapping[str, str]] = None,
    household_period: Optional[Sequence[Any]] = None,
) -> LstatusExecution | VariableExecution:
    """Execute one schema-valid proposal of any active variable.

    ``lstatus`` goes to ``execute_lstatus`` without a change, so the
    labor-age gate runs for lstatus only. ``column_types`` gives the kind of
    each source column. ``categorical_profiles`` is the hash-checked profile
    of the payload; it decides whether the summary may list the recode
    targets. Each error message holds names and fixed text only.

    CHANGED (2026-09-30, B1 run loop): ``approved_columns`` are trusted
    approved GLD columns outside the declared dependencies, for example the
    approved lstatus for a job variable. They go into ``after``, so the
    checker reads them. After the construction and the household fill, the
    fixed lines of the template block run with the dependency columns and
    the approved columns as inputs (template_adapter.fixed_rules).

    CHANGED (2026-10-01, B2 new constructions): a construction with an
    operation of the closed set (schema_catalog.OPERATIONS) runs with its
    Python form (constructions.row_function). Decision E1: "The new
    constructions are a closed set of operations that code runs."
    ``column_formats`` gives the trusted display format of each column, so a
    date operation knows a Stata daily date (%td) from a datetime (%tc). A
    derived operation (isic_broad_group, isco_major_group) reads its detailed
    variable from ``approved_columns``. The strategy branches do not run for
    an operation, and the fixed lines of the block run after it, as after
    any construction. A source value that the operation cannot format counts
    in unmapped_rows.

    CHANGED (2026-10-08, the education-age rule): a variable of the template
    section "Correction min age" leaves out each person with a known
    approved age below the approved ed_mod_age (_education_age_rows). The
    display holds the status of the rule (EDUCATION_AGE_GATE).

    CHANGED (2026-11-04, rotation panel): ``household_period`` holds the
    trusted time parts (column, width) of a rotation panel, from the key
    plan of the run (code_built.household_period_for). hsize then counts,
    and the head rule of relationharm then ranks, the people with the same
    approved hhid in each period (constructions.household_period_key). The
    approved hhid itself does not change. Owner, 2026-11-03: "if rotation
    panel, we need to code hhid and pid without the time component."
    """
    if not isinstance(proposal, Mapping):
        raise ProposalExecutionError("proposal must be a mapping")
    try:
        period_parts = constructions.period_parts(household_period)
    except constructions.OperationError as error:
        raise ProposalExecutionError(str(error)) from None
    if proposal.get("variable") == "lstatus":
        return execute_lstatus(
            proposal, before, dependency_columns=dependency_columns,
            dependency_revisions=dependency_revisions, copy_inputs=copy_inputs,
            approved_columns=approved_columns,
            column_types=column_types,
        )
    proposal_copy = copy.deepcopy(dict(proposal))
    # CHANGED (2026-11-15, the column types): a text weight source gets the
    # key conversion, and a code gets the type of its column, as in the
    # stored proposal (schema_catalog.match_column_types). A saved proposal
    # of before gets them here too.
    proposal_copy = schema_catalog.match_column_types(
        proposal_copy, dict(column_types or {}))[0]
    variable = proposal_copy.get("variable")
    if (not isinstance(variable, str)
            or variable not in schema_catalog.catalog_scopes()["active"]):
        raise ProposalExecutionError(
            "The executor accepts an active catalog variable only")

    base_columns = _prepare_columns(before, label="before", copy_inputs=copy_inputs)
    dependency_values = _prepare_columns(
        dependency_columns or {}, label="dependency_columns",
        copy_inputs=copy_inputs,
    )
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): a declared
    # dependency equal to the assembled column with its name is accepted.
    _refuse_dependency_overlap(base_columns, dependency_values)
    approved_values, approved_extra = _approved_inputs(
        approved_columns, base_columns, dependency_values, variable,
        copy_inputs=copy_inputs)
    row_count = _row_count(base_columns, dependency_values, approved_values)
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
    for name, revision in revisions.items():
        if not isinstance(revision, str) or len(revision) != 64 or any(
            character not in "0123456789abcdef" for character in revision
        ):
            raise ProposalExecutionError(
                f"Dependency revision for {name} is not a lowercase SHA-256"
            )
    try:
        schema_catalog.validate_proposal(
            proposal_copy, available_columns=set(base_columns)
        )
    except Exception as error:
        raise ProposalExecutionError(
            f"The {variable} proposal failed local validation ({type(error).__name__})"
        ) from error

    after = dict(base_columns)
    after.update(dependency_values)
    after.update(approved_extra)
    preserved = proposal_copy.get("preserve_and_compare", {}).get(
        "preserved_names", [])
    for item in preserved:
        source_id, alias = item["source_id"], item["name"]
        if source_id not in base_columns:
            raise ProposalExecutionError(
                f"Provided source {source_id} is unavailable for preservation"
            )
        if alias in after:
            raise ProposalExecutionError(f"Preservation alias already exists: {alias}")
        after[alias] = copy.deepcopy(list(base_columns[source_id]))
    # CHANGED (2026-11-14, text weight): a text source of a weight proposal
    # with the key conversion is read as a number (_number_view). The copy
    # and the formula then read a number column. ``after`` keeps the text.
    # proposal_copy is a deep copy, so its missing codes can change.
    proposal_copy, base_columns, column_types, number_reads = _number_view(
        proposal_copy, base_columns, column_types)

    construction = proposal_copy.get("construction")
    strategy = construction.get("strategy") if construction else None
    operation = constructions.operation_of(construction)
    # CHANGED (2026-10-04, routes for every category variable): the routes
    # of a category variable run with the route walk of lstatus. Owner,
    # 2026-10-04: "ok but isnt this just borrowing from the code of lstatus
    # rather than starting from scratch", then "yes do that".
    # CHANGED (2026-10-05, the number routes): ROUTE_VARIABLES holds the
    # number route variables too, so their routes take the same walk.
    routed = (strategy == ROUTE_STRATEGY and operation is None
              and variable in schema_catalog.ROUTE_VARIABLES)
    if strategy is not None and strategy not in _VARIABLE_STRATEGIES \
            and operation is None and not routed:
        raise ProposalExecutionError(
            f"Unsupported {variable} construction strategy: {strategy}"
        )
    preserved_target = any(item["source_id"] == variable for item in preserved)
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): an unresolved
    # proposal has no construction, so nothing replaces the raw column. Its
    # result is missing, and a person cannot approve it (spec R6).
    if (variable in base_columns
            and construction is not None
            and strategy != "verified_gld_variable_retained"
            and not preserved_target):
        raise ProposalExecutionError(
            f"An existing {variable} input must be preserved under an approved alias"
        )

    target_kind = _target_kind(variable)
    sources = {item["id"]: item for item in proposal_copy.get("sources", [])}
    source_id = construction.get("source_id") if construction else None
    source = sources.get(source_id, {}) if source_id is not None else {}
    conversion = None
    source_kind = None
    operation_row = None
    if operation is not None:
        # CHANGED (2026-10-01, B2 new constructions): the operation inputs
        # are checked before the row loop, and no strategy branch runs.
        # CHANGED (2026-10-01, B4b simulation fix F1): an approved output
        # that the operation reads (schema_catalog.operation_reads) may also
        # be a declared dependency, when a condition of the proposal names
        # it. The operation then reads the declared column. Before, it gave
        # "The approved empstat column is unavailable".
        declared_reads = {
            name: dependency_values[name]
            for name in schema_catalog.operation_reads(proposal_copy)
            if name in dependency_values}
        try:
            operation_row = constructions.row_function(
                proposal_copy, base_columns, column_types=column_types,
                column_formats=column_formats,
                approved_columns={**approved_values, **declared_reads},
                household_period=period_parts)
        except constructions.OperationError as error:
            raise ProposalExecutionError(str(error)) from None
    elif strategy in {"verified_gld_variable_retained", "direct_copy"}:
        if source_id not in base_columns:
            raise ProposalExecutionError(f"The selected {variable} source is unavailable")
        source_kind = _source_kind(column_types, source_id, variable)
        conversion = (construction.get("conversion", "identity")
                      if strategy == "direct_copy" else "identity")
        if strategy == "verified_gld_variable_retained" and source_id != variable:
            # The Stata block keeps a retained column under its own name only.
            raise ProposalExecutionError(
                f"A retained {variable} column must be the column {variable}")
        if conversion == "identity" and source_kind != target_kind:
            # The Stata block confirms the source kind and fails otherwise.
            raise ProposalExecutionError(
                f"The {variable} copy needs a {target_kind} source column")
        if conversion == "lossless_numeric" and target_kind != "numeric":
            raise ProposalExecutionError(
                f"A numeric conversion cannot construct the text {variable}")
        if conversion == "lossless_string" and target_kind != "string":
            raise ProposalExecutionError(
                f"A text conversion cannot construct the numeric {variable}")
        if conversion not in {"identity", "lossless_numeric", "lossless_string"}:
            raise ProposalExecutionError(
                f"Unsupported {variable} copy conversion")
    if strategy == "recode_or_standardize" and operation is None:
        if source_id not in base_columns:
            raise ProposalExecutionError(f"The selected {variable} source is unavailable")
        # CHANGED (2026-09-30, B1 run loop): the recode takes the unmapped
        # rule of its output schema. Spec R9: "the executor accepts the
        # unmapped rule of its output schema". industry_orig keeps a source
        # code with no mapping row.
        unmapped_rule = schema_catalog.recode_unmapped_rule(variable)
        # CHANGED (2026-10-27, the card agent marks): a recode that the
        # person directed may keep a code with no mapping row
        # (preserve_nonmissing_source) or leave it missing. Every other
        # recode keeps the rule of its output schema. Owner, 2026-10-26:
        # "Don't add a check on what I'm saying."
        if schema_catalog.directed(schema_catalog.person_parts(proposal_copy),
                                   "/construction") \
                and construction.get("unmapped") in (
                    schema_catalog.KEEP_UNMAPPED, "missing_and_flag"):
            unmapped_rule = construction.get("unmapped")
        if construction.get("unmapped") != unmapped_rule:
            if unmapped_rule == "missing_and_flag":
                raise ProposalExecutionError(
                    f"The {variable} recode must leave an unmapped code missing")
            raise ProposalExecutionError(
                f"The {variable} recode must keep an unmapped source code")
        for row in construction.get("mapping") or []:
            for code in row.get("source_codes") or []:
                if isinstance(code, str) and not code.strip():
                    # Stata compares a blank text exactly, and the checker
                    # reads it as missing, so the two would differ.
                    raise ProposalExecutionError(
                        f"A {variable} recode row cannot map a blank text code")
        # CHANGED (2026-10-27, the card agent marks): a numeric variable that
        # keeps a code with no mapping row copies the source as a number, as
        # the Stata block does (template_adapter: the identity copy). The
        # source must then be a number column.
        if construction.get("unmapped") == "preserve_nonmissing_source" \
                and target_kind == "numeric" \
                and _source_kind(column_types, source_id, variable) != "numeric":
            raise ProposalExecutionError(
                f"The {variable} recode keeps a source code, so it needs a "
                "number source column")
    # CHANGED (2026-10-05, the minimum ages from the data): the operation
    # data_minimum has the strategy fixed_value_or_metadata and no value,
    # because code computes the value (constructions.row_function).
    if strategy == "fixed_value_or_metadata" and operation is None \
            and "value" not in construction:
        raise ProposalExecutionError(f"The {variable} fixed value is missing")

    # CHANGED (2026-09-30, household fill): the fill runs after the copy or
    # the recode. Each key must be an assembled column.
    fill = construction.get("household_fill") if construction else None
    fill_keys: list[str] = []
    if fill is not None:
        if strategy not in {"direct_copy", "recode_or_standardize"}:
            raise ProposalExecutionError(
                f"The {variable} household fill needs a copy or a recode")
        fill_keys = [str(name) for name in fill.get("key_source_ids") or []]
        absent = [name for name in fill_keys if name not in base_columns]
        if absent or not fill_keys:
            raise ProposalExecutionError(
                f"A household key column of {variable} is unavailable: "
                + ", ".join(absent))

    # CHANGED (2026-10-05, the number routes): the column of each route that
    # gives the value of a column is an assembled number column. The Stata
    # block copies it into a double, so a text column cannot run.
    route_columns = (route_chain.route_value_columns(construction)
                     if routed else {})
    for column in sorted(set(route_columns.values())):
        if column not in base_columns:
            raise ProposalExecutionError(
                f"The {variable} route column {column} is unavailable")
        if (column_types or {}).get(column) != "numeric":
            raise ProposalExecutionError(
                f"A {variable} route takes the column {column}, which is not a "
                "number column")

    interpreter = _Interpreter(proposal_copy, base_columns, dependency_values)
    scope = proposal_copy.get("scope", {}).get("applies_if", {"always": True})
    values: list[Any] = [None] * row_count
    in_scope = [False] * row_count
    out_of_scope_rows = scope_unknown_rows = unmapped_rows = 0
    counted = _answered_anyway_columns(proposal_copy)
    answered_anyway_rows = 0
    # CHANGED (2026-10-04, routes for every category variable): the shared
    # walk of lstatus, its counts, and the answers of the people whom no
    # route fits (route_misses).
    routes = construction.get("routes", []) if routed else []
    route_walk = checker_layer.RouteDiagnostics(
        routes, proposal_copy.get("questions", [])) if routed else None
    route_counts = [0] * len(routes)
    # CHANGED (2026-10-04, the route table after the template lines): the
    # index of the route of each row, for the counts after the lines.
    chosen: list[Optional[int]] = [None] * row_count
    # CHANGED (2026-10-04, the route table after the head rule): the walk
    # outcome of each row that got no value ("no_route" or "unknown").
    missed: list[Optional[str]] = [None] * row_count
    unresolved_route_rows = no_true_route_rows = 0
    misses = RouteMisses(proposal_copy) if routed else None
    # CHANGED (2026-10-05, the number routes): the people of each route that
    # takes a column whose value is blank or a declared missing code. They
    # stay blank, and no later route runs for them, as in the Stata block.
    route_blank = [0] * len(routes)
    # CHANGED (2026-10-08, the education-age rule): a person with a known
    # approved age below the approved ed_mod_age is outside the universe of
    # an education variable. The person gets no value, as after the
    # template lines "Correction min age", and counts with "not asked". A
    # person with no age keeps the value (`!missing(age)`). With age or
    # ed_mod_age not approved, the rule is pending and nobody moves.
    age_rule, below = _education_age_rows(
        variable, row_count, {**dependency_values, **approved_values})
    age_rule_rows = 0
    # CHANGED (2026-10-08, the lstatus universe): on a route result with the
    # template line "lstatus != k" and the approved lstatus, a person outside
    # the group is outside the universe of the card. The person counts with
    # "not asked" (out_of_scope_rows), and in ``group_rows``. No route walks
    # for the person, because the line clears the value in every case, so
    # the values do not change. The person does not count as answered
    # anyway: an unemployed person can answer a job search question.
    # CHANGED (2026-10-08, the lstatus universe, check round 1): on every
    # result, not only on a route result. The owner's request names no form
    # of card, and a recode, a copy or an operation of a "one question"
    # variable has the same template line. On a result with no routes, the
    # value of a person outside the group with a true scope is still
    # computed, so the household fill and the unmapped count do not change.
    # The template line then clears the value, as before.
    group_rule, outside_group = _outside_group(
        variable, {**dependency_values, **approved_values})
    group_rows = 0
    # CHANGED (2026-10-09, the lstatus group): the people outside the group
    # whose value the proposal gives before the group rule blanks it
    # ("answered" of TEMPLATE_UNIVERSE). The card adds them to "of which
    # answered anyway" and flags them. On a route result no route walks for
    # them, so a walk of its own gives the count, and no count of the card
    # changes. Owner, 2026-10-09: "if there are outside lf or non employed w
    # values we should just show that in the numbers ... Just flag that".
    group_walk = checker_layer.RouteDiagnostics(
        routes, proposal_copy.get("questions", [])) \
        if routed and outside_group is not None else None
    group_answered = 0
    # CHANGED (2026-11-21, weighted route counts): the place of each row in
    # the route table, for the weighted counts of the card (RoutePlaces).
    places = _new_places(row_count, len(routes)) if route_walk is not None else None
    answered_rows: list[int] = []
    group_answered_rows: list[int] = []
    for row in range(row_count):
        applicable = interpreter.condition(scope, row)
        if applicable is False or applicable is _NOT_APPLICABLE:
            out_of_scope_rows += 1
            said = _answered(counted, base_columns, row)
            answered_anyway_rows += said
            if places is not None:
                places[row] = PLACE_OUTSIDE
                if said:
                    answered_rows.append(row)
            continue
        if below is not None and below[row]:
            out_of_scope_rows += 1
            said = _answered(counted, base_columns, row)
            answered_anyway_rows += said
            age_rule_rows += 1
            if places is not None:
                places[row] = PLACE_OUTSIDE
                if said:
                    answered_rows.append(row)
            continue
        outside = outside_group is not None and outside_group[row]
        if outside:
            out_of_scope_rows += 1
            group_rows += 1
            if places is not None:
                places[row] = PLACE_OUTSIDE
            if applicable is None:
                continue
            if group_walk is not None:
                gives = _route_gives(group_walk, interpreter, row, route_columns)
                group_answered += gives
                if gives and places is not None:
                    group_answered_rows.append(row)
                continue
        elif applicable is None:
            scope_unknown_rows += 1
            if places is not None:
                places[row] = PLACE_SCOPE_UNKNOWN
            continue
        in_scope[row] = applicable is True
        if strategy is None:
            continue
        if route_walk is not None:
            index, outcome = route_walk.walk(interpreter, row)
            if outcome == "assigned" and index in route_columns:
                value = interpreter.source_value(route_columns[index], row)
                if value is _UNKNOWN or _missing(value):
                    route_blank[index] += 1
                    if places is not None:
                        places[row] = route_blank_place(index)
                else:
                    values[row] = copy.deepcopy(value)
                    route_counts[index] += 1
                    chosen[row] = index
                    if places is not None:
                        places[row] = index
            elif outcome == "assigned":
                values[row] = copy.deepcopy(
                    route_walk.routes[index]["assign"]["value"])
                route_counts[index] += 1
                chosen[row] = index
                if places is not None:
                    places[row] = index
            elif outcome == "unknown":
                unresolved_route_rows += 1
                missed[row] = "unknown"
                if places is not None:
                    places[row] = PLACE_UNDECIDED
            else:
                no_true_route_rows += 1
                missed[row] = "no_route"
                misses.add(interpreter, row)
                if places is not None:
                    places[row] = PLACE_NO_ROUTE
            continue
        if operation_row is not None:
            try:
                values[row], counted_row = operation_row(row)
            except constructions.OperationError as error:
                raise ProposalExecutionError(str(error)) from None
            # CHANGED (2026-10-09, the lstatus group): the unmapped count
            # takes the people asked only, so the flag "Observed source
            # code was not mapped" does not count a person outside the
            # group, whom the card counts with "not asked".
            unmapped_rows += int(counted_row) * (not outside)
            continue
        if strategy == "fixed_value_or_metadata":
            values[row] = copy.deepcopy(construction["value"])
            continue
        if strategy == "recode_or_standardize":
            value = interpreter.source_value(source_id, row)
            if value is _UNKNOWN:
                raise ProposalExecutionError(
                    f"The selected {variable} source is unavailable")
            # CHANGED (2026-09-30, B1 run loop): a recode that keeps an
            # unmapped code copies the source first in Stata, so it reads a
            # blank as the copy does: a text of spaces is a value.
            keeps = construction.get("unmapped") == "preserve_nonmissing_source"
            if (_stata_missing(value) if keeps else _missing(value)):
                continue
            matches = [item["target"] for item in construction["mapping"]
                       if _has(value, item["source_codes"])]
            if len(matches) > 1:
                raise ProposalExecutionError(
                    f"One source value matches more than one {variable} recode row"
                )
            if matches:
                values[row] = copy.deepcopy(matches[0])
            elif construction.get("unmapped") == "preserve_nonmissing_source":
                # The Stata block copies the source as text first, then the
                # mapping rows replace the listed codes.
                # CHANGED (2026-10-27, the card agent marks): a numeric
                # variable keeps the number, as its Stata block copies it.
                if target_kind == "numeric":
                    values[row] = copy.deepcopy(value)
                else:
                    values[row] = (value if isinstance(value, str)
                                   else _whole_text(value, variable))
            elif not outside:
                # CHANGED (2026-10-09, the lstatus group): the people asked
                # only, as for an operation above.
                unmapped_rows += 1
            continue
        value = _copy_source(base_columns[source_id][row], source, source_kind)
        if value is None:
            continue
        if conversion == "lossless_numeric":
            values[row] = _lossless_numeric(value, variable)
        elif conversion == "lossless_string" and source_kind == "numeric":
            values[row] = _whole_text(value, variable)
        else:
            values[row] = copy.deepcopy(value)

    fill_counts = None
    if fill is not None:
        # unmapped_rows keeps the count before the fill.
        values, fill_counts = checker_layer.household_fill(
            values, {name: base_columns[name] for name in fill_keys}, in_scope)
    # CHANGED (2026-10-02, build D head rule): code gives each household
    # exactly one head after the relationharm construction and the fill, and
    # before the fixed lines, as the Stata block does. Owner, 2026-10-02:
    # "So there should be one household head... Its the spouse thats next as
    # household head." The rule reads the approved hhid, pid, male and age
    # (schema_catalog.NEEDS), never a raw column.
    head_counts = None
    # CHANGED (2026-10-03, household list): the codes before the rule give
    # the "before" column of the card, and the rule gives the rows of
    # household-heads.csv. Owner, 2026-10-03: "I thinks its better to
    # present it like that before the code and after the code".
    head_before = None
    head_list: list = []
    # CHANGED (2026-10-04, the route table after the head rule): on a route
    # result, the routes count after the rule, and the people whose code the
    # rule changed get rows of their own (_head_rule_rows).
    head_rows = None
    if variable == "relationharm" and construction is not None:
        trusted = {**dependency_values, **approved_values}
        absent = [name for name in checker_layer.HEAD_INPUTS
                  if name not in trusted]
        if absent:
            raise ProposalExecutionError(
                "The relationharm head rule needs the approved "
                + ", ".join(absent))
        head_before = result_summary(
            variable, values,
            listed=_listed_targets(proposal_copy, categorical_profiles))
        ruled = values
        head_inputs = {name: trusted[name] for name in checker_layer.HEAD_INPUTS}
        if period_parts:
            # CHANGED (2026-11-04, rotation panel): the rule ranks the people
            # of the household of one period. It gets that key under the
            # input name hhid, so household-heads.csv lists the key that the
            # rule grouped by.
            try:
                head_inputs["hhid"] = constructions.household_period_key(
                    trusted["hhid"], base_columns, period_parts)
            except constructions.OperationError as error:
                raise ProposalExecutionError(str(error)) from None
        values, head_counts = checker_layer.household_head(
            values, head_inputs, in_scope, listing=head_list)
        if route_walk is not None:
            head_rows = _head_rule_rows(ruled, values, chosen, missed,
                                        route_counts)
            # CHANGED (2026-11-21, weighted route counts): a person whose
            # code the head rule changed has the place of the rule.
            if places is not None:
                for row, (old, new) in enumerate(zip(ruled, values)):
                    if not checker_layer.equal(old, new):
                        places[row] = (PLACE_HEAD_NEW
                                       if checker_layer.equal(new, checker_layer.HEAD_CODE)
                                       else PLACE_HEAD_OTHER)
    # CHANGED (2026-09-30, B1 run loop): the fixed lines of the template
    # block, for example `replace empstat = . if lstatus != 1`. A line whose
    # input is not given stays pending, and the values do not change.
    # CHANGED (2026-10-04, the route table after the template lines): on a
    # route result, each route count loses the people that a line cleared,
    # and each line that cleared people gets a count. The values do not
    # change.
    # CHANGED (2026-10-09, the lstatus group): a person outside the group
    # with a value here has the value of the proposal, which the group rule
    # then blanks.
    if outside_group is not None:
        valued = [row for row in range(row_count)
                  if outside_group[row] and not checker_layer.stata_missing(values[row])]
        group_answered += len(valued)
        group_answered_rows += valued
    cleared_rows: list = []
    values, _cleared, _pending = _apply_fixed_rules(
        variable, values, {**dependency_values, **approved_values},
        cleared_rows=cleared_rows)
    template_cleared = (_template_cleared(cleared_rows, chosen, route_counts)
                        if route_walk is not None else [])

    revision = _result_revision(values, variable)
    # CHANGED (2026-11-21, weighted route counts): the template lines move
    # their people to their own rows of the route table.
    if places is not None and not _place_template_lines(places, cleared_rows):
        places = None
    _keep_places(variable, revision, places, answered_rows, group_answered_rows)
    after[variable] = values
    result = proposal_runtime.ExecutionResult(
        after=after,
        result_revision=revision,
        dependency_revisions=revisions,
    )
    display = {
        "variable": variable,
        "strategy": strategy,
        "total_rows": row_count,
        "summary": result_summary(
            variable, values,
            listed=_listed_targets(proposal_copy, categorical_profiles)),
        "out_of_scope_rows": out_of_scope_rows,
        "scope_unknown_rows": scope_unknown_rows,
        "unmapped_rows": unmapped_rows,
        "answered_anyway_rows": answered_anyway_rows,
        "result_revision": revision,
    }
    if age_rule is not None:
        # CHANGED (2026-10-08, the education-age rule): the status of the
        # rule and the people that it took out of the universe.
        display[EDUCATION_AGE_GATE] = {"status": age_rule, "rows": age_rule_rows}
    number_missing: set[int] = set()
    if variable in WEIGHT_VARIABLES:
        # CHANGED (2026-11-14, text weight): the count of each reason that
        # set a weight to missing, in the scope. A row counts once: a text
        # that is not a number and a weight that stays missing. Counts and
        # trusted column names only.
        reads = []
        for name, rows in number_reads.items():
            mine = [row for row in rows if in_scope[row] and row not in number_missing
                    and checker_layer.stata_missing(values[row])]
            number_missing.update(mine)
            reads.append({"column": name, "not_a_number_rows": len(mine)})
        if reads:
            display[NUMBER_READS] = reads
        display[NOT_POSITIVE_ROWS] = sum(
            len(rows) for rule, rows in cleared_rows if rule[0] == "not_positive")
    if route_walk is not None:
        # CHANGED (2026-10-04, routes for every category variable): the
        # route counts of the card, as for lstatus. Counts, codes and names
        # only.
        display["route_counts"] = [
            {"index": index + 1, "assigned_value": route["assign"].get("value"),
             "count": count}
            for index, (route, count) in enumerate(zip(route_walk.routes,
                                                       route_counts))]
        display["unresolved_route_rows"] = unresolved_route_rows
        display["no_true_route_rows"] = no_true_route_rows
        # CHANGED (2026-10-05, the number routes): one count for each route
        # that takes a column, in route order: its people with a blank value.
        if variable in schema_catalog.NUMBER_ROUTE_VARIABLES:
            display[ROUTE_BLANK] = [{"route": index + 1, "rows": route_blank[index]}
                                    for index in sorted(route_columns)]
        if template_cleared:
            display["template_cleared"] = template_cleared
        if head_rows is not None:
            display["head_rule_rows"] = head_rows
        for name in _ROUTE_STATE_DISPLAY:
            display[name] = int(route_walk.counts.get(name, 0))
        display["route_misses"] = misses.summary()
        # CHANGED (2026-10-04, routes build, addition D): the counts of each
        # data step of a chain from the data, computed by code from the
        # bound columns. Owner, 2026-10-04: "it should imply the route based
        # on the missing, or near missing responses". Counts and the codes
        # of the filter column only.
        if route_chain.data_routes(proposal_copy):
            display["chain_steps"] = route_chain.step_counts(
                proposal_copy, base_columns)
    # CHANGED (2026-10-08, the lstatus universe): the template line of the
    # group and the people outside the group whose scope is true or
    # unknown. They are among the people outside the universe.
    # CHANGED (2026-10-08, the lstatus universe, check round 1): on every
    # result with the line and the approved lstatus, not only on a route
    # result.
    # CHANGED (2026-10-09, the lstatus group): and "answered", the people
    # outside the group whose value the proposal gave before the group rule
    # blanked it.
    if group_rule is not None:
        display[TEMPLATE_UNIVERSE] = {"rule": list(group_rule),
                                      "rows": group_rows,
                                      "answered": group_answered}
    if fill_counts is not None:
        display["household_fill"] = fill_counts
    if head_counts is not None:
        display["household_head"] = head_counts
        # CHANGED (2026-10-03, household list): the summary of the codes
        # before the rule (counts only), and the rows of household-heads.csv.
        # The rows hold the hhid and the pid. They are the one part of the
        # display that is not an aggregate: proposal_review writes them to
        # household-heads.csv only, never to result.json.
        display["household_head_before"] = head_before
        display["household_list"] = tuple(head_list)
    if operation is not None:
        display["operation"] = operation
        # CHANGED (2026-10-09, the lstatus group, after the rebase onto the
        # arithmetic operation): the counts of an operation take the people
        # asked only. A person outside the lstatus group counts with "not
        # asked", so a count of the person here made the card contradict
        # itself: the formula lines did not add up to the Blank row, and
        # the review refused the result. ``asked`` leaves the person out,
        # and so do the template lines that cleared the person.
        asked = [inside and not (outside_group is not None and outside_group[row])
                 for row, inside in enumerate(in_scope)]
        asked_cleared = [(rule, [row for row in rows if asked[row]])
                         for rule, rows in cleared_rows]
        # The codes whose division depends on the pad direction, when no
        # evidence decides the width. Codes and counts only.
        shift = constructions.pad_direction(proposal_copy, base_columns, asked)
        if shift is not None:
            display["pad_direction"] = shift
        # CHANGED (2026-10-04, build D2b): the counts of a crosswalk: the
        # codes and the people with one target, with two or more targets and
        # not in the table. Owner, 2026-10-04: "1 2 6 7 ... I think pretty
        # much they are all important". Codes and counts only.
        crosswalk = constructions.crosswalk_summary(proposal_copy, base_columns,
                                                    asked)
        if crosswalk is not None:
            display["crosswalk"] = crosswalk
        # CHANGED (2026-10-08, the arithmetic operation): the counts of a
        # formula: the people of each blank reason, the people that the
        # template lines cleared, and the people whose blank zero column
        # counted as 0. Counts and column names only.
        # CHANGED (2026-11-14, text weight): the rows of a weight that the
        # card counts as "not a number" or "0 or less" are not blank
        # outcomes of the formula, so the counts leave them out.
        arithmetic = constructions.arithmetic_summary(
            proposal_copy, base_columns,
            [inside and row not in number_missing for row, inside in enumerate(asked)],
            values,
            [(rule, rows) for rule, rows in asked_cleared if rule[0] != "not_positive"])
        if arithmetic is not None:
            display["arithmetic"] = arithmetic
    return VariableExecution(result=result, display=display)


class VariableRuntimeExecutor:
    """Adapt ``execute_variable`` to ``proposal_runtime.run_submission``.

    Like ``LstatusRuntimeExecutor``, it never interprets the rendered block.
    It uses only the validated proposal captured at construction time.
    """

    def __init__(
        self,
        proposal: Mapping[str, Any],
        before: Mapping[str, Sequence[Any]],
        *,
        dependency_columns: Optional[Mapping[str, Sequence[Any]]] = None,
        dependency_revisions: Optional[Mapping[str, str]] = None,
        copy_inputs: bool = True,
        column_types: Optional[Mapping[str, str]] = None,
        categorical_profiles: Optional[Mapping[str, Any]] = None,
        approved_columns: Optional[Mapping[str, Sequence[Any]]] = None,
        column_formats: Optional[Mapping[str, str]] = None,
        household_period: Optional[Sequence[Any]] = None,
    ) -> None:
        self._proposal = copy.deepcopy(dict(proposal))
        # CHANGED (2026-11-04, rotation panel): the trusted time parts of
        # the household of one period (execute_variable).
        self._household_period = tuple(household_period or ())
        self._before = _prepare_columns(
            before, label="before", copy_inputs=copy_inputs
        )
        self._dependency_columns = _prepare_columns(
            dependency_columns or {}, label="dependency_columns",
            copy_inputs=copy_inputs,
        )
        self._dependency_revisions = copy.deepcopy(dict(dependency_revisions or {}))
        # CHANGED (2026-09-30, B1 run loop): the approved columns of the run.
        self._approved_columns = _prepare_columns(
            approved_columns or {}, label="approved_columns",
            copy_inputs=copy_inputs,
        )
        self._column_types = dict(column_types or {})
        # CHANGED (2026-10-01, B2 new constructions): the trusted display
        # formats, for the date operations.
        self._column_formats = dict(column_formats or {})
        self._categorical = (copy.deepcopy(dict(categorical_profiles))
                             if isinstance(categorical_profiles, Mapping) else None)
        self.last_execution: Optional[LstatusExecution | VariableExecution] = None

    def __call__(self, rendered_block: str) -> proposal_runtime.ExecutionResult:
        if not isinstance(rendered_block, str):
            raise ProposalExecutionError("The trusted rendered block must be text")
        self.last_execution = execute_variable(
            self._proposal,
            self._before,
            dependency_columns=self._dependency_columns,
            dependency_revisions=self._dependency_revisions,
            copy_inputs=False,
            column_types=self._column_types,
            categorical_profiles=self._categorical,
            approved_columns=self._approved_columns,
            column_formats=self._column_formats,
            household_period=self._household_period,
        )
        return self.last_execution.result
