"""Reuse recommendations remain agentic, grounded, durable and reviewable."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare_assessment as assessment
import compare_session as session


def packet():
    return {
        'schema': 'gld-reuse-assessment-input/1', 'input_revision': 'a' * 64,
        'reference_survey': 'XYZ_2030_LFS', 'target_survey': 'XYZ_2031_LFS',
        'requested_variables': ['age'], 'variables': [], 'new_sources': [],
        'reference_program': {'id': 'reference-do', 'text': 'gen age = Age\n',
                              'sha256': 'b' * 64, 'file': 'prior.do'},
        'profiles': {
            'old-age': {'id': 'old-age', 'side': 'reference', 'dataset': 'persons.dta',
                        'variable': 'Age', 'label': 'Age in years', 'storage': 'number',
                        'statistics': {'rows': 100}, 'value_labels': {}},
            'new-age': {'id': 'new-age', 'side': 'target', 'dataset': 'persons.dta',
                        'variable': 'Age', 'label': 'Age in years', 'storage': 'number',
                        'statistics': {'rows': 105}, 'value_labels': {}}},
        'documents': [], '_document_paths': {}, 'observations': []}


def decision():
    return {'variable': 'age', 'route': 'reuse', 'reason': 'Both record age in completed years.',
            'source_alignments': [{'reference': {'dataset': 'persons.dta', 'variable': 'Age'},
                'target': [{'dataset': 'persons.dta', 'variable': 'Age'}],
                'role': 'value', 'relationship': 'equivalent',
                'evidence': [{'kind': 'profile', 'ref': 'old-age'}, {'kind': 'profile', 'ref': 'new-age'}]}],
            'adjustments': [], 'gaps': [], 'evidence': [{'kind': 'reference_code', 'ref': 'reference-do',
                                                        'line_start': 1, 'line_end': 1}]}


def answer():
    return {'schema': assessment.SCHEMA, 'input_revision': 'a' * 64,
            'recommendation': 'Reuse the age construction; execution remains pending.',
            'variables': [decision()], 'new_source_review': [], 'shared_setup': []}


class Validation(unittest.TestCase):
    def test_accepts_reasoned_reuse_without_statistical_threshold(self):
        data = packet()
        data['profiles']['new-age']['statistics'] = {'rows': 100, 'mean': 70}
        data['profiles']['old-age']['statistics'] = {'rows': 100, 'mean': 20}
        self.assertEqual('reuse', assessment.validate_assessment(answer(), data)['variables'][0]['route'])

    def test_all_requested_variables_exactly_once(self):
        for rows in ([], [decision(), decision()]):
            data = answer(); data['variables'] = rows
            with self.subTest(rows=rows), self.assertRaises(assessment.AssessmentError):
                assessment.validate_assessment(data, packet())

    def test_unknown_and_ambiguous_dataset_source_is_not_invented(self):
        data = answer(); data['variables'][0]['source_alignments'][0]['target'][0]['dataset'] = 'other.dta'
        with self.assertRaisesRegex(assessment.AssessmentError, 'Unknown target source'):
            assessment.validate_assessment(data, packet())

    def test_reference_and_document_citations_are_confined(self):
        # CHANGED (2026-10-22, reuse review fix): a citation of code lines
        # past the end of the program is a check of evidence. It now gives a
        # flag in the saved decision and no refusal (owner, 2026-10-22:
        # "avoid too much strictness in the guardrails"). An id outside the
        # packet still refuses. Before, the line case refused too.
        for evidence in ({'kind': 'profile', 'ref': 'invented'},
                         {'kind': 'reference_code', 'ref': 'other-do', 'line_end': 1},
                         {'kind': 'questionnaire', 'ref': '/etc/passwd', 'page': 1}):
            data = answer(); data['variables'][0]['evidence'] = [evidence]
            with self.subTest(evidence=evidence), self.assertRaises(assessment.AssessmentError):
                assessment.validate_assessment(data, packet())
        data = answer()
        data['variables'][0]['evidence'] = [{'kind': 'reference_code', 'ref': 'reference-do', 'line_end': 10}]
        got = assessment.validate_assessment(data, packet())['variables'][0]
        self.assertEqual(['Cites lines 1 to 10 of the reference do-file, which has 1 lines.'],
                         got['flags'])
        self.assertNotIn('flags', assessment.validate_assessment(answer(), packet())['variables'][0])

    def test_reuse_needs_compatible_alignments_and_explicit_changes(self):
        for change in ('different', 'unresolved'):
            data = answer(); data['variables'][0]['source_alignments'][0]['relationship'] = change
            with self.assertRaises(assessment.AssessmentError):
                assessment.validate_assessment(data, packet())
        data = answer(); data['variables'][0]['route'] = 'reuse_recoded'
        with self.assertRaises(assessment.AssessmentError):
            assessment.validate_assessment(data, packet())

    def test_reuse_cannot_omit_an_input_condition(self):
        # CHANGED (2026-10-22, reuse review fix): an input of the previous
        # bundle with no alignment now gives a flag that names the input,
        # and no refusal. The local parser makes the list, so it can name an
        # input that the construction does not need. An input with no
        # alignment keeps the variable out of a code card, so Fill checks it.
        # Before, the test asserted the refusal 'full previous source bundle'.
        data = packet()
        data['variables'] = [{'variable': 'age', 'inputs': [{'record': 'age-input'}]}]
        data['observations'] = [{'id': 'age-input', 'reference': 'old-age', 'target': 'new-age'}]
        value = answer(); value['variables'][0]['source_alignments'] = []
        got = assessment.validate_assessment(value, data)['variables'][0]
        self.assertEqual(['The decision does not align the previous input persons.dta: Age, '
                          'so Fill checks the construction.'], got['flags'])
        aligned = assessment.validate_assessment(answer(), data)['variables'][0]
        self.assertNotIn('flags', aligned)

    def test_unchanged_reuse_cannot_hide_an_adjustment(self):
        value = answer()
        value['variables'][0]['source_alignments'][0]['relationship'] = 'equivalent_with_adjustments'
        with self.assertRaisesRegex(assessment.AssessmentError, 'edit route'):
            assessment.validate_assessment(value, packet())

    def test_every_new_source_needs_a_disposition(self):
        data = packet(); data['new_sources'] = [{'dataset': 'persons.dta', 'variable': 'ExactAge'}]
        with self.assertRaisesRegex(assessment.AssessmentError, 'each listed new target source'):
            assessment.validate_assessment(answer(), data)

    def test_same_names_in_new_file_are_reviewed_and_private_values_withheld(self):
        import compare_typology
        from types import SimpleNamespace as NS
        old = NS(file=lambda: 'old.dta', name='Age')
        new = NS(file=lambda: 'extra.dta', name='Age')
        raw = {'id': 'r1', 'changes': [{'code': 'C1', 'text': 'new code SECRET-ID', 'values': {'new': ['SECRET-ID']}}],
               'notes': [], 'reference': None,
               'new': {'file': 'extra.dta', 'name': 'Age', 'label': 'Person identifier',
                       'storage': 'number', 'stats': {'rows': 2}, 'value_labels': {'SECRET-ID': 'private'}}}
        record = NS(id='r1', kind='identifier', reference=None, new=new, as_dict=lambda: raw)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'prior.do'; path.write_text('gen age = Age\n')
            result = NS(comparison=NS(records=[record], pairs=[], reference_only=[], new_only=[]),
                        variables=[], do_file=path, do_sha256=assessment.hashlib.sha256(path.read_bytes()).hexdigest(),
                        reference=NS(name='XYZ_2030_LFS'), new=NS(name='XYZ_2031_LFS'),
                        ref_master=Path(tmp), new_master=Path(tmp), assembly=[], unloaded=[])
            with mock.patch.object(assessment, '_documents', return_value=([], {}, [])):
                got = assessment.build_packet(result)
            self.assertEqual([{'dataset': 'extra.dta', 'variable': 'Age'}], got['new_sources'])
            self.assertNotIn('SECRET-ID', json.dumps(got))

    # Added (2026-10-22, reuse review fix): the value labels of a profile
    # pass the privacy gate of Fill, at most 40 codes. The names are
    # invented.
    def labelled_profile(self, codes, *, labels=None):
        from types import SimpleNamespace as NS
        names = {str(code): f'Interviewer Person{code:02d}' for code in range(1, codes + 1)}
        new = NS(file=lambda: 'staff.dta', name='ENUM')
        raw = {'id': 'r1', 'changes': [], 'notes': [], 'reference': None,
               'new': {'file': 'staff.dta', 'name': 'ENUM', 'label': 'Interviewer code',
                       'storage': 'number', 'stats': {'kind': 'number', 'rows': 500, 'distinct': codes},
                       'value_labels': names if labels is None else labels}}
        record = NS(id='r1', kind='number', reference=None, new=new, as_dict=lambda: raw)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'prior.do'; path.write_text('gen age = Age\n')
            result = NS(comparison=NS(records=[record], pairs=[], reference_only=[], new_only=[]),
                        variables=[], do_file=path, do_sha256=assessment.hashlib.sha256(path.read_bytes()).hexdigest(),
                        reference=NS(name='XYZ_2030_LFS'), new=NS(name='XYZ_2031_LFS'),
                        ref_master=Path(tmp), new_master=Path(tmp), assembly=[], unloaded=[])
            with mock.patch.object(assessment, '_documents', return_value=([], {}, [])):
                got = assessment.build_packet(result)
        return next(iter(got['profiles'].values())), json.dumps(got)

    def test_a_column_with_41_codes_sends_no_value_label(self):
        profile, text = self.labelled_profile(41)
        self.assertEqual({}, profile['value_labels'])
        self.assertEqual('it has more than 40 distinct values', profile['codes_withheld'])
        self.assertNotIn('Interviewer Person', text)

    def test_a_column_with_40_codes_still_sends_its_value_labels(self):
        profile, _text = self.labelled_profile(40)
        self.assertEqual(40, len(profile['value_labels']))
        self.assertEqual('Interviewer Person40', profile['value_labels']['40'])
        self.assertNotIn('codes_withheld', profile)

    def test_more_than_40_labels_on_few_codes_send_no_value_label(self):
        many = {str(code): f'Interviewer Person{code:02d}' for code in range(1, 61)}
        profile, text = self.labelled_profile(12, labels=many)
        self.assertEqual({}, profile['value_labels'])
        self.assertEqual('it has more than 40 value labels', profile['codes_withheld'])
        self.assertNotIn('Interviewer Person', text)

    def test_document_selection_stays_inside_the_selected_master(self):
        from pypdf import PdfWriter
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root / 'XYZ_2030_LFS_V01_M'
            newer = root / 'XYZ_2030_LFS_V02_M'
            for master, name in ((old, 'old-questionnaire.pdf'), (newer, 'new-questionnaire.pdf')):
                folder = master / 'Doc/Questionnaires'; folder.mkdir(parents=True)
                writer = PdfWriter(); writer.add_blank_page(width=300, height=300)
                with (folder / name).open('wb') as handle: writer.write(handle)
            found, paths, notes = assessment._documents(old, 'reference', [])
            self.assertEqual(['Doc/Questionnaires/old-questionnaire.pdf'], [item['ref'] for item in found])
            self.assertTrue(all(Path(path).is_relative_to(old.resolve()) for path in paths.values()))

    def test_schema_itself_is_valid(self):
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(assessment.schema())


class FakeRunner:
    def __init__(self, dispatch, observer, action):
        self.dispatch, self.observer, self.action = dispatch, observer, action
        self.requests = 0
        self.stop = lambda: False
    def configure_limits(self, *, max_requests, should_stop):
        self.limit, self.stop = max_requests, should_stop
    def run_turn(self, text, retry_text=None):
        return self.action(self)
    def usage(self):
        return {'requests': self.requests, 'input_tokens': 0, 'output_tokens': 0}
    def request(self, name, args):
        if self.stop() or self.requests >= self.limit:
            return None
        self.requests += 1
        reply = self.dispatch(name, args)
        self.observer({'request_no': self.requests, 'status': 'completed',
                       'input_tokens': 0, 'output_tokens': 0})
        return reply


class Session(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / 'reuse'
        self.packet = packet()
    def build(self, action):
        def factory(provider, prompt, tools, dispatch, *, observer):
            self.assertEqual('company', provider)
            self.assertIn('read_comparison_profiles', [tool['name'] for tool in tools])
            return FakeRunner(dispatch, observer, action)
        return session.AssessmentSession(self.packet, self.folder, runner_factory=factory)

    def test_saved_before_accepted_and_no_repeat_paid_request(self):
        def action(runner):
            reply = json.loads(runner.request('submit_assessment', answer()))
            self.assertEqual('accepted', reply['status'])
            self.assertTrue((self.folder / 'assessment.json').is_file())
        got = self.build(action).run()
        with mock.patch.object(session, 'AssessmentSession', side_effect=AssertionError('must not create client')):
            self.assertEqual(got, session.run_assessment(None, self.folder, packet=self.packet))

    def test_transport_timeout_and_ctrl_c_after_acceptance_keep_proposal(self):
        for fault in (TimeoutError(), RuntimeError('HTTP 502'), KeyboardInterrupt()):
            with self.subTest(fault=type(fault).__name__):
                def action(runner):
                    runner.request('submit_assessment', answer())
                    raise fault
                got = self.build(action).run()
                self.assertEqual('age', got['variables'][0]['variable'])
                self.assertEqual(got, assessment.load_saved_assessment(self.folder, self.packet))

    def test_audit_failure_after_acceptance_does_not_discard(self):
        held = self.build(lambda runner: runner.request('submit_assessment', answer()))
        held.request_log = mock.Mock(side_effect=OSError('locked'))
        held.request_log.records = 0
        self.assertEqual('age', held.run()['variables'][0]['variable'])
        self.assertFalse(held.audit_complete)
        self.assertTrue((self.folder / 'assessment.json').is_file())

    def test_three_refusals_stop_the_model(self):
        def action(runner):
            for _ in range(50):
                runner.request('submit_assessment', {**answer(), 'input_revision': 'b' * 64})
        held = self.build(action)
        with self.assertRaises(assessment.AssessmentError):
            held.run()
        self.assertEqual(3, held.runner.requests)

    def test_three_no_tool_progress_requests_stop(self):
        def action(runner):
            for _ in range(50):
                if runner.stop(): break
                runner.requests += 1
                runner.observer({'request_no': runner.requests, 'status': 'completed'})
        held = self.build(action)
        with self.assertRaises(assessment.AssessmentError): held.run()
        self.assertEqual(3, held.runner.requests)

    def test_new_read_resets_refusal_count(self):
        # CHANGED (2026-10-22, reuse review fix): refusals count per
        # request, as in section_session, so the test sends each call in
        # its own request (dispatch, then the request record). Before, it
        # counted two refusals from two calls with no request.
        held = self.build(lambda _: None)
        for _ in range(2):
            held.dispatch('unknown', {})
            held._observe({'request_no': held.requests + 1, 'status': 'completed'})
        self.assertEqual(2, held.refusals)
        held.dispatch('read_comparison_profiles', {'profile_ids': ['new-age']})
        held._observe({'request_no': held.requests + 1, 'status': 'completed'})
        self.assertEqual(0, held.refusals)
        self.assertFalse(held.should_stop())

    def test_three_refused_calls_of_one_request_count_once(self):
        held = self.build(lambda _: None)
        for _ in range(3):
            held.dispatch('unknown', {})
            self.assertFalse(held.should_stop())
        held._observe({'request_no': 1, 'status': 'completed'})
        self.assertEqual(1, held.refusals)
        self.assertFalse(held.should_stop())
        for number in (2, 3):
            held.dispatch('unknown', {})
            held._observe({'request_no': number, 'status': 'completed'})
        self.assertTrue(held.should_stop())

    def test_batch_is_durable_before_completion_and_can_resume(self):
        held = self.build(lambda _: None)
        reply = json.loads(held.dispatch('record_variable_assessments', {'variables': [decision()]}))
        self.assertEqual('accepted', reply['status'])
        resumed = self.build(lambda runner: runner.request('finish_assessment', {
            'recommendation': 'Reuse with target checks pending.', 'new_source_review': [], 'shared_setup': []}))
        self.assertEqual(['age'], list(resumed.saved_variables))
        self.assertEqual('age', resumed.run()['variables'][0]['variable'])

    def test_stale_checkpoint_not_reused(self):
        # CHANGED (2026-10-22, reuse review fix): a draft row is stale only
        # when an input that it cites changed (here the reference do-file),
        # and the stale row stays in the draft after the next save. Before,
        # a new input_revision alone dropped every row and the next save
        # overwrote it. The other direction is
        # test_a_draft_row_with_unchanged_cited_inputs_is_reused.
        held = self.build(lambda _: None)
        held.dispatch('record_variable_assessments', {'variables': [decision()]})
        self.packet['reference_program']['sha256'] = 'd' * 64
        resumed = self.build(lambda _: None)
        self.assertEqual({}, resumed.saved_variables)
        self.batch_packet()
        reply = json.loads(resumed.dispatch('record_variable_assessments',
                                            {'variables': [self.other('sex')]}))
        self.assertEqual('accepted', reply['status'])
        rows = json.loads((self.folder / 'assessment-draft.json').read_text())['rows']
        self.assertEqual(['age', 'sex'], [row['decision']['variable'] for row in rows])
        self.assertEqual('b' * 64, rows[0]['inputs'][0]['sha256'])

    def test_a_draft_row_with_unchanged_cited_inputs_is_reused(self):
        held = self.build(lambda _: None)
        held.dispatch('record_variable_assessments', {'variables': [decision()]})
        self.packet['input_revision'] = 'd' * 64
        self.packet['raw_files'] = {'target': [{'file': 'other.dta', 'sha256': 'e' * 64}]}
        self.assertEqual(['age'], list(self.build(lambda _: None).saved_variables))

    def test_the_draft_of_before_is_kept_and_not_used(self):
        self.folder.mkdir(parents=True)
        old = {'input_revision': 'a' * 64, 'variables': [decision()], 'read_document_pages': []}
        (self.folder / 'assessment-draft.json').write_text(json.dumps(old))
        resumed = self.build(lambda _: None)
        self.assertEqual({}, resumed.saved_variables)
        self.batch_packet()
        resumed.dispatch('record_variable_assessments', {'variables': [self.other('sex')]})
        rows = json.loads((self.folder / 'assessment-draft.json').read_text())['rows']
        self.assertEqual([None, 'age'], [rows[0]['inputs'], rows[0]['decision']['variable']])

    def test_changed_inputs_keep_accepted_assessment_but_prevent_application(self):
        raw = Path(self.temp.name) / 'raw.dta'
        raw.write_bytes(b'original fixture')
        info = raw.stat()
        self.packet['_input_files'] = [{'path': str(raw),
            'sha256': assessment.hashlib.sha256(raw.read_bytes()).hexdigest(),
            'size': info.st_size, 'mtime_ns': info.st_mtime_ns}]
        def action(runner):
            runner.request('submit_assessment', answer())
            raw.write_bytes(b'changed fixture')
        with self.assertRaisesRegex(assessment.AssessmentError, 'inputs changed'):
            self.build(action).run()
        self.assertTrue((self.folder / 'assessment.json').is_file())
        self.assertFalse(json.loads((self.folder / 'assessment-status.json').read_text())['current'])

    def test_new_input_module_prevents_stale_application(self):
        # CHANGED (2026-10-22, reuse review fix): the folder lists left the
        # key, so a new file in a folder during the session no longer stops
        # the accepted assessment. The next harmonize-compare compares the
        # new module, names it as a changed input and asks about a new
        # assessment (test_reuse_command.py). Before, the test asserted
        # 'inputs changed' from a folder list.
        folder = Path(self.temp.name) / 'Data/Original'; folder.mkdir(parents=True)
        def action(runner):
            runner.request('submit_assessment', answer())
            (folder / 'new-module.dta').write_bytes(b'new fixture module')
        self.assertEqual('age', self.build(action).run()['variables'][0]['variable'])
        self.assertTrue((self.folder / 'assessment.json').is_file())
        self.assertNotIn('_input_directories', self.packet)

    def test_same_bytes_with_a_new_timestamp_do_not_invalidate_acceptance(self):
        import os
        raw = Path(self.temp.name) / 'raw.dta'; raw.write_bytes(b'original fixture')
        info = raw.stat()
        self.packet['_input_files'] = [{'path': str(raw),
            'sha256': assessment.hashlib.sha256(raw.read_bytes()).hexdigest(),
            'size': info.st_size, 'mtime_ns': info.st_mtime_ns}]
        def action(runner):
            runner.request('submit_assessment', answer())
            os.utime(raw, ns=(info.st_atime_ns, info.st_mtime_ns + 1000000000))
        self.assertEqual('age', self.build(action).run()['variables'][0]['variable'])

    def test_continues_the_same_runner_after_a_transport_turn_pause(self):
        calls = []
        def action(runner):
            calls.append(runner)
            if len(calls) == 1:
                runner.request('read_comparison_profiles', {'profile_ids': ['old-age']})
            else:
                runner.request('submit_assessment', answer())
        self.assertEqual('age', self.build(action).run()['variables'][0]['variable'])
        self.assertEqual(2, len(calls))
        self.assertIs(calls[0], calls[1])

    def batch_packet(self):
        self.packet['requested_variables'] = ['age', 'sex', 'urban', 'region']
        self.packet['variables'] = []

    def other(self, name, page=None):
        row = {'variable': name, 'route': 'find_fill', 'reason': 'Needs a source.',
               'source_alignments': [], 'adjustments': [], 'gaps': [],
               'evidence': [{'kind': 'reference_code', 'ref': 'reference-do'}]}
        if page is not None:
            row['evidence'] = [{'kind': 'reference_code', 'ref': 'reference-do', 'line_start': page}]
        return row

    def test_one_bad_row_does_not_refuse_the_batch(self):
        self.batch_packet()
        held = self.build(lambda _: None)
        rows = [decision(), self.other('sex'), self.other('urban'), self.other('region', page=0)]
        reply = json.loads(held.dispatch('record_variable_assessments', {'variables': rows}))
        held._observe({'request_no': 1, 'status': 'completed'})
        self.assertEqual('accepted', reply['status'])
        self.assertEqual(['age', 'sex', 'urban'], reply['saved_variables'])
        self.assertEqual(['region'], reply['remaining_variables'])
        self.assertEqual('region', reply['refused'][0]['variable'])
        self.assertIn('line_start', reply['refused'][0]['reason'])
        self.assertEqual((0, 0), (held.no_progress, held.refusals))
        saved = json.loads((self.folder / 'assessment-draft.json').read_text())
        self.assertEqual(3, len(saved['rows']))

    def test_a_batch_with_no_valid_row_refuses_and_names_each_row(self):
        self.batch_packet()
        held = self.build(lambda _: None)
        reply = json.loads(held.dispatch('record_variable_assessments', {
            'variables': [self.other('sex', page=0), {'route': 'reuse'}]}))
        held._observe({'request_no': 1, 'status': 'completed'})
        self.assertEqual('refused', reply['status'])
        self.assertIn('sex: ', reply['reason'])
        self.assertIn('row 2: ', reply['reason'])
        self.assertEqual((1, 1), (held.no_progress, held.refusals))
        self.assertFalse((self.folder / 'assessment-draft.json').exists())

    def pdf(self, pages=3):
        from pypdf import PdfWriter
        pdf = Path(self.temp.name) / 'questionnaire.pdf'
        writer = PdfWriter()
        for _ in range(pages):
            writer.add_blank_page(width=300, height=300)
        with pdf.open('wb') as handle:
            writer.write(handle)
        self.packet['documents'] = [{'id': 'target-q', 'ref': 'Doc/q.pdf', 'kind': 'pdf',
            'side': 'target', 'pages': pages, 'sha256': assessment.hashlib.sha256(pdf.read_bytes()).hexdigest()}]
        self.packet['_document_paths'] = {'target-q': str(pdf)}

    def cites(self, page):
        row = decision()
        row['evidence'].append({'kind': 'questionnaire', 'ref': 'target-q', 'page': page})
        return row

    def test_an_unread_cited_page_is_saved_with_a_flag(self):
        self.pdf()
        held = self.build(lambda _: None)
        reply = json.loads(held.dispatch('record_variable_assessments', {'variables': [self.cites(2)]}))
        self.assertEqual('accepted', reply['status'])
        flag = 'Cites page 2 of target-q, which the session did not read.'
        self.assertEqual({'age': [flag]}, reply['flags'])
        self.assertEqual([flag], held.saved_variables['age']['flags'])

    def test_a_read_cited_page_has_no_flag_and_the_read_is_saved_at_once(self):
        self.pdf()
        held = self.build(lambda _: None)
        held.dispatch('read_questionnaire_pages', {'document_id': 'target-q', 'pages': [2]})
        draft = json.loads((self.folder / 'assessment-draft.json').read_text())
        self.assertIn('target-q', json.dumps(draft['read_document_pages']))
        resumed = self.build(lambda _: None)
        self.assertIn(('target-q', 2), resumed.read_document_pages)
        reply = json.loads(resumed.dispatch('record_variable_assessments', {'variables': [self.cites(2)]}))
        self.assertEqual('accepted', reply['status'])
        self.assertNotIn('flags', reply)
        self.assertNotIn('flags', resumed.saved_variables['age'])

    def test_a_page_past_the_end_is_saved_with_a_flag(self):
        self.pdf(pages=3)
        held = self.build(lambda _: None)
        reply = json.loads(held.dispatch('record_variable_assessments', {'variables': [self.cites(12)]}))
        self.assertEqual('accepted', reply['status'])
        self.assertEqual(['Cites page 12 of target-q, which has 3 pages.'], reply['flags']['age'])

    def test_finish_keeps_the_flags_and_the_report_shows_them(self):
        self.pdf()
        held = self.build(lambda runner: runner.request('finish_assessment', {
            'recommendation': 'Reuse with checks pending.', 'new_source_review': [], 'shared_setup': []}))
        held.dispatch('record_variable_assessments', {'variables': [self.cites(2)]})
        got = held.run()
        self.assertEqual(['Cites page 2 of target-q, which the session did not read.'],
                         got['variables'][0]['flags'])
        saved = json.loads((self.folder / 'assessment.json').read_text())
        self.assertEqual(got['variables'][0]['flags'], saved['variables'][0]['flags'])

    def saved(self, **change):
        self.packet['raw_files'] = {'reference': [{'file': 'persons.dta', 'sha256': '1' * 64}],
                                    'target': [{'file': 'persons.dta', 'sha256': '2' * 64}]}
        self.packet['input_revision'] = assessment.input_revision(self.packet)
        self.build(lambda runner: runner.request('submit_assessment', {
            **answer(), 'input_revision': self.packet['input_revision']})).run()
        for key, value in change.items():
            self.packet[key] = value
        return assessment.read_saved(self.folder, self.packet)

    def test_saved_inputs_are_the_do_file_the_raw_files_and_the_read_documents(self):
        self.pdf()
        held = self.build(lambda _: None)
        held.dispatch('read_questionnaire_pages', {'document_id': 'target-q', 'pages': [1]})
        other = Path(self.temp.name) / 'other.txt'
        other.write_text('An unread note.')
        self.packet['documents'].append({'id': 'target-q2', 'ref': 'Doc/other.txt', 'kind': 'file',
            'side': 'target', 'pages': 1, 'size': other.stat().st_size,
            'sha256': assessment.hashlib.sha256(other.read_bytes()).hexdigest()})
        self.packet['_document_paths']['target-q2'] = str(other)
        got = self.saved()
        kinds = sorted((item['kind'], item['name']) for item in
                       json.loads((self.folder / 'assessment.json').read_text())['inputs'])
        self.assertEqual([('data', 'persons.dta'), ('data', 'persons.dta'),
                          ('document', 'Doc/q.pdf'), ('program', 'prior.do')], kinds)
        self.assertEqual([], got.changed)
        self.assertEqual('age', assessment.load_saved_assessment(self.folder, self.packet)['variables'][0]['variable'])

    def test_a_document_that_the_assessment_did_not_use_is_not_an_input(self):
        self.pdf()
        documents = copy.deepcopy(self.packet['documents'])
        documents[0]['sha256'] = '8' * 64
        got = self.saved(documents=documents)
        self.assertEqual([], got.changed)
        self.assertIsNotNone(assessment.load_saved_assessment(self.folder, self.packet))

    def test_a_changed_cited_input_loads_with_its_name_and_a_flag(self):
        got = self.saved()
        self.packet['raw_files']['target'][0]['sha256'] = '3' * 64
        self.packet['input_revision'] = assessment.input_revision(self.packet)
        got = assessment.read_saved(self.folder, self.packet)
        self.assertEqual('age', got.assessment['variables'][0]['variable'])
        self.assertEqual(['the target file persons.dta'], [label for _key, label in got.changed])
        self.assertEqual(['the target file persons.dta'], assessment.decision_changes(
            got.assessment['variables'][0], got.changed, self.packet))
        self.assertIsNone(assessment.load_saved_assessment(self.folder, self.packet))

    def test_an_added_raw_file_is_a_changed_input_that_no_decision_cites(self):
        self.saved()
        self.packet['raw_files']['target'].append({'file': 'extra.dta', 'sha256': '4' * 64})
        got = assessment.read_saved(self.folder, self.packet)
        self.assertEqual(['the target file extra.dta'], [label for _key, label in got.changed])
        self.assertEqual([], assessment.decision_changes(got.assessment['variables'][0],
                                                         got.changed, self.packet))

    def test_the_key_leaves_out_the_prompt_the_schema_and_local_translation(self):
        self.packet['raw_files'] = {'target': [{'file': 'persons.dta', 'sha256': '2' * 64}]}
        first = assessment.input_revision(self.packet)
        self.packet['variables'] = [{'variable': 'age', 'local_translation': {'available': False}}]
        self.packet['assessment_prompt_sha256'] = '5' * 64
        self.assertEqual(first, assessment.input_revision(self.packet))
        self.packet['reference_program']['sha256'] = '6' * 64
        self.assertNotEqual(first, assessment.input_revision(self.packet))

    def test_an_assessment_saved_with_no_record_of_its_inputs_loads_with_one_flag(self):
        self.folder.mkdir(parents=True)
        (self.folder / 'assessment.json').write_text(json.dumps(answer()))
        got = assessment.read_saved(self.folder, self.packet)
        self.assertEqual('age', got.assessment['variables'][0]['variable'])
        self.assertEqual(assessment.NO_RECORD, assessment.changes_line(got.changed))
        self.assertEqual([assessment.NO_RECORD], assessment.change_flags(
            got.assessment['variables'][0], got.changed, self.packet))
        self.assertIsNone(assessment.load_saved_assessment(self.folder, self.packet))

    def test_a_saved_answer_that_the_schema_refuses_does_not_load_and_says_why(self):
        self.folder.mkdir(parents=True)
        (self.folder / 'assessment.json').write_text(json.dumps({**answer(), 'route_table': {}}))
        got = assessment.read_saved(self.folder, self.packet)
        self.assertIsNone(got.assessment)
        self.assertIn('current schema', got.problem)

    def test_a_saved_decision_that_fails_a_new_check_loads_with_a_flag(self):
        self.saved()
        saved = json.loads((self.folder / 'assessment.json').read_text())
        saved['variables'][0]['route'] = 'fill'
        saved['variables'][0]['source_alignments'][0]['target'] = []
        self.packet['variables'] = [{'variable': 'age', 'inputs': [{'record': 'x'}]}]
        (self.folder / 'assessment.json').write_text(json.dumps(saved))
        got = assessment.read_saved(self.folder, self.packet)
        self.assertEqual([], got.changed)
        self.assertIn('does not pass the current check', got.assessment['variables'][0]['flags'][0])

    def test_tool_cannot_open_arbitrary_file_or_read_raw_rows(self):
        held = self.build(lambda _: None)
        for name, arguments in [('read_questionnaire_pages', {'document_id': '/etc/passwd', 'pages': [1]}),
                                ('run_python', {'code': 'print(raw_data)'}),
                                ('read_comparison_profiles', {'profile_ids': ['../person']})]:
            self.assertEqual('refused', json.loads(held.dispatch(name, arguments))['status'])

    def test_scanned_pdf_page_is_returned_as_attachment(self):
        from pypdf import PdfWriter
        from transport_control import ToolResult
        pdf = Path(self.temp.name) / 'questionnaire.pdf'
        writer = PdfWriter(); writer.add_blank_page(width=300, height=300)
        with pdf.open('wb') as handle: writer.write(handle)
        self.packet['documents'] = [{'id': 'target-questionnaire', 'ref': pdf.name, 'kind': 'pdf',
            'side': 'target', 'pages': 1, 'sha256': assessment.hashlib.sha256(pdf.read_bytes()).hexdigest()}]
        self.packet['_document_paths'] = {'target-questionnaire': str(pdf)}
        held = self.build(lambda _: None)
        got = held.dispatch('read_questionnaire_pages', {'document_id': 'target-questionnaire', 'pages': [1]})
        self.assertIsInstance(got, ToolResult)
        self.assertEqual(1, len(got.documents))
        self.assertIn(('target-questionnaire', 1), held.read_document_pages)


if __name__ == '__main__': unittest.main()
