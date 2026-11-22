"""Variable-family checks. Missing documentation produces a visible review duty.

These checks adapt the aggregate audit reporting used by Codes/tools/gld_audit.py;
source inspection and report rendering remain separate from data correction.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
import hashlib
import re

try:
    from .checker_layer import contract, equal, missing, number_stats, numeric
    from . import checker_layer, schema_catalog
except ImportError:
    from checker_layer import contract, equal, missing, number_stats, numeric
    import checker_layer
    import schema_catalog


def _is(value, *options):
    return any(equal(value, option) for option in options)


# The review limit for a labor-status result. A coverage share under the
# limit is a review item with counts. It never approves or rejects the
# result. The percent limit is a default that the owner can change.
# CHANGED (2026-09-29, check cleanup): the ambiguous-row, route and
# supplied-group limits are gone. The route counts and the comparison with
# the provided variables show the same rows.
COVERAGE_MIN_PERCENT = 95.0


def _percent(part, whole):
    return round(100 * part / whole, 1) if whole else 0.0


def _eligible_rows(run, age_columns):
    """Return the in-scope rows at or above the approved labor age."""
    states = run.scope_states
    rows = []
    for i in range(run.n):
        if states[i] is not True:
            continue
        if age_columns is not None:
            age, minimum = age_columns[0][i], age_columns[1][i]
            if numeric(age) and numeric(minimum) and age < minimum:
                continue
        rows.append(i)
    return rows


def _lstatus_thresholds(run, age_columns):
    """Add the eligible-coverage limit for a full or partial labor-status result."""
    if run.scope_states is None:
        return
    eligible = _eligible_rows(run, age_columns)
    total = len(eligible)
    classified = sum(not missing(run.values[i]) for i in eligible)
    run.add('eligible_coverage',
            'review' if not total or classified * 100 < COVERAGE_MIN_PERCENT * total
            else 'pass',
            'This counts the eligible rows that have a labor status. A low share needs review.',
            eligible_rows=total, classified_rows=classified,
            unclassified_rows=total - classified,
            coverage_percent=_percent(classified, total),
            minimum_percent=COVERAGE_MIN_PERCENT)


def _group_count(run, check, status):
    """The people outside the lstatus group of ``check`` with a value: a
    blank lstatus is outside every group.

    Added (2026-10-09, the lstatus group). The code of the group comes from
    checker_layer.LSTATUS_GROUP_TABLE, the one table of the groups. Each of
    the three universe checks is a review line with this count, never a
    fail; without an lstatus column it stays blocked. Owner, 2026-10-02:
    "It should just show me the numbers rather than deny the coding
    proposal", and 2026-10-09: "not add a layer here that would block. Just
    flag that". The group rule of the run blanks these values (the do-file
    does too), so the count is 0 on a result of the run."""
    code = checker_layer.LSTATUS_GROUP_CODES[check]
    # CHANGED (2026-11-20, faster checks): each distinct value is tested one
    # time (checker_layer.value_flags). The count does not change.
    blank = checker_layer.missing_flags(run.values)
    other = checker_layer.value_flags(status, lambda s: not equal(s, code))
    return sum(not b and o for b, o in zip(blank, other))


def _employed(run):
    cols = run.columns('lstatus', check='employed_universe')
    if cols:
        run.count('employed_universe', _group_count(run, 'employed_universe', cols[0]),
                  'Job variables must be missing outside confirmed employment, including unknown labor status.',
                  review=True)


# CHANGED (2026-10-02, lighter checks): the value bounds of one variable that
# a person can store but should look at. Each is a review with its count on
# the card, never a fail. Owner, 2026-10-02: "It should just show me the
# numbers rather than deny the coding proposal." The approved plan of the
# lighter checks (owner: "Ok") names them the plausibility checks.
PLAUSIBILITY_CHECKS = ('household_size_positive', 'interval_nonnegative', 'weekly_hours',
                       'wage_nonnegative', 'weight_positive', 'annual_hours_nonnegative',
                       'job_count', 'job_count_integer', 'job_count_documented_maximum')


def _range(run, check, low=None, high=None, *, review=False):
    bad = checker_layer.count_values(run.values, lambda v: not missing(v) and (
        not numeric(v) or low is not None and v < low or high is not None and v > high))
    run.count(check, bad, 'Results checked against the applicable numeric bounds.', review=review)


def _age(run):
    # CHANGED (2026-10-02, domain flag): a negative age and a fraction from
    # age five are review lines with their counts, never a fail. Owner,
    # 2026-10-02: "It should just show me the numbers rather than deny the
    # coding proposal." The age cap is the maximum of the contract (owner:
    # "Dont restrict the age!! Use 200 as the age cap"). type_domain still
    # fails a value that is not a number.
    _range(run, 'age_nonnegative', 0, review=True)
    run.count('age_integer', checker_layer.count_values(
                  run.values, lambda v: numeric(v) and v >= 5 and v != int(v)),
              'Fractional ages are accepted below five; ages five and older must be completed whole years.',
              review=True)
    cap = ((contract('age') or {}).get('$defs', {}).get('value') or {}).get('maximum')
    if numeric(cap):
        run.count('age_plausibility',
                  checker_layer.count_values(run.values, lambda v: numeric(v) and v > cap),
                  f'Ages over {cap:g} need source review; no observations are changed.',
                  review=True)
    construction = run.proposal.get('construction') or {}
    if construction.get('strategy') == 'imputation':
        if 'expected_values' not in run.context:
            run.add('age_imputation', 'blocked', 'Band/date constructions require independently calculated expected ages.')
        run.add('age_source_precedence', 'review', 'Confirm exact age and supported dates were unavailable before using age bands.')


# CHANGED (2026-09-30, B1 run loop): the household checks of relationcs and
# relationharm wait for build D, because hhid does not exist before build B2.
# Owner, 2026-09-30: "can we move the household checks of relationharm to
# build D?" The one checker group serves both variables, so the move covers
# both. They get one review line, which does not block the card. hsize keeps
# the checks, and build D can call _household_groups for the two variables.
# CHANGED (2026-10-02, build D head rule): relationharm has its head check
# now (_household_heads). relationcs keeps the review line.
# CHANGED (2026-10-15, no plan labels): the line names no build of the plan.
# It was "The household checks wait for build D." Owner, 2026-10-15: "Please
# make sure that nothing says (build D) or somethign int he runs". A saved
# checker.json keeps its old line, because the record does not change.
HOUSEHOLD_CHECKS_WAIT = 'The run does not do the household checks of this variable yet.'
HEAD_CHECK = ('Each household has exactly one head after the head rule. A '
              'household with no relationharm value does not count.')


def _household(run):
    if run.variable == 'relationcs':
        run.add('household_groups', 'review', HOUSEHOLD_CHECKS_WAIT)
        return
    if run.variable == 'relationharm':
        _household_heads(run)
        return
    _household_groups(run)


def _household_heads(run):
    """Count the households that do not have exactly one head.

    Added (2026-10-02, build D head rule). Owner, 2026-10-02: "So there
    should be one household head." The households come from the approved
    hhid (checker_layer.fixed_rule_columns), never from a raw column. A
    household whose members have no relationharm value gets no head from
    the rule, so it does not count. Any other household that does not have
    exactly one head is a fault of the rule.

    CHANGED (2026-10-27, check audit): such a household gives review with
    the count of the households, and [a] stays open. It gave fail, which
    refused [a]. Owner, 2026-10-17: "checks flag, never block"."""
    trusted = checker_layer.fixed_rule_columns(run)
    if 'hhid' not in trusted or len(trusted['hhid']) != run.n:
        run.add('household_heads', 'blocked', 'The approved hhid is unavailable.')
        return
    # CHANGED (2026-11-04, rotation panel): in a rotation panel a household
    # is the hhid of one period (the context key household_period), as the
    # head rule groups it. Else it is hhid, as before.
    keys = _household_keys(run, trusted['hhid'])
    if keys is None:
        return
    households = {}
    for row, key in enumerate(keys):
        if not checker_layer.stata_missing(key):
            households.setdefault(checker_layer._household_part(key), []).append(row)
    empty = bad = 0
    for rows in households.values():
        if all(checker_layer.stata_missing(run.values[row]) for row in rows):
            empty += 1
        elif sum(equal(run.values[row], checker_layer.HEAD_CODE) for row in rows) != 1:
            bad += 1
    run.add('household_heads', 'review' if bad else 'pass', HEAD_CHECK,
            affected_households=bad, households=len(households),
            no_relationship_households=empty)


def _household_keys(run, hhid):
    """The household of each row: the household of one period in a rotation
    panel (constructions.household_period_key of the trusted time parts),
    else hhid. None after a review line, when the key cannot be made.

    Added (2026-11-04, rotation panel). Owner, 2026-11-03: "if rotation
    panel, we need to code hhid and pid without the time component."
    """
    parts = checker_layer.household_period_parts(run)
    if not parts:
        return list(hhid)
    try:
        try:
            from . import constructions
        except ImportError:
            import constructions
        return constructions.household_period_key(hhid, run.before, parts)
    except ValueError:
        # CHANGED (2026-11-04, check round 3 of the build): active voice and
        # the glossary term household key. The text said "The household of
        # one period could not be made".
        run.add('household_period', 'review',
                'Code could not make the household key from hhid and the time part.')
        return None


def _household_groups(run):
    period = run.context.get('period_keys', [])
    # CHANGED (2026-11-04, rotation panel): a person-period file with no time
    # key gives review, and [a] stays open. It gave blocked. Owner,
    # 2026-10-17: "checks flag, never block".
    if run.proposal.get('scope', {}).get('row_unit') == 'person_period' and not period:
        run.add('household_period', 'review', 'Person-period data have no time key, so the household checks cannot keep the periods apart.')
    names = ['hhid', *period]
    cols = run.columns(*names, check='household_groups')
    if not cols: return
    # CHANGED (2026-11-04, rotation panel): in a rotation panel the groups are
    # the households of one period (_household_keys), as hsize counts them.
    parts = checker_layer.household_period_parts(run)
    if parts:
        keys = _household_keys(run, cols[0])
        if keys is None:
            return
        cols = [keys]
    groups = defaultdict(list)
    unknown = 0
    for i in range(run.n):
        key = tuple(column[i] for column in cols)
        if any(missing(v) for v in key): unknown += 1
        else: groups[key].append(i)
    # CHANGED (2026-10-27, check audit): household_identifiers and
    # household_size_consistency give review with their counts, and [a] stays
    # open. They gave fail, which refused [a]. The count shows the same rows.
    # Owner, 2026-10-17: "checks flag, never block".
    run.count('household_identifiers', unknown, 'Household checks require nonmissing household and period identifiers.',
              review=True)
    if run.variable == 'hsize':
        # CHANGED (2026-10-02, lighter checks): a review (PLAUSIBILITY_CHECKS).
        _range(run, 'household_size_positive', 1, review=True)
        inconsistent = sum(len({run.values[i] for i in rows if not missing(run.values[i])}) > 1 for rows in groups.values())
        # CHANGED (2026-10-04, build D2a): the size distribution of the
        # households (household_size_bands), for the households-by-size table of
        # the hsize card.
        run.add('household_size_consistency', 'review' if inconsistent else 'pass', 'Household size must be constant within household-period.', affected_households=inconsistent,
                sizes=household_size_bands(run.values, groups))
        # CHANGED (2026-10-27, check audit): household_roster_size is gone.
        # It compared the size only with the context key complete_roster,
        # which no caller supplies, so it gave one fixed review line on
        # every card. Owner, 2026-10-26: "Stop being so anal."
    # CHANGED (2026-10-02, build D head rule): the relationharm branch is
    # gone. It kept two reported heads, and the owner's rule replaces it
    # (_household_heads). Owner, 2026-10-02: "So there should be one
    # household head."
    else:
        run.add('relationship_source_codes', 'review', 'Original relationship categories require their survey-specific codebook.')


# CHANGED (2026-10-04, build D2a): the size bands of the households-by-size
# table on the hsize card, the hsize row of CARD-RULES.md section 4: "1, 2,
# 3, 4, 5, 6, 7-9, 10+". (label, lowest size, highest size or None).
HOUSEHOLD_SIZE_BANDS = (('1', 1, 1), ('2', 2, 2), ('3', 3, 3), ('4', 4, 4),
                        ('5', 5, 5), ('6', 6, 6), ('7-9', 7, 9), ('10+', 10, None))


def household_size_bands(values, groups):
    """The households and their people in each size band, from the hsize
    of each household. Counts only, never a key or a value of one row.

    Added (2026-10-04, build D2a). Owner, 2026-10-04: "1 2 6 7" (build D,
    item 2: "hsize: a count per household"). ``groups`` maps each household
    key to its rows. A household whose rows have two sizes, or no size, or
    a size outside the bands counts in ``other_households``."""
    bands = [{'band': label, 'households': 0, 'people': 0}
             for label, _low, _high in HOUSEHOLD_SIZE_BANDS]
    other = 0
    for rows in groups.values():
        sizes = {values[i] for i in rows if not missing(values[i])}
        size = next(iter(sizes)) if len(sizes) == 1 else None
        place = None
        if numeric(size) and size == int(size):
            place = next((index for index, (_label, low, high)
                          in enumerate(HOUSEHOLD_SIZE_BANDS)
                          if size >= low and (high is None or size <= high)), None)
        if place is None:
            other += 1
            continue
        bands[place]['households'] += 1
        bands[place]['people'] += len(rows)
    return {'households': len(groups), 'bands': bands, 'other_households': other}


# CHANGED (2026-10-04, build D2a): the owner's rule for potential_lf and
# underemployment: a person whose answer is blank gets no code. Owner,
# 2026-10-04: "Potential_lf shoud just be seeking but not available or those
# not seeking but available" and "Underemployment should basically be a
# question among the employed, who still want to work more work". The brief
# of the build: "Missing when a part cannot be established". A code that a
# route gives only because it reads a blank answer as an answer (for example
# ne, not_in or eq null on a blank) breaks the rule.
# CHANGED (2026-10-27, check audit): such a code gives review with the count
# of the people, and [a] stays open. It gave fail, also for one person, which
# refused [a]. Owner, 2026-10-17: "checks flag, never block".
BLANK_PART =('A code needs a blank answer, and a blank answer gives no code '
              '(the owner\'s rule).')


class _BlankAsUnknown:
    """The conditions of a run with each blank answer read as unknown.

    A route that is still true does not need the blank answer: for example
    the other branch of an "any" is true. A route that becomes unknown
    needs it. A skipped question (a verified skip) and an approved GLD
    column read as before."""

    condition = checker_layer.Run.condition

    def __init__(self, run):
        self.run = run

    def input_value(self, reference, row):
        value = self.run.input_value(reference, row)
        if value is checker_layer.UNKNOWN or value is checker_layer.NOT_APPLICABLE:
            return value
        if isinstance(reference, Mapping) and 'gld_variable' in reference:
            return value
        return checker_layer.UNKNOWN if missing(value) else value


def _blank_parts(run):
    """Count the people with a code whose route needs a blank answer.

    Added (2026-10-04, build D2a). Only a route result has routes. The
    rows outside the scope and the rows that the fixed lines cleared do not
    count."""
    construction = run.proposal.get('construction') or {}
    if construction.get('strategy') != 'multi_question_construction':
        return
    routes = construction.get('routes') or []
    _diagnostics, outcomes = run.route_trace()
    strict = _BlankAsUnknown(run)
    bad = 0
    for row, outcome in enumerate(outcomes):
        if outcome is None or outcome[1] != 'assigned' or missing(run.values[row]):
            continue
        route = routes[outcome[0]] if outcome[0] < len(routes) else {}
        if strict.condition(route.get('when'), row) is not True:
            bad += 1
    run.count('blank_part', bad, BLANK_PART, review=True)


# CHANGED (2026-10-04, the rule check of potential_lf and nlfreason): the
# check labor_rule. The check of build D2a found: "No code check enforces
# the order of the nlfreason routes or the exclusive-or of potential_lf. If
# the model writes 'searched and available -> 1' or puts the search reason
# first, every check passes." The check reads the question roles of the
# route result (schema_catalog.RULE_ROLES) and counts the people whose code
# differs from the owner's rule. It is a review with counts, never a fail.
# Owner, 2026-10-02: "It should just show me the numbers rather than deny
# the coding proposal". The owner's rules, 2026-10-04: "Potential_lf shoud
# just be seeking but not available or those not seeking but available";
# 2026-09-30, for nlfreason: "start with why not available to work, if
# those people who are available to work are not looking for work, then we
# go and see what their reason was".
LABOR_RULE = 'labor_rule'
LABOR_RULE_MESSAGES = {
    'potential_lf': ('Code computed the owner\'s rule again from the search and '
                     'availability answers. The card counts the people with '
                     'lstatus 3 whose potential_lf differs.'),
    # CHANGED (2026-10-07, the later list, item i): the rule of
    # underemployment, recounted from the wish for more work.
    'underemployment': ('Code computed the owner\'s rule again from the answer '
                        'to the wish for more work. The card counts the people '
                        'with lstatus 1 whose underemployment differs.'),
    'nlfreason': ('Code checked the order of the owner\'s rule. The card counts '
                  'the people whose nlfreason comes from the wrong question.'),
}
LABOR_RULE_UNCHECKED = {
    'missing': ('Code cannot check the owner\'s rule: the routes name no '
                'question_roles. No value changes.'),
    'unbound': ('Code cannot check the owner\'s rule: question_roles names a '
                'question with no matched binding. No value changes.'),
}
# The kinds of an nlfreason that comes from the reason for no job search
# although the rule does not allow it, in the order of the rule. Each person
# counts once, in the first kind that applies.
ORDER_KINDS = ('availability_reason', 'not_available', 'no_availability_answer',
               'looked', 'no_search_answer')


def _role_question(role):
    """The question id of one role: an answer role holds it, and a reason
    role is it. None for a null role."""
    if isinstance(role, Mapping):
        role = role.get('question_id')
    return role if isinstance(role, str) and role else None


# The yes-or-no roles; every other role is the question id of a reason.
# CHANGED (2026-10-07, the later list, item i): wish, the role of
# underemployment.
ANSWER_ROLES = ('search', 'availability', 'wish')
# The roles that may name a list of questions.
# CHANGED (2026-10-07, the later list, item i, round 1): wish, because a
# survey can ask two or more wish questions (more hours, another job).
LIST_ROLES = ('wish',)


def _role_items(role):
    """The answer roles of one role: the list of a list role, else [role]."""
    return list(role) if isinstance(role, list) else [role]


def _role_form(name, role):
    """True when one role has its form: an answer role is null or holds a
    question id and the lists yes and no; a reason role is null or a
    question id. A list role is also a list of one or more answer roles."""
    if isinstance(role, list):
        return name in LIST_ROLES and bool(role) and all(
            isinstance(item, Mapping) and _role_form(name, item) for item in role)
    if role is None:
        return True
    if name not in ANSWER_ROLES:
        return _role_question(role) is not None
    return (isinstance(role, Mapping) and _role_question(role) is not None
            and isinstance(role.get('yes'), list) and isinstance(role.get('no'), list))


def _role_problem(run, roles):
    """(problem, questions): None when code can use the roles; "missing"
    when question_roles or one of its roles is absent or out of form;
    "unbound" with the named questions that have not exactly one matched
    binding."""
    names = schema_catalog.RULE_ROLES[run.variable]
    if not isinstance(roles, Mapping) or any(
            name not in roles or not _role_form(name, roles[name]) for name in names):
        return 'missing', []
    # CHANGED (2026-10-07, the later list, item i): underemployment needs its
    # role too, as potential_lf does.
    if run.variable in ('potential_lf', 'underemployment') and any(
            _role_question(item) is None
            for name in names for item in _role_items(roles[name])):
        return 'missing', []
    named = []
    for name in names:
        for item in _role_items(roles[name]):
            question = _role_question(item)
            if question is not None and question not in named:
                named.append(question)
    unbound = [question for question in named
               if len(run.question_parts(question)[0]) != 1]
    return ('unbound', unbound) if unbound else (None, [])


def _answer(run, role, row):
    """"yes", "no" or None for one yes-or-no role. A blank answer, a
    skipped question, an unknown answer and a code in neither list give
    None."""
    value = run.input_value({'question_id': role['question_id']}, row)
    if value is checker_layer.UNKNOWN or value is checker_layer.NOT_APPLICABLE \
            or isinstance(value, list) or missing(value):
        return None
    if _is(value, *(role.get('yes') or [])):
        return 'yes'
    return 'no' if _is(value, *(role.get('no') or [])) else None


def _answered(run, question, row):
    """True when the question has an answer: not blank, not skipped and
    not unknown. A stored code outside the code map reads as blank."""
    value = run.input_value({'question_id': question}, row)
    if value is checker_layer.UNKNOWN or value is checker_layer.NOT_APPLICABLE:
        return False
    return bool(value) if isinstance(value, list) else not missing(value)


def _plain(value):
    """A code for the metrics: None for a blank, an int for a whole number."""
    if missing(value):
        return None
    if numeric(value) and value == int(value):
        return int(value)
    return checker_layer._python_scalar(value)


def _potential_lf_rule(run, lstatus, roles):
    """The people with lstatus 3 and the pairs (proposed, rule, rows) where
    the proposed potential_lf differs from the owner's rule, or None when
    the template lines cannot be replayed.

    The rule: 1 when the person looked for work but could not start, or
    could start but did not look; 0 when both answers are known and neither
    case is true; blank when an answer is blank. The template lines of the
    variable then clear the same people as in the executor.

    CHANGED (2026-10-07, the later list, item i): the rule of
    underemployment too, for the people with lstatus 1: 1 when the person
    wants more work, 0 when the person does not, blank when the answer is
    blank. The wish alone decides. Owner, 2026-10-04: "Underemployment
    should basically be a question among the employed, who still want to
    work more work".

    CHANGED (2026-10-07, the later list, item i, round 1): wish can name
    two or more questions. The rule gives 1 when one answer is yes, 0 when
    every answer is no, and blank in every other case."""
    try:
        from . import template_adapter
    except ImportError:
        import template_adapter
    expected = [None] * run.n
    if run.variable == 'underemployment':
        asked = [equal(status, 1) for status in lstatus]
        wishes = _role_items(roles['wish'])
        for row in range(run.n):
            if not asked[row]:
                continue
            answers = [_answer(run, wish, row) for wish in wishes]
            if 'yes' in answers:
                expected[row] = 1
            elif all(answer == 'no' for answer in answers):
                expected[row] = 0
    else:
        search, availability = roles['search'], roles['availability']
        asked = [equal(status, 3) for status in lstatus]
        for row in range(run.n):
            if not asked[row]:
                continue
            looked = _answer(run, search, row)
            available = _answer(run, availability, row)
            if looked is not None and available is not None:
                expected[row] = 1 if (looked == 'yes') != (available == 'yes') else 0
    try:
        expected, _cleared, _pending = checker_layer.apply_fixed_rules(
            run.variable, expected, template_adapter.fixed_rules(run.variable),
            checker_layer.fixed_rule_columns(run))
    except ValueError:
        return None
    pairs = Counter()
    for row in range(run.n):
        if asked[row] and not equal(run.values[row], expected[row]):
            pairs[(_plain(run.values[row]), expected[row])] += 1

    def order(item):
        return [(value is None, str(value)) for value in item[0]]
    return sum(asked), [{'proposed': proposed, 'rule': rule, 'rows': rows}
                        for (proposed, rule), rows in sorted(pairs.items(), key=order)]


class _WithoutQuestion:
    """The conditions of a run with the answer to one question read as
    unknown: its question id and the columns of its matched binding. A
    route that stays true does not need the question; a route that does not
    stay true needs it."""

    condition = checker_layer.Run.condition

    def __init__(self, run, question):
        self.run = run
        self.question = question
        bindings = run.question_parts(question)[0]
        self.columns = {source for binding in bindings
                        for source in binding.get('source_ids') or []
                        if isinstance(source, str)}

    def input_value(self, reference, row):
        if isinstance(reference, Mapping) and (
                reference.get('question_id') == self.question
                or reference.get('source_id') in self.columns):
            return checker_layer.UNKNOWN
        return self.run.input_value(reference, row)


def _order_kind(run, row, roles):
    """The kind of a wrong nlfreason from the search reason (ORDER_KINDS),
    or None when the rule allows the search reason for this person."""
    reason = roles['availability_reason']
    if reason is not None and _answered(run, reason, row):
        return 'availability_reason'
    if roles['availability'] is not None:
        answer = _answer(run, roles['availability'], row)
        if answer != 'yes':
            return 'not_available' if answer == 'no' else 'no_availability_answer'
    if roles['search'] is not None:
        answer = _answer(run, roles['search'], row)
        if answer != 'no':
            return 'looked' if answer == 'yes' else 'no_search_answer'
    return None


def _nlfreason_order(run, lstatus, roles):
    """The people with lstatus 3 whose nlfreason comes from the reason for
    no job search although the rule does not allow it, by kind, and the
    roles that code cannot check.

    The rule: the reason for no availability comes first; the reason for no
    job search applies only to people who could start work and did not
    look. A code comes from the search reason when its route needs the
    answer to that question. With no search reason (null), no code can come
    from it. With no availability or no search question (null), that part
    stays unchecked."""
    kinds = dict.fromkeys(ORDER_KINDS, 0)
    reason = roles['search_reason']
    if reason is None:
        return kinds, []
    unchecked = [name for name in ('availability', 'search') if roles[name] is None]
    construction = run.proposal.get('construction') or {}
    routes = construction.get('routes') or []
    _diagnostics, outcomes = run.route_trace()
    without = _WithoutQuestion(run, reason)
    for row, outcome in enumerate(outcomes):
        if outcome is None or outcome[1] != 'assigned' or missing(run.values[row]) \
                or not equal(lstatus[row], 3):
            continue
        route = routes[outcome[0]] if outcome[0] < len(routes) else {}
        if without.condition(route.get('when'), row) is True:
            continue
        kind = _order_kind(run, row, roles)
        if kind is not None:
            kinds[kind] += 1
    return kinds, unchecked


def _labor_rule(run, lstatus):
    """The review finding labor_rule of a route result of potential_lf or
    nlfreason. A copy or a recode has no routes and gets no finding.

    Added (2026-10-04, the rule check of potential_lf and nlfreason)."""
    construction = run.proposal.get('construction') or {}
    if construction.get('strategy') != 'multi_question_construction':
        return
    roles = construction.get('question_roles')
    problem, questions = _role_problem(run, roles)
    if problem is not None:
        run.add(LABOR_RULE, 'review', LABOR_RULE_UNCHECKED[problem], affected_rows=0,
                roles=problem, unbound=questions)
        return
    # CHANGED (2026-10-07, the later list, item i): underemployment as
    # potential_lf, with its own rule and message.
    if run.variable in ('potential_lf', 'underemployment'):
        found = _potential_lf_rule(run, lstatus, roles)
        if found is None:
            return
        people, differences = found
        bad = sum(item['rows'] for item in differences)
        run.add(LABOR_RULE, 'review' if bad else 'pass',
                LABOR_RULE_MESSAGES[run.variable], affected_rows=bad,
                roles='named', people=people, differences=differences)
        return
    kinds, unchecked = _nlfreason_order(run, lstatus, roles)
    bad = sum(kinds.values())
    run.add(LABOR_RULE, 'review' if bad or unchecked else 'pass',
            LABOR_RULE_MESSAGES['nlfreason'], affected_rows=bad, roles='named',
            wrong_question=kinds, unchecked=unchecked)


def _marital(run):
    """CHANGED (2026-10-27, check audit): the check marital_age is gone. It
    needed the context key marital_review_age, which no caller supplies, so
    it gave one fixed review line (or a blocked line with no age column) on
    every marital card. The common checks still run. The group keeps its
    handler (check_registry)."""


def _education(run):
    if run.variable == 'ed_mod_age':
        # CHANGED (2026-10-02, domain flag): a negative module age is a
        # review line with its count, never a fail, as for age. Owner,
        # 2026-10-02: "It should just show me the numbers rather than deny
        # the coding proposal." type_domain still fails a value that is not
        # a number.
        _range(run, 'education_module_age', 0, review=True)
    # CHANGED (2026-10-27, check audit): education_age and
    # education_completion are gone. education_age needed the context key
    # attainment_minimum_ages, which no caller supplies, so it gave one fixed
    # review line on every education card. education_completion gave one
    # fixed sentence with no count on every educat7 and educat_orig card.
    # Neither line compared a value. Owner, 2026-10-26: "Stop being so anal."


def _labor(run):
    if run.variable == 'minlaborage':
        # CHANGED (2026-10-02, domain flag): a negative labor age is a review
        # line with its count, never a fail, as for age. Owner, 2026-10-02:
        # "It should just show me the numbers rather than deny the coding
        # proposal." type_domain still fails a value that is not a number.
        _range(run, 'minimum_labor_age', 0, review=True)
        run.add('minimum_labor_age_evidence', 'review', 'Confirm the labor-module lower age from routing or documentation.')
        return
    if run.variable in ('potential_lf', 'nlfreason'):
        cols = run.columns('lstatus', check='labor_status_universe')
        if cols:
            bad = _group_count(run, 'labor_status_universe', cols[0])
            run.count('labor_status_universe', bad,
                      'Potential labor force values and nonparticipation reasons require outside-LF status.',
                      review=True)
            # CHANGED (2026-10-04, the rule check of potential_lf and
            # nlfreason): the owner's rule, recounted by code (labor_rule).
            _labor_rule(run, cols[0])
        # CHANGED (2026-10-04, build D2a): a potential_lf code needs both
        # parts. nlfreason reads a blank availability reason on purpose (the
        # search reason comes next), so it has no such check.
        if run.variable == 'potential_lf':
            _blank_parts(run)
        return
    declared_dependencies = set(run.proposal.get('dependencies', []))
    # CHANGED (2026-09-30, B1 run loop): the check also runs with the
    # trusted approved columns of the run (the context key approved_columns),
    # because under decision D1 the lstatus proposal declares neither age nor
    # minlaborage. A raw assembled column with the same name never counts.
    trusted = run.context.get('approved_columns')
    trusted = set(trusted) if isinstance(trusted, (list, tuple)) else set()
    missing_age_inputs = [
        name for name in ('age', 'minlaborage')
        if name not in run.after or not (
            name in trusted
            or (name in declared_dependencies
                and name in run.approved_dependencies))
    ]
    age_columns = None
    # CHANGED (2026-09-29, check cleanup): no pending line when the approved
    # age columns are missing. The UNIVERSE line of the card says it. The
    # check runs when age and minlaborage are approved.
    if not missing_age_inputs:
        cols = [run.after['age'], run.after['minlaborage']]
        age_columns = cols
        # CHANGED (2026-09-30, B1 run loop): decision D1, "lstatus is
        # missing when age is below minlaborage or blank". A value with a
        # blank age or a blank minlaborage also counts.
        # CHANGED (2026-10-27, check audit): labor_age_universe,
        # employment_priority and unknown_labor_routes give review with their
        # counts, and [a] stays open. They gave fail, which refused [a], also
        # on a coding that the person directed. Owner, 2026-10-26: "Override
        # that! I'm already telling you what to do."
        # CHANGED (2026-11-20, faster checks): the flags come from the
        # distinct values and the distinct age pairs. The count does not
        # change.
        outside = checker_layer.pair_flags(
            cols[0], cols[1], lambda a, m: missing(a) or missing(m)
            or (numeric(a) and numeric(m) and a < m))
        run.count('labor_age_universe', sum(
            not b and o for b, o in zip(checker_layer.missing_flags(run.values), outside)),
            'Labor status must respect the measured labor-module age universe.',
            review=True)
    routes = (run.proposal.get('construction') or {}).get('routes', [])
    if routes:
        employment = [r for r in routes if r['assign'].get('value') == 1]
        unemployment = [r for r in routes if r['assign'].get('value') == 2]
        priority = unresolved = 0
        for i, output in enumerate(run.values):
            emp = [run.condition(r['when'], i) for r in employment]
            une = [run.condition(r['when'], i) for r in unemployment]
            if True in emp and _is(output, 2, 3): priority += 1
            if _is(output, 2, 3) and None in emp: unresolved += 1
            if equal(output, 3) and (True in une or None in une): unresolved += 1
        run.count('employment_priority', priority, 'Confirmed employment takes precedence over unemployment and outside-LF.',
                  review=True)
        run.count('unknown_labor_routes', unresolved, 'Unknown qualifying paths cannot justify a negative classification.',
                  review=True)
        if not employment or not unemployment:
            run.add('labor_route_coverage', 'review', 'The supplied routes do not independently cover both employment and unemployment.')
    else:
        run.add('labor_route_coverage', 'review', 'Provided status needs documented definition, period and code alignment; no independent component reconstruction was supplied.')
    _lstatus_thresholds(run, age_columns)


def _arrangement(run):
    _employed(run)
    if run.variable.endswith('_2'):
        # CHANGED (2026-11-12, section 10): a review line, never a stop. It
        # was "blocked" with no mask and "fail" for a row outside the mask,
        # and no caller gives a mask, so no second-job card could get [a].
        # A check gives a flag and the person decides. Owner, 2026-10-26:
        # "Stop being so anal."
        job = run.context.get('second_job_mask')
        if job is None or len(job) != run.n:
            run.add('second_job_universe', 'review', 'Check that only a person with a second job has a value.')
        else:
            run.count('second_job_universe', sum(not missing(v) and eligible is not True for v, eligible in zip(run.values, job)), 'Second-job characteristics require confirmed second-job membership.', review=True)


def _binary(run):
    _employed(run)
    # CHANGED (2026-10-04, build D2a): an underemployment code needs the
    # answer of the employed person (the owner's rule).
    # CHANGED (2026-10-07, the later list, item i): and the owner's rule,
    # recounted by code (labor_rule), with the approved lstatus. With no
    # lstatus, employed_universe is blocked already, so no second line.
    if run.variable == 'underemployment':
        _blank_parts(run)
        if 'lstatus' in run.after:
            _labor_rule(run, run.after['lstatus'])
    if run.variable == 'contract':
        run.add('contract_scope', 'review', 'Check the documented employee/contract question universe; employment alone does not establish eligibility.')


# CHANGED (2026-09-30, B1 run loop): decision D6, "A pair is checked on its
# second card." On the first card of a pair the second variable has no
# result yet, so the card gets one review line in place of the blocked pair
# check. The second card gets the approved first column from the run.
PAIR_LATER = 'Checked with its pair on the next card.'


def _first_of_pair(run, check):
    """Add the review line of D6 and return True on the first card of a pair
    whose second variable has no column yet."""
    later = {first: second for second, first in schema_catalog.PAIRS.items()}
    second = later.get(run.variable)
    if second is None or second in run.after:
        return False
    run.add(check, 'review', PAIR_LATER, pair=second)
    return True


# CHANGED (2026-10-01, B2 new constructions, stage 3): the most pairs that
# the pair metric lists (decision B2-D25, the E2 limit of the B2 spec). More
# distinct pairs are exact values, not the survey's brackets.
PAIR_LIMIT = 12


def _plain_number(value):
    number = float(value)
    return int(number) if number.is_integer() else number


def _pair_metric(cols):
    """The survey's own lower and upper pairs with their rows, sorted by the
    lower bound, or only their count above PAIR_LIMIT. A row with both
    bounds blank is no pair. A blank bound stays blank (an open bracket)."""
    counts = Counter()
    for low, high in zip(*cols):
        if missing(low) and missing(high):
            continue
        pair = tuple(None if missing(value) or not numeric(value) else _plain_number(value)
                     for value in (low, high))
        counts[pair] += 1
    if len(counts) > PAIR_LIMIT:
        return {'pair_count': len(counts)}

    def order(pair):
        return tuple((value is None, value if value is not None else 0) for value in pair)

    return {'pair_count': len(counts),
            'pairs': [{'lower': low, 'upper': high, 'rows': counts[(low, high)]}
                      for low, high in sorted(counts, key=order)]}


def _interval(run):
    prefix = 'firmsize' if run.variable.startswith('firmsize') else 'unempldur'
    cols = None if _first_of_pair(run, 'paired_interval') else \
        run.columns(prefix + '_l', prefix + '_u', check='paired_interval')
    if cols:
        bad = sum(numeric(lo) and numeric(hi) and lo > hi for lo, hi in zip(*cols))
        # CHANGED (2026-10-01, B2 new constructions, stage 3): the pair table
        # of the second card (spec S6: "the survey's own pairs with their
        # counts, in one table, with no predefined bands").
        run.count('paired_interval', bad, 'Lower bounds cannot exceed upper bounds.',
                  pairs=_pair_metric(cols))
        partial = sum(missing(lo) != missing(hi) for lo, hi in zip(*cols))
        run.count('open_interval', partial, 'One-sided intervals require a documented open-ended category.', review=True)
    # CHANGED (2026-10-02, lighter checks): a review (PLAUSIBILITY_CHECKS).
    _range(run, 'interval_nonnegative', 0, review=True)
    if prefix == 'firmsize': _employed(run)
    else:
        status = run.columns('lstatus', check='unemployment_duration_universe')
        if status:
            run.count('unemployment_duration_universe',
                      _group_count(run, 'unemployment_duration_universe', status[0]),
                      'Unemployment duration applies only to the unemployed.',
                      review=True)


def _hours(run):
    if run.variable.startswith('t_hours_'):
        # CHANGED (2026-10-02, lighter checks): a review (PLAUSIBILITY_CHECKS).
        _range(run, 'annual_hours_nonnegative', 0, review=True)
        # CHANGED (2026-10-27, check audit): annual_hours_reference_bound is
        # gone. It needed the context key hours_reference_days, which no
        # caller supplies, so it gave one fixed review line.
        if run.variable == 't_hours_others':
            run.add('other_jobs_definition', 'review', 'Verify jobs beyond the primary and secondary job; second-job hours alone do not establish this variable.')
        run.add('annual_hours_universe', 'review', 'Annual job coverage may differ from current employment; verify the documented universe and avoid double counting jobs.')
        return
    if run.variable.endswith('_2'):
        _arrangement(run)
    else:
        _employed(run)
    # CHANGED (2026-10-01, B2 new constructions, stage 3): spec S6, "whours
    # flags 112 to 167 as implausible and 168 or more as impossible"
    # (decision B2-D18). 168 failed no check before: the old bound was
    # inclusive. The owner's band: "168+ impossible (24 x 7)".
    # CHANGED (2026-10-02, lighter checks): a review (PLAUSIBILITY_CHECKS).
    run.count('weekly_hours', checker_layer.count_values(
                  run.values, lambda v: not missing(v) and (not numeric(v) or v < 0 or v >= 168)),
              'Weekly hours below 0 or at 168 (24 x 7) or more need review.', review=True)
    run.count('weekly_hours_implausible',
              checker_layer.count_values(run.values, lambda v: numeric(v) and 112 <= v < 168),
              'Weekly hours from 112 to below 168 (16 x 7) need review.', review=True)
    if 'whours' in run.after and 'whours_2' in run.after:
        bad = sum(numeric(a) and numeric(b) and a + b > 168 for a, b in zip(run.after['whours'], run.after['whours_2']))
        run.count('combined_weekly_hours', bad, 'Combined reported job hours exceed hours available in a week.', review=True)


def _wage(run):
    _employed(run)
    # CHANGED (2026-11-12, section 10): the wage pair of the job of the
    # variable: wage_no_compen_2 and unitwage_2 for the second job.
    amount = schema_catalog.second_job_name(run.variable, 'wage_no_compen')
    cols = None if _first_of_pair(run, 'wage_unit_pair') else \
        run.columns(amount, schema_catalog.second_job_name(run.variable, 'unitwage'),
                    check='wage_unit_pair')
    if cols:
        # CHANGED (2026-10-01, B2 new constructions, stage 3): the statistics
        # of wage_no_compen for each pay period, for the unitwage card
        # (CARD-RULES.md section 4: "the summary statistics, per pay period
        # in unitwage").
        run.count('wage_unit_pair', sum(not missing(amount) and missing(unit) for amount, unit in zip(*cols)), 'A reported wage amount needs its reference-period unit.',
                  wage_by_unit=_wage_by_unit(cols))
        run.count('unit_without_amount', sum(missing(amount) and not missing(unit) for amount, unit in zip(*cols)), 'A unit without an amount requires review.', review=True)
    if run.variable == amount:
        # CHANGED (2026-10-02, lighter checks): a review (PLAUSIBILITY_CHECKS).
        _range(run, 'wage_nonnegative', 0, review=True)
        # CHANGED (2026-10-27, check audit): exact_wage_preservation is gone.
        # It needed the context key valid_exact_wages, which no caller
        # supplies, so it never ran.
        construction = run.proposal.get('construction') or {}
        # CHANGED (2026-10-01, B4b item 17): band_midpoint has no donor, so
        # the review of the donors runs only for an imputation with no
        # operation. Owner, 2026-10-01: "Ok if no exact amount then lets
        # impute the wage_no_compen using the midpoint, for the top band,
        # just use the minimum".
        if construction.get('strategy') == 'imputation' and construction.get('operation') is None:
            run.add('wage_imputation', 'review', 'Review donor eligibility, support, fallback and bracket constraints using measured donor diagnostics.')
    run.add('wage_period', 'review', 'Verify that unitwage describes the amount reference period, not payment frequency, and verify currency/scale.')


def _wage_by_unit(cols):
    """Count, mean, median, min, max and the sample SD of the wage amounts
    of each pay-period code. Min and max are the owner's exception to the
    data rule ("min and max"). The codes are the unitwage codes."""
    amounts = defaultdict(list)
    for amount, unit in zip(*cols):
        if numeric(amount) and numeric(unit):
            amounts[_plain_number(unit)].append(float(amount))
    return [{'code': code, 'rows': len(amounts[code]), **number_stats(amounts[code])}
            for code in sorted(amounts)]


# CHANGED (2026-10-01, B2 new constructions, stage 3): the most codes that
# the metric unmatched lists. The card shows at most 12 of them.
UNMATCHED_LIMIT = 20


def _classification(run):
    if run.variable.endswith('_2'):
        _arrangement(run)
    else:
        _employed(run)
    var = run.variable
    domain = run.proposal.get('domain') or {}
    if var.startswith('industry_orig'):
        construction = run.proposal.get('construction') or {}
        source = construction.get('source_id')
        if source in run.before:
            bad = 0

            def zero(value):
                return (numeric(value) and value == 0 or isinstance(value, str)
                        and value.strip().isdigit() and int(value) == 0)

            documented = domain.get('zero_handling', {}).get('treatment') == 'documented_missing_code'
            for i, (raw, output) in enumerate(zip(run.before[source], run.values)):
                if (run.condition(run.scope, i) is False or
                        ('lstatus' in run.after and not equal(run.after['lstatus'][i], 1))):
                    continue
                if not zero(raw):
                    continue
                # CHANGED (2026-10-27, check audit): a zero that becomes
                # another code counts too, for example 0 to 9999. The
                # refusal "Observed zero must be mapped to a preserved zero
                # code" of the proposal check stopped such a mapping, and the
                # audit removed it. The owner's rule of 2026-09-27: "Zero is
                # preserved unless cited source documentation identifies it
                # as missing".
                if (missing(output) and not documented) or (not missing(output) and not zero(output)):
                    bad += 1
            # CHANGED (2026-10-27, check audit): a review with the count. It
            # was a fail, which refused [a]. The count shows the lost or
            # changed zero codes. Owner, 2026-10-17: "checks flag, never
            # block".
            run.count('original_industry_zero', bad, 'Observed zero remains an original code unless documented as missing.',
                      review=True)
    if var.startswith(('industrycat_isic', 'occup_isco')):
        reference = run.context.get('classification_reference')
        if reference is None:
            run.add('classification_reference', 'blocked', 'Validated codes for the documented classification revision are required.')
        else:
            if reference.get('revision') != domain.get('target_revision'):
                run.add('classification_reference', 'fail', 'Reference-code revision differs from the proposal.')
            else:
                valid = set(reference.get('codes', []))
                bad = sum(not missing(v) and v not in valid for v in run.values)
                run.count('classification_reference', bad, 'Every nonmissing code checked against the supplied revision reference.')
                values = [v for v in run.values if not missing(v)]
                distinct = set(values)
                # CHANGED (2026-10-01, B2 new constructions, stage 3): the codes
                # that are not in the list, with counts, for the short
                # classification card (spec S7: "only the codes that match no
                # list").
                outside = Counter(v for v in values if v not in valid)
                ordered = sorted(outside, key=lambda code: (-outside[code], str(code)))
                run.add('classification_matches', 'pass', 'Measured whole-code distinct and record match counts.',
                        distinct_codes=len(distinct), matched_distinct=sum(v in valid for v in distinct),
                        records=len(values), matched_records=sum(v in valid for v in values),
                        unmatched_codes=len(outside),
                        unmatched=[{'code': code, 'rows': outside[code]}
                                   for code in ordered[:UNMATCHED_LIMIT]])
                for digit in domain.get('inspection_request', {}).get('digit_levels', []):
                    strings = [v for v in values if isinstance(v, str) and v.isdigit()]
                    refs = {str(v)[:digit] for v in valid if str(v).isdigit()}
                    run.add('classification_digit_matches', 'pass', 'Measured numeric prefix membership; membership alone does not determine the revision.',
                            digits=digit, records=len(strings), matched_records=sum(v[:digit] in refs for v in strings),
                            distinct_codes=len(set(strings)), matched_distinct=sum(v[:digit] in refs for v in set(strings)))
        selected = domain.get('source_selection', {})
        listed = {c['source_id'] for c in selected.get('candidates', [])}
        candidates = run.context.get('classification_candidate_columns')
        # CHANGED (2026-10-27, check audit): a column of the find that the
        # candidates leave out gives review with the names of the columns.
        # It gave fail, which refused [a]. With no saved find the card gets
        # no line. It was blocked. Owner, 2026-10-17: "checks flag, never
        # block".
        if candidates is not None:
            absent = sorted(set(candidates) - listed)
            run.add('classification_inventory', 'review' if absent else 'pass',
                    'Candidate coverage compared with independent inventory.',
                    missing_candidates=absent)
        construction = run.proposal.get('construction') or {}
        if construction.get('operation') == 'crosswalk':
            # CHANGED (2026-10-04, build D2b): the crosswalk step. The
            # operation maps each code through a bundled table whose bytes
            # code checks (classifications.crosswalk_links), and the Stata
            # block lists the same links (the parity test). Owner,
            # 2026-10-04: "1 2 6 7 ... I think pretty much they are all
            # important".
            run.add('classification_crosswalk', 'pass',
                    'The codes go through a bundled correspondence table; the '
                    'executor and the Stata block use the same table.',
                    table=construction.get('table'),
                    split_rule=construction.get('split_rule'))
        elif domain.get('crosswalk', {}).get('availability') == 'available':
            if 'expected_values' not in run.context:
                run.add('classification_crosswalk', 'blocked', 'A documented crosswalk requires independently mapped expected results.')
    else:
        run.add('classification_semantics', 'review', 'Original and broad classifications require source-label and documented crosswalk review.')


# CHANGED (2026-10-01, B2 new constructions): the most period sums that the
# weight card lists. More periods give the period count only. The limit is the
# E2 limit of the B2 spec ("A number with 12 values or fewer ... shows one
# count for each value").
WEIGHT_PERIOD_LIMIT = 12


def _period_sums(run, values_by_row):
    """The sum of the weights of each period, or None.

    The period is the one key of the context ``period_keys`` (the period
    part of the B2 key plan, decision B2-D32), when it has two or more
    values in the data. The period codes are codes, not answers. Each sum
    is an aggregate of many rows."""
    period = run.context.get('period_keys') or []
    if len(period) != 1 or period[0] not in run.after:
        return None
    column = run.after[period[0]]
    sums = defaultdict(float)
    for code, value in zip(column, values_by_row):
        if missing(code) or not numeric(value):
            continue
        sums[code] += value
    if len(sums) < 2:
        return None
    ordered = sorted(sums, key=lambda code: (str(type(code)), code))
    if len(ordered) > WEIGHT_PERIOD_LIMIT:
        return {'period': period[0], 'period_count': len(ordered)}
    return {'period': period[0], 'period_count': len(ordered),
            'sums': [{'code': code.item() if hasattr(code, 'item') else code,
                      'sum': sums[code]} for code in ordered]}


def _weight(run):
    # CHANGED (2026-10-01, B2 new constructions): spec S5, "below 0 flagged
    # as impossible" and "A blank weight is not an error by itself". A zero
    # weight is a review line: the weight contract says "Review nonpositive
    # weights". The card shows the period sums (decision B2-D16).
    # CHANGED (2026-10-02, lighter checks): a review (PLAUSIBILITY_CHECKS).
    run.count('weight_positive', checker_layer.count_values(run.values, lambda v: not missing(v) and (not numeric(v) or v < 0)), 'Survey weights below 0 need review.', review=True)
    run.count('weight_zero', checker_layer.count_values(run.values, lambda v: numeric(v) and v == 0), 'Review the zero weights: the weight contract asks to review nonpositive weights.', review=True)
    values = [v for v in run.values if numeric(v)]
    periods = _period_sums(run, run.values)
    run.add('weight_summary', 'pass', 'Local weight aggregates.', nonmissing=len(values), sum=sum(values),
            **({'periods': periods} if periods is not None else {}))
    # CHANGED (2026-10-01, B4b item 16): the check weight_rule replaces the
    # check weight_population_total and its context keys.
    _weight_rule(run)


# CHANGED (2026-10-01, B4b item 16): the copies that keep a source weight as
# it is: a retained column, or a copy with no change of the numbers.
_WEIGHT_COPIES = ('identity', 'lossless_numeric')
_WEIGHT_RULE_FACTS = ('population', 'periods', 'period', 'close', 'ratio_whole',
                      'ratio_periods')


def _weight_copy(construction, source):
    """True when the construction keeps the source weight as it is."""
    if construction.get('source_id') != source or construction.get('operation') is not None:
        return False
    if construction.get('strategy') == 'verified_gld_variable_retained':
        return True
    return (construction.get('strategy') == 'direct_copy' and
            construction.get('conversion', 'identity') in _WEIGHT_COPIES)


def _weight_rule(run):
    """The check weight_rule: the proposal follows the verdict of the weight
    rule (code_built.weight_rule, in the context key ``weight_rule``).

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "compare the sums
    with the population of the weight's universe; within 10% is close; an
    annual source weight gives weight = source and no weight_q; a period
    weight gives weight_q = source and weight = source / k; any other result
    shows the ratios, and the agent reasons." The metrics hold names, sums
    and ratios only.

    CHANGED (2026-10-27, check audit): a construction that differs from the
    verdict gives review with the metric ``differs`` True, and [a] stays
    open. The message names the construction of the rule. It gave fail,
    which refused [a], also on a copy that the person directed. Owner,
    2026-10-26: "Override that! I'm already telling you what to do." The
    export replay still protects the approved values."""
    facts = run.context.get('weight_rule')
    construction = run.proposal.get('construction') or {}
    if construction.get('operation') == 'arithmetic':
        # The source sums describe its delivered units. They cannot establish
        # whether a documented scale adjustment or output time basis is right.
        facts = facts if isinstance(facts, Mapping) else {}
        metrics = {'operation': 'arithmetic', 'verdict': facts.get('verdict'),
                   'source': facts.get('source'),
                   **{name: facts.get(name) for name in _WEIGHT_RULE_FACTS}}
        message = ('Review the documented formula and scale factor, population '
                   'universe and output time basis. Population ratios do not '
                   'validate the adjustment.')
        if run.variable == 'weight_q':
            message += (' Keep the weight for each survey period; do not turn '
                        'it into an annual weight.')
        run.add('weight_rule', 'review', message, **metrics)
        return
    if not isinstance(facts, Mapping):
        run.add('weight_rule', 'review', 'No population in benchmarks.json, or no source weight column: the weight rule cannot run.', verdict=None)
        return
    verdict = facts.get('verdict')
    source = facts.get('source')
    metrics = {'verdict': verdict, 'source': source,
               **{name: facts.get(name) for name in _WEIGHT_RULE_FACTS}}
    if verdict not in ('annual', 'period', 'other'):
        run.add('weight_rule', 'review', 'No population in benchmarks.json, or no source weight column: the weight rule cannot run.', **metrics)
        return
    if verdict == 'other':
        run.add('weight_rule', 'review', 'No sum is within 10% of a population. The agent reasons; the card shows the ratios.', **metrics)
        return
    period, k = facts.get('period'), facts.get('periods')

    def differs(message):
        run.add('weight_rule', 'review', message, differs=True, **metrics)

    if verdict == 'annual':
        if run.variable == 'weight' and _weight_copy(construction, source):
            run.add('weight_rule', 'pass', 'The construction follows the weight rule.', **metrics)
        elif run.variable == 'weight':
            differs(f'{source} is an annual weight: weight is a copy of {source}.')
        else:
            differs(f'{source} is an annual weight, so weight_q stays missing.')
        return
    if run.variable == 'weight':
        if (construction.get('operation') == 'divide_by_periods' and
                construction.get('source_id') == source and
                construction.get('period_id') == period):
            run.add('weight_rule', 'pass', 'The construction follows the weight rule.', **metrics)
        else:
            differs(f'{source} is a weight for each {period} period: weight is {source} / {k} (divide_by_periods).')
    elif _weight_copy(construction, source):
        run.add('weight_rule', 'pass', 'The construction follows the weight rule.', **metrics)
    else:
        differs(f'{source} is a weight for each {period} period: weight_q is a copy of {source}.')


def _hhid_household(run, keys):
    """Count the rows of a household (the hhid parts) with two hhid values,
    and the rows of two households that share one hhid. Rows with a blank
    part or a blank hhid are left to identifier_blank.

    CHANGED (2026-10-27, check audit): a count above 0 gives review, and
    [a] stays open. It gave fail, which refused [a]. A repeated or blank id
    does not make the do-file fail in Stata, and the count shows it. Owner,
    2026-10-17: "checks flag, never block"."""
    cols = run.columns(*keys, check='hhid_household')
    if not cols:
        return
    by_household = defaultdict(set)
    by_hhid = defaultdict(set)
    rows = []
    for index, value in enumerate(run.values):
        parts = tuple(column[index] for column in cols)
        if missing(value) or any(missing(part) for part in parts):
            continue
        by_household[parts].add(value)
        by_hhid[value].add(parts)
        rows.append((parts, value))
    bad = sum(len(by_household[parts]) > 1 or len(by_hhid[value]) > 1
              for parts, value in rows)
    run.count('hhid_household', bad,
              'The members of one household share one hhid, and two households never share one.',
              review=True, households=len(by_household), key_columns=list(keys))


def _ids(run):
    run.count('identifier_missing', checker_layer.count_values(run.values, missing), 'Identifiers and panel fields must have documented missingness.', review=True)
    # CHANGED (2026-10-01, B2 new constructions): spec S2, the checks of
    # hhid and pid that code builds from the confirmed key: "pid is unique;
    # hhid is never blank; the members of one household share one hhid".
    # They run when the trusted context has the B2 key plan (household_keys
    # for hhid and pid, unique_pid for pid). The hhid contract: "An
    # available hhid must be nonblank for every record".
    # CHANGED (2026-10-27, check audit): identifier_blank, pid_unique and
    # person_key give review with their counts, and [a] stays open. They
    # gave fail, which refused [a]. Owner, 2026-10-17: "checks flag, never
    # block". The blocked line of person_key with no keys does not change.
    household = run.context.get('household_keys')
    if run.variable in ('hhid', 'pid') and household:
        run.count('identifier_blank', checker_layer.count_values(run.values, missing),
                  'Every record must have a nonblank identifier.', review=True)
        if run.variable == 'hhid':
            _hhid_household(run, list(household))
    if run.variable == 'pid' and run.context.get('unique_pid') is True:
        # CHANGED (2026-11-04, rotation panel): in a rotation panel pid and
        # the time parts identify one row (the context key record_key), so
        # the check counts them together. A blank time value counts as one
        # value, as prep counts it. Owner, 2026-11-03: "if rotation panel,
        # we need to code hhid and pid without the time component."
        time = [name for name in run.context.get('record_key') or [] if name != 'pid']
        time_cols = [run.after.get(name, run.before.get(name)) for name in time]
        if time and all(column is not None and len(column) == run.n for column in time_cols):
            # CHANGED (2026-11-04, check round 1 of the build): each time
            # value is padded to the widest text of its column, as the rule
            # counts the record key. So the text quarters "1" and "01" are
            # one value here too, and the card line agrees with the flag of
            # the rule.
            time_cols = [_padded_time(name, column) for name, column in zip(time, time_cols)]
            present = [(v, *(None if missing(column[i]) else column[i] for column in time_cols))
                       for i, v in enumerate(run.values) if not missing(v)]
            text = f"pid and {_names(time)} identify one person record."
        else:
            present = [v for v in run.values if not missing(v)]
            text = 'pid identifies one person record.'
        run.count('pid_unique', sum(n - 1 for n in Counter(present).values()),
                  text, review=True)
    if run.variable == 'wave':
        _wave_in_panel(run)
    keys = run.context.get('person_keys')
    if not keys:
        run.add('person_key', 'blocked', 'Supply documented person keys, including time for a panel.')
        return
    if run.proposal.get('scope', {}).get('row_unit') == 'person_period':
        period = run.context.get('period_keys', [])
        # CHANGED (2026-11-04, rotation panel): review, and [a] stays open.
        # It gave blocked. Owner, 2026-10-17: "checks flag, never block".
        if not period or not set(period) <= set(keys):
            run.add('panel_time_key', 'review', 'Person-period data have no documented time key in the person key.')
    cols = run.columns(*keys, check='person_key')
    if not cols: return
    rows = list(zip(*cols))
    # One blank flag for each row (checker_layer.missing_flags).
    blank = [any(row) for row in zip(*(checker_layer.missing_flags(c) for c in cols))]
    incomplete = sum(blank)
    complete = [row for row, row_blank in zip(rows, blank) if not row_blank]
    duplicates = sum(n - 1 for n in Counter(complete).values())
    run.count('person_key', incomplete + duplicates, 'Documented person/person-period key must be complete and unique.',
              review=True, duplicate_rows=duplicates, incomplete_rows=incomplete)
    # CHANGED (2026-10-27, check audit): with no confirmed key of prep, the
    # run gives the row key of the payload as the person keys
    # (section_run._key_context), and this review line says so. [a] stays
    # open. Before, the check had no key and gave blocked, which refused [a].
    # Owner, 2026-10-26: "Stop being so anal".
    if run.context.get('person_keys_basis') == 'payload_row_key':
        run.add('person_key_basis', 'review',
                'Prep gave no confirmed key, so the key check uses the row key of the payload.',
                key_columns=list(keys))


def _padded_time(name, column):
    """The values of one time part as the rule counts them: each value
    padded on the left with 0 to the widest text of the column
    (rotation_panel.padded_texts). A column that the text rule cannot read
    stays as it is (Added 2026-11-04, check round 1 of the build)."""
    try:
        try:
            from . import rotation_panel
        except ImportError:
            import rotation_panel
        width = rotation_panel.value_width(name, column, None, allow_empty=True)
        if isinstance(width, str):
            return list(column)
        return rotation_panel.padded_texts(name, column, max(width, 1))
    except (ImportError, ValueError):
        return list(column)


def _names(columns):
    columns = [str(name) for name in columns]
    return ' and '.join(columns) if len(columns) < 3 else \
        ', '.join(columns[:-1]) + ' and ' + columns[-1]


def _wave_in_panel(run):
    """The flag of the wave card in a rotation panel: pid and wave must
    identify one row (Added 2026-11-04, rotation panel).

    The output keeps no raw time column, so its row key is pid and wave.
    The check counts the rows whose person key without its time parts
    (person_keys less period_keys) and whose wave repeat. It reads the raw
    key parts, so it needs no approved pid. It flags and never blocks. The
    lead's decision 11: wave stays a model variable, with a flag when pid
    and wave together repeat."""
    time = [name for name in run.context.get('panel_time_parts') or []]
    if not time:
        return
    period = set(run.context.get('period_keys') or [])
    # CHANGED (2026-11-04, check round 2 of the build): a time part with the
    # prep role visit stays in the person key (panel_visit_parts). A visit
    # goes to visit_no, not to wave, so pid and wave can repeat across the
    # visits of one period.
    visits = set(run.context.get('panel_visit_parts') or [])
    unit = [name for name in run.context.get('person_keys') or []
            if name not in period or name in visits]
    columns = [run.after.get(name, run.before.get(name)) for name in unit]
    if not unit or any(column is None or len(column) != run.n for column in columns):
        return
    rows = [(tuple(column[i] for column in columns), run.values[i]) for i in range(run.n)
            if not missing(run.values[i]) and not any(missing(column[i]) for column in columns)]
    # CHANGED (2026-11-04, check round 1 of the build): with no row that has
    # a wave and a person key, the check has nothing to count, so it gives
    # no line. It said "pid and wave identify one row" before.
    if not rows:
        return
    repeated = sum(n - 1 for n in Counter(rows).values())
    if repeated:
        run.add('wave_panel_key', 'review',
                f"pid and wave repeat in {repeated:,} row{'s' if repeated != 1 else ''}. In a "
                f"rotation panel, wave must come from {_names(time)}, so that pid and wave "
                "identify one row.", affected_rows=repeated, time_columns=list(time))
    else:
        run.add('wave_panel_key', 'pass', 'pid and wave identify one row.')


def _geography_code_coverage(run):
    """Count the in-scope rows of a subnatid1 or urban recode whose stored
    code has no mapping row.

    CHANGED (2026-09-30, GEO section run): an unmapped Region code silently
    makes a missing subnatid1, which is a wrong number. The finding holds
    the row count and the column name only, never a value. A declared
    missing code is not counted.

    CHANGED (2026-10-27, check audit): a count above 0 gives review, and
    [a] stays open. It gave fail, which refused [a], also on a recode that
    the person directed. The values are missing in both forms, so only the
    declaration differs. Owner, 2026-10-17: "checks flag, never block".
    """
    if run.variable not in ('subnatid1', 'urban') or run.scope_states is None:
        return
    construction = run.proposal.get('construction')
    if not isinstance(construction, Mapping) \
            or construction.get('strategy') != 'recode_or_standardize':
        return
    source = construction.get('source_id')
    if source not in run.before:
        return
    codes = [code for row in construction.get('mapping') or []
             if isinstance(row, Mapping) for code in row.get('source_codes') or []]
    # CHANGED (2026-11-20, faster checks): each distinct stored value is
    # tested one time (Run.source_flags). The count does not change.
    unmapped = run.source_flags(source, lambda value: not missing(value)
                                and not _is(value, *codes))
    count = sum(run.scope_states[row] is True and unmapped[row] for row in range(run.n))
    run.count('geography_code_coverage', count,
              'In-scope rows hold a stored code that the recode does not map. '
              'Map each stored code, or declare it a missing code.',
              review=True, source=source)


def _geography(run):
    # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey,
    # so the run does not use this branch now. The deferred rule checks it.
    # The branch stays for the day the owner restores the variable.
    if run.variable == 'subnatidsurvey':
        keys = ('representative_level', 'representative_dimensions',
                'component_source_ids', 'intersection')

        def core(record):
            if not isinstance(record, Mapping) or any(key not in record for key in keys):
                return None
            intersection = record['intersection']
            intersection_keys = ('used', 'supported_by_design', 'dimensions')
            if (not isinstance(intersection, Mapping) or
                    any(key not in intersection for key in intersection_keys)):
                return None
            dimensions = record['representative_dimensions']
            sources = record['component_source_ids']
            intersection_dimensions = intersection['dimensions']
            if (not isinstance(record['representative_level'], str) or
                    not record['representative_level'].strip() or
                    not isinstance(dimensions, list) or
                    any(not isinstance(value, str) or not value for value in dimensions) or
                    not isinstance(sources, list) or
                    any(not isinstance(value, str) or not value for value in sources) or
                    type(intersection['used']) is not bool or
                    type(intersection['supported_by_design']) is not bool or
                    not isinstance(intersection_dimensions, list) or
                    any(not isinstance(value, str) or not value
                        for value in intersection_dimensions)):
                return None
            return {
                'representative_level': record['representative_level'],
                'representative_dimensions': record['representative_dimensions'],
                'component_source_ids': record['component_source_ids'],
                'intersection': {key: intersection[key] for key in intersection_keys},
            }

        trusted = core(run.context.get('sampling_design'))
        claimed = core(run.proposal.get('domain'))
        if trusted is None:
            run.add('subnatidsurvey_design', 'blocked',
                    'Trusted sampling-design context with structured representativeness claims is required.')
        elif claimed is None:
            run.add('subnatidsurvey_design', 'blocked',
                    'The proposal must declare the structured sampling-design domain.')
        else:
            run.add('subnatidsurvey_design', 'pass' if equal(claimed, trusted) else 'fail',
                    'Proposal representativeness claims compared exactly with trusted sampling-design context.')
        return
    _geography_code_coverage(run)
    # CHANGED (2026-09-30, B1 run loop): the owner removed the two review
    # lines "geography codes" and "geography representativeness", which
    # showed on every GEO card: "Yes, remove that its useless".
    # CHANGED (2026-10-27, check audit): the count against a trusted lookup
    # (the context key geography_codes) is gone too. No caller supplies the
    # key, so the count never ran. Owner, 2026-10-26: "Stop being so anal."


def _metadata(run):
    var = run.variable
    # CHANGED (2026-10-02, domain flag): a month outside 1 to 12 is a review
    # line with its count, never a fail, as for age. Owner, 2026-10-02: "It
    # should just show me the numbers rather than deny the coding
    # proposal." type_domain still fails a value that is not a number.
    if var == 'int_month': _range(run, 'interview_month', 1, 12, review=True)
    expected = run.context.get('metadata_expected', {})
    # CHANGED (2026-10-01, B3 short fixes, F2): the review line shows only on
    # the version cards (isic_version, isco_version). Its old text about
    # classification versions showed on int_year, int_month, survey and
    # icls_v, where it does not apply, and it contradicted the version rule
    # of the owner. Owner: "On the short-fix: yes do them" and "Yes, the
    # documented version wins!"
    # CHANGED (2026-10-27, check audit): a value that differs from the
    # documented value gives review with its count, and the metric
    # ``documented`` names the documented value. [a] stays open. It gave
    # fail, which refused [a]. The owner said "documented version wins" for
    # the rule of code, not against his own instruction. A value that the
    # person directed gives no line, because the content view blanks its
    # rows (checker_layer._content_checks). Owner, 2026-10-26: "Don't add a
    # check on what I'm saying."
    if var in expected:
        run.count('metadata_value', checker_layer.count_values(run.values, lambda v: not missing(v) and not equal(v, expected[var])), 'Metadata compared with the trusted documented value.',
                  review=True, documented=checker_layer._python_scalar(expected[var]))
    elif var in schema_catalog.CODE_DERIVED:
        run.add('metadata_value', 'review', 'No checked document names the version. The full match of the codes set it, or the declared version stands.')
    if var not in ('int_month', 'int_year'):
        distinct = len({v for v in run.values if not missing(v)})
        run.add('metadata_constant', 'review' if distinct > 1 else 'pass', 'Survey-level metadata should have a documented reason for multiple values.', distinct_values=distinct)


def _automatic(run):
    def valid(record):
        if not isinstance(record, Mapping):
            return False
        required = ('formula', 'parents', 'has_formula', 'formula_sha256', 'provenance')
        if any(field not in record for field in required) or record['has_formula'] is not True:
            return False
        formula, parents = record['formula'], record['parents']
        if (not isinstance(formula, str) or not formula.strip() or
                not isinstance(parents, list) or not parents or
                any(not isinstance(parent, str) or not parent for parent in parents) or
                len(set(parents)) != len(parents)):
            return False
        digest = record['formula_sha256']
        if (not isinstance(digest, str) or
                re.fullmatch(r'[0-9a-f]{64}', digest) is None or
                hashlib.sha256(formula.encode('utf-8')).hexdigest() != digest):
            return False
        provenance = record['provenance']
        fields = ('repository', 'commit', 'path', 'sha256')
        if (not isinstance(provenance, Mapping) or
                any(not isinstance(provenance.get(field), str) or
                    not provenance[field].strip() for field in fields)):
            return False
        return (re.fullmatch(r'[0-9a-f]{40,64}', provenance['commit']) is not None and
                re.fullmatch(r'[0-9a-f]{64}', provenance['sha256']) is not None)

    registry = run.context.get('trusted_derivation_registry')
    trusted = registry.get(run.variable) if isinstance(registry, Mapping) else None
    executed = run.context.get('derivation')
    if not valid(trusted):
        run.add('automatic_formula', 'blocked',
                'A valid pinned adapter derivation record is required from the trusted registry.')
    elif not valid(executed):
        run.add('automatic_formula', 'blocked',
                'The executed derivation record is absent or incomplete.')
    elif not equal(executed, trusted):
        run.add('automatic_formula', 'fail',
                'The executed formula, parents, hashes, or provenance differ from the pinned registry record.')
    elif 'expected_values' not in run.context:
        run.add('automatic_formula', 'blocked',
                'Supply independently evaluated results of the pinned template formula.')
    else:
        run.add('automatic_formula', 'pass',
                'Executed derivation and independently evaluated result match the exact pinned registry record.')


def _job_count(run):
    # CHANGED (2026-10-02, lighter checks): a review (PLAUSIBILITY_CHECKS).
    _range(run, 'job_count', 0, review=True)
    run.count('job_count_integer', checker_layer.count_values(run.values, lambda v: numeric(v) and v != int(v)), 'A number of jobs that is not a whole number needs review.', review=True)
    maximum = (run.proposal.get('domain') or {}).get('documented_maximum')
    if maximum is not None:
        run.count(
            'job_count_documented_maximum',
            sum(numeric(value) and value > maximum for value in run.values),
            'Job counts above the questionnaire or routing maximum declared in the proposal need review.',
            review=True, documented_maximum=maximum,
        )
    else:
        run.add(
            'job_count_documented_maximum', 'review',
            'No documented maximum was supplied; only nonnegativity and integrality were checked.',
        )
    # CHANGED (2026-10-27, check audit): job_count_employment is gone. It
    # needed the context key job_count_current_reference, which no caller
    # supplies, so it gave one fixed review line (or a blocked line with no
    # lstatus column).
    run.add('job_count_source', 'review', 'Job count needs a survey-specific source or construction; a nonmissing secondary-job field alone is not a universal formula.')


HANDLERS = {'age': _age, 'relationship_hsize': _household, 'marital_age': _marital,
            'education': _education, 'labor_routing': _labor,
            'employment_arrangement': _arrangement, 'employed_binary': _binary,
            'interval_bounds': _interval, 'work_time': _hours, 'wage': _wage,
            'classification': _classification, 'weight': _weight, 'ids_panel': _ids,
            'geography': _geography, 'survey_metadata': _metadata, 'automatic': _automatic,
            'job_count': _job_count,
            'demography': lambda run: run.add('demography', 'pass', 'Binary domain, mapping and universe covered by the common checks.')}


def check_specialized(run):
    HANDLERS[run.rule['group']](run)
