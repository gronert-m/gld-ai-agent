"""Integration regressions for measured evidence and retained warning/history."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for part in (HERE, HERE.parent, HERE.parents[1] / 'assembly', HERE.parents[1] / 'readiness'):
    sys.path.insert(0, str(part))
import brief
import fidelity
import evidence
import engine
import key_tools
import revisions
import variable_agent as va
import varagent_fakes as fakes
import varagent_fixtures as fx


class MeasuredEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.paths = fx.write_survey(Path(self.tmp.name))
        self.reader = key_tools.DatasetReader(self.paths['data_dir'])

    def session(self, variable='wage'):
        pack = brief.build_brief(variable, self.paths)
        return va.VariableSession(pack, self.reader, question_index=fx.QUESTION_INDEX)

    def accepted(self, session, answer):
        result = json.loads(session.submit_coding(answer))
        self.assertTrue(result['accepted'])
        return session.card

    def test_warning_survives_without_claiming_checker_has_run(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer()
        note = {'about':'reference period','reason':'Questionnaire and raw label disagree.'}
        answer['flag_reasons'] = [note]
        card = self.accepted(session, answer)
        self.assertEqual(card['agent_flags'], [note])
        self.assertEqual(card['checker']['verdict'], 'not_run')
        self.assertEqual(card['provenance']['submitted_answer']['flag_reasons'], [note])

    def test_irrelevant_perfect_comparison_cannot_certify_b1(self):
        session = self.session('empstat')
        session.submit_classification(fakes.empstat_facts())
        session.try_block(fakes.EMPSTAT_BLOCK)
        session.crosstab('work1','work1')
        card = self.accepted(session, fakes.empstat_answer(1.0))
        self.assertEqual(card['case_evidence']['comparison']['agreement_share'], .95)
        self.assertEqual(card['provenance']['evidence']['comparison']['different_rows'], 3)
        self.assertEqual(card['provenance']['evidence']['comparison']['left'], 'emp_nso')

    def test_final_block_invalidates_trial_agreement(self):
        session = self.session('empstat')
        session.submit_classification(fakes.empstat_facts())
        session.try_block(fakes.EMPSTAT_BLOCK)
        session.crosstab('emp_nso','empstat')
        answer = fakes.empstat_answer(.95)
        answer['logic']['stata_block'] = 'gen empstat = 3 - work1'
        card = self.accepted(session, answer)
        self.assertEqual(card['case_evidence']['comparison']['agreement_share'], .05)

    def test_rebuild_must_use_components_not_copy_provided(self):
        session = self.session('empstat')
        session.submit_classification(fakes.empstat_facts())
        answer = fakes.empstat_answer(1.0)
        answer['logic']['stata_block'] = 'gen empstat = emp_nso'
        self.assertIn('independently', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_sensitivity_and_top_share_are_computed_from_coded_rows(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer()
        detail = answer['transforms'][0]['detail']
        detail['sensitivity'] = {'statistic':'mean','lower':999999,'midpoint':999999,'upper':999999}
        detail['top_bracket'] = {'rule':'invented','share':'0%'}
        card = self.accepted(session, answer)
        measured = card['transforms'][0]['detail']
        self.assertAlmostEqual(measured['sensitivity']['lower'], (20+100+750)/3)
        self.assertAlmostEqual(measured['sensitivity']['midpoint'], (60+300+750)/3)
        self.assertAlmostEqual(measured['sensitivity']['upper'], (100+500+750)/3)
        self.assertEqual(measured['top_bracket']['share'], '33.3333%')
        self.assertEqual(answer['transforms'][0]['detail']['sensitivity']['lower'],999999)

    def test_declared_imputation_must_match_actual_final_block(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('= 750', '= 999'))
        self.assertIn('does not implement',session.submit_coding(answer))

    def test_unused_imputed_helper_cannot_certify_unrelated_final_output(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('wage', 'helper') + '\ngen wage = 999')
        answer['transforms'][0]['detail']['output'] = 'helper'
        self.assertIn('must feed', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_invented_bounds_with_same_midpoint_are_rejected(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer()
        answer['transforms'][0]['detail']['brackets']['1'] = [50, 70]
        self.assertIn('printed source bounds', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_open_bracket_cannot_impute_below_its_printed_minimum(self):
        session = self.session()
        session.submit_classification(fakes.wage_facts())
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('= 750', '= 250'))
        answer['transforms'][0]['detail']['top_factor'] = .5
        self.assertIn('at least its printed lower bound', session.submit_coding(answer))
        self.assertIsNone(session.card)

    def test_intermediate_sensitivity_is_identified_before_later_transforms(self):
        session = self.session()
        facts = fakes.wage_facts()
        facts['expected_transforms'].append({'type': 'arithmetic', 'why': 'Convert weekly to annual.'})
        session.submit_classification(facts)
        answer = fakes.wage_answer(fakes.WAGE_BLOCK.replace('wage', 'weekly') + '\ngen wage = weekly * 52')
        answer['transforms'][0]['detail']['output'] = 'weekly'
        answer['transforms'].append({'type': 'arithmetic', 'detail': {'formula': 'weekly * 52'}})
        for row in answer['logic']['response_map']:
            row['gld'] *= 52
        card = self.accepted(session, answer)
        sensitivity = card['transforms'][0]['detail']['sensitivity']
        self.assertEqual(sensitivity['statistic'], 'mean of weekly, before later transforms')
        self.assertEqual(sensitivity['midpoint'], 370)
        self.assertEqual(card['numbers']['engine']['mean'], 19240)

    def test_midpoint_cannot_hide_its_assumption(self):
        session = self.session()
        facts = fakes.wage_facts(); facts['expected_transforms'] = []
        session.submit_classification(facts)
        answer = fakes.wage_answer(); answer['transforms'] = []
        self.assertIn('declare an imputation', session.submit_coding(answer))

    def test_failed_retry_retires_card_but_preserves_approved_history(self):
        session = self.session()
        good = va.run_variable_agent(session.brief,self.reader,fakes.HappyA(session),
                                     session=session,cards_dir=self.paths['cards_dir'])
        old = good['card']
        old['review'].update(state='approved',approved_by='reviewer',approved_at='2026-09-22')
        fidelity.save_card(old,self.paths['cards_dir'])
        session = self.session()
        failed = va.run_variable_agent(session.brief,self.reader,fakes.Boom(session),
                                       session=session,cards_dir=self.paths['cards_dir'])
        self.assertEqual(failed['status'],'agent_failed')
        self.assertEqual(fidelity.load_cards(self.paths['cards_dir']), [])
        history = list((Path(self.paths['cards_dir']).parent/'revisions'/'wage').rglob('card.json'))
        self.assertTrue(any(json.loads(p.read_text()).get('review',{}).get('state')=='approved' for p in history))
        self.assertEqual(revisions.current_status(self.paths['cards_dir'],'wage')['status'],'failed')


class OtherDuties(unittest.TestCase):
    def test_twins_winner_must_be_used_by_final_code(self):
        import pandas as pd
        raw = pd.DataFrame({'preferred': [1, 2], 'other': [2, 2]})
        answer = {'variable': 'target', 'case_evidence': {'twins': {
            'candidates': [{'variable': 'preferred'}, {'variable': 'other'}],
            'winner': 'preferred'}}, 'logic': {'stata_block': 'gen target = other'}}
        frame = engine.execute(raw, answer['logic']['stata_block'])['frame']
        with self.assertRaisesRegex(ValueError, 'declared twins winner'):
            evidence.measure(answer, 'I', frame, raw, {'twins': {'variables': ['preferred', 'other']}})
        answer['logic']['stata_block'] = 'gen target = preferred'
        frame = engine.execute(raw, answer['logic']['stata_block'])['frame']
        measured, _ = evidence.measure(answer, 'I', frame, raw, {'twins': {'variables': ['preferred', 'other']}})
        self.assertEqual(measured['case_evidence']['twins']['disagreement_share'], .5)

    def test_lookup_reports_actual_final_disposition_of_unmatched_rows(self):
        import pandas as pd
        raw = pd.DataFrame({'code': [1, 2, 2]})
        crosswalk = pd.DataFrame({'code': [1], 'mapped': [10]})
        block = ('merge m:1 code using "cw.dta", keep(master match)\n'
                 'gen target = mapped\nreplace target = 99 if mapped == .')
        answer = {'variable': 'target', 'case_evidence': {}, 'logic': {'stata_block': block},
                  'transforms': [{'type': 'lookup', 'detail': {'crosswalk': 'cw.dta'}}]}
        inventory = ['cw.dta']
        using = lambda name: crosswalk
        frame = engine.execute(raw, block, using=using, inventory=inventory)['frame']
        measured, _ = evidence.measure(answer, 'A', frame, raw, {}, using=using, inventory=inventory)
        counts = measured['transforms'][0]['detail']['unmatched']
        # Changed assertion: the unmatched keys are now counted AND
        # listed (owner ruling), and the disposition is the one word
        # the approved screen shows.
        self.assertEqual(counts, {'codes': 1, 'rows': 2, 'to': 'nonmissing',
                                  'listed': ['2'], 'unlisted': 0})

    def test_lookup_lists_the_unmatched_keys_capped_at_the_enumeration_cap(self):
        import pandas as pd
        import enumeration
        cap = enumeration.MAX_ENUMERATED_VALUES
        raw = pd.DataFrame({'code': list(range(1, cap + 3))})
        crosswalk = pd.DataFrame({'code': [1], 'mapped': [10]})
        block = ('merge m:1 code using "cw.dta", keep(master match)\n'
                 'gen target = mapped')
        answer = {'variable': 'target', 'case_evidence': {}, 'logic': {'stata_block': block},
                  'transforms': [{'type': 'lookup', 'detail': {'crosswalk': 'cw.dta'}}]}
        using = lambda name: crosswalk
        frame = engine.execute(raw, block, using=using, inventory=['cw.dta'])['frame']
        measured, _ = evidence.measure(answer, 'A', frame, raw, {}, using=using, inventory=['cw.dta'])
        counts = measured['transforms'][0]['detail']['unmatched']
        self.assertEqual(counts['codes'], cap + 1)
        self.assertEqual(counts['to'], 'missing')
        self.assertEqual(len(counts['listed']), cap)
        self.assertEqual(counts['unlisted'], 1)
        self.assertIn('2', counts['listed'])


if __name__ == '__main__':
    unittest.main()
