"""Switching run modes must still ask before replacing stale saved work."""
import json
from pathlib import Path
import sys
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / 'readiness',
               HERE.parents[1] / 'readiness' / 'tests'):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import plan_page
import payload_builder
import resume_scan
import run_fixtures as rf
import run_start
import schema_catalog
import section_run
from test_payload_rebuild import add_extra


class TierRebuildTests(rf.RunCase):
    def save_age(self, section):
        ask, lines, held = self.answers('a')
        result = section_run.run_agent(
            self.survey, section, screen=plan_page.Screen(say=lines.append, ask=ask),
            state=section_run.RunState(), active_variables=('age',),
            runner_factory=rf.RunScript().factory)
        self.assertEqual('done', result, '\n'.join(lines))
        self.assertEqual([], held)

    def check_start(self, codes, answer, *, variables=None):
        ask, lines, _held = self.answers(answer)
        screen = plan_page.Screen(say=lines.append, ask=ask)
        with mock.patch.object(run_start, 'confirm_questionnaires', return_value=True), \
                mock.patch.object(run_start.benchmark_tools, 'start'), \
                mock.patch.object(run_start, 'confirm_retry', return_value=frozenset()) as retry:
            result = run_start.check(self.survey, screen, None, codes=codes,
                                     variables=variables)
        return result, lines, retry

    def test_full_run_refuses_stale_tier_source_until_rebuild_is_confirmed(self):
        self.save_age('TIER1')
        pointer = self.work / 'variables' / 'age' / 'current.json'
        before = pointer.read_bytes()
        add_extra(self.survey)
        result, lines, retry = self.check_start(schema_catalog.AGENT_CODES, 'no')
        self.assertIsNone(result)
        # CHANGED (2026-10-16, resume change): the resume question names the
        # change and the one stale agent in its fresh answer. It named each
        # stale agent as "TIER1: <cause>". Owner, 2026-10-15: "mention what
        # file changed exactly". The check that the question names TIER1
        # stays.
        self.assertIn('Doc/Questionnaires/Extra.pdf was added.', '\n'.join(lines))
        self.assertIn('fresh to run the TIER1 agent again', '\n'.join(lines))
        self.assertEqual(before, pointer.read_bytes())
        retry.assert_not_called()
        result, _lines, retry = self.check_start(schema_catalog.AGENT_CODES, 'yes')
        self.assertIn('TIER1', result.rebuild)
        self.assertNotIn('TIER1', [agent.code for agent in retry.call_args.args[1].agents])

    def test_tier_warns_for_stale_regular_source_and_can_build_after_yes(self):
        self.save_age('DEM')
        add_extra(self.survey)
        result, lines, retry = self.check_start(('TIER1',), 'yes')
        # CHANGED (2026-10-16, resume change): the question names the one
        # stale agent in its fresh answer. It was "DEM: <cause>".
        self.assertIn('fresh to run the DEM agent again', '\n'.join(lines))
        self.assertEqual(frozenset({'DEM'}), result.rebuild)
        self.assertEqual(('TIER1',), tuple(
            agent.code for agent in retry.call_args.args[1].agents))
        payload = section_run._load_or_build_payload(
            self.survey, section='TIER1', rebuild=result.rebuild)
        self.assertEqual('TIER1', json.loads(payload.shared_path.read_text())['section'])

    def test_source_scan_uses_current_selected_variables_only(self):
        self.save_age('DEM')
        self.assertEqual(('DEM',), resume_scan.source_codes(self.survey, ('age',)))
        self.assertEqual((), resume_scan.source_codes(self.survey, ('empstat',)))
        self.save_age('TIER1')
        self.assertEqual(('TIER1',), resume_scan.source_codes(self.survey, ('age',)))
        add_extra(self.survey)
        result, lines, _retry = self.check_start(('JOB',), None, variables=('empstat',))
        self.assertIsNotNone(result)
        self.assertEqual(frozenset(), result.rebuild)
        self.assertNotIn('TIER1:', '\n'.join(lines))
        self.assertNotIn('DEM:', '\n'.join(lines))

    def test_source_scan_refuses_tampered_task_pointer_and_traversal(self):
        self.save_age('TIER1')
        path = self.work / 'variables' / 'age' / 'current.json'
        original = json.loads(path.read_text())
        malformed = dict(original)
        malformed['attempt_ref'] = '../../outside'
        path.write_text(json.dumps(malformed))
        self.assertEqual((), resume_scan.source_codes(self.survey, ('age', '../../outside')))
        malformed = dict(original)
        malformed['task'] = {**original['task'], 'sha256': '0' * 64}
        path.write_text(json.dumps(malformed))
        self.assertEqual((), resume_scan.source_codes(self.survey, ('age',)))

    def test_older_card_revision_requires_warning_after_a_subset_payload_rebuild(self):
        self.save_age('DEM')
        state = section_run.RunState()
        section_run.replay_saved(self.survey, state=state)
        old = json.loads((self.work / 'variables' / 'age' / 'current.json').read_text())
        latest = payload_builder.build_and_persist_payload(
            self.survey, section='DEM', assigned_variables=schema_catalog.agent_variables('DEM'),
            approved_dependencies=state.approved.complete())
        self.assertNotEqual(old['payload_revision'], latest.revision)
        scan = resume_scan.scan(self.survey, codes=('DEM',), variables=('age',))
        self.assertEqual('current', scan.agent('DEM').payloads[0].state)
        self.assertTrue(scan.agent('DEM').stale)
        self.assertEqual(1, scan.agent('DEM').stale_decided)
        result, lines, _retry = self.check_start(('DEM',), 'no', variables=('age',))
        self.assertIsNone(result)
        # CHANGED (2026-10-16, resume change): the words of the cards under an
        # earlier payload revision. They were the detail "current cards use an
        # earlier payload revision". The check that the question names them
        # stays.
        self.assertIn('Some cards of the DEM agent were made before their saved '
                      'work was built again.', '\n'.join(lines))
        # The stale age is irrelevant when only another prerequisite is selected.
        self.assertEqual((), resume_scan.scan(
            self.survey, codes=('DEM',), variables=('male',)).stale_agents())
