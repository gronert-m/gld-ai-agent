"""The fidelity run against real batch Stata, end to end.

One fixture survey, three cards whose numbers the engine computed,
the panel auto-answered. The agreement class proves every number
agrees and the cards get stata_agrees true. The tamper class breaks
one engine number and proves the run stamps false with the diff
named. Purity: the data folder is byte-identical after the run, the
only writes are the scratch, the report and the updated cards, and no
path shows a drive alias.

The classes are skipped on a machine without Stata. No model and no
network.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness",
                CODES / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import fidelity  # noqa: E402
import fidelity_fixtures as fx  # noqa: E402
import short_paths  # noqa: E402
import stata_exec  # noqa: E402

STATA = stata_exec.find_stata_exe()

ALLOWED_WRITE_PREFIXES = (
    "Work/harmonization-prep/stata_scratch",
    "Work/harmonization/fidelity",
    "Work/harmonization/cards",
    "Work/harmonization/revisions",
)


def tree_bytes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix():
            hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def run_once(survey: Path, cards: list[dict]) -> tuple[dict, list[str]]:
    said: list[str] = []
    result = fidelity.run_fidelity(
        cards, survey, section=fx.SECTION,
        confirm=lambda lines: True, say=said.append,
        stata_exe=STATA)
    return result, said


@unittest.skipUnless(STATA, "Stata is not installed here")
class TestTheFidelityRunAgrees(unittest.TestCase):
    """Every engine number equals Stata's, and the cards say so."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.cards = fx.three_cards()
        cls.survey = fx.build_survey(Path(cls._tmp.name), cls.cards)
        cls.before = tree_bytes(cls.survey)
        cls.data_before = tree_bytes(cls.survey / "Data")
        cls.result, cls.said = run_once(cls.survey, cls.cards)
        cls.after = tree_bytes(cls.survey)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_run_finished_and_every_variable_agrees(self):
        self.assertEqual("ok", self.result["status"], self.result)
        self.assertEqual({"age": True, "child": True, "wage": True},
                         self.result["verdicts"])

    def test_the_cards_on_disk_carry_the_measured_true(self):
        folder = fidelity.cards_folder(self.survey)
        for name in ("age", "child", "wage"):
            with self.subTest(variable=name):
                card = json.loads((folder / f"{name}.json")
                                  .read_text(encoding="utf-8"))
                self.assertIs(True, card["numbers"]["stata_agrees"])
                self.assertNotIn("stata_diffs", card["numbers"])

    def test_the_report_names_the_do_file_and_the_log(self):
        report_path = Path(self.result["report"])
        self.assertTrue(report_path.is_file())
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(fx.SECTION, report["section"])
        self.assertEqual(self.result["do_sha256"], report["do_sha256"])
        self.assertEqual(3, len(report["variables"]))
        for row in report["variables"]:
            self.assertIs(True, row["stata_agrees"])
            self.assertEqual([], row["diffs"])
        self.assertTrue(Path(report["log"]).is_file())

    def test_the_screen_is_one_summary_line_and_nothing_more(self):
        self.assertEqual(["demography: 3 variable(s), 3 agree"],
                         self.said)

    def test_the_data_folder_is_byte_identical(self):
        self.assertEqual(self.data_before,
                         tree_bytes(self.survey / "Data"))

    def test_the_only_writes_are_scratch_report_and_cards(self):
        touched = set(self.after) - set(self.before)
        touched |= {path for path in set(self.after) & set(self.before)
                    if self.after[path] != self.before[path]}
        for path in touched:
            self.assertTrue(
                any(path.startswith(prefix)
                    for prefix in ALLOWED_WRITE_PREFIXES),
                f"the run wrote outside its own folders: {path}")
        self.assertEqual(set(self.before) - set(self.after), set(),
                         "the run removed a file")

    def test_no_path_shows_a_drive_alias(self):
        report_text = Path(self.result["report"]) \
            .read_text(encoding="utf-8")
        self.assertNotIn("\\\\?\\", report_text)
        self.assertEqual(short_paths.durable_text(report_text),
                         report_text)
        for key in ("report", "log"):
            self.assertEqual(short_paths.durable_text(self.result[key]),
                             self.result[key])


@unittest.skipUnless(STATA, "Stata is not installed here")
class TestTheFidelityRunAgreesOnAStringCard(unittest.TestCase):
    """The string tools round-trip fidelity's real-Stata batch: the
    engine's counts of a text id equal Stata's, string for string."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.cards = [fx.string_card()]
        cls.survey = fx.build_survey(Path(cls._tmp.name), cls.cards)
        cls.result, cls.said = run_once(cls.survey, cls.cards)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_string_card_agrees(self):
        self.assertEqual("ok", self.result["status"], self.result)
        self.assertEqual({"hid": True}, self.result["verdicts"])
        card = json.loads(
            (fidelity.cards_folder(self.survey) / "hid.json")
            .read_text(encoding="utf-8"))
        self.assertIs(True, card["numbers"]["stata_agrees"])
        self.assertNotIn("stata_diffs", card["numbers"])
        self.assertEqual("string", card["numbers"]["engine"]["kind"])
        self.assertEqual(10, len(card["numbers"]["engine"]
                                 ["by_category"]))


@unittest.skipUnless(STATA, "Stata is not installed here")
class TestTheFidelityRunCatchesATamper(unittest.TestCase):
    """One tampered engine number, and the run stamps false with the
    diff named."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        numbers = fx.card_numbers()
        # The engine really measured 2 children. The tampered card
        # claims 3, so Stata must disagree by exactly one row.
        numbers = copy.deepcopy(numbers)
        numbers["child"]["engine"]["by_category"]["1"] = 3
        cls.cards = fx.three_cards(numbers)
        cls.survey = fx.build_survey(Path(cls._tmp.name), cls.cards)
        cls.result, cls.said = run_once(cls.survey, cls.cards)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_tampered_variable_is_stamped_false_with_the_diff(self):
        self.assertEqual("ok", self.result["status"], self.result)
        self.assertEqual({"age": True, "child": False, "wage": True},
                         self.result["verdicts"])
        card = json.loads(
            (fidelity.cards_folder(self.survey) / "child.json")
            .read_text(encoding="utf-8"))
        self.assertIs(False, card["numbers"]["stata_agrees"])
        self.assertEqual([{"statistic": "category 1", "engine": 3,
                           "stata": 2}],
                         card["numbers"]["stata_diffs"])

    def test_the_screen_names_the_disagreement_by_exception(self):
        self.assertEqual(
            ["demography: 3 variable(s), 2 agree, 1 differ",
             "  child: Stata differs on category 1: engine 3, Stata 2 "
             "(1 difference(s))"],
            self.said)

    def test_the_agreeing_cards_still_read_true(self):
        folder = fidelity.cards_folder(self.survey)
        for name in ("age", "wage"):
            with self.subTest(variable=name):
                card = json.loads((folder / f"{name}.json")
                                  .read_text(encoding="utf-8"))
                self.assertIs(True, card["numbers"]["stata_agrees"])


if __name__ == "__main__":
    unittest.main()
