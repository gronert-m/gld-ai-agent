"""Synthetic result checks; no model calls, survey files or Stata process."""
from __future__ import annotations
import copy
import hashlib
import json
import math
from pathlib import Path
import sys
import unittest

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import checker_layer as checks
import proposal_executor
from specialized_checks import HANDLERS

FIXTURES = Path(__file__).parent / 'schema_fixtures'
REVISION = {'assembly_manifest': {'ref': 'assembly-plan.json', 'sha256': 'a' * 64},
            'assembled_dataset': {'ref': 'assembled.dta', 'sha256': 'b' * 64, 'size': 4096}}
SURVEY_ID = 'SYNTHETIC_SCHEMA_EXAMPLE'
RESULT_REVISION = 'c' * 64
SHARED_PAYLOAD_SHA256 = 'c' * 64


def proposal(name='age-exact'):
    return json.loads((FIXTURES / f'{name}.json').read_text())


def context(n=3, **extras):
    return {'expected_revision': copy.deepcopy(REVISION), 'actual_revision': copy.deepcopy(REVISION),
            'row_ids_before': list(range(n)), 'row_ids_after': list(range(n)), **extras}


def row_key_receipt(n=3, keys=None, revision=None):
    return {
        'input_revision': copy.deepcopy(REVISION if revision is None else revision),
        'row_keys': list(keys or ['id']),
        'row_count': n,
    }


def approved_dependency(name, result_revision=RESULT_REVISION):
    return {
        name: {
            'survey_id': SURVEY_ID,
            'input_revision': copy.deepcopy(REVISION),
            'shared_payload_sha256': SHARED_PAYLOAD_SHA256,
            'result_revision': result_revision,
            'approval_scope': 'complete',
        }
    }


def proposal_with_dependency(name='lstatus', result_revision=RESULT_REVISION):
    p = proposal()
    p['scope']['applies_if'] = {
        'input': {'gld_variable': name}, 'operator': 'eq', 'value': 1,
    }
    p['dependencies'] = [name]
    p['dependency_revisions'] = {name: result_revision}
    return p


def finding(result, check):
    return next(f for f in result['findings'] if f['check'] == check)


def handler_result(variable, group, after, *, p=None, ctx=None):
    """Run one specialized handler directly and return its findings.

    Added (2026-09-30, B1 run loop): the owner deferred the second job,
    t_hours_total, t_hours_others and njobs. check_result gives a deferred
    variable the deferred rule only, so the tests of these handlers call
    the handler directly. The handler code stays tested for the day the
    owner restores the variables.
    """
    run = checks.Run(variable, {}, after, p or {}, ctx or {})
    HANDLERS[group](run)
    return {'findings': run.findings}


def alternate_forms_proposal():
    p = proposal('lstatus-routing')
    p['sources'].append({'id': 'form', 'kind': 'raw_answer', 'missing_codes': []})
    p['questions'][0]['applies_if'] = {
        'input': {'source_id': 'form'}, 'operator': 'eq', 'value': 1,
    }
    p['questions'][1]['applies_if'] = {
        'input': {'source_id': 'form'}, 'operator': 'eq', 'value': 2,
    }
    evidence = p['construction']['routes'][0]['evidence_refs']
    q1_yes = {'input': {'question_id': 'Q1'}, 'operator': 'eq', 'value': 1}
    p['construction']['routes'] = [
        {'when': q1_yes, 'assign': {'variable': 'lstatus', 'value': 1},
         'evidence_refs': evidence, 'explanation': 'Form one records employment.'},
        {'when': {'not': copy.deepcopy(q1_yes)},
         'assign': {'variable': 'lstatus', 'value': 1},
         'evidence_refs': evidence,
         'explanation': 'A negative form-one response is a synthetic route.'},
        {'when': {'input': {'question_id': 'Q1'}, 'operator': 'eq', 'value': None},
         'assign': {'variable': 'lstatus', 'value': 1},
         'evidence_refs': evidence,
         'explanation': 'An applicable missing form-one response is explicit.'},
        {'when': {'input': {'question_id': 'Q2'}, 'operator': 'eq', 'value': 1},
         'assign': {'variable': 'lstatus', 'value': 2},
         'evidence_refs': evidence, 'explanation': 'Form two records unemployment.'},
        {'when': {'always': True},
         'assign': {'variable': 'lstatus', 'value': 3},
         'evidence_refs': evidence,
         'explanation': 'All applicable questions were conclusively negative.'},
    ]
    return with_questionnaire_logic(p)


def with_questionnaire_logic(p):
    """D1: every lstatus route carries its questionnaire logic.

    A route without it gets a copy of its data condition when that reads
    questions only, else "always". This is a shape change, not a rule
    change."""
    def question_only(node):
        if isinstance(node, list):
            return all(question_only(child) for child in node)
        if isinstance(node, dict):
            if 'source_id' in node or 'gld_variable' in node:
                return False
            return all(question_only(child) for child in node.values())
        return True
    for item in (p.get('construction') or {}).get('routes') or []:
        if 'questionnaire_when' not in item:
            item['questionnaire_when'] = (copy.deepcopy(item['when'])
                                          if question_only(item['when'])
                                          else {'always': True})
    return p


def derivation_record(parent='educat7', formula='recode educat7 to educat4'):
    return {
        'formula': formula,
        'parents': [parent],
        'has_formula': True,
        'formula_sha256': hashlib.sha256(formula.encode('utf-8')).hexdigest(),
        'provenance': {
            'repository': 'worldbank/gld',
            'commit': '29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca',
            'path': 'Support/B - GLD Harmonization Template.do',
            'sha256': 'd' * 64,
        },
    }


def executed(variable, columns, p, types=None):
    """The result column that the executor computes from ``columns``.

    Added (2026-10-02, lighter checks). The checker does not compute the
    result a second time for the trusted in-process executor of the run, so
    the tests of the data logic run the executor, which makes the result.
    The approved plan (owner: "Ok") moves this proof to the executor and the
    Python-Stata parity tests. An outside executor keeps the replay
    (``OUTSIDE``)."""
    run = proposal_executor.execute_variable(p, columns, column_types=types)
    return list(run.result.after[variable])


# Added (2026-10-02, lighter checks, verifier round 2): the trusted context
# key that the runtime sets for an outside executor. With it the checker
# replays the mapping, as on 50e84e0. Without it the checker takes the path
# of the trusted in-process executor of the run.
OUTSIDE = {'outside_executor': True}


def result(variable, values, *, columns=None, p=None, ctx=None, before=None):
    columns = dict(columns or {})
    columns.setdefault('raw_value', list(values))
    previous = dict(columns) if before is None else before
    output = {**columns, variable: values}
    return checks.check_result(variable, previous, output, proposal=p,
                               context=context(len(values), **(ctx or {})))


class RegistryTests(unittest.TestCase):
    def test_exact_catalog_and_handler_coverage(self):
        # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
        # "leave subnatidsurvey missing for now". 64 active, 3 deferred.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 more
        # variables: "lets ignore panel for now", "Lets not code secondary
        # employment for now" and "can we remove t_hours_total and
        # t_hours-others here and njobs?" 51 active, 4 automatic, 18
        # deferred. No active variable uses the job_count group now, but its
        # handler stays, so the handlers equal the groups of GROUPS.
        # CHANGED (2026-11-12, section 10): 62 active, 6 automatic, 7 deferred
        # and 75 registered variables. It was 51, 4, 18 and 73. The owner
        # added the agent Secondary activity.
        counts = checks.check_registry()
        self.assertEqual(counts, {'active': 62, 'automatic': 6, 'deferred': 7})
        scopes = {scope: set(variables)
                  for scope, variables in checks.schema_catalog.catalog_scopes().items()}
        for scope, variables in scopes.items():
            self.assertEqual(
                variables,
                {name for name, rule in checks.REGISTRY.items()
                 if rule['scope'] == scope},
            )
        self.assertEqual(set(HANDLERS), set(checks.GROUPS) | {'automatic'})
        self.assertNotIn('job_count', {r['group'] for r in checks.REGISTRY.values()})
        self.assertEqual(len(checks.registry()), 75)

    def test_the_registry_check_keeps_a_handler_whose_variables_are_deferred(self):
        # Added (2026-09-30, B1 run loop): the owner deferred njobs ("can we
        # remove t_hours_total and t_hours-others here and njobs?"). The
        # check passes with the job_count handler, and it still finds a
        # removed handler and an extra handler.
        self.assertIn('njobs', checks.DEFERRED)
        self.assertIn('job_count', HANDLERS)
        # CHANGED (2026-11-12, section 10): 7 deferred. It was 18.
        self.assertEqual(checks.check_registry()['deferred'], 7)
        import specialized_checks
        from unittest import mock
        removed = {name: handler for name, handler in HANDLERS.items()
                   if name != 'job_count'}
        with mock.patch.dict(specialized_checks.HANDLERS, removed, clear=True):
            with self.assertRaisesRegex(ValueError, r"missing=\['job_count'\]"):
                checks.check_registry()
        with mock.patch.dict(specialized_checks.HANDLERS, {'invented': len}):
            with self.assertRaisesRegex(ValueError, r"extra=\['invented'\]"):
                checks.check_registry()
        # CHANGED (2026-11-12, section 10): 62 active. It was 51.
        self.assertEqual(checks.check_registry()['active'], 62)

    def test_the_deferred_rule_checks_the_b1_deferrals(self):
        # Added (2026-09-30, B1 run loop): the owner deferred njobs,
        # t_hours_total ("can we remove t_hours_total and t_hours-others here
        # and njobs?") and empstat_2 ("Lets not code secondary employment for
        # now"). A value fails the deferred rule. All missing passes.
        # CHANGED (2026-11-12, section 10): the third deferral of the test is
        # panel. It was empstat_2, which the owner restored: "whatever I said
        # about second job variables, forget about that."
        for variable in ('njobs', 't_hours_total', 'panel'):
            with self.subTest(variable=variable):
                self.assertEqual(checks.REGISTRY[variable]['scope'], 'deferred')
                r = result(variable, [1, None, None])
                self.assertEqual(finding(r, 'deferred')['status'], 'fail')
                self.assertEqual(finding(r, 'deferred')['metrics']['affected_rows'], 1)
                r = result(variable, [None, None, None])
                self.assertEqual(finding(r, 'deferred')['status'], 'pass')

    def test_every_registered_variable_has_a_deterministic_report(self):
        for variable in checks.REGISTRY:
            with self.subTest(variable=variable):
                report = result(variable, [None])
                self.assertEqual(report['variable'], variable)
                self.assertFalse(report['approved'])
                self.assertTrue(report['findings'])
                json.dumps(report, allow_nan=False)

    def test_unknown_variable_refused(self):
        with self.assertRaises(ValueError):
            checks.check_result('invented', {}, {})

    def test_deferred_is_missing_and_never_approved(self):
        self.assertEqual(finding(result('educat_isced', [None]), 'deferred')['status'], 'pass')
        self.assertEqual(finding(result('educat_isced', [1]), 'deferred')['status'], 'fail')
        self.assertEqual(finding(result('isced_version', [1997]), 'deferred')['status'], 'fail')

    def test_automatic_requires_reviewed_parents_and_expected_formula(self):
        r = result('educat4', [2], columns={'educat7': [3]})
        self.assertEqual(finding(r, 'automatic_formula')['status'], 'blocked')
        r = result('educat4', [2], columns={'educat7': [3]}, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': approved_dependency('educat7'),
            'actual_dependency_revisions': {'educat7': RESULT_REVISION},
            'expected_values': [1],
        })
        self.assertEqual(finding(r, 'mapping')['status'], 'fail')


    def test_automatic_formula_requires_pinned_provenance_and_real_parents(self):
        record = derivation_record()
        ctx = {'expected_values': [2],
               'expected_survey_id': SURVEY_ID,
               'approved_dependencies': approved_dependency('educat7'),
               'actual_dependency_revisions': {'educat7': RESULT_REVISION},
               'derivation': copy.deepcopy(record),
               'trusted_derivation_registry': {'educat4': copy.deepcopy(record)}}
        r = result('educat4', [2], columns={'educat7': [3]}, ctx=ctx)
        self.assertEqual(finding(r, 'automatic_formula')['status'], 'pass')
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        ctx['derivation']['parents'] = ['not_available']
        r = result('educat4', [2], columns={'educat7': [3]}, ctx=ctx)
        self.assertEqual(finding(r, 'automatic_formula')['status'], 'fail')
        self.assertEqual(finding(r, 'dependencies')['status'], 'blocked')

    def test_automatic_rejects_arbitrary_or_unhashed_derivation_claims(self):
        record = derivation_record()
        base = {'expected_values': [2],
                'expected_survey_id': SURVEY_ID,
                'approved_dependencies': approved_dependency('educat7'),
                'actual_dependency_revisions': {'educat7': RESULT_REVISION}}
        r = result('educat4', [2], columns={'educat7': [3]},
                   ctx={**base, 'derivation': record})
        self.assertEqual(finding(r, 'automatic_formula')['status'], 'blocked')
        forged = copy.deepcopy(record)
        forged['formula'] += ' changed'
        r = result('educat4', [2], columns={'educat7': [3]},
                   ctx={**base, 'derivation': forged,
                        'trusted_derivation_registry': {'educat4': record}})
        self.assertEqual(finding(r, 'automatic_formula')['status'], 'blocked')


class CommonTests(unittest.TestCase):
    def test_age_copy_is_measured_and_input_not_mutated(self):
        p = proposal()
        sid = p['sources'][0]['id']
        before = {sid: [20, 0, None]}
        after = {**before, 'age': [20, 0, None]}
        original = copy.deepcopy((p, before, after))
        r = checks.check_result('age', before, after, proposal=p, context=context())
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        self.assertEqual(finding(r, 'type_domain')['status'], 'pass')
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: the missingness
        # finding is gone.
        self.assertNotIn('missingness', {item['check'] for item in r['findings']})
        self.assertEqual(original, (p, before, after))
        self.assertFalse(r['approved'])

    def test_mismatched_copy(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not compute the result a second time (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes it, so the trusted path
        # proves the data logic on the executor, which makes the result: a
        # result with the wrong values cannot come from it. An outside
        # executor (context key outside_executor=True) keeps the replay, so
        # the test also asserts the replay verdict of 50e84e0 on that path.
        p = proposal(); sid = p['sources'][0]['id']
        self.assertEqual([21], executed('age', {sid: [21]}, p, {sid: 'numeric'}))
        r = result('age', [22], columns={sid: [21]}, p=p)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        r = result('age', [22], columns={sid: [21]}, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['metrics']['affected_rows'], 1)

    def test_row_count_and_order(self):
        r = checks.check_result('age', {'id': [1, 2]}, {'id': [2, 1], 'age': [20, 30]}, context=context(2, row_keys=['id']))
        self.assertEqual(finding(r, 'row_stability')['status'], 'fail')
        r = checks.check_result('age', {'id': [1, 2]}, {'id': [1], 'age': [20]})
        self.assertEqual(r['status'], 'fail')

    def test_nonunique_keys_do_not_establish_row_stability(self):
        r = checks.check_result('age', {'id': [1, 1]}, {'id': [1, 1], 'age': [20, 30]}, context=context(2, row_keys=['id']))
        self.assertEqual(finding(r, 'row_stability')['status'], 'blocked')

    def test_matching_row_key_receipt_reuses_payload_validation(self):
        class NonIterableKeys(list):
            def __iter__(self):
                raise AssertionError('trusted row keys must not be scanned again')

        keys = NonIterableKeys([1, 2])
        r = checks.check_result(
            'educat_isced',
            {'id': keys},
            {'id': keys, 'educat_isced': [None, None]},
            context=context(
                2,
                row_keys=['id'],
                row_key_receipt=row_key_receipt(2),
            ),
        )
        self.assertEqual(finding(r, 'row_stability')['status'], 'pass')

    def test_forged_or_mismatched_row_key_receipts_fall_back_to_validation(self):
        bad_receipts = {
            'revision': row_key_receipt(2, revision={}),
            'keys': row_key_receipt(2, keys=['other']),
            'count': row_key_receipt(3),
            'forged_shape': {**row_key_receipt(2), 'validated': True},
        }
        for label, receipt in bad_receipts.items():
            with self.subTest(label=label):
                keys = [1, 1]
                r = checks.check_result(
                    'educat_isced',
                    {'id': keys},
                    {'id': keys, 'educat_isced': [None, None]},
                    context=context(
                        2, row_keys=['id'], row_key_receipt=receipt
                    ),
                )
                self.assertEqual(
                    finding(r, 'row_stability')['status'], 'blocked'
                )

    def test_matching_receipt_does_not_cover_replaced_or_changed_keys(self):
        r = checks.check_result(
            'educat_isced',
            {'id': [1, 2]},
            {'id': [2, 1], 'educat_isced': [None, None]},
            context=context(
                2,
                row_keys=['id'],
                row_key_receipt=row_key_receipt(2),
            ),
        )
        self.assertEqual(finding(r, 'row_stability')['status'], 'fail')

    def test_duplicate_key_fallback_stops_without_materializing_all_rows(self):
        class DuplicateThenExplodes(list):
            def __iter__(self):
                yield 1
                yield 1
                raise AssertionError('checker materialized the full row list')

        keys = DuplicateThenExplodes([1, 1, 2])
        r = checks.check_result(
            'educat_isced',
            {'id': keys},
            {'id': keys, 'educat_isced': [None, None, None]},
            context=context(3, row_keys=['id']),
        )
        self.assertEqual(finding(r, 'row_stability')['status'], 'blocked')

    def test_contract_relations_are_not_execution_dependencies(self):
        r = result('lstatus', [1])
        self.assertEqual(finding(r, 'dependencies')['metrics']['unavailable'], [])

    def test_upstream_revision_change_fails(self):
        p = proposal_with_dependency()
        r = result('age', [20], columns={'lstatus': [1]}, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': approved_dependency('lstatus'),
            'actual_dependency_revisions': {'lstatus': 'd' * 64},
        })
        self.assertEqual(finding(r, 'dependency_revision')['status'], 'fail')
        self.assertEqual(
            finding(r, 'dependency_revision')['metrics']['stale_dependencies'],
            ['lstatus'],
        )

    def test_every_dependency_requires_approved_and_current_revision(self):
        p = proposal_with_dependency()
        columns = {'lstatus': [1]}
        r = result('age', [20], columns=columns, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': approved_dependency('lstatus'),
        })
        revision = finding(r, 'dependency_revision')
        self.assertEqual(revision['status'], 'blocked')
        self.assertEqual(revision['metrics']['missing_pins'], [])
        self.assertEqual(revision['metrics']['missing_current'], ['lstatus'])
        r = result('age', [20], columns=columns, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': approved_dependency('lstatus'),
            'actual_dependency_revisions': {'lstatus': RESULT_REVISION},
        })
        self.assertEqual(finding(r, 'dependency_revision')['status'], 'pass')

    def test_dependency_approval_is_bound_to_exact_current_identity(self):
        p = proposal_with_dependency()
        columns = {'lstatus': [1]}
        wrong_result = approved_dependency('lstatus', 'd' * 64)
        r = result('age', [20], columns=columns, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': wrong_result,
            'actual_dependency_revisions': {'lstatus': 'd' * 64},
        })
        self.assertEqual(finding(r, 'dependency_revision')['status'], 'fail')
        wrong_survey = approved_dependency('lstatus')
        wrong_survey['lstatus']['survey_id'] = 'OTHER_SURVEY'
        r = result('age', [20], columns=columns, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': wrong_survey,
            'actual_dependency_revisions': {'lstatus': RESULT_REVISION},
        })
        self.assertEqual(finding(r, 'dependencies')['status'], 'fail')
        wrong_payload = approved_dependency('lstatus')
        wrong_payload['lstatus']['shared_payload_sha256'] = 'd' * 64
        r = result('age', [20], columns=columns, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': wrong_payload,
            'actual_dependency_revisions': {'lstatus': RESULT_REVISION},
        })
        self.assertEqual(finding(r, 'dependencies')['status'], 'pass')
        legacy_identity = approved_dependency('lstatus')
        legacy_identity['lstatus']['evidence_revision'] = 'e' * 64
        r = result('age', [20], columns=columns, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': legacy_identity,
            'actual_dependency_revisions': {'lstatus': RESULT_REVISION},
        })
        self.assertEqual(finding(r, 'dependencies')['status'], 'fail')
        r = result('age', [20], columns=columns, p=p, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': ['lstatus'],
            'actual_dependency_revisions': {'lstatus': RESULT_REVISION},
        })
        self.assertEqual(finding(r, 'dependencies')['status'], 'fail')

    def test_derived_source_must_be_declared_pinned_and_approved(self):
        p = proposal()
        p['sources'][0]['kind'] = 'derived_source'
        r = result('age', [20], columns={'row_id': [1]}, p=p,
                   before={'row_id': [1]})
        self.assertEqual(finding(r, 'proposal')['status'], 'fail')

        p = proposal_with_dependency('lstatus')
        p['sources'] = [{
            'id': 'lstatus', 'kind': 'derived_source', 'missing_codes': [],
        }]
        p['construction']['source_id'] = 'lstatus'
        r = result('age', [1], columns={'row_id': [1], 'lstatus': [1]}, p=p,
                   before={'row_id': [1]}, ctx={
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': approved_dependency('lstatus'),
            'actual_dependency_revisions': {'lstatus': RESULT_REVISION},
        })
        self.assertEqual(finding(r, 'derived_source_dependency')['status'], 'pass')
        self.assertEqual(finding(r, 'sources')['status'], 'pass')

    def test_question_universe_is_checked_against_answers(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 1, "i
        # think we need to fix them". F14: a stored answer outside a
        # resolvable skip rule gives one review line with the count and the
        # question id. It never fails the result.
        p = proposal('lstatus-routing')
        p['questions'][1]['applies_if'] = {'input': {'source_id': 'q1'}, 'operator': 'eq', 'value': 1}
        r = result('lstatus', [None], columns={'q1': [2], 'q2': [1]}, p=p)
        findings = [f for f in r['findings'] if f['check'] == 'question_universe']
        self.assertEqual(findings[1]['status'], 'review')
        self.assertEqual(findings[1]['metrics']['affected_rows'], 1)
        self.assertIn('1 stored answer to Q2', findings[1]['message'])
        self.assertEqual(findings[0]['status'], 'pass')
        self.assertNotEqual('fail', r['status'])

    def test_recursive_question_routing_remains_unknown(self):
        p = proposal('lstatus-routing')
        p['questions'][0]['applies_if'] = {'input': {'question_id': 'Q1'}, 'operator': 'eq', 'value': 1}
        r = result('lstatus', [None], columns={'q1': [1], 'q2': [1]}, p=p)
        self.assertEqual(finding(r, 'proposal')['status'], 'pass')
        self.assertEqual(finding(r, 'question_universe_unknown')['status'], 'review')

    def test_malformed_proposals_fail_safely_and_stop_semantic_checks(self):
        for malformed in ([], {}, {'scope': []}, {'sources': ['bad']}):
            with self.subTest(malformed=malformed):
                r = result('age', [20], p=malformed)
                self.assertEqual(finding(r, 'proposal')['status'], 'fail')
                self.assertEqual(r['status'], 'fail')
                self.assertNotIn('mapping', [item['check'] for item in r['findings']])

    def test_missing_row_identity_is_blocked(self):
        r = checks.check_result('age', {'raw': [20]}, {'raw': [20], 'age': [20]})
        self.assertEqual(finding(r, 'row_stability')['status'], 'blocked')

    def test_revision_must_be_independently_verified(self):
        p = proposal()
        r = result('age', [20], p=p, ctx={'actual_revision': {}})
        self.assertEqual(finding(r, 'revision')['status'], 'fail')
        p['input_revision']['assembled_dataset']['sha256'] = 'c' * 64
        r = result('age', [20], p=p)
        self.assertEqual(finding(r, 'revision')['status'], 'fail')

    def test_input_column_loss_or_change_fails(self):
        r = checks.check_result('age', {'raw': [20], 'other': [4]}, {'raw': [21], 'age': [21]}, context=context(1))
        self.assertEqual(finding(r, 'input_preservation')['metrics']['columns'], ['raw', 'other'])

    def test_literal_domain_and_nonfinite_values(self):
        r = result('male', [0, 1, 2, True, math.inf, None])
        self.assertEqual(finding(r, 'type_domain')['metrics']['affected_rows'], 3)
        # CHANGED (2026-10-02, domain flag): the age above the cap is 201, not
        # 121. Owner, 2026-10-02: "Dont restrict the age!! Use 200 as the age
        # cap". 121 is an ordinary age now; 201 keeps the three values
        # outside the domain of this test.
        r = result('age', [4.5, 5.5, -1, 201, 0])
        self.assertEqual(finding(r, 'type_domain')['metrics']['affected_rows'], 3)
        self.assertEqual(finding(r, 'age_integer')['metrics']['affected_rows'], 1)

    def test_placeholders_do_not_become_real_values(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not compute the result a second time (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes it, so the trusted path
        # proves the data logic on the executor, which makes the result: a
        # result with the wrong values cannot come from it. An outside
        # executor (context key outside_executor=True) keeps the replay, so
        # the test also asserts the replay verdict of 50e84e0 on that path.
        p = proposal(); sid = p['sources'][0]['id']; p['sources'][0]['missing_codes'] = [99]
        self.assertEqual([None], executed('age', {sid: [99]}, p, {sid: 'numeric'}))
        r = result('age', [99], columns={sid: [99]}, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['status'], 'fail')
        for ctx in (None, OUTSIDE):
            with self.subTest(outside=ctx is not None):
                r = result('age', [None], columns={sid: [99]}, p=p, ctx=ctx)
                self.assertEqual(finding(r, 'mapping')['status'], 'pass')

    def test_eq_and_ne_compare_null_parity(self):
        p = proposal(); sid = p['sources'][0]['id']
        p['scope']['applies_if'] = {'input': {'source_id': sid}, 'operator': 'ne', 'value': 1}
        r = result('age', [30, 30], columns={sid: [1, None]}, p=p)
        self.assertEqual(finding(r, 'universe')['metrics']['affected_rows'], 1)
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so a blank is not 1: the
        # blank row is in scope for "ne 1", and no row has an unknown scope.
        self.assertEqual(finding(r, 'universe_unknown')['metrics']['affected_rows'], 0)
        p['scope']['applies_if'] = {'input': {'source_id': sid}, 'operator': 'eq', 'value': None}
        r = result('age', [None, 30], columns={sid: [None, 1]}, p=p)
        self.assertEqual(finding(r, 'universe')['metrics']['affected_rows'], 1)
        self.assertEqual(finding(r, 'universe_unknown')['metrics']['affected_rows'], 0)

    def test_a_blank_answer_lets_the_later_route_fire(self):
        for missing_value in (None, pd.NA, 99):
            with self.subTest(missing_value=repr(missing_value)):
                p = proposal('lstatus-routing')
                if missing_value is not pd.NA and missing_value == 99:
                    p['sources'][0]['missing_codes'] = [99]
                evidence = p['construction']['routes'][0]['evidence_refs']
                p['construction']['routes'] = [
                    {'when': {'input': {'source_id': 'q1'},
                              'operator': 'eq', 'value': 1},
                     'assign': {'variable': 'lstatus', 'value': 1},
                     'evidence_refs': evidence,
                     'explanation': 'Earlier route with unresolved response.'},
                    {'when': {'always': True},
                     'assign': {'variable': 'lstatus', 'value': 3},
                     'evidence_refs': evidence,
                     'explanation': 'Later fallback route.'},
                ]
                with_questionnaire_logic(p)
                # CHANGED (2026-09-29, data logic): the owner ruled that in the
                # data logic a blank is its own value (the Stata reading), so
                # a blank q1 (None, pd.NA or the declared
                # missing code 99) makes route 1 false. The later route then
                # gives 3. Before, route 1 was unknown and expected missing.
                # CHANGED (2026-10-02, lighter checks, verifier round 2):
                # the checker does not compute the result a second time (the
                # mapping replay) for the trusted in-process executor of the
                # run. The approved plan of the lighter checks (owner: "Ok")
                # removes it, so the trusted path proves the data logic on
                # the executor, which makes the result: a result with the
                # wrong values cannot come from it. An outside executor
                # (context key outside_executor=True) keeps the replay, so
                # the test also asserts the replay verdict of 50e84e0 on
                # that path.
                self.assertEqual([3], executed(
                    'lstatus', {'q1': [missing_value], 'q2': [2]}, p))
                r = result('lstatus', [3],
                           columns={'q1': [missing_value], 'q2': [2]}, p=p)
                self.assertEqual(finding(r, 'mapping')['status'], 'pass')
                r = result('lstatus', [3], columns={'q1': [missing_value], 'q2': [2]},
                           p=p, ctx=OUTSIDE)
                self.assertEqual(finding(r, 'mapping')['status'], 'pass')
                r = result('lstatus', [None], columns={'q1': [missing_value], 'q2': [2]},
                           p=p, ctx=OUTSIDE)
                self.assertEqual(finding(r, 'mapping')['status'], 'fail')

    def test_not_applicable_question_cannot_satisfy_missing_answer_route(self):
        p = proposal('lstatus-routing')
        question = p['questions'][1]
        question.update(response_type='numeric', options=[])
        question['applies_if'] = {
            'input': {'source_id': 'q1'}, 'operator': 'eq', 'value': 1,
        }
        p['bindings'][1]['code_map'] = []
        evidence = p['construction']['routes'][0]['evidence_refs']
        p['construction']['routes'] = [
            {
                'when': {'input': {'question_id': 'Q2'},
                         'operator': 'eq', 'value': None},
                'assign': {'variable': 'lstatus', 'value': 2},
                'evidence_refs': evidence,
                'explanation': 'Applicable nonresponse needs review.',
            },
            {
                'when': {'always': True},
                'assign': {'variable': 'lstatus', 'value': 3},
                'evidence_refs': evidence,
                'explanation': 'All applicable routes were negative.',
            },
        ]
        with_questionnaire_logic(p)

        correct = result('lstatus', [3],
                         columns={'q1': [2], 'q2': [None]}, p=p)
        self.assertEqual(finding(correct, 'mapping')['status'], 'pass')
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: routing_incomplete is
        # gone, so the test no longer looks for it.
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not compute the result a second time (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes it, so the trusted path
        # proves the data logic on the executor, which makes the result: a
        # result with the wrong values cannot come from it. An outside
        # executor (context key outside_executor=True) keeps the replay, so
        # the test also asserts the replay verdict of 50e84e0 on that path.
        self.assertEqual([3], executed('lstatus', {'q1': [2], 'q2': [None]}, p))
        correct = result('lstatus', [3], columns={'q1': [2], 'q2': [None]}, p=p,
                         ctx=OUTSIDE)
        self.assertEqual(finding(correct, 'mapping')['status'], 'pass')
        wrong = result('lstatus', [2], columns={'q1': [2], 'q2': [None]}, p=p,
                       ctx=OUTSIDE)
        self.assertEqual(finding(wrong, 'mapping')['status'], 'fail')

    def test_inapplicable_first_form_falls_through_to_second_form(self):
        p = alternate_forms_proposal()
        columns = {
            'form': [2, 2, 2],
            'q1': [None, None, None],
            'q2': [1, 2, None],
        }

        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so the blank q2 of row 3
        # makes route 4 false, and the always route gives 3. Before, route 4
        # was unknown and the row was expected missing.
        checked = result('lstatus', [2, 3, 3], columns=columns, p=p)

        self.assertEqual(finding(checked, 'mapping')['status'], 'pass')
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: routing_incomplete is
        # gone, so the test no longer looks for it.

    # CHANGED (2026-10-27, check audit): the finding evidence is gone, so
    # test_evidence_quote_match_and_missing_text and
    # test_evidence_quote_normalizes_pdf_extraction_artifacts are gone. They
    # pinned the counts checked_quotes, missing_evidence and
    # unmatched_evidence of that finding. The quote normalization keeps its
    # tests through the label rule (source_labels) and test_document_access.
    # Owner, 2026-10-26: "Stop being so anal." CHANGED (2026-10-28, the
    # normalization test comes back): those tests do not test the PDF
    # artifacts, so test_quote_normalization_reads_past_pdf_extraction_artifacts
    # below tests them again.
    def test_no_evidence_finding_for_any_quote(self):
        p = proposal(); p['evidence'][0]['kind'] = 'questionnaire'
        p['evidence'][0]['quote'] = 'How old are you?'
        ref = p['evidence'][0]['reference']
        for ctx in ({'evidence_documents': {ref: 'How old are you?'}},
                    {'evidence_documents': {ref: 'Other text'}}, {}):
            with self.subTest(ctx=ctx):
                r = result('age', [20], p=p, ctx=ctx)
                self.assertNotIn('evidence', [f['check'] for f in r['findings']])
                self.assertEqual('pass', r['status'])
        empty = proposal(); empty['evidence'] = []
        r = result('age', [20], p=empty)
        self.assertNotIn('evidence', [f['check'] for f in r['findings']])
        # The checks next to it hold: a result outside the age range still
        # gets its review count.
        r = result('age', [20, 250], p=p)
        self.assertEqual('review', finding(r, 'type_domain')['status'])

    def test_quote_normalization_reads_past_pdf_extraction_artifacts(self):
        """Added (2026-10-28, the normalization test comes back). The finding
        evidence is gone, but its normalization (_normal) stays: the label
        rule (source_labels) and the code-built cards (code_built._found_in)
        look up a quote with it. The cases of the test that went with the
        finding, and the other direction: a quote with other words is not
        found. Every text is invented."""
        def found(quote, extracted):
            return checks._normal(quote) in checks._normal(extracted)

        cases = [
            ("worker's status", 'worker’s status'),
            ('office', 'ofﬁce'),
            ('Café', 'Café'),
            ('LAST BIRTHDAY?', 'last birthday?'),
            ('self-employed', 'self–employed'),
            ('last birthday?', 'last birth-\n day?'),
            ('cooperate', 'co­operate'),
            ('"How old are you?"', '“How old are you?”'),
            ('How old  are\nyou?', 'How old are you?'),
        ]
        for quote, extracted in cases:
            with self.subTest(quote=quote, extracted=extracted):
                self.assertTrue(found(quote, extracted))
        other = [
            ("worker's status", 'workers status'),
            ('Café', 'Cafe'),
            ('last birthday?', 'next birthday?'),
            ('self-employed', 'self employed'),
            ('How old are you?', ''),
        ]
        for quote, extracted in other:
            with self.subTest(quote=quote, extracted=extracted):
                self.assertFalse(found(quote, extracted))

    def test_provided_comparison_uses_reviewed_code_alignment(self):
        p = proposal()
        p['sources'].append({'id': 'provided', 'kind': 'provided_classification',
                             'missing_codes': []})
        p['preserve_and_compare']['provided_source_ids'] = ['provided']
        p['preserve_and_compare']['comparison'] = 'requested'
        r = result('age', [20, 21], columns={'provided': [1, 2]}, p=p,
                   ctx={'comparison_maps': {'provided': [{'source_codes': [1], 'target': 20}, {'source_codes': [2], 'target': 30}]}})
        f = finding(r, 'provided_comparison')
        self.assertEqual(f['metrics']['disagreements'], 1)
        self.assertEqual(f['metrics']['compared_rows'], 2)
        self.assertEqual(f['status'], 'review')

    def test_provided_comparison_counts_missing_state_disagreements(self):
        p = proposal()
        p['sources'].append({'id': 'provided', 'kind': 'provided_classification',
                             'missing_codes': []})
        p['preserve_and_compare']['provided_source_ids'] = ['provided']
        p['preserve_and_compare']['comparison'] = 'requested'
        r = result('age', [20, None, None], columns={'provided': [None, 1, None]}, p=p,
                   ctx={'comparison_maps': {'provided': [
                       {'source_codes': [1], 'target': 20},
                   ]}})
        f = finding(r, 'provided_comparison')
        self.assertEqual(f['metrics']['compared_rows'], 3)
        self.assertEqual(f['metrics']['disagreements'], 2)
        self.assertEqual(f['metrics']['missing_state_disagreements'], 2)

    def test_ordered_routes_expect_missing_on_unknown_or_no_true_route(self):
        p = proposal('lstatus-routing')
        evidence = p['construction']['routes'][0]['evidence_refs']
        first = {'when': {'input': {'source_id': 'q1'}, 'operator': 'gt', 'value': 0},
                 'assign': {'variable': 'lstatus', 'value': 1},
                 'evidence_refs': evidence, 'explanation': 'First route.'}
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so a blank "q1 gt 0" is
        # false and no longer stops the walk. An unresolved condition keeps
        # the unknown case of this test.
        unknown_first = copy.deepcopy(first)
        unknown_first['when'] = {'any': [
            copy.deepcopy(first['when']),
            {'unresolved': True, 'reason': 'The work question is not bound.'},
        ]}
        p['construction']['routes'] = [
            unknown_first,
            {'when': {'always': True},
             'assign': {'variable': 'lstatus', 'value': 2},
             'evidence_refs': evidence, 'explanation': 'Later route.'},
        ]
        with_questionnaire_logic(p)
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: routing_incomplete is
        # gone. The route_states finding holds the same counts, and the
        # eligible coverage line flags the unclassified row.
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not compute the result a second time (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes it, so the trusted path
        # proves the data logic on the executor, which makes the result: a
        # result with the wrong values cannot come from it. An outside
        # executor (context key outside_executor=True) keeps the replay, so
        # the test also asserts the replay verdict of 50e84e0 on that path.
        # On the trusted path the route counts are in result.json (the
        # executor's display), so the checker report has no route_states
        # finding. The replay of an outside executor keeps it.
        run = proposal_executor.execute_variable(p, {'q1': [None], 'q2': [2]})
        self.assertEqual([None], list(run.result.after['lstatus']))
        self.assertEqual(1, run.display['unresolved_route_rows'])
        r = result('lstatus', [None], columns={'q1': [None], 'q2': [2]}, p=p)
        self.assertNotIn('route_states', {item['check'] for item in r['findings']})
        r = result('lstatus', [2], columns={'q1': [None], 'q2': [2]}, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['status'], 'fail')
        self.assertEqual(
            finding(r, 'route_states')['metrics']['unresolved_route_rows'], 1)
        r = result('lstatus', [None], columns={
            'q1': [None], 'q2': [2], 'age': [30], 'minlaborage': [15],
        }, p=p)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        self.assertEqual(finding(r, 'eligible_coverage')['status'], 'review')
        self.assertNotIn('evidence_revision',
                         {item['check'] for item in r['findings']})
        self.assertEqual(r['status'], 'review')
        p['construction']['routes'] = [first]
        with_questionnaire_logic(p)
        r = result('lstatus', [None], columns={'q1': [-1], 'q2': [2]}, p=p)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        run = proposal_executor.execute_variable(p, {'q1': [-1], 'q2': [2]})
        self.assertEqual([None], list(run.result.after['lstatus']))
        self.assertEqual(1, run.display['no_true_route_rows'])
        r = result('lstatus', [None], columns={'q1': [-1], 'q2': [2]}, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        self.assertEqual(
            finding(r, 'route_states')['metrics']['no_true_route_rows'], 1)

    def test_lstatus_can_reach_review_before_age_outputs_are_approved(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R5: the pending labor-age
        # line is gone. The UNIVERSE line of the card says it.
        p = proposal('lstatus-routing')
        r = result(
            'lstatus', [1], columns={'q1': [1], 'q2': [1]}, p=p,
        )
        self.assertNotIn('labor_age_universe',
                         {item['check'] for item in r['findings']})
        self.assertNotEqual('blocked', r['status'])

    def test_raw_same_named_age_columns_do_not_satisfy_dependency_gate(self):
        p = proposal('lstatus-routing')
        r = result(
            'lstatus', [1],
            columns={
                'q1': [1], 'q2': [1], 'age': [14], 'minlaborage': [15],
            },
            p=p,
        )
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R5: the pending labor-age
        # line is gone. Raw age columns still do not start the labor-age
        # check.
        self.assertNotIn('labor_age_universe',
                         {item['check'] for item in r['findings']})
        self.assertNotEqual('blocked', r['status'])

    def test_an_unmapped_question_code_reads_as_blank(self):
        p = proposal('lstatus-routing')
        evidence = p['construction']['routes'][0]['evidence_refs']
        p['construction']['routes'] = [
            {'when': {'input': {'question_id': 'Q1'}, 'operator': 'eq', 'value': 1},
             'assign': {'variable': 'lstatus', 'value': 1},
             'evidence_refs': evidence, 'explanation': 'Mapped answer route.'},
            {'when': {'always': True},
             'assign': {'variable': 'lstatus', 'value': 2},
             'evidence_refs': evidence, 'explanation': 'Later route.'},
        ]
        with_questionnaire_logic(p)
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so the stored code 9,
        # which is outside the code map, reads as blank. Route 1 is false and
        # route 2 gives 2. Before, the code blocked the later route.
        r = result('lstatus', [2], columns={'q1': [9], 'q2': [2]}, p=p)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: routing_incomplete is
        # gone, so the test no longer looks for it.
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not compute the result a second time (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes it, so the trusted path
        # proves the data logic on the executor, which makes the result: a
        # result with the wrong values cannot come from it. An outside
        # executor (context key outside_executor=True) keeps the replay, so
        # the test also asserts the replay verdict of 50e84e0 on that path.
        self.assertEqual([2], executed('lstatus', {'q1': [9], 'q2': [2]}, p))
        r = result('lstatus', [2], columns={'q1': [9], 'q2': [2]}, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        r = result('lstatus', [None], columns={'q1': [9], 'q2': [2]}, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['status'], 'fail')

    def test_routes_outside_scope_remain_a_universe_check(self):
        p = proposal('lstatus-routing')
        p['scope']['applies_if'] = {
            'input': {'source_id': 'q1'}, 'operator': 'eq', 'value': 1,
        }
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: routing_incomplete is
        # gone, so the test no longer looks for it.
        # CHANGED (2026-10-02, lighter checks): a value outside the universe
        # is a review with its count, never a fail. Owner, 2026-10-02: "It
        # should just show me the numbers rather than deny the coding
        # proposal." The count still finds the value.
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the test
        # runs on both paths (added path). The trusted in-process executor
        # gets no mapping replay, and an outside executor (context key
        # outside_executor=True) keeps it. The assertions hold on each path.
        # The mapping line passes on each path (added assertion): the replay
        # of an outside executor does not compare a row outside the scope.
        for ctx in (None, OUTSIDE):
            with self.subTest(outside=ctx is not None):
                r = result('lstatus', [None], columns={'q1': [2], 'q2': [None]},
                           p=p, ctx=ctx)
                self.assertEqual(finding(r, 'universe')['status'], 'pass')
                r = result('lstatus', [3], columns={'q1': [2], 'q2': [None]},
                           p=p, ctx=ctx)
                self.assertEqual(('review', 1), (
                    finding(r, 'universe')['status'],
                    finding(r, 'universe')['metrics']['affected_rows']))
                self.assertEqual(finding(r, 'mapping')['status'], 'pass')

    def test_recode_preserve_uses_canonical_numeric_strings(self):
        p = proposal()
        p['variable'] = 'industry_orig'
        p['construction'] = {
            'strategy': 'recode_or_standardize',
            'source_id': 'raw_value',
            'mapping': [{
                'source_codes': [1],
                'target': '1',
                'evidence_refs': ['e1'],
            }],
            'unmapped': 'preserve_nonmissing_source',
            'evidence_refs': ['e1'],
            'explanation': 'Repair documented codes and preserve all others.',
        }
        p['domain'] = {
            'selected_source_id': 'raw_value',
            'preserve_original_codes': True,
            'zero_handling': {
                'treatment': 'preserve_as_observed_code',
                'evidence_refs': ['e1'],
                'explanation': 'Zero is an observed classification code.',
            },
        }
        source = [1, 1234, 1234.0, 12.5, None]
        expected = ['1', '1234', '1234', '12.5', None]
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the test
        # runs on both paths (added path). The trusted in-process executor
        # gets no mapping replay, and an outside executor (context key
        # outside_executor=True) keeps it. The assertions of 50e84e0 hold
        # on each path.
        for ctx in (None, OUTSIDE):
            with self.subTest(outside=ctx is not None):
                r = result('industry_orig', expected, columns={'raw_value': source},
                           p=p, ctx=ctx)
                self.assertEqual(finding(r, 'mapping')['status'], 'pass')

    def test_pandas_missing_scalars_are_safe_and_null_equal(self):
        self.assertTrue(checks.missing(pd.NA))
        self.assertTrue(checks.equal(pd.NA, None))
        self.assertFalse(checks.equal(pd.NA, 1))
        p = proposal()
        r = result('age', [pd.NA, 20], columns={'raw_value': [pd.NA, 20]}, p=p)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: the missingness
        # finding is gone. The type check still treats the pd.NA row as
        # missing.
        self.assertEqual(finding(r, 'type_domain')['status'], 'pass')
        json.dumps(r, allow_nan=False)
        r = result('empstat', [1], columns={'lstatus': [pd.NA]})
        self.assertEqual(finding(r, 'employed_universe')['metrics']['affected_rows'], 1)

    def test_package_import_uses_sibling_modules(self):
        from Codes.harmonization import checker_layer as packaged
        r = packaged.check_result('age', {'raw': [20]}, {'raw': [20], 'age': [20]},
                                  context=context(1))
        self.assertEqual(r['variable'], 'age')

    def test_reports_do_not_contain_source_row_values(self):
        p = proposal(); p['sources'][0]['id'] = 'secret_source'
        r = result('age', [5], columns={'secret_source': ['private respondent value']}, p=p)
        self.assertNotIn('private respondent value', json.dumps(r))

    def test_empty_result_does_not_pass(self):
        r = result('age', [], p=proposal())
        self.assertEqual(finding(r, 'empty_result')['status'], 'blocked')


class SpecializedTests(unittest.TestCase):
    def test_household_heads_need_exactly_one_head(self):
        # CHANGED (2026-09-30, B1 run loop): the household checks of
        # relationharm wait for build D. Owner: "can we move the household
        # checks of relationharm to build D?" The test calls the household
        # group checks directly (_household_groups), with the same cases.
        # CHANGED (2026-10-02, build D head rule): the test asserted that two
        # reported heads pass ("multiple reported heads are permitted") and
        # that a removed reported head fails. The owner's rule replaces that
        # rule: "So there should be one household head." Code gives each
        # household one head, so the check now fails a household that does
        # not have exactly one head. The test name changes with its rule.
        # Both directions: one head per household passes, and two heads, or
        # no head in a household with values, fail. A household with no
        # value does not count. The household key comes only from the
        # trusted approved hhid.
        import specialized_checks

        def heads(values, hhid, trusted=True):
            run = checks.Run('relationharm', {}, {'relationharm': values,
                                                  'hhid': hhid},
                             {}, {'approved_columns': ['hhid'] if trusted else []})
            specialized_checks._household(run)
            return {'findings': run.findings}

        f = finding(heads([1, 2, 1], ['h', 'h', 'k']), 'household_heads')
        self.assertEqual('pass', f['status'])
        self.assertEqual((0, 2, 0), (f['metrics']['affected_households'],
                                     f['metrics']['households'],
                                     f['metrics']['no_relationship_households']))
        # CHANGED (2026-10-27, check audit): review with the count; it was
        # 'fail' (item CF-09, owner: "checks flag, never block").
        f = finding(heads([1, 1, 2], ['h', 'h', 'h']), 'household_heads')
        self.assertEqual(('review', 1), (f['status'], f['metrics']['affected_households']))
        f = finding(heads([2, 3, 1], ['h', 'h', 'k']), 'household_heads')
        self.assertEqual(('review', 1), (f['status'], f['metrics']['affected_households']))
        f = finding(heads([None, None, 1], ['h', 'h', 'k']), 'household_heads')
        self.assertEqual(('pass', 1), (f['status'],
                                       f['metrics']['no_relationship_households']))
        f = finding(heads([1, 2, 1], ['h', 'h', 'k'], trusted=False), 'household_heads')
        self.assertEqual('blocked', f['status'])

    # CHANGED (2026-10-27, check audit): household_roster_size and
    # marital_age never ran, because no caller supplies complete_roster or
    # marital_review_age. The tests
    # test_hsize_requires_complete_roster_to_compare_count and
    # test_marital_age_does_not_invent_age_threshold pinned the fixed review
    # line and the count of a context that no caller gives. Owner,
    # 2026-10-26: "Stop being so anal."
    def test_hsize_and_marital_have_no_fixed_lines(self):
        r = result('hsize', [4, 4], columns={'hhid': ['h', 'h']},
                   ctx={'complete_roster': True})
        ids = [f['check'] for f in r['findings']]
        self.assertNotIn('household_roster_size', ids)
        # The household size check next to it holds.
        self.assertEqual('pass', finding(r, 'household_size_consistency')['status'])
        r = result('hsize', [4, 3], columns={'hhid': ['h', 'h']})
        # CHANGED (2026-10-27, check audit): review with the count; it was
        # 'fail' (item CF-09, owner: "checks flag, never block").
        self.assertEqual(('review', 1), (
            finding(r, 'household_size_consistency')['status'],
            finding(r, 'household_size_consistency')['metrics']['affected_households']))
        for columns in ({'age': [12]}, {}):
            with self.subTest(columns=columns):
                r = result('marital', [1], columns=columns,
                           ctx={'marital_review_age': 15})
                self.assertNotIn('marital_age', [f['check'] for f in r['findings']])
        self.assertIn('marital_age', HANDLERS)

    def test_education_hours_and_wage_have_no_fixed_lines(self):
        # Added (2026-10-27, check audit): education_completion gave one
        # fixed sentence on every educat7 card, and education_age,
        # annual_hours_reference_bound and exact_wage_preservation needed
        # context keys that no caller supplies.
        context_keys = {'attainment_minimum_ages': {1: 5},
                        'hours_reference_days': 365,
                        'valid_exact_wages': [10, 20]}
        gone = {'education_age', 'education_completion',
                'annual_hours_reference_bound', 'exact_wage_preservation'}
        for variable, group, after in (
                ('educat7', 'education', {'educat7': [1, 2], 'age': [3, 30]}),
                ('educat_orig', 'education', {'educat_orig': [1, 2]}),
                ('ed_mod_age', 'education', {'ed_mod_age': [-1, 5]}),
                ('t_hours_total', 'work_time', {'t_hours_total': [100, 9000]}),
                ('wage_no_compen', 'wage', {'wage_no_compen': [-5, 20], 'lstatus': [1, 1]})):
            for ctx in ({}, context_keys):
                with self.subTest(variable=variable, ctx=ctx):
                    ids = {f['check'] for f in
                           handler_result(variable, group, after, ctx=ctx)['findings']}
                    self.assertFalse(ids & gone, ids)
        # The range checks next to them keep their review counts.
        found = handler_result('ed_mod_age', 'education', {'ed_mod_age': [-1, 5]})
        self.assertEqual('review', finding(found, 'education_module_age')['status'])
        found = handler_result('t_hours_total', 'work_time', {'t_hours_total': [-1, 9]})
        self.assertEqual('review', finding(found, 'annual_hours_nonnegative')['status'])
        found = handler_result('wage_no_compen', 'wage',
                               {'wage_no_compen': [-5, 20], 'lstatus': [1, 1]})
        self.assertEqual('review', finding(found, 'wage_nonnegative')['status'])

    def test_labor_questions_bind_and_unknown_is_not_outside_lf(self):
        p = proposal('lstatus-routing')
        r = result('lstatus', [1, None], columns={'q1': [1, 1], 'q2': [1, None]}, p=p)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: routing_incomplete is
        # gone. The route counts hold the row that no route fits.
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not compute the result a second time (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes it, so the trusted path
        # proves the data logic on the executor, which makes the result: a
        # result with the wrong values cannot come from it. An outside
        # executor (context key outside_executor=True) keeps the replay, so
        # the test also asserts the replay verdict of 50e84e0 on that path.
        run = proposal_executor.execute_variable(p, {'q1': [1, 1], 'q2': [1, None]})
        self.assertEqual([1, None], list(run.result.after['lstatus']))
        self.assertEqual(1, run.display['no_true_route_rows'])
        columns = {'q1': [1, 1], 'q2': [1, None]}
        r = result('lstatus', [1, None], columns=columns, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['status'], 'pass')
        r = result('lstatus', [1, 3], columns=columns, p=p, ctx=OUTSIDE)
        self.assertEqual(finding(r, 'mapping')['status'], 'fail')
        self.assertEqual(
            finding(r, 'route_states')['metrics']['no_true_route_rows'], 1)

    def test_potential_lf_requires_outside_labor_force_for_any_value(self):
        r = result('potential_lf', [0, 1, None],
                   columns={'lstatus': [1, 3, 1]})
        self.assertEqual(finding(r, 'labor_status_universe')['metrics']['affected_rows'], 1)

    def test_labor_employment_priority(self):
        p = proposal('lstatus-routing')
        r = result('lstatus', [2], columns={'q1': [1], 'q2': [1]}, p=p)
        # CHANGED (2026-10-27, check audit): review with the count; it was
        # 'fail' (item CF-08, owner: "Override that! I'm already telling you
        # what to do.").
        self.assertEqual(finding(r, 'employment_priority')['status'], 'review')
        self.assertEqual(finding(r, 'employment_priority')['metrics']['affected_rows'], 1)

    def test_employed_job_universe_includes_unknown(self):
        for var in ('empstat', 'ocusec', 'contract', 'underemployment', 'whours', 'wage_no_compen'):
            with self.subTest(var=var):
                r = result(var, [1, 1], columns={'lstatus': [2, None]})
                self.assertEqual(finding(r, 'employed_universe')['metrics']['affected_rows'], 2)

    def test_second_job_needs_its_own_universe(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred empstat_2:
        # "Lets not code secondary employment for now". The test calls the
        # handler directly (handler_result), with the same cases.
        # CHANGED (2026-11-12, section 10): the two statuses are "review".
        # They were "blocked" (no mask) and "fail" (a row outside the mask).
        # empstat_2 is an agent variable now, and no caller gives a mask, so
        # "blocked" took [a] from every second-job card. A check gives a
        # flag and the person decides (owner, 2026-10-26: "Stop being so
        # anal."). The count of the rows outside the mask stays, and one
        # more assertion checks it.
        r = handler_result('empstat_2', 'employment_arrangement',
                           {'empstat_2': [1], 'lstatus': [1]})
        self.assertEqual(finding(r, 'second_job_universe')['status'], 'review')
        r = handler_result('empstat_2', 'employment_arrangement',
                           {'empstat_2': [1], 'lstatus': [1]},
                           ctx={'second_job_mask': [False]})
        self.assertEqual(finding(r, 'second_job_universe')['status'], 'review')
        self.assertEqual(finding(r, 'second_job_universe')['metrics']['affected_rows'], 1)
        r = handler_result('empstat_2', 'employment_arrangement',
                           {'empstat_2': [1], 'lstatus': [1]},
                           ctx={'second_job_mask': [True]})
        self.assertEqual(finding(r, 'second_job_universe')['status'], 'pass')

    def test_interval_bounds_and_open_ends(self):
        r = result('firmsize_l', [20, 100], columns={'firmsize_u': [10, None], 'lstatus': [1, 1]})
        self.assertEqual(finding(r, 'paired_interval')['metrics']['affected_rows'], 1)
        self.assertEqual(finding(r, 'open_interval')['status'], 'review')

    def test_hours_and_wage_unit(self):
        r = result('whours', [169, -1], columns={'lstatus': [1, 1]})
        self.assertEqual(finding(r, 'weekly_hours')['metrics']['affected_rows'], 2)
        r = result('wage_no_compen', [200, 0], columns={'lstatus': [1, 1], 'unitwage': [None, 5]})
        self.assertEqual(finding(r, 'wage_unit_pair')['metrics']['affected_rows'], 1)
        self.assertEqual(finding(r, 'wage_nonnegative')['status'], 'pass')

    def test_annual_hours_are_not_rejected_as_weekly_hours(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred the two
        # annual hours variables: "can we remove t_hours_total and
        # t_hours-others here and njobs?" The test calls the handler
        # directly (handler_result), with the same cases.
        r = handler_result('t_hours_total', 'work_time',
                           {'t_hours_total': [2000], 'lstatus': [3]})
        self.assertEqual(finding(r, 'annual_hours_nonnegative')['status'], 'pass')
        self.assertNotIn('weekly_hours', [f['check'] for f in r['findings']])
        self.assertNotIn('employed_universe', [f['check'] for f in r['findings']])
        r = handler_result('t_hours_others', 'work_time', {'t_hours_others': [300]})
        self.assertEqual(finding(r, 'other_jobs_definition')['status'], 'review')

    def test_secondary_hours_and_classification_do_not_repeat_findings(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred whours_2 and
        # industry_orig_2: "Lets not code secondary employment for now". The
        # test calls each handler directly (handler_result), with the same
        # cases.
        for variable, group in (('whours_2', 'work_time'),
                                ('industry_orig_2', 'classification')):
            with self.subTest(variable=variable):
                r = handler_result(variable, group, {variable: [1], 'lstatus': [1]},
                                   ctx={'second_job_mask': [True]})
                ids = [item['check'] for item in r['findings']]
                self.assertEqual(ids.count('employed_universe'), 1)
                self.assertEqual(ids.count('second_job_universe'), 1)

    def test_original_industry_zero_preserved(self):
        p = proposal(); p['variable'] = 'industry_orig'
        sid = p['sources'][0]['id']
        p['domain'] = {
            'selected_source_id': sid,
            'preserve_original_codes': True,
            'zero_handling': {
                'treatment': 'preserve_as_observed_code',
                'evidence_refs': ['e1'],
                'explanation': 'Zero is an observed source code.',
            },
        }
        r = result('industry_orig', [None, '1'], columns={sid: [0, 1], 'lstatus': [1, 1]}, p=p)
        # CHANGED (2026-10-27, check audit): a lost zero gives review with
        # its count. It gave fail, which refused [a]. Owner, 2026-10-17:
        # "checks flag, never block".
        zero = finding(r, 'original_industry_zero')
        self.assertEqual(zero['status'], 'review')
        self.assertEqual(zero['metrics']['affected_rows'], 1)
        self.assertEqual('review', r['status'])
        r = result('industry_orig', ['0', '1'], columns={sid: [0, 1], 'lstatus': [1, 1]}, p=p)
        self.assertEqual(finding(r, 'original_industry_zero')['status'], 'pass')
        # A zero that becomes another code counts too, as a review.
        r = result('industry_orig', ['9999', '1'], columns={sid: [0, 1], 'lstatus': [1, 1]}, p=p)
        zero = finding(r, 'original_industry_zero')
        self.assertEqual(('review', 1), (zero['status'], zero['metrics']['affected_rows']))
        # A documented missing zero that stays missing passes.
        p['domain']['zero_handling']['treatment'] = 'documented_missing_code'
        r = result('industry_orig', [None, '1'], columns={sid: [0, 1], 'lstatus': [1, 1]}, p=p)
        self.assertEqual(finding(r, 'original_industry_zero')['status'], 'pass')

    def test_classification_matches_and_independent_candidate_inventory(self):
        p = proposal('isco-recode')
        revision = p['domain']['target_revision']
        r = result('occup_isco', ['1234', '9999'], columns={'lstatus': [1, 1]}, p=p,
                   ctx={'classification_reference': {'revision': revision, 'codes': ['1234']},
                        'classification_candidate_columns': ['unlisted_detail']})
        self.assertEqual(finding(r, 'classification_reference')['status'], 'fail')
        self.assertEqual(finding(r, 'classification_matches')['metrics']['matched_records'], 1)
        # CHANGED (2026-10-27, check audit): a column of the find that the
        # candidates leave out gives review with its name. It gave fail.
        inventory = finding(r, 'classification_inventory')
        self.assertEqual(inventory['status'], 'review')
        self.assertEqual(inventory['metrics']['missing_candidates'], ['unlisted_detail'])
        listed = [c['source_id'] for c in p['domain']['source_selection']['candidates']]
        r = result('occup_isco', ['1234'], columns={'lstatus': [1]}, p=p,
                   ctx={'classification_reference': {'revision': revision, 'codes': ['1234']},
                        'classification_candidate_columns': listed})
        self.assertEqual(finding(r, 'classification_inventory')['status'], 'pass')
        # The fixture has one review line of its own (unmapped_codes), so
        # the verdict is review, and no line blocks [a].
        self.assertEqual('review', r['status'])
        # With no saved find the card gets no line. It was blocked.
        r = result('occup_isco', ['1234'], columns={'lstatus': [1]}, p=p,
                   ctx={'classification_reference': {'revision': revision, 'codes': ['1234']}})
        self.assertNotIn('classification_inventory', [f['check'] for f in r['findings']])
        self.assertEqual('review', r['status'])

    def test_weight_positive_and_benchmark(self):
        # CHANGED (2026-10-01, B2 new constructions): weight_positive counts
        # only the values below 0 and the values that are not finite (2, it
        # was 3), and a zero weight is the review line weight_zero. Spec S5:
        # "below 0 flagged as impossible"; the weight contract: "Review
        # nonpositive weights" (B2 plan, section 3.5).
        r = result('weight', [0, -1, math.inf, 5])
        self.assertEqual(finding(r, 'weight_positive')['metrics']['affected_rows'], 2)
        # CHANGED (2026-10-02, lighter checks): a plausibility check is a
        # review with its count, never a fail. Owner, 2026-10-02: "It should
        # just show me the numbers rather than deny the coding proposal."
        # type_domain still fails the value that is not finite.
        self.assertEqual(finding(r, 'weight_positive')['status'], 'review')
        self.assertEqual(finding(r, 'type_domain')['status'], 'fail')
        self.assertEqual(finding(r, 'weight_zero')['status'], 'review')
        self.assertEqual(finding(r, 'weight_zero')['metrics']['affected_rows'], 1)
        # CHANGED (2026-10-01, B4b item 16): the test asserted that the old
        # context key weight_population_total gives the review finding
        # weight_population_total. That check and its context keys are gone:
        # the check weight_rule replaces them. Owner, 2026-10-01: "compare the
        # sums with the population of the weight's universe; within 10% is
        # close". A weight result with no weight_rule context now gives the
        # weight_rule review, and the old finding is absent. test_weight_rule.py
        # tests each verdict of the rule.
        r = result('weight', [2, 3], ctx={'weight_population_total': 6})
        self.assertEqual(finding(r, 'weight_rule')['status'], 'review')
        self.assertFalse(any(f['check'] == 'weight_population_total'
                             for f in r['findings']))

    def test_person_period_uniqueness(self):
        p = proposal(); p['variable'] = 'pid'; p['domain'] = {}
        p['scope']['row_unit'] = 'person_period'
        r = result('pid', ['p', 'p'], columns={'wave': [1, 2]}, p=p,
                   ctx={'person_keys': ['pid', 'wave'], 'period_keys': ['wave']})
        self.assertEqual(finding(r, 'person_key')['status'], 'pass')
        r = result('pid', ['p', 'p'], columns={'wave': [1, 1]}, p=p,
                   ctx={'person_keys': ['pid', 'wave'], 'period_keys': ['wave']})
        self.assertEqual(finding(r, 'person_key')['metrics']['duplicate_rows'], 1)

    def test_geography_and_metadata_use_trusted_reference(self):
        # CHANGED (2026-10-27, check audit): the count geography_codes is
        # gone, because no caller supplies the context key geography_codes.
        # The assertion of its count of 1 left this test.
        r = result('subnatid1', ['01', '02'], ctx={'geography_codes': ['01']})
        self.assertNotIn('geography_codes', [f['check'] for f in r['findings']])
        r = result('year', [2024, 2025], ctx={'metadata_expected': {'year': 2024}})
        self.assertEqual(finding(r, 'metadata_value')['metrics']['affected_rows'], 1)

    def test_the_geography_review_lines_are_gone(self):
        # Added (2026-09-30, B1 run loop): the owner removed the two review
        # lines "geography codes" and "geography representativeness": "Yes,
        # remove that its useless".
        for variable, values in (('subnatid1', ['01', '02']), ('urban', [1, 0])):
            with self.subTest(variable=variable):
                ids = [item['check'] for item in
                       handler_result(variable, 'geography', {variable: values})['findings']]
                # With no recode, nothing is left to report.
                self.assertEqual([], ids)
        # CHANGED (2026-10-27, check audit): the count against a trusted
        # lookup is gone (no caller supplies geography_codes). The
        # assertions that a wrong code fails and a listed code passes left
        # this test. The coverage count of a recode stays
        # (test_geo_section.py).

    def test_the_relationship_household_checks_wait_for_build_d(self):
        # Added (2026-09-30, B1 run loop): owner, "can we move the household
        # checks of relationharm to build D?" The one group serves relationcs
        # and relationharm. Each gets one review line, and no household check
        # runs, even with a household key.
        # CHANGED (2026-10-02, build D head rule): relationharm left the loop.
        # Build D gives it the head check (test_household_heads_need_exactly_
        # one_head). Owner, 2026-10-02: "So there should be one household
        # head." relationcs keeps the review line, and the assertions for it
        # do not change.
        import specialized_checks
        for variable in ('relationcs',):
            with self.subTest(variable=variable):
                r = handler_result(variable, 'relationship_hsize',
                                   {variable: [1, 2, 1], 'hhid': ['h', 'h', 'k']},
                                   ctx={'reported_relation_values': [1, 2, 1]})
                self.assertEqual([{'check': 'household_groups', 'status': 'review',
                                   'message': specialized_checks.HOUSEHOLD_CHECKS_WAIT,
                                   'metrics': {}}], r['findings'])
                # CHANGED (2026-10-15, no plan labels): the line was "The
                # household checks wait for build D." Owner, 2026-10-15:
                # "Please make sure that nothing says (build D) or
                # somethign int he runs".
                self.assertEqual('The run does not do the household checks of this '
                                 'variable yet.',
                                 specialized_checks.HOUSEHOLD_CHECKS_WAIT)
                # The whole report is not blocked by the household checks.
                report = result(variable, [1, 2, 1])
                self.assertEqual('review', finding(report, 'household_groups')['status'])
                self.assertNotIn('household_identifiers',
                                 [item['check'] for item in report['findings']])
        # hsize keeps the household checks: with a key they run, and without
        # a key they are blocked.
        r = handler_result('hsize', 'relationship_hsize',
                           {'hsize': [2, 2, 1], 'hhid': ['h', 'h', 'k']})
        ids = [item['check'] for item in r['findings']]
        self.assertIn('household_identifiers', ids)
        self.assertEqual('pass', finding(r, 'household_size_consistency')['status'])
        r = handler_result('hsize', 'relationship_hsize', {'hsize': [2, 2, 1]})
        self.assertEqual('blocked', finding(r, 'household_groups')['status'])

    def test_subnatidsurvey_requires_exact_trusted_sampling_design(self):
        design = {
            'representative_level': 'admin1',
            'representative_dimensions': ['admin1'],
            'component_source_ids': ['strata'],
            'intersection': {
                'used': False,
                'supported_by_design': False,
                'dimensions': [],
            },
        }
        p = {'domain': {**copy.deepcopy(design), 'evidence_refs': ['design:1']}}
        run = checks.Run('subnatidsurvey', {}, {'subnatidsurvey': ['admin1']}, p,
                         {'sampling_design': {**copy.deepcopy(design),
                                              'evidence_refs': ['trusted:1']}})
        HANDLERS['geography'](run)
        self.assertEqual(next(item for item in run.findings
                              if item['check'] == 'subnatidsurvey_design')['status'], 'pass')
        run = checks.Run('subnatidsurvey', {}, {'subnatidsurvey': ['admin1']}, p,
                         {'sampling_design': {**copy.deepcopy(design),
                                              'representative_level': 'national'}})
        HANDLERS['geography'](run)
        self.assertEqual(next(item for item in run.findings
                              if item['check'] == 'subnatidsurvey_design')['status'], 'fail')
        run = checks.Run('subnatidsurvey', {}, {'subnatidsurvey': ['admin1']}, p, {})
        HANDLERS['geography'](run)
        self.assertEqual(next(item for item in run.findings
                              if item['check'] == 'subnatidsurvey_design')['status'], 'blocked')

    def test_current_job_count_has_strict_employment_universe(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred njobs: "can
        # we remove t_hours_total and t_hours-others here and njobs?" The
        # test calls the handler directly (handler_result), with the same
        # cases.
        # CHANGED (2026-10-27, check audit): job_count_employment is gone,
        # because no caller supplies job_count_current_reference. The test
        # asserted its count of 3 and its fixed review line. Now no context
        # gives the finding, and the job count range check stays.
        for flag in (True, False):
            with self.subTest(flag=flag):
                r = handler_result('njobs', 'job_count',
                                   {'njobs': [0, None, 2, None], 'lstatus': [1, 1, 2, 3]},
                                   ctx={'job_count_current_reference': flag})
                self.assertNotIn('job_count_employment', [f['check'] for f in r['findings']])
        r = handler_result('njobs', 'job_count', {'njobs': [-1, 2], 'lstatus': [1, 2]})
        self.assertEqual('review', finding(r, 'job_count')['status'])

    def test_job_count_respects_documented_questionnaire_maximum(self):
        # CHANGED (2026-09-30, B1 run loop): the owner deferred njobs: "can
        # we remove t_hours_total and t_hours-others here and njobs?" The
        # test calls the handler directly (handler_result), with the same
        # case.
        p = proposal()
        p['variable'] = 'njobs'
        p['domain'] = {
            'job_definition': 'Distinct jobs held in the documented current period.',
            'reference_periods_included': ['current'],
            'source_or_routing': 'direct_total',
            'routing_exhaustive': True,
            'documented_maximum': 2,
            'documented_maximum_evidence_refs': ['e1'],
            'all_jobs_included': True,
            'double_count_treatment': 'deduplicate_or_flag',
            'outside_employed_universe': 'missing',
            'evidence_refs': ['e1'],
        }
        r = handler_result('njobs', 'job_count', {'njobs': [2, 3], 'lstatus': [1, 1]}, p=p,
                           ctx={'job_count_current_reference': True})
        maximum = finding(r, 'job_count_documented_maximum')
        # CHANGED (2026-10-02, lighter checks): a plausibility check is a
        # review with its count, never a fail. Owner, 2026-10-02: "It should
        # just show me the numbers rather than deny the coding proposal."
        self.assertEqual(maximum['status'], 'review')
        self.assertEqual(maximum['metrics']['affected_rows'], 1)
        self.assertEqual(maximum['metrics']['documented_maximum'], 2)


# ---------------------------------------------------------------------------
# The checks on distinct values (added 2026-11-20, faster checks)
# ---------------------------------------------------------------------------
#
# The checks now test each distinct value of a column one time. These tests
# keep a copy of the old row-by-row code and show that each flag and each
# count stays the same. The data is the INVENTED survey of 20 people of
# test_data_checks.py, and INVENTED blank and missing cases. Every value
# here is INVENTED.

import contextlib  # noqa: E402
from decimal import Decimal  # noqa: E402
from unittest import mock  # noqa: E402

import numpy as np  # noqa: E402

import specialized_checks  # noqa: E402
import test_data_checks as survey20  # noqa: E402

NAN = float('nan')


def old_type_domain(run, value_schema):
    """A copy of checker_layer._type_domain before the distinct values."""
    from jsonschema import Draft7Validator
    validator = Draft7Validator(value_schema)
    kind = checks._storage_kind(value_schema)
    bounds = checks.domain_range(value_schema)
    low = bounds.get('min') if bounds else None
    high = bounds.get('max') if bounds else None
    counts = dict.fromkeys(('type_rows', 'range_rows', 'codes_rows',
                            'whole_rows', 'format_rows'), 0)
    marks = run.directed_rows if run.parts else [False] * len(run.values)
    for value, mark in zip(run.values, marks):
        if checks.missing(value):
            continue
        value = checks._python_scalar(value)
        if (isinstance(value, checks.Real) and not isinstance(value, bool)
                and not math.isfinite(value)) \
                or kind == 'number' and not checks.numeric(value) \
                or kind == 'string' and not isinstance(value, str):
            counts['type_rows'] += 1
        elif mark or validator.is_valid(value):
            continue
        elif isinstance(value_schema.get('enum'), list):
            counts['codes_rows'] += 1
        elif checks.numeric(value) and (checks.numeric(low) and value < low
                                        or checks.numeric(high) and value > high):
            counts['range_rows'] += 1
        elif checks.numeric(value) and value != int(value):
            counts['whole_rows'] += 1
        else:
            counts['format_rows'] += 1
    bad = sum(counts.values())
    status = ('fail' if counts['type_rows'] else 'review') if bad else 'pass'
    metrics = {'affected_rows': bad,
               **{name: count for name, count in counts.items() if count}}
    if counts['range_rows']:
        metrics['range'] = bounds
    run.add('type_domain', status,
            'Nonmissing results checked against the variable contract.',
            **metrics)


def old_group_count(run, check, status):
    """A copy of specialized_checks._group_count before the distinct values."""
    code = checks.LSTATUS_GROUP_CODES[check]
    return sum(not checks.missing(v) and not checks.equal(s, code)
               for v, s in zip(run.values, status))


def old_source_flags(run, name, test):
    """The row-by-row form of Run.source_flags (Run.source_value)."""
    return [bool(test(run.source_value(name, row))) for row in range(run.n)]


def old_geography_code_coverage(run):
    """A copy of the count loop of specialized_checks._geography_code_coverage
    before the distinct values. It returns the count."""
    construction = run.proposal['construction']
    source = construction['source_id']
    codes = [code for row in construction.get('mapping') or []
             if isinstance(row, dict) for code in row.get('source_codes') or []]
    count = 0
    for row in range(run.n):
        if run.scope_states[row] is not True:
            continue
        value = run.source_value(source, row)
        if not checks.missing(value) and not specialized_checks._is(value, *codes):
            count += 1
    return count


@contextlib.contextmanager
def row_by_row():
    """Run the checks with the old row-by-row code."""
    with contextlib.ExitStack() as stack:
        for target, name, new in (
                (checks, '_numeric_array', lambda values: False),
                (checks, '_kinds', lambda values: None),
                (checks, '_distinct', lambda values: None),
                (checks, '_type_domain', old_type_domain),
                (checks.Run, 'source_flags', old_source_flags),
                (specialized_checks, '_group_count', old_group_count)):
            stack.enter_context(mock.patch.object(target, name, new))
        yield


def survey_columns():
    """The columns of the invented survey of 20 people."""
    return {'lstatus': survey20.LSTATUS, 'industrycat10': survey20.INDUSTRY,
            'whours': survey20.WHOURS, 'age': survey20.AGE, 'urban': survey20.URBAN,
            'q_work': survey20.Q_WORK, 'branch': survey20.BRANCH,
            'district': survey20.DISTRICT, 'remark': survey20.REMARK,
            'minlaborage': [15] * 20}


def value_cases():
    """Each column of the survey in four forms, and the blank and missing
    cases. Each value is INVENTED."""
    cases = []
    for name, values in survey_columns().items():
        cases.append((f'{name} list', list(values)))
        cases.append((f'{name} object array', np.array(values, dtype=object)))
        if all(isinstance(v, (int, float)) for v in values):
            array = np.array(values, dtype=float)
            cases.append((f'{name} float array', array))
            cases.append((f'{name} list of numpy floats', list(array)))
        cases.append((f'{name} pandas series', pd.Series(values, index=range(5, 25))))
    cases += [
        ('empty', []),
        ('all blank', [None] * 7),
        ('blank texts', ['', ' ', '\t', 'a', None, 'a ', '0']),
        ('missing kinds', [NAN, None, pd.NA, pd.NaT, np.nan, np.float64('nan'), float('nan')]),
        ('equal values of other types', [1, 1.0, True, np.int64(1), np.float64(1.0),
                                         np.bool_(True), '1', -0.0, 0.0, 0, False,
                                         np.int8(0), np.float32(1.5), np.str_('1'), None]),
        ('large and non-finite numbers', [float('inf'), -float('inf'), 2 ** 63, 2 ** 53 + 1,
                                          float(2 ** 53), 1e300, -1, 0.5, 200, 201]),
        ('values that keep the row loop', [Decimal('1.0'), Decimal('1.00'), Decimal('NaN'),
                                           [1], (1,), [1], None]),
        ('int array', np.array([1, 2, 2, 3, 1, 0, -5], dtype=np.int64)),
        ('bool array', np.array([True, False, True], dtype=bool)),
        ('float array with blanks', np.array([1.0, NAN, -0.0, 0.0, NAN, 2.5, np.inf])),
        ('text array', np.array(['a', '', ' ', 'b'])),
    ]
    return cases


TESTS = (
    ('missing', checks.missing),
    ('present', lambda v: not checks.missing(v)),
    ('numeric', checks.numeric),
    ('not 1', lambda v: not checks.missing(v) and not checks.equal(v, 1)),
    ('over 30', lambda v: checks.numeric(v) and v > 30),
    ('in codes', lambda v: checks._has(v, [1, 2, '1', None])),
)


class DistinctValueTests(unittest.TestCase):
    def test_counts_and_flags_equal_the_row_loop(self):
        for label, values in value_cases():
            for name, test in TESTS:
                with self.subTest(label=label, test=name):
                    flags = [bool(test(v)) for v in values]
                    self.assertEqual(flags, checks.value_flags(values, test))
                    self.assertEqual(sum(flags), checks.count_values(values, test))
                    self.assertIs(type(checks.count_values(values, test)), int)
            with self.subTest(label=label, test='missing_flags'):
                self.assertEqual([checks.missing(v) for v in values],
                                 checks.missing_flags(values))

    def test_pairs_equal_the_row_loop(self):
        cases = [values for _label, values in value_cases() if len(values) == 20]
        cases.append(np.array(survey20.AGE, dtype=float))
        cases.append(np.array([int(v) if v == v else 0 for v in survey20.AGE], dtype=np.int64))
        cases.append(np.array([v == 1 for v in survey20.LSTATUS], dtype=bool))
        for left in cases:
            for right in cases:
                old = [not checks.equal(a, b) for a, b in zip(left, right)]
                self.assertEqual(old, checks.unequal_rows(left, right))
                self.assertEqual(
                    [bool(checks.missing(a) or checks.numeric(a) and checks.numeric(b)
                          and a < b) for a, b in zip(left, right)],
                    checks.pair_flags(left, right, lambda a, b: checks.missing(a) or (
                        checks.numeric(a) and checks.numeric(b) and a < b)))
        short = [1, 2, None]
        self.assertEqual([False, False, False], checks.unequal_rows(short, short + [4]))
        self.assertEqual([False, True], checks.unequal_rows(
            np.array([1.0, NAN]), np.array([1, 2], dtype=np.int64)))

    def test_type_domain_equals_the_old_check(self):
        variables = [name for name in ('age', 'lstatus', 'urban', 'whours', 'industrycat10',
                                       'countrycode', 'weight', 'int_month', 'subnatid1',
                                       'hhid', 'year', 'industrycat_isic')
                     if checks.contract(name)]
        self.assertGreaterEqual(len(variables), 8)
        for variable in variables:
            schema = checks.contract(variable)['$defs']['value']
            for label, values in value_cases():
                for marked in (False, True):
                    with self.subTest(variable=variable, label=label, marked=marked):
                        reports = []
                        for check in (old_type_domain, checks._type_domain):
                            run = checks.Run(variable, {}, {variable: values}, {}, {})
                            if marked:
                                run.parts = ('/construction',)
                                run._directed_rows = [i % 3 == 0 for i in range(len(values))]
                            check(run, schema)
                            reports.append(run.findings)
                        self.assertEqual(reports[0], reports[1])

    def test_group_counts_equal_the_old_count(self):
        columns = survey_columns()
        for label, values in value_cases():
            if len(values) != 20:
                continue
            for check in checks.LSTATUS_GROUP_CODES:
                for status in (columns['lstatus'], np.array(columns['lstatus'], dtype=float),
                               columns['q_work']):
                    with self.subTest(label=label, check=check):
                        run = checks.Run('whours', {}, {'whours': values}, {}, {})
                        self.assertEqual(old_group_count(run, check, status),
                                         specialized_checks._group_count(run, check, status))

    def test_geography_count_equals_the_old_count(self):
        region = [1, 2, 3, 4, None, NAN, 9, 2, 1, '3', 3, 4, 1, 2, 9, 9, 2, None, 1, 4]
        p = {'variable': 'subnatid1',
             'sources': [{'id': 'region', 'kind': 'raw_answer', 'missing_codes': [9]}],
             'construction': {'strategy': 'recode_or_standardize', 'source_id': 'region',
                              'mapping': [{'source_codes': [1, 2]}, {'source_codes': [3]}]}}
        for column in (region, np.array([v if isinstance(v, int) else NAN
                                         for v in region], dtype=float)):
            for states in ([True] * 20, [i % 2 == 0 for i in range(20)],
                           [None, False, True, checks._NOT_APPLICABLE] * 5):
                with self.subTest(states=states[:4], kind=type(column).__name__):
                    run = checks.Run('subnatid1', {'region': column},
                                     {'region': column, 'subnatid1': [None] * 20}, p, {})
                    run.scope_states = states
                    expected = old_geography_code_coverage(run)
                    specialized_checks._geography_code_coverage(run)
                    found = finding({'findings': run.findings}, 'geography_code_coverage')
                    self.assertEqual(expected, found['metrics']['affected_rows'])
                    self.assertEqual(old_source_flags(run, 'region', checks.missing),
                                     run.source_flags('region', checks.missing))

    def test_reports_equal_the_row_by_row_reports(self):
        columns = survey_columns()
        routing = proposal('lstatus-routing')
        age = proposal()
        weights = [1.5, 0, -2, None, 2.25, NAN, 3, 3, 1, 1, 0.5, 2, 2, 2, 1, 1, 7, 7, 1, 1]
        months = [1, 2, 3, 12, 13, 0, None, 6.5, NAN, 5, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]
        before = {**columns, 'q1': columns['q_work'], 'q2': columns['lstatus'],
                  'raw_value': columns['age'], 'id': list(range(20))}
        cases = [
            ('lstatus', columns['lstatus'], routing, {}),
            ('lstatus', columns['lstatus'], routing,
             {'approved_columns': ['age', 'minlaborage'], 'row_keys': ['id']}),
            ('lstatus', columns['lstatus'], routing, OUTSIDE),
            ('age', columns['age'], age, {}),
            ('age', np.array(columns['age'], dtype=float), age, {'row_keys': ['id']}),
            ('whours', columns['whours'], None, {}),
            ('urban', columns['urban'], None, {}),
            ('industrycat10', columns['industrycat10'], None, {}),
            ('potential_lf', columns['q_work'], None, {}),
            ('empstat', columns['q_work'], None, {}),
            ('weight', weights, None, {}),
            ('int_month', months, None, {}),
            ('countrycode', columns['district'], None,
             {'metadata_expected': {'countrycode': 'North'}}),
            ('pid', columns['remark'], None, {'person_keys': ['hhid_key', 'pid_key']}),
            (sorted(checks.DEFERRED)[0], columns['branch'], None, {}),
        ]
        for variable, values, p, extras in cases:
            with self.subTest(variable=variable, extras=sorted(extras)):
                after = {**before, variable: values,
                         'hhid_key': [i // 4 for i in range(20)],
                         'pid_key': [i % 4 if i != 7 else None for i in range(20)]}
                reports = []
                for mode in (row_by_row, contextlib.nullcontext):
                    data_before = {k: v for k, v in before.items() if k != variable}
                    with mode():
                        reports.append(checks.check_result(
                            variable, data_before, after,
                            proposal=copy.deepcopy(p) if p else None,
                            context=context(20, **copy.deepcopy(extras))))
                self.assertEqual(reports[0], reports[1])
                self.assertEqual(20, reports[1]['rows'])


if __name__ == '__main__':
    unittest.main()
