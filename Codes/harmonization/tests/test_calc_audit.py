"""The calculation tool of the card talk runs any aggregate calculation.

CHANGED (2026-11-14, owner decision): the output check is gone, with its
tests. The helpers, the typical calculations and the ISIC mismatch lists
stay.

Added (2026-11-14, any calculation the person asks, Issue 59). The tests
use the real tool and a small dataset. Every value in this file is
INVENTED: the name ZQX-4471, the weight 31337.25 and the industry codes.
The expected lists come from classifications.code_lists, not from the
helpers. The Stata test runs only when GLD_STATA_EXE names a Stata
executable.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / "tools"
for _folder in (HERE.parent, TOOLS):
    if str(_folder) not in sys.path:
        sys.path.append(str(_folder))

import pandas as pd  # noqa: E402

import calc  # noqa: E402
import calc_helpers  # noqa: E402
import classifications  # noqa: E402

VERSIONS = ("isic_4", "isic_3.1", "isic_3", "isic_2")
# INVENTED 6-digit national codes. 1234 and 5600 have fewer than 5 rows.
NATIONAL = (["011101"] * 18 + ["471101"] * 15 + ["851002"] * 12
            + ["999901"] * 8 + ["123401"] * 3 + ["560001"] * 1)
ROWS = len(NATIONAL) + 3


def _frame() -> pd.DataFrame:
    n = ROWS
    codes = NATIONAL + [None] * 3
    return pd.DataFrame({
        "hhid": [f"H-{900000 + i // 3}" for i in range(n)],
        "respondent_name": ["ZQX-4471"] + ["Alice", "Bob"] * ((n - 1) // 2)
        + ["Alice"] * ((n - 1) % 2),
        "weight": [31337.25] + [1.0 + (i % 4) * 0.5 for i in range(1, n)],
        "wage": [1000.0 + i * 13.37 for i in range(n)],
        "age": [15.0 + (i * 7) % 50 for i in range(n)],
        "q_work": [1.0 + i % 2 for i in range(n)],
        "region": [1.0 + i % 3 for i in range(n)],
        # The number lost its leading zero. The text mixes 5 and 6 digits.
        "ind_number": [float(code) if code else None for code in codes],
        "ind_text": [(code if i % 2 else code[:5]) if code else ""
                     for i, code in enumerate(codes)],
        # Added (2026-11-14). Region 1 is a city region: most of its rows
        # are urban with schooling 3, and the other regions hold 0 and 2.
        # Row 1 holds the median of region 1 (1, 3) and is in region 2.
        "urban": [1.0 if (i % 3 == 0 and i % 7) or i == 1 else 0.0
                  for i in range(n)],
        "educ": [3.0 if (i % 3 == 0 and i % 5) or i == 1 else 2.0
                 for i in range(n)],
        # Status 3 is out of the labour force and status 2 has no job.
        # The industry and the pay are blank for each of them.
        "lstatus": [3.0 if i % 4 == 3 else 2.0 if i % 10 == 2 else 1.0
                    for i in range(n)],
        "industry": [10.0 + i % 3 if i % 4 != 3 and i % 10 != 2 else None
                     for i in range(n)],
        "pay": [500.0 + i * 7.5 if i % 4 != 3 and i % 10 != 2 else None
                for i in range(n)],
    })


MISMATCH = (
    "for column, width in (('ind_number', 6), ('ind_text', None)):\n"
    "    p4 = cut_code(df[column], 4, width=width)\n"
    "    for v in ['isic_4', 'isic_3.1', 'isic_3', 'isic_2']:\n"
    "        bad = p4[p4.notna() & ~p4.isin(valid_codes('isic', v, 4))]\n"
    "        print('VERSION', column, v)\n"
    "        print(fold_small(bad.value_counts()).to_string())\n")


def _expected_bad(version: str) -> tuple[dict, int, int]:
    """{code: rows} of the invalid codes with 5 rows or more, and the
    count and the rows of the small invalid codes."""
    valid = {code for code in classifications.code_lists("isic")[version]
             if len(code) == 4}
    counts = pd.Series([code[:4] for code in NATIONAL]).value_counts()
    bad = counts[~counts.index.isin(valid)]
    small = bad[bad < calc_helpers.SMALL_CELL]
    return ({code: int(rows) for code, rows in bad.items()
             if rows >= calc_helpers.SMALL_CELL},
            len(small), int(small.sum()))


class _Tool(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name) / "survey"
        cls.dataset = cls.root / "data" / "assembled.dta"
        cls.dataset.parent.mkdir(parents=True)
        _frame().to_stata(cls.dataset, write_index=False, version=118)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_code(self, code: str, **options):
        tool = calc.Calculator(self.root, scratch=self.root / "scratch",
                               log_dir=self.root / "log",
                               dataset=self.dataset, mask=["hhid"],
                               person=False, **options)
        return tool.call({"code": code})


class TheHelpers(unittest.TestCase):
    """The helpers with no child."""

    def test_the_helpers_reuse_the_code_lists(self):
        helpers = calc_helpers.build()
        lists = classifications.code_lists("isic")
        valid = helpers["valid_codes"]("isic", "isic_4", 4)
        self.assertEqual({c for c in lists["isic_4"] if len(c) == 4}, set(valid))
        self.assertIn("0111", valid)
        self.assertNotIn("9999", valid)
        groups = helpers["valid_codes"]("isic", "isic_4", 3)
        self.assertTrue({"011", "970", "990"} <= set(groups))
        self.assertNotIn("010", groups)
        self.assertEqual(21, len(helpers["valid_codes"]("isic", "isic_4",
                                                        "section")))
        cut = helpers["cut_code"]
        self.assertEqual(["0111", None], cut(pd.Series([11101.0, None]), 4,
                                             width=6).tolist())
        self.assertEqual(["8510", None], cut(pd.Series(["85102", ""]), 4).tolist())
        fit = helpers["version_fit"](pd.Series(["0111", "4711"]))
        self.assertEqual(list(VERSIONS[::-1]), list(fit.index))
        self.assertIn("0111", helpers["crosswalk"]("isic31_isic4"))
        folded = helpers["fold_small"](pd.Series([18, 3, 1], index=["a", "b", "c"]))
        self.assertEqual({"a": 18, "other (2 groups)": 4}, folded.to_dict())


class TheRealTool(_Tool):

    def test_typical_calculations_run_with_the_right_figure(self):
        frame = _frame()
        cases = [
            ("print(df.q_work.value_counts().sort_index().tolist())",
             str(frame.q_work.value_counts().sort_index().tolist())),
            ("print(round(df.loc[df.q_work == 1, 'weight'].sum()"
             " / df.weight.sum(), 4))",
             str(round(frame.loc[frame.q_work == 1, "weight"].sum()
                       / frame.weight.sum(), 4))),
            ("df.groupby('region').wage.median().round(2).tolist()",
             str(frame.groupby("region").wage.median().round(2).tolist())),
            ("pd.crosstab(df.q_work, df.region).values.tolist()",
             str(pd.crosstab(frame.q_work, frame.region).values.tolist())),
            ("print(df.groupby('hhid').size().value_counts().to_dict())",
             str(frame.groupby("hhid").size().value_counts().to_dict())),
            ("print(round(float(df.age.corr(df.q_work)), 3))",
             str(round(float(frame.age.corr(frame.q_work)), 3))),
            # CHANGED (2026-11-14): an aggregate as text is no row.
            ("print(df.groupby('region').wage.mean().round(2).to_string())",
             frame.groupby("region").wage.mean().round(2).to_string()),
            # Added (2026-11-14): an aggregate by column is no row of df.
            ("df[['age', 'wage']].quantile(0.5)",
             frame[["age", "wage"]].quantile(0.5).to_string()),
            ("df.groupby('region')[['age', 'wage']].mean().round(2).loc[2.0]",
             frame.groupby("region")[["age", "wage"]].mean().round(2)
             .loc[2.0].to_string()),
            # Added (2026-11-14): the mode of code columns. Row 0 often
            # holds the most common code of each column.
            ("df[['q_work', 'region']].mode().iloc[0]",
             frame[["q_work", "region"]].mode().iloc[0].to_string()),
            # Added (2026-11-14): the median, the mode and a loop over the
            # medians of code columns for one group. Row 1 holds the same
            # values, but each value is common, so the output is no row.
            ("df.groupby('region')[['urban', 'educ']].median().loc[1.0]",
             frame.groupby("region")[["urban", "educ"]].median()
             .loc[1.0].to_string()),
            ("df.groupby('region')[['urban', 'educ']]"
             ".agg(lambda s: s.mode().iloc[0]).loc[1.0]",
             frame.groupby("region")[["urban", "educ"]]
             .agg(lambda s: s.mode().iloc[0]).loc[1.0].to_string()),
            ("for k, r in df.groupby('region')[['urban', 'educ']].median()"
             ".iterrows():\n    print(k, r.to_dict())",
             "1.0 " + str(frame.groupby("region")[["urban", "educ"]]
                          .median().loc[1.0].to_dict())),
            # Added (2026-11-14): a median that is blank for a whole group.
            # Row 3 is also blank, but a blank points to no person.
            ("df.groupby('lstatus')[['industry', 'pay']].median().loc[3.0]",
             frame.groupby("lstatus")[["industry", "pay"]].median()
             .loc[3.0].to_string()),
        ]
        for code, figure in cases:
            with self.subTest(code=code):
                answer = self.run_code(code)
                self.assertEqual("ok", answer.status, answer.text)
                self.assertIn(figure, answer.text)

    def test_the_isic_mismatch_lists_fold_the_small_codes(self):
        answer = self.run_code(MISMATCH)
        self.assertEqual("ok", answer.status, answer.text)
        for column in ("ind_number", "ind_text"):
            for version in VERSIONS:
                start = answer.text.index(f"VERSION {column} {version}\n")
                end = answer.text.find("VERSION", start + 1)
                part = answer.text[start:end if end > 0 else None]
                big, small, rows = _expected_bad(version)
                listed = dict((code, int(count)) for code, count in
                              re.findall(r"(?m)^(\d{4})\s+(\d+)$", part))
                self.assertEqual(big, listed, f"{column} {version}")
                if small:
                    self.assertRegex(part, rf"other \({small} groups\)\s+{rows}")
                else:
                    self.assertNotIn("other (", part)
        for raw in ("123401", "560001", "1234 ", "5600 "):
            self.assertNotIn(raw, answer.text)


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"),
                     "GLD_STATA_EXE is not configured")
class TheStataCheckOfTheSkill(unittest.TestCase):
    """valid_codes agrees with gld_isic_check.ado of the skill. The copy of
    the ado reads the list of the repository, so no network call happens."""

    def test_the_valid_classes_agree_with_the_stata_check(self):
        ado = (HERE.parents[2] / "skills" / "gld_isic_industry" / "scripts"
               / "gld_isic_check.ado").read_text(encoding="utf-8")
        local = (TOOLS / "resources" / "isic_codes.txt").as_posix()
        ado, changed = re.subn(r'import delimited "https://[^"]+"',
                               f'import delimited "{local}"', ado)
        self.assertEqual(1, changed)
        rows = [code[:4] for code in NATIONAL]
        lines = ["clear all", "set more off", ado, "input str4 industrycat_isic",
                 *rows, "end", "gld_isic_check, industry(industrycat_isic)",
                 'display "STATA-DONE"', ""]
        with tempfile.TemporaryDirectory() as folder:
            dofile = Path(folder) / "isic.do"
            dofile.write_text("\n".join(lines), encoding="utf-8")
            subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                           cwd=folder, check=False, capture_output=True,
                           timeout=300)
            log_file = Path(folder) / "isic.log"
            log = log_file.read_text(errors="replace") if log_file.is_file() else ""
        self.assertIn("STATA-DONE", log, log[-2000:])
        stata = {version: int(count) for version, count in
                 re.findall(r"Version (\S+) matches: (\d+) ==>", log)}
        valid_codes = calc_helpers.build()["valid_codes"]
        mine = {version: len(set(rows) & set(valid_codes("isic", version, 4)))
                for version in VERSIONS}
        self.assertEqual(set(VERSIONS), set(stata), log[-2000:])
        self.assertEqual(stata, mine)


if __name__ == "__main__":
    unittest.main()
