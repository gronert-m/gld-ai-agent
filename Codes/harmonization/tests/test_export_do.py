"""Approved export selection, replay, placeholders and collision boundaries.

The integration fixture uses scripted model responses and tiny invented data.
No gateway or real survey is involved.
"""
from dataclasses import replace
import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import approved_columns
import assembly
import code_cards
import export_do
import payload_builder
import proposal_review
import run_common
import run_fixtures as rf
import section_run
import survey_run
import template_adapter
from test_automatic_run import AutomaticRunCase


def no_standard_name():
    """A patch of template_locals.lines in the export: level_2_harm and
    path_output are empty, as for a survey with no _A_GLD folder and no
    master folder name. The other lines stay, so Stata reads the real data
    folder. Added (2026-10-27, check audit)."""
    real = export_do.template_locals.lines

    def lines(stata_dir, save_dir):
        setup, prep, work = real(stata_dir, save_dir)
        blank = [re.sub(r'^(local\s+(?:level_2_harm|path_output)\s+)".*"$', r'\1""', line)
                 for line in setup]
        return blank, prep, work

    return mock.patch.object(export_do.template_locals, "lines", side_effect=lines)


class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = AutomaticRunCase()
        cls.fixture.setUp()
        case = cls.fixture.case
        # The generic payload fixture's unused fake merge is unnecessary here:
        # persons.dta already contains exactly the approved assembled rows.
        plan_path = case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")
        script = rf.RunScript()
        script.proposals["age"] = lambda opening: rf.age_copy()
        ask, lines, held = cls.fixture.answers(*rf.card_answers())
        code = survey_run.run(cls.fixture.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        if code != 0 or held:
            raise AssertionError("\n".join(lines))
        cls.result = export_do.export_survey(cls.fixture.survey)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.doCleanups()

    def restore_after(self, path):
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        return original

    def test_different_payloads_and_code_built_attempts_are_included(self):
        self.assertTrue({"year", "survname", "age", "urban", "subnatid1", "minlaborage", "lstatus", "icls_v"}
                        <= set(self.result.included), self.result.pending)
        revisions = {record.payload.revision for record in self.result.records}
        self.assertGreaterEqual(len(revisions), 4)
        self.assertEqual(set(self.result.included), set(export_do.replay_export(self.result)))
        self.assertEqual("ready_for_verification", self.result.status, self.result.pending)
        self.assertFalse(self.result.programs_path.exists())

    def test_full_template_has_missing_placeholders_and_keeps_labels(self):
        text = self.result.path.read_text()
        self.assertIn('gen strL hhid = ""', text)
        self.assertIn('gen double weight = .', text)
        # CHANGED (2026-11-14, plain do-file): the placeholder block has no
        # "capture drop" line, because no column has a GLD name after the
        # rename step. It asserted 'capture drop weight'.
        self.assertNotIn('capture drop weight', text)
        self.assertIn('label var weight', text)
        self.assertEqual(1, text.count(export_do.ASSEMBLY_END))
        self.assertEqual(1, text.count(export_do.FINAL_KEEP_MARKER))
        self.assertEqual(1, text.count(export_do.FINAL_SAVE_MARKER))
        executable = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
        self.assertNotIn('[Elements]', executable)
        self.assertIn('9: Final steps', text)
        self.assertNotRegex(text, r'\*</_\w+_>}')
        self.assertIn(export_do.output_setup(self.result.output_dirs), text)
        # CHANGED (2026-11-12): the label step is in the do-file only when
        # assembled.dta holds a value label with a GLD label name. This
        # invented dataset has none, so the do-file has no step. The test
        # looked for the comment of the step in every do-file. Owner,
        # 2026-11-12: "Thats completely unnecessary in my opinion".
        # CHANGED (2026-11-14, plain do-file): the label step is gone for
        # good, with RAW_LABELS_COMMENT. The words of the comment stay out.
        self.assertNotIn("Move aside the raw value labels", text)
        self.assertNotIn("gld_export_label", text)

    def test_new_export_does_not_overwrite_prior_candidate(self):
        before = self.result.path.read_bytes()
        other = export_do.export_survey(self.fixture.survey)
        self.assertNotEqual(other.path, self.result.path)
        self.assertEqual(before, self.result.path.read_bytes())
        self.assertEqual(before, other.path.read_bytes())

    def test_default_output_is_first_iteration_of_a_new_full_test_run(self):
        folder = self.result.path.parent
        self.assertEqual('iteration-001', folder.name)
        self.assertEqual(self.fixture.work / 'full-test-run', folder.parent.parent)
        manifest = json.loads(self.result.manifest_path.read_text())
        self.assertTrue(all(Path(item['attempt']).parts[0] == 'variables'
                            for item in manifest['records']))

    def test_explicit_iteration_directory_keeps_prior_iterations(self):
        parent = self.fixture.work / 'full-test-run' / 'explicit-run'
        parent.mkdir()
        folder = parent / 'iteration-002'
        result = export_do.export_survey(self.fixture.survey, run_dir=folder)
        self.assertEqual(folder, result.path.parent)
        before = {path.name: path.read_bytes() for path in folder.iterdir()}
        with self.assertRaisesRegex(export_do.ExportError, 'already exists'):
            export_do.export_survey(self.fixture.survey, run_dir=folder)
        self.assertEqual(before, {path.name: path.read_bytes() for path in folder.iterdir()})
        self.assertTrue(self.result.path.is_file())

    def test_run_directory_must_be_confined_and_have_run_and_iteration(self):
        root = self.fixture.work / 'full-test-run'
        invalid = (Path('relative-run/iteration-001'), self.fixture.work / 'outside' / 'iteration-001',
                   root, root / 'only-run', root / 'run' / '..' / 'iteration-001',
                   root / 'run' / 'iteration-001' / 'nested')
        for folder in invalid:
            with self.subTest(folder=folder), mock.patch.object(export_do.payload_builder, '_assembly_inputs') as load:
                with self.assertRaises(export_do.ExportError):
                    export_do.export_survey(self.fixture.survey, run_dir=folder)
                load.assert_not_called()

    def test_linked_and_broken_link_run_directories_are_refused(self):
        root = self.fixture.work / 'full-test-run'
        target = self.fixture.work / 'outside-target'
        target.mkdir()
        for name, destination in (('linked-run', target), ('broken-run', target / 'absent')):
            link = root / name
            try:
                link.symlink_to(destination, target_is_directory=True)
            except OSError as error:
                self.skipTest(f'Directory symlinks are unavailable: {error}')
            with self.subTest(name=name), self.assertRaisesRegex(export_do.ExportError, 'link or junction'):
                export_do.export_survey(self.fixture.survey, run_dir=link / 'iteration-001')
            self.assertFalse((destination / 'iteration-001').exists())

    def test_current_pointer_not_historical_approval_selects_output(self):
        pointer = self.fixture.work / 'variables' / 'urban' / 'current.json'
        original = self.restore_after(pointer)
        current = json.loads(original)
        current['attempt_id'] = 'missing-new-attempt'
        current['attempt_ref'] = 'variables/urban/attempts/missing-new-attempt'
        pointer.write_text(json.dumps(current))
        result = export_do.export_survey(self.fixture.survey)
        self.assertNotIn('urban', result.included)
        self.assertEqual('draft', result.status)
        self.assertIn('urban', result.pending)
        with self.assertRaises(export_do.ExportError):
            export_do.replay_export(self.result)

    def test_changed_skip_decision_invalidates_export_snapshot(self):
        pointer = json.loads((self.fixture.work / 'variables' / 'weight' / 'current.json').read_text())
        path = self.fixture.work / pointer['attempt_ref'] / 'skip.json'
        self.restore_after(path)
        path.write_text(path.read_text() + ' ')
        with self.assertRaisesRegex(export_do.ExportError, 'decision or input changed'):
            export_do.replay_export(self.result)

    def test_decision_created_during_selection_stops_the_candidate(self):
        pointer = json.loads((self.fixture.work / 'variables' / 'weight' / 'current.json').read_text())
        approval = self.fixture.work / pointer['attempt_ref'] / 'approval.json'
        self.assertFalse(approval.exists())
        self.addCleanup(lambda: approval.unlink(missing_ok=True))
        compose = export_do._compose

        def changed(*args, **kwargs):
            text = compose(*args, **kwargs)
            approval.write_text('{}')
            return text

        with mock.patch.object(export_do, '_compose', side_effect=changed):
            with self.assertRaisesRegex(export_do.ExportError, 'changed while'):
                export_do.export_survey(self.fixture.survey)

    def test_corrupt_saved_block_is_not_exported(self):
        record = next(r for r in self.result.records if r.variable == 'urban')
        path = record.attempt / 'rendered-block.do'
        self.restore_after(path)
        path.write_text(path.read_text() + '\nreplace urban = 999\n')
        result = export_do.export_survey(self.fixture.survey)
        self.assertNotIn('urban', result.included)
        self.assertEqual('draft', result.status)

    def test_incomplete_or_stale_approval_is_not_reused(self):
        record = next(r for r in self.result.records if r.variable == 'lstatus')
        approval = record.attempt / 'approval.json'
        saved = json.loads(self.restore_after(approval))
        saved['identity']['approval_scope'] = 'routing_only'
        approval.write_text(json.dumps(saved))
        result = export_do.export_survey(self.fixture.survey)
        self.assertNotIn('lstatus', result.included)
        self.assertEqual('draft', result.status)

    def stale_pair(self):
        """A record of a proposal and an earlier included variable: the
        approval of the record gets an invented old pin of that variable."""
        records = [r for r in self.result.records if r.proposal is not None]
        parent = self.result.included[0]
        record = next(r for r in records if r.variable != parent)
        real = proposal_review.approved_inputs

        def pinned(attempt):
            found = dict(real(attempt))
            if Path(attempt) == record.attempt:
                found[parent] = "f" * 64
            return found
        return record.variable, parent, pinned

    def test_a_stale_approval_goes_in_the_do_file_and_the_report_names_it(self):
        # Added (2026-10-27, check audit): the export kept a stale approval
        # out on its pin test, and the do-file stayed a draft. Now the result
        # test decides, and report.md lists the stale approval.
        variable, parent, pinned = self.stale_pair()
        with mock.patch.object(export_do.proposal_review, "approved_inputs",
                               side_effect=pinned):
            exported = export_do.export_survey(self.fixture.survey)
            self.assertIn(variable, export_do.replay_export(exported))
        self.assertIn(variable, exported.included, exported.pending)
        self.assertNotIn(variable, exported.pending)
        self.assertEqual({variable: (parent,)}, dict(exported.stale))
        report = exported.report_path.read_text()
        self.assertIn("## " + export_do.STALE_HEAD, report)
        self.assertIn(f"- {variable}: the approval used an earlier result of {parent}. "
                      "The replay gives the approved result", report)
        manifest = json.loads(exported.manifest_path.read_text())
        self.assertEqual({variable: [parent]}, manifest["stale"])
        # An export with no stale approval has no such key or section.
        self.assertNotIn("stale", json.loads(self.result.manifest_path.read_text()))
        self.assertNotIn(export_do.STALE_HEAD, self.result.report_path.read_text())

    def test_a_stale_approval_with_another_result_stays_out(self):
        # Added (2026-10-27, check audit): the result test stays. A replay
        # that gives another result keeps the block out of the do-file.
        variable, _parent, pinned = self.stale_pair()
        real = export_do._replay_record

        def other(survey, record, store, columns):
            values, revision = real(survey, record, store, columns)
            return values, ("0" * 64 if record.variable == variable else revision)

        with mock.patch.object(export_do.proposal_review, "approved_inputs",
                               side_effect=pinned), \
                mock.patch.object(export_do, "_replay_record", side_effect=other):
            exported = export_do.export_survey(self.fixture.survey)
        self.assertNotIn(variable, exported.included)
        self.assertIn("The approved result changed on replay.", exported.pending[variable])
        self.assertEqual("draft", exported.status)
        self.assertNotIn(variable, exported.stale)

    def test_an_approval_of_today_renders_again_to_its_saved_bytes(self):
        # Added (2026-10-28, readable export): the fixture approved its cards
        # with the code of today, so the new render of each approved proposal
        # is its saved block, byte for byte. This proves that the export
        # renders with the inputs of the approval. Each block keeps the saved
        # form, and export.json records it with the sha256 of its block in
        # the do-file.
        # CHANGED (2026-11-14, plain do-file): the byte check uses the card
        # render with no rename, because the do-file form differs on purpose.
        # So the export of the check renders as the card does.
        real_render = export_do.template_adapter.render_proposal

        def card(*args, **kwargs):
            kwargs.pop("do_file", None)
            return real_render(*args, **kwargs)

        with mock.patch.object(export_do.template_adapter, "render_proposal",
                               side_effect=card), \
                mock.patch.object(export_do, "raw_renames", return_value={}):
            card_result = export_do.export_survey(self.fixture.survey)
        manifest = json.loads(card_result.manifest_path.read_text())
        text = card_result.path.read_text()
        records = {record.variable: record for record in card_result.records}
        self.assertIn("lstatus", records)
        for item in manifest["records"]:
            with self.subTest(variable=item["variable"]):
                record = records[item["variable"]]
                reason = (export_do.AUTOMATIC_REASON if record.proposal is None
                          else export_do.SAME_REASON)
                self.assertEqual(("saved", reason), (item["form"], item["form_reason"]))
                self.assertEqual(export_do._block_sha256(text, item["variable"]),
                                 item["dofile_block_sha256"])
                self.assertIsNotNone(item["dofile_block_sha256"])
        self.assertEqual((), card_result.form_flags)
        # The do-file form differs from the saved block on purpose.
        forms = {record.variable: record.form for record in self.result.records
                 if record.proposal is not None}
        self.assertEqual({export_do.FORM_PLAIN}, set(forms.values()))
        # The other direction: a render with no labor-age rule gives another
        # lstatus block, because the saved block ends with the line of the
        # rule. So the export takes the plain form, and the test sees it.
        self.assertIn("replace lstatus = . if missing(age)", records["lstatus"].block)
        real = export_do.template_adapter.render_proposal

        def no_rule(*args, **kwargs):
            return real(*args, **{**kwargs, "labor_age_rule": False})

        with mock.patch.object(export_do.template_adapter, "render_proposal",
                               side_effect=no_rule):
            exported = export_do.export_survey(self.fixture.survey)
        changed = {record.variable: record for record in exported.records}["lstatus"]
        self.assertEqual(export_do.FORM_PLAIN, changed.form)
        self.assertNotIn("replace lstatus = . if missing(age)", changed.plain_block)

    def test_the_draft_in_work_has_the_gld_file_name(self):
        # Added (2026-10-27, check audit): the loop of the do-file notes
        # replaced the file name with the last template block, so the draft
        # in Work had the name "laborincome". The standard name has no flag.
        name = "TST_2024_LFS_V01_M_V01_A_GLD_ALL.do"
        self.assertEqual(name, self.result.path.name)
        self.assertEqual(name, self.result.programs_path.name)
        self.assertEqual("", self.result.name_flag)
        manifest = json.loads(self.result.manifest_path.read_text())
        self.assertEqual(name, manifest["candidate"])
        self.assertNotIn("name_flag", manifest)
        self.assertRegex(self.result.path.read_text(),
                         rf"<_Program name_>\s+{re.escape(name)} </_Program name_>")
        self.assertNotIn("## " + export_do.NAME_HEAD, self.result.report_path.read_text())

    def test_folder_names_with_no_standard_name_give_a_draft_with_a_flag(self):
        # Added (2026-10-27, check audit): the export stopped with no draft.
        # Now the draft goes in Work under a fallback name, with the flag,
        # and publication refuses it.
        import export_verify
        with no_standard_name():
            exported = export_do.export_survey(self.fixture.survey)
        fallback = "TST_2024_LFS_ALL.do"
        self.assertEqual(fallback, exported.path.name)
        self.assertEqual(self.fixture.work / "full-test-run",
                         exported.path.parent.parent.parent)
        self.assertEqual(export_do.NAME_FLAG.format(name=fallback), exported.name_flag)
        self.assertIsNone(exported.programs_path)
        self.assertEqual((), exported.output_dirs)
        self.assertEqual(self.result.status, exported.status)
        self.assertEqual(self.result.included, exported.included)
        text = exported.path.read_text()
        self.assertNotIn(export_do.OUTPUT_SETUP_BEGIN, text)
        self.assertEqual(1, text.count(export_do.FINAL_SAVE_MARKER))
        manifest = json.loads(exported.manifest_path.read_text())
        self.assertEqual(exported.name_flag, manifest["name_flag"])
        self.assertIsNone(manifest["programs_path"])
        self.assertEqual(fallback, manifest["candidate"])
        report = exported.report_path.read_text()
        self.assertIn(f"## {export_do.NAME_HEAD}\n\n- {exported.name_flag}", report)
        self.assertEqual(set(exported.included), set(export_do.replay_export(exported)))
        with self.assertRaisesRegex(export_verify.ExportVerificationError,
                                    re.escape(export_verify.NAME_REFUSAL)):
            export_verify.publish_export(exported)

    def test_a_survey_with_no_data_stata_folder_still_stops(self):
        # Added (2026-10-27, check audit): the stop for a missing Data/Stata
        # folder stays, and it writes no draft.
        before = sorted((self.fixture.work / "full-test-run").glob("*/*"))
        with mock.patch.object(export_do.survey_paths, "find_stata_dir", return_value=None):
            with self.assertRaisesRegex(export_do.ExportError, "no raw Data/Stata folder"):
                export_do.export_survey(self.fixture.survey)
        self.assertEqual(before, sorted((self.fixture.work / "full-test-run").glob("*/*")))

    def test_no_copy_of_a_source_column_reaches_the_final_keep_and_order(self):
        # CHANGED (2026-11-12, no source copies): the final keep line and the
        # order line name no copy of a source column, and no block makes
        # one. The test was test_preserved_aliases_survive_final_keep_and_order:
        # it asserted that each name was in both lines. Owner, 2026-11-12:
        # "the final step should only just be consolidating all the code
        # that's produced in every variable card."
        template = template_adapter.Template.from_path()
        record = next(r for r in self.result.records if r.variable == 'age')
        copies = export_do._preserved_pairs(record)
        self.assertTrue(copies)
        self.assertEqual(tuple(copies), record.left_out)
        self.assertEqual({}, dict(self.result.aliases))
        text = self.result.path.read_text()
        keep = next(line for line in text.splitlines() if line.lstrip().startswith('keep countrycode'))
        order = next(line for line in text.splitlines() if line.lstrip().startswith('order countrycode'))
        for name, source in copies:
            self.assertNotIn(name, keep.split())
            self.assertNotIn(name, order.split())
            # The approval holds the line of the copy, and the do-file does not.
            self.assertIn(f'clonevar {name} = {source}', record.block)
            self.assertNotIn(f'clonevar {name} = {source}', text)
        self.assertLessEqual(set(keep.split()[1:]), set(template.blocks))
        self.assertLessEqual(set(order.split()[1:]), set(template.blocks))

    def test_automatic_approval_matches_current_parent_and_formula(self):
        pointer = self.fixture.work / 'variables' / 'educat7' / 'current.json'
        self.restore_after(pointer)
        attempt = self.fixture.educat7()
        payload = payload_builder.load_current_payload(self.fixture.survey, section='EDU')
        section_run._execute_and_persist(self.fixture.survey, payload, attempt, section='EDU')
        proposal_review.save_approval(attempt, review_acknowledged=True)
        identity = approved_columns.approval_identity(attempt)
        values, _ = approved_columns.replay(self.fixture.survey, payload, attempt,
                                            store=approved_columns.ApprovedColumns(), section='EDU')
        parent = code_cards.ParentState('educat7', 'approved', attempt.name,
                                        values=values, identity=identity)
        shared, _ = payload_builder.load_verified_payload_records(payload, ['educat7'])
        columns = run_common._load_columns(payload)
        keys = tuple(shared['scope']['row_key'])
        inputs = code_cards.AutomaticInputs(self.fixture.survey.name,
                    payload.input_revision, keys, {name: columns[name] for name in keys}, len(values))
        folder = code_cards.write_records(self.fixture.survey, 'educat5', parent, inputs)
        result = code_cards._read(folder / code_cards.RESULT)
        checker = code_cards._read(folder / code_cards.CHECKER)
        code_cards._save(folder, code_cards.APPROVAL, {
            'schema_version':'1.0', 'decision':'approve',
            'decided_at_utc':proposal_review._utc_now(), 'variable':'educat5',
            'review_acknowledged':True, 'checker_status':checker['status'],
            'result_revision':result['result_revision'], 'parent':'educat7',
            'parent_result_revision':identity['result_revision'],
            'derivation':code_cards._pointer(folder / code_cards.DERIVATION),
            'result':code_cards._pointer(folder / code_cards.RESULT),
            'checker':code_cards._pointer(folder / code_cards.CHECKER)})
        exported = export_do.export_survey(self.fixture.survey)
        self.assertIn('educat5', exported.included, exported.pending)
        # CHANGED (2026-10-28, readable export): the words of the comment.
        # They were "Education-age correction awaits approved age and
        # ed_mod_age."
        self.assertIn('* Education-age correction waits for the approved age and ed_mod_age\n',
                      exported.path.read_text())
        self.assertIn('educat5', export_do.replay_export(exported))
        block = folder / code_cards.BLOCK
        self.restore_after(block)
        block.write_text(block.read_text() + '\n* changed\n')
        refused = export_do.export_survey(self.fixture.survey)
        self.assertNotIn('educat5', refused.included)


class OutputNameTests(unittest.TestCase):
    """The file name of the do-file from the folder names (Added 2026-10-27,
    check audit). The folders are invented and need not exist."""

    def name(self, survey, stata, prep):
        setup, _, _ = export_do.template_locals.lines(Path(stata), Path(prep) / "assembly")
        return export_do.output_name(export_do.setup_locals(setup), Path(survey))

    def test_the_standard_folders_give_the_standard_name_with_no_flag(self):
        root = "/tmp/TST_2024_LFS"
        self.assertEqual(("TST_2024_LFS_V01_M_V01_A_GLD_ALL.do", ""), self.name(
            root, f"{root}/TST_2024_LFS_V01_M/Data/Stata",
            f"{root}/TST_2024_LFS_V01_M_V01_A_GLD/Work/harmonization-prep"))
        # A survey with no _A_GLD folder yet gets the first version.
        self.assertEqual(("TST_2024_LFS_V01_M_V01_A_GLD_ALL.do", ""), self.name(
            root, f"{root}/TST_2024_LFS_V01_M/Data/Stata",
            f"{root}/Work/harmonization-prep"))

    def test_no_harmonized_and_no_master_folder_give_a_fallback_with_a_flag(self):
        root = "/tmp/TST_2024_LFS"
        name, flag = self.name(root, f"{root}/Data/Stata", f"{root}/Work/harmonization-prep")
        self.assertEqual("TST_2024_LFS_ALL.do", name)
        self.assertEqual(export_do.NAME_FLAG.format(name=name), flag)
        self.assertIn("do not give the standard GLD file name", flag)

    def test_a_harmonized_folder_name_with_a_space_gives_a_safe_fallback(self):
        root = "/tmp/TST_2024_LFS"
        name, flag = self.name(root, f"{root}/TST_2024_LFS_V01_M/Data/Stata",
                               f"{root}/TST_2024_LFS_V01_M_V02 copy_A_GLD/Work/harmonization-prep")
        self.assertEqual("TST_2024_LFS_V01_M_V02_copy_A_GLD_ALL.do", name)
        self.assertEqual(export_do.NAME_FLAG.format(name=name), flag)
        self.assertRegex(name, r"\A[A-Za-z0-9_-]+\.do\Z")

    def test_no_out_file_and_no_survey_name_still_give_a_name(self):
        self.assertEqual("survey_ALL.do", export_do.output_name({}, Path("/tmp/$$$"))[0])
        self.assertEqual(("X_ALL.do", ""), export_do.output_name(
            {"out_file": "X_ALL.dta", "path_output": "/out"}, Path("/tmp/s")))
        # A standard out_file with no path_output is a fallback too.
        self.assertTrue(export_do.output_name({"out_file": "X_ALL.dta"}, Path("/tmp/s"))[1])


class ComposeTests(unittest.TestCase):
    def test_merge_keep_is_not_the_final_keep(self):
        template = template_adapter.Template.from_path()
        pending = dict.fromkeys(template.blocks, 'outside active scope')
        setup, _, _ = export_do.template_locals.lines(
            Path('/tmp/TST_2024_LFS/TST_2024_LFS_V01_M/Data/Stata'),
            Path('/tmp/TST_2024_LFS/TST_2024_LFS_V01_M_V01_A_GLD/Work/harmonization-prep/assembly'))
        text = export_do._compose(template, (), pending, (), setup,
                                 'use "raw.dta", clear\nkeep if inlist(_merge, 1, 3)', {})
        self.assertEqual(1, text.count(export_do.FINAL_KEEP_MARKER))
        self.assertIn('keep if inlist(_merge, 1, 3)', text)

    def test_the_rename_step_follows_the_assembly_end(self):
        # CHANGED (2026-11-14, plain do-file): one rename step after the
        # assembly end takes the place of the raw copy and of the hold and
        # restore around the block. A block reads the raw column by its new
        # name, and an approved input of the block keeps its GLD name. The
        # test was test_cross_block_raw_source_is_restored_around_only_its_consumer.
        template = template_adapter.Template.from_path()
        pending = dict.fromkeys(template.blocks, 'skipped')
        proposal = {'sources':[{'id':'age','kind':'raw_answer'}],
                    'preserve_and_compare':{'preserved_names':[]}}
        record = export_do.ExportRecord('urban', Path('/tmp/attempt'), None, 'GEO',
                    proposal, {}, '*<_urban_>\ngen urban = __age_raw_0\n*</_urban_>', 'r')
        renames = export_do.raw_renames(('age',), template)
        self.assertEqual({'age': '__age_raw_0'}, renames)
        self.assertEqual(renames, export_do._used_renames(record, renames))
        text = export_do._compose(template, (record,), pending, ('age',), [], 'use raw, clear',
                                  {}, renames=renames)
        self.assertIn(export_do.ASSEMBLY_END + "\n* Rename the raw columns that have a GLD "
                      "name\nrename age __age_raw_0\n", text)
        self.assertIn('gen urban = __age_raw_0', text)
        for mark in ('_hold_', '_raw_age', 'clonevar', 'uses the raw age',
                     'Drop the raw copies', 'tempvar'):
            self.assertNotIn(mark, text)
        dependency = replace(record, inputs=('age',))
        self.assertEqual({}, export_do._used_renames(dependency, renames))

    def test_a_raw_name_that_a_column_holds_gets_the_next_number(self):
        # CHANGED (2026-11-14, plain do-file): the new name of a raw column
        # takes the next number when a column holds the name. The columns
        # are invented. The test was test_a_helper_name_that_a_column_holds_gets_a_number,
        # about the helpers _raw_age2 and _hold_age2, which are gone.
        template = template_adapter.Template.from_path()
        pending = dict.fromkeys(template.blocks, 'skipped')
        columns = ('age', '__age_raw_0')
        renames = export_do.raw_renames(columns, template)
        self.assertEqual({'age': '__age_raw_1'}, renames)
        text = export_do._compose(template, (), pending, columns, [], 'use raw, clear', {},
                                  renames=renames)
        self.assertIn("rename age __age_raw_1\n", text)
        self.assertNotIn("rename age __age_raw_0", text)

    def test_one_name_of_a_copy_in_two_blocks_does_not_stop_the_export(self):
        # CHANGED (2026-11-12, no source copies): two approved blocks with
        # one name of a copy no longer raise ExportError. The test was
        # test_alias_collisions_fail_before_writing: it asserted the raise
        # of _preservations. Now the do-file leaves both copies out, so the
        # name cannot collide. Owner, 2026-11-12: "I got this issue in the
        # end when exporting the do file." tests/test_export_no_copies.py
        # holds the tests with Stata.
        template = template_adapter.Template.from_path()
        proposal = {'preserve_and_compare':{'preserved_names':[{'source_id':'x','name':'provided'}]}}
        block = '*<_age_>\n\tgen double age = x\n\tclonevar provided = x\n*</_age_>'
        record = export_do.ExportRecord('age', Path('/tmp/attempt'), None, 'DEM', proposal, {}, block, 'r')
        other = replace(record, variable='urban', block=block.replace('age', 'urban'))
        found = export_do._without_copies((record, other), (), template)
        self.assertEqual([(('provided', 'x'),)] * 2, [item.left_out for item in found])
        for item in found:
            self.assertNotIn('provided', item.do_file_block())
            self.assertIn(f'gen double {item.variable} = x', item.do_file_block())


if __name__ == '__main__':
    unittest.main()
