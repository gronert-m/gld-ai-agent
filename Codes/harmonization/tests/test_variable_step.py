"""The CLI boundary uses approved assembly and retires failed reruns."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
for part in (HERE, HERE.parent, HERE.parents[1] / 'assembly', HERE.parents[1] / 'readiness'):
    sys.path.insert(0, str(part))

from pypdf import PdfWriter
import execution_fixtures as ex
import fidelity
import question_index
import revisions
import variable_agent as va
import varagent_fakes as fakes
import varagent_fixtures as fx


class AssemblyRunner(fakes.FakeRunner):
    def objects(self):
        facts = fakes.wage_facts()
        facts['facts']['components_in_data'] = {
            'answer': True, 'variables': ['raw'], 'quote': 'Survey answer'}
        facts['facts']['asked_in_questionnaire'] = {'answer': False, 'searched': ['index']}
        facts['expected_transforms'] = []
        answer = fakes.wage_answer('gen wage = raw')
        answer['transforms'] = []
        answer['mapping']['sources'] = [{'variable': 'raw', 'dataset': 'D1', 'question': None, 'note': ''}]
        answer['logic']['response_map'] = []
        return facts, answer

    def run_turn(self, text):
        self.requests += 1
        facts, answer = self.objects()
        self.classify(facts)
        self.submit(answer)
        return 'done'


class LookupRunner(AssemblyRunner):
    def objects(self):
        facts, answer = super().objects()
        facts['expected_transforms'] = [{'type': 'lookup', 'why': 'Use the approved conversion.'}]
        answer['transforms'] = [{'type': 'lookup', 'detail': {'crosswalk': 'lookup.dta'}}]
        answer['logic']['stata_block'] = ('merge m:1 raw using "lookup.dta", keep(master match)\n'
                                         'gen wage = mapped')
        answer['mapping']['sources'].append({'variable': 'mapped', 'dataset': 'D3', 'question': None, 'note': 'conversion'})
        return facts, answer


class TestVariableStep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.survey, _, self.paths, _ = ex.write_survey(root, versioned=True)
        self.schema = root / 'schema'
        self.schema.mkdir()
        (self.schema / 'VAR-wage.md').write_text(fx.GLD_PAGES['wage'])
        self.candidates = root / 'candidates.json'
        self.candidates.write_text(json.dumps({'section': 'labor', 'entries': {'wage': {
            'components': [{'dataset': 'D1', 'variable': 'raw'}], 'reason': 'test'}}}))
        context = copy.deepcopy(fx.SURVEY_CONTEXT)
        context.update(survey=self.survey.name, datasets={'D1': 'men.dta', 'D2': 'women.dta'})
        self.paths['survey_context'].parent.mkdir(parents=True, exist_ok=True)
        self.paths['survey_context'].write_text(json.dumps(context))
        pdf = root / 'questionnaire.pdf'
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=400)
        writer.write(str(pdf))
        index = copy.deepcopy(fx.QUESTION_INDEX)
        index.update(document=str(pdf), pages=1, entries=[],
                     source_fingerprint=question_index.source_fingerprint(pdf))
        self.paths['question_index'].write_text(json.dumps(index))
        self.runners = []
        self.runner_type = AssemblyRunner

    def run_step(self):
        def build(provider, tools, dispatch):
            runner = self.runner_type(dispatch.__self__)
            self.runners.append(runner)
            return runner
        with patch.object(va, 'build_runner', side_effect=build):
            return va.run_step(self.survey, 'wage', gld_schema=self.schema,
                               candidates=self.candidates, run_flag=True)

    def test_cli_codes_all_appended_rows_in_the_versioned_work_folder(self):
        result = self.run_step()
        self.assertEqual(result['status'], 'pending_review', result)
        card = result['card']
        self.assertEqual(card['numbers']['engine']['rows'], 4)
        self.assertEqual(card['numbers']['engine']['mean'], 2.5)
        self.assertEqual(self.runners[0].session.dataset, 'assembled.dta')
        self.assertEqual(card['mapping']['sources'][0]['execution_variable'], 'raw')
        self.assertEqual(Path(result['path']), self.paths['cards_dir'] / 'wage.json')
        receipt = card['provenance']['input_revision']
        self.assertIn('questionnaire_pdf', receipt)
        self.assertIn('candidates', receipt)
        self.assertEqual(receipt['input_revision'], revisions.fingerprint(
            {k: v for k, v in receipt.items() if k != 'input_revision'}))
        # attempt.json carries the same input revision the card records.
        current = revisions.current_status(self.paths['cards_dir'], 'wage')
        self.assertEqual(current['input_revision'], receipt)
        with self.assertRaisesRegex(ValueError, 'requires its execution context'):
            va.VariableSession(self.runners[0].session.brief, self.runners[0].session.reader)

    def test_setup_failure_keeps_previous_card_before_any_model_request(self):
        # CHANGED (2026-09-25, fix4): this test was
        # test_setup_failure_retires_previous_card_before_any_model_request.
        # It asserted that a refusal before the first model call wrote a
        # failed revision over the current card. The owner's rule of
        # 2026-09-25 (finding 2 of the last check) reverses that: such a
        # refusal writes no revision, and the current card stays current.
        good = self.run_step()
        self.assertEqual(good['status'], 'pending_review', good)
        history = self.paths['cards_dir'].parent / 'revisions' / 'wage'
        before = sorted(str(p) for p in history.rglob('*'))
        index = json.loads(self.paths['question_index'].read_text())
        Path(index['document']).write_bytes(b'changed PDF')
        failed = self.run_step()
        self.assertEqual(failed['status'], 'blocked')
        self.assertIn('stale', failed['reason'])
        self.assertEqual(['The PDF of a questionnaire changed after the run '
                          'encoded it. Encode it again by hand with '
                          '--replace-index.'], failed['lines'])
        self.assertEqual(len(self.runners), 1)
        self.assertEqual(['wage'], [card['variable'] for card in
                                    fidelity.load_cards(self.paths['cards_dir'])])
        self.assertEqual(revisions.current_status(self.paths['cards_dir'], 'wage')['status'], 'succeeded')
        self.assertEqual(before, sorted(str(p) for p in history.rglob('*')))

    def test_a_refusal_before_the_model_keeps_the_approved_card_current(self):
        """Finding 2 of the last check (2026-09-25): an approved card, one
        try that refuses its inputs before the first model call, and the
        approved card is still the current revision. The try writes no
        revision and no failure file."""
        good = self.run_step()
        self.assertEqual(good['status'], 'pending_review', good)
        cards = self.paths['cards_dir']
        card = json.loads((cards / 'wage.json').read_text())
        card['review'] = {**card['review'], 'state': 'approved',
                          'approved_by': 'tester', 'approved_at': '2026-09-25'}
        revisions.save_current(card, cards)
        approved = revisions.current_status(cards, 'wage')
        index = json.loads(self.paths['question_index'].read_text())
        Path(index['document']).write_bytes(b'changed PDF')
        refused = self.run_step()
        self.assertEqual('blocked', refused['status'])
        self.assertIsNone(refused.get('path'))
        self.assertEqual(approved, revisions.current_status(cards, 'wage'))
        self.assertEqual('approved', json.loads(
            (cards / 'wage.json').read_text())['review']['state'])
        self.assertFalse((cards.parent / 'failed' / 'wage.json').exists())
        self.assertEqual(1, len(self.runners), 'no model session started')

    def test_allowed_crosswalk_can_be_cited_and_profiled_before_execution(self):
        import pandas as pd
        import pyreadstat
        self.runner_type = LookupRunner
        pyreadstat.write_dta(pd.DataFrame({'raw': [1, 2, 3, 4], 'mapped': [10, 20, 30, 40]}),
                            str(self.survey / 'Data/Stata/lookup.dta'),
                            column_labels={'mapped': 'Converted survey answer'})
        self.paths['crosswalks'].write_text(json.dumps({'crosswalks': [{'dataset': 'lookup.dta'}]}))
        context = json.loads(self.paths['survey_context'].read_text())
        context['datasets']['D3'] = 'lookup.dta'
        self.paths['survey_context'].write_text(json.dumps(context))
        candidates = json.loads(self.candidates.read_text())
        candidates['entries']['wage']['components'].append({'dataset': 'D3', 'variable': 'mapped'})
        self.candidates.write_text(json.dumps(candidates))
        result = self.run_step()
        self.assertEqual(result['status'], 'pending_review', result)
        self.assertEqual(result['card']['numbers']['engine']['mean'], 25)
        self.assertEqual(result['card']['mapping']['sources'][1]['execution_variable'], 'mapped')
        pack = next(block for block in self.runners[0].session.brief['blocks'] if block['name'] == 'evidence_pack')
        self.assertEqual(pack['response_card'][1]['execution_dataset'], 'lookup.dta')


class TestVariableStepScreens(TestVariableStep):
    """The screens of the step inside the pilot and by hand (the mock,
    version 3). The inherited tests run once more under this class;
    they are fast and use no network."""

    def screen_of(self, values):
        import contextlib
        import io
        import os
        out = io.StringIO()
        with patch.dict(os.environ, values), contextlib.redirect_stdout(out):
            result = self.run_step()
        return result, out.getvalue()

    def test_inside_the_pilot_the_step_prints_no_box(self):
        result, text = self.screen_of({'GLD_PILOT': '1', 'GLD_TRY': '1'})
        self.assertEqual(result['status'], 'pending_review', result)
        self.assertNotIn('billable step', text)
        self.assertNotIn('Now coding', text)
        self.assertEqual(1, result['try'])

    def test_by_hand_the_run_flag_shows_the_box(self):
        result, text = self.screen_of({'GLD_PILOT': '', 'GLD_TRY': ''})
        self.assertIn('billable step: code the variable wage', text)
        self.assertIn('You gave --run, so the step runs without a question.',
                      text)
        self.assertIn('Now coding wage (one model session)...', text)
        self.assertIsNone(result['try'])

    def test_the_result_carries_the_place_and_the_cost(self):
        result, _ = self.screen_of({'GLD_PILOT': '1'})
        self.assertEqual(('labor', 1, 1), (result['section_name'],
                                            result['position'], result['of']))
        self.assertGreaterEqual(result['seconds'], 0)
        # The model calls are the runner's own request count.
        self.assertEqual(self.runners[-1].requests, result['calls'])
        self.assertGreater(result['calls'], 0)
        # The fake runner reports no token numbers, so none is shown.
        self.assertIsNone(result['tokens'])

    def run_step_with(self, **kwargs):
        def build(provider, tools, dispatch):
            runner = self.runner_type(dispatch.__self__)
            self.runners.append(runner)
            return runner
        with patch.object(va, 'build_runner', side_effect=build):
            return va.run_step(self.survey, 'wage', gld_schema=self.schema,
                               candidates=self.candidates, **kwargs)

    def test_the_time_covers_the_load_of_the_survey_data(self):
        """The live line starts before the step loads the survey data,
        and the time on the result line covers the load (the checker's
        finding: a result line of 0:03 for a child of 12 s)."""
        import contextlib
        import io
        import os
        import time
        import execution_context

        class Tty(io.StringIO):
            def isatty(self):
                return True

        out = Tty()
        seen = {}
        load = execution_context.load

        def slow_load(*args, **kwargs):
            seen['screen'] = out.getvalue()
            time.sleep(0.3)
            return load(*args, **kwargs)

        values = {'GLD_PILOT': '1', 'GLD_TRY': '', 'GLD_PLAIN': '',
                  'GLD_THEME': '', 'GLD_GLYPHS': ''}
        with patch.dict(os.environ, values), \
                patch.object(execution_context, 'load',
                             side_effect=slow_load), \
                contextlib.redirect_stdout(out):
            result = self.run_step_with(run_flag=True)
        self.assertEqual(result['status'], 'pending_review', result)
        # The live line showed the step during the load, with no call
        # count, because no model call happened yet.
        self.assertIn('wage', seen['screen'])
        self.assertIn('loading the survey data', seen['screen'])
        self.assertNotIn('call 1', seen['screen'])
        self.assertGreaterEqual(result['seconds'], 0.3)

    def test_the_clock_starts_at_the_start_of_the_child(self):
        import time
        result = self.run_step_with(run_flag=True,
                                    started=time.monotonic() - 30)
        self.assertEqual(result['status'], 'pending_review', result)
        self.assertGreaterEqual(result['seconds'], 30)

    def test_a_refusal_before_the_session_keeps_the_time(self):
        import time
        with patch('section_agent.validate_generated_candidates',
                   side_effect=ValueError('the gate is open')):
            result = self.run_step_with(run_flag=True,
                                        started=time.monotonic() - 30)
        self.assertEqual('blocked', result['status'])
        self.assertIn('the gate is open', result['reason'])
        self.assertGreaterEqual(result['seconds'], 30)
        self.assertEqual([], self.runners, 'no model session started')

    def test_after_a_typed_yes_the_clock_starts_at_the_yes(self):
        import time
        result = self.run_step_with(run_flag=None, ask=lambda _p: 'yes',
                                    started=time.monotonic() - 30)
        self.assertEqual(result['status'], 'pending_review', result)
        self.assertLess(result['seconds'], 30)


class TestVariableStepTries(unittest.TestCase):
    """The tries of the pilot (the mock, 9.1). Try 1 prints no line
    when the pilot tries once more. The last try prints the one line of
    the variable, with the time, the model calls and the tokens of both
    tries. The times, the tokens and the reasons here are invented."""

    setUp = TestVariableStep.setUp
    run_step_with = TestVariableStepScreens.run_step_with

    def now(self):
        import datetime as dt
        return dt.datetime.now(dt.timezone.utc)

    def fail_once(self, *, started_ago, finished_ago, tokens=(100, 20),
                  calls=2):
        """A failed try of wage: its attempt record and its request-log
        records, with times before now. A record of another attempt
        stands beside them. Returns the attempt id."""
        import datetime as dt
        now = self.now()
        cards = self.paths['cards_dir']
        attempt = revisions.begin(cards, 'wage')
        revisions.fail(cards, attempt, {
            'variable': 'wage', 'survey': self.survey.name,
            'review': {'state': 'agent_failed'},
            'reason': 'the agent stopped calling tools'})
        root = cards.parent / 'revisions' / 'wage'
        current = json.loads((root / 'current.json').read_text())
        started = now - dt.timedelta(seconds=started_ago)
        current['started_at'] = started.isoformat()
        current['finished_at'] = (
            now - dt.timedelta(seconds=finished_ago)).isoformat()
        (root / 'current.json').write_text(json.dumps(current))
        folder = cards.parent / 'request-log'
        folder.mkdir(parents=True, exist_ok=True)
        lines = []
        for number in range(calls):
            at = started + dt.timedelta(seconds=5 + number)
            lines.append({'at': at.isoformat(timespec='seconds'),
                          'request_no': number + 1,
                          'input_tokens': tokens[0],
                          'output_tokens': tokens[1], 'step': 'variable',
                          'section': 'labor', 'variable': 'wage',
                          'attempt_id': attempt['attempt_id']})
        lines.append({'at': (started + dt.timedelta(seconds=9)).isoformat(
                          timespec='seconds'),
                      'request_no': 1, 'input_tokens': 5000,
                      'output_tokens': 5000, 'step': 'variable',
                      'section': 'labor', 'variable': 'wage',
                      'attempt_id': 'another'})
        (folder / f"{started.strftime('%Y-%m-%d')}.jsonl").write_text(
            ''.join(json.dumps(line) + '\n' for line in lines))
        return attempt['attempt_id']

    def run_try(self, number, *, run_ago=600, first_try_ago=None,
                stale=True):
        """One try of wage inside the pilot. ``stale`` makes the session
        fail before any model call (the questionnaire PDF changed)."""
        import contextlib
        import datetime as dt
        import io
        import os
        import child_screen

        if stale:
            # CHANGED (2026-09-25, fix4): the failed try came from a
            # changed questionnaire PDF, which refuses before the attempt
            # begins. Such a refusal now writes no revision (finding 2),
            # so it is no failed try. The try now fails right after its
            # attempt began, still before any model call: the runner
            # cannot be built. The assertions are unchanged.
            class NoRunner:
                def __init__(self, session):
                    raise RuntimeError('the runner could not start')

            self.runner_type = NoRunner
        run = self.now() - dt.timedelta(seconds=run_ago)
        first = ('' if first_try_ago is None else
                 (self.now() - dt.timedelta(seconds=first_try_ago))
                 .isoformat())
        values = {'GLD_PILOT': '1', 'GLD_TRY': str(number),
                  'GLD_RUN_STARTED': run.isoformat(timespec='seconds'),
                  'GLD_TRY_STARTED': first, 'GLD_PLAIN': '1'}
        said: list[str] = []
        with patch.dict(os.environ, values), \
                contextlib.redirect_stdout(io.StringIO()):
            result = self.run_step_with(run_flag=True)
            va.variable_result_lines(result,
                                     child_screen.Screen(say=said.append),
                                     quiet=True)
        return result, said

    def test_try_1_of_2_prints_no_line(self):
        result, said = self.run_try(1)
        self.assertEqual('agent_failed', result['status'])
        self.assertTrue(result['more_tries'])
        self.assertEqual([], said)

    def test_try_2_prints_the_cost_of_both_tries(self):
        self.fail_once(started_ago=100, finished_ago=40)
        result, said = self.run_try(2)
        self.assertEqual('agent_failed', result['status'])
        self.assertFalse(result['more_tries'])
        self.assertTrue(result['earlier_try'])
        # Try 1 made 2 model calls with 120 tokens each. Try 2 failed
        # before any model call. The record of another attempt is out.
        self.assertEqual(2, result['calls'])
        self.assertEqual(240, result['tokens'])
        # The attempt of try 1 took 60 s. Try 2 took less than 30 s.
        self.assertGreaterEqual(result['seconds'], 60)
        self.assertLess(result['seconds'], 90)
        self.assertEqual(2, len(said), said)
        self.assertTrue(said[0].startswith(
            'FAIL  labor 1 of 1: wage, no card after 2 tries (1:'), said)
        self.assertTrue(said[0].endswith(
            ', 2 model calls, 240 tokens)'), said)

    def test_the_start_of_try_1_from_the_pilot_gives_the_whole_time(self):
        self.fail_once(started_ago=100, finished_ago=40)
        result, said = self.run_try(2, first_try_ago=300)
        self.assertGreaterEqual(result['seconds'], 300)
        self.assertLess(result['seconds'], 330)
        self.assertIn('no card after 2 tries (5:', said[0])

    def test_a_success_on_try_2_gives_the_cost_of_both_tries(self):
        self.fail_once(started_ago=100, finished_ago=40)
        result, said = self.run_try(2, stale=False)
        self.assertEqual('pending_review', result['status'], result)
        self.assertEqual(self.runners[-1].requests + 2, result['calls'])
        self.assertGreaterEqual(result['seconds'], 60)
        self.assertEqual(1, len(said), said)
        self.assertTrue(said[0].startswith('ok    labor 1 of 1: wage'), said)

    def test_the_t_key_try_gives_its_own_cost_and_says_one_more_try(self):
        self.fail_once(started_ago=100, finished_ago=40)
        result, said = self.run_try(1)
        self.assertFalse(result['more_tries'])
        self.assertTrue(result['earlier_try'])
        self.assertIsNone(result['calls'], 'try 1 is not added to itself')
        self.assertLess(result['seconds'], 30)
        self.assertEqual(2, len(said), said)
        self.assertIn('wage, no card after 1 more try (', said[0])

    def test_a_failure_of_an_earlier_run_is_not_a_try_of_this_run(self):
        self.fail_once(started_ago=900, finished_ago=800)
        result, said = self.run_try(1, run_ago=600)
        self.assertTrue(result['more_tries'])
        self.assertFalse(result['earlier_try'])
        self.assertEqual([], said)

    def test_try_2_after_a_failure_of_an_earlier_run_adds_nothing(self):
        self.fail_once(started_ago=900, finished_ago=800)
        result, said = self.run_try(2, run_ago=600)
        self.assertFalse(result['earlier_try'])
        self.assertIsNone(result['calls'])
        self.assertIsNone(result['tokens'])
        self.assertLess(result['seconds'], 30)
        self.assertIn('no card after 2 tries', said[0])


if __name__ == '__main__':
    unittest.main()
