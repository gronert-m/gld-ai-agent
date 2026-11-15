"""The compare of minlaborage after the labor clean-up of the GLD template.

Added (2026-11-14, the minlaborage compare). Owner, 2026-11-13: "ok then maybe
lets just fix for minlaborage then". Section 8.13 of the pinned GLD template
has a block "Correction min age". The block blanks minlaborage and 100 other
variables in each row with a known age below minlaborage. The replay of the
export check keeps the approved value of minlaborage in each row. So the
final compare flags a survey with one person whose known age is below
minlaborage.

labor_cleanup.compare_values applies the clean-up to the minlaborage list of
the replay before the compare. The tests have four groups:

- The rule. A child gets a blank and each other row keeps its value. The other
  lists stay the same, and the replay does not change.
- The guard. Each of three cases gives the same values and the flag line. The
  cases are a block that the code cannot apply, a text age, and a template
  that the code cannot read.
- The parity. Real Stata runs the block of the pinned template on eight
  persons. The function gives the same column.
- The compare. The final data of Stata passes the real compare with the rule.
  A copy of the final data with one wrong row still flags.

Every age and every minimum is INVENTED. No model call and no network call
happen. The Stata cases run only when GLD_STATA_EXE names a Stata executable.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

import export_verify  # noqa: E402
import labor_cleanup  # noqa: E402
import template_adapter  # noqa: E402

MINIMUM = 15
# The eight INVENTED persons of the Stata cases. None is a blank age.
AGES = [2, 7, 12, 14, 15, 22, 41, None]
HEADER = "8.13: Labour cleanup"
START = "*<_% Correction min age_>"
END = "*</_% Correction min age_>"


def pinned_text() -> str:
    """The text of the pinned GLD template."""
    return template_adapter.Template.from_path().text


def labor_block(text: str) -> tuple[int, int]:
    """The start and the end of the text between the two tags of the labor block.

    The education block has the same tags and comes first in the template.
    So the search starts at the header of section 8.13."""
    start = text.index(START, text.index(HEADER)) + len(START)
    return start, text.index(END, start)


def listed_names(block: str) -> list[str]:
    """The names of the list lab_vars in the text of the labor block."""
    return re.search(r'local\s+lab_vars\s+"([^"]+)"', block).group(1).split()


def persons() -> dict:
    """The replay of the eight persons. Each row holds the approved minimum."""
    return {"age": list(AGES), "minlaborage": [MINIMUM] * len(AGES)}


def blanks(values) -> list:
    """The values with each missing number as None, as the replay holds them."""
    return [None if pd.isna(value) else value for value in values]


class TheRuleTests(unittest.TestCase):
    def test_a_child_gets_a_blank_and_each_other_row_keeps_its_value(self):
        # Each row holds the age, the minlaborage of the replay and the
        # minlaborage after the rule.
        rows = [
            (10, 15, None),      # a child
            (15, 15, 15),        # the age equals the minimum
            (40, 15, 15),        # an adult
            (None, 15, 15),      # a blank age keeps the value
            (30, None, None),    # a blank minimum stays blank
            (None, None, None),  # both blank stay blank
        ]
        replay = {"age": [row[0] for row in rows],
                  "minlaborage": [row[1] for row in rows],
                  "lstatus": [1] * len(rows)}
        before = copy.deepcopy(replay)
        values, flag = labor_cleanup.compare_values(replay)
        self.assertIsNone(flag)
        self.assertEqual([row[2] for row in rows], blanks(values["minlaborage"]))
        # The other lists stay the same, and the replay itself does not change.
        self.assertEqual(before["age"], values["age"])
        self.assertEqual(before["lstatus"], values["lstatus"])
        self.assertEqual(before, replay)

    def test_a_replay_with_no_age_or_no_minimum_stays_as_it_is(self):
        for replay in ({"minlaborage": [15, 15], "lstatus": [1, 1]},
                       {"age": [10, 40], "lstatus": [1, 1]}):
            with self.subTest(keys=sorted(replay)):
                before = copy.deepcopy(replay)
                values, flag = labor_cleanup.compare_values(replay)
                self.assertIsNone(flag)
                self.assertEqual(before, values)
                self.assertIsNot(replay, values)
                self.assertEqual(before, replay)


class TheGuardTests(unittest.TestCase):
    """Each case gives the same values and the flag line. No case raises an error."""

    def check_the_flag(self, replay: dict, **options) -> None:
        before = copy.deepcopy(replay)
        values, flag = labor_cleanup.compare_values(replay, **options)
        self.assertEqual(before, values)
        self.assertIsInstance(flag, str)
        self.assertEqual(labor_cleanup.FLAG, flag)
        self.assertIn("minlaborage", flag)
        self.assertEqual(before, replay)

    def test_a_block_that_code_cannot_apply_gives_the_flag(self):
        text = pinned_text()
        start, end = labor_block(text)
        block = text[start:end]
        replay = {"age": [10, 40], "minlaborage": [15, 15]}
        # The control. The pinned text gives the rule and no flag.
        names = labor_cleanup.labor_cleanup_names(text)
        self.assertEqual(listed_names(block), list(names))
        values, flag = labor_cleanup.compare_values(copy.deepcopy(replay),
                                                    template_text=text)
        self.assertEqual(([None, 15], None), (blanks(values["minlaborage"]), flag))
        # Each copy has one change. The second value is True when
        # labor_cleanup_names gives a list, and False when it gives None.
        copies = {
            "lab_vars has no minlaborage": (block.replace('"minlaborage ', '"', 1), True),
            "the block has one more line": (block + '\tdisplay "an INVENTED line"\n', False),
            "the age test uses <= in place of <": (
                block.replace("age < minlaborage", "age <= minlaborage", 1), False),
        }
        for title, (changed, reads) in copies.items():
            with self.subTest(title):
                self.assertNotEqual(block, changed)
                changed_text = text[:start] + changed + text[end:]
                names = labor_cleanup.labor_cleanup_names(changed_text)
                if reads:
                    self.assertIsNotNone(names)
                    self.assertNotIn("minlaborage", names)
                else:
                    self.assertIsNone(names)
                self.check_the_flag(replay, template_text=changed_text)

    def test_a_text_age_gives_the_flag(self):
        self.check_the_flag({"age": ["ten", 40], "minlaborage": [15, 15]})

    def test_a_template_that_code_cannot_read_gives_the_flag(self):
        for error in (FileNotFoundError("INVENTED: no template file"),
                      template_adapter.TemplateError("INVENTED: the template changed")):
            with self.subTest(type(error).__name__):
                with mock.patch.object(template_adapter.Template, "from_path",
                                       side_effect=error):
                    self.check_the_flag({"age": [10, 40], "minlaborage": [15, 15]})


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class TheStataTests(unittest.TestCase):
    """Real Stata runs the labor block of the pinned template on eight persons.

    The do-file makes the persons and gives each other name of lab_vars a byte
    column of 1. Then it runs the block, adds the two columns that the final
    compare reads, and saves the data."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="gld-labor-cleanup-")
        cls.addClassCleanup(folder.cleanup)
        work = Path(folder.name)
        text = pinned_text()
        start, end = labor_block(text)
        names = [name for name in listed_names(text[start:end]) if name != "minlaborage"]
        rows = "\n".join(f"{number} {'.' if age is None else age} {MINIMUM}"
                         for number, age in enumerate(AGES, start=1))
        lines = ["clear", "input long pid byte age byte minlaborage", rows, "end",
                 *[f"generate byte {name} = 1" for name in names],
                 text[start - len(START):end + len(END)],
                 "generate long _gld_export_row = _n",
                 "clonevar _gld_export_k0 = pid",
                 "keep pid age minlaborage _gld_export_row _gld_export_k0",
                 f'save "{(work / "final.dta").as_posix()}", replace', ""]
        (work / "labor-cleanup.do").write_text("\n".join(lines), encoding="utf-8")
        subprocess.run(export_verify.stata_exec._batch_command(
            os.environ["GLD_STATA_EXE"], "labor-cleanup.do"),
            cwd=work, capture_output=True, timeout=300)
        log = work / "labor-cleanup.log"
        if not (work / "final.dta").is_file() or export_verify.stata_exec._r_codes(log):
            raise AssertionError(log.read_text(errors="replace")[-3000:]
                                 if log.exists() else "Stata wrote no log")
        cls.final, cls.meta = export_verify._read(work / "final.dta")

    def compare(self, expected: dict, actual) -> dict:
        approved = pd.DataFrame({"pid": list(range(1, len(AGES) + 1))})
        return export_verify._compare_final(expected, actual, self.meta, approved,
                                            ("pid",), {})

    def test_the_function_gives_the_column_of_stata(self):
        self.assertEqual(list(range(1, len(AGES) + 1)), self.final["pid"].tolist())
        self.assertEqual(AGES, blanks(self.final["age"]))
        values, flag = labor_cleanup.compare_values(persons())
        self.assertIsNone(flag)
        # Stata blanks the four children. The row with a blank age keeps 15.
        self.assertEqual([None] * 4 + [MINIMUM] * 4, blanks(values["minlaborage"]))
        self.assertEqual(blanks(self.final["minlaborage"]),
                         blanks(values["minlaborage"]))

    def test_the_final_data_of_stata_passes_with_the_rule_and_flags_with_no_rule(self):
        values, flag = labor_cleanup.compare_values(persons())
        self.assertIsNone(flag)
        self.assertEqual(len(AGES), self.compare(values, self.final)["rows"])
        with self.assertRaisesRegex(export_verify.ExportVerificationError,
                                    "minlaborage"):
            self.compare(persons(), self.final)

    def test_one_wrong_row_still_flags(self):
        values, _flag = labor_cleanup.compare_values(persons())
        # The control. The data with no wrong row passes, so each flag below
        # comes from the one row that the copy changes.
        self.compare(values, self.final)
        # Person 1 is a child. Person 6 is an adult.
        for title, pid, wrong in (("a child with 15", 1, 15.0),
                                  ("an adult with 16", 6, 16.0),
                                  ("a blank adult", 6, float("nan"))):
            with self.subTest(title):
                actual = self.final.copy()
                actual.loc[actual["pid"] == pid, "minlaborage"] = wrong
                with self.assertRaisesRegex(export_verify.ExportVerificationError,
                                            "minlaborage"):
                    self.compare(values, actual)


if __name__ == "__main__":
    unittest.main()
