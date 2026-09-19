"""Keep statistical classification pinned to historical Stata evidence.

The committed Stata workbook is a historical reference, not the identity
contract: its truncated strings and inferred Excel code types are deliberately
superseded. Lossless identity and refresh tests run against real source files in
other suites. These tests never launch Stata or require it for profile building.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_profiles as bp

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
GOLDEN_DIR = FIXTURES / 'golden'
MANIFEST = GOLDEN_DIR / 'manifest.json'


def records(path, sheet):
    book = openpyxl.load_workbook(path, read_only=True)
    try:
        rows = iter(book[sheet].values)
        headers = next(rows)
        return [dict(zip(headers, row)) for row in rows]
    finally:
        book.close()


class HistoricalStataStatisticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        survey = root / 'TWINFIX_2021_LFS'
        stata_dir = survey / 'Data' / 'Stata'
        stata_dir.mkdir(parents=True)
        for path in (FIXTURES / 'dta' / 'A').glob('*.dta'):
            shutil.copy2(path, stata_dir / path.name)
        cls.result = bp.build(survey, root / 'out')
        cls.manifest = json.loads(MANIFEST.read_text())
        cls.golden = GOLDEN_DIR / cls.manifest['workbook']

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_historical_fixture_sources_have_not_changed(self):
        sys.path.insert(0, str(FIXTURES))
        import build_golden
        self.assertEqual(self.manifest['fixtures_tree_sha256'], build_golden.fixtures_tree_hash())

    def test_python_builds_without_stata(self):
        self.assertEqual('built', self.result['status'], self.result['reason'])
        self.assertEqual('python', self.result['engine'])

    def test_all_variable_classifications_counts_and_statistics_match_reference(self):
        self.assertEqual('built', self.result['status'], self.result['reason'])
        old = {(r['source_dataset'], r['variable']): r
               for r in records(self.golden, 'raw_variable_profile')}
        current = {(r['source_dataset'], r['variable']): r
                   for r in records(self.result['workbook'], 'raw_variable_profile')}
        self.assertEqual(old.keys(), current.keys())
        fields = ('storage_type', 'display_format', 'value_label_name', 'total_obs',
                  'nonmissing', 'missing', 'distinct_nonmissing', 'mean', 'min', 'max',
                  'rule_based_type', 'classification_reason', 'review_flag')
        for key in old:
            for field in fields:
                with self.subTest(variable=key, field=field):
                    self.assertEqual(old[key][field], current[key][field])

    def test_category_counts_remain_equal_while_codes_retain_source_text(self):
        def totals(rows):
            result = {}
            for row in rows:
                key = row['source_dataset'], row['variable']
                result[key] = result.get(key, 0) + row['n_obs']
            return result
        old = records(self.golden, 'categorical_values')
        current = records(self.result['workbook'], 'categorical_values')
        self.assertEqual(totals(old), totals(current))
        self.assertTrue(all(isinstance(row['raw_value'], str) for row in current))
        long_codes = [r['raw_value'] for r in current if r['variable'] == 'longcat']
        self.assertTrue(any(len(value) > 80 for value in long_codes))


if __name__ == '__main__':
    unittest.main()
