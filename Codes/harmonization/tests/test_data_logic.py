"""Questionnaire logic and data logic for labor status.

Added (2026-09-29, data logic). The owner ruled that each labor-status route
keeps the printed chain of questions (questionnaire_when) apart from the
condition that runs on the data (when). A question that is missing from the
data never blocks the proposal. In the data logic a blank is its own value
(the Stata reading). Provided classifications are compared by code with the
result. The rows below are invented synthetic cases, not survey data.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import unittest

from jsonschema import ValidationError
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import checker_layer as checks  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_transport as transport  # noqa: E402
import schema_catalog as catalog  # noqa: E402
from test_checker_layer import context, finding  # noqa: E402
from test_schema_catalog import (  # noqa: E402
    lstatus_routing, questionnaire_logic, source,
)
from test_skip_aware_routes import (  # noqa: E402
    COLUMNS, eq, route, run_stata, skip_proposal, stata_assertions,
    stata_input, table_columns,
)
from test_template_adapter import render, todays_form  # noqa: E402


FLAGS = {'emp': 1, 'unemp': 2, 'olf': 3}


def with_unbound_question(p):
    """Add Q3, a printed question that the assembled data does not hold."""
    question = copy.deepcopy(p['questions'][0])
    question.update(id='Q3', printed_id='Q3', applies_if={'always': True},
                    text_en='Did you look for work in the last four weeks?')
    p['questions'].append(question)
    p['bindings'].append({
        'question_id': 'Q3', 'status': 'missing', 'source_ids': [],
        'code_map': [], 'explanation': 'The assembled data has no column for Q3.',
    })
    return p


def with_flags(p, *, aligned=True):
    """Add three provided flags with preserved names and a code alignment."""
    for source_id in FLAGS:
        p['sources'].append(source(source_id, 'provided_classification'))
    p['preserve_and_compare'] = {
        'provided_source_ids': list(FLAGS),
        'preserved_names': [{'source_id': source_id, 'name': 'lstatus_src_' + source_id}
                            for source_id in FLAGS],
        'comparison': 'requested',
        'reason': 'Compare the result with the provided flags by code.',
    }
    if aligned:
        p['preserve_and_compare']['code_alignment'] = [
            {'source_id': source_id, 'source_codes': [1], 'target': target}
            for source_id, target in FLAGS.items()]
    return p


def routes_proposal():
    p = lstatus_routing()
    p['status'] = 'proposed'
    p['limitations'] = []
    p['construction']['routes'] = [
        route(eq('Q1', 1), 1, 'Worked.'),
        route(eq('Q2', 1), 2, 'Searched and was available.'),
        route({'always': True}, 3, 'Every applicable test was negative.'),
    ]
    return p


def session(proposal, columns=('q1', 'q2')):
    return transport.ProposalDraftSession(
        expected_variable='lstatus',
        proposal_schema=transport.load_output_schema('lstatus'),
        available_columns=list(columns),
        expected_input_revision=proposal['input_revision'],
        expected_shared_payload_sha256=proposal['shared_payload_sha256'],
        expected_survey_id=proposal['survey_id'],
        expected_row_unit='person',
        questionnaire_documents={'synthetic-form': 1},
        require_questionnaire_evidence=True,
    )


def envelope(proposal):
    return {'variable': 'lstatus', 'proposal': proposal}


def repair(revision, patch):
    return {'variable': 'lstatus', 'base_revision': revision, 'patch': patch}


def checked(p, before, **extra):
    run = executor.execute_lstatus(p, before)
    report = checks.check_result('lstatus', before, run.result.after, proposal=p,
                                 context=context(len(run.result.after['lstatus']),
                                                 **extra))
    return run, report


class QuestionnaireWhenTests(unittest.TestCase):
    def test_a_labor_status_route_needs_its_questionnaire_logic(self):
        p = lstatus_routing()
        del p['construction']['routes'][0]['questionnaire_when']
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(p)

    def test_the_questionnaire_logic_takes_question_inputs_only(self):
        p = lstatus_routing()
        p['construction']['routes'][0]['questionnaire_when'] = {
            'input': {'source_id': 'q1'}, 'operator': 'eq', 'value': 1}
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(p)

    def test_an_unknown_question_is_refused_at_its_route(self):
        p = lstatus_routing()
        p['construction']['routes'][0]['questionnaire_when'] = eq('Q9', 1)
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(p)
        # CHANGED (2026-09-30, fix 4): the message names the question id.
        self.assertEqual('Questionnaire condition names an unknown question: Q9',
                         str(caught.exception))
        self.assertEqual(('/construction/routes/0/questionnaire_when', '/questions'),
                         caught.exception.locations)

    def test_an_unknown_question_in_a_data_condition_is_refused_at_its_route(self):
        p = lstatus_routing()
        p['construction']['routes'][0]['when'] = eq('Q9', 1)
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(p)
        # CHANGED (2026-09-30, fix 4): the message names the question id.
        self.assertEqual('Question input lacks evidence or binding: Q9',
                         str(caught.exception))
        self.assertEqual(('/construction/routes/0/when', '/questions'),
                         caught.exception.locations)

    def test_an_answer_code_must_be_printed_and_a_blank_test_passes(self):
        p = lstatus_routing()
        p['construction']['routes'][0]['questionnaire_when'] = eq('Q1', 7)
        with self.assertRaisesRegex(ValueError, 'Unknown questionnaire response code'):
            catalog.validate_proposal(p)
        p['construction']['routes'][0]['questionnaire_when'] = eq('Q1', None)
        catalog.validate_proposal(p)

    def test_the_questionnaire_logic_may_name_an_unbound_question(self):
        p = with_unbound_question(lstatus_routing())
        p['construction']['routes'][0]['questionnaire_when'] = {
            'all': [eq('Q1', 1), eq('Q3', 2), eq('Q2', 1)]}
        result = catalog.validate_proposal(p)
        self.assertEqual([], result['question_inputs_without_confirmed_bindings'])
        self.assertEqual([], result['unbound_question_locations'])

    def test_substitutes_name_known_questions_and_sources(self):
        p = with_flags(with_unbound_question(lstatus_routing()))
        p['sources'].append(source('q3_proxy'))
        item = p['construction']['routes'][0]
        cases = {
            'unknown question': ({'questions': ['Q9'], 'kind': 'proxy',
                                  'source_ids': ['q3_proxy'], 'reason': 'Proxy.'},
                                 'Substitution names an unknown question: Q9',
                                 '/questions'),
            'no provided source': ({'questions': ['Q3'], 'kind': 'provided',
                                    'source_ids': ['q3_proxy'], 'reason': 'Flag.'},
                                   'A provided substitution needs a '
                                   'provided-classification source', '/sources'),
        }
        for label, (substitute, message, other) in cases.items():
            with self.subTest(case=label):
                item['substitutes'] = [substitute]
                with self.assertRaises(catalog.ProposalReferenceError) as caught:
                    catalog.validate_proposal(p)
                self.assertEqual(message, str(caught.exception))
                self.assertEqual(('/construction/routes/0/substitutes/0', other),
                                 caught.exception.locations)
        item['substitutes'] = [{'questions': ['Q3'], 'kind': 'proxy',
                                'source_ids': ['missing_column'], 'reason': 'Proxy.'}]
        with self.assertRaisesRegex(ValueError, 'Unknown source list'):
            catalog.validate_proposal(p)

    def test_a_valid_proxy_and_a_valid_provided_substitute_pass(self):
        p = with_flags(with_unbound_question(lstatus_routing()))
        p['sources'].append(source('q3_proxy'))
        item = p['construction']['routes'][0]
        for substitute in (
                {'questions': ['Q3'], 'kind': 'proxy', 'source_ids': ['q3_proxy'],
                 'reason': 'The search column stands for Q3.'},
                {'questions': ['Q3'], 'kind': 'provided', 'source_ids': ['unemp'],
                 'reason': 'The NSO flag stands for Q3.'},
                {'questions': ['Q3'], 'kind': 'provided',
                 'source_ids': ['q3_proxy', 'unemp'],
                 'reason': 'A raw column and the NSO flag stand for Q3.'}):
            with self.subTest(substitute=substitute['source_ids']):
                item['substitutes'] = [substitute]
                catalog.validate_proposal(p)

    def test_other_structured_route_variables_keep_their_route_shape(self):
        # CHANGED (2026-10-04, routes for every category variable): this test
        # read school and asserted that it has no questionnaire_when, no
        # substitutes and no questionnaire_condition. school is a category
        # variable now, so it has the route shape of lstatus; only lstatus
        # keeps code_alignment. Owner, 2026-10-04: "ok so that should be
        # possible with any GLD variable.., to build with several
        # questions", then "yes do that". The old assertions now hold for
        # wage_no_compen, a structured route variable that is not a category
        # variable.
        category = transport.load_output_schema('school')
        self.assertIn('questionnaire_when', category['$defs']['route']['properties'])
        self.assertIn('questionnaire_condition', category['$defs'])
        self.assertNotIn('code_alignment',
                         category['properties']['preserve_and_compare']['properties'])
        # CHANGED (2026-10-05, the number routes): the assertions below read
        # ed_mod_age. They read wage_no_compen, whose routes have the route
        # shape of lstatus now (NUMBER_ROUTE_VARIABLES). ed_mod_age is a
        # structured route variable whose policy allows no routes. Owner,
        # 2026-10-05: "we should dadd that fo rall variables taht allow
        # multi_question_construction", and the choice "Two steps".
        schema = transport.load_output_schema('ed_mod_age')
        route_schema = schema['$defs']['route']
        self.assertNotIn('questionnaire_when', route_schema['properties'])
        self.assertNotIn('substitutes', route_schema['properties'])
        self.assertNotIn('questionnaire_condition', schema['$defs'])
        self.assertNotIn('code_alignment',
                         schema['properties']['preserve_and_compare']['properties'])
        lstatus = transport.load_output_schema('lstatus')
        self.assertEqual(['when', 'questionnaire_when', 'assign', 'evidence_refs',
                          'explanation'], lstatus['$defs']['route']['required'])
        self.assertEqual(schema['$defs']['condition'], lstatus['$defs']['condition'])

    def test_the_contract_states_the_owner_rules(self):
        path = catalog.ROOT / 'contract schema' / 'contract_lstatus.json'
        contract = json.loads(path.read_text(encoding='utf-8'))
        requirements = {item['id']: item for item in
                        contract['x-gld']['semantic_requirements']}
        for name in ('blank_reading', 'data_logic_order', 'provided_comparison'):
            with self.subTest(requirement=name):
                self.assertEqual('User decision', requirements[name]['source_heading'])
        self.assertNotIn('Keep unresolved cases missing unless', path.read_text())
        sources = json.loads((catalog.ROOT / 'schema-sources.json').read_text())
        _metadata, sections, _provenance = catalog.load_guidance('lstatus', sources)
        # CHANGED (2026-10-27, the card agent): the contract guidance is the
        # page sections with no line of GENERIC_GUIDANCE_LINES
        # (catalog.contract_guidance). It was the page sections. The page
        # keeps the two lines. Owner, 2026-10-26: "Yes please".
        self.assertEqual(catalog.contract_guidance(sections),
                         contract['x-gld']['guidance'])
        self.assertNotEqual(sections, contract['x-gld']['guidance'])
        self.assertNotIn('guidance_text_overrides', contract['x-gld'])


class BindingScopeTests(unittest.TestCase):
    def test_skip_rules_and_questionnaire_logic_may_name_a_missing_question(self):
        p = with_unbound_question(lstatus_routing())
        p['questions'][1]['applies_if'] = eq('Q3', 2)
        p['construction']['routes'][0]['questionnaire_when'] = {
            'all': [eq('Q1', 1), eq('Q3', 2), eq('Q2', 1)]}
        proposal, validation = session(p).submit(envelope(p))
        self.assertEqual(p, proposal)
        self.assertEqual([], validation['question_inputs_without_confirmed_bindings'])

    def test_a_data_condition_on_a_missing_question_asks_for_a_repair_there(self):
        p = with_unbound_question(lstatus_routing())
        p['construction']['routes'][0]['when'] = {'all': [eq('Q1', 1), eq('Q3', 1)]}
        p['scope']['applies_if'] = {'not': eq('Q3', 2)}
        draft = session(p)
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            draft.submit(envelope(p))
        self.assertEqual(('/bindings', '/construction/routes/0/when',
                          '/scope/applies_if'), caught.exception.locations)
        self.assertIn('without a matched binding: Q3.', str(caught.exception))
        self.assertIn('name it in substitutes', str(caught.exception))
        result = catalog.validate_proposal(p)
        self.assertEqual(['Q3'], result['question_inputs_without_confirmed_bindings'])
        self.assertEqual(['/construction/routes/0/when', '/scope/applies_if'],
                         result['unbound_question_locations'])

    def test_a_repair_with_a_provided_variable_at_the_route_is_accepted(self):
        p = with_unbound_question(lstatus_routing())
        p['construction']['routes'][0]['when'] = {'all': [eq('Q1', 1), eq('Q3', 1)]}
        draft = session(p, columns=('q1', 'q2', 'unemp'))
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            draft.submit(envelope(p))
        fixed = copy.deepcopy(p['construction']['routes'][0])
        fixed['when'] = {'all': [eq('Q1', 1), {'input': {'source_id': 'unemp'},
                                               'operator': 'eq', 'value': 1}]}
        fixed['questionnaire_when'] = {'all': [eq('Q1', 1), eq('Q3', 1)]}
        fixed['substitutes'] = [{'questions': ['Q3'], 'kind': 'provided',
                                 'source_ids': ['unemp'],
                                 'reason': 'Q3 is not in the assembled data.'}]
        proposal, validation = draft.repair(repair(caught.exception.base_revision, [
            {'op': 'add', 'path': '/sources/-',
             'value': source('unemp', 'provided_classification')},
            {'op': 'replace', 'path': '/construction/routes/0', 'value': fixed},
            {'op': 'replace', 'path': '/preserve_and_compare', 'value': {
                'provided_source_ids': ['unemp'],
                'preserved_names': [{'source_id': 'unemp',
                                     'name': 'lstatus_src_unemp'}],
                'comparison': 'requested',
                'reason': 'Compare the result with the provided flag.',
                'code_alignment': [{'source_id': 'unemp', 'source_codes': [1],
                                    'target': 2}]}},
        ]))
        self.assertTrue(validation['schema_valid'])
        self.assertEqual(fixed, proposal['construction']['routes'][0])

    def test_routes_on_provided_variables_need_no_matched_binding(self):
        p = with_flags(lstatus_routing())
        for binding in p['bindings']:
            binding.update(status='missing', source_ids=[], code_map=[])
        flag = {'input': {'source_id': 'emp'}, 'operator': 'eq', 'value': 1}
        p['construction']['routes'] = [
            route(flag, 1, 'The NSO employment flag.'),
            route({'always': True}, 3, 'The remainder.'),
        ]
        p['construction']['routes'][0]['questionnaire_when'] = eq('Q1', 1)
        p['construction']['routes'][0]['substitutes'] = [{
            'questions': ['Q1'], 'kind': 'provided', 'source_ids': ['emp'],
            'reason': 'Q1 is not in the assembled data.'}]
        _proposal, validation = session(
            p, columns=('q1', 'q2', *FLAGS)).submit(envelope(p))
        self.assertTrue(validation['schema_valid'])

    def test_an_unknown_code_in_the_questionnaire_logic_can_be_repaired(self):
        p = lstatus_routing()
        p['construction']['routes'][0]['questionnaire_when'] = eq('Q1', 98765)
        draft = session(p)
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            draft.submit(envelope(p))
        # CHANGED (2026-09-30, fix 4): the locations are the tested value and
        # the printed options of the question, and the message names Q1.
        self.assertEqual(('/construction/routes/0/questionnaire_when/value',
                          '/questions/0/options'), caught.exception.locations)
        self.assertIn('Unknown questionnaire response code in a condition on '
                      'question: Q1', str(caught.exception))
        self.assertNotIn('98765', str(caught.exception))
        _proposal, validation = draft.repair(repair(
            caught.exception.base_revision,
            [{'op': 'replace', 'path': '/construction/routes/0/questionnaire_when',
              'value': eq('Q1', 1)}]))
        self.assertTrue(validation['schema_valid'])

    def test_a_duplicate_source_gets_its_rule_and_location(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 1, "i
        # think we need to fix them". F1: a semantic rule error gives the
        # rule text and the real location, never "/" alone.
        p = lstatus_routing()
        p['sources'].append(copy.deepcopy(p['sources'][0]))
        draft = session(p)
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            draft.submit(envelope(p))
        # CHANGED (2026-09-30, fix 4): the location is the repeated id, and
        # the message names it.
        self.assertEqual(('/sources/2/id',), caught.exception.locations)
        self.assertIn('Duplicate id: q1', str(caught.exception))
        _proposal, validation = draft.repair(repair(
            caught.exception.base_revision,
            [{'op': 'remove', 'path': '/sources/2'}]))
        self.assertTrue(validation['schema_valid'])

    def test_the_message_shows_only_short_safe_question_ids(self):
        ids = [f'A{number}' for number in range(1, 14)] + ['bad id']
        self.assertEqual(', '.join(ids[:12]) + ' and 2 more',
                         transport._shown_question_ids(ids))
        self.assertEqual('1 more', transport._shown_question_ids(['x' * 40]))


class BlankReadingTests(unittest.TestCase):
    def test_the_operator_table_of_the_blank_reading(self):
        cases = [
            (('eq', None, 1), False), (('ne', None, 1), True),
            (('in', None, [1, 2]), False), (('not_in', None, [1, 2]), True),
            (('in', None, [1, None]), True), (('not_in', None, [1, None]), False),
            (('lt', None, 3), False), (('le', None, 3), False),
            (('gt', None, 3), False), (('ge', None, 3), False),
            (('contains_any', None, [1]), False), (('contains_all', None, [1]), False),
            (('eq', 1, 1), True), (('ne', 1, 1), False),
            (('eq', None, None), True), (('ne', None, None), False),
        ]
        for (operator, left, right), expected in cases:
            with self.subTest(operator=operator, left=left, right=right):
                self.assertIs(expected, checks.compare(operator, left, right))
        # An explicit blank test keeps its meaning.
        self.assertIs(True, checks.compare('eq', None, None, True))
        self.assertIs(False, checks.compare('eq', 2, None, True))
        self.assertIs(False, checks.compare('ne', None, None, True))
        self.assertIs(True, checks.compare('ne', 2, None, True))
        # A type fault stays unknown.
        self.assertIsNone(checks.compare('lt', 'text', 3))
        self.assertIsNone(checks.compare('contains_any', 1, [1]))

    def test_not_flips_a_blank_test(self):
        p = routes_proposal()
        interpreter = executor._Interpreter(p, {'q1': [None], 'q2': [None]}, {})
        run = checks.Run('lstatus', {'q1': [None], 'q2': [None]},
                         {'q1': [None], 'q2': [None], 'lstatus': [3]}, p, context(1))
        test = {'input': {'source_id': 'q1'}, 'operator': 'eq', 'value': 1}
        for evaluator in (interpreter, run):
            with self.subTest(evaluator=type(evaluator).__name__):
                self.assertIs(False, evaluator.condition(test, 0))
                self.assertIs(True, evaluator.condition({'not': test}, 0))

    def test_a_numpy_range_gives_a_python_bool_and_the_scope_works(self):
        result = checks.compare('ge', np.int64(10), 15)
        self.assertIs(False, result)
        self.assertIs(bool, type(checks.compare('lt', np.int64(10), 15)))
        p = routes_proposal()
        p['sources'].append(source('age'))
        p['scope']['applies_if'] = {'input': {'source_id': 'age'},
                                    'operator': 'ge', 'value': 15}
        before = {'age': np.array([30, 10, 40], dtype=np.int64),
                  'q1': np.array([1, 1, 2], dtype=np.int64),
                  'q2': np.array([2, 2, 1], dtype=np.int64)}
        run, report = checked(p, before)
        self.assertEqual([1, None, 2], run.result.after['lstatus'])
        self.assertEqual(1, run.display['out_of_scope_rows'])
        self.assertEqual(0, run.display['scope_unknown_rows'])
        self.assertEqual('pass', finding(report, 'universe')['status'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])
        self.assertEqual(2, finding(report, 'eligible_coverage')['metrics']['eligible_rows'])

    def test_a_later_route_fires_after_a_blank_in_all_three_readers(self):
        p = routes_proposal()
        before = {'q1': [None, 1, 2, None], 'q2': [1, None, 2, None]}
        run, report = checked(p, before)
        self.assertEqual([2, 1, 3, 3], run.result.after['lstatus'])
        self.assertEqual(0, run.display['unresolved_route_rows'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])
        # CHANGED (2026-10-02, lighter checks, verifier round 2): for the
        # trusted in-process executor of the run the checker report has no
        # route_states finding, because the checker does not walk the routes
        # a second time (approved plan of the lighter checks, owner: "Ok").
        # The checker's reader (checker_layer.Run) still reads the conditions
        # of the universe and the skip rules, so the test walks the routes
        # with it and compares its counts with the executor's. An outside
        # executor (context key outside_executor=True) keeps the walk, so the
        # test also asserts the route_states finding of 50e84e0 on that path.
        reader = checks.Run('lstatus', before, run.result.after, p, context(4))
        walked = checks.RouteDiagnostics(p['construction']['routes'], p['questions'])
        self.assertEqual([(1, 'assigned'), (0, 'assigned'), (2, 'assigned'),
                          (2, 'assigned')],
                         [walked.walk(reader, row) for row in range(4)])
        self.assertEqual(walked.counts, {name: run.display[name]
                                         for name in checks.ROUTE_STATE_COUNTS})
        _run, outside = checked(p, before, outside_executor=True)
        self.assertEqual('pass', finding(outside, 'mapping')['status'])
        self.assertEqual(finding(outside, 'route_states')['metrics'],
                         {name: run.display[name] for name in checks.ROUTE_STATE_COUNTS})
        diagnostics = checks.RouteDiagnostics(p['construction']['routes'],
                                              p['questions'])
        interpreter = executor._Interpreter(p, before, {})
        self.assertEqual([(1, 'assigned'), (0, 'assigned'), (2, 'assigned'),
                          (2, 'assigned')],
                         [diagnostics.walk(interpreter, row) for row in range(4)])

    def test_only_an_unresolved_condition_or_an_unknown_column_stays_unknown(self):
        p = with_unbound_question(routes_proposal())
        routes = p['construction']['routes']
        routes[0]['when'] = {'any': [eq('Q1', 1),
                                     {'unresolved': True, 'reason': 'Not printed.'}]}
        routes[1]['when'] = eq('Q3', 1)
        before = {'q1': [1, 2, None], 'q2': [2, 2, 2]}
        run, report = checked(p, before)
        # Row 1 is employed. Row 2 and row 3 stop at the unresolved route 1.
        self.assertEqual([1, None, None], run.result.after['lstatus'])
        self.assertEqual(2, run.display['unresolved_route_rows'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])
        routes[0]['when'] = eq('Q1', 1)
        run, report = checked(p, before)
        # Route 2 reads Q3, which has no matched binding: an unknown column.
        self.assertEqual([1, None, None], run.result.after['lstatus'])
        self.assertEqual(2, run.display['unresolved_route_rows'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])

    def test_a_skip_rule_on_an_unbound_question_is_ignored_by_the_data_logic(self):
        p = with_unbound_question(routes_proposal())
        p['questions'][1]['applies_if'] = eq('Q3', 1)
        before = {'q1': [2, 2], 'q2': [1, 2]}
        run, report = checked(p, before)
        self.assertEqual([2, 3], run.result.after['lstatus'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])
        self.assertTrue(all(item['status'] == 'pass' for item in report['findings']
                            if item['check'] == 'question_universe'))
        block = render(p, column_types={'q1': 'numeric', 'q2': 'numeric'})
        self.assertNotIn('tempvar gld_asked', block)
        if os.environ.get('GLD_STATA_EXE'):
            run_stata(self, stata_input(before, 2) + block, stata_assertions([2, 3]))

    def test_a_stored_answer_after_a_blank_filter_question_gives_one_review_line(self):
        # Section 5 risk 7 of the plan: the blank reading makes the follow-up
        # question "not asked", so its stored answer is outside the universe.
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 1, "i
        # think we need to fix them". F14: a stored answer outside a
        # resolvable skip rule gives one review line with the count and the
        # question id. It never fails the result.
        p = skip_proposal()
        row = ('work blank, has a job', (None, 1, None, None, None), 3, set())
        before = table_columns([row])
        run, report = checked(p, before)
        self.assertEqual([3], run.result.after['lstatus'])
        hasjob = next(item for item in report['findings']
                      if item['check'] == 'question_universe'
                      and item['metrics'].get('question_id') == 'HASJOB')
        self.assertEqual('review', hasjob['status'])
        self.assertEqual(1, hasjob['metrics']['affected_rows'])
        self.assertIn('HASJOB', hasjob['message'])
        self.assertNotEqual('fail', report['status'])

    def test_a_null_in_a_source_list_renders_no_missing_value_term(self):
        p = routes_proposal()
        p['sources'].append(source('status_text'))
        p['construction']['routes'][0]['when'] = {
            'input': {'source_id': 'status_text'}, 'operator': 'in',
            'value': ['A', None]}
        p['construction']['routes'][0]['questionnaire_when'] = questionnaire_logic(
            eq('Q1', 1))
        before = {'status_text': ['A', '', 'B'], 'q1': [2, 2, 2], 'q2': [2, 2, 2]}
        run, _report = checked(p, before)
        self.assertEqual([1, 1, 3], run.result.after['lstatus'])
        # CHANGED (2026-09-29, card): the owner asked, "I want to see that
        # route result and people table in the powershell console, along
        # with the exact do file code that you had there".
        # C3: a decidable proposal gets the readable form. No
        # "status_text == ." term reaches the string column in either form.
        # The readable form holds "lstatus == .", so the test names the
        # column.
        types = {'status_text': 'string', 'q1': 'numeric', 'q2': 'numeric'}
        block = render(p, column_types=types)
        self.assertNotIn('status_text == .', block)
        self.assertIn('(status_text == "A" | missing(status_text))', block)
        today = render(todays_form(copy.deepcopy(p)), column_types=types)
        self.assertNotIn('status_text == .', today)
        self.assertIn('cond((!missing(status_text)), ((status_text == "A")), 1)', today)
        if os.environ.get('GLD_STATA_EXE'):
            setup = ('input str5 status_text q1 q2\n"A" 2 2\n"" 2 2\n"B" 2 2\nend\n'
                     'generate age = 30\ngenerate minlaborage = 15\n')
            run_stata(self, setup + block, stata_assertions([1, 1, 3]))

    @unittest.skipUnless(os.environ.get('GLD_STATA_EXE'),
                         'GLD_STATA_EXE is not configured')
    def test_the_stata_block_agrees_with_the_executor_on_blank_answers(self):
        p = routes_proposal()
        before = {'q1': [None, 1, 2, None, 7], 'q2': [1, None, 2, None, 1]}
        run, _report = checked(p, before)
        self.assertEqual([2, 1, 3, 3, 2], run.result.after['lstatus'])
        block = render(p, column_types={'q1': 'numeric', 'q2': 'numeric'})
        run_stata(self, stata_input(before, 5) + block,
                  stata_assertions(run.result.after['lstatus']))


class ProvidedComparisonTests(unittest.TestCase):
    @staticmethod
    def rows(disagreements=0):
        """Employed, unemployed, outside and out-of-scope rows that agree,
        then rows that the result calls employed and the flags unemployed."""
        employed = [(30, 1, 2, 1, 0, 0)] * 4
        unemployed = [(30, 2, 1, 0, 1, 0)] * 3
        outside = [(30, 2, 2, 0, 0, 1)] * 2
        young = [(10, 1, 1, 0, 0, 0)]
        wrong = [(30, 1, 2, 0, 1, 0)] * disagreements
        table = employed + unemployed + outside + young + wrong
        names = ('age', 'q1', 'q2', 'emp', 'unemp', 'olf')
        return {name: [row[index] for row in table] for index, name in enumerate(names)}

    @staticmethod
    def proposal(**options):
        p = with_flags(routes_proposal(), **options)
        p['sources'].append(source('age'))
        p['scope']['applies_if'] = {'input': {'source_id': 'age'},
                                    'operator': 'ge', 'value': 15}
        return p

    def comparison(self, report):
        found = [item for item in report['findings']
                 if item['check'] == 'provided_comparison']
        self.assertEqual(1, len(found))
        return found[0]

    def test_three_aligned_flags_agree_with_the_result(self):
        _run, report = checked(self.proposal(), self.rows())
        result = self.comparison(report)
        self.assertEqual('pass', result['status'])
        metrics = result['metrics']
        self.assertEqual(list(FLAGS), metrics['sources'])
        self.assertEqual({name: 'proposal' for name in FLAGS},
                         metrics['alignment_origin'])
        # CHANGED (2026-10-04, lstatus fix A3, F21): the counts are (9, 9,
        # 0, 0), and they were (10, 10, 0, 0). The comparison counts only the
        # people inside the universe (CARD-RULES section 1, rule 1), and the
        # young row (age 10) is outside the universe age >= 15. The crosstab
        # cell "missing"/"missing" of 1 row was that row, so it is gone. The
        # other direction (every row with no scope state) is in
        # test_lstatus_fix.TheCardTests. Owner, 2026-10-04: "yes" to "card
        # fixes now".
        self.assertEqual((9, 9, 0, 0), (metrics['compared_rows'], metrics['agree_rows'],
                                        metrics['disagree_rows'], metrics['conflict_rows']))
        self.assertEqual({'employed': 0, 'unemployed': 0, 'outside': 0, 'missing': 0},
                         metrics['disagreements_by_group'])
        self.assertNotIn({'result': 'missing', 'provided': 'missing', 'rows': 1},
                         metrics['crosstab'])
        self.assertEqual(10, metrics['maximum_disagreements_per_group'])

    def test_more_than_ten_disagreements_in_a_group_are_a_review(self):
        # CHANGED (2026-10-02, lighter checks): more than 10 disagreements in
        # a group are a review with the counts of each group, never a fail,
        # so the automatic paid revision does not start on this check.
        # Owner, 2026-10-02: "It should just show me the numbers rather than
        # deny the coding proposal." The name said "fail"; it says "are a
        # review" now. Both directions and the counts are still checked.
        _run, report = checked(self.proposal(), self.rows(10))
        passing = self.comparison(report)
        self.assertEqual('pass', passing['status'])
        self.assertEqual(10, passing['metrics']['disagreements_by_group']['employed'])
        _run, report = checked(self.proposal(), self.rows(11))
        flagged = self.comparison(report)
        self.assertEqual('review', flagged['status'])
        self.assertEqual({'employed': 11, 'unemployed': 0, 'outside': 0, 'missing': 0},
                         flagged['metrics']['disagreements_by_group'])
        self.assertIn({'result': 'employed', 'provided': 'unemployed', 'rows': 11},
                      flagged['metrics']['crosstab'])
        self.assertEqual('review', report['status'])

    def test_two_flags_on_one_row_are_a_conflict(self):
        rows = self.rows()
        rows['olf'][0] = 1
        _run, report = checked(self.proposal(), rows)
        metrics = self.comparison(report)['metrics']
        self.assertEqual(1, metrics['conflict_rows'])
        self.assertEqual(1, metrics['disagreements_by_group']['employed'])
        self.assertIn({'result': 'employed', 'provided': 'conflict', 'rows': 1},
                      metrics['crosstab'])

    def test_no_alignment_gives_one_review_finding_without_counts(self):
        _run, report = checked(self.proposal(aligned=False), self.rows())
        result = self.comparison(report)
        self.assertEqual('review', result['status'])
        self.assertEqual('The comparison with the provided variables needs a code '
                         'alignment.', result['message'])
        self.assertEqual({'sources': list(FLAGS)}, result['metrics'])

    def test_a_reviewed_map_overrides_the_proposal_alignment(self):
        maps = {'emp': [{'source_codes': [1], 'target': 3}]}
        _run, report = checked(self.proposal(), self.rows(), comparison_maps=maps)
        metrics = self.comparison(report)['metrics']
        self.assertEqual({'emp': 'reviewed', 'unemp': 'proposal', 'olf': 'proposal'},
                         metrics['alignment_origin'])
        self.assertEqual(4, metrics['disagreements_by_group']['employed'])

    def test_a_bad_code_alignment_is_refused(self):
        p = self.proposal()
        p['preserve_and_compare']['code_alignment'].append(
            {'source_id': 'emp', 'source_codes': [1.0], 'target': 2})
        with self.assertRaises(catalog.ProposalReferenceError) as caught:
            catalog.validate_proposal(p)
        # CHANGED (2026-09-30, fix 4): the location is the repeated code
        # list, and the message names the source.
        self.assertEqual(('/preserve_and_compare/code_alignment/3/source_codes',),
                         caught.exception.locations)
        self.assertIn('Code alignment gives one stored code twice for one source: emp',
                      str(caught.exception))
        p = self.proposal()
        p['preserve_and_compare']['code_alignment'].append(
            {'source_id': 'q1', 'source_codes': [1], 'target': 1})
        with self.assertRaisesRegex(catalog.ProposalReferenceError,
                                    'Code alignment names a source outside'):
            catalog.validate_proposal(p)

    def test_the_metrics_hold_counts_and_names_only(self):
        _run, report = checked(self.proposal(), self.rows(11))
        metrics = self.comparison(report)['metrics']
        self.assertEqual({'sources', 'alignment_origin', 'compared_rows', 'agree_rows',
                          'disagree_rows', 'disagreements_by_group', 'conflict_rows',
                          'crosstab', 'maximum_disagreements_per_group'}, set(metrics))
        for cell in metrics['crosstab']:
            self.assertEqual({'result', 'provided', 'rows'}, set(cell))
            self.assertIsInstance(cell['rows'], int)


if __name__ == '__main__':
    unittest.main()
