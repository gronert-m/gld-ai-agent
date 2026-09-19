"""Observed import names reach the profile rows without changing identity.

CHANGED (2026-09-18, no workbook). These tests read the names from the
harmonizer workbook that build_profiles.build published. The workbook step
is gone, so the three name tests read the same rows from
python_profiles.profile_dataset, the rows variable_profile returns. Their
assertions are the same, with one exception: a stale mapping now reads ""
for original_variable_name, where the workbook cell read None, because a
row carries the empty text itself. Five tests are gone with the workbook:
two that kept a person's review notes across a workbook refresh, two that
kept the old workbook when a source changed during a build, and one that
counted the raw reads of one build. test_no_sidecar_adds_no_name_columns
keeps the one assertion of the removed-mapping test that is not about the
workbook: with no sidecar, a row has no original name.
"""
from __future__ import annotations
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pandas as pd

CODES = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODES / 'varprofile'))
sys.path.insert(0, str(CODES / 'datacheck'))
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

    def row(self):
        return pp.profile_dataset(self.target, self.target.name)[0]

    def test_verified_original_name_is_visible_and_actual_name_stays_authoritative(self):
        row = self.row()
        self.assertEqual('_v1', row['variable'])
        self.assertEqual('1 bad-name', row['original_variable_name'])
        self.assertEqual('survey.csv', row['original_source_file'])
        self.assertEqual('1', row['original_column_ordinal'])
        self.assertEqual('verified', row['name_mapping_status'])

    def test_stale_mapping_does_not_claim_an_original_name(self):
        self.source.write_text('different\n1\n2\n')
        row = self.row()
        self.assertEqual('_v1', row['variable'])
        self.assertEqual('stale', row['name_mapping_status'])
        self.assertEqual('', row['original_variable_name'])

    def test_sidecar_cannot_select_an_external_source(self):
        document = json.loads(self.sidecar.read_text())
        document['source']['name'] = '../external.csv'
        self.sidecar.write_text(json.dumps(document))
        row = self.row()
        self.assertEqual('invalid', row['name_mapping_status'])
        self.assertEqual('', row['original_variable_name'])

    def test_no_sidecar_adds_no_name_columns(self):
        self.sidecar.unlink()
        self.assertNotIn('original_variable_name', self.row())


if __name__ == '__main__':
    unittest.main()
