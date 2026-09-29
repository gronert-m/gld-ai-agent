"""Real DTA round trips and failed publication must not erase review work."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_profiles as bp
import python_profiles as pp


class ProfilePublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.survey = self.root / 'TST_2024_LFS'
        self.data = self.survey / 'Data' / 'Stata'
        self.data.mkdir(parents=True)
        self.out = self.root / 'out'
        self.raw = self.data / 'raw.dta'
        pd.DataFrame({'code': ['01', '1', '01', '1']}).to_stata(
            self.raw, write_index=False, version=118)

    def build(self, **options):
        return bp.build(self.survey, self.out, '', engine='python', **options)

    def receipt(self):
        path = self.out / 'varprofile' / 'output' / f'{bp.output_stub(self.survey)}_build.json'
        return path, json.loads(path.read_text())

    def rows(self, workbook, sheet):
        book = openpyxl.load_workbook(workbook)
        try:
            data = list(book[sheet].values)
            return [dict(zip(data[0], row)) for row in data[1:]]
        finally:
            book.close()

    def test_real_dta_preserves_strings_close_doubles_and_full_dataset_names(self):
        pd.DataFrame({
            'code': ['01', '1', '01', '1'],
            'literal': ['NA', 'N/A', 'NA', 'N/A'],
            'quoted': ['said "no"\nnext', "said 'no' next"] * 2,
            'longcat': ['x' * 100 + 'a', 'x' * 100 + 'b'] * 2,
            'precision': [1.0, math.nextafter(1.0, 2.0)] * 2,
            'large': [float(2**53), float(2**53 - 1)] * 2,
        }).to_stata(self.raw, write_index=False, version=118)
        longname = 'survey_' + 'x' * 70 + '.dta'
        self.raw.rename(self.data / longname)
        result = self.build()
        self.assertEqual('built', result['status'], result['reason'])
        records = self.rows(result['workbook'], 'categorical_values')
        by_var = {}
        for row in records:
            self.assertEqual(longname, row['source_dataset'])
            by_var.setdefault(row['variable'], set()).add(row['raw_value'])
        self.assertEqual({'01', '1'}, by_var['code'])
        self.assertEqual({'NA', 'N/A'}, by_var['literal'])
        self.assertEqual({'said "no"\nnext', "said 'no' next"}, by_var['quoted'])
        self.assertEqual({'x' * 100 + 'a', 'x' * 100 + 'b'}, by_var['longcat'])
        self.assertEqual({1.0, math.nextafter(1.0, 2.0)}, {float(v) for v in by_var['precision']})
        self.assertEqual({str(2**53) + '.0', str(2**53 - 1) + '.0'}, by_var['large'])
        self.assertTrue(all(row['n_obs'] == 2 for row in records))
        _, receipt = self.receipt()
        self.assertEqual(5, len(receipt['artifacts']))
        self.assertEqual(pp.file_sha256(self.data / longname), receipt['inputs'][0]['sha256'])

    def test_two_dataset_names_sharing_first_64_characters_stay_distinct(self):
        prefix = 'x' * 70
        self.raw.rename(self.data / (prefix + 'a.dta'))
        pd.DataFrame({'code': ['01', '1', '01', '1']}).to_stata(
            self.data / (prefix + 'b.dta'), write_index=False, version=118)
        result = self.build()
        self.assertEqual('built', result['status'], result['reason'])
        self.assertEqual({prefix + 'a.dta', prefix + 'b.dta'}, {
            row['source_dataset'] for row in self.rows(result['workbook'], 'categorical_values')})

    def test_unsupported_workbook_size_leaves_existing_workbook_and_receipt(self):
        first = self.build()
        self.assertEqual('built', first['status'], first['reason'])
        book = Path(first['workbook'])
        before = book.read_bytes()
        receipt_path, _ = self.receipt()
        prior_receipt = receipt_path.read_bytes()
        original = pp.categorical_rows_for_variable
        def too_long(*args):
            rows = original(*args)
            rows[0]['raw_value'] = 'x' * 32768
            return rows
        with mock.patch.object(pp, 'categorical_rows_for_variable', too_long):
            result = self.build()
        self.assertEqual('failed', result['status'])
        self.assertEqual(before, book.read_bytes())
        self.assertEqual(prior_receipt, receipt_path.read_bytes())

    def test_raw_change_during_build_refuses_publication(self):
        first = self.build()
        book = Path(first['workbook'])
        before = book.read_bytes()
        receipt_path, _ = self.receipt()
        prior_receipt = receipt_path.read_bytes()
        original = pp._run_script
        def mutate(exe, script, args, logs):
            result = original(exe, script, args, logs)
            if script.name == 'build_harmonizer_workbook.py':
                self.raw.write_bytes(self.raw.read_bytes() + b'changed')
            return result
        with mock.patch.object(pp, '_run_script', mutate):
            result = self.build()
        self.assertEqual('failed', result['status'])
        self.assertIn('raw dataset changed', result['reason'])
        self.assertEqual(before, book.read_bytes())
        self.assertEqual(prior_receipt, receipt_path.read_bytes())
        self.assertNotIn('Done.', Path(result['log']).read_text())

    def test_noop_builder_cannot_claim_old_workbook_is_new(self):
        first = self.build()
        before = Path(first['workbook']).read_bytes()
        original = pp._run_script
        def noop(exe, script, args, logs):
            if script.name == 'build_harmonizer_workbook.py':
                return ''
            return original(exe, script, args, logs)
        with mock.patch.object(pp, '_run_script', noop):
            result = self.build()
        self.assertEqual('failed', result['status'])
        self.assertEqual(before, Path(first['workbook']).read_bytes())

    def test_workbook_without_current_embedded_marker_is_not_published(self):
        original = pp._run_script

        def remove_marker(exe, script, args, logs):
            reason = original(exe, script, args, logs)
            if not reason and script.name == 'build_harmonizer_workbook.py':
                staged = Path(args[args.index('--out-xlsx') + 1])
                book = openpyxl.load_workbook(staged)
                del book[pp.BUILD_MARKER_SHEET]
                book.save(staged)
                book.close()
                confirmation = staged.with_suffix('.built.json')
                content = json.loads(confirmation.read_text(encoding='utf-8'))
                content['workbook_sha256'] = pp.file_sha256(staged)
                confirmation.write_text(json.dumps(content), encoding='utf-8')
            return reason

        with mock.patch.object(pp, '_run_script', remove_marker):
            result = self.build()

        self.assertEqual('failed', result['status'])
        self.assertIn('profile build marker', result['reason'])

    def test_final_swap_failure_restores_prior_receipt_and_workbook(self):
        first = self.build()
        book = Path(first['workbook'])
        before = book.read_bytes()
        receipt_path, _ = self.receipt()
        prior_receipt = receipt_path.read_bytes()
        original = Path.replace
        def fail_final(path, target):
            if path.name == 'review.xlsx' and Path(target) == book:
                raise PermissionError('workbook open in Excel')
            return original(path, target)
        with mock.patch.object(Path, 'replace', fail_final):
            result = self.build()
        self.assertEqual('failed', result['status'])
        self.assertIn('workbook open in Excel', result['reason'])
        self.assertEqual(before, book.read_bytes())
        self.assertEqual(prior_receipt, receipt_path.read_bytes())

    def test_review_edit_during_artifact_hashing_is_preserved(self):
        first = self.build()
        self.assertEqual('built', first['status'], first['reason'])
        book = Path(first['workbook'])
        receipt_path, _ = self.receipt()
        prior_receipt = receipt_path.read_bytes()
        edited_bytes = None
        original = pp.file_sha256

        def edit_during_hash(path):
            nonlocal edited_bytes
            if path.parent.name == 'candidate_xlsx' and edited_bytes is None:
                review = openpyxl.load_workbook(book)
                try:
                    review.create_sheet('late_review')['A1'] = 'Keep this reviewer note'
                    review.save(book)
                finally:
                    review.close()
                edited_bytes = book.read_bytes()
            return original(path)

        with mock.patch.object(pp, 'file_sha256', edit_during_hash):
            result = self.build()

        self.assertIsNotNone(edited_bytes)
        self.assertEqual('failed', result['status'])
        self.assertIn('workbook changed during refresh', result['reason'])
        self.assertEqual(edited_bytes, book.read_bytes())
        self.assertEqual(prior_receipt, receipt_path.read_bytes())
        self.assertNotIn('Done.', Path(result['log']).read_text())

    def test_text_strl_can_be_profiled(self):
        pd.DataFrame({'code': ['x' * 3000, 'y' * 3000] * 2}).to_stata(
            self.raw, write_index=False, version=118, convert_strl=['code'])
        result = self.build()
        self.assertEqual('built', result['status'], result['reason'])
        rows = self.rows(result['workbook'], 'categorical_values')
        self.assertEqual({'x' * 3000, 'y' * 3000}, {row['raw_value'] for row in rows})

    def test_fresh_workbook_reprofiles_raw_and_discards_legacy_reviews(self):
        first = self.build()
        self.assertEqual('built', first['status'], first['reason'])
        self.assertIs(False, first['fresh_workbook'])
        self.assertEqual('preserve_reviews', first['workbook_mode'])
        book = Path(first['workbook'])
        prior = openpyxl.load_workbook(book)
        try:
            profile = prior['raw_variable_profile']
            headers = {cell.value: cell.column for cell in profile[1]}
            for column, value in {
                'harmonizer_review_status': 'approved',
                'harmonizer_note': 'Old human note',
                'selected_gld_target': 'lstatus',
                'variable_label': 'Old proposed label',
                'label_source': 'reviewed',
            }.items():
                profile.cell(2, headers[column], value)
            categories = prior['categorical_values']
            headers = {cell.value: cell.column for cell in categories[1]}
            categories.cell(2, headers['raw_value'], 1)
            prior.create_sheet('old_notes')['A1'] = 'Old workbook content'
            prior.save(book)
        finally:
            prior.close()
        legacy_bytes = book.read_bytes()
        raw_hash = pp.file_sha256(self.raw)
        rejected = self.build()
        self.assertEqual('failed', rejected['status'])
        self.assertIn('string category is not stored as text', rejected['reason'])
        self.assertEqual(legacy_bytes, book.read_bytes())

        with mock.patch.object(pp, 'read_dta', wraps=pp.read_dta) as reader:
            result = self.build(fresh_workbook=True)

        self.assertEqual('built', result['status'], result['reason'])
        reader.assert_called_once_with(self.raw)
        self.assertEqual(raw_hash, pp.file_sha256(self.raw))
        self.assertIs(True, result['fresh_workbook'])
        row = self.rows(book, 'raw_variable_profile')[0]
        self.assertEqual('not_reviewed', row['harmonizer_review_status'])
        self.assertIsNone(row['harmonizer_note'])
        self.assertIsNone(row['selected_gld_target'])
        self.assertIsNone(row['variable_label'])
        self.assertEqual({'01', '1'}, {
            row['raw_value'] for row in self.rows(book, 'categorical_values')})
        rebuilt = openpyxl.load_workbook(book)
        try:
            self.assertNotIn('old_notes', rebuilt.sheetnames)
            self.assertNotIn('review_archive', rebuilt.sheetnames)
        finally:
            rebuilt.close()
        _, receipt = self.receipt()
        self.assertIs(True, receipt['fresh_workbook'])
        self.assertEqual('fresh', receipt['workbook_mode'])
        self.assertIn('Workbook mode: fresh', Path(result['log']).read_text())

    def test_fresh_builder_failure_keeps_old_workbook_and_receipt(self):
        first = self.build()
        book = Path(first['workbook'])
        before = book.read_bytes()
        receipt_path, _ = self.receipt()
        prior_receipt = receipt_path.read_bytes()
        original = pp._run_script

        def noop(exe, script, args, logs):
            if script.name == 'build_harmonizer_workbook.py':
                staged_book = Path(args[args.index('--out-xlsx') + 1])
                self.assertFalse(staged_book.exists())
                self.assertEqual(before, book.read_bytes())
                return ''
            return original(exe, script, args, logs)

        with mock.patch.object(pp, '_run_script', noop):
            result = self.build(fresh_workbook=True)

        self.assertEqual('failed', result['status'])
        self.assertIn('wrote no workbook', result['reason'])
        self.assertEqual(before, book.read_bytes())
        self.assertEqual(prior_receipt, receipt_path.read_bytes())
        self.assertNotIn('Done.', Path(result['log']).read_text())

    def test_fresh_build_preserves_concurrent_review_edit(self):
        first = self.build()
        book = Path(first['workbook'])
        receipt_path, _ = self.receipt()
        prior_receipt = receipt_path.read_bytes()
        original = pp._run_script
        edited_bytes = None

        def edit_after_builder(exe, script, args, logs):
            nonlocal edited_bytes
            reason = original(exe, script, args, logs)
            if script.name == 'build_harmonizer_workbook.py':
                review = openpyxl.load_workbook(book)
                try:
                    review.create_sheet('new_review')['A1'] = 'A concurrent edit'
                    review.save(book)
                finally:
                    review.close()
                edited_bytes = book.read_bytes()
            return reason

        with mock.patch.object(pp, '_run_script', edit_after_builder):
            result = self.build(fresh_workbook=True)

        self.assertIsNotNone(edited_bytes)
        self.assertEqual('failed', result['status'])
        self.assertIn('workbook changed during refresh', result['reason'])
        self.assertEqual(edited_bytes, book.read_bytes())
        self.assertEqual(prior_receipt, receipt_path.read_bytes())


if __name__ == '__main__':
    unittest.main()
