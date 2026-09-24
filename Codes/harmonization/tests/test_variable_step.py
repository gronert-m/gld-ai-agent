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

    def test_setup_failure_retires_previous_card_before_any_model_request(self):
        good = self.run_step()
        self.assertEqual(good['status'], 'pending_review', good)
        index = json.loads(self.paths['question_index'].read_text())
        Path(index['document']).write_bytes(b'changed PDF')
        failed = self.run_step()
        self.assertEqual(failed['status'], 'agent_failed')
        self.assertIn('stale', failed['reason'])
        self.assertEqual(len(self.runners), 1)
        self.assertEqual(fidelity.load_cards(self.paths['cards_dir']), [])
        self.assertEqual(revisions.current_status(self.paths['cards_dir'], 'wage')['status'], 'failed')
        history = self.paths['cards_dir'].parent / 'revisions' / 'wage'
        self.assertTrue(any(json.loads(p.read_text()).get('review', {}).get('state') == 'pending_review'
                            for p in history.rglob('card.json')))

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


if __name__ == '__main__':
    unittest.main()
