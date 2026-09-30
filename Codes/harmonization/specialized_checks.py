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
    from .checker_layer import equal, missing, numeric
except ImportError:
    from checker_layer import equal, missing, numeric


def _is(value, *options):
    return any(equal(value, option) for option in options)


# Review limits for a labor-status result. A finding over a limit is a review
# item with counts. It never approves or rejects the result. The contract
# escalates a supplied-status group with more than 10 disagreements. The three
# percent limits are defaults that the owner can change.
COVERAGE_MIN_PERCENT = 95.0
AMBIGUOUS_MAX_PERCENT = 5.0
ROUTE_BLOCKED_MAX_PERCENT = 5.0
SUPPLIED_GROUP_MAX_UNEXPLAINED_ROWS = 10
_STATUS_LABELS = ((1, 'Employed'), (2, 'Unemployed'), (3, 'Outside the labor force'))
_UNALIGNED_GROUP = 'Supplied code without a reviewed alignment'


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


def _supplied_group(run, source, mapping, row):
    raw = run.source_value(source, row)
    if missing(raw):
        return None
    if isinstance(mapping, list):
        targets = [item.get('target') for item in mapping
                   if isinstance(item, Mapping)
                   and _is(raw, *item.get('source_codes', []))]
        if len(targets) == 1:
            return next((label for code, label in _STATUS_LABELS
                         if equal(targets[0], code)), _UNALIGNED_GROUP)
    return _UNALIGNED_GROUP


def _lstatus_thresholds(run, age_columns):
    """Add the four review limits for a full or partial labor-status result."""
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

    construction = run.proposal.get('construction') or {}
    if construction.get('strategy') == 'multi_question_construction':
        trace, outcomes = run.route_trace()
        reached = [0] * len(trace.routes)
        blocked = [0] * len(trace.routes)
        unknown = no_route = 0
        for i in eligible:
            index, outcome = outcomes[i]
            last = len(trace.routes) if index is None else index + 1
            for position in range(last):
                reached[position] += 1
            if outcome == 'unknown':
                unknown += 1
                blocked[index] += 1
            elif outcome == 'no_true_route':
                no_route += 1
        ambiguous = unknown + no_route
        run.add('ambiguous_rows',
                'review' if ambiguous * 100 > AMBIGUOUS_MAX_PERCENT * total else 'pass',
                'This counts the eligible rows that no supported route classifies. '
                'A high share needs review.',
                ambiguous_rows=ambiguous, unresolved_condition_rows=unknown,
                no_true_route_rows=no_route, eligible_rows=total,
                ambiguous_percent=_percent(ambiguous, total),
                maximum_percent=AMBIGUOUS_MAX_PERCENT)
        routes = [{'route': position + 1, 'reached_rows': reached[position],
                   'blocked_rows': blocked[position],
                   'blocked_percent': _percent(blocked[position], reached[position])}
                  for position in range(len(trace.routes))]
        over = any(item['blocked_rows'] * 100 >
                   ROUTE_BLOCKED_MAX_PERCENT * item['reached_rows'] for item in routes)
        run.add('route_missingness', 'review' if over else 'pass',
                'This counts the rows that each route could not decide, because '
                'a condition is unresolved or reads an unknown column.',
                routes=routes, maximum_percent=ROUTE_BLOCKED_MAX_PERCENT)

    comparison = run.proposal.get('preserve_and_compare') or {}
    provided = [source for source in comparison.get('provided_source_ids', [])
                if isinstance(source, str) and source in run.before]
    if not provided:
        run.add('supplied_status_groups', 'pass',
                'The proposal declares no supplied labor status for comparison.')
        return
    maps = run.context.get('comparison_maps')
    maps = maps if isinstance(maps, Mapping) else {}
    order = [label for _, label in _STATUS_LABELS] + [_UNALIGNED_GROUP]
    for source in provided:
        rows, unexplained = Counter(), Counter()
        for i in eligible:
            group = _supplied_group(run, source, maps.get(source), i)
            if group is None:
                continue
            rows[group] += 1
            unexplained[group] += missing(run.values[i])
        groups = [{'supplied_group': label, 'rows': rows[label],
                   'unexplained_rows': unexplained[label],
                   'unexplained_percent': _percent(unexplained[label], rows[label])}
                  for label in order if rows[label]]
        over = any(item['unexplained_rows'] > SUPPLIED_GROUP_MAX_UNEXPLAINED_ROWS
                   for item in groups)
        run.add('supplied_status_groups', 'review' if over else 'pass',
                'This counts the eligible rows in each supplied-status group that '
                'the construction leaves missing.',
                source=source, groups=groups,
                maximum_unexplained_rows=SUPPLIED_GROUP_MAX_UNEXPLAINED_ROWS)


def _employed(run):
    cols = run.columns('lstatus', check='employed_universe')
    if cols:
        run.count('employed_universe', sum(not missing(v) and not equal(s, 1)
                                           for v, s in zip(run.values, cols[0])),
                  'Job variables must be missing outside confirmed employment, including unknown labor status.')


def _range(run, check, low=None, high=None, *, review=False):
    bad = sum(not missing(v) and (not numeric(v) or low is not None and v < low or high is not None and v > high) for v in run.values)
    run.count(check, bad, 'Results checked against the applicable numeric bounds.', review=review)


def _age(run):
    _range(run, 'age_nonnegative', 0)
    run.count('age_integer', sum(numeric(v) and v >= 5 and v != int(v)
                                 for v in run.values),
              'Fractional ages are accepted below five; ages five and older must be completed whole years.')
    run.count('age_plausibility', sum(numeric(v) and v > 120 for v in run.values),
              'Ages over 120 need source review; no observations are changed.', review=True)
    construction = run.proposal.get('construction') or {}
    if construction.get('strategy') == 'imputation':
        if 'expected_values' not in run.context:
            run.add('age_imputation', 'blocked', 'Band/date constructions require independently calculated expected ages.')
        run.add('age_source_precedence', 'review', 'Confirm exact age and supported dates were unavailable before using age bands.')


def _household(run):
    period = run.context.get('period_keys', [])
    if run.proposal.get('scope', {}).get('row_unit') == 'person_period' and not period:
        run.add('household_period', 'blocked', 'Person-period data require time keys for household checks.')
        return
    names = ['hhid', *period]
    cols = run.columns(*names, check='household_groups')
    if not cols: return
    groups = defaultdict(list)
    unknown = 0
    for i in range(run.n):
        key = tuple(column[i] for column in cols)
        if any(missing(v) for v in key): unknown += 1
        else: groups[key].append(i)
    run.count('household_identifiers', unknown, 'Household checks require nonmissing household and period identifiers.')
    if run.variable == 'hsize':
        _range(run, 'household_size_positive', 1)
        inconsistent = sum(len({run.values[i] for i in rows if not missing(run.values[i])}) > 1 for rows in groups.values())
        run.add('household_size_consistency', 'fail' if inconsistent else 'pass', 'Household size must be constant within household-period.', affected_households=inconsistent)
        if run.context.get('complete_roster') is True:
            bad = sum(not missing(run.values[i]) and not equal(run.values[i], len(rows))
                      for rows in groups.values() for i in rows)
            run.count('household_roster_size', bad, 'Size compared with the explicitly confirmed complete roster.')
        else:
            run.add('household_roster_size', 'review', 'Roster completeness is unconfirmed; a filtered sample cannot establish household size.')
    elif run.variable == 'relationharm':
        counts = [sum(equal(run.values[i], 1) for i in rows) for rows in groups.values()]
        run.add('household_heads', 'review' if any(n == 0 for n in counts) else 'pass',
                'Head counts measured; multiple reported heads are permitted and never automatically corrected.',
                no_head_households=counts.count(0), multiple_head_households=sum(n > 1 for n in counts))
        original = run.context.get('reported_relation_values')
        if original is not None and len(original) == run.n:
            removed = sum(equal(old, 1) and not equal(new, 1)
                          for old, new in zip(original, run.values))
            run.count('reported_heads_preserved', removed, 'Reported heads must not be removed to force one head per household.')
            replacements = sum(not equal(old, 1) and equal(new, 1)
                               for old, new in zip(original, run.values))
            if replacements:
                run.add('replacement_head', 'review', 'Review spouse, age and sex precedence and unchanged relationships of other members.', affected_rows=replacements)
        else:
            run.add('reported_heads_preserved', 'review', 'Supply aligned source relationships to verify head preservation and replacement decisions.')
    else:
        run.add('relationship_source_codes', 'review', 'Original relationship categories require their survey-specific codebook.')


def _marital(run):
    cols = run.columns('age', check='marital_age')
    if not cols: return
    threshold = run.context.get('marital_review_age')
    if not numeric(threshold):
        run.add('marital_age', 'review', 'No reviewed age threshold was supplied; this checker does not invent a legal marriage age.')
        return
    run.count('marital_age', sum(numeric(age) and age < threshold and _is(status, 1, 3, 4, 5)
                                for age, status in zip(cols[0], run.values)),
              'Marriage/cohabitation/former-marriage below the supplied review age needs source review.', review=True)


def _education(run):
    if run.variable == 'ed_mod_age':
        _range(run, 'education_module_age', 0)
    minimums = run.context.get('attainment_minimum_ages')
    if minimums is not None:
        cols = run.columns('age', check='education_age')
        if cols:
            bad = 0
            for code, age in zip(run.values, cols[0]):
                bound = minimums.get(code)
                if numeric(bound) and numeric(age) and age < bound: bad += 1
            run.count('education_age', bad, 'Attainment compared with supplied country-specific age guidance.', review=True)
    else:
        run.add('education_age', 'review', 'Country-specific completion and participation universes still require evidence review.')
    if run.variable in ('educat7', 'educat_orig'):
        run.add('education_completion', 'review', 'Verify completed attainment versus attendance and local education categories; numeric agreement cannot prove equivalence.')


def _labor(run):
    if run.variable == 'minlaborage':
        _range(run, 'minimum_labor_age', 0)
        run.add('minimum_labor_age_evidence', 'review', 'Confirm the labor-module lower age from routing or documentation.')
        return
    if run.variable in ('potential_lf', 'nlfreason'):
        cols = run.columns('lstatus', check='labor_status_universe')
        if cols:
            bad = sum(not missing(v) and not equal(s, 3)
                      for v, s in zip(run.values, cols[0]))
            run.count('labor_status_universe', bad,
                      'Potential labor force values and nonparticipation reasons require outside-LF status.')
        return
    declared_dependencies = set(run.proposal.get('dependencies', []))
    missing_age_inputs = [
        name for name in ('age', 'minlaborage')
        if (name not in declared_dependencies
            or name not in run.approved_dependencies
            or name not in run.after)
    ]
    age_columns = None
    if missing_age_inputs:
        # lstatus is the first connected variable in the pilot, so reviewed
        # age/minlaborage outputs may not exist yet.  The proposal's own scope
        # is still checked above; repeat this cross-variable check once those
        # upstream results have been approved.
        run.add(
            'labor_age_universe', 'review',
            'The cross-variable labor-age check is pending until age and '
            'minlaborage are available.',
            missing_columns=missing_age_inputs,
        )
    else:
        cols = [run.after['age'], run.after['minlaborage']]
        age_columns = cols
        run.count('labor_age_universe', sum(not missing(v) and numeric(a) and numeric(m) and a < m
                                          for v, a, m in zip(run.values, *cols)),
                  'Labor status must respect the measured labor-module age universe.')
    routes = (run.proposal.get('construction') or {}).get('routes', [])
    if routes:
        employment = [r for r in routes if r['assign'].get('value') == 1]
        unemployment = [r for r in routes if r['assign'].get('value') == 2]
        priority = unresolved = conflicts = 0
        for i, output in enumerate(run.values):
            emp = [run.condition(r['when'], i) for r in employment]
            une = [run.condition(r['when'], i) for r in unemployment]
            if True in emp and _is(output, 2, 3): priority += 1
            if _is(output, 2, 3) and None in emp: unresolved += 1
            if equal(output, 3) and (True in une or None in une): unresolved += 1
            if True in emp and True in une: conflicts += 1
        run.count('employment_priority', priority, 'Confirmed employment takes precedence over unemployment and outside-LF.')
        run.count('unknown_labor_routes', unresolved, 'Unknown qualifying paths cannot justify a negative classification.')
        run.count('labor_route_overlap', conflicts, 'Employment and unemployment paths overlap; review route definitions.', review=True)
        if not employment or not unemployment:
            run.add('labor_route_coverage', 'review', 'The supplied routes do not independently cover both employment and unemployment.')
    else:
        run.add('labor_route_coverage', 'review', 'Provided status needs documented definition, period and code alignment; no independent component reconstruction was supplied.')
    _lstatus_thresholds(run, age_columns)
    run.add('labor_semantics', 'review', 'Routing calculations do not establish ICLS, own-use production, reference-period or job-search interpretation.')


def _arrangement(run):
    _employed(run)
    if run.variable.endswith('_2'):
        job = run.context.get('second_job_mask')
        if job is None or len(job) != run.n:
            run.add('second_job_universe', 'blocked', 'A documented second-job universe is required.')
        else:
            run.count('second_job_universe', sum(not missing(v) and eligible is not True for v, eligible in zip(run.values, job)), 'Second-job characteristics require confirmed second-job membership.')


def _binary(run):
    _employed(run)
    if run.variable == 'contract':
        run.add('contract_scope', 'review', 'Check the documented employee/contract question universe; employment alone does not establish eligibility.')


def _interval(run):
    prefix = 'firmsize' if run.variable.startswith('firmsize') else 'unempldur'
    cols = run.columns(prefix + '_l', prefix + '_u', check='paired_interval')
    if cols:
        bad = sum(numeric(lo) and numeric(hi) and lo > hi for lo, hi in zip(*cols))
        run.count('paired_interval', bad, 'Lower bounds cannot exceed upper bounds.')
        partial = sum(missing(lo) != missing(hi) for lo, hi in zip(*cols))
        run.count('open_interval', partial, 'One-sided intervals require a documented open-ended category.', review=True)
    _range(run, 'interval_nonnegative', 0)
    if prefix == 'firmsize': _employed(run)
    else:
        status = run.columns('lstatus', check='unemployment_duration_universe')
        if status:
            run.count('unemployment_duration_universe',
                      sum(not missing(v) and not equal(s, 2)
                          for v, s in zip(run.values, status[0])),
                      'Unemployment duration applies only to the unemployed.')


def _hours(run):
    if run.variable.startswith('t_hours_'):
        _range(run, 'annual_hours_nonnegative', 0)
        days = run.context.get('hours_reference_days')
        if numeric(days) and days > 0:
            _range(run, 'annual_hours_reference_bound', 0, 24 * days, review=True)
        else:
            run.add('annual_hours_reference_bound', 'review', 'Supply the documented annualization period; weekly 168-hour limits do not apply to annual totals.')
        if run.variable == 't_hours_others':
            run.add('other_jobs_definition', 'review', 'Verify jobs beyond the primary and secondary job; second-job hours alone do not establish this variable.')
        run.add('annual_hours_universe', 'review', 'Annual job coverage may differ from current employment; verify the documented universe and avoid double counting jobs.')
        return
    if run.variable.endswith('_2'):
        _arrangement(run)
    else:
        _employed(run)
    _range(run, 'weekly_hours', 0, 168)
    if 'whours' in run.after and 'whours_2' in run.after:
        bad = sum(numeric(a) and numeric(b) and a + b > 168 for a, b in zip(run.after['whours'], run.after['whours_2']))
        run.count('combined_weekly_hours', bad, 'Combined reported job hours exceed hours available in a week.', review=True)


def _wage(run):
    _employed(run)
    cols = run.columns('wage_no_compen', 'unitwage', check='wage_unit_pair')
    if cols:
        run.count('wage_unit_pair', sum(not missing(amount) and missing(unit) for amount, unit in zip(*cols)), 'A reported wage amount needs its reference-period unit.')
        run.count('unit_without_amount', sum(missing(amount) and not missing(unit) for amount, unit in zip(*cols)), 'A unit without an amount requires review.', review=True)
    if run.variable == 'wage_no_compen':
        _range(run, 'wage_nonnegative', 0)
        exact = run.context.get('valid_exact_wages')
        if exact is not None and len(exact) == run.n:
            run.count('exact_wage_preservation', sum(not missing(a) and not equal(a, b) for a, b in zip(exact, run.values)), 'Valid exact amounts must survive bracket/donor fallback unchanged.')
        if (run.proposal.get('construction') or {}).get('strategy') == 'imputation':
            run.add('wage_imputation', 'review', 'Review donor eligibility, support, fallback and bracket constraints using measured donor diagnostics.')
    run.add('wage_period', 'review', 'Verify that unitwage describes the amount reference period, not payment frequency, and verify currency/scale.')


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
            for i, (raw, output) in enumerate(zip(run.before[source], run.values)):
                if (run.condition(run.scope, i) is False or
                        ('lstatus' in run.after and not equal(run.after['lstatus'][i], 1))):
                    continue
                is_zero = numeric(raw) and raw == 0 or isinstance(raw, str) and raw.strip().isdigit() and int(raw) == 0
                if is_zero and missing(output) and domain.get('zero_handling', {}).get('treatment') != 'documented_missing_code': bad += 1
            run.count('original_industry_zero', bad, 'Observed zero remains an original code unless documented as missing.')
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
                run.add('classification_matches', 'pass', 'Measured whole-code distinct and record match counts.',
                        distinct_codes=len(distinct), matched_distinct=sum(v in valid for v in distinct),
                        records=len(values), matched_records=sum(v in valid for v in values))
                for digit in domain.get('inspection_request', {}).get('digit_levels', []):
                    strings = [v for v in values if isinstance(v, str) and v.isdigit()]
                    refs = {str(v)[:digit] for v in valid if str(v).isdigit()}
                    run.add('classification_digit_matches', 'pass', 'Measured numeric prefix membership; membership alone does not determine the revision.',
                            digits=digit, records=len(strings), matched_records=sum(v[:digit] in refs for v in strings),
                            distinct_codes=len(set(strings)), matched_distinct=sum(v[:digit] in refs for v in set(strings)))
        selected = domain.get('source_selection', {})
        listed = {c['source_id'] for c in selected.get('candidates', [])}
        candidates = run.context.get('classification_candidate_columns')
        if candidates is None:
            run.add('classification_inventory', 'blocked', 'A profile-derived classification candidate inventory is needed to detect omitted detailed sources.')
        else:
            absent = sorted(set(candidates) - listed)
            run.add('classification_inventory', 'fail' if absent else 'pass', 'Candidate coverage compared with independent inventory.', missing_candidates=absent)
        if domain.get('crosswalk', {}).get('availability') == 'available':
            if 'expected_values' not in run.context:
                run.add('classification_crosswalk', 'blocked', 'A documented crosswalk requires independently mapped expected results.')
    else:
        run.add('classification_semantics', 'review', 'Original and broad classifications require source-label and documented crosswalk review.')


def _weight(run):
    run.count('weight_positive', sum(not missing(v) and (not numeric(v) or v <= 0) for v in run.values), 'Survey weights must be finite and positive when populated.')
    values = [v for v in run.values if numeric(v)]
    run.add('weight_summary', 'pass', 'Local weight aggregates.', nonmissing=len(values), sum=sum(values))
    target = run.context.get('weight_population_total')
    if numeric(target):
        tolerance = run.context.get('weight_population_tolerance', 0)
        run.count('weight_population_total', int(abs(sum(values) - target) > tolerance), 'Weight sum compared with the documented population benchmark.', review=True)
    else:
        run.add('weight_population_total', 'review', 'Population total, normalization and quarterly pooling require documentation.')


def _ids(run):
    run.count('identifier_missing', sum(missing(v) for v in run.values), 'Identifiers and panel fields must have documented missingness.', review=True)
    keys = run.context.get('person_keys')
    if not keys:
        run.add('person_key', 'blocked', 'Supply documented person keys, including time for a panel.')
        return
    if run.proposal.get('scope', {}).get('row_unit') == 'person_period':
        period = run.context.get('period_keys', [])
        if not period or not set(period) <= set(keys):
            run.add('panel_time_key', 'blocked', 'Person-period uniqueness must include documented time keys.')
    cols = run.columns(*keys, check='person_key')
    if not cols: return
    rows = list(zip(*cols))
    incomplete = sum(any(missing(v) for v in row) for row in rows)
    complete = [row for row in rows if not any(missing(v) for v in row)]
    duplicates = sum(n - 1 for n in Counter(complete).values())
    run.count('person_key', incomplete + duplicates, 'Documented person/person-period key must be complete and unique.', duplicate_rows=duplicates, incomplete_rows=incomplete)


def _geography(run):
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
    lookup = run.context.get('geography_codes')
    if lookup is not None:
        run.count('geography_codes', sum(not missing(v) and v not in lookup for v in run.values), 'Geography codes checked against the documented survey-level lookup.')
    elif run.variable == 'subnatid1':
        run.add('geography_codes', 'review', 'A documented code/name lookup and geographic level are required.')
    run.add('geography_representativeness', 'review', 'Presence of a geography column does not establish survey representativeness at that level.')


def _metadata(run):
    var = run.variable
    if var == 'int_month': _range(run, 'interview_month', 1, 12)
    expected = run.context.get('metadata_expected', {})
    if var in expected:
        run.count('metadata_value', sum(not missing(v) and not equal(v, expected[var]) for v in run.values), 'Metadata compared with the trusted documented value.')
    else:
        run.add('metadata_value', 'review', 'Documented metadata value was not supplied; do not infer classification versions from code shape alone.')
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
    _range(run, 'job_count', 0)
    run.count('job_count_integer', sum(numeric(v) and v != int(v) for v in run.values), 'Number of jobs must be an integer.')
    maximum = (run.proposal.get('domain') or {}).get('documented_maximum')
    if maximum is not None:
        run.count(
            'job_count_documented_maximum',
            sum(numeric(value) and value > maximum for value in run.values),
            'Job counts cannot exceed the questionnaire or routing maximum declared in the proposal.',
            documented_maximum=maximum,
        )
    else:
        run.add(
            'job_count_documented_maximum', 'review',
            'No documented maximum was supplied; only nonnegativity and integrality were checked.',
        )
    cols = run.columns('lstatus', check='job_count_employment')
    if cols:
        if run.context.get('job_count_current_reference') is True:
            bad = sum((equal(s, 1) and (not numeric(v) or v < 1)) or
                      (not equal(s, 1) and not missing(v))
                      for v, s in zip(run.values, cols[0]))
            run.count('job_count_employment', bad,
                      'Current job counts require at least one job for employed people and missing values outside confirmed employment.')
        else:
            run.add('job_count_employment', 'review',
                    'Historical or undocumented job-count periods require a separately documented universe.')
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
