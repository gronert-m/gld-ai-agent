"""Mixed regular/tier approvals keep their original source and current pointer."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / 'readiness',
               HERE.parents[1] / 'readiness' / 'tests'):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import export_do
import payload_builder
import run_common
import run_fixtures as rf
import section_run
import survey_run


class TierReuseTests(rf.RunCase):
    def tier_script(self):
        script = rf.RunScript()
        original_find = script.find

        def find(opening):
            calls = original_find(opening)
            found = calls[0][1]
            found.update(rf.extract(opening['questionnaires'][0]['document_id']))
            for variable in ('minlaborage', 'lstatus', 'icls_v'):
                if variable in found['shortlist']:
                    found['shortlist'][variable] = {
                        'columns': ['q_work'], 'question_ids': ['Q1']}
            if 'lstatus' in found['shortlist']:
                found['shortlist']['lstatus']['classification'] = {
                    'kind': 'several questions',
                    'reason': 'The questionnaire supplies the labor-status routing.',
                    'chain': 'questionnaire'}
            return calls

        script.find = find
        return script

    def run_cards(self, script, *, section=None, approve=()):
        lines = []
        answered = {}

        def ask(prompt):
            cards = rf.shown_cards(lines)
            name = cards[-1] if cards else ''
            answered[name] = answered.get(name, 0) + 1
            answer = ('a' if name in approve else 'k') if answered[name] <= 3 else None
            lines.append(prompt + (answer or ''))
            return answer

        options = dict(say=lines.append, ask=ask, runner_factory=script.factory)
        if section is None:
            code = survey_run.run(self.survey, **options)
        else:
            code = section_run.run(self.survey, section=section, **options)
        self.assertEqual(0, code, '\n'.join(lines))
        return lines

    def pointer(self, variable):
        return (self.work / 'variables' / variable / 'current.json').read_bytes()

    def test_full_run_reuses_tier_children_with_a_regular_section_parent(self):
        rf.approve_age(self)
        self.run_cards(self.tier_script(), section='TIER1',
                       approve=('minlaborage', 'lstatus', 'icls_v'))
        names = ('age', 'minlaborage', 'lstatus', 'icls_v')
        before = {name: self.pointer(name) for name in names}
        replay = section_run.RunState()
        section_run.replay_saved(self.survey, state=replay)
        self.assertEqual('DEM', replay.payload_sections['age'])
        self.assertEqual('TIER1', replay.payload_sections['lstatus'])
        expected = replay.approved.column('lstatus')
        self.assertIsNotNone(expected)

        script = rf.RunScript()
        self.run_cards(script, approve=('subnatid1', 'urban'))
        self.assertNotIn('LS', script.sections('section_fill_task'))
        self.assertEqual(before, {name: self.pointer(name) for name in names})
        after = section_run.RunState()
        section_run.replay_saved(self.survey, state=after)
        self.assertEqual(expected, after.approved.column('lstatus'))

    def test_newer_regular_skip_does_not_resurrect_older_tier_approval(self):
        self.run_cards(self.tier_script(), section='TIER1',
                       approve=('age', 'minlaborage', 'lstatus', 'icls_v'))
        old_pointer = self.pointer('age')
        # The lower-level section entry intentionally reviews a new DEM
        # attempt here, replacing the one current variable pointer.
        self.run_cards(rf.RunScript(), section='DEM')
        self.assertNotEqual(old_pointer, self.pointer('age'))
        replay = section_run.RunState()
        section_run.replay_saved(self.survey, state=replay)
        self.assertNotIn('age', replay.approved)
        self.assertNotIn('lstatus', replay.approved)

    def test_export_reads_tier_identity_from_the_variable_current_pointer(self):
        self.run_cards(self.tier_script(), section='TIER1',
                       approve=('age', 'minlaborage', 'lstatus', 'icls_v'))
        inputs = payload_builder._assembly_inputs(self.survey)
        record, shared = export_do._current_record(self.survey, 'lstatus', inputs)
        self.assertIsNotNone(record)
        self.assertEqual('TIER1', record.section)
        self.assertEqual('TIER1', shared['section'])
        self.assertEqual(record.attempt, run_common._current_attempt(
            self.survey, record.payload, variable='lstatus'))
