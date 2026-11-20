"""Automatic repair boundaries and persistence, using a scripted agent."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import export_do
import export_repair as repair
import export_run
import export_verify
import plan_page
import template_locals


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name).resolve() / 'TST_2026_LFS'
        self.folder = self.survey / 'Work/harmonization/full-test-run/test/iteration-001'
        self.folder.mkdir(parents=True)
        raw = self.survey / 'Data/Stata'
        raw.mkdir(parents=True)
        (raw / 'persons.dta').write_bytes(b'invented raw fixture')
        data = self.survey / 'Work/assembled.dta'
        data.write_bytes(b'invented approved fixture')
        self.text = '\n'.join(['clear', f'local path_in_stata "{raw.as_posix()}"',
            'local path_output "unused"', 'local out_file "final.dta"',
            template_locals.HEAD_13, 'use "`path_in_stata\'/persons.dta", clear',
            'gen byte helper = 1', export_verify.ASSEMBLY_END,
            '*<_age_>', 'gen double age = bad_age', 'label var age "Age in years"',
            '*</_age_>', '*<_male_>', 'gen byte male = .', '*</_male_>',
            export_verify.FINAL_KEEP, 'keep id age male', export_verify.FINAL_SAVE,
            'save "`path_output\'/`out_file\'", replace', ''])
        path = self.folder / 'TST_2026_LFS_V01_M_V01_A_GLD_ALL.do'
        path.write_text(self.text)
        manifest = self.folder / 'export.json'
        manifest.write_text(json.dumps({'candidate_sha256': repair._digest(self.text),
            'dataset_sha256': export_verify._sha(data)}))
        report = self.folder / 'report.md'
        report.write_text('Stata verification has not run.\n')
        self.result = export_do.ExportResult(path, report, manifest, ('age',), {'male': 'skipped'},
            'ready_for_verification', self.survey, data,
            self.survey / 'Programs' / path.name, row_key=('id',),
            plan={'master': 'persons.dta', 'master_key': ['id'], 'steps': []})
        self.failure = {'status': 'failed', 'repairable': True, 'repair': {
            'phase': 'final_run', 'block': 'age', 'candidate_line': 12, 'r_codes': [111],
            'messages': ['variable not found']}, 'reason': 'Stata stopped.'}
        self.patch = {'explanation': 'Use the approved source variable name.',
            'edits': [{'block': 'age', 'before': 'gen double age = bad_age',
                       'after': 'gen double age = raw_age'}]}
        self.lines = []

    def session(self, verify=None, factory=None):
        return repair.RepairSession(self.result, self.failure, say=self.lines.append,
            verify=verify or (lambda result: {'status': 'passed'}), runner_factory=factory)


class Patches(Fixture):
    def test_simple_fix_keeps_labels_markers_and_skipped_block(self):
        fixed = repair.apply_edits(self.result, self.text, self.patch['edits'])
        self.assertIn('gen double age = raw_age', fixed)
        self.assertIn('label var age "Age in years"', fixed)
        self.assertIn('gen byte male = .', fixed)

    def test_conditioned_compute_and_safe_conversion_options(self):
        for line in ("replace `result' = age if (`scope' == 1) & !missing(age)",
                     'tostring age, replace format(%12.0f)',
                     'destring age, replace ignore(" ")'):
            with self.subTest(line=line):
                repair._compute_lines(line)

    def test_blocks_io_and_compute_escape_routes(self):
        bad = ['shell dir', 'quietly shell dir', 'capture replace age = 1',
            'gen age = 1; shell dir', 'gen age = 1 ///', 'gen age = 1\n}',
            'gen age = 1 /*', 'gen age = 1 // hide', 'gen age = 1\n#delimit ;',
            'gen age = filewrite("/tmp/out", "x")', 'gen age = fileread("/tmp/private")',
            "gen age = file`missing'write(\"/tmp/out\", \"x\")",
            # CHANGED (2026-10-27, check audit): 'egen age =
            # arbitrary_ado(raw_age)' left this list, because the egen
            # allow list is gone (test_functions_outside_the_old_lists_pass).
            'gen age = fileexists("/tmp/private")', 'gen age = FileRead("/tmp/private")',
            "gen age = `function'(1)",
            'egen age = group(raw_age), label', 'recode age (1=1 "bad"), gen(other)',
            'label var age "changed"', 'gen age = $ANYTHING', 'local fn filewrite',
            'rename age male\nuse "elsewhere.dta"']
        for after in bad:
            with self.subTest(after=after), self.assertRaises(ValueError):
                repair.apply_edits(self.result, self.text,
                    [{**self.patch['edits'][0], 'after': after}])

    def test_functions_outside_the_old_lists_pass(self):
        # Added (2026-10-27, check audit): the allow lists of expression and
        # egen functions are gone. The command list and the file ban stay.
        for line in ('gen double age = runiform() * 0 + raw_age',
                     'replace age = clip(raw_age, 0, 99)',
                     'egen age = rowfirst(raw_age raw_age2)',
                     'egen age = arbitrary_ado(raw_age)'):
            with self.subTest(line=line):
                repair._compute_lines(line)
        for line in ('shell dir', 'gen age = filewrite("/tmp/out", "x")',
                     'export delimited using "out.csv"'):
            with self.subTest(line=line), self.assertRaises(ValueError):
                repair._compute_lines(line)

    def test_rejects_skips_partial_lines_and_noops(self):
        for edits in ([{'block': 'male', 'before': 'gen byte male = .', 'after': 'gen byte male = 1'}],
                      [{'block': 'age', 'before': 'gen double age', 'after': 'gen double age2'}],
                      [{**self.patch['edits'][0], 'after': self.patch['edits'][0]['before']}],
                      [{'block': 'assembly', 'before': 'use "`path_in_stata\'/persons.dta", clear',
                        'after': 'use "elsewhere.dta", clear'}]):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                repair.apply_edits(self.result, self.text, edits)

    def test_an_edit_that_names_a_helper_of_the_export_is_refused(self):
        # Added (2026-10-28, readable export): the raw copies and the holds of
        # the export are plain columns now (_raw_<name>, _hold_<name>), where
        # they were tempvars that no edit could name. An edit that names one
        # is refused, and an edit with a name that only starts the same way
        # passes. The names are invented.
        result = replace(self.result, helpers=('_hold_age', '_raw_age'))
        for after in ('gen double age = _raw_age', 'replace age = _hold_age + 0',
                      'drop _raw_age'):
            with self.subTest(after=after), self.assertRaisesRegex(
                    ValueError, 'helper columns of the export'):
                repair.apply_edits(result, self.text,
                                   [{**self.patch['edits'][0], 'after': after}])
        fixed = repair.apply_edits(result, self.text,
                                   [{**self.patch['edits'][0],
                                     'after': 'gen double age = _raw_age2'}])
        self.assertIn('gen double age = _raw_age2', fixed)
        # With no helper, the same edit passes, as before.
        self.assertIn('gen double age = _raw_age', repair.apply_edits(
            self.result, self.text, [{**self.patch['edits'][0],
                                      'after': 'gen double age = _raw_age'}]))

    def test_assembly_remains_editable_after_first_patch(self):
        edits = [{'block': 'assembly', 'before': 'gen byte helper = 1', 'after': 'gen byte helper = 2'}]
        text = repair.apply_edits(self.result, self.text, edits)
        text = repair.apply_edits(self.result, text,
            [{'block': 'assembly', 'before': 'gen byte helper = 2', 'after': 'gen byte helper = 3'}])
        self.assertIn('gen byte helper = 3', text)


class Session(Fixture):
    def test_draft_is_on_disk_before_verification_and_old_iteration_survives(self):
        def verify(result):
            self.assertEqual('iteration-002', result.path.parent.name)
            self.assertTrue(result.path.is_file())
            self.assertTrue((result.path.parent / 'repair.json').is_file())
            self.assertEqual(self.text, self.result.path.read_text())
            return {'status': 'passed'}
        session = self.session(verify)
        reply = json.loads(session.dispatch('submit_export_repair', self.patch))
        self.assertEqual('saved', reply['status'], reply)
        self.assertEqual('passed', session.report['status'])
        self.assertTrue(session.should_stop())
        self.assertNotEqual(self.result.path, session.result.path)

    def test_crlf_parent_and_new_draft_use_actual_byte_hashes(self):
        self.result.path.write_bytes(self.text.replace("\n", "\r\n").encode())
        parent_hash = export_verify._sha(self.result.path)
        session = self.session()
        reply = json.loads(session.dispatch('submit_export_repair', self.patch))
        self.assertEqual('saved', reply['status'], reply)
        manifest = json.loads(session.result.manifest_path.read_text())
        self.assertEqual(parent_hash, manifest['repair']['parent_sha256'])
        self.assertEqual(export_verify._sha(session.result.path), manifest['candidate_sha256'])
        self.assertNotIn(b'\r\n', session.result.path.read_bytes())

    def test_three_refusals_stop_and_do_not_create_drafts(self):
        session = self.session()
        for _ in range(3):
            self.assertEqual('refused', json.loads(session.dispatch('wrong_tool', {}))['status'])
        self.assertTrue(session.should_stop())
        self.assertEqual(0, session.repairs)
        self.assertEqual('stopped', json.loads(session.dispatch('submit_export_repair', self.patch))['status'])

    def test_changed_inputs_stop_without_a_new_candidate(self):
        session = self.session()
        self.result.dataset_path.write_bytes(b'changed')
        reply = json.loads(session.dispatch('submit_export_repair', self.patch))
        self.assertEqual('refused', reply['status'])
        self.assertTrue(session.should_stop())
        self.assertEqual(0, session.repairs)

    def test_candidate_is_kept_if_verifier_raises(self):
        session = self.session(verify=mock.Mock(side_effect=OSError('log write failed')))
        self.assertEqual('refused', json.loads(session.dispatch('submit_export_repair', self.patch))['status'])
        self.assertTrue(session.result.path.is_file())
        self.assertIn('raw_age', session.result.path.read_text())
        self.assertTrue(self.result.path.is_file())

    def test_repeat_candidate_and_three_repair_drafts_are_bounded(self):
        session = self.session(verify=lambda result: self.failure)
        for number in range(3):
            before = 'bad_age' if not number else f'raw_age{number}'
            patch = {'explanation': 'test', 'edits': [{'block': 'age',
                'before': f'gen double age = {before}', 'after': f'gen double age = raw_age{number + 1}'}]}
            self.assertEqual('saved', json.loads(session.dispatch('submit_export_repair', patch))['status'])
        self.assertTrue(session.should_stop())
        self.assertEqual(3, session.repairs)
        self.assertEqual(4, len(list(self.folder.parent.glob('iteration-*'))))

    def test_real_chat_runner_enforces_refusal_stop_and_keeps_request_log(self):
        import readiness_chat
        from transport_control import RequestControl
        calls = []
        def factory(provider, system, tools, dispatch, observer):
            control = RequestControl()
            def turn(text):
                for number in range(30):
                    if not control.begin_request():
                        break
                    calls.append(dispatch('unknown', {}))
                    observer({'request_no': number + 1, 'status': 'completed'})
                return ''
            return readiness_chat.ChatRunner('company', system, [], turn, control=control)
        session = self.session(factory=factory)
        session.run()
        self.assertEqual(3, len(calls))
        self.assertTrue(session.audit_complete)
        self.assertEqual([], session.log_flags)
        self.assertEqual(3, len((self.folder.parent / 'repair-requests.jsonl').read_text().splitlines()))

    def test_accepted_draft_survives_transport_failure_after_submit(self):
        import readiness_chat
        from transport_control import RequestControl
        def factory(provider, system, tools, dispatch, observer):
            control = RequestControl()
            def turn(text):
                control.begin_request()
                dispatch('submit_export_repair', self.patch)
                observer({'request_no': 1, 'status': 'completed'})
                raise TimeoutError('scripted transport error')
            return readiness_chat.ChatRunner('company', system, [], turn, control=control)
        session = self.session(factory=factory)
        result, report = session.run()
        self.assertEqual('passed', report['status'])
        self.assertTrue(result.path.exists())
        self.assertTrue(session.audit_complete)

    def test_missing_request_audit_retains_verified_draft_but_marks_incomplete(self):
        import readiness_chat
        from transport_control import RequestControl
        def factory(provider, system, tools, dispatch, observer):
            control = RequestControl()
            def turn(text):
                control.begin_request()
                dispatch('submit_export_repair', self.patch)
                return ''  # An observer failure or missing request row.
            return readiness_chat.ChatRunner('company', system, [], turn, control=control)
        session = self.session(factory=factory)
        result, report = session.run()
        self.assertEqual('passed', report['status'])
        self.assertTrue(result.path.exists())
        self.assertFalse(session.audit_complete)
        # Added (2026-10-27, check audit): the gap is a flag with its count,
        # and the stop reason no longer says that the draft is kept.
        self.assertEqual([repair.LOG_GAP.format(logged=0, requests=1)], session.log_flags)
        self.assertNotIn('kept for review', session.stop_reason)
        summary = json.loads((self.folder.parent / 'repair-summary.json').read_text())
        self.assertFalse(summary['audit_complete'])
        self.assertEqual(session.log_flags, summary['log_flags'])

    def test_a_log_that_cannot_be_saved_stops_the_repair(self):
        # Added (2026-10-27, check audit): the stop of the paid loop stays. A
        # request log that cannot be saved stops every next tool call.
        session = self.session()
        session.request_log = mock.Mock(side_effect=OSError('invented disk error'))
        with self.assertRaises(OSError):
            session._observe({'request_no': 1, 'status': 'completed'})
        self.assertTrue(session.should_stop())
        self.assertFalse(session.audit_complete)
        self.assertEqual([repair.LOG_UNSAVED], session.log_flags)
        self.assertEqual('stopped', json.loads(session.dispatch('submit_export_repair', self.patch))['status'])
        self.assertEqual(0, session.repairs)


class AutomaticRun(Fixture):
    def run_export(self, reports, *, factory=None, answer=None):
        # CHANGED (2026-11-14, repair question): a failed check now asks one
        # question before the repair. A test that must repair passes
        # answer='yes'. Each other test keeps the ask that fails.
        def ask(_prompt):
            if answer is None:
                self.fail('No second confirmation should be asked.')
            return answer
        screen = plan_page.Screen(say=self.lines.append, ask=ask, plain=True)
        # CHANGED (2026-11-20, harmonized data): a passed export also runs
        # the do-file in Programs in Stata. This test has no Stata, so a
        # fake run gives the data of INVENTED counts. The exit code 0 of a
        # passed export stays. test_export_publish_run.py runs real Stata.
        made = {'status': 'passed', 'replaced': [], 'rows': 3, 'columns': 2,
                'data_path': str(self.survey / 'Data/Harmonized' / 'TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta')}
        patches = [mock.patch.object(export_do, 'export_survey', return_value=self.result),
                   mock.patch.object(export_verify, 'verify_export', side_effect=reports),
                   mock.patch.object(export_verify, 'publish_export', return_value=self.result.programs_path),
                   mock.patch.object(export_verify, 'make_harmonized', return_value=made)]
        with patches[0], patches[1], patches[2] as publish, patches[3] as harmonized:
            status = export_run.run(self.survey, screen, runner_factory=factory)
            self.assertEqual(publish.call_count, harmonized.call_count)
            return status, publish.call_count

    def test_success_is_automatic_and_opens_no_model(self):
        status, published = self.run_export([{'status': 'passed'}], factory=mock.Mock(side_effect=AssertionError('no model')))
        self.assertEqual((0, 1), (status, published))
        self.assertIn('Saving in Programs folder…', self.lines)
        self.assertTrue((self.folder.parent / 'run.jsonl').is_file())
        # Added (2026-11-20, harmonized data): the two result lines.
        start = self.lines.index('Making the harmonized data in Data/Harmonized…')
        self.assertTrue(self.lines[start - 1].startswith('Do-file ready: '))
        self.assertTrue(self.lines[-1].startswith('Harmonized data ready: '))
        self.assertTrue(self.lines[-1].endswith('_ALL.dta (3 rows, 2 columns)'))

    def test_missing_stata_or_pending_approval_does_not_call_model_or_publish(self):
        for report in ({'status': 'unavailable', 'repairable': False},):
            status, published = self.run_export([report], factory=mock.Mock(side_effect=AssertionError('no model')))
            self.assertEqual((2, 0), (status, published))
        self.result = replace(self.result, status='draft')
        status, published = self.run_export([self.failure], factory=mock.Mock(side_effect=AssertionError('no model')))
        self.assertEqual((2, 0), (status, published))

    def said(self):
        """The screen lines as one text, with the wrapped lines joined."""
        return ' '.join(' '.join(self.lines).split())

    def test_a_label_flag_publishes_with_no_repair(self):
        # Added (2026-10-27, check audit): a label difference failed the
        # verification and started a paid repair. Now it is a flag, and the
        # do-file goes to Programs.
        flags = ['age: the variable label differs from the GLD template.',
                 'male: the value labels differ from the GLD template in 2 codes.']
        status, published = self.run_export([{'status': 'passed', 'label_flags': flags}],
            factory=mock.Mock(side_effect=AssertionError('no model')))
        self.assertEqual((0, 1), (status, published))
        said = self.said()
        self.assertIn('flag 2 labels differ from the expected labels. The do-file keeps them, '
                      'and the report lists each one.', said)
        for flag in flags:
            self.assertIn('- ' + flag, said)
        self.assertIn('      - age: the variable label differs from the GLD template.', self.lines)
        self.assertIn('Saving in Programs folder…', self.lines)
        events = [json.loads(line) for line in (self.folder.parent / 'run.jsonl').read_text().splitlines()]
        self.assertEqual(('published', 2), (events[-1]['event'], events[-1]['label_flags']))

    def test_a_gap_in_the_repair_log_publishes_the_verified_do_file(self):
        # Added (2026-10-27, check audit): a gap in the repair request log
        # kept a do-file that passed Stata in Work. Now it is a flag.
        import readiness_chat
        from transport_control import RequestControl
        def factory(provider, system, tools, dispatch, observer):
            control = RequestControl()
            def turn(text):
                control.begin_request()
                dispatch('submit_export_repair', self.patch)
                return ''  # No request row.
            return readiness_chat.ChatRunner('company', system, [], turn, control=control)
        status, published = self.run_export([self.failure, {'status': 'passed'}], factory=factory,
                                             answer='yes')
        self.assertEqual((0, 1), (status, published))
        said = self.said()
        self.assertIn('flag ' + repair.LOG_GAP.format(logged=0, requests=1), said)
        self.assertIn(export_run.LOG_GAP_NOTE, said)
        self.assertNotIn('stays in Work', said)
        self.assertIn('Do-file ready:', said)
        events = [json.loads(line) for line in (self.folder.parent / 'run.jsonl').read_text().splitlines()]
        finished = next(event for event in events if event['event'] == 'repair_finished')
        self.assertFalse(finished['audit_complete'])
        self.assertEqual(('published', False), (events[-1]['event'], events[-1]['repair_log_complete']))

    def test_a_stata_error_still_starts_the_repair(self):
        # Added (2026-10-27, check audit): the repair of a Stata error
        # stays. A repair with no verified do-file publishes nothing.
        import readiness_chat
        from transport_control import RequestControl
        built = []
        def factory(provider, system, tools, dispatch, observer):
            built.append(provider)
            return readiness_chat.ChatRunner('company', system, [], lambda text: '',
                                             control=RequestControl())
        status, published = self.run_export([self.failure], factory=factory, answer='yes')
        self.assertEqual((2, 0), (status, published))
        self.assertEqual(['company'], built)
        self.assertIn('Stata found a problem. The agent is checking where it stopped…', self.lines)

    def test_a_draft_with_no_standard_name_gets_no_repair_and_stays_in_work(self):
        # Added (2026-10-27, check audit): the export stopped with no draft
        # for such folder names. Now the draft has a fallback name, Stata
        # checks it for free, and it stays in Work.
        flag = export_do.NAME_FLAG.format(name='TST_2026_LFS_ALL.do')
        self.result = replace(self.result, name_flag=flag, programs_path=None)
        no_model = mock.Mock(side_effect=AssertionError('no model'))
        status, published = self.run_export([self.failure], factory=no_model)
        self.assertEqual((2, 0), (status, published))
        said = self.said()
        self.assertIn('flag ' + flag, said)
        self.assertNotIn('billable requests', said)
        self.assertNotIn('The agent is checking', said)
        self.lines.clear()
        status, published = self.run_export([{'status': 'passed'}], factory=no_model)
        self.assertEqual((2, 0), (status, published))
        said = self.said()
        self.assertIn('Stata checks passed.', said)
        self.assertIn('flag ' + export_run.NAME_STAYS, said)
        self.assertNotIn('Saving in Programs folder', said)

    def test_a_flag_line_wraps_under_its_first_letter_with_no_cut(self):
        # Added (2026-10-27, check audit): the screen layout of a flag.
        screen = plan_page.Screen(say=self.lines.append, plain=True)
        text = ' '.join(['word'] * 40)
        export_run._flag(screen, text, ['sub ' * 30])
        self.assertTrue(self.lines[0].startswith('flag  word'))
        self.assertTrue(all(line.startswith('      ') for line in self.lines[1:]))
        self.assertTrue(all(len(line) <= export_run.LINE_LIMIT for line in self.lines))
        self.assertNotIn('...', '\n'.join(self.lines))
        subs = [line for line in self.lines if line.lstrip().startswith('-')]
        self.assertEqual(1, len(subs))
        head = self.lines[:self.lines.index(subs[0])]
        self.assertGreater(len(head), 1)
        self.assertEqual(['flag'] + ['word'] * 40, ' '.join(head).split())
        self.assertTrue(subs[0].startswith('      - sub'))
        follow = self.lines[self.lines.index(subs[0]) + 1:]
        self.assertTrue(follow and all(line.startswith('        sub') for line in follow))
        self.assertEqual(['-'] + ['sub'] * 30, ' '.join([subs[0], *follow]).split())


if __name__ == '__main__':
    unittest.main()
