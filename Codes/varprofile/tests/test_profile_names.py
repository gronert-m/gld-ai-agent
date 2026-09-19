"""Observed import names reach the workbook without changing review identity."""
from __future__ import annotations
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl
import pandas as pd

CODES = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODES / 'varprofile'))
sys.path.insert(0, str(CODES / 'datacheck'))
import build_profiles as bp
import python_profiles as pp
import name_lineage as names


class ProfileNamesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.survey = root / 'TST_2024_LFS'
        self.original = self.survey / 'Data' / 'Original'
        self.stata = self.survey / 'Data' / 'Stata'
        self.original.mkdir(parents=True)
        self.stata.mkdir(parents=True)
        self.source = self.original / 'survey.csv'
        self.source.write_text('1 bad-name\n01\n1\n01\n1\n')
        self.target = self.stata / 'survey.dta'
        pd.DataFrame({'_v1': ['01', '1', '01', '1']}).to_stata(self.target, write_index=False, version=118)
        self.sidecar = names.write_name_lineage(self.target, self.source,
            columns=[{'source_ordinal': 1, 'source_name': '1 bad-name', 'target_name': '_v1'}],
            importer={'name': 'fixture', 'version': '1', 'options': {}},
            source_selection={'full_table': True, 'order_preserved': True, 'header_row': 1, 'sheet': None})
        self.out = root / 'out'

    def build(self):
        result = bp.build(self.survey, self.out)
        self.assertEqual('built', result['status'], result['reason'])
        return result

    def rows(self, path):
        book = openpyxl.load_workbook(path)
        try:
            rows = list(book['raw_variable_profile'].values)
            return [dict(zip(rows[0], row)) for row in rows[1:]]
        finally:
            book.close()

    def test_verified_original_name_is_visible_and_actual_name_stays_authoritative(self):
        result = self.build()
        row = self.rows(result['workbook'])[0]
        self.assertEqual('_v1', row['variable'])
        self.assertEqual('1 bad-name', row['original_variable_name'])
        self.assertEqual('survey.csv', row['original_source_file'])
        self.assertEqual('1', row['original_column_ordinal'])
        self.assertEqual('verified', row['name_mapping_status'])

    def test_stale_mapping_does_not_claim_an_original_name(self):
        self.source.write_text('different\n1\n2\n')
        row = self.rows(self.build()['workbook'])[0]
        self.assertEqual('_v1', row['variable'])
        self.assertEqual('stale', row['name_mapping_status'])
        self.assertIsNone(row['original_variable_name'])

    def test_sidecar_cannot_select_an_external_source(self):
        document = json.loads(self.sidecar.read_text())
        document['source']['name'] = '../external.csv'
        self.sidecar.write_text(json.dumps(document))
        row = pp.profile_dataset(self.target, self.target.name)[0]
        self.assertEqual('invalid', row['name_mapping_status'])
        self.assertEqual('', row['original_variable_name'])

    def test_new_mapping_metadata_does_not_erase_existing_review(self):
        result = self.build()
        path = Path(result['workbook'])
        book = openpyxl.load_workbook(path)
        sheet = book['raw_variable_profile']
        heads = {cell.value: cell.column for cell in sheet[1]}
        sheet.cell(2, heads['harmonizer_note']).value = 'Reviewed question on page 7'
        sheet.cell(2, heads['harmonizer_review_status']).value = 'approved'
        book.save(path);book.close()
        refreshed = self.build()
        row = self.rows(refreshed['workbook'])[0]
        self.assertEqual('Reviewed question on page 7', row['harmonizer_note'])
        self.assertEqual('approved', row['harmonizer_review_status'])

    def test_changed_name_sidecar_during_build_prevents_publication(self):
        first = self.build()
        workbook = Path(first['workbook'])
        before = workbook.read_bytes()
        original = pp._run_script
        def change(exe, script, args, logs):
            reason = original(exe, script, args, logs)
            if script.name == 'build_harmonizer_workbook.py':
                self.sidecar.write_text(self.sidecar.read_text() + '\n')
            return reason
        with mock.patch.object(pp, '_run_script', change):
            result = bp.build(self.survey, self.out)
        self.assertEqual('failed', result['status'])
        self.assertIn('name mapping changed', result['reason'])
        self.assertEqual(before, workbook.read_bytes())

    def test_removed_mapping_preserves_review_and_requires_recheck(self):
        result = self.build()
        path = Path(result['workbook'])
        book = openpyxl.load_workbook(path)
        sheet = book['raw_variable_profile']
        heads = {cell.value: cell.column for cell in sheet[1]}
        sheet.cell(2, heads['harmonizer_note']).value = 'Reviewed source name'
        sheet.cell(2, heads['harmonizer_review_status']).value = 'approved'
        book.save(path)
        book.close()
        self.sidecar.unlink()
        row = self.rows(self.build()['workbook'])[0]
        self.assertEqual('Reviewed source name', row['harmonizer_note'])
        self.assertEqual('needs_review', row['harmonizer_review_status'])
        self.assertNotIn('original_variable_name', row)

    def test_original_source_changed_during_build_keeps_existing_workbook(self):
        first = self.build()
        workbook = Path(first['workbook'])
        before = workbook.read_bytes()
        original = pp._run_script
        def change(exe, script, args, logs):
            reason = original(exe, script, args, logs)
            if script.name == 'build_harmonizer_workbook.py':
                self.source.write_text('changed source\n1\n2\n')
            return reason
        with mock.patch.object(pp, '_run_script', change):
            result = bp.build(self.survey, self.out)
        self.assertEqual('failed', result['status'])
        self.assertIn('original source changed', result['reason'])
        self.assertEqual(before, workbook.read_bytes())

    def test_profile_and_categories_share_one_raw_read(self):
        with mock.patch.object(pp, 'read_dta', wraps=pp.read_dta) as reader:
            self.build()
        self.assertEqual(1, reader.call_count)


if __name__ == '__main__':
    unittest.main()
