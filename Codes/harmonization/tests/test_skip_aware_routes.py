"""Skip-aware routes and partial constructions for lstatus.

One shared table of synthetic rows runs through the executor, the checker and,
when GLD_STATA_EXE is set, the rendered Stata block. All three must give the
same result for the same rows. No model call, no survey file.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import checker_layer as checks  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_runtime  # noqa: E402
import specialized_checks  # noqa: E402
from test_checker_layer import (  # noqa: E402
    SURVEY_ID, approved_dependency, context, finding, proposal,
)
from test_schema_catalog import questionnaire_logic  # noqa: E402
from test_template_adapter import render  # noqa: E402
import template_adapter as adapter  # noqa: E402


COLUMNS = ('work', 'hasjob', 'absent', 'search', 'avail')
QUESTION_COLUMNS = {
    'WORK': 'work', 'HASJOB': 'hasjob', 'ABSENT': 'absent',
    'SEARCH': 'search', 'AVAIL': 'avail',
}
N = None

# The shared table. The rows are invented synthetic cases, not survey data.
# Each row gives the five answers, the expected lstatus, and the route-state
# names that the row adds to the diagnostic counts.
TABLE = [
    ('employed, search questions not asked', (1, N, N, N, N), 1,
     {'structural_skip_rows'}),
    ('temporarily absent, search not asked', (2, 1, 1, N, N), 1, set()),
    ('routed past absence, searched and available', (2, 2, N, 1, 1), 2,
     {'structural_skip_rows', 'later_route_rows'}),
    ('routed past absence, did not search', (2, 2, N, 2, N), 3,
     {'structural_skip_rows', 'later_route_rows'}),
    ('availability not asked after no search', (2, 1, 2, 2, N), 3,
     {'structural_skip_rows'}),
    # CHANGED (2026-09-29, data logic): the owner ruled that in the data
    # logic a blank is its own value (the Stata reading), so a blank answer
    # makes a test for a listed answer false and never stops the route walk.
    # The last three rows changed. Before, each stayed missing with an
    # unresolved route. A blank absence answer now lets route 2 give 2. A
    # blank availability answer makes route 2 false, and route 3 gives 3.
    # A blank work answer skips the follow-up questions, and route 3 gives 3.
    ('asked about absence, no answer', (2, 1, N, 1, 1), 2,
     {'applicable_missing_rows'}),
    ('asked about availability, no answer', (2, 2, N, 1, N), 3,
     {'structural_skip_rows', 'applicable_missing_rows', 'later_route_rows'}),
    ('no answer to the work question', (N, N, N, N, N), 3,
     {'applicable_missing_rows', 'structural_skip_rows', 'later_route_rows'}),
]


def expected_counts(table=TABLE):
    counts = dict.fromkeys(checks.ROUTE_STATE_COUNTS, 0)
    for _, _, _, names in table:
        for name in names:
            counts[name] += 1
    return counts


def eq(question_id, value):
    return {'input': {'question_id': question_id}, 'operator': 'eq',
            'value': value}


def question(question_id, applies_if):
    return {
        'id': question_id, 'document_id': 'synthetic-form',
        'printed_id': question_id, 'page': 1,
        'text_en': 'Synthetic question ' + question_id,
        'wording': 'original_english', 'response_type': 'single_choice',
        'options': [{'code': 1, 'text_en': 'Yes'}, {'code': 2, 'text_en': 'No'}],
        'universe': None, 'routing': None, 'applies_if': applies_if,
        'reference_period': None, 'evidence_refs': ['e1'],
    }


def route(condition, value, explanation):
    # D1: every lstatus route carries its questionnaire logic.
    return {'when': condition, 'questionnaire_when': questionnaire_logic(condition),
            'assign': {'variable': 'lstatus', 'value': value},
            'evidence_refs': ['e1'], 'explanation': explanation}


def skip_proposal(questions=('WORK', 'HASJOB', 'ABSENT', 'SEARCH', 'AVAIL')):
    """Work, temporary absence, search and availability with printed skips."""
    p = proposal('lstatus-routing')
    p['status'] = 'proposed'
    p['limitations'] = []
    applies = {
        'WORK': {'always': True},
        'HASJOB': eq('WORK', 2),
        'ABSENT': {'all': [eq('WORK', 2), eq('HASJOB', 1)]},
        # The natural form of the printed skip: search is asked of people
        # who did not work and were not temporarily absent.
        'SEARCH': {'all': [eq('WORK', 2), {'not': eq('ABSENT', 1)}]},
        'AVAIL': eq('SEARCH', 1),
    }
    p['sources'] = [{'id': QUESTION_COLUMNS[qid], 'kind': 'raw_answer',
                     'missing_codes': []} for qid in questions]
    p['questions'] = [question(qid, applies[qid]) for qid in questions]
    p['bindings'] = [{
        'question_id': qid, 'status': 'matched',
        'source_ids': [QUESTION_COLUMNS[qid]],
        'code_map': [{'question_code': code, 'source_id': QUESTION_COLUMNS[qid],
                      'stored_codes': [code]} for code in (1, 2)],
        'explanation': 'Synthetic direct response binding.',
    } for qid in questions]
    p['construction']['routes'] = [
        route({'any': [eq('WORK', 1), eq('ABSENT', 1)]}, 1,
              'Worked or was temporarily absent from a job.'),
        route({'all': [eq('SEARCH', 1), eq('AVAIL', 1)]}, 2,
              'Searched for work and was available.'),
        route({'always': True}, 3, 'Every applicable test was negative.'),
    ]
    return p


def partial_proposal():
    """Availability is not in the dataset, so searchers stay unresolved."""
    p = skip_proposal(('WORK', 'HASJOB', 'ABSENT', 'SEARCH'))
    p['status'] = 'partial'
    p['limitations'] = [{
        'affected_refs': ['SEARCH'],
        'issue': 'Availability is not in the assembled dataset.',
        'needed_evidence': 'An availability column or a documented rule.',
    }]
    p['construction']['routes'][1]['when'] = {'all': [
        eq('SEARCH', 1),
        {'unresolved': True, 'reason': 'Availability is not in the dataset.'},
    ]}
    # D1: every lstatus route carries its questionnaire logic.
    p['construction']['routes'][1]['questionnaire_when'] = questionnaire_logic(
        p['construction']['routes'][1]['when'])
    return p


def table_columns(table=TABLE, names=COLUMNS):
    return {name: [row[1][COLUMNS.index(name)] for row in table] for name in names}


def check(p, before, values, **extra):
    return checks.check_result(
        'lstatus', before, {**before, 'lstatus': values}, proposal=p,
        context=context(len(values), **extra))


def run_stata(test, setup_and_block, assertions):
    text = ('clear all\nset more off\n' + setup_and_block + assertions
            + 'display "SKIP_TABLE_PASSED"\n')
    with tempfile.TemporaryDirectory(prefix='gld-skip-') as directory:
        folder = Path(directory)
        (folder / 'skip.do').write_text(text, encoding='utf-8')
        subprocess.run([os.environ['GLD_STATA_EXE'], '-b', 'do', 'skip.do'],
                       cwd=folder, check=True, timeout=60, capture_output=True)
        log = folder / 'skip.log'
        deadline = time.monotonic() + 15
        output = ''
        while time.monotonic() < deadline:
            if log.exists():
                output = log.read_text(errors='replace')
                if '\nSKIP_TABLE_PASSED\n' in output or 'end of do-file' in output:
                    break
            time.sleep(.1)
    test.assertIn('\nSKIP_TABLE_PASSED\n', output, output[-6000:])


def stata_input(columns, row_count):
    names = list(columns)
    lines = ['input ' + ' '.join(names)]
    for row in range(row_count):
        lines.append(' '.join('.' if columns[name][row] is None
                              else str(columns[name][row]) for name in names))
    # The template block ends with the labor-age rule, which reads both
    # columns. Every synthetic row is above the minimum age.
    return ('\n'.join(lines) + '\nend\n'
            'generate age = 30\ngenerate minlaborage = 15\n')


def stata_assertions(expected):
    lines = []
    for row, value in enumerate(expected, start=1):
        lines.append(f'assert missing(lstatus) in {row}' if value is None
                     else f'assert lstatus == {value} in {row}')
    return '\n'.join(lines) + '\n'


PARTIAL_SENTENCE = (
    'A limitation does not by itself justify an unresolved proposal. First '
    'construct every independently supported route and quantify the unresolved '
    'remainder.'
)


class PromptTests(unittest.TestCase):
    def test_both_specialist_prompts_carry_the_partial_sentence(self):
        for name in ('lstatus-specialist.md', 'variable-specialist.md'):
            with self.subTest(prompt=name):
                text = (HERE.parent / 'prompts' / name).read_text(encoding='utf-8')
                self.assertIn(PARTIAL_SENTENCE, ' '.join(text.split()))


class SharedTableTests(unittest.TestCase):
    def test_the_proposal_is_schema_valid(self):
        checks.schema_catalog.validate_proposal(
            skip_proposal(), available_columns=set(COLUMNS))
        checks.schema_catalog.validate_proposal(
            partial_proposal(), available_columns=set(COLUMNS) - {'avail'})

    def test_executor_and_checker_give_the_same_result_for_each_row(self):
        p = skip_proposal()
        before = table_columns()
        run = executor.execute_lstatus(p, before)
        expected = [row[2] for row in TABLE]

        for (label, _, value, _), actual in zip(TABLE, run.result.after['lstatus']):
            with self.subTest(row=label):
                self.assertEqual(value, actual)

        report = check(p, before, run.result.after['lstatus'])
        # The checker walks the routes on its own and expects the same output.
        self.assertEqual('pass', finding(report, 'mapping')['status'])
        self.assertEqual(expected, run.result.after['lstatus'])
        states = finding(report, 'route_states')['metrics']
        self.assertEqual(expected_counts(), states)
        display = {name: run.display[name] for name in checks.ROUTE_STATE_COUNTS}
        self.assertEqual(expected_counts(), display)
        # Every stored search answer is inside the question universe.
        self.assertTrue(all(item['status'] == 'pass' for item in report['findings']
                            if item['check'] == 'question_universe'))
        self.assertNotEqual('fail', report['status'])
        self.assertNotEqual('blocked', report['status'])

    def test_each_row_alone_gives_the_same_result_and_counts(self):
        p = skip_proposal()
        for label, answers, value, names in TABLE:
            with self.subTest(row=label):
                before = table_columns([(label, answers, value, names)])
                run = executor.execute_lstatus(p, before)
                self.assertEqual([value], run.result.after['lstatus'])
                report = check(p, before, run.result.after['lstatus'])
                self.assertEqual('pass', finding(report, 'mapping')['status'])
                wanted = expected_counts([(label, answers, value, names)])
                self.assertEqual(wanted, finding(report, 'route_states')['metrics'])
                self.assertEqual(wanted, {name: run.display[name]
                                          for name in checks.ROUTE_STATE_COUNTS})

    def test_a_wrong_output_on_any_table_row_fails_the_checker(self):
        p = skip_proposal()
        before = table_columns()
        correct = [row[2] for row in TABLE]
        for index, (label, _, value, _) in enumerate(TABLE):
            for wrong in ({1, 2, 3, None} - {value}):
                with self.subTest(row=label, wrong=wrong):
                    values = list(correct)
                    values[index] = wrong
                    report = check(p, before, values)
                    mapping = finding(report, 'mapping')
                    self.assertEqual('fail', mapping['status'])
                    self.assertEqual(1, mapping['metrics']['affected_rows'])

    def test_the_runtime_boundary_connects_the_same_table(self):
        p = skip_proposal()
        before = table_columns()
        runtime_executor = executor.LstatusRuntimeExecutor(p, before)
        checked = proposal_runtime.run_submission(
            {'variable': 'lstatus', 'proposal': p},
            expected_variable='lstatus', before=before,
            available_columns=set(before), expected_survey_id=p['survey_id'],
            expected_row_unit='person', expected_input_revision=p['input_revision'],
            expected_shared_payload_sha256=p['shared_payload_sha256'],
            proposal_schema=proposal_runtime.proposal_transport.load_output_schema(
                'lstatus'),
            approved_dependencies={},
            questionnaire_documents={'synthetic-form': 1},
            checker_context={
                'actual_revision': copy.deepcopy(p['input_revision']),
                'row_ids_before': list(range(len(TABLE))),
                'row_ids_after': list(range(len(TABLE))),
            },
            executor=runtime_executor,
            column_types={name: 'numeric' for name in COLUMNS},
        )
        findings = {item['check']: item for item in checked.report['findings']}
        self.assertEqual('pass', findings['mapping']['status'])
        self.assertEqual([row[2] for row in TABLE],
                         checked.execution.after['lstatus'])
        self.assertEqual(expected_counts(), findings['route_states']['metrics'])
        self.assertIn('replace `gld_result', checked.prepared.rendered_block)

    def test_the_stata_compiler_uses_the_absent_answer_only_in_applies_if(self):
        p = skip_proposal()
        order = {name: index for index, name in
                 enumerate(adapter.Template.from_path().blocks)}
        compiler = adapter._Compiler(
            p, available_columns=frozenset(COLUMNS), template_order=order,
            approved_dependency_revisions={},
            column_types={name: 'numeric' for name in COLUMNS})
        tail = '), 0, -1), {}, .))'
        self.assertTrue(compiler.condition(eq('ABSENT', 1)).endswith(tail.format(-1)))
        self.assertTrue(compiler.condition(eq('ABSENT', 1), applicability=True)
                        .endswith(tail.format(0)))
        ne = {'input': {'question_id': 'ABSENT'}, 'operator': 'ne', 'value': 1}
        self.assertTrue(compiler.condition(ne).endswith(tail.format(-1)))
        self.assertTrue(compiler.condition(ne, applicability=True)
                        .endswith(tail.format(1)))

    def test_the_stata_block_computes_each_question_state_once(self):
        # Before this change, the block inlined each applies_if chain into
        # every test and wrapped missing() in missing(). Stata refused both.
        block = render(skip_proposal(),
                       column_types={name: 'numeric' for name in COLUMNS})
        # WORK is always asked. The four other questions get one state each.
        self.assertEqual(4, block.count('tempvar gld_asked'))
        self.assertNotIn('missing(cond(', block)
        self.assertNotIn('missing((', block)
        self.assertLess(max(len(line) for line in block.splitlines()), 4000)
        # The route temporaries keep their earlier names.
        self.assertIn('tempvar gld_route3', block)

    @unittest.skipUnless(os.environ.get('GLD_STATA_EXE'),
                         'GLD_STATA_EXE is not configured')
    def test_the_rendered_stata_block_gives_the_same_table(self):
        p = skip_proposal()
        columns = table_columns()
        block = render(p, column_types={name: 'numeric' for name in COLUMNS})
        expected = [row[2] for row in TABLE]
        run_stata(self, stata_input(columns, len(TABLE)) + block,
                  stata_assertions(expected))


class ApplicabilityTests(unittest.TestCase):
    def test_absent_answer_gives_the_no_answer_value_for_each_operator(self):
        cases = [
            ({'operator': 'eq', 'value': 1}, False),
            ({'operator': 'ne', 'value': 1}, True),
            ({'operator': 'in', 'value': [1, 2]}, False),
            ({'operator': 'not_in', 'value': [1, 2]}, True),
            ({'operator': 'eq', 'value': None}, True),
            ({'operator': 'ne', 'value': None}, False),
            ({'operator': 'lt', 'value': 3}, False),
            ({'operator': 'ge', 'value': 3}, False),
            ({'operator': 'contains_any', 'value': [1]}, False),
            ({'operator': 'contains_all', 'value': [1]}, False),
        ]
        for condition, value in cases:
            with self.subTest(condition=condition):
                self.assertIs(value, checks.absent_answer(condition))

    def test_a_question_after_a_skipped_question_is_asked(self):
        p = skip_proposal()
        # Routed past absence, then asked about search.
        before = table_columns([TABLE[2]])
        interpreter = executor._Interpreter(p, before, {})
        run = checks.Run('lstatus', before, {**before, 'lstatus': [2]}, p,
                         context(1))
        search = next(q for q in p['questions'] if q['id'] == 'SEARCH')
        for evaluator in (interpreter, run):
            with self.subTest(evaluator=type(evaluator).__name__):
                self.assertEqual('structural_skip', checks.question_state(
                    evaluator, next(q for q in p['questions'] if q['id'] == 'ABSENT'), 0))
                self.assertEqual('answered', checks.question_state(evaluator, search, 0))

    def test_a_route_that_tests_a_skipped_question_stays_not_applicable(self):
        p = skip_proposal()
        before = table_columns([TABLE[2]])
        interpreter = executor._Interpreter(p, before, {})
        run = checks.Run('lstatus', before, {**before, 'lstatus': [2]}, p,
                         context(1))
        first_route = p['construction']['routes'][0]['when']
        for evaluator in (interpreter, run):
            with self.subTest(evaluator=type(evaluator).__name__):
                self.assertIs(checks.NOT_APPLICABLE,
                              evaluator.condition(first_route, 0))
                self.assertIs(checks.NOT_APPLICABLE,
                              evaluator.condition({'not': first_route}, 0))

    def test_the_row_memo_gives_the_same_value_as_a_fresh_evaluation(self):
        # The memo keeps only top-level values. A cycle between two questions
        # must give the same values in any order of evaluation.
        cyclic = skip_proposal()
        for item in cyclic['questions']:
            if item['id'] == 'WORK':
                item['applies_if'] = {'any': [eq('AVAIL', 1), {'always': True}]}
        for p in (skip_proposal(), cyclic):
            before = table_columns()
            ids = [item['id'] for item in p['questions']]
            for order in (ids, list(reversed(ids))):
                interpreter = executor._Interpreter(p, before, {})
                run = checks.Run('lstatus', before, {**before, 'lstatus': [N] * len(TABLE)},
                                 p, context(len(TABLE)))
                for evaluator in (interpreter, run):
                    for row in range(len(TABLE)):
                        for qid in order:
                            with self.subTest(evaluator=type(evaluator).__name__,
                                              row=row, question=qid):
                                remembered = evaluator.input_value({'question_id': qid}, row)
                                fresh = evaluator._question_value(qid, row)
                                self.assertIs(type(remembered), type(fresh))
                                if remembered not in (checks.UNKNOWN, checks.NOT_APPLICABLE):
                                    self.assertEqual(remembered, fresh)
                                else:
                                    self.assertIs(remembered, fresh)

    def test_alternate_forms_still_fall_through_without_positive_evidence(self):
        # The earlier not-applicable rule for alternate forms stays. A route
        # of the form not(skipped question) never classifies a row.
        p = skip_proposal()
        p['construction']['routes'].insert(0, route(
            {'not': eq('ABSENT', 1)}, 1, 'A negation of a skipped question.'))
        before = table_columns([TABLE[2]])
        run = executor.execute_lstatus(p, before)
        self.assertEqual([2], run.result.after['lstatus'])
        report = check(p, before, run.result.after['lstatus'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])

    def test_a_later_question_is_not_counted_once_an_earlier_route_decides(self):
        # The search skip is not encoded here, so search applies to everyone.
        p = skip_proposal()
        for item in p['questions']:
            if item['id'] == 'SEARCH':
                item['applies_if'] = {'always': True}
        employed = ('employed, search not answered', (1, N, N, N, N), 1, set())
        searching = ('did not work, search not answered', (2, 2, N, N, N), 3, set())
        before = table_columns([employed, searching])
        run = executor.execute_lstatus(p, before)
        # The employed row is decided by route 1. Its missing search answer
        # neither blocks it nor counts as an asked question without an answer.
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so the blank
        # search answer makes route 2 false, and route 3 gives 3. Before, the
        # row stayed missing with an unresolved route.
        self.assertEqual([1, 3], run.result.after['lstatus'])
        self.assertEqual(1, run.display['applicable_missing_rows'])
        self.assertEqual(2, run.display['structural_skip_rows'])
        self.assertEqual(1, run.display['later_route_rows'])
        self.assertEqual(0, run.display['unresolved_route_rows'])
        report = check(p, before, run.result.after['lstatus'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])
        self.assertEqual(1, finding(report, 'route_states')['metrics'][
            'applicable_missing_rows'])


class PartialConstructionTests(unittest.TestCase):
    ROWS = [
        ('employed', (1, N, N, N, N), 1),
        ('temporarily absent', (2, 1, 1, N, N), 1),
        ('searched, availability unknown', (2, 2, N, 1, N), N),
        ('did not search', (2, 2, N, 2, N), 3),
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so a blank
        # absence answer makes route 1 false. Search is 2, so route 2 is false
        # and route 3 gives 3. Before, the row stayed missing.
        ('absent answer missing', (2, 1, N, 2, N), 3),
    ]

    def columns(self):
        table = [(label, answers, value, set()) for label, answers, value in self.ROWS]
        return table_columns(table, names=('work', 'hasjob', 'absent', 'search'))

    def test_a_partial_proposal_compiles_to_its_supported_routes(self):
        p = partial_proposal()
        block = render(p, column_types={name: 'numeric' for name in COLUMNS})
        self.assertNotIn('generate double lstatus = .', block)
        self.assertEqual(3, block.count('replace `gld_result'))
        run = executor.execute_lstatus(p, self.columns())
        self.assertEqual([row[2] for row in self.ROWS], run.result.after['lstatus'])
        # CHANGED (2026-09-29, data logic): the blank reading of the owner
        # classifies the row "absent answer missing", so 1 row stays unresolved.
        self.assertEqual(1, run.display['unresolved_route_rows'])

    def test_only_a_null_construction_gets_the_missing_placeholder(self):
        p = partial_proposal()
        p['status'] = 'unresolved'
        p['construction'] = None
        p['domain'] = None
        block = render(p, column_types={name: 'numeric' for name in COLUMNS})
        self.assertIn('generate double lstatus = .', block)
        self.assertNotIn('replace `gld_result', block)

    def test_a_partial_result_goes_to_review_with_counts(self):
        p = partial_proposal()
        before = self.columns()
        run = executor.execute_lstatus(p, before)
        report = check(p, before, run.result.after['lstatus'])
        self.assertEqual('review', report['status'])
        self.assertFalse(report['approved'])
        self.assertEqual('pass', finding(report, 'mapping')['status'])
        self.assertEqual('review', finding(report, 'limitations')['status'])
        coverage = finding(report, 'eligible_coverage')
        self.assertEqual('review', coverage['status'])
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so the row
        # "absent answer missing" gets 3. Route 1 no longer stops it as
        # unknown. One searcher stays unresolved at route 2.
        self.assertEqual({'eligible_rows': 5, 'classified_rows': 4,
                          'unclassified_rows': 1, 'coverage_percent': 80.0,
                          'minimum_percent': 95.0}, coverage['metrics'])
        ambiguous = finding(report, 'ambiguous_rows')['metrics']
        self.assertEqual((1, 1, 0), (ambiguous['ambiguous_rows'],
                                     ambiguous['unresolved_condition_rows'],
                                     ambiguous['no_true_route_rows']))
        routes = finding(report, 'route_missingness')
        self.assertEqual('review', routes['status'])
        self.assertEqual([(1, 5, 0), (2, 3, 1), (3, 2, 0)],
                         [(item['route'], item['reached_rows'], item['blocked_rows'])
                          for item in routes['metrics']['routes']])

    def test_a_complete_partial_result_still_needs_review(self):
        p = partial_proposal()
        rows = [row for row in self.ROWS if row[2] is not None]
        table = [(label, answers, value, set()) for label, answers, value in rows]
        before = table_columns(table, names=('work', 'hasjob', 'absent', 'search'))
        run = executor.execute_lstatus(p, before)
        report = check(p, before, run.result.after['lstatus'])
        for name in ('eligible_coverage', 'ambiguous_rows', 'route_missingness',
                     'supplied_status_groups'):
            self.assertEqual('pass', finding(report, name)['status'], name)
        self.assertEqual('review', finding(report, 'limitations')['status'])
        self.assertEqual('review', report['status'])

    @unittest.skipUnless(os.environ.get('GLD_STATA_EXE'),
                         'GLD_STATA_EXE is not configured')
    def test_the_rendered_partial_block_gives_the_same_result(self):
        p = partial_proposal()
        columns = self.columns()
        block = render(p, column_types={name: 'numeric' for name in COLUMNS})
        run_stata(self, stata_input(columns, len(self.ROWS)) + block,
                  stata_assertions([row[2] for row in self.ROWS]))


class ReviewLimitTests(unittest.TestCase):
    """Each limit passes at its edge and asks for review one step past it."""

    @staticmethod
    def routes_proposal():
        return skip_proposal(('WORK',))

    def routes_result(self, work, values, **extra):
        p = self.routes_proposal()
        # CHANGED (2026-09-29, data logic): the owner ruled that in the data
        # logic a blank is its own value (the Stata reading), so a blank work
        # answer no longer stops route 1. An unresolved condition now makes
        # the unknown rows that these limits count. The limits and the
        # numbers below stay as they were.
        p['construction']['routes'] = [
            route({'any': [eq('WORK', 1),
                           {'unresolved': True,
                            'reason': 'The work answer needs a reviewed rule.'}]},
                  1, 'Worked.'),
            route({'always': True}, 3, 'Did not work.'),
        ]
        before = {'work': work}
        return check(p, before, values, **extra)

    def test_eligible_coverage_limit(self):
        # 20 rows. 1 unknown answer gives 95 percent coverage. 2 give 90.
        passing = self.routes_result([1] * 19 + [N], [1] * 19 + [N])
        self.assertEqual('pass', finding(passing, 'eligible_coverage')['status'])
        failing = self.routes_result([1] * 18 + [N, N], [1] * 18 + [N, N])
        coverage = finding(failing, 'eligible_coverage')
        self.assertEqual('review', coverage['status'])
        self.assertEqual(90.0, coverage['metrics']['coverage_percent'])

    def test_ambiguous_share_limit(self):
        passing = self.routes_result([1] * 19 + [N], [1] * 19 + [N])
        self.assertEqual('pass', finding(passing, 'ambiguous_rows')['status'])
        failing = self.routes_result([1] * 18 + [N, N], [1] * 18 + [N, N])
        ambiguous = finding(failing, 'ambiguous_rows')
        self.assertEqual('review', ambiguous['status'])
        self.assertEqual(10.0, ambiguous['metrics']['ambiguous_percent'])

    def test_route_missingness_limit(self):
        passing = self.routes_result([1] * 19 + [N], [1] * 19 + [N])
        self.assertEqual('pass', finding(passing, 'route_missingness')['status'])
        failing = self.routes_result([1] * 18 + [N, N], [1] * 18 + [N, N])
        routes = finding(failing, 'route_missingness')
        self.assertEqual('review', routes['status'])
        self.assertEqual({'route': 1, 'reached_rows': 20, 'blocked_rows': 2,
                          'blocked_percent': 10.0}, routes['metrics']['routes'][0])

    def supplied_result(self, unexplained, *, mapped=True):
        p = self.routes_proposal()
        p['construction']['routes'] = [
            route(eq('WORK', 1), 1, 'Worked.'),
            route({'always': True}, 3, 'Did not work.'),
        ]
        p['sources'].append({'id': 'supplied', 'kind': 'provided_classification',
                             'missing_codes': []})
        p['preserve_and_compare'] = {
            'provided_source_ids': ['supplied'], 'preserved_names': [],
            'comparison': 'requested', 'reason': 'Compare with the supplied status.',
        }
        rows = 40
        work = [1] * (rows - unexplained) + [N] * unexplained
        values = [1] * (rows - unexplained) + [N] * unexplained
        before = {'work': work, 'supplied': [10] * rows}
        maps = {'supplied': [{'source_codes': [10], 'target': 1}]} if mapped else {}
        return check(p, before, values, comparison_maps=maps)

    def test_supplied_status_group_limit(self):
        passing = self.supplied_result(10)
        self.assertEqual('pass', finding(passing, 'supplied_status_groups')['status'])
        failing = finding(self.supplied_result(11), 'supplied_status_groups')
        self.assertEqual('review', failing['status'])
        self.assertEqual([{'supplied_group': 'Employed', 'rows': 40,
                           'unexplained_rows': 11, 'unexplained_percent': 27.5}],
                         failing['metrics']['groups'])
        self.assertEqual('supplied', failing['metrics']['source'])

    def test_supplied_codes_without_an_alignment_are_one_group(self):
        groups = finding(self.supplied_result(11, mapped=False),
                         'supplied_status_groups')['metrics']['groups']
        self.assertEqual([specialized_checks._UNALIGNED_GROUP],
                         [item['supplied_group'] for item in groups])

    def test_rows_below_the_approved_labor_age_are_not_eligible(self):
        p = self.routes_proposal()
        p['dependencies'] = ['age', 'minlaborage']
        p['dependency_revisions'] = {'age': 'c' * 64, 'minlaborage': 'c' * 64}
        # The scope keeps every row. A trailing route that no row reaches
        # references both approved outputs, so the dependencies stay valid.
        p['construction']['routes'] = [
            route(eq('WORK', 1), 1, 'Worked.'),
            route({'always': True}, 3, 'Did not work.'),
            route({'left': {'gld_variable': 'age'}, 'operator': 'ge',
                   'right': {'gld_variable': 'minlaborage'}}, 3,
                  'Unreachable reference to the approved labor age.'),
        ]
        before = {'work': [1, 1, 2, 1]}
        after = {**before, 'age': [30, 40, 10, 12], 'minlaborage': [15] * 4,
                 'lstatus': [1, 1, N, N]}
        extra = {
            'expected_survey_id': SURVEY_ID,
            'approved_dependencies': {**approved_dependency('age'),
                                      **approved_dependency('minlaborage')},
            'actual_dependency_revisions': {'age': 'c' * 64,
                                            'minlaborage': 'c' * 64},
        }
        report = checks.check_result('lstatus', before, after, proposal=p,
                                     context=context(4, **extra))
        self.assertEqual('pass', finding(report, 'proposal')['status'])
        self.assertEqual('pass', finding(report, 'dependencies')['status'])
        coverage = finding(report, 'eligible_coverage')
        self.assertEqual('pass', coverage['status'])
        self.assertEqual(2, coverage['metrics']['eligible_rows'])

        # The same rows with the minimum age lowered become eligible and
        # unclassified, so the limit now asks for review.
        after['minlaborage'] = [5] * 4
        report = checks.check_result('lstatus', before, after, proposal=p,
                                     context=context(4, **extra))
        coverage = finding(report, 'eligible_coverage')
        self.assertEqual('review', coverage['status'])
        self.assertEqual(4, coverage['metrics']['eligible_rows'])


if __name__ == '__main__':
    unittest.main()
