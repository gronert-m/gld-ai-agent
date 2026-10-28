"""Optional execution check: set GLD_STATA_EXE to a Stata console executable.

CHANGED (2026-10-28, readable code): each case runs the plain block and then
the compiled block (_plain_lines patched to None), with the same rows and the
same assertions. A compiled block that equals the plain block runs once.
"""
import copy
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

try:
    from .test_template_adapter import calculation, constant, form_texts, recode, render
    from .test_schema_catalog import (
        age_bands, age_exact, industry_original, lstatus_routing,
    )
    from .test_arithmetic import arithmetic_proposal, col, num
except ImportError:
    from test_template_adapter import calculation, constant, form_texts, recode, render
    from test_schema_catalog import (
        age_bands, age_exact, industry_original, lstatus_routing,
    )
    from test_arithmetic import arithmetic_proposal, col, num


@unittest.skipUnless(os.environ.get('GLD_STATA_EXE'), 'GLD_STATA_EXE is not configured')
class StataConstructionTests(unittest.TestCase):
    def test_synthetic_constructions_execute_and_keep_expected_values(self):
        routing = lstatus_routing()
        fallback = copy.deepcopy(routing['construction']['routes'][0])
        fallback['when'] = {'always': True}
        # D1: every lstatus route carries its questionnaire logic.
        fallback['questionnaire_when'] = {'always': True}
        fallback['assign']['value'] = 3
        routing['construction']['routes'].append(fallback)
        cases = [
            ('clear\ninput raw_value\n18\n.\n999\nend\n', age_exact(),
             'assert age == raw_value'),
            ('clear\ninput raw_value\n1\n2\n3\n.\nend\n', recode(),
             'assert male == 1 in 1\nassert male == 0 in 2\nassert missing(male) in 3/4'),
            ('clear\nset obs 4\n', constant(), 'assert year == 2024'),
            # The same structured arithmetic works for interview years and
            # hours; the hours block additionally applies its labor universe.
            ('clear\ninput raw_value\n202400\n202500\n.\n202600\nend\n', calculation(),
             'assert int_year == 2024 in 1\nassert int_year == 2025 in 2\n'
             'assert missing(int_year) in 3\nassert int_year == 2026 in 4'),
            ('clear\ninput raw_value lstatus\n60 1\n120 1\n. 1\n60 3\nend\n',
             arithmetic_proposal('whours', {'divide': [col('raw_value', 'minutes'), num(60)]}),
             'assert whours == 1 in 1\nassert whours == 2 in 2\nassert missing(whours) in 3/4'),
            ('clear\ninput str10 raw_value\n"0-4"\n"85+"\n"other"\n""\nend\n', age_bands(),
             'assert age == 2 in 1\nassert age == 85 in 2\nassert missing(age) in 3/4'),
            # CHANGED (2026-10-09, the lstatus group): the rendered
            # industry_orig block ends with `replace industry_orig = "" if
            # lstatus != 1`, so the data holds lstatus, as the do-file does
            # (the lstatus block comes first). Every invented person is
            # employed, so the assertions do not change. Before, the data
            # had raw_value only.
            ('clear\ninput raw_value lstatus\n0 1\n8610 1\n. 1\nend\n', industry_original(),
             'assert industry_orig == "0" in 1\nassert industry_orig == "8610" in 2\nassert missing(industry_orig) in 3'),
            # CHANGED (2026-09-29, data logic): the owner ruled that in the
            # data logic a blank is its own value (the Stata reading), and a
            # stored code outside the code map reads as blank. Row 2 (q1
            # blank), row 4 (q2 blank) and row 5 (unmapped code 7) make route
            # 1 false, so they reach the always route and get 3. Before, they
            # stayed missing.
            ('clear\ninput q1 q2\n1 1\n. 1\n2 1\n1 .\n7 1\nend\ngenerate age = 30\ngenerate minlaborage = 15\n',
             routing, 'assert lstatus == 1 in 1\nassert lstatus == 3 in 2/5'),
        ]
        numeric = age_exact(); numeric['construction']['conversion'] = 'lossless_numeric'
        cases.append(('clear\ninput str8 raw_value\n"18"\n"045"\n""\nend\n', numeric,
                      'assert age == 18 in 1\nassert age == 45 in 2\nassert missing(age) in 3'))
        text = 'clear all\nset more off\n'
        runs = 0
        source_types = {
            'age': {'raw_value': 'numeric'},
            'male': {'raw_value': 'numeric'},
            'year': {},
            'whours': {'raw_value': 'numeric'},
            'int_year': {'raw_value': 'numeric'},
            'industry_orig': {},
            'lstatus': {'q1': 'numeric', 'q2': 'numeric'},
        }
        for setup, proposal, assertions in cases:
            if proposal['variable'] == 'age' and proposal['construction']['strategy'] == 'imputation':
                types = {'raw_value': 'string'}
            else:
                types = source_types[proposal['variable']]
            forms = form_texts(lambda: render(proposal, column_types=types))
            for _form, block in forms:
                text += setup + block + assertions + '\n'
            runs += len(forms)
        text += 'display "ADAPTER_SMOKE_PASSED"\n'
        with tempfile.TemporaryDirectory(prefix='gld-adapter-') as directory:
            folder = Path(directory)
            dofile = folder / 'smoke.do'
            dofile.write_text(text, encoding='utf-8')
            subprocess.run([os.environ['GLD_STATA_EXE'], '-b', 'do', str(dofile)],
                           cwd=folder, check=True, timeout=30, capture_output=True)
            log = folder / 'smoke.log'
            deadline = time.monotonic() + 15
            output = ''
            while time.monotonic() < deadline:
                if log.exists():
                    output = log.read_text(errors='replace')
                    if '\nADAPTER_SMOKE_PASSED\n' in output or 'end of do-file' in output:
                        break
                time.sleep(.1)
            self.assertIn('\nADAPTER_SMOKE_PASSED\n', output, output[-6000:])
        # The plain cases also ran their compiled block.
        self.assertGreater(runs, len(cases))


if __name__ == '__main__':
    unittest.main()
