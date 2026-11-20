"""Deterministic checks of proposals and locally computed harmonization columns.

The caller supplies in-memory columns and trusted run context. This module never
opens a path supplied by a proposal, runs model code, or changes survey values.
A passing schema is not semantic approval: missing evidence stays visible as a
review/blocked finding. Reports contain counts and column names, never row values.
"""
from __future__ import annotations

from collections import Counter
import contextlib
from functools import lru_cache
import hashlib
import json
import math
from numbers import Integral, Real
from pathlib import Path
import re
from typing import Any, Mapping, Sequence
import unicodedata

try:
    from . import schema_catalog
except ImportError:
    import schema_catalog

ROOT = Path(__file__).resolve().parents[2] / 'Environment Prepping' / 'GLD Schema'
GROUPS = {
    'survey_metadata': 'countrycode survname survey vermast veralt harmonization year int_year int_month icls_v isco_version isic_version',
    'ids_panel': 'hhid pid wave panel',
    'weight': 'weight weight_q',
    # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey.
    # The deferred loop below registers it with the deferred rule.
    'geography': 'urban subnatid1',
    'age': 'age',
    'relationship_hsize': 'relationharm relationcs hsize',
    'demography': 'male',
    'marital_age': 'marital',
    'education': 'ed_mod_age school literacy educat7 educat_orig',
    'labor_routing': 'minlaborage lstatus potential_lf nlfreason',
    'employment_arrangement': 'empstat empstat_2 ocusec ocusec_2',
    'employed_binary': 'contract underemployment',
    'interval_bounds': 'firmsize_l firmsize_u unempldur_l unempldur_u',
    'work_time': 'whours whours_2 t_hours_others t_hours_total',
    'job_count': 'njobs',
    'classification': 'industry_orig industry_orig_2 occup_orig occup_orig_2 industrycat_isic industrycat_isic_2 occup_isco occup_isco_2 industrycat10 industrycat10_2 occup occup_2',
    'wage': 'wage_no_compen unitwage wage_no_compen_2 unitwage_2',
}
CATALOG_SCOPES = schema_catalog.catalog_scopes()
DERIVATIVES = CATALOG_SCOPES['automatic']
DEFERRED = CATALOG_SCOPES['deferred']
# CHANGED (2026-09-29, check cleanup): the all-missing flag is gone. The
# eligible-coverage count of labor status says the same.
# CHANGED (2026-10-27, check audit): 'evidence' left the common checks with
# its finding.
COMMON_CHECKS = ('proposal', 'revision', 'sources', 'dependencies', 'row_stability',
                 'input_preservation', 'type_domain', 'mapping',
                 'universe', 'provided_comparison')
REGISTRY = {v: {'scope': 'active', 'group': group, 'checks': COMMON_CHECKS + (group,)}
            for group, variables in GROUPS.items() for v in variables.split()}
REGISTRY.update({v: {'scope': 'automatic', 'group': 'automatic',
                    'checks': COMMON_CHECKS + ('automatic',)}
                 for v in DERIVATIVES})
for _deferred in DEFERRED:
    REGISTRY[_deferred] = {'scope': 'deferred', 'group': 'deferred',
                           'checks': ('row_stability', 'deferred')}

# CHANGED (2026-10-09, the lstatus group): the GLD universe of each labor
# variable is one lstatus group. The three universe checks of
# specialized_checks name the groups, and this one table gives their
# members. Each row is (check, lstatus code, family of GROUPS, members),
# and the members are the variables of the family whose handler calls the
# check; None is every variable of the family:
# - employed_universe (lstatus = 1): _employed, which _arrangement,
#   _binary, _wage and _classification call for each variable, _interval
#   for firmsize_l and firmsize_u, and _hours for whours and whours_2
#   (t_hours_others and t_hours_total return before it);
# - unemployment_duration_universe (lstatus = 2): _interval for
#   unempldur_l and unempldur_u;
# - labor_status_universe (lstatus = 3): _labor for potential_lf and
#   nlfreason (lstatus and minlaborage have no such check).
# lstatus_group gives the group of an active variable only, so a
# deferred variable (t_hours_total, ...) has none. A test probes
# each handler, so the table and the checks cannot differ in silence.
# Owner, 2026-10-09: "It should just be everyone in lstatus = 1".
LSTATUS_GROUP_TABLE = (
    ('employed_universe', 1, 'employment_arrangement', None),
    ('employed_universe', 1, 'employed_binary', None),
    ('employed_universe', 1, 'interval_bounds', ('firmsize_l', 'firmsize_u')),
    ('employed_universe', 1, 'work_time', ('whours', 'whours_2')),
    ('employed_universe', 1, 'wage', None),
    ('employed_universe', 1, 'classification', None),
    ('unemployment_duration_universe', 2, 'interval_bounds',
     ('unempldur_l', 'unempldur_u')),
    ('labor_status_universe', 3, 'labor_routing', ('potential_lf', 'nlfreason')),
)
# The lstatus code of each of the three checks.
LSTATUS_GROUP_CODES = {check: code for check, code, _family, _members
                       in LSTATUS_GROUP_TABLE}


def lstatus_group(variable: str) -> tuple[str, int] | None:
    """(check, lstatus code) of an active variable of an lstatus group
    (LSTATUS_GROUP_TABLE), or None.

    Added (2026-10-09, the lstatus group)."""
    entry = REGISTRY.get(variable)
    if entry is None or entry['scope'] != 'active':
        return None
    for check, code, family, members in LSTATUS_GROUP_TABLE:
        if entry['group'] == family and (members is None or variable in members):
            return check, code
    return None

# Condition states shared with ``proposal_executor``. ``UNKNOWN`` is an input
# that cannot be resolved. ``NOT_APPLICABLE`` is a question that a verified
# skip says was not asked.
UNKNOWN = object()
NOT_APPLICABLE = object()
_UNKNOWN = UNKNOWN
_NOT_APPLICABLE = NOT_APPLICABLE

# Route diagnostics. The executor and the checker count them with the same
# walk, so the review screen and the checker report agree.
ROUTE_STATE_COUNTS = (
    'applicable_missing_rows',
    'structural_skip_rows',
    'unresolved_applicability_rows',
    'unresolved_route_rows',
    'no_true_route_rows',
    'later_route_rows',
)


# CHANGED (2026-09-29, data logic): the owner ruled that a provided
# classification is always compared by code with the labor-status result.
# CHANGED (2026-10-02, lighter checks): more than this number of
# disagreements in any lstatus group gives 'review' with the counts of each
# group, never 'fail', so the automatic paid revision does not start on
# this check. Owner, 2026-10-02: "It should just show me the numbers rather
# than deny the coding proposal." The approved plan of the lighter checks
# (owner: "Ok") makes this check a flag with counts.
PROVIDED_GROUP_MAX_DISAGREEMENTS = 10
_PROVIDED_GROUPS = ((1, 'employed'), (2, 'unemployed'), (3, 'outside'))

# CHANGED (2026-10-02, lighter checks): the one cheap line of a proposal
# that the runtime validated when the agent submitted it. The approved plan
# (owner: "Ok") folds the checks proposal, sources and row_stability into
# the submit step, because they repeat what the runtime checks there. The
# line reuses the receipt of the submit step (``submission_receipt``): no
# second schema validation and no column walk. A proposal that differs from
# the receipt, or a call with no receipt, gets the full validation, so a
# hand-edited file that no longer validates still fails.
PROPOSAL_WELL_FORMED = ('The proposal is well formed: the runtime validated it '
                        'and its sources when the agent submitted it.')


def registry() -> dict:
    """Return JSON-safe coverage; unknown variables never silently get generic QA."""
    return json.loads(json.dumps(REGISTRY))


def check_registry() -> dict:
    expected = {scope: set(variables)
                for scope, variables in schema_catalog.catalog_scopes().items()}
    assigned = {
        scope: {variable for variable, rule in REGISTRY.items()
                if rule['scope'] == scope}
        for scope in expected
    }
    drift = {
        scope: {'missing': sorted(expected[scope] - assigned[scope]),
                'extra': sorted(assigned[scope] - expected[scope])}
        for scope in expected if expected[scope] != assigned[scope]
    }
    if drift:
        raise ValueError(f'Checker catalog scope drift: {drift}')
    try:
        from .specialized_checks import HANDLERS
    except ImportError:
        from specialized_checks import HANDLERS
    # CHANGED (2026-09-30, B1 run loop): the owner deferred njobs ("can we
    # remove t_hours_total and t_hours-others here and njobs?"), so no active
    # variable uses the job_count group now. Every group of GROUPS keeps its
    # handler for the day the owner restores its variables, so the check
    # compares the handlers with the groups and not with the active rules.
    groups = set(GROUPS) | {'automatic'}
    if groups != set(HANDLERS):
        raise ValueError(
            'Checker handler drift: '
            f'missing={sorted(groups - set(HANDLERS))}, '
            f'extra={sorted(set(HANDLERS) - groups)}')
    return {scope: len(values) for scope, values in expected.items()}


def _unchanged_view(before: Any, after: Any) -> bool:
    """True when the result holds the same read-only input column object.

    Added (2026-10-02, lighter checks). A numpy array whose flag
    ``writeable`` is False cannot be written, so the same object holds the
    same values. A plain list, a writable array or another object is not
    covered (``getattr`` reads no flag on a list)."""
    return after is before and getattr(
        getattr(before, 'flags', None), 'writeable', True) is False


def _canonical_sha256(value: Any) -> str:
    """The SHA-256 of the canonical JSON of one value, in the form of
    proposal_runtime._canonical_revision (sorted keys, no spaces)."""
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'),
                         ensure_ascii=False, allow_nan=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def submission_receipt(proposal: Mapping[str, Any], columns: Any) -> dict:
    """The receipt of the submit step for the checker context.

    Added (2026-10-02, lighter checks). The runtime (proposal_runtime.
    run_submission) validated ``proposal`` against the exact assembly
    inventory ``columns`` before execution. The receipt holds two
    fingerprints, of the proposal and of the sorted column names, and no
    value. The checker trusts the receipt only while both still match."""
    return {'proposal_revision': _canonical_sha256(proposal),
            'columns_revision': _canonical_sha256(sorted(columns))}


def _submission_receipt_matches(run) -> bool:
    """True when the trusted receipt of the submit step covers this exact
    proposal and this exact input inventory."""
    receipt = run.context.get('submission_receipt')
    if not isinstance(receipt, Mapping) or set(receipt) != {
            'proposal_revision', 'columns_revision'}:
        return False
    if not isinstance(run.raw_proposal, Mapping) \
            or run.raw_proposal.get('variable') != run.variable:
        return False
    try:
        expected = submission_receipt(run.raw_proposal, run.before)
    except (TypeError, ValueError):
        return False
    return dict(receipt) == expected


def missing(value: Any) -> bool:
    """Return a plain bool for scalar missing values, including pandas ``NA``.

    The checker accepts dataframe columns converted to ordinary sequences.  A
    pandas scalar must never leak its three-valued truth value into ``sum`` or
    an ``if`` below, because ``bool(pd.NA)`` raises ``TypeError``.
    """
    if value is None or isinstance(value, str) and not value.strip():
        return True
    value_type = type(value)
    if (value_type.__module__.startswith('pandas.') and
            value_type.__name__ in ('NAType', 'NaTType')):
        return True
    try:
        unequal_to_self = value != value
        return bool(unequal_to_self)
    except (TypeError, ValueError):
        return False


def equal(a: Any, b: Any) -> bool:
    a_missing, b_missing = missing(a), missing(b)
    if a_missing or b_missing:
        return a_missing and b_missing
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    try:
        return bool(a == b)
    except (TypeError, ValueError):
        return False


def numeric(value: Any) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)


def _has(value, options):
    return any(equal(value, option) for option in options)


# CHANGED (2026-11-20, faster checks): the checks of a column look at each
# distinct value one time, and not at each row. A result column of a run
# holds few distinct values (blanks, codes, ages), and a scalar test such as
# missing or a jsonschema validation took most of the time of the step
# "running checks". The answer of each test stays the same, because two
# values of one exact type that compare equal give the same answer in these
# tests. So the helpers group by the exact type too: 1, 1.0, True and a
# numpy 1 stay apart. A column with another type of value (a pandas value, a
# Decimal, a list) keeps the old row-by-row loop.
_PLAIN_KINDS = frozenset((type(None), bool, int, float, str))
_NUMPY_KINDS = frozenset((
    'bool_', 'bool', 'int8', 'int16', 'int32', 'int64', 'intc', 'longlong',
    'uint8', 'uint16', 'uint32', 'uint64', 'uintc', 'ulonglong',
    'float16', 'float32', 'float64', 'str_'))


def _plain_kind(kind) -> bool:
    return kind in _PLAIN_KINDS or (
        kind.__module__ == 'numpy' and kind.__name__ in _NUMPY_KINDS)


def _numeric_array(values) -> bool:
    """True for a one-dimensional numpy array of booleans or numbers."""
    return (type(values).__module__ == 'numpy' and getattr(values, 'ndim', None) == 1
            and getattr(getattr(values, 'dtype', None), 'kind', '') in 'biuf')


def _row_sequence(values) -> bool:
    """True for a list, a tuple or a one-dimensional numpy array. In these,
    a loop and an index by row number read the same values. A pandas
    Series can have another index, so it keeps the old code."""
    return type(values) in (list, tuple) or (
        type(values).__module__ == 'numpy' and getattr(values, 'ndim', None) == 1)


def _kinds(values):
    """The set of the value types of a list, a tuple or a one-dimensional
    numpy array, or None for another sequence or another value type."""
    if not _row_sequence(values):
        return None
    kinds = set(map(type, values))
    return kinds if all(_plain_kind(kind) for kind in kinds) else None


def _distinct(values):
    """The pairs (value, number of rows) of the distinct values of a
    column, or None when the column needs the row-by-row loop."""
    if _numeric_array(values):
        import numpy
        found, counts = numpy.unique(values, return_counts=True)
        return list(zip(found, counts.tolist()))
    kinds = _kinds(values)
    if kinds is None:
        return None
    if kinds == {type(None)}:
        return [(None, len(values))]
    if len(kinds) <= 1:
        return list(Counter(values).items())
    return [(value, count) for (_kind, value), count
            in Counter(zip(map(type, values), values)).items()]


def count_values(values: Sequence[Any], test) -> int:
    """The number of rows whose value passes ``test``.

    The same number as ``sum(bool(test(v)) for v in values)``. ``test``
    must depend on the value only."""
    groups = _distinct(values)
    if groups is None:
        return sum(bool(test(value)) for value in values)
    return sum(count for value, count in groups if test(value))


def value_flags(values: Sequence[Any], test) -> list:
    """One flag for each row: ``[bool(test(v)) for v in values]``.

    ``test`` must depend on the value only, and it runs once for each
    distinct value."""
    if _numeric_array(values):
        import numpy
        found, inverse = numpy.unique(values, return_inverse=True)
        flags = numpy.array([bool(test(value)) for value in found], dtype=bool)
        return flags[inverse.reshape(-1)].tolist()
    kinds = _kinds(values)
    if kinds is None:
        return [bool(test(value)) for value in values]
    if len(kinds) <= 1:
        found = {value: bool(test(value)) for value in dict.fromkeys(values)}
        return [found[value] for value in values]
    keys = list(zip(map(type, values), values))
    found = {key: bool(test(key[1])) for key in dict.fromkeys(keys)}
    return [found[key] for key in keys]


def missing_flags(values: Sequence[Any]) -> list:
    """One flag for each row: ``[missing(v) for v in values]``."""
    return value_flags(values, missing)


def pair_flags(left: Sequence[Any], right: Sequence[Any], test) -> list:
    """One flag for each row pair: ``[bool(test(a, b)) for a, b in
    zip(left, right)]``. ``test`` runs once for each distinct pair."""
    if _kinds(left) is None or _kinds(right) is None:
        return [bool(test(a, b)) for a, b in zip(left, right)]
    keys = list(zip(map(type, left), left, map(type, right), right))
    found = {key: bool(test(key[1], key[3])) for key in dict.fromkeys(keys)}
    return [found[key] for key in keys]


def unequal_rows(left: Sequence[Any], right: Sequence[Any]) -> list:
    """One flag for each row pair: ``not equal(a, b)``.

    ``equal`` runs once for each distinct pair. For two numpy columns of
    numbers, numpy finds the distinct values of each column and the
    distinct pairs, so no Python loop goes over the rows."""
    if _numeric_array(left) and _numeric_array(right):
        import numpy
        size = min(len(left), len(right))
        found_a, index_a = numpy.unique(left[:size], return_inverse=True)
        found_b, index_b = numpy.unique(right[:size], return_inverse=True)
        pairs = index_a.reshape(-1).astype(numpy.int64) * len(found_b) \
            + index_b.reshape(-1)
        distinct, inverse = numpy.unique(pairs, return_inverse=True)
        flags = numpy.array([not equal(found_a[pair // len(found_b)],
                                       found_b[pair % len(found_b)])
                             for pair in distinct.tolist()], dtype=bool)
        return flags[inverse.reshape(-1)].tolist()
    return pair_flags(left, right, lambda a, b: not equal(a, b))


def absent_answer(condition) -> bool:
    """Return the value of one test on a question that was not asked.

    This rule applies only while a question's ``applies_if`` is evaluated.
    A skipped question has no answer. A test for a listed answer or a range
    is false. A test that the answer differs from a listed answer is true.
    A test for a missing answer is true.

    CHANGED (2026-09-29, check cleanup): a null in an in or not_in list
    tests a missing answer, as eq null and ne null do. So ``in [1, null]``
    is true and ``not_in [2, null]`` is false on a skipped question.
    """
    operator = condition.get('operator')
    value = condition.get('value')
    if operator in ('eq', 'ne') and 'value' in condition and value is None:
        return operator == 'eq'
    if operator in ('in', 'not_in') and isinstance(value, list) and None in value:
        return operator == 'in'
    return operator in ('ne', 'not_in')


def compare(operator, left, right, literal_null=False):
    """Return the value of one leaf test under the blank reading.

    CHANGED (2026-09-29, data logic): the owner ruled that in the data logic
    a blank is its own value and equals only a blank (the Stata reading). A
    test for a listed answer (eq, in), a range (lt, le, gt, ge) or contains
    is false on a blank. ne and not_in are true on a blank. eq null and ne
    null test the blank. A blank never makes the test unknown. The result is
    a Python bool, or None for a type fault: a range on a value that is not
    a number, or contains on a value that is not a list. A numpy bool never
    leaves this function, because the callers test ``is True`` and
    ``is False``.
    """
    if operator in ('eq', 'ne'):
        if literal_null:
            state = missing(left)
        else:
            state = equal(left, right)
        return state if operator == 'eq' else not state
    if operator in ('in', 'not_in'):
        found = _has(left, right)
        return found if operator == 'in' else not found
    if operator in ('contains_any', 'contains_all'):
        if missing(left):
            return False
        if not isinstance(left, (list, tuple, set)):
            return None
        hits = [_has(value, left) for value in right]
        return any(hits) if operator == 'contains_any' else all(hits)
    if operator not in ('lt', 'le', 'gt', 'ge'):
        return None
    if missing(left) or missing(right):
        return False
    if not numeric(left) or not numeric(right):
        return None
    return bool({'lt': left < right, 'le': left <= right,
                 'gt': left > right, 'ge': left >= right}[operator])


def scope_columns(condition, bindings):
    """The assembled columns that a condition tests.

    Added (2026-10-01, B4b item 19). A leaf input ``source_id`` gives its
    column. A leaf input ``question_id`` gives the ``source_ids`` of each
    matched binding of that question. A ``gld_variable`` input gives
    nothing. The walk follows ``all``, ``any`` and ``not``, and the keys
    ``input``, ``left`` and ``right``."""
    matched = {}
    for binding in bindings or []:
        if isinstance(binding, Mapping) and binding.get('status') == 'matched':
            matched.setdefault(binding.get('question_id'), []).extend(
                name for name in binding.get('source_ids') or [] if isinstance(name, str))
    found = set()

    def visit(node):
        if isinstance(node, list):
            for child in node:
                visit(child)
            return
        if not isinstance(node, Mapping):
            return
        if isinstance(node.get('source_id'), str):
            found.add(node['source_id'])
        if 'question_id' in node:
            found.update(matched.get(node['question_id'], ()))
        for key in ('all', 'any', 'not', 'input', 'left', 'right'):
            if key in node:
                visit(node[key])

    visit(condition)
    return found


# CHANGED (2026-10-01, B4b item 19): the message of the scope check. The
# owner (decision 5, approved "yes aprpove"): the scope holds only the
# universe that the questionnaire prints; a data condition goes into the
# construction.
SCOPE_PRINTED_MESSAGE = ('The scope tests a column that no printed filter of the cited '
                         'questions tests. A data condition belongs in the construction.')


def _scope_printed(run, p):
    """The review finding scope_printed: the scope tests a column that no
    printed filter (``applies_if``) of the proposal's questions tests.

    Added (2026-10-01, B4b item 19). Owner (decision 5, approved "yes
    aprpove"): "the scope holds only the universe that the questionnaire
    prints; a data condition goes into the construction, so the people it
    excludes show as blank inside the universe." The check compares columns,
    not operators or values (decision B4b-D10). It skips lstatus (its
    universe comes from the printed labor universe), a proposal with no
    construction and an ``always`` scope. It is a review, never a fail, and
    a printed scope adds no finding."""
    if run.variable == 'lstatus' or not isinstance(p.get('construction'), Mapping):
        return
    scope = run.scope
    if not isinstance(scope, Mapping) or scope.get('always') is True:
        return
    bindings = p.get('bindings') or []
    printed = set()
    for question in p.get('questions') or []:
        if isinstance(question, Mapping):
            printed |= scope_columns(question.get('applies_if'), bindings)
    tested = scope_columns(scope, bindings)
    if tested - printed:
        run.add('scope_printed', 'review', SCOPE_PRINTED_MESSAGE,
                columns=sorted(tested - printed))


# CHANGED (2026-10-04, routes for every category variable): the check that
# the questionnaire chain of each route can be reached. Brief of the build
# (owner: "yes do that"): "a route that the questionnaire chain cannot reach
# is flagged". A route cannot be reached when its chain needs two different
# answers to one question, or when the printed filter (applies_if) of a
# question in the chain is false under the answers of the chain. The check
# decides only what the chain fixes; an unknown filter is no finding.
ROUTE_REACH_MESSAGE = ('The questionnaire chain of a route cannot be reached. '
                       'The card names the route and the question.')


def _code_key(value):
    return (isinstance(value, bool), value)


def chain_answers(condition):
    """The answers that a questionnaire chain fixes: {question id: ("in",
    codes)} or {question id: ("not_in", codes)}. Only an all of tests on
    question ids counts; an any, a blank test or a test of a column adds no
    answer, so a chain that cannot be read fixes nothing."""
    answers = {}

    def add(qid, kind, codes):
        held = answers.get(qid)
        codes = {_code_key(code) for code in codes}
        if held is None:
            answers[qid] = (kind, codes)
        elif held[0] == 'in' and kind == 'in':
            answers[qid] = ('in', held[1] & codes)
        elif held[0] == 'in':
            answers[qid] = ('in', held[1] - codes)
        elif kind == 'in':
            answers[qid] = ('in', codes - held[1])
        else:
            answers[qid] = ('not_in', held[1] | codes)

    def visit(node, negated=False):
        if not isinstance(node, Mapping):
            return
        if 'all' in node and not negated and isinstance(node['all'], list):
            for child in node['all']:
                visit(child)
            return
        if 'not' in node:
            visit(node['not'], not negated)
            return
        reference = node.get('input')
        operator = node.get('operator')
        if not isinstance(reference, Mapping) or 'question_id' not in reference \
                or operator not in ('eq', 'ne', 'in', 'not_in'):
            return
        value = node.get('value')
        codes = value if isinstance(value, list) else [value]
        if any(code is None for code in codes):
            return
        positive = (operator in ('eq', 'in')) != negated
        add(reference['question_id'], 'in' if positive else 'not_in', codes)

    visit(condition)
    return answers


def _rule_state(rule, answers):
    """The value of a printed filter under the answers of a chain: True,
    False or None (not decided by the chain)."""
    if not isinstance(rule, Mapping):
        return None
    if rule.get('always') is True:
        return True
    if rule.get('unresolved') is True:
        return None
    for key in ('all', 'any'):
        if isinstance(rule.get(key), list):
            states = [_rule_state(child, answers) for child in rule[key]]
            if key == 'all':
                return False if False in states else (True if all(
                    state is True for state in states) else None)
            return True if True in states else (False if all(
                state is False for state in states) else None)
    if 'not' in rule:
        state = _rule_state(rule['not'], answers)
        return None if state is None else not state
    reference = rule.get('input')
    operator = rule.get('operator')
    if not isinstance(reference, Mapping) or reference.get('question_id') not in answers \
            or operator not in ('eq', 'ne', 'in', 'not_in'):
        return None
    value = rule.get('value')
    tested = value if isinstance(value, list) else [value]
    if any(code is None for code in tested):
        return None
    tested = {_code_key(code) for code in tested}
    kind, codes = answers[reference['question_id']]
    if kind == 'in':
        state = True if codes and codes <= tested else (False if not codes & tested
                                                        else None)
    else:
        state = False if tested <= codes else None
    return state if operator in ('eq', 'in') else (None if state is None else not state)


def unreachable_routes(proposal):
    """The routes that the questionnaire chain cannot reach: a list of
    {"route": number, "question": question id, "reason": "two_answers" or
    "not_asked"}, at most one item for each route."""
    construction = proposal.get('construction') if isinstance(proposal, Mapping) else None
    routes = construction.get('routes') if isinstance(construction, Mapping) else None
    questions = {item.get('id'): item for item in proposal.get('questions') or []
                 if isinstance(item, Mapping)}
    found = []
    for number, route in enumerate(routes or [], start=1):
        if not isinstance(route, Mapping):
            continue
        chain = route.get('questionnaire_when', route.get('when'))
        answers = chain_answers(chain)
        for qid in route_question_ids(chain):
            held = answers.get(qid)
            if held is not None and held[0] == 'in' and not held[1]:
                found.append({'route': number, 'question': qid,
                              'reason': 'two_answers'})
                break
            question = questions.get(qid)
            rule = question.get('applies_if') if isinstance(question, Mapping) else None
            if _rule_state(rule, answers) is False:
                found.append({'route': number, 'question': qid, 'reason': 'not_asked'})
                break
    return found


def _route_reach(run, p):
    """The review finding route_reach of the routes of a category variable
    other than lstatus. A pass when every route can be reached.

    CHANGED (2026-10-05, the number routes): of a number route variable too
    (schema_catalog.ROUTE_VARIABLES holds them)."""
    construction = p.get('construction')
    if run.variable not in schema_catalog.ROUTE_VARIABLES \
            or not isinstance(construction, Mapping) \
            or construction.get('strategy') != 'multi_question_construction':
        return
    found = unreachable_routes(p)
    run.add('route_reach', 'review' if found else 'pass',
            ROUTE_REACH_MESSAGE if found else
            'The questionnaire chain of each route can be reached.',
            unreachable=found)


def usable_applies_if(question, bindings):
    """Return the applies_if rule that the data logic can use.

    A question's printed skip rule may name a question that the data does
    not hold. The data logic uses the rule only when every question that it
    names directly has a matched binding. Otherwise the data logic ignores
    the rule and treats the question as asked.
    """
    rule = question.get('applies_if') if isinstance(question, Mapping) else None
    matched = {binding.get('question_id') for binding in bindings or []
               if isinstance(binding, Mapping) and binding.get('status') == 'matched'}
    if set(route_question_ids(rule)) <= matched:
        return rule
    return {'always': True}


def route_question_ids(condition) -> tuple:
    """Return the question ids that one route condition reads, in order."""
    found = []

    def visit(node):
        if isinstance(node, list):
            for child in node:
                visit(child)
        elif isinstance(node, Mapping):
            for key in ('input', 'left', 'right'):
                reference = node.get(key)
                if isinstance(reference, Mapping) and isinstance(
                        reference.get('question_id'), str):
                    if reference['question_id'] not in found:
                        found.append(reference['question_id'])
            for key in ('all', 'any', 'not'):
                if key in node:
                    visit(node[key])

    visit(condition)
    return tuple(found)


def question_state(evaluator, question, row) -> str:
    """Classify one question for one row into one of five states.

    The states are ``answered``, ``applicable_missing`` (asked but not
    answered), ``structural_skip`` (a verified skip says it was not asked),
    ``unresolved_applicability`` and ``unknown_answer`` (for example a stored
    code outside the reviewed code map).
    """
    value = evaluator.input_value({'question_id': question['id']}, row)
    if value is NOT_APPLICABLE:
        return 'structural_skip'
    if value is not UNKNOWN:
        return 'applicable_missing' if missing(value) else 'answered'
    # An unknown answer has two causes. Only this case evaluates the
    # applies_if condition a second time.
    applies = evaluator.condition(
        usable_applies_if(question, evaluator.proposal.get('bindings', [])), row,
        applicability=True)
    if applies is None:
        return 'unresolved_applicability'
    return 'unknown_answer' if applies is True else 'structural_skip'


def stata_missing(value: Any) -> bool:
    """Stata's missing() of one value: None, NaN, pandas NA or exactly "".

    CHANGED (2026-09-30, household fill): the executor, the checker replay
    and the household fill use this one rule. A text of spaces is a value,
    as in Stata. ``missing`` above also reads a text of spaces as blank,
    which is the blank reading of a condition.
    """
    if isinstance(value, str):
        return value == ""
    return missing(value)


# The counts of one household fill, after the key names.
HOUSEHOLD_FILL_COUNTS = ('filled_rows', 'conflict_households',
                         'conflict_blank_rows')


def fixed_rule_inputs(rule: Sequence[Any]) -> tuple:
    """The GLD columns that one fixed template rule reads.

    Added (2026-09-30, B1 run loop). The rules come from
    template_adapter.fixed_rules."""
    kind = rule[0] if rule else None
    if kind in ('ne', 'missing') and len(rule) >= 2:
        return (str(rule[1]),)
    # CHANGED (2026-11-14, lstatus residual): and the residual of lstatus
    # (template_adapter.residual_rules).
    if kind in ('labor_age', 'labor_age_known', 'labor_residual'):
        return ('age', 'minlaborage')
    # CHANGED (2026-10-08, the education-age rule): the rule of the section
    # "Correction min age" (template_adapter.education_age_rules).
    if kind == 'education_age':
        return schema_catalog.EDUCATION_AGE_INPUTS
    # CHANGED (2026-11-14, text weight): the rule of 0 or less reads the
    # value of the variable only (template_adapter.not_positive_rules).
    if kind == 'not_positive':
        return ()
    raise ValueError('The fixed template rule is not known.')


def _labor_age_numbers(age: Any, minimum: Any) -> None:
    if not numeric(age) or not numeric(minimum):
        raise ValueError('The labor-age inputs must be numbers.')


def education_age_clears(age: Any, minimum: Any) -> bool:
    """True when the education-age rule clears a person: `age < ed_mod_age &
    !missing(age)`. Stata sorts a missing ed_mod_age above every number, so
    a known age is then below it. A missing age keeps the value.

    Added (2026-10-08, the education-age rule). The executor and the checker
    replay use this one test."""
    if missing(age):
        return False
    if missing(minimum):
        return True
    if not numeric(age) or not numeric(minimum):
        raise ValueError('The education-age inputs must be numbers.')
    return age < minimum


def _fixed_rule_clears(rule: Sequence[Any], columns: Mapping[str, Sequence],
                       row: int, value: Any = None) -> bool:
    kind = rule[0]
    # CHANGED (2026-11-14, text weight): `replace weight = . if weight <= 0`.
    # ``value`` is the value of the variable on the row.
    if kind == 'not_positive':
        return numeric(value) and value <= 0
    if kind == 'ne':
        value = columns[rule[1]][row]
        # Stata: a missing input differs from every code.
        return missing(value) or not equal(value, rule[2])
    if kind == 'missing':
        return stata_missing(columns[rule[1]][row])
    if kind == 'education_age':
        age_name, minimum_name = schema_catalog.EDUCATION_AGE_INPUTS
        return education_age_clears(columns[age_name][row],
                                    columns[minimum_name][row])
    age, minimum = columns['age'][row], columns['minlaborage'][row]
    if kind == 'labor_age':
        # Decision D1: lstatus is missing when age is blank, when minlaborage
        # is blank, or when age is below minlaborage.
        if missing(age) or missing(minimum):
            return True
        _labor_age_numbers(age, minimum)
        return age < minimum
    # labor_age_known: `age < minlaborage & !missing(age)`. Stata sorts a
    # missing minlaborage above every number, so a known age is then below it.
    if missing(age):
        return False
    if missing(minimum):
        return True
    _labor_age_numbers(age, minimum)
    return age < minimum


# Added (2026-11-14, lstatus residual): the value that the residual gives.
RESIDUAL_VALUE = 3


def residual_fills(age: Any, minimum: Any) -> bool:
    """True when the residual gives 3 to a person with a blank lstatus:
    `age >= minlaborage & !missing(age)`. A blank minlaborage gives no 3,
    because Stata sorts it above every number.

    Added (2026-11-14, lstatus residual)."""
    if missing(age) or missing(minimum):
        return False
    _labor_age_numbers(age, minimum)
    return age >= minimum


def apply_fixed_rules(variable: str, values: Sequence[Any],
                      rules: Sequence[Sequence[Any]],
                      columns: Mapping[str, Sequence[Any]], *,
                      cleared_rows: list | None = None,
                      filled_rows: list | None = None) -> tuple:
    """Apply the fixed template lines of one variable to its values.

    Added (2026-09-30, B1 run loop). Spec R5: "Apply the fixed lines of the
    GLD template blocks, for example `replace empstat = . if lstatus != 1`,
    in Python too, so that Python and Stata give the same rows."

    ``columns`` holds the trusted GLD columns only: the declared, approved
    dependencies and the approved columns that the run gives. A raw
    assembled column with the same name is never an input. A rule applies
    only when each of its input columns is in ``columns``; else it is
    pending. The return value is (values, cleared rows, pending rules). A
    cleared row had a value and is missing now.

    CHANGED (2026-10-04, the route table after the template lines): when
    ``cleared_rows`` is a list, each rule that applies adds one pair (rule,
    rows) to it, in template order. The rows are the rows that the rule
    cleared. The executor counts the routes after the template lines with
    it. The values are the same with or without it.

    CHANGED (2026-11-14, lstatus residual): the rule "labor_residual" fills
    a blank value with 3 (residual_fills). It clears no value, so the
    cleared count and ``cleared_rows`` do not count its rows. When
    ``filled_rows`` is a list, it gets the rows that the rule filled.
    """
    result = list(values)
    cleared = 0
    pending = []
    for rule in rules:
        inputs = fixed_rule_inputs(rule)
        if any(name not in columns for name in inputs):
            pending.append(tuple(rule))
            continue
        if any(len(columns[name]) != len(result) for name in inputs):
            raise ValueError(f'A fixed rule input of {variable} has another row count.')
        if rule[0] == 'labor_residual':
            for row, value in enumerate(result):
                if stata_missing(value) and residual_fills(
                        columns['age'][row], columns['minlaborage'][row]):
                    result[row] = RESIDUAL_VALUE
                    if filled_rows is not None:
                        filled_rows.append(row)
            continue
        rows = []
        for row, value in enumerate(result):
            if stata_missing(value):
                continue
            if _fixed_rule_clears(rule, columns, row, value):
                result[row] = None
                cleared += 1
                rows.append(row)
        if cleared_rows is not None:
            cleared_rows.append((tuple(rule), rows))
    return result, cleared, tuple(pending)


def fixed_rule_columns(run: Any) -> dict:
    """The trusted inputs of the fixed rules in the checker replay.

    Added (2026-09-30, B1 run loop). These are the columns that the executor
    takes: the declared dependencies with an approval, and the names that
    the run lists in the trusted context key ``approved_columns``. A name is
    never taken only because it is in ``run.after``, because ``after`` holds
    every assembled column."""
    declared = run.proposal.get('dependencies', []) \
        if isinstance(run.proposal, Mapping) else []
    names = {name for name in declared if isinstance(name, str)
             and name in run.approved_dependencies and name in run.after}
    trusted = run.context.get('approved_columns')
    if isinstance(trusted, (list, tuple)):
        names |= {name for name in trusted
                  if isinstance(name, str) and name in run.after}
    return {name: run.after[name] for name in sorted(names)}


def _household_part(value: Any) -> tuple:
    """The comparison form of one key part or one value.

    A number compares by value, so 1 and 1.0 are the same. A text compares
    exactly. Stata compares a double key and a string key the same way.
    """
    if isinstance(value, str):
        return ('text', value)
    if isinstance(value, Real) and not isinstance(value, bool):
        return ('number', float(value))
    return ('other', value)


def household_fill(values: Sequence[Any], key_columns: Mapping[str, Sequence[Any]],
                   in_scope: Sequence[Any]) -> tuple[list, dict]:
    """Fill each member with no value from the one value of its household.

    CHANGED (2026-09-30, household fill): the owner ruled that subnatid1
    and urban are coded at the household level: "if the same member dont
    have it then we should impute it." The executor and the checker replay
    call this one function. The Stata block is the independent form.

    A row joins a household when ``in_scope`` is True for it and no key part
    is missing (``stata_missing``). The household values are the distinct
    values of its rows that are not missing. With one value, each member
    with a missing value takes it. With two or more values, no member
    changes, and the household counts once. A member's own value never
    changes. The function never changes its inputs. It returns the new
    values and the counts: the key names, the filled rows, the households
    with two or more values, the members with no value in those households,
    and key_unique. key_unique is True when at least one household exists
    and no household has two rows. The counts hold no data value.
    """
    keys = list(key_columns)
    columns = [key_columns[name] for name in keys]
    count = len(values)
    if not keys or len(in_scope) != count or any(len(column) != count
                                                 for column in columns):
        raise ValueError('The household fill needs key columns of the result length')
    households: dict[tuple, dict] = {}
    for row in range(count):
        if in_scope[row] is not True:
            continue
        parts = [column[row] for column in columns]
        if any(stata_missing(part) for part in parts):
            continue
        entry = households.setdefault(
            tuple(_household_part(part) for part in parts),
            {'rows': [], 'values': {}})
        entry['rows'].append(row)
        value = values[row]
        if not stata_missing(value):
            entry['values'].setdefault(_household_part(value), value)
    filled = list(values)
    filled_rows = conflict_households = conflict_blank_rows = 0
    for entry in households.values():
        blanks = [row for row in entry['rows'] if stata_missing(values[row])]
        if len(entry['values']) == 1:
            (value,) = entry['values'].values()
            for row in blanks:
                filled[row] = value
            filled_rows += len(blanks)
        elif len(entry['values']) > 1:
            conflict_households += 1
            conflict_blank_rows += len(blanks)
    key_unique = bool(households) and all(len(entry['rows']) == 1
                                          for entry in households.values())
    return filled, {'keys': keys, 'filled_rows': filled_rows,
                    'conflict_households': conflict_households,
                    'conflict_blank_rows': conflict_blank_rows,
                    'key_unique': key_unique}


# Added (2026-10-02, build D head rule): the approved GLD columns that the
# head rule of relationharm reads, the codes that it reads and writes, and
# its counts. Owner, 2026-10-02: "So there should be one household head.
# Then we have some selection mechanism and i created a skill for that...
# Its the spouse thats next as household head."
HEAD_INPUTS = ('hhid', 'pid', 'male', 'age')
HEAD_CODE, SPOUSE_CODE, OTHER_RELATIVES_CODE = 1, 2, 5
HOUSEHOLD_HEAD_COUNTS = ('households', 'no_head_households',
                         'multiple_head_households', 'new_heads',
                         'heads_to_other', 'tied_households',
                         'no_relationship_households')
# Added (2026-10-04, the route table after the head rule): the counts of
# the head rule rows of a relationharm route result
# (proposal_executor._head_rule_rows). new_heads and heads_to_other equal
# the head counts. The last two count the new heads that had no value
# because no route fit them or because a route could not be decided.
HEAD_RULE_ROWS = ('new_heads', 'heads_to_other', 'new_heads_no_route',
                  'new_heads_undecided')
# Added (2026-10-03, household list): the rows of household-heads.csv
# (proposal_review.HOUSEHOLD_LIST). Owner, 2026-10-03: "the household id
# should he stored somewhere but not in the output bec its too long but if i
# pull it up i should be able to see the hhid." One row is one person, with
# the hhid, the pid, the code before the rule, the code after it and the
# reason. A row of the head that the lowest pid chose adds TIE_REASON after
# REASON_JOIN, for example "no head; tie, lowest pid".
HOUSEHOLD_LIST_HEADER = ('hhid', 'pid', 'before', 'after', 'reason')
NO_HEAD_REASON = 'no head'
MANY_HEADS_REASON = 'two or more heads'
TIE_REASON = 'tie, lowest pid'
NO_VALUE_REASON = 'no relationharm value'
REASON_JOIN = '; '
# The head counts that the rows of the list give. The count of households
# is not in the list, because a household with one head has no row.
HOUSEHOLD_LIST_COUNTS = HOUSEHOLD_HEAD_COUNTS[1:]


def _head_rank(row: int, male: Sequence[Any], age: Sequence[Any]) -> tuple:
    """The rank key of one member: a known sex and age first, then male,
    then older.

    CHANGED (2026-10-03, rank fix): the first key is the completeness of
    the member. A member with a known sex (male or female) and a known age
    ranks before every member with a missing or unknown sex or a missing
    age. Before, the key ranked the sex first, so a man with no age ranked
    before a woman with an age. Owner, 2026-10-03, to the question "Does a
    man with no age rank before a woman with an age?": "Yes, women with age
    is prioritized". Inside each group, a missing or unknown sex ranks
    after male and female, and a missing age ranks after every known age.
    The Stata block sorts on the same keys
    (template_adapter._Compiler.household_head)."""
    sex = male[row]
    sex_rank = 0 if equal(sex, 1) else 1 if equal(sex, 0) else 2
    years = age[row]
    age_rank = (0, -float(years)) if numeric(years) else (1, 0.0)
    incomplete = 1 if sex_rank == 2 or not numeric(years) else 0
    return incomplete, sex_rank, age_rank


def _pid_rank(row: int, pid: Sequence[Any]) -> tuple:
    """The tie key of one member: the lowest pid, then the row order. A
    missing pid comes last."""
    ident = pid[row]
    if stata_missing(ident):
        return (1, ('', ''), row)
    return (0, _household_part(ident), row)


def list_text(value: Any) -> str:
    """The text of one value in household-heads.csv: "" for a missing value,
    a whole number with no ".0", and a text as it is.

    Added (2026-10-03, household list). A float above 2**53 or with a
    fraction keeps the Python form of the float.

    CHANGED (2026-10-03, household list, fixer): an integer (a Python int or
    a numpy integer) gives its own digits, with no step through a float.
    Before, an integer id above 2**53 went through float() and came out in
    float form with other digits, for example 9300000000000001 as
    9300000000000000.0. The hhid and the pid are written as the approved
    column holds them: an integer column as its digits, a text column as
    its text. Owner, 2026-10-03: "if i pull it up i should be able to see
    the hhid." """
    if stata_missing(value):
        return ''
    if isinstance(value, Integral) and not isinstance(value, bool):
        return str(int(value))
    if isinstance(value, Real) and not isinstance(value, bool):
        number = float(value)
        if number.is_integer() and abs(number) < 2 ** 53:
            return str(int(number))
        return repr(number)
    return str(value)


def household_head(values: Sequence[Any], columns: Mapping[str, Sequence[Any]],
                   in_scope: Sequence[Any], *,
                   listing: list | None = None) -> tuple[list, dict]:
    """Give each household exactly one head (relationharm == 1).

    Added (2026-10-02, build D head rule). The owner's rule and his skill
    skills/gld_hh_head_recode/SKILL.md replace the rule of the VAR page,
    which kept two heads and picked a replacement head only for an absent
    head. The executor and the checker replay call this one function. The
    Stata block (template_adapter._Compiler.household_head) is the
    independent form.

    ``columns`` holds the approved hhid, pid, male and age. A member is a
    row with ``in_scope`` True and a hhid that is not missing. A household
    whose members have no relationharm value gets no head, and it counts
    once. Every other household:

    - with one head, changes nothing;
    - with no head, gives 1 to the rank-1 spouse (code 2), or to the rank-1
      member when the household has no spouse;
    - with two or more heads, keeps the rank-1 head and gives 5 (other
      relatives) to the other heads.

    The rank (_head_rank) puts every member with a known sex and a known
    age before every member with a missing sex or a missing age. Inside
    each group, the rank is male first, then older, then the lowest pid.
    A household whose first two candidates have the same sex and age is a
    tied household. No other member's code changes. The function never
    changes its inputs, and the counts hold no data value.

    CHANGED (2026-10-03, household list): when ``listing`` is a list, the
    function adds one row (HOUSEHOLD_LIST_HEADER, all text) for each person
    that the rule changed or flagged. The rows hold the hhid and the pid, so
    they go only to household-heads.csv. Owner, 2026-10-03: "if i pull it up
    i should be able to see the hhid." The rows are:

    - the new head of a household with no head (reason "no head");
    - each reported head of a household with two or more heads, the kept
      head (1 to 1) and the heads that get 5 (reason "two or more heads");
    - each member of a household with no relationharm value (reason "no
      relationharm value", no code before and after).

    The row of the head that the lowest pid chose in a tied household adds
    "; tie, lowest pid" to its reason. The households keep the order of
    their first row, and the rows of a household keep the row order.
    household_list_counts gives the head counts of the rows.
    """
    count = len(values)
    if len(in_scope) != count or any(
            name not in columns or len(columns[name]) != count
            for name in HEAD_INPUTS):
        raise ValueError('The head rule needs hhid, pid, male and age of the '
                         'result length')
    hhid, pid = columns['hhid'], columns['pid']
    male, age = columns['male'], columns['age']
    households: dict[tuple, list[int]] = {}
    for row in range(count):
        if in_scope[row] is True and not stata_missing(hhid[row]):
            households.setdefault(_household_part(hhid[row]), []).append(row)
    result = list(values)
    counts = dict.fromkeys(HOUSEHOLD_HEAD_COUNTS, 0)
    counts['households'] = len(households)
    marks: list[tuple[int, str]] = []
    for rows in households.values():
        if all(stata_missing(values[row]) for row in rows):
            counts['no_relationship_households'] += 1
            marks += [(row, NO_VALUE_REASON) for row in rows]
            continue
        heads = [row for row in rows if equal(values[row], HEAD_CODE)]
        if len(heads) == 1:
            continue
        if heads:
            pool = heads
            counts['multiple_head_households'] += 1
        else:
            spouses = [row for row in rows if equal(values[row], SPOUSE_CODE)]
            pool = spouses or rows
            counts['no_head_households'] += 1
        ranked = sorted(pool, key=lambda row: (_head_rank(row, male, age),
                                               _pid_rank(row, pid)))
        tied = len(ranked) > 1 and _head_rank(ranked[0], male, age) \
            == _head_rank(ranked[1], male, age)
        if tied:
            counts['tied_households'] += 1
        if heads:
            for row in ranked[1:]:
                result[row] = OTHER_RELATIVES_CODE
            counts['heads_to_other'] += len(ranked) - 1
            listed, reason = sorted(ranked), MANY_HEADS_REASON
        else:
            result[ranked[0]] = HEAD_CODE
            counts['new_heads'] += 1
            listed, reason = ranked[:1], NO_HEAD_REASON
        marks += [(row, reason + (REASON_JOIN + TIE_REASON
                                  if tied and row == ranked[0] else ''))
                  for row in listed]
    if listing is not None:
        listing += [(list_text(hhid[row]), list_text(pid[row]),
                     list_text(values[row]), list_text(result[row]), reason)
                    for row, reason in marks]
    return result, counts


def household_list_counts(rows: Sequence[Sequence[str]]) -> dict:
    """The head counts (HOUSEHOLD_LIST_COUNTS) that the rows of
    household-heads.csv give, with no data value.

    Added (2026-10-03, household list). The counts must equal the counts of
    result.json. A row whose reason, codes or length do not fit the rule
    raises ValueError: a "no head" row ends at 1 from another code, a "two
    or more heads" row goes from 1 to 1 (the kept head) or to 5, and a "no
    relationharm value" row has no code. Only the row of a kept or new head
    can hold the tie."""
    counts = dict.fromkeys(HOUSEHOLD_LIST_COUNTS, 0)
    blank: set[str] = set()
    for row in rows:
        if len(row) != len(HOUSEHOLD_LIST_HEADER) \
                or not all(isinstance(text, str) for text in row):
            raise ValueError('A household list row has the wrong form')
        hhid, _pid, before, after, reason = row
        case, joined, tie = reason.partition(REASON_JOIN)
        if joined and tie != TIE_REASON:
            raise ValueError('A household list row has an unknown reason')
        if case == NO_HEAD_REASON and after == str(HEAD_CODE) \
                and before != str(HEAD_CODE):
            counts['no_head_households'] += 1
            counts['new_heads'] += 1
        elif case == MANY_HEADS_REASON and before == str(HEAD_CODE) \
                and after == str(HEAD_CODE):
            counts['multiple_head_households'] += 1
        elif case == MANY_HEADS_REASON and before == str(HEAD_CODE) \
                and after == str(OTHER_RELATIVES_CODE) and not joined:
            counts['heads_to_other'] += 1
        elif case == NO_VALUE_REASON and before == after == '' and not joined:
            blank.add(hhid)
        else:
            raise ValueError('A household list row does not fit its reason')
        counts['tied_households'] += bool(joined)
    counts['no_relationship_households'] = len(blank)
    return counts


class RouteDiagnostics:
    """Walk ordered routes for one row at a time and count the outcomes.

    The walk stops at the first true route or at the first unknown route. A
    route that is not applicable, because it tests a skipped question, does
    not stop the walk. Only questions in the routes that the walk reached are
    counted. A question in a later route is not applicable once an earlier
    route is conclusive.
    """

    def __init__(self, routes, questions):
        self.routes = [route for route in routes if isinstance(route, Mapping)]
        self.questions = {
            question['id']: question for question in questions
            if isinstance(question, Mapping) and isinstance(question.get('id'), str)
        }
        self.route_questions = [
            route_question_ids(route.get('when')) for route in self.routes]
        self.counts = dict.fromkeys(ROUTE_STATE_COUNTS, 0)

    def walk(self, evaluator, row):
        """Return ``(route index or None, outcome)`` and add the row to the counts.

        The outcome is ``assigned``, ``unknown`` or ``no_true_route``.
        """
        skipped_before = False
        index, outcome = None, 'no_true_route'
        for position, route in enumerate(self.routes):
            state = evaluator.condition(route.get('when'), row)
            if state is None:
                index, outcome = position, 'unknown'
                break
            if state is True:
                index, outcome = position, 'assigned'
                break
            if state is NOT_APPLICABLE:
                skipped_before = True
        if outcome == 'unknown':
            self.counts['unresolved_route_rows'] += 1
        elif outcome == 'no_true_route':
            self.counts['no_true_route_rows'] += 1
        elif skipped_before:
            self.counts['later_route_rows'] += 1
        reached = len(self.routes) if index is None else index + 1
        seen = set()
        states = set()
        for question_ids in self.route_questions[:reached]:
            for question_id in question_ids:
                question = self.questions.get(question_id)
                if question is None or question_id in seen:
                    continue
                seen.add(question_id)
                states.add(question_state(evaluator, question, row))
        for state, name in (('applicable_missing', 'applicable_missing_rows'),
                            ('structural_skip', 'structural_skip_rows'),
                            ('unresolved_applicability',
                             'unresolved_applicability_rows')):
            if state in states:
                self.counts[name] += 1
        return index, outcome


_EVIDENCE_TEXT_TRANSLATION = str.maketrans({
    '\u00ad': '',
    '\u2018': "'", '\u2019': "'", '\u201a': "'", '\u201b': "'", '\u2032': "'",
    '\u201c': '"', '\u201d': '"', '\u201e': '"', '\u201f': '"', '\u2033': '"',
    '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '-',
    '\u2015': '-', '\u2212': '-', '\ufe58': '-', '\ufe63': '-', '\uff0d': '-',
})


def _normal(text):
    """Normalize harmless PDF extraction differences for quote lookup."""
    normalized = unicodedata.normalize('NFKC', str(text)).translate(
        _EVIDENCE_TEXT_TRANSLATION)
    # PDF text extraction may leave a newline or a space after a word broken
    # with a hyphen at the page margin (for example, ``birth- day``).
    normalized = re.sub(r'(?<=\w)-\s+(?=\w)', '', normalized)
    return ' '.join(normalized.split()).casefold()


def _lossless_string(value):
    """Mirror the adapter's integer form without inventing decimal suffixes."""
    return str(int(value)) if numeric(value) and value == int(value) else str(value)


@lru_cache(maxsize=80)
def contract(variable):
    path = ROOT / 'contract schema' / f'contract_{variable}.json'
    return json.loads(path.read_text()) if path.is_file() else None


# Added (2026-11-14, text weight): the replay copy of the read rule of a
# text weight (proposal_executor._text_number). The code is separate, and
# the rule is the same.
_REPLAY_NUMBER_TEXT = re.compile(
    r'[+-]?(?:[0-9]+[.]?[0-9]*|[.][0-9]+)(?:[eE][+-]?[0-9]+)?', re.ASCII)


def _replay_text_number(value):
    """The number of one value of a text weight source, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, Real):
        return value if math.isfinite(value) else None
    if not isinstance(value, str):
        return None
    text = value.strip(' ')
    if not _REPLAY_NUMBER_TEXT.fullmatch(text):
        return None
    number = float(text)
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def replay_number_view(variable, proposal, before):
    """(proposal, before) with each source of a weight proposal that has
    the key conversion "text_to_number" read as a number. A missing code of
    such a source becomes a number, or goes when it is not a number. The
    replay of the copy and of the formula then reads the same numbers as
    the executor and the do-file. Another proposal comes back unchanged.

    Added (2026-11-14, text weight)."""
    if variable not in schema_catalog.WEIGHT_VARIABLES \
            or not isinstance(proposal, Mapping) or not isinstance(before, Mapping) \
            or not isinstance(proposal.get('sources'), list):
        return proposal, before
    view, sources = None, []
    for source in proposal['sources']:
        if not isinstance(source, Mapping) \
                or source.get('conversion') != 'text_to_number' \
                or source.get('id') not in before:
            sources.append(source)
            continue
        name = source['id']
        view = dict(before) if view is None else view
        view[name] = [_replay_text_number(value) for value in before[name]]
        codes = [_replay_text_number(code) for code in source.get('missing_codes') or []]
        sources.append({**source, 'missing_codes': list(dict.fromkeys(
            code for code in codes if code is not None))})
    if view is None:
        return proposal, before
    return {**proposal, 'sources': sources}, view


class Run:
    def __init__(self, variable, before, after, proposal, context):
        self.variable = variable
        self.before = before
        self.after = after
        self.raw_proposal = proposal
        self.proposal = proposal if isinstance(proposal, Mapping) else {}
        self.context = context if isinstance(context, Mapping) else {}
        approved = self.context.get('approved_dependencies', {})
        self.approved_dependency_context_valid = isinstance(approved, Mapping)
        self.approved_dependency_records = (
            approved if isinstance(approved, Mapping) else {})
        self.approved_dependencies = frozenset()
        self.invalid_dependency_records = []
        trusted_survey = self.context.get('expected_survey_id')
        trusted_revision = self.context.get('expected_revision')
        for name, identity in self.approved_dependency_records.items():
            valid = (
                isinstance(name, str) and bool(name) and
                isinstance(identity, Mapping) and
                set(identity) == {
                    'survey_id', 'input_revision', 'shared_payload_sha256',
                    'result_revision', 'approval_scope'} and
                isinstance(trusted_survey, str) and bool(trusted_survey) and
                identity.get('survey_id') == trusted_survey and
                identity.get('input_revision') == trusted_revision and
                isinstance(identity.get('shared_payload_sha256'), str) and
                re.fullmatch(r'[0-9a-f]{64}',
                             identity['shared_payload_sha256']) is not None and
                isinstance(identity.get('result_revision'), str) and
                re.fullmatch(r'[0-9a-f]{64}', identity['result_revision']) is not None and
                identity.get('approval_scope') == 'complete'
            )
            if valid:
                self.approved_dependencies = self.approved_dependencies | {name}
            else:
                self.invalid_dependency_records.append(
                    name if isinstance(name, str) and name else '<invalid>')
        self.findings = []
        self.n = len(next(iter(after.values()))) if after else 0
        self.values = after.get(variable, [])
        # CHANGED (2026-11-14, text weight): a text weight source with the
        # key conversion is read as a number (replay_number_view). The
        # values of the replay come from number_before. ``before`` keeps
        # the text, so the input check compares the text.
        self.number_proposal, self.number_before = replay_number_view(
            variable, self.proposal, before)
        raw_sources = self.number_proposal.get('sources', [])
        self.sources = ({s['id']: s for s in raw_sources
                         if isinstance(s, Mapping) and isinstance(s.get('id'), str)}
                        if isinstance(raw_sources, list) else {})
        scope = self.proposal.get('scope')
        self.scope = scope.get('applies_if') if isinstance(scope, Mapping) else None
        self.rule = REGISTRY[variable]
        self._question_stack = set()
        self._memo_row = None
        self._memo = {}
        # CHANGED (2026-10-02, lighter checks): the parts of one question
        # that do not depend on the row (its matched bindings, the question
        # and its usable skip rule), computed once per card. The approved
        # plan (owner: "Ok"): "compute each question's applicability once
        # per card, not once per row". The results do not change.
        self._question_parts = {}
        self.scope_states = None
        # CHANGED (2026-10-02, lighter checks): ``submitted`` is True when the
        # trusted receipt of the submit step covers this proposal, and
        # ``folded`` names the passing checks that the proposal line covers.
        self.submitted = False
        self.folded = []
        # The route walk of the mapping replay for an outside executor.
        self._route_trace = None
        # CHANGED (2026-10-27, the card agent marks): the parts that the
        # person directed (schema_catalog.person_parts) and, when they are
        # first read, the flag of each row that a directed part made
        # (directed_rows). Owner, 2026-10-26: "Don't add a check on what I'm
        # saying."
        self.parts = schema_catalog.person_parts(dict(self.proposal)) \
            if self.proposal else ()
        self.whole = schema_catalog.directed(self.parts, '/construction')
        self._directed_rows = None

    @property
    def directed_rows(self):
        """One flag for each row: True when a part that the person directed
        made the value of the row. A row is directed when a directed mapping
        row holds its source code, when its first true route is a directed
        route, or when the person directed the whole construction and the
        row is in the scope. Only the rows in the scope count. Added
        (2026-10-27, the card agent marks)."""
        if self._directed_rows is None:
            self._directed_rows = self._directed()
        return self._directed_rows

    def _directed(self):
        flags = [False] * self.n
        construction = self.proposal.get('construction')
        if not self.parts or not isinstance(construction, Mapping):
            return flags
        states = (self.scope_states if self.scope_states is not None
                  else [self.condition(self.scope, row) for row in range(self.n)])
        if self.whole:
            return [state is True for state in states]
        rows = construction.get('mapping')
        codes = [code for index, row in enumerate(rows if isinstance(rows, list) else [])
                 if isinstance(row, Mapping) and schema_catalog.directed(
                     self.parts, f'/construction/mapping/{index}')
                 for code in row.get('source_codes') or []]
        source = construction.get('source_id')
        if codes and isinstance(source, str):
            for row in range(self.n):
                if states[row] is True:
                    value = self.source_value(source, row)
                    flags[row] = not missing(value) and _has(value, codes)
        routes = construction.get('routes')
        routes = [route for route in routes if isinstance(route, Mapping)] \
            if isinstance(routes, list) else []
        chosen = {index for index in range(len(routes))
                  if schema_catalog.directed(self.parts, f'/construction/routes/{index}')}
        if chosen:
            # A walk of its own, so the route counts of the checker stay.
            walk = RouteDiagnostics(routes, self.proposal.get('questions') or [])
            for row in range(self.n):
                if states[row] is True:
                    index, outcome = walk.walk(self, row)
                    flags[row] = flags[row] or (outcome == 'assigned' and index in chosen)
        return flags

    @contextlib.contextmanager
    def content_view(self):
        """The view of the result for the content checks: each row that a
        directed part made holds a blank. The integrity checks run outside
        the view, on every row. _content_checks runs the content checks in
        the view and keeps no finding that is worse than the finding of the
        real values. Added (2026-10-27, the card agent marks)."""
        held = self.values
        if self.parts and any(self.directed_rows):
            self.values = [None if mark else value
                           for value, mark in zip(held, self.directed_rows)]
        try:
            yield self
        finally:
            self.values = held

    def add(self, check, status, message, **metrics):
        # CHANGED (2026-10-30, card issue): every finding keeps plain Python
        # values (_plain), also inside a list, a tuple or a dict. The
        # fingerprint of the report (proposal_runtime._canonical_revision)
        # uses json.dumps, which refuses a numpy integer. An integer weight
        # column gave weight_summary a numpy int64 sum, the run stopped the
        # agent, and the weight card never showed. A numpy float and every
        # Python value keep their JSON text, so a report that had a
        # fingerprint keeps the same fingerprint. Owner, 2026-10-30: "Yes,
        # general fix".
        self.findings.append({'check': _plain(check), 'status': _plain(status),
                              'message': _plain(message), 'metrics': _plain(metrics)})

    def count(self, check, bad, message, *, review=False, **metrics):
        self.add(check, ('review' if review else 'fail') if bad else 'pass', message,
                 affected_rows=int(bad), **metrics)

    def columns(self, *names, check):
        absent = [name for name in names if name not in self.after]
        if absent:
            self.add(check, 'blocked', 'Required columns are unavailable.', columns=absent)
            return None
        return [self.after[name] for name in names]

    def source_value(self, name, row):
        column = self.number_before.get(name)
        if column is None and name in self.approved_dependencies:
            column = self.after.get(name)
        if column is None:
            return None
        value = column[row]
        if _has(value, self.sources.get(name, {}).get('missing_codes', [])):
            return None
        return value

    def source_flags(self, name, test):
        """One flag for each row: ``bool(test(self.source_value(name,
        row)))``. ``test`` runs once for each distinct stored value.
        Added (2026-11-20, faster checks)."""
        column = self.number_before.get(name)
        if column is None and name in self.approved_dependencies:
            column = self.after.get(name)
        if column is None or not _row_sequence(column) or len(column) != self.n:
            return [bool(test(self.source_value(name, row))) for row in range(self.n)]
        codes = self.sources.get(name, {}).get('missing_codes', [])
        return value_flags(column, lambda value: test(None if _has(value, codes) else value))

    def input_value(self, ref, row):
        if 'source_id' in ref:
            name = ref['source_id']
            if (name not in self.before and
                    not (name in self.approved_dependencies and
                         name in self.after)):
                return _UNKNOWN
            return self.source_value(ref['source_id'], row)
        if 'gld_variable' in ref:
            name = ref['gld_variable']
            if name not in self.approved_dependencies:
                return _UNKNOWN
            if name not in self.after:
                return _UNKNOWN
            return self.after[name][row]
        if 'question_id' not in ref:
            return _UNKNOWN
        qid = ref['question_id']
        if self._question_stack:
            return self._question_value(qid, row)
        # A top-level value does not depend on the call path, so one row
        # keeps it. The route walk and its diagnostics then read it once.
        if self._memo_row != row:
            self._memo_row, self._memo = row, {}
        if qid not in self._memo:
            self._memo[qid] = self._question_value(qid, row)
        return self._memo[qid]

    def question_parts(self, qid):
        """The matched bindings of one question id, the first question with
        that id ({} when none) and its usable skip rule. The question and
        the rule are None when the id has not exactly one matched binding.
        Each part depends on the proposal only, so one card computes it
        once (CHANGED 2026-10-02, lighter checks)."""
        if qid not in self._question_parts:
            bindings = [b for b in self.proposal.get('bindings', [])
                        if b.get('question_id') == qid and b.get('status') == 'matched']
            question = rule = None
            if len(bindings) == 1:
                question = next((q for q in self.proposal.get('questions', [])
                                 if q['id'] == qid), {})
                rule = usable_applies_if(question, self.proposal.get('bindings', []))
            self._question_parts[qid] = (bindings, question, rule)
        return self._question_parts[qid]

    def _question_value(self, qid, row):
        bindings, question, rule = self.question_parts(qid)
        if len(bindings) != 1:
            return _UNKNOWN
        if qid in self._question_stack:
            return _UNKNOWN
        self._question_stack.add(qid)
        try:
            applicable = self.condition(rule, row, applicability=True)
        finally:
            self._question_stack.remove(qid)
        if applicable is None:
            return _UNKNOWN
        if applicable is False or applicable is _NOT_APPLICABLE:
            # A conclusively skipped question has no missing answer to test.
            # Preserve that state so ``question == null`` cannot turn a skip
            # into a positive routing fact.
            return _NOT_APPLICABLE
        binding = bindings[0]
        if not binding.get('code_map'):
            names = binding.get('source_ids', [])
            if len(names) != 1:
                return _UNKNOWN
            if names[0] not in self.before:
                return _UNKNOWN
            return self.source_value(names[0], row)
        found = []
        saw_nonmissing = False
        for source_id in binding.get('source_ids', []):
            if source_id not in self.before:
                return _UNKNOWN
            value = self.source_value(source_id, row)
            if missing(value):
                continue
            matches = [entry['question_code'] for entry in binding['code_map']
                       if entry['source_id'] == source_id and
                       _has(value, entry['stored_codes'])]
            # CHANGED (2026-09-29, data logic): a stored code outside the
            # code map reads as blank, as the owner's blank reading says.
            if not matches:
                continue
            saw_nonmissing = True
            found.extend(matches)
        if question.get('response_type') == 'multiple_choice':
            return found if saw_nonmissing else None
        if not saw_nonmissing:
            return None
        return found[0] if len(found) == 1 else _UNKNOWN

    def condition(self, condition, row, applicability=False):
        """Evaluate conditions while keeping unknown and not-applicable apart.

        In a route, a test on a skipped question is not applicable. When
        ``applicability`` is true, the condition is a question's
        ``applies_if``. There, a skipped question has no answer, and
        ``absent_answer`` gives the value of the test.
        """
        if not isinstance(condition, dict):
            return None
        if condition.get('always') is True:
            return True
        for key in ('all', 'any'):
            if key in condition:
                values = [self.condition(c, row, applicability)
                          for c in condition[key]]
                if key == 'all':
                    if False in values:
                        return False
                    if any(value is _NOT_APPLICABLE for value in values):
                        return _NOT_APPLICABLE
                    return None if None in values else True
                if True in values:
                    return True
                if None in values:
                    return None
                return (_NOT_APPLICABLE
                        if any(value is _NOT_APPLICABLE for value in values)
                        else False)
        if 'not' in condition:
            value = self.condition(condition['not'], row, applicability)
            if value is _NOT_APPLICABLE:
                return _NOT_APPLICABLE
            return None if value is None else not value
        left = self.input_value(condition.get('input', condition.get('left', {})), row)
        right = self.input_value(condition['right'], row) if 'right' in condition else condition.get('value')
        if left is _UNKNOWN or right is _UNKNOWN:
            return None
        if left is _NOT_APPLICABLE or right is _NOT_APPLICABLE:
            return absent_answer(condition) if applicability else _NOT_APPLICABLE
        # CHANGED (2026-09-29, data logic): the blank reading. A blank is its
        # own value, so it never makes a leaf test unknown. Only an
        # unresolved condition or an unknown column stays unknown (above).
        literal_null = 'value' in condition and condition['value'] is None
        return compare(condition.get('operator'), left, right, literal_null)

    def route_trace(self):
        """Walk the ordered routes once for each in-scope row.

        Return the ``RouteDiagnostics`` counts and one ``(route index,
        outcome)`` pair per row. A row outside the scope has ``None``.
        """
        if self._route_trace is None:
            construction = self.proposal.get('construction') or {}
            routes = construction.get('routes', [])
            questions = self.proposal.get('questions', [])
            diagnostics = RouteDiagnostics(
                routes if isinstance(routes, list) else [],
                questions if isinstance(questions, list) else [])
            outcomes = []
            for row in range(self.n):
                if self.scope_states is not None and self.scope_states[row] is not True:
                    outcomes.append(None)
                else:
                    outcomes.append(diagnostics.walk(self, row))
            self._route_trace = (diagnostics, outcomes)
        return self._route_trace



# CHANGED (2026-10-01, B2 new constructions, stage 3): the statistics of the
# numbers card (spec S6) and of the wage of each pay period. Owner,
# 2026-09-30: "mean median min max SD".
NUMBER_STATS = ('mean', 'median', 'min', 'max', 'sd')


def number_stats(numbers: Sequence[float]) -> dict:
    """Mean, median, min, max and the sample SD of finite numbers (None when
    a statistic needs more values). Min and max are one person's value
    each: the owner's exception to the data rule ("min and max")."""
    if not numbers:
        return dict.fromkeys(NUMBER_STATS)
    ordered = sorted(float(item) for item in numbers)
    count = len(ordered)
    mean = math.fsum(ordered) / count
    middle = count // 2
    median = ordered[middle] if count % 2 else (ordered[middle - 1] + ordered[middle]) / 2

    def plain(number):
        return int(number) if number.is_integer() else number

    sd = (math.sqrt(math.fsum((item - mean) ** 2 for item in ordered) / (count - 1))
          if count > 1 else None)
    return {'mean': mean, 'median': plain(median), 'min': plain(ordered[0]),
            'max': plain(ordered[-1]), 'sd': sd}


def _python_scalar(value: Any) -> Any:
    """The Python value of a numpy scalar (``item()``); any other value
    as it is."""
    if type(value).__module__ == 'numpy' and callable(getattr(value, 'item', None)):
        return value.item()
    return value


def _plain(value: Any) -> Any:
    """``value`` with each numpy scalar as its Python value
    (_python_scalar), also inside a list, a tuple and a dict, its keys
    included. A numpy array becomes a list (``tolist``), because ``item``
    takes one element only. A list stays a list, a tuple stays a tuple, and
    a dict of another class becomes a plain dict with the same items in
    the same order. Added (2026-10-30, card issue)."""
    if isinstance(value, dict):
        return {_plain(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_plain(item) for item in value)
    if type(value).__module__ == 'numpy' and getattr(value, 'ndim', 0):
        return _plain(value.tolist())
    return _python_scalar(value)


# CHANGED (2026-10-02, domain flag): the storage kind of a contract value.
# A value of another kind is a type fault: the output column cannot store
# it. Owner, 2026-10-02: "It should just show me the numbers rather than
# deny the coding proposal."
def _storage_kind(value_schema: Mapping[str, Any]) -> str | None:
    """"number", "string" or None (no single kind) for a value schema."""
    declared = value_schema.get('type')
    codes = value_schema.get('enum')
    if declared is None and isinstance(codes, list) and codes:
        if all(numeric(code) for code in codes):
            declared = 'number'
        elif all(isinstance(code, str) for code in codes):
            declared = 'string'
    if declared in ('number', 'integer'):
        return 'number'
    return 'string' if declared == 'string' else None


def domain_range(value_schema: Mapping[str, Any]) -> dict[str, Any] | None:
    """The minimum and the maximum of a value schema, or None."""
    bounds = {name: value_schema.get(key) for name, key in
              (('min', 'minimum'), ('max', 'maximum'))}
    return bounds if any(numeric(item) for item in bounds.values()) else None


def _type_domain(run: Run, value_schema: Mapping[str, Any]) -> None:
    """The check type_domain of a variable with a contract.

    A value of another storage kind (text in a number, a number in a text,
    True or False, a non-finite number) is a type fault: 'fail'. A value of
    the right kind outside the contract (the range, the codes, a whole
    number, a text pattern) is outside the domain: 'review' with its count.
    The card shows the count and the person decides.

    CHANGED (2026-10-27, the card agent marks): the type rows count on
    every row, and the domain rows only on the rows that no directed part
    made (Run.directed_rows). So a value that the person directed gets no
    count and no flag. Owner, 2026-10-26: "Don't add a check on what I'm
    saying." """
    from jsonschema import Draft7Validator
    validator = Draft7Validator(value_schema)
    kind = _storage_kind(value_schema)
    bounds = domain_range(value_schema)
    low = bounds.get('min') if bounds else None
    high = bounds.get('max') if bounds else None
    counts = dict.fromkeys(('type_rows', 'range_rows', 'codes_rows',
                            'whole_rows', 'format_rows'), 0)

    def fault(value, mark):
        """The count that one value goes to, or None."""
        if missing(value):
            return None
        value = _python_scalar(value)
        if (isinstance(value, Real) and not isinstance(value, bool)
                and not math.isfinite(value)) \
                or kind == 'number' and not numeric(value) \
                or kind == 'string' and not isinstance(value, str):
            return 'type_rows'
        if mark or validator.is_valid(value):
            return None
        if isinstance(value_schema.get('enum'), list):
            return 'codes_rows'
        if numeric(value) and (numeric(low) and value < low
                               or numeric(high) and value > high):
            return 'range_rows'
        if numeric(value) and value != int(value):
            return 'whole_rows'
        return 'format_rows'

    # CHANGED (2026-11-20, faster checks): each distinct value is checked
    # one time (_distinct), and its rows count together. The jsonschema
    # validation of each row took most of this check.
    if run.parts:
        marks = run.directed_rows
        parts = (([v for v, m in zip(run.values, marks) if not m], False),
                 ([v for v, m in zip(run.values, marks) if m], True))
    else:
        parts = ((run.values, False),)
    for values, mark in parts:
        groups = _distinct(values)
        for value, rows in (groups if groups is not None
                            else ((value, 1) for value in values)):
            name = fault(value, mark)
            if name is not None:
                counts[name] += rows
    bad = sum(counts.values())
    status = ('fail' if counts['type_rows'] else 'review') if bad else 'pass'
    # Only the kinds with rows are metrics, so a clean result keeps the
    # finding of before: affected_rows 0.
    metrics = {'affected_rows': bad,
               **{name: count for name, count in counts.items() if count}}
    if counts['range_rows']:
        metrics['range'] = bounds
    run.add('type_domain', status,
            'Nonmissing results checked against the variable contract.',
            **metrics)


def _common(run):
    p, ctx, var = run.proposal, run.context, run.variable
    if run.rule['scope'] == 'active':
        if run.raw_proposal is None:
            run.add('proposal', 'blocked', 'No variable proposal was supplied.')
        elif not isinstance(run.raw_proposal, Mapping):
            run.add('proposal', 'fail', 'Proposal must be a mapping.',
                    error_type=type(run.raw_proposal).__name__)
            return False
        elif run.submitted:
            # CHANGED (2026-10-02, lighter checks): the receipt of the submit
            # step covers this exact proposal and inventory, so the line
            # reuses it. Approved plan (owner: "Ok"): "Keep one cheap
            # per-card line 'the proposal is well formed' that reuses the
            # submit-time result".
            run.add('proposal', 'pass', PROPOSAL_WELL_FORMED, basis='submission',
                    covers=['proposal', 'sources', *run.folded])
        else:
            try:
                schema_catalog.validate_proposal(p, available_columns=run.before)
                if p['variable'] != var:
                    raise ValueError('Proposal variable differs from checked output')
                run.add('proposal', 'pass', 'Proposal schema and internal references validate.')
            except Exception as exc:
                # Validation exceptions may contain respondent literals, so the
                # report records only the exception class. No semantic check may
                # continue from a proposal whose shape/references did not pass.
                run.add('proposal', 'fail', 'Proposal structure or references are invalid.',
                        error_type=type(exc).__name__)
                return False
    expected = ctx.get('expected_revision')
    if expected is None:
        run.add('revision', 'blocked', 'Trusted assembly revision was not supplied.')
    elif p and p.get('input_revision') != expected:
        run.add('revision', 'fail', 'Proposal belongs to a different assembly revision.')
    elif ctx.get('actual_revision') != expected:
        run.add('revision', 'blocked' if 'actual_revision' not in ctx else 'fail',
                'Caller must verify the current dataset and manifest against the approved revision.')
    else:
        run.add('revision', 'pass', 'Trusted current and approved input revisions agree.')
    deps = set(p.get('dependencies', []))
    if run.rule['scope'] == 'automatic':
        derivation = ctx.get('derivation')
        trusted_registry = ctx.get('trusted_derivation_registry')
        trusted = trusted_registry.get(var) if isinstance(trusted_registry, Mapping) else None
        if isinstance(derivation, Mapping):
            parents = derivation.get('parents', [])
            if isinstance(parents, list):
                deps.update(parent for parent in parents if isinstance(parent, str))
        if isinstance(trusted, Mapping):
            parents = trusted.get('parents', [])
            if isinstance(parents, list):
                deps.update(parent for parent in parents if isinstance(parent, str))

    derived = {source_id for source_id, entry in run.sources.items()
               if entry.get('kind') == 'derived_source'}
    undeclared_derived = sorted(derived - deps)
    run.add(
        'derived_source_dependency',
        'fail' if undeclared_derived else 'pass',
        'Every derived source must be a declared, revision-pinned GLD dependency.',
        undeclared=undeclared_derived,
    )

    absent = [source_id for source_id, entry in run.sources.items()
              if source_id not in run.before and not
              (entry['kind'] == 'derived_source' and source_id in deps and
               source_id in run.after and source_id in run.approved_dependencies)]
    # CHANGED (2026-10-02, lighter checks): with a matching receipt of the
    # submit step, a passing sources check is part of the proposal line. A
    # source that is still absent fails here as before.
    if absent or not run.submitted:
        run.add('sources', 'fail' if absent else 'pass',
                'Declared sources checked against the supplied data.',
                missing_columns=absent)

    missing_approvals = sorted(deps - run.approved_dependencies)
    unavailable = sorted(dependency for dependency in deps
                         if dependency not in run.after)
    invalid_records = sorted(set(run.invalid_dependency_records) & deps)
    if deps and not run.approved_dependency_context_valid:
        invalid_records.insert(0, '<approved_dependencies>')
    if invalid_records:
        dependency_status = 'fail'
    elif missing_approvals or unavailable:
        dependency_status = 'blocked'
    else:
        dependency_status = 'pass'
    run.add(
        'dependencies', dependency_status,
        'Executable dependencies require a trusted approval record and a materialized column.',
        missing_approvals=missing_approvals,
        unavailable=unavailable,
        invalid_records=invalid_records,
    )

    # Active proposals carry the approved-result fingerprints they were built
    # against. Automatic outputs instead take their parent pin from the trusted
    # approval record for the exact survey and assembly revision.
    pinned = p.get('dependency_revisions', {}) if p else {}
    current = ctx.get('actual_dependency_revisions', {})
    pinned = pinned if isinstance(pinned, Mapping) else {}
    current = current if isinstance(current, Mapping) else {}
    records = run.approved_dependency_records
    if run.rule['scope'] == 'automatic':
        pinned = {
            name: records[name]['result_revision']
            for name in deps
            if name in run.approved_dependencies
        }
    unpinned = sorted(name for name in deps if name not in pinned or pinned[name] is None)
    approval_mismatch = sorted(
        name for name in deps
        if name in pinned and name in run.approved_dependencies and
        not equal(pinned[name], records[name]['result_revision'])
    )
    unverified = sorted(name for name in deps if name not in current or current[name] is None)
    stale = sorted(
        name for name in deps
        if name in run.approved_dependencies and name not in unverified and
        not equal(records[name]['result_revision'], current[name])
    )
    if approval_mismatch or stale:
        run.add(
            'dependency_revision', 'fail',
            'A proposal pin, approved result, or current upstream result disagrees.',
            proposal_approval_mismatches=approval_mismatch,
            stale_dependencies=stale,
        )
    elif unpinned or unverified:
        run.add('dependency_revision', 'blocked',
                'Every dependency requires an approved-result pin and a current revision.',
                missing_pins=unpinned, missing_current=unverified)
    else:
        run.add('dependency_revision', 'pass',
                'Proposal, approval and current-result revisions agree for every dependency.',
                dependencies=sorted(deps))
    # CHANGED (2026-10-02, lighter checks): the run compares no assembled
    # column row by row. The approved plan (owner: "Ok") removes that
    # comparison from each card; it took 3.7 s to 5.1 s on every GEO card
    # (141 columns x 70,816 rows). In the run the executor passes the
    # read-only input columns into the result: a column that is the same
    # read-only object in the input and the result cannot have changed,
    # because the read-only flag stops every write. Any other column (a
    # replaced column, a writable array, a plain list, a preserved copy)
    # keeps the row-by-row comparison, so a changed input still fails.
    aliases = {a['source_id']: a['name'] for a in p.get('preserve_and_compare', {}).get('preserved_names', [])}
    changed = []
    for name, values in run.before.items():
        output_name = aliases.get(name, name)
        if name == var and name not in aliases and (p.get('construction') or {}).get('strategy') != 'verified_gld_variable_retained':
            changed.append(name)
        elif output_name not in run.after:
            changed.append(name)
        elif _unchanged_view(values, run.after[output_name]):
            continue
        elif name == var and var in schema_catalog.WEIGHT_VARIABLES:
            # CHANGED (2026-11-14, text weight): a retained weight of 0 or
            # less becomes missing (template_adapter.not_positive_rules), as
            # the do-file line does. Each other row stays as it was.
            if any(not equal(a, b) and not (numeric(a) and a <= 0 and stata_missing(b))
                   for a, b in zip(values, run.after[output_name])):
                changed.append(name)
        elif any(unequal_rows(values, run.after[output_name])):
            changed.append(name)
    run.add('input_preservation', 'fail' if changed else 'pass', 'Input columns must remain intact, including supplied targets.', columns=changed)
    schema = contract(var)
    if schema:
        # CHANGED (2026-10-01, B2 new constructions, stage 3): late addition
        # L1 of the B1 free simulation. A numpy scalar, for example the int64
        # of a direct copy of Year, is checked as its Python value.
        # CHANGED (2026-10-02, domain flag): a value outside the domain of
        # the contract is a review with its count, never a fail. Owner,
        # 2026-10-02: "This is over engineered. It should just show me the
        # numbers rather than deny the coding proposal." Only a type fault
        # fails. The range comes from the contract; age has no own branch
        # now (owner: "Use 200 as the age cap").
        _type_domain(run, schema['$defs']['value'])
    elif run.rule['scope'] == 'automatic' and isinstance(ctx.get('automatic_codes'), (list, tuple)):
        # CHANGED (2026-10-01, B2 new constructions): an automatic variable
        # has no contract. Its codes are the value labels of its pinned
        # template block, which the trusted caller supplies.
        codes = list(ctx['automatic_codes'])
        bad = count_values(run.values, lambda v: not missing(v) and not _has(v, codes))
        run.count('type_domain', bad, 'Nonmissing results checked against the codes of the pinned template block.')
    else:
        run.add('type_domain', 'blocked' if run.rule['scope'] == 'active' else 'review',
                'No active contract is available.' if run.rule['scope'] == 'active' else
                'Automatic output domains are checked through the trusted derivation result.')
    if not run.n: run.add('empty_result', 'blocked', 'An empty result cannot establish successful harmonization.')
    states = [run.condition(run.scope, i) for i in range(run.n)] if p else None
    run.scope_states = states
    mask = ctx.get('universe_mask')
    if mask is not None:
        if len(mask) != run.n or any(v is not None and type(v) is not bool for v in mask):
            run.add('universe', 'fail', 'Trusted universe mask has invalid length or states.')
            mask = None
    # The blank flag of each value, computed one time for the counts below.
    blank = missing_flags(run.values) if states is not None or mask is not None else None
    if states is not None:
        # CHANGED (2026-10-02, lighter checks): a value outside the declared
        # universe is a review with its count, never a fail. Owner,
        # 2026-10-02: "It should just show me the numbers rather than deny
        # the coding proposal." The card shows "N people outside the
        # universe have a value". A malformed trusted mask still fails.
        run.count('universe', sum((s is False or s is _NOT_APPLICABLE) and not b
                                  for s, b in zip(states, blank)),
                  'Values outside the declared universe need review.', review=True)
        unknown = sum(s is None and not b for s, b in zip(states, blank))
        run.count('universe_unknown', unknown, 'Values with unresolved applicability need review.', review=True)
    if mask is not None:
        run.count('trusted_universe', sum(s is False and not b for s, b in zip(mask, blank)), 'Values checked against the independently supplied universe.')
    elif states is None:
        run.add('universe', 'blocked', 'Neither a declared nor a trusted universe was supplied.')
    # CHANGED (2026-10-01, B4b item 19): the scope rule.
    _scope_printed(run, p)
    # CHANGED (2026-10-04, routes for every category variable): the route
    # chains that the questionnaire cannot reach.
    _route_reach(run, p)
    for question in p.get('questions', []):
        bindings = [b for b in p.get('bindings', []) if b.get('question_id') == question['id']]
        # CHANGED (2026-10-02, lighter checks): the skip rule of the question
        # is computed once, before the row loop. It depends on the question
        # and its bindings, not on the row (approved plan, owner: "Ok"). A
        # row with no stored answer counts in neither total, so its rule is
        # not evaluated. The counts do not change.
        rule = usable_applies_if(question, p.get('bindings', []))
        sources = [sid for b in bindings for sid in b.get('source_ids', [])]
        bad = unknown = 0
        # The rows with a stored answer in one of the sources, one flag for
        # each row (Run.source_flags).
        stored = [any(row) for row in zip(*(
            run.source_flags(sid, lambda v: not missing(v)) for sid in sources))] \
            if sources else [False] * run.n
        for i in range(run.n):
            if not stored[i]:
                continue
            applies = run.condition(rule, i, applicability=True)
            bad += applies is False or applies is _NOT_APPLICABLE
            unknown += applies is None
        # CHANGED (2026-09-29, check cleanup): a stored answer outside a
        # resolvable skip rule gives one review line with the count and the
        # question id. It never fails the result.
        if bad:
            message = (f'{bad:,} stored answer{"" if bad == 1 else "s"} to '
                       f'{question["id"]} come{"s" if bad == 1 else ""} from '
                       f'{"a person" if bad == 1 else "people"} whom its skip '
                       f'rule says {"was" if bad == 1 else "were"} not asked.')
        else:
            message = 'Stored answers were checked against the skip rule of the question.'
        run.add('question_universe', 'review' if bad else 'pass', message,
                affected_rows=int(bad), question_id=question['id'])
        if unknown:
            run.add('question_universe_unknown', 'review', 'Question applicability could not be established.', question_id=question['id'], affected_rows=unknown)
    _unmapped_stored_codes(run, states)
    _mapping(run, states)
    if run.rule['scope'] == 'automatic' and run.raw_proposal is None:
        # CHANGED (2026-10-01, B2 new constructions): an automatic variable
        # has no proposal and so no evidence. Its basis is the pinned
        # template formula, which the automatic check compares.
        _compare(run)
        return True
    # CHANGED (2026-10-27, check audit): the finding evidence is gone. It
    # counted the questionnaire items with no quote or no page text
    # (missing_evidence) and the quotes that are not on the page
    # (unmatched_quotes), and it gave review for any count or for a proposal
    # with no evidence. The card showed no line for it, but the [s] agent
    # read it. A citation changes no number, and the label rule already
    # checks the quotes of the labels. The automatic variable lost its pass
    # line "An automatic variable has no proposal evidence" too. Owner,
    # 2026-10-26: "Stop being so anal."
    _compare(run)
    if p.get('status') in ('partial', 'unresolved') or p.get('limitations'):
        run.add('limitations', 'review', 'The proposal declares incomplete coverage or unresolved limitations.', count=len(p.get('limitations', [])))
    return True


def _used_questions(run):
    """The question ids that the data logic uses, in order: the scope, each
    route condition and, in turn, the usable skip rule of each such
    question."""
    p = run.proposal
    questions = {q.get('id'): q for q in p.get('questions') or [] if isinstance(q, Mapping)}
    construction = p.get('construction') if isinstance(p.get('construction'), Mapping) else {}
    routes = construction.get('routes') if isinstance(construction.get('routes'), list) else []
    queue = list(route_question_ids(run.scope))
    for route in routes:
        if isinstance(route, Mapping):
            queue += route_question_ids(route.get('when'))
    used = []
    while queue:
        qid = queue.pop(0)
        if qid in used:
            continue
        used.append(qid)
        if qid in questions:
            queue += route_question_ids(usable_applies_if(questions[qid], p.get('bindings') or []))
    return used


def _unmapped_stored_codes(run, states):
    """Count the in-scope stored codes that the code map does not list.

    CHANGED (2026-09-29, card): build 2 removed the rule that every stored
    code of a map occurs in the data. A map can then point a printed answer
    at a code that nobody has, and the real code reads as blank. This review
    line holds the count, the column and the question id, never a value. It
    never fails the result. Only a single-choice question counts. A
    multiple-choice column can hold a code for "not chosen" that a correct
    map does not list, and the executor reads that code as blank, which is
    correct.

    CHANGED (2026-10-27, the card agent marks): a construction that the
    person directed gets no such review.
    """
    if states is None or run.whole:
        return
    p = run.proposal
    bindings = {b.get('question_id'): b for b in p.get('bindings') or [] if isinstance(b, Mapping)}
    questions = {q.get('id'): q for q in p.get('questions') or [] if isinstance(q, Mapping)}
    for qid in _used_questions(run):
        binding = bindings.get(qid)
        question = questions.get(qid)
        if (not isinstance(question, Mapping) or question.get('response_type') != 'single_choice'
                or not binding or binding.get('status') != 'matched'
                or not isinstance(binding.get('code_map'), list) or not binding['code_map']):
            continue
        for source_id in binding.get('source_ids') or []:
            stored = [code for link in binding['code_map']
                      if isinstance(link, Mapping) and link.get('source_id') == source_id
                      for code in link.get('stored_codes') or []]
            count = 0
            for row in range(run.n):
                if states[row] is not True:
                    continue
                value = run.source_value(source_id, row)
                if not missing(value) and not _has(value, stored):
                    count += 1
            if count:
                run.add('unmapped_stored_codes', 'review',
                        f'{count:,} in-scope {"row" if count == 1 else "rows"} of {source_id} '
                        f'({qid}) {"holds" if count == 1 else "hold"} a stored code that the '
                        f'code map of {qid} does not list.',
                        affected_rows=count, question_id=qid, source_id=source_id)


# CHANGED (2026-10-02, lighter checks): the strategies that the executor
# runs. A proposal with another strategy (or no construction) and no
# operation stays blocked, because nothing checks its result.
_RUN_STRATEGIES = ('direct_copy', 'verified_gld_variable_retained', 'recode_or_standardize',
                   'fixed_value_or_metadata', 'multi_question_construction')
MAPPING_BY_EXECUTOR = ('The executor computed the result from the declared construction. '
                       'The Python and Stata parity tests prove the operations.')


def _code_keys(codes):
    """The lookup keys of the nonmissing codes of a list, or None when a
    code cannot be a key. A key keeps a bool apart from a number, as
    ``equal`` does; equal numbers (1 and 1.0) share one key."""
    keys = set()
    for code in codes:
        if missing(code):
            continue
        try:
            keys.add((isinstance(code, bool), code))
        except TypeError:
            return None
    return keys


def _listed(value, keys, codes):
    """True when a nonmissing value equals one of ``codes``: one set lookup,
    or ``_has`` for a value or a list that cannot be a key."""
    if keys is not None:
        try:
            return (isinstance(value, bool), value) in keys
        except TypeError:
            pass
    return _has(value, codes)


def _mapping(run, states):
    """The mapping check of one result.

    CHANGED (2026-10-02, lighter checks): the checker no longer computes
    the whole result a second time and compares it row by row. The approved
    plan (owner: "Ok") removes that recomputation from each card; the
    Python-Stata parity tests and the executor tests prove the operations.
    The check keeps these parts:

    - ``expected_values`` from a trusted independent implementation (the
      automatic variables) are still compared row by row, because the
      checker does not compute them;
    - a construction that the executor does not run stays blocked;
    - the count of the observed source codes of a recode that no mapping
      row lists (``unmapped_codes``, review), on the in-scope rows.

    CHANGED (2026-10-02, lighter checks, verifier round 1): an outside
    executor keeps the full replay (``_replayed_mapping``). The runtime
    sets the trusted context key ``outside_executor``. Only the trusted
    in-process executor of the run skips the replay.
    """
    construction = run.proposal.get('construction') or {}
    strategy = construction.get('strategy')
    expected = run.context.get('expected_values')
    # An independent reference can validate complex calculations without accepting
    # the model's claimed statistics or embedding a second general interpreter.
    if expected is not None:
        if len(expected) != run.n:
            run.add('mapping', 'fail', 'Expected result has a different number of rows.')
        else:
            run.count('mapping', sum(not equal(a, b) for a, b in zip(expected, run.values)), 'Output compared with independently calculated expected values.')
        return
    # CHANGED (2026-10-02, lighter checks, verifier round 1): the approved
    # plan (owner: "Ok") removes the replay because the trusted
    # in-process executor computes the result. Nothing proves the result
    # of an outside executor, so it keeps the replay, and a wrong value
    # still fails. The runtime sets the key from defensive_copy_before.
    if run.context.get('outside_executor') is True:
        _replayed_mapping(run, states)
        return
    operation = construction.get('operation')
    if operation is None and strategy not in _RUN_STRATEGIES:
        run.add('mapping', 'blocked', 'This construction requires an independent expected result before it can be checked.')
        return
    run.add('mapping', 'pass', MAPPING_BY_EXECUTOR,
            **({'operation': operation} if operation is not None else {}))
    # CHANGED (2026-10-27, the card agent marks): a construction that the
    # person directed gets no unmapped_codes review.
    if operation is not None or strategy != 'recode_or_standardize' \
            or construction.get('unmapped') == 'preserve_nonmissing_source' \
            or run.whole:
        return
    source = construction.get('source_id')
    if source not in run.before and source not in run.after:
        run.add('mapping', 'blocked',
                'The declared mapping source is unavailable.', source=source)
        return
    codes = [code for item in construction.get('mapping') or []
             if isinstance(item, Mapping) for code in item.get('source_codes') or []]
    keys = _code_keys(codes)
    unmapped = 0
    for row in range(run.n):
        if states is not None and states[row] is not True:
            continue
        value = run.source_value(source, row)
        if not missing(value) and not _listed(value, keys, codes):
            unmapped += 1
    if unmapped:
        run.add('unmapped_codes', 'review', 'Observed source codes have no mapping and remain missing.', affected_rows=unmapped)


def _replayed_mapping(run, states):
    """The mapping replay of a result from an outside executor.

    CHANGED (2026-10-02, lighter checks, verifier round 1): this is the
    replay of harmonization-2 50e84e0, unchanged. It computes the result a
    second time on the in-scope rows and compares it row by row."""
    construction = run.proposal.get('construction') or {}
    strategy = construction.get('strategy')
    # CHANGED (2026-10-01, B2 new constructions): an operation of the closed
    # set is replayed with its Python form (constructions.row_function) on
    # the in-scope rows. It comes before the strategy test, because
    # pad_two_digit has the strategy recode_or_standardize and no mapping.
    # _operation_mapping then runs the fixed lines of the template block and
    # the comparison (_compare_with_fixed_rules), as for any construction,
    # so it never skips the fixed lines (B2 plan, R11).
    if construction.get('operation') is not None:
        _operation_mapping(run, states)
        return
    if strategy not in ('direct_copy', 'verified_gld_variable_retained', 'recode_or_standardize', 'fixed_value_or_metadata', 'multi_question_construction'):
        run.add('mapping', 'blocked', 'This construction requires an independent expected result before it can be checked.')
        return
    # CHANGED (2026-09-30, household fill): the replay has two passes. The
    # first pass gives the expected value of each in-scope row. For a
    # proposal with a household fill, the shared rule then fills the expected
    # values, and the comparison runs last. A row with an error is neither a
    # household value nor filled, and it stays one error.
    fill = construction.get('household_fill')
    fill = fill if isinstance(fill, Mapping) and strategy in (
        'direct_copy', 'recode_or_standardize') else None
    keys = []
    if fill is not None:
        keys = [key for key in fill.get('key_source_ids') or [] if isinstance(key, str)]
        absent = [key for key in keys if key not in run.before]
        if absent or not keys:
            run.add('mapping', 'blocked', 'A household key column is unavailable.',
                    columns=absent)
            return
    errors = unmapped = 0
    trace = None
    record = contract(run.variable) or {}
    numeric_target = _storage_kind(((record.get('$defs') or {}).get('value')) or {}) == 'number'
    if strategy == 'multi_question_construction':
        trace, outcomes = run.route_trace()
        routes = trace.routes
    expected_rows = [None] * run.n
    compared = [False] * run.n
    for row, actual in enumerate(run.values):
        if states is not None and states[row] is not True: continue
        if strategy == 'multi_question_construction':
            # The shared walk stops at the first true or unknown route. With
            # first-conclusive routing, a later true route cannot supersede an
            # earlier route whose truth is still unknown. A route that only
            # tests a skipped question does not stop the walk.
            index, outcome = outcomes[row]
            chosen = routes[index]['assign'] if outcome == 'assigned' else None
            if isinstance(chosen, Mapping) and isinstance(chosen.get('source_id'), str):
                # CHANGED (2026-10-05, the number routes): a route that gives
                # the value of a column. A blank value or a declared missing
                # code gives missing, as in the executor and the Stata block.
                value = run.source_value(chosen['source_id'], row)
                if missing(value):
                    value = None
            elif chosen is None or 'value' not in chosen:
                # The proposal's explicit fallback is unresolved_missing.  A
                # route walk that stops on unknown, or reaches no true route,
                # therefore has a deterministic expected value of missing.
                # route_states counts these rows.
                value = None
            else:
                value = chosen['value']
        elif strategy == 'fixed_value_or_metadata':
            if 'value' not in construction:
                run.add('mapping', 'blocked',
                        'The fixed-value construction has no value to check.')
                return
            value = construction['value']
        else:
            source = construction.get('source_id')
            if source not in run.before and source not in run.after:
                run.add('mapping', 'blocked',
                        'The declared mapping source is unavailable.', source=source)
                return
            value = run.source_value(source, row)
            # CHANGED (2026-09-30, household fill): a copy reads a blank as
            # Stata does (None, NaN or ""), as the executor's copy does. A
            # text of spaces is a value. The recode keeps the blank reading.
            blank = (missing(value) if strategy == 'recode_or_standardize'
                     else stata_missing(value))
            if blank: value = None
            elif strategy == 'recode_or_standardize':
                matches = [m['target'] for m in construction.get('mapping', []) if _has(value, m['source_codes'])]
                if len(matches) > 1: errors += 1; continue
                if matches: value = matches[0]
                elif construction.get('unmapped') == 'preserve_nonmissing_source':
                    # CHANGED (2026-10-27, the card agent marks): a numeric
                    # variable keeps the number, as the executor does.
                    value = value if numeric_target else _lossless_string(value)
                else: value = None; unmapped += 1
            elif construction.get('conversion') == 'lossless_numeric':
                try: value = float(value)
                except (ValueError, TypeError): errors += 1; continue
            elif construction.get('conversion') == 'lossless_string':
                value = _lossless_string(value)
        expected_rows[row] = value
        compared[row] = True
    if fill is not None:
        expected_rows, _counts = household_fill(
            expected_rows, {key: run.before[key] for key in keys}, compared)
    errors = _compare_with_fixed_rules(run, expected_rows, compared, errors)
    if errors is None:
        return
    run.count('mapping', errors, 'Computed output checked against the declared supported mapping.')
    if trace is not None:
        run.add('route_states', 'pass',
                'This counts the question states and the route outcomes for the in-scope rows.',
                **trace.counts)
    # CHANGED (2026-10-27, the card agent marks): no review for a
    # construction that the person directed.
    if unmapped and not run.whole: run.add('unmapped_codes', 'review', 'Observed source codes have no mapping and remain missing.', affected_rows=unmapped)



def household_period_parts(run) -> tuple:
    """The trusted time parts (column, width) of the household of one
    period, from the context key household_period, or () (Added
    2026-11-04, rotation panel). A malformed entry gives ()."""
    found = run.context.get('household_period')
    if not found or not isinstance(found, (list, tuple)):
        return ()
    parts = []
    for item in found:
        if isinstance(item, Mapping):
            column, width = item.get('column'), item.get('width')
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            column, width = item
        else:
            return ()
        if not isinstance(column, str) or isinstance(width, bool) \
                or not isinstance(width, int) or column not in run.before:
            return ()
        parts.append((column, width))
    return tuple(parts)


def _compare_with_fixed_rules(run, expected_rows, compared, errors):
    """Apply the fixed template lines to the expected rows and count the
    compared rows that differ from the result, or None after a blocked line.

    CHANGED (2026-09-30, B1 run loop): the replay applies the fixed lines of
    the template block with the same trusted inputs as the executor, so the
    replay equals the executor. Spec R5: "Apply the fixed lines of the GLD
    template blocks ... in Python too". CHANGED (2026-10-01, B2 new
    constructions): one function for the strategy replay and the operation
    replay, so neither skips the fixed lines."""
    try:
        try:
            from . import template_adapter
        except ImportError:
            import template_adapter
        # CHANGED (2026-10-02, build D head rule): the replay applies the
        # head rule of relationharm after the construction and before the
        # fixed lines, as the executor and the Stata block do.
        if run.variable == 'relationharm':
            trusted = fixed_rule_columns(run)
            if any(name not in trusted for name in HEAD_INPUTS):
                run.add('mapping', 'blocked',
                        'The approved hhid, pid, male and age of the head rule '
                        'are unavailable to the checker.')
                return None
            inputs = {name: trusted[name] for name in HEAD_INPUTS}
            # CHANGED (2026-11-04, rotation panel): in a rotation panel the
            # rule ranks the people of the household of one period, as the
            # executor does. The trusted context key household_period holds
            # the time parts and their widths.
            parts = household_period_parts(run)
            if parts:
                try:
                    from . import constructions
                except ImportError:
                    import constructions
                inputs['hhid'] = constructions.household_period_key(
                    inputs['hhid'], run.before, parts)
            expected_rows, _counts = household_head(expected_rows, inputs, compared)
        # CHANGED (2026-10-08, the education-age rule): the rules of the
        # do-file after the slot (final_rules), so the replay clears the
        # people below ed_mod_age as the executor does.
        expected_rows, _cleared, _pending = apply_fixed_rules(
            run.variable, expected_rows, template_adapter.final_rules(run.variable),
            fixed_rule_columns(run))
    except ValueError:
        run.add('mapping', 'blocked',
                'The fixed lines of the template block could not be replayed.')
        return None
    for row, actual in enumerate(run.values):
        if compared[row]:
            errors += not equal(expected_rows[row], actual)
    return errors


def _operation_mapping(run, states):
    """The mapping replay of an operation of the closed set.

    Added (2026-10-01, B2 new constructions). The date operations take the
    trusted display formats of the context key ``column_formats``. A derived
    operation reads its detailed variable from ``after`` only when the
    trusted context key ``approved_columns`` names it; else the mapping is
    blocked. A row whose operation raises an error counts as one error."""
    try:
        from . import constructions
    except ImportError:
        import constructions
    construction = run.proposal.get('construction') or {}
    trusted = run.context.get('approved_columns')
    trusted = set(trusted) if isinstance(trusted, (list, tuple)) else set()
    # CHANGED (2026-10-01, B4b simulation fix F1): an approved output that
    # the operation reads may be a declared dependency, when a condition of
    # the proposal names it. The controlled runtime pins it in the trusted
    # key actual_dependency_revisions, so the replay reads it too.
    pinned = run.context.get('actual_dependency_revisions')
    if isinstance(pinned, Mapping):
        trusted |= {name for name in schema_catalog.operation_reads(run.proposal)
                    if name in pinned}
    approved = {name: run.after[name] for name in trusted
                if isinstance(name, str) and name in run.after}
    formats = run.context.get('column_formats')
    try:
        # CHANGED (2026-11-04, rotation panel): household_count counts the
        # household of one period in a rotation panel (household_period).
        row_value = constructions.row_function(
            run.number_proposal, run.number_before,
            column_formats=formats if isinstance(formats, Mapping) else {},
            approved_columns=approved,
            household_period=household_period_parts(run))
    except constructions.OperationError:
        run.add('mapping', 'blocked',
                'The inputs of the operation are unavailable to the checker.',
                operation=construction.get('operation'))
        return
    errors = 0
    expected_rows = [None] * run.n
    compared = [False] * run.n
    for row in range(run.n):
        if states is not None and states[row] is not True:
            continue
        try:
            expected_rows[row], _counted = row_value(row)
        except constructions.OperationError:
            errors += 1
            continue
        compared[row] = True
    errors = _compare_with_fixed_rules(run, expected_rows, compared, errors)
    if errors is None:
        return
    run.count('mapping', errors, 'Computed output checked against the operation of the closed set.',
              operation=construction.get('operation'))


def provided_sources(proposal):
    """Return the provided sources that the checker compares with the result.

    CHANGED (2026-09-29, check cleanup): the model need not repeat the
    provided classifications. The list holds ``provided_source_ids``, then,
    for a constructed result, every source of kind
    ``provided_classification``. No source is listed twice.
    """
    comparison = proposal.get('preserve_and_compare')
    comparison = comparison if isinstance(comparison, Mapping) else {}
    result = []
    for source in comparison.get('provided_source_ids') or []:
        if isinstance(source, str) and source not in result:
            result.append(source)
    construction = proposal.get('construction')
    if isinstance(construction, Mapping) and construction.get('strategy') not in (
            'verified_gld_variable_retained', 'direct_copy'):
        for source in proposal.get('sources') or []:
            if isinstance(source, Mapping) \
                    and source.get('kind') == 'provided_classification' \
                    and isinstance(source.get('id'), str) \
                    and source['id'] not in result:
                result.append(source['id'])
    return result


def comparison_maps(run):
    """Return the code map of each provided source and where it comes from.

    A reviewed map in the trusted context (``comparison_maps``) wins. Else
    the proposal's ``preserve_and_compare.code_alignment`` rows of that
    source give the map. A source without either has no map.
    """
    comparison = run.proposal.get('preserve_and_compare')
    comparison = comparison if isinstance(comparison, Mapping) else {}
    reviewed = run.context.get('comparison_maps')
    reviewed = reviewed if isinstance(reviewed, Mapping) else {}
    aligned = {}
    for row in comparison.get('code_alignment') or []:
        if isinstance(row, Mapping) and isinstance(row.get('source_id'), str):
            aligned.setdefault(row['source_id'], []).append({
                'source_codes': list(row.get('source_codes') or []),
                'target': row.get('target')})
    maps, origins = {}, {}
    for source in provided_sources(run.proposal):
        if reviewed.get(source) is not None:
            maps[source], origins[source] = reviewed[source], 'reviewed'
        elif source in aligned:
            maps[source], origins[source] = aligned[source], 'proposal'
    return maps, origins


def _status_group(value):
    return next((name for code, name in _PROVIDED_GROUPS if equal(value, code)),
                'missing')


def provided_status_comparison(values, provided, maps, origins=None, rows=None):
    """Compare the result with the aligned provided status, row by row.

    ``provided`` holds the values of each provided source after its missing
    codes. ``maps`` holds the code map of each source. For one row, the
    aligned status is the one target of the provided sources whose value
    matches. No match means missing. Two different targets are a conflict,
    and a conflict counts as a disagreement. The disagreements are grouped
    by the lstatus result: employed, unemployed, outside and missing. A
    result outside 1, 2 and 3 counts as missing. The return value holds
    counts, source names and group names only, never a data value.

    CHANGED (2026-10-04, lstatus fix A3, F21): ``rows`` holds the rows to
    compare, the people inside the universe (None: every row, as before).
    CARD-RULES section 1, rule 1: every count on a card counts only the
    people inside the universe. Before, a person outside the universe with
    a blank result and a blank provided status counted as an agreement, and
    one with a provided status counted as a disagreement.
    """
    sources = list(provided)
    groups = [name for _, name in _PROVIDED_GROUPS] + ['missing']
    disagreements = dict.fromkeys(groups, 0)
    cells = Counter()
    agree = conflicts = 0
    compared = range(len(values)) if rows is None else list(rows)
    for row in compared:
        value = values[row]
        targets = []
        for source in sources:
            raw = provided[source][row]
            if missing(raw):
                continue
            for item in maps.get(source) or []:
                if not isinstance(item, Mapping):
                    continue
                if _has(raw, item.get('source_codes') or []) and not any(
                        equal(item.get('target'), seen) for seen in targets):
                    targets.append(item.get('target'))
        group = _status_group(value)
        if len(targets) > 1:
            aligned = 'conflict'
            conflicts += 1
        else:
            aligned = _status_group(targets[0]) if targets else 'missing'
        cells[(group, aligned)] += 1
        if aligned == group:
            agree += 1
        else:
            disagreements[group] += 1
    crosstab = [{'result': group, 'provided': aligned, 'rows': cells[(group, aligned)]}
                for group in groups for aligned in groups + ['conflict']
                if cells[(group, aligned)]]
    return {
        'sources': sources,
        'alignment_origin': dict(origins or {}),
        'compared_rows': len(compared),
        'agree_rows': agree,
        'disagree_rows': len(compared) - agree,
        'disagreements_by_group': disagreements,
        'conflict_rows': conflicts,
        'crosstab': crosstab,
        'maximum_disagreements_per_group': PROVIDED_GROUP_MAX_DISAGREEMENTS,
    }


def _compare_lstatus(run, provided):
    """Compare the labor-status result with every provided classification."""
    present = []
    for source in provided:
        if source not in run.before:
            run.add('provided_comparison', 'blocked', 'Provided comparison source is unavailable.', source=source)
        else:
            present.append(source)
    if not present:
        return
    maps, origins = comparison_maps(run)
    unaligned = [source for source in present if source not in maps]
    if unaligned:
        run.add('provided_comparison', 'review',
                'The comparison with the provided variables needs a code alignment.',
                sources=unaligned)
        return
    columns = {source: [run.source_value(source, row) for row in range(run.n)]
               for source in present}
    # CHANGED (2026-10-04, lstatus fix A3, F21): only the people inside the
    # universe (the scope state True) are compared.
    inside = (None if run.scope_states is None else
              [row for row, state in enumerate(run.scope_states) if state is True])
    metrics = provided_status_comparison(
        run.values, columns, {source: maps[source] for source in present},
        {source: origins[source] for source in present}, rows=inside)
    over = any(count > PROVIDED_GROUP_MAX_DISAGREEMENTS
               for count in metrics['disagreements_by_group'].values())
    # CHANGED (2026-10-02, lighter checks): over the limit is a review with
    # the counts of each group, never a fail (see the constant).
    run.add('provided_comparison', 'review' if over else 'pass',
            'The result was compared by code with the provided classifications. '
            f'More than {PROVIDED_GROUP_MAX_DISAGREEMENTS} disagreements in a '
            'labor-status group need review.',
            **metrics)


def _compare(run):
    provided = provided_sources(run.proposal)
    if not provided:
        run.add('provided_comparison', 'pass', 'No provided comparator was declared.')
        return
    if run.variable == 'lstatus':
        _compare_lstatus(run, provided)
        return
    maps = run.context.get('comparison_maps', {})
    for source in provided:
        if source not in run.before:
            run.add('provided_comparison', 'blocked', 'Provided comparison source is unavailable.', source=source)
            continue
        mapping = maps.get(source)
        if mapping is None:
            run.add('provided_comparison', 'review', 'Provide a reviewed code alignment for the supplied comparator.', source=source)
            continue
        compared = mismatched = unaligned = 0
        missing_disagreements = both_missing = 0
        for row, output in enumerate(run.values):
            raw = run.source_value(source, row)
            raw_missing, output_missing = missing(raw), missing(output)
            if raw_missing or output_missing:
                compared += 1
                if raw_missing != output_missing:
                    mismatched += 1
                    missing_disagreements += 1
                else:
                    both_missing += 1
                continue
            matches = [m['target'] for m in mapping if _has(raw, m['source_codes'])]
            if len(matches) != 1: unaligned += 1; continue
            compared += 1
            mismatched += not equal(matches[0], output)
        run.add('provided_comparison', 'review' if mismatched or unaligned else 'pass', 'Compared constructed results with the reviewed supplied-code alignment.',
                source=source, compared_rows=compared, disagreements=mismatched,
                missing_state_disagreements=missing_disagreements,
                unaligned_rows=unaligned,
                # CHANGED (2026-10-01, B2 new constructions, stage 3): the rows
                # where both are blank, so a card can count the rows that agree
                # with a value (the comparison of a derived broad variable).
                both_missing_rows=both_missing)


def _row_key_views(run, keys) -> dict:
    """The output column of each row key.

    CHANGED (2026-10-01, B2 new constructions): a row key with the name of
    the variable moves to its preserved name, because the result takes its
    place (decision B2-D24: an assembled hhid stays as hhid_src). The
    executor keeps the row key values there, and input_preservation checks
    them. Every other row key keeps its own name."""
    aliases = {}
    preserve = run.proposal.get('preserve_and_compare')
    for item in (preserve or {}).get('preserved_names') or [] \
            if isinstance(preserve, Mapping) else []:
        if isinstance(item, Mapping) and isinstance(item.get('source_id'), str) \
                and isinstance(item.get('name'), str):
            aliases[item['source_id']] = item['name']
    return {key: aliases[key] if key == run.variable and key in aliases
            and aliases[key] in run.after else key for key in keys}


def _trusted_row_key_receipt_matches(run, keys) -> bool:
    """Return whether payload validation still covers these exact key views."""
    receipt = run.context.get('row_key_receipt')
    if not isinstance(receipt, Mapping) or set(receipt) != {
            'input_revision', 'row_keys', 'row_count'}:
        return False
    receipt_keys = receipt.get('row_keys')
    receipt_revision = receipt.get('input_revision')
    return (
        isinstance(receipt_keys, list) and
        receipt_keys == list(keys) and
        type(receipt.get('row_count')) is int and
        receipt['row_count'] == run.n and
        receipt_revision == run.context.get('expected_revision') and
        receipt_revision == run.context.get('actual_revision') and
        all(run.before[key] is run.after[view]
            for key, view in _row_key_views(run, keys).items())
    )


def _row_keys_complete_and_unique(before, keys, row_count) -> bool:
    """Validate key tuples with one streaming set and no full rows copy."""
    seen = set()
    for row in zip(*(before[key] for key in keys)):
        if any(missing(value) for value in row) or row in seen:
            return False
        seen.add(row)
    return len(seen) == row_count


def check_result(variable: str, before: Mapping[str, Sequence], after: Mapping[str, Sequence], *,
                 proposal: dict | None = None, context: dict | None = None) -> dict:
    """Check one result without mutating columns.

    Context is caller-owned, never copied from a model answer. Required:
    expected_revision/actual_revision and stable row_keys (or row_ids_before /
    row_ids_after). A trusted row_key_receipt can reuse payload validation only
    while its revision, ordered keys and row count match and both mappings keep
    the same key-column objects. Dependencies additionally require
    expected_survey_id, approved_dependencies identity records and
    actual_dependency_revisions. Optional: expected_values, universe_mask,
    evidence_documents, comparison_maps and group-specific data.
    Missing specialized prerequisites remain visible. No pass grants approval.

    CHANGED (2026-10-02, lighter checks): a trusted ``submission_receipt``
    (proposal_runtime.run_submission) that covers this exact proposal and
    input inventory replaces the second schema validation with one line,
    and the passing sources and row checks join that line. The report
    lists the checks that ran (``checks_ran``).
    """
    if variable not in REGISTRY:
        raise ValueError(f'No checker assignment for {variable}')
    run = Run(variable, before, after, proposal, context)
    run.submitted = run.rule['scope'] == 'active' and _submission_receipt_matches(run)
    run.add('checker_assignment', 'pass', 'Registered common and specialized checks selected.', group=run.rule['group'], scope=run.rule['scope'])
    sizes_before = {len(v) for v in before.values()}
    sizes_after = {len(v) for v in after.values()}
    if len(sizes_before) != 1 or len(sizes_after) != 1 or sizes_before != sizes_after:
        run.add('row_stability', 'fail', 'Input/output column lengths or row counts differ.')
        return _report(run)
    keys = run.context.get('row_keys', [])
    views = _row_key_views(run, keys) if keys else {}
    if keys and all(k in before and views[k] in after for k in keys):
        if _trusted_row_key_receipt_matches(run, keys):
            # CHANGED (2026-10-02, lighter checks): with the receipt of the
            # submit step too, the passing row check is part of the proposal
            # line. A length difference above still fails.
            if run.submitted:
                run.folded.append('row_stability')
            else:
                run.count('row_stability', 0, 'Row identifiers checked in their original order.')
        elif not _row_keys_complete_and_unique(before, keys, run.n):
            run.add('row_stability', 'blocked', 'Supplied row keys are incomplete or nonunique; use unique tracking IDs.')
        else:
            # One flag list for each key (unequal_rows), and then one
            # count of the rows where a key differs.
            if all(_row_sequence(before[k]) and _row_sequence(after[views[k]])
                   and len(before[k]) == len(after[views[k]]) == run.n for k in keys):
                flags = [unequal_rows(before[k], after[views[k]]) for k in keys]
                changed = sum(any(row) for row in zip(*flags))
            else:
                changed = sum(any(not equal(before[k][i], after[views[k]][i]) for k in keys)
                              for i in range(run.n))
            run.count('row_stability', changed, 'Row identifiers checked in their original order.')
    else:
        left, right = run.context.get('row_ids_before'), run.context.get('row_ids_after')
        if left is None or right is None:
            run.add('row_stability', 'blocked', 'Stable keys or independently tracked row IDs are required.')
        elif (len(left) != run.n or len(right) != run.n or
              any(not equal(a, b) for a, b in zip(left, right)) or
              any(missing(v) for v in left) or len(set(left)) != run.n):
            run.add('row_stability', 'fail', 'Row identifiers changed or are incomplete.')
        else: run.add('row_stability', 'pass', 'Independent row IDs are unchanged.')
    if variable not in after:
        run.add('output_column', 'blocked', 'The output column is missing.')
        return _report(run)
    if run.rule['scope'] == 'deferred':
        run.count('deferred', count_values(run.values, lambda v: not missing(v)), f'Deferred {variable} must remain missing.')
        return _report(run)
    if not _common(run):
        return _report(run)
    try:
        from .specialized_checks import check_specialized
    except ImportError:
        from specialized_checks import check_specialized
    # CHANGED (2026-10-27, the card agent marks): the content checks read the
    # content view, in which each row that a directed part made is blank. So
    # a value that the person directed gives no content finding. The
    # integrity checks above ran on every row. A mark never makes a content
    # finding worse than the same values with no mark (_content_checks).
    _content_checks(run, check_specialized)
    # Added (2026-11-04, the override question): a line that repeats a rule
    # that the person overrode on this card becomes a review line with the
    # override flag (override_rules.honor_overrides), so [a] stays open.
    # Before, a yes to the crosswalk rule of industrycat_isic or occup_isco
    # ended in a blocked classification_crosswalk line, and the person could
    # not approve the card. Owner, 2026-11-03: "if you say yes, then it will
    # continue giving the proposal based on what you said to the agent."
    try:
        from . import override_rules
    except ImportError:
        import override_rules
    override_rules.honor_overrides(variable, run.proposal, run.findings)
    return _report(run)


# The order of the statuses of a content finding, from the best to the worst.
_CONTENT_RANK = {'pass': 0, 'review': 1, 'blocked': 2, 'fail': 3}


def _content_weight(findings):
    """The weight of the findings of one content check: the worst status, and
    then the sum of the counts of the rows or the households that they name
    (the metrics affected_* and unclassified_*). A larger weight is worse.
    Added (2026-10-27, the card agent marks)."""
    rank = max((_CONTENT_RANK.get(item.get('status'), 3) for item in findings),
               default=0)
    count = 0
    for item in findings:
        metrics = item.get('metrics')
        for name, value in (metrics.items() if isinstance(metrics, Mapping) else ()):
            if (name.startswith(('affected_', 'unclassified_'))
                    and isinstance(value, int) and not isinstance(value, bool)):
                count += value
    return rank, count


def _never_worse(viewed, plain):
    """The content findings of a run with a directed part.

    ``viewed`` are the findings of the content view, and ``plain`` are the
    findings of the same values with no mark. For each check, the findings
    of the view stay only when they are better than the plain findings. Else
    the plain findings stay. A check that the view does not give is better
    in the view when its plain findings do not pass, so it is dropped. A
    check that only the view gives is dropped. The checks keep the order of
    the plain findings. Some content checks count a blank as a fault, for
    example the head check, the blank identifier and the eligible coverage.
    In the view, a directed row is blank, so these checks keep the plain
    findings. Added (2026-10-27, the card agent marks)."""
    views = {}
    for item in viewed:
        views.setdefault(item['check'], []).append(item)
    groups = {}
    for item in plain:
        groups.setdefault(item['check'], []).append(item)
    kept = []
    for check, base in groups.items():
        items = views.get(check)
        if items is None:
            if _content_weight(base)[0] == 0:
                kept.extend(base)
            continue
        kept.extend(items if _content_weight(items) < _content_weight(base) else base)
    return kept


def _content_checks(run, check):
    """Run the content checks ``check`` on the content view of ``run``.

    With no directed row, the checks run one time on the real values, as
    before. With a directed row, they also run on the real values, and
    _never_worse keeps the better findings of each check. So a mark never
    makes a content finding worse than the same values with no mark. Added
    (2026-10-27, the card agent marks). Owner, 2026-10-26: "Don't add a
    check on what I'm saying."""
    start = len(run.findings)
    with run.content_view():
        check(run)
    if not (run.parts and any(run.directed_rows)):
        return
    viewed = run.findings[start:]
    del run.findings[start:]
    check(run)
    plain = run.findings[start:]
    del run.findings[start:]
    run.findings.extend(_never_worse(viewed, plain))


def _report(run):
    counts = Counter(f['status'] for f in run.findings)
    status = next((s for s in ('fail', 'blocked', 'review') if counts[s]), 'pass')
    # CHANGED (2026-10-02, lighter checks): checker.json keeps a record of
    # the checks that ran, in their order. The checks that the proposal line
    # covers are in the metric ``covers`` of that line.
    ran = list(dict.fromkeys(f['check'] for f in run.findings))
    # CHANGED (2026-10-30, card issue): the variable is a plain str too. Each
    # other field is a literal, a count or a finding of Run.add, so no field
    # holds a numpy value.
    return {'checker_version': 1, 'variable': _python_scalar(run.variable),
            'scope': run.rule['scope'],
            'status': status, 'approved': False, 'rows': run.n,
            'summary': dict(counts), 'findings': run.findings, 'checks_ran': ran,
            'limits': 'These are deterministic checks of supplied inputs and outputs, not proof of semantic equivalence or human approval.'}
